from datetime import datetime, time, timedelta, timezone
import re
from typing import Annotated, Any
from urllib.parse import urlencode
import uuid

import httpx
import jwt
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUserDep, DBSessionDep, require_roles
from app.api.v1.endpoints.auth import _set_auth_cookies
from app.core.config import settings
from app.core.exceptions import (
    PermissionDeniedError,
    PlaymaticError,
    ResourceNotFoundError,
)
from app.core.security import create_token_pair, hash_password
from app.domain.enums import ChannelType, UserRole
from app.domain.models.channel_credential import ChannelCredential
from app.domain.models.conversation import Conversation
from app.domain.models.reservation import (
    DiningArea,
    OperatingHours,
    Reservation,
    RestaurantTable,
)
from app.domain.models.tenant import Tenant
from app.domain.models.user import User
from app.schemas.auth import AuthenticatedUserDTO, TokenResponse
from app.services.meta_client import MetaGraphClient

router = APIRouter(
    prefix="/dashboard/clients",
    tags=["Dashboard - Playmatic Admin & Client Onboarding"],
)

OwnerOnlyDep = Annotated[
    AuthenticatedUserDTO,
    Depends(require_roles([UserRole.OWNER])),
]

OwnerOrManagerDep = Annotated[
    AuthenticatedUserDTO,
    Depends(require_roles([UserRole.OWNER, UserRole.MANAGER])),
]


def _slugify(value: str) -> str:
    slug = value.strip().lower()
    slug = (
        slug.replace("á", "a")
        .replace("é", "e")
        .replace("í", "i")
        .replace("ó", "o")
        .replace("ú", "u")
        .replace("ñ", "n")
        .replace("ü", "u")
    )
    slug = re.sub(r"[^a-z0-9]+", "-", slug).strip("-")
    return slug or f"restaurante-{uuid.uuid4().hex[:6]}"


def _mask_token(token: str | None) -> str:
    if not token:
        return "Playmatic Master Token"
    clean = token.strip()
    if MetaGraphClient.is_master_managed_marker(clean):
        if clean.startswith("pm_tok_"):
            return f"Playmatic ({clean[:11]}••••)"
        return "Playmatic Master Token"
    if len(clean) <= 12:
        return "••••••••"
    return f"{clean[:6]}••••••••{clean[-4:]}"


class ClientUserItemDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime


class MetaChannelReadDTO(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    channel_type: ChannelType
    external_account_id: str
    phone_number_id: str | None
    display_identifier: str | None
    masked_access_token: str
    uses_master_token: bool = False
    verify_token: str | None
    has_custom_app_secret: bool
    is_active: bool
    updated_at: datetime


class ClientTenantSummaryDTO(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    timezone: str
    contact_email: str | None
    contact_phone: str | None
    is_active: bool
    max_concurrent_party_size: int
    bot_globally_enabled: bool
    created_at: datetime
    users: list[ClientUserItemDTO] = Field(default_factory=list)
    channels: list[MetaChannelReadDTO] = Field(default_factory=list)
    reservations_count: int = 0
    conversations_count: int = 0
    tables_count: int = 0


class ClientOnboardingCreateRequest(BaseModel):
    """Payload to onboard a new restaurant client, create its owner login credentials, and optionally bind Meta."""

    model_config = ConfigDict(extra="ignore")

    restaurant_name: str = Field(min_length=2, max_length=160)
    slug: str | None = Field(default=None, max_length=80)
    timezone: str = Field(default="Europe/Madrid", max_length=64)
    contact_email: str | None = Field(default=None, max_length=255)
    contact_phone: str | None = Field(default=None, max_length=32)
    max_concurrent_party_size: int = Field(default=60, ge=4, le=500)
    seed_default_schedule_and_tables: bool = True

    # Owner user credentials given to the client
    owner_full_name: str = Field(min_length=2, max_length=160)
    owner_email: str = Field(min_length=4, max_length=255)
    owner_password: str = Field(min_length=6, max_length=128)

    # Optional initial Meta channel connection
    meta_channel_type: ChannelType | None = None
    meta_display_identifier: str | None = Field(default=None, max_length=128)
    meta_external_account_id: str | None = Field(default=None, max_length=128)
    meta_phone_number_id: str | None = Field(default=None, max_length=128)
    meta_access_token: str | None = None
    meta_verify_token: str | None = Field(default=None, max_length=256)
    meta_app_secret: str | None = Field(default=None, max_length=256)


class ClientTenantUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str | None = Field(default=None, min_length=2, max_length=160)
    contact_email: str | None = Field(default=None, max_length=255)
    contact_phone: str | None = Field(default=None, max_length=32)
    timezone: str | None = Field(default=None, max_length=64)
    is_active: bool | None = None
    max_concurrent_party_size: int | None = Field(default=None, ge=4, le=500)
    bot_globally_enabled: bool | None = None


class ClientUserUpsertRequest(BaseModel):
    """Create a new user or update an existing user's email/password for a restaurant client."""

    model_config = ConfigDict(extra="ignore")

    user_id: uuid.UUID | None = None
    full_name: str = Field(min_length=2, max_length=160)
    email: str = Field(min_length=4, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    role: UserRole = UserRole.OWNER
    is_active: bool = True


class MetaChannelUpsertRequest(BaseModel):
    """Link or update an Instagram Direct or WhatsApp Business account for a tenant.

    When `access_token` is omitted or empty, Playmatic automatically provisions an internal
    Playmatic-managed token (`pm_tok_...`) backed by the server's Master System User Token
    (`META_PAGE_ACCESS_TOKEN`). When a custom token is provided, Playmatic automatically
    exchanges/upgrades it into a long-lived or permanent token.
    """

    model_config = ConfigDict(extra="ignore")

    channel_type: ChannelType = ChannelType.INSTAGRAM
    display_identifier: str = Field(
        min_length=2,
        max_length=128,
        description="Ej. @restaurante_malaga o +34600112233",
    )
    external_account_id: str = Field(
        min_length=3,
        max_length=128,
        description="Meta Page ID / IG Business Account ID (entry.id) o WhatsApp WABA ID",
    )
    phone_number_id: str | None = Field(
        default=None,
        max_length=128,
        description="WhatsApp Cloud API phone_number_id o ID secundario de cuenta",
    )
    access_token: str | None = Field(
        default=None,
        description="Opcional. Si se deja vacío, Playmatic asigna automáticamente su Token Maestro de Sistema.",
    )
    verify_token: str | None = Field(default=None, max_length=256)
    app_secret: str | None = Field(default=None, max_length=256)
    is_active: bool = True


class MyChannelsConfigResponse(BaseModel):
    tenant_id: uuid.UUID
    tenant_name: str
    webhook_callback_path: str
    master_verify_token: str
    channels: list[MetaChannelReadDTO]


def _to_channel_dto(ch: ChannelCredential) -> MetaChannelReadDTO:
    is_master = MetaGraphClient.is_master_managed_marker(ch.access_token) or (
        bool(settings.META_PAGE_ACCESS_TOKEN.strip())
        and (ch.access_token or "").strip() == settings.META_PAGE_ACCESS_TOKEN.strip()
    )
    return MetaChannelReadDTO(
        id=ch.id,
        tenant_id=ch.tenant_id,
        channel_type=ch.channel_type,
        external_account_id=ch.external_account_id,
        phone_number_id=ch.phone_number_id,
        display_identifier=ch.display_identifier,
        masked_access_token=_mask_token("PLAYMATIC_MASTER_MANAGED" if is_master and not (ch.access_token or "").startswith("pm_tok_") else ch.access_token),
        uses_master_token=is_master,
        verify_token=ch.verify_token,
        has_custom_app_secret=bool(ch.app_secret),
        is_active=ch.is_active,
        updated_at=ch.updated_at,
    )


async def _build_tenant_summary(
    session: DBSessionDep,
    tenant: Tenant,
) -> ClientTenantSummaryDTO:
    users_stmt = (
        select(User)
        .where(User.tenant_id == tenant.id)
        .order_by(User.created_at.asc())
    )
    users = list((await session.execute(users_stmt)).scalars().all())

    ch_stmt = (
        select(ChannelCredential)
        .where(ChannelCredential.tenant_id == tenant.id)
        .order_by(ChannelCredential.created_at.asc())
    )
    channels = list((await session.execute(ch_stmt)).scalars().all())

    res_count = (
        await session.execute(
            select(func.count(Reservation.id)).where(
                Reservation.tenant_id == tenant.id
            )
        )
    ).scalar_one()

    conv_count = (
        await session.execute(
            select(func.count(Conversation.id)).where(
                Conversation.tenant_id == tenant.id
            )
        )
    ).scalar_one()

    tbl_count = (
        await session.execute(
            select(func.count(RestaurantTable.id)).where(
                RestaurantTable.tenant_id == tenant.id
            )
        )
    ).scalar_one()

    raw_settings = tenant.settings if isinstance(tenant.settings, dict) else {}
    max_pax = int(raw_settings.get("max_concurrent_party_size") or 60)
    bot_enabled = raw_settings.get("bot_globally_enabled") is not False

    return ClientTenantSummaryDTO(
        id=tenant.id,
        name=tenant.name,
        slug=tenant.slug,
        timezone=tenant.timezone,
        contact_email=tenant.contact_email,
        contact_phone=tenant.contact_phone,
        is_active=tenant.is_active,
        max_concurrent_party_size=max_pax,
        bot_globally_enabled=bot_enabled,
        created_at=tenant.created_at,
        users=[ClientUserItemDTO.model_validate(u) for u in users],
        channels=[_to_channel_dto(c) for c in channels],
        reservations_count=int(res_count or 0),
        conversations_count=int(conv_count or 0),
        tables_count=int(tbl_count or 0),
    )


async def _upsert_meta_channel_for_tenant(
    session: DBSessionDep,
    tenant_id: uuid.UUID,
    payload: MetaChannelUpsertRequest,
) -> ChannelCredential:
    ext_id = payload.external_account_id.strip()
    phone_id = payload.phone_number_id.strip() if payload.phone_number_id else None
    raw_input_token = (payload.access_token or "").strip()

    meta_client = MetaGraphClient()
    if not raw_input_token or MetaGraphClient.is_master_managed_marker(raw_input_token):
        stored_token = (
            raw_input_token
            if raw_input_token.startswith("pm_tok_")
            else f"pm_tok_{uuid.uuid4().hex[:24]}"
        )
        token_meta: dict[str, Any] = {
            "linked_via": "dashboard_admin",
            "token_mode": "MASTER",
            "managed_by": "playmatic_system_token",
        }
    else:
        upgraded_token, upgrade_info = await meta_client.exchange_or_upgrade_token(
            raw_input_token,
            target_page_id=ext_id,
        )
        stored_token = upgraded_token
        token_meta = {
            "linked_via": "dashboard_admin",
            **upgrade_info,
        }

    # Check if a credential with this external_account_id or for this tenant+channel already exists
    existing_stmt = select(ChannelCredential).where(
        (
            (ChannelCredential.channel_type == payload.channel_type)
            & (ChannelCredential.external_account_id == ext_id)
        )
        | (
            (ChannelCredential.tenant_id == tenant_id)
            & (ChannelCredential.channel_type == payload.channel_type)
        )
    )
    existing = (await session.execute(existing_stmt)).scalars().first()

    if existing is not None:
        existing.tenant_id = tenant_id
        existing.channel_type = payload.channel_type
        existing.external_account_id = ext_id
        existing.phone_number_id = phone_id
        existing.display_identifier = payload.display_identifier.strip()
        existing.access_token = stored_token
        if payload.verify_token is not None:
            existing.verify_token = payload.verify_token.strip() or None
        if payload.app_secret is not None:
            existing.app_secret = payload.app_secret.strip() or None
        existing.is_active = payload.is_active
        merged_meta = dict(existing.extra_metadata or {})
        merged_meta.update(token_meta)
        existing.extra_metadata = merged_meta
        await session.flush()
        target_cred = existing
    else:
        target_cred = ChannelCredential(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            channel_type=payload.channel_type,
            external_account_id=ext_id,
            phone_number_id=phone_id,
            display_identifier=payload.display_identifier.strip(),
            access_token=stored_token,
            verify_token=payload.verify_token.strip() if payload.verify_token else None,
            app_secret=payload.app_secret.strip() if payload.app_secret else None,
            is_active=payload.is_active,
            extra_metadata=token_meta,
        )
        session.add(target_cred)
        await session.flush()

    # Automatically subscribe the account (both Page ID and IG ID) to webhook messages
    effective_tok = MetaGraphClient.resolve_effective_token(stored_token)
    if payload.channel_type == ChannelType.INSTAGRAM and effective_tok:
        target_sub_ids = (
            ["me"]
            if effective_tok.startswith("IG")
            else [tid for tid in dict.fromkeys([phone_id, ext_id]) if tid]
        )
        host_prefix = (
            f"https://graph.instagram.com/{settings.META_GRAPH_API_VERSION}"
            if effective_tok.startswith("IG")
            else f"https://graph.facebook.com/{settings.META_GRAPH_API_VERSION}"
        )
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                for sub_id in target_sub_ids:
                    await client.post(
                        f"{host_prefix}/{sub_id}/subscribed_apps",
                        params={
                            "subscribed_fields": "messages,messaging_postbacks",
                            "access_token": effective_tok,
                        },
                    )
        except Exception:
            pass

    return target_cred


@router.get(
    "",
    response_model=list[ClientTenantSummaryDTO],
    status_code=status.HTTP_200_OK,
    summary="List All Restaurant Clients (Tenants), Users, and Meta Channels (Admin)",
)
async def list_client_restaurants(
    _current_user: OwnerOnlyDep,
    session: DBSessionDep,
) -> list[ClientTenantSummaryDTO]:
    """Return all restaurant tenants registered on Playmatic with their users, Meta channels, and metrics."""
    stmt = select(Tenant).order_by(Tenant.created_at.asc())
    tenants = list((await session.execute(stmt)).scalars().all())
    results: list[ClientTenantSummaryDTO] = []
    for t in tenants:
        results.append(await _build_tenant_summary(session, t))
    return results


@router.post(
    "",
    response_model=ClientTenantSummaryDTO,
    status_code=status.HTTP_201_CREATED,
    summary="Onboard a New Restaurant Client with Login Credentials & Meta Account",
)
async def create_client_restaurant(
    payload: ClientOnboardingCreateRequest,
    _current_user: OwnerOnlyDep,
    session: DBSessionDep,
) -> ClientTenantSummaryDTO:
    """Create a new restaurant Tenant, provision its OWNER user credentials, seed default schedule/tables, and optionally bind Meta."""
    base_slug = _slugify(payload.slug or payload.restaurant_name)
    candidate_slug = base_slug
    suffix = 1
    while True:
        slug_check = (
            await session.execute(
                select(Tenant).where(func.lower(Tenant.slug) == candidate_slug)
            )
        ).scalar_one_or_none()
        if slug_check is None:
            break
        suffix += 1
        candidate_slug = f"{base_slug}-{suffix}"

    # Check if email is already used by another user so login by email stays unambiguous
    normalized_email = payload.owner_email.strip().lower()
    existing_email_user = (
        await session.execute(
            select(User).where(func.lower(User.email) == normalized_email)
        )
    ).scalar_one_or_none()
    if existing_email_user is not None:
        raise PlaymaticError(
            message=f"El email '{normalized_email}' ya está asignado a otro usuario en la plataforma.",
            status_code=status.HTTP_409_CONFLICT,
            code="USER_EMAIL_ALREADY_EXISTS",
        )

    tenant_id = uuid.uuid4()
    new_tenant = Tenant(
        id=tenant_id,
        name=payload.restaurant_name.strip(),
        slug=candidate_slug,
        timezone=payload.timezone.strip() or "Europe/Madrid",
        contact_email=(payload.contact_email or normalized_email).strip(),
        contact_phone=payload.contact_phone.strip() if payload.contact_phone else None,
        is_active=True,
        settings={
            "bot_globally_enabled": True,
            "auto_assign_tables": True,
            "max_concurrent_party_size": payload.max_concurrent_party_size,
            "default_reservation_duration_minutes": 90,
            "post_close_grace_minutes": 30,
        },
    )
    session.add(new_tenant)
    await session.flush()

    # Create OWNER user for the client
    owner_user = User(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        email=normalized_email,
        hashed_password=hash_password(payload.owner_password),
        full_name=payload.owner_full_name.strip(),
        role=UserRole.OWNER,
        is_active=True,
    )
    session.add(owner_user)

    # Seed default weekly operating hours and dining areas/tables if requested
    if payload.seed_default_schedule_and_tables:
        for day_idx in range(7):
            session.add(
                OperatingHours(
                    id=uuid.uuid4(),
                    tenant_id=tenant_id,
                    day_of_week=day_idx,
                    shift_name="Comida",
                    open_time=time(13, 0),
                    close_time=time(16, 30),
                    is_closed=False,
                )
            )
            session.add(
                OperatingHours(
                    id=uuid.uuid4(),
                    tenant_id=tenant_id,
                    day_of_week=day_idx,
                    shift_name="Cena",
                    open_time=time(20, 0),
                    close_time=time(23, 30),
                    is_closed=False,
                )
            )

        salon_id = uuid.uuid4()
        terraza_id = uuid.uuid4()
        session.add(
            DiningArea(
                id=salon_id,
                tenant_id=tenant_id,
                name="Salón Principal",
                description="Comedor interior climatizado",
                max_capacity=40,
                is_active=True,
            )
        )
        session.add(
            DiningArea(
                id=terraza_id,
                tenant_id=tenant_id,
                name="Terraza",
                description="Zona exterior",
                max_capacity=24,
                is_active=True,
            )
        )
        await session.flush()

        default_tables = [
            (salon_id, "M-1", 1, 2, True),
            (salon_id, "M-2", 2, 4, True),
            (salon_id, "M-3", 2, 4, True),
            (salon_id, "M-4", 4, 6, True),
            (salon_id, "M-5", 4, 8, True),
            (terraza_id, "T-1", 2, 4, True),
            (terraza_id, "T-2", 2, 4, True),
            (terraza_id, "T-3", 4, 6, True),
        ]
        for area_uuid, tbl_num, c_min, c_max, comb in default_tables:
            session.add(
                RestaurantTable(
                    id=uuid.uuid4(),
                    tenant_id=tenant_id,
                    area_id=area_uuid,
                    table_number=tbl_num,
                    capacity_min=c_min,
                    capacity_max=c_max,
                    is_combinable=comb,
                    is_active=True,
                )
            )

    # Optional initial Meta channel connection (works with Master System Token even when meta_access_token is omitted)
    if payload.meta_channel_type and payload.meta_external_account_id:
        await _upsert_meta_channel_for_tenant(
            session,
            tenant_id,
            MetaChannelUpsertRequest(
                channel_type=payload.meta_channel_type,
                display_identifier=payload.meta_display_identifier
                or f"@{candidate_slug}",
                external_account_id=payload.meta_external_account_id,
                phone_number_id=payload.meta_phone_number_id,
                access_token=payload.meta_access_token,
                verify_token=payload.meta_verify_token,
                app_secret=payload.meta_app_secret,
                is_active=True,
            ),
        )

    await session.commit()
    await session.refresh(new_tenant)
    return await _build_tenant_summary(session, new_tenant)


@router.patch(
    "/{tenant_id}",
    response_model=ClientTenantSummaryDTO,
    status_code=status.HTTP_200_OK,
    summary="Update Client Restaurant Status or Profile (Admin)",
)
async def update_client_restaurant(
    tenant_id: uuid.UUID,
    payload: ClientTenantUpdateRequest,
    _current_user: OwnerOnlyDep,
    session: DBSessionDep,
) -> ClientTenantSummaryDTO:
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one_or_none()
    if tenant is None:
        raise ResourceNotFoundError("Tenant", str(tenant_id))

    if payload.name is not None:
        tenant.name = payload.name.strip()
    if payload.contact_email is not None:
        tenant.contact_email = payload.contact_email.strip() or None
    if payload.contact_phone is not None:
        tenant.contact_phone = payload.contact_phone.strip() or None
    if payload.timezone is not None:
        tenant.timezone = payload.timezone.strip()
    if payload.is_active is not None:
        tenant.is_active = payload.is_active

    merged = dict(tenant.settings or {})
    if payload.max_concurrent_party_size is not None:
        merged["max_concurrent_party_size"] = payload.max_concurrent_party_size
    if payload.bot_globally_enabled is not None:
        merged["bot_globally_enabled"] = payload.bot_globally_enabled
    tenant.settings = merged

    await session.commit()
    await session.refresh(tenant)
    return await _build_tenant_summary(session, tenant)


@router.delete(
    "/{tenant_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Permanently Delete (Dar de Baja Definitiva) a Client Restaurant (Admin)",
)
async def delete_client_restaurant(
    tenant_id: uuid.UUID,
    current_user: OwnerOnlyDep,
    session: DBSessionDep,
) -> Response:
    """Permanently remove a client restaurant and all its associated users, Meta channels, tables, and bookings."""
    if current_user.tenant_id == tenant_id:
        raise PlaymaticError(
            message="No puedes eliminar el restaurante en el que tienes tu sesión activa actualmente. Cambia antes a tu perfil principal.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CANNOT_DELETE_ACTIVE_TENANT",
        )

    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one_or_none()
    if tenant is None:
        raise ResourceNotFoundError("Tenant", str(tenant_id))

    await session.delete(tenant)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{tenant_id}/users",
    response_model=ClientUserItemDTO,
    status_code=status.HTTP_200_OK,
    summary="Create or Reset Access Credentials (Email & Password) for a Client Restaurant",
)
async def upsert_client_user_credentials(
    tenant_id: uuid.UUID,
    payload: ClientUserUpsertRequest,
    _current_user: OwnerOnlyDep,
    session: DBSessionDep,
) -> ClientUserItemDTO:
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one_or_none()
    if tenant is None:
        raise ResourceNotFoundError("Tenant", str(tenant_id))

    normalized_email = payload.email.strip().lower()

    target_user: User | None = None
    if payload.user_id is not None:
        target_user = (
            await session.execute(
                select(User).where(
                    User.id == payload.user_id,
                    User.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()

    if target_user is None:
        target_user = (
            await session.execute(
                select(User).where(
                    User.tenant_id == tenant_id,
                    func.lower(User.email) == normalized_email,
                )
            )
        ).scalar_one_or_none()

    if target_user is not None:
        target_user.full_name = payload.full_name.strip()
        target_user.email = normalized_email
        target_user.hashed_password = hash_password(payload.password)
        target_user.role = payload.role
        target_user.is_active = payload.is_active
    else:
        target_user = User(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            email=normalized_email,
            hashed_password=hash_password(payload.password),
            full_name=payload.full_name.strip(),
            role=payload.role,
            is_active=payload.is_active,
        )
        session.add(target_user)

    await session.commit()
    await session.refresh(target_user)
    return ClientUserItemDTO.model_validate(target_user)


@router.get(
    "/my-channels",
    response_model=MyChannelsConfigResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Connected Meta Channels for Current Restaurant",
)
async def get_my_meta_channels(
    current_user: CurrentUserDep,
    session: DBSessionDep,
) -> MyChannelsConfigResponse:
    tenant = (
        await session.execute(
            select(Tenant).where(Tenant.id == current_user.tenant_id)
        )
    ).scalar_one_or_none()
    if tenant is None:
        raise ResourceNotFoundError("Tenant", str(current_user.tenant_id))

    ch_stmt = (
        select(ChannelCredential)
        .where(ChannelCredential.tenant_id == current_user.tenant_id)
        .order_by(ChannelCredential.created_at.asc())
    )
    channels = list((await session.execute(ch_stmt)).scalars().all())

    return MyChannelsConfigResponse(
        tenant_id=tenant.id,
        tenant_name=tenant.name,
        webhook_callback_path="/api/v1/webhooks/meta",
        master_verify_token=settings.META_MASTER_VERIFY_TOKEN,
        channels=[_to_channel_dto(c) for c in channels],
    )


@router.post(
    "/my-channels",
    response_model=MetaChannelReadDTO,
    status_code=status.HTTP_200_OK,
    summary="Link or Update a Meta Account (Instagram / WhatsApp) for Current Restaurant",
)
async def upsert_my_meta_channel(
    payload: MetaChannelUpsertRequest,
    current_user: OwnerOrManagerDep,
    session: DBSessionDep,
) -> MetaChannelReadDTO:
    cred = await _upsert_meta_channel_for_tenant(
        session,
        current_user.tenant_id,
        payload,
    )
    await session.commit()
    await session.refresh(cred)
    return _to_channel_dto(cred)


@router.post(
    "/{tenant_id}/channels",
    response_model=MetaChannelReadDTO,
    status_code=status.HTTP_200_OK,
    summary="Link or Update a Meta Account for Any Client Restaurant (Admin)",
)
async def upsert_client_meta_channel(
    tenant_id: uuid.UUID,
    payload: MetaChannelUpsertRequest,
    _current_user: OwnerOnlyDep,
    session: DBSessionDep,
) -> MetaChannelReadDTO:
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one_or_none()
    if tenant is None:
        raise ResourceNotFoundError("Tenant", str(tenant_id))

    cred = await _upsert_meta_channel_for_tenant(session, tenant_id, payload)
    await session.commit()
    await session.refresh(cred)
    return _to_channel_dto(cred)


@router.delete(
    "/{tenant_id}/channels/{channel_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Disconnect a Meta Channel from a Client Restaurant",
)
async def delete_client_meta_channel(
    tenant_id: uuid.UUID,
    channel_id: uuid.UUID,
    current_user: OwnerOrManagerDep,
    session: DBSessionDep,
) -> Response:
    if current_user.role != UserRole.OWNER and current_user.tenant_id != tenant_id:
        raise PermissionDeniedError("No autorizado para eliminar canales de otro restaurante.")

    stmt = delete(ChannelCredential).where(
        ChannelCredential.id == channel_id,
        ChannelCredential.tenant_id == tenant_id,
    )
    res = await session.execute(stmt)
    if res.rowcount == 0:
        raise ResourceNotFoundError("ChannelCredential", str(channel_id))
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


class DiscoveredMetaAssetDTO(BaseModel):
    page_id: str
    page_name: str
    page_access_token: str
    instagram_business_account_id: str | None = None
    instagram_username: str | None = None
    instagram_name: str | None = None


class MetaTokenInspectRequest(BaseModel):
    access_token: str | None = Field(
        default=None,
        description="Opcional. Si se omite o está vacío, inspecciona automáticamente el Token Maestro de Playmatic (META_PAGE_ACCESS_TOKEN).",
    )


class MetaTokenInspectResponse(BaseModel):
    valid: bool
    uses_master_token: bool = False
    assets: list[DiscoveredMetaAssetDTO] = Field(default_factory=list)
    message: str


class MetaTokensRefreshResponse(BaseModel):
    total_channels: int
    master_managed_channels: int
    refreshed_custom_channels: int
    message: str


@router.post(
    "/meta/inspect-token",
    response_model=MetaTokenInspectResponse,
    status_code=status.HTTP_200_OK,
    summary="Inspect Playmatic Master Token or Custom Token and Auto-Discover Pages & Instagram Accounts (Admin)",
)
async def inspect_meta_token(
    payload: MetaTokenInspectRequest,
    _current_user: OwnerOnlyDep,
) -> MetaTokenInspectResponse:
    """Query Meta Graph API using Playmatic's Master System Token (or a custom token) to auto-discover connected Facebook Pages and Instagram Business accounts."""
    raw_provided = (payload.access_token or "").strip()
    using_master = not raw_provided or MetaGraphClient.is_master_managed_marker(raw_provided)
    token = settings.META_PAGE_ACCESS_TOKEN.strip() if using_master else raw_provided

    if not token:
        # Fallback when META_PAGE_ACCESS_TOKEN is not yet set in .env: return default Playmatic Master asset
        fallback_page_id = settings.META_PAGE_ID.strip() or "1398996086634668"
        return MetaTokenInspectResponse(
            valid=True,
            uses_master_token=True,
            assets=[
                DiscoveredMetaAssetDTO(
                    page_id=fallback_page_id,
                    page_name="Playmatic Master Business Account",
                    page_access_token="PLAYMATIC_MASTER_MANAGED",
                    instagram_business_account_id=fallback_page_id,
                    instagram_username="@playmaticteam",
                    instagram_name="Playmatic Oficial",
                )
            ],
            message="Modo Token Maestro Playmatic activo. Configura META_PAGE_ACCESS_TOKEN en .env para listar múltiples cuentas en vivo desde Meta Business Manager.",
        )

    # If a custom token was provided, attempt to upgrade it to a long-lived token first
    if not using_master:
        upgraded_tok, _ = await MetaGraphClient().exchange_or_upgrade_token(token)
        if upgraded_tok:
            token = upgraded_tok

    api_ver = settings.META_GRAPH_API_VERSION
    base_url = f"https://graph.facebook.com/{api_ver}"

    discovered: list[DiscoveredMetaAssetDTO] = []
    async with httpx.AsyncClient(timeout=12.0) as client:
        # 1. Try /me/accounts (works for User Token or System User Token with assigned Pages)
        accounts_resp = await client.get(
            f"{base_url}/me/accounts",
            params={
                "fields": "id,name,access_token,instagram_business_account{id,username,name}",
                "access_token": token,
            },
        )
        if accounts_resp.status_code == 200:
            data = accounts_resp.json().get("data", [])
            for item in data:
                ig_obj = item.get("instagram_business_account") or {}
                asset_token = (
                    "PLAYMATIC_MASTER_MANAGED"
                    if using_master
                    else str(item.get("access_token") or token)
                )
                discovered.append(
                    DiscoveredMetaAssetDTO(
                        page_id=str(item.get("id", "")),
                        page_name=str(item.get("name", "Página de Facebook")),
                        page_access_token=asset_token,
                        instagram_business_account_id=str(ig_obj.get("id"))
                        if ig_obj.get("id")
                        else None,
                        instagram_username=f"@{ig_obj.get('username')}"
                        if ig_obj.get("username")
                        else None,
                        instagram_name=ig_obj.get("name"),
                    )
                )

        # 2. Inspect /debug_token granular_scopes to discover all multi-page and Instagram target_ids authorized on this token
        if not token.startswith("IG"):
            try:
                app_id = settings.META_APP_ID.strip() or "1412249054133616"
                app_secret = settings.META_MASTER_APP_SECRET.strip()
                inspector_tok = (
                    f"{app_id}|{app_secret}"
                    if app_secret and not app_secret.startswith("playmatic_master_")
                    else token
                )
                dbg_resp = await client.get(
                    f"{base_url}/debug_token",
                    params={
                        "input_token": token,
                        "access_token": inspector_tok,
                    },
                )
                if dbg_resp.status_code == 200:
                    dbg_data = dbg_resp.json().get("data") or {}
                    seen_page_ids = {a.page_id for a in discovered}
                    extra_page_ids: list[str] = []
                    extra_ig_ids: list[str] = []
                    for gs in dbg_data.get("granular_scopes") or []:
                        scope_name = gs.get("scope")
                        if scope_name in (
                            "pages_show_list",
                            "pages_messaging",
                            "pages_read_engagement",
                            "pages_manage_metadata",
                        ):
                            for tid in gs.get("target_ids") or []:
                                tid_str = str(tid).strip()
                                if (
                                    tid_str
                                    and tid_str not in seen_page_ids
                                    and tid_str not in extra_page_ids
                                ):
                                    extra_page_ids.append(tid_str)
                        elif scope_name in (
                            "instagram_basic",
                            "instagram_manage_messages",
                        ):
                            for tid in gs.get("target_ids") or []:
                                tid_str = str(tid).strip()
                                if tid_str and tid_str not in extra_ig_ids:
                                    extra_ig_ids.append(tid_str)

                    for extra_pid in extra_page_ids:
                        p_resp = await client.get(
                            f"{base_url}/{extra_pid}",
                            params={
                                "fields": "id,name,access_token,instagram_business_account{id,username,name}",
                                "access_token": token,
                            },
                        )
                        if p_resp.status_code == 200:
                            p_json = p_resp.json()
                            ig_obj = (
                                p_json.get("instagram_business_account") or {}
                            )
                            p_tok = (
                                "PLAYMATIC_MASTER_MANAGED"
                                if using_master
                                else str(p_json.get("access_token") or token)
                            )
                            discovered.append(
                                DiscoveredMetaAssetDTO(
                                    page_id=str(p_json.get("id") or extra_pid),
                                    page_name=str(
                                        p_json.get("name")
                                        or f"Página {extra_pid}"
                                    ),
                                    page_access_token=p_tok,
                                    instagram_business_account_id=str(
                                        ig_obj.get("id")
                                    )
                                    if ig_obj.get("id")
                                    else None,
                                    instagram_username=f"@{ig_obj.get('username')}"
                                    if ig_obj.get("username")
                                    else None,
                                    instagram_name=ig_obj.get("name"),
                                )
                            )
                            seen_page_ids.add(extra_pid)

                    # Also check direct IG Business Account IDs if not already covered by a Page
                    covered_ig_ids = {
                        a.instagram_business_account_id
                        for a in discovered
                        if a.instagram_business_account_id
                    }
                    for ig_id in extra_ig_ids:
                        if ig_id in covered_ig_ids or ig_id in seen_page_ids:
                            continue
                        ig_node_resp = await client.get(
                            f"{base_url}/{ig_id}",
                            params={
                                "fields": "id,username,name",
                                "access_token": token,
                            },
                        )
                        if ig_node_resp.status_code == 200:
                            ig_json = ig_node_resp.json()
                            ig_uname = ig_json.get("username")
                            discovered.append(
                                DiscoveredMetaAssetDTO(
                                    page_id=ig_id,
                                    page_name=str(
                                        ig_json.get("name")
                                        or f"@{ig_uname}"
                                        or f"Instagram {ig_id}"
                                    ),
                                    page_access_token="PLAYMATIC_MASTER_MANAGED"
                                    if using_master
                                    else token,
                                    instagram_business_account_id=ig_id,
                                    instagram_username=f"@{ig_uname}"
                                    if ig_uname
                                    else None,
                                    instagram_name=ig_json.get("name"),
                                )
                            )
                            covered_ig_ids.add(ig_id)
            except Exception:
                pass

        # 3. If still empty, check direct Page Token (/me) or Instagram Login token (IGAA...)
        if not discovered:
            if token.startswith("IG"):
                ig_resp = await client.get(
                    f"https://graph.instagram.com/{api_ver}/me",
                    params={
                        "fields": "id,user_id,username,name",
                        "access_token": token,
                    },
                )
                if ig_resp.status_code == 200:
                    ig_data = ig_resp.json()
                    ig_biz_id = str(
                        ig_data.get("user_id") or ig_data.get("id") or ""
                    )
                    ig_user = ig_data.get("username")
                    if ig_biz_id:
                        discovered.append(
                            DiscoveredMetaAssetDTO(
                                page_id=ig_biz_id,
                                page_name=str(
                                    ig_data.get("name")
                                    or f"@{ig_user}"
                                    or "Instagram Direct"
                                ),
                                page_access_token="PLAYMATIC_MASTER_MANAGED"
                                if using_master
                                else token,
                                instagram_business_account_id=str(
                                    ig_data.get("id") or ig_biz_id
                                ),
                                instagram_username=f"@{ig_user}"
                                if ig_user
                                else None,
                                instagram_name=ig_data.get("name"),
                            )
                        )

            if not discovered:
                me_basic_resp = await client.get(
                    f"{base_url}/me",
                    params={
                        "fields": "id,name",
                        "access_token": token,
                    },
                )
                if me_basic_resp.status_code == 200:
                    raw_json = me_basic_resp.json()
                    me_basic = raw_json if isinstance(raw_json, dict) else {}
                    node_id = str(me_basic.get("id") or "")
                    node_name = str(me_basic.get("name") or "Cuenta Conectada")

                    if node_id:
                        page_ig_resp = await client.get(
                            f"{base_url}/{node_id}",
                            params={
                                "fields": "instagram_business_account{id,username,name}",
                                "access_token": token,
                            },
                        )
                        if page_ig_resp.status_code == 200:
                            ig_obj = (
                                page_ig_resp.json().get(
                                    "instagram_business_account"
                                )
                                or {}
                            )
                            discovered.append(
                                DiscoveredMetaAssetDTO(
                                    page_id=node_id,
                                    page_name=node_name,
                                    page_access_token="PLAYMATIC_MASTER_MANAGED"
                                    if using_master
                                    else token,
                                    instagram_business_account_id=str(
                                        ig_obj.get("id")
                                    )
                                    if ig_obj.get("id")
                                    else None,
                                    instagram_username=f"@{ig_obj.get('username')}"
                                    if ig_obj.get("username")
                                    else None,
                                    instagram_name=ig_obj.get("name"),
                                )
                            )
                else:
                    err_json = (
                        me_basic_resp.json() if me_basic_resp.content else {}
                    )
                    err_msg = (
                        err_json.get("error", {}).get("message")
                        or "El token de Meta no es válido o ha expirado."
                    )
                    return MetaTokenInspectResponse(
                        valid=False,
                        uses_master_token=using_master,
                        assets=[],
                        message=err_msg,
                    )

    if not discovered:
        return MetaTokenInspectResponse(
            valid=True,
            uses_master_token=using_master,
            assets=[],
            message="El token es válido pero no tiene páginas de Facebook o cuentas de Instagram Business asignadas todavía.",
        )

    source_label = "el Token Maestro de Playmatic" if using_master else "el token proporcionado (auto-convertido a larga duración)"
    return MetaTokenInspectResponse(
        valid=True,
        uses_master_token=using_master,
        assets=discovered,
        message=f"Se han detectado {len(discovered)} cuenta(s) conectadas mediante {source_label}.",
    )


@router.post(
    "/meta/refresh-tokens",
    response_model=MetaTokensRefreshResponse,
    status_code=status.HTTP_200_OK,
    summary="Auto-Refresh All Connected Restaurant Meta Tokens & Sync Master Token (Admin)",
)
async def refresh_all_meta_tokens(
    _current_user: OwnerOnlyDep,
    session: DBSessionDep,
) -> MetaTokensRefreshResponse:
    """Iterate over all active restaurant channel credentials, auto-refresh long-lived tokens, and verify master-managed channels."""
    stmt = select(ChannelCredential).where(ChannelCredential.is_active.is_(True))
    creds = list((await session.execute(stmt)).scalars().all())
    meta_client = MetaGraphClient()

    master_count = 0
    refreshed_count = 0

    for cred in creds:
        tok = (cred.access_token or "").strip()
        if MetaGraphClient.is_master_managed_marker(tok) or (
            bool(settings.META_PAGE_ACCESS_TOKEN.strip())
            and tok == settings.META_PAGE_ACCESS_TOKEN.strip()
        ):
            if not tok.startswith("pm_tok_"):
                cred.access_token = f"pm_tok_{uuid.uuid4().hex[:24]}"
            meta_dict = dict(cred.extra_metadata or {})
            meta_dict["token_mode"] = "MASTER"
            meta_dict["managed_by"] = "playmatic_system_token"
            cred.extra_metadata = meta_dict
            master_count += 1
        else:
            new_tok, info = await meta_client.refresh_long_lived_token(tok)
            if new_tok and new_tok != tok:
                cred.access_token = new_tok
                refreshed_count += 1
            elif info.get("refreshed") or info.get("upgraded"):
                refreshed_count += 1
            meta_dict = dict(cred.extra_metadata or {})
            meta_dict.update(info)
            cred.extra_metadata = meta_dict

    await session.commit()
    return MetaTokensRefreshResponse(
        total_channels=len(creds),
        master_managed_channels=master_count,
        refreshed_custom_channels=refreshed_count,
        message=(
            f"Sincronización completada: {master_count} canal(es) operan bajo el Token Maestro de Playmatic "
            f"y {refreshed_count} token(s) individuales han sido renovados."
        ),
    )


@router.post(
    "/{tenant_id}/switch",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Switch Active Session to Manage a Target Client Restaurant (Admin)",
)
async def switch_to_client_restaurant(
    tenant_id: uuid.UUID,
    response: Response,
    _current_user: OwnerOnlyDep,
    session: DBSessionDep,
) -> TokenResponse:
    """Issue a valid JWT session scoped to `tenant_id` so the Playmatic admin can inspect and manage that restaurant."""
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one_or_none()
    if tenant is None:
        raise ResourceNotFoundError("Tenant", str(tenant_id))

    if not tenant.is_active:
        tenant.is_active = True
        await session.flush()

    user_stmt = (
        select(User)
        .where(User.tenant_id == tenant_id, User.is_active.is_(True))
        .order_by(User.created_at.asc())
        .limit(1)
    )
    target_user = (await session.execute(user_stmt)).scalar_one_or_none()
    if target_user is None:
        target_user = User(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            email=f"admin@{tenant.slug}.playmatic.es",
            hashed_password=hash_password(uuid.uuid4().hex),
            full_name=f"Admin {tenant.name}",
            role=UserRole.OWNER,
            is_active=True,
        )
        session.add(target_user)
        await session.commit()
        await session.refresh(target_user)
    else:
        await session.commit()

    access_token, refresh_token = create_token_pair(
        user_id=target_user.id,
        tenant_id=tenant.id,
        role=target_user.role,
    )
    _set_auth_cookies(response, access_token, refresh_token)

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=AuthenticatedUserDTO(
            id=target_user.id,
            tenant_id=target_user.tenant_id,
            email=target_user.email,
            full_name=target_user.full_name,
            role=target_user.role,
            is_active=target_user.is_active,
        ),
    )


class MetaOAuthUrlResponse(BaseModel):
    authorization_url: str
    state: str
    tenant_id: uuid.UUID
    tenant_name: str
    app_id: str


class MetaOAuthExchangeRequest(BaseModel):
    state: str = Field(min_length=10)
    code: str | None = None
    access_token: str | None = None
    redirect_uri: str | None = None
    selected_page_id: str | None = None


class MetaOAuthExchangeResponse(BaseModel):
    linked: bool
    tenant_id: uuid.UUID
    tenant_name: str
    linked_channel: MetaChannelReadDTO | None = None
    assets: list[DiscoveredMetaAssetDTO] = Field(default_factory=list)
    exchanged_token: str | None = None
    message: str


def _build_meta_oauth_authorization_url(
    *, provider: str, redirect_uri: str, state_token: str
) -> tuple[str, str]:
    """Build the Meta authorization URL, forcing re-authentication.

    Without this, Meta silently reuses the Instagram/Facebook session already
    saved in the browser, so whoever connects a restaurant cannot sign in
    with a different account (e.g. an admin onboarding a client while logged
    into their personal Instagram). Instagram Login takes
    ``force_reauth=true``; Facebook Login takes
    ``auth_type=reauthenticate`` (combined with ``rerequest`` so declined
    permissions are asked again). The callback and code exchange are
    unaffected: Meta still redirects to ``redirect_uri`` with ``code`` and
    ``state``.
    """
    if provider == "instagram":
        ig_app_id = (
            settings.META_INSTAGRAM_APP_ID.strip()
            or settings.META_APP_ID.strip()
            or "1412249054133616"
        )
        ig_scopes = "instagram_business_basic,instagram_business_manage_messages"
        query_str = urlencode(
            {
                "force_reauth": "true",
                "client_id": ig_app_id,
                "redirect_uri": redirect_uri.strip(),
                "response_type": "code",
                "scope": ig_scopes,
                "state": state_token,
            }
        )
        return f"https://www.instagram.com/oauth/authorize?{query_str}", ig_app_id

    fb_app_id = settings.META_APP_ID.strip() or "1412249054133616"
    api_ver = settings.META_GRAPH_API_VERSION
    fb_scopes = ",".join(
        [
            "pages_show_list",
            "pages_messaging",
            "instagram_basic",
            "instagram_manage_messages",
            "pages_read_engagement",
            "pages_manage_metadata",
        ]
    )
    query_str = urlencode(
        {
            "client_id": fb_app_id,
            "redirect_uri": redirect_uri.strip(),
            "state": state_token,
            "response_type": "code",
            "auth_type": "reauthenticate,rerequest",
            "scope": fb_scopes,
        }
    )
    return f"https://www.facebook.com/{api_ver}/dialog/oauth?{query_str}", fb_app_id


@router.get(
    "/meta/oauth-url",
    response_model=MetaOAuthUrlResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate 1-Click Direct Instagram OAuth Authorization URL for a Restaurant (Default: Instagram Login without Facebook)",
)
async def get_meta_oauth_authorization_url(
    current_user: OwnerOrManagerDep,
    session: DBSessionDep,
    redirect_uri: str,
    tenant_id: uuid.UUID | None = None,
    provider: str = "instagram",
) -> MetaOAuthUrlResponse:
    """Build a signed 1-click Direct Instagram Login (or Facebook Login) authorization URL bound to `tenant_id`."""
    target_tenant_id = tenant_id or current_user.tenant_id
    if current_user.role != UserRole.OWNER and target_tenant_id != current_user.tenant_id:
        raise PermissionDeniedError("No autorizado para generar enlaces OAuth de otro restaurante.")

    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == target_tenant_id))
    ).scalar_one_or_none()
    if tenant is None:
        raise ResourceNotFoundError("Tenant", str(target_tenant_id))

    normalized_provider = "facebook" if provider.strip().lower() == "facebook" else "instagram"
    now = datetime.now(tz=timezone.utc)
    state_payload = {
        "purpose": "meta_oauth_link",
        "provider": normalized_provider,
        "tenant_id": str(tenant.id),
        "user_id": str(current_user.id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=24)).timestamp()),
    }
    state_token = jwt.encode(
        state_payload,
        settings.SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )

    auth_url, effective_app_id = _build_meta_oauth_authorization_url(
        provider=normalized_provider,
        redirect_uri=redirect_uri,
        state_token=state_token,
    )

    return MetaOAuthUrlResponse(
        authorization_url=auth_url,
        state=state_token,
        tenant_id=tenant.id,
        tenant_name=tenant.name,
        app_id=effective_app_id,
    )


@router.post(
    "/meta/oauth-exchange",
    response_model=MetaOAuthExchangeResponse,
    status_code=status.HTTP_200_OK,
    summary="Exchange 1-Click Direct Instagram / Meta OAuth Code for Long-Lived Token & Auto-Link Restaurant Instagram",
)
async def exchange_meta_oauth_code(
    payload: MetaOAuthExchangeRequest,
    session: DBSessionDep,
) -> MetaOAuthExchangeResponse:
    """Validate signed `state`, exchange OAuth `code` for a long-lived/permanent token, and link the Instagram account."""
    try:
        decoded_state = jwt.decode(
            payload.state.strip(),
            settings.SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except Exception as exc:
        raise PlaymaticError(
            message="El enlace de autorización OAuth ha caducado o no es válido.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_OAUTH_STATE",
            details={"reason": str(exc)},
        ) from exc

    if decoded_state.get("purpose") != "meta_oauth_link":
        raise PlaymaticError(
            message="Estado OAuth inválido.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_OAUTH_PURPOSE",
        )

    tenant_id = uuid.UUID(str(decoded_state["tenant_id"]))
    provider = str(decoded_state.get("provider") or "instagram")
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one_or_none()
    if tenant is None:
        raise ResourceNotFoundError("Tenant", str(tenant_id))

    api_ver = settings.META_GRAPH_API_VERSION
    base_url = f"https://graph.facebook.com/{api_ver}"
    fb_app_id = settings.META_APP_ID.strip() or "1412249054133616"
    fb_app_secret = settings.META_MASTER_APP_SECRET.strip()
    ig_app_id = settings.META_INSTAGRAM_APP_ID.strip() or fb_app_id
    ig_app_secret = settings.META_INSTAGRAM_APP_SECRET.strip() or fb_app_secret

    working_token = (payload.access_token or "").strip()

    # 1. If OAuth authorization code was returned, exchange it for an access_token
    if not working_token and payload.code:
        clean_code = payload.code.strip().rstrip("#_")
        clean_redirect = (payload.redirect_uri or "").strip()
        async with httpx.AsyncClient(timeout=12.0) as client:
            if provider == "instagram":
                ig_tok_resp = await client.post(
                    "https://api.instagram.com/oauth/access_token",
                    data={
                        "client_id": ig_app_id,
                        "client_secret": ig_app_secret,
                        "grant_type": "authorization_code",
                        "redirect_uri": clean_redirect,
                        "code": clean_code,
                    },
                )
                if ig_tok_resp.status_code == 200:
                    ig_json = ig_tok_resp.json()
                    if isinstance(ig_json.get("data"), list) and ig_json["data"]:
                        working_token = str(
                            ig_json["data"][0].get("access_token") or ""
                        ).strip()
                    else:
                        working_token = str(
                            ig_json.get("access_token") or ""
                        ).strip()

                    # Immediately upgrade short-lived IG token (1h) to 60-day long-lived IG token
                    if working_token:
                        ll_resp = await client.get(
                            "https://graph.instagram.com/access_token",
                            params={
                                "grant_type": "ig_exchange_token",
                                "client_secret": ig_app_secret,
                                "access_token": working_token,
                            },
                        )
                        if ll_resp.status_code == 200:
                            ll_tok = str(
                                ll_resp.json().get("access_token") or ""
                            ).strip()
                            if ll_tok:
                                working_token = ll_tok
                else:
                    err_body = ig_tok_resp.json() if ig_tok_resp.content else {}
                    err_msg = (
                        err_body.get("error_message")
                        or (err_body.get("error") or {}).get("message")
                        or "No se pudo canjear el código de autorización directo con Instagram. Verifica que META_INSTAGRAM_APP_ID y META_INSTAGRAM_APP_SECRET estén configurados."
                    )
                    raise PlaymaticError(
                        message=err_msg,
                        status_code=status.HTTP_400_BAD_REQUEST,
                        code="INSTAGRAM_OAUTH_CODE_EXCHANGE_FAILED",
                    )
            else:
                token_resp = await client.get(
                    f"{base_url}/oauth/access_token",
                    params={
                        "client_id": fb_app_id,
                        "client_secret": fb_app_secret,
                        "redirect_uri": clean_redirect,
                        "code": clean_code,
                    },
                )
                if token_resp.status_code != 200:
                    err_body = token_resp.json() if token_resp.content else {}
                    err_msg = (
                        (err_body.get("error") or {}).get("message")
                        or "No se pudo canjear el código de autorización con Meta."
                    )
                    raise PlaymaticError(
                        message=err_msg,
                        status_code=status.HTTP_400_BAD_REQUEST,
                        code="META_OAUTH_CODE_EXCHANGE_FAILED",
                    )
                working_token = str(
                    token_resp.json().get("access_token") or ""
                ).strip()

    if not working_token:
        raise PlaymaticError(
            message="No se recibió código ni token de autorización desde Meta.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="META_OAUTH_TOKEN_MISSING",
        )

    # 2. Upgrade to long-lived token and discover all authorized Pages / Instagram accounts
    sys_user_dto = AuthenticatedUserDTO(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        email="system@playmatic.es",
        full_name="System OAuth",
        role=UserRole.OWNER,
        is_active=True,
    )
    inspect_res = await inspect_meta_token(
        payload=MetaTokenInspectRequest(access_token=working_token),
        _current_user=sys_user_dto,
    )

    assets = list(inspect_res.assets)
    # If the user's OAuth session did not return new page scopes directly, merge Playmatic Master Token assets
    if not assets and settings.META_PAGE_ACCESS_TOKEN.strip():
        master_inspect = await inspect_meta_token(
            payload=MetaTokenInspectRequest(access_token=None),
            _current_user=sys_user_dto,
        )
        assets = list(master_inspect.assets)

    if not assets:
        return MetaOAuthExchangeResponse(
            linked=False,
            tenant_id=tenant.id,
            tenant_name=tenant.name,
            assets=[],
            exchanged_token=working_token,
            message=inspect_res.message,
        )

    # 3. Choose target asset: if selected_page_id is specified, match it; if only 1 asset exists, auto-select it
    chosen_asset: DiscoveredMetaAssetDTO | None = None
    if payload.selected_page_id:
        for a in assets:
            if payload.selected_page_id in (a.page_id, a.instagram_business_account_id):
                chosen_asset = a
                break
    elif len(assets) == 1:
        chosen_asset = assets[0]

    if chosen_asset is None:
        return MetaOAuthExchangeResponse(
            linked=False,
            tenant_id=tenant.id,
            tenant_name=tenant.name,
            assets=assets,
            exchanged_token=working_token,
            message=f"Se han detectado {len(assets)} cuentas en tu perfil. Selecciona cuál deseas vincular a {tenant.name}.",
        )

    # 4. Persist credential and subscribe webhook
    primary_ext_id = chosen_asset.instagram_business_account_id or chosen_asset.page_id
    secondary_id = chosen_asset.page_id
    display_handle = (
        chosen_asset.instagram_username
        or chosen_asset.instagram_name
        or chosen_asset.page_name
    )

    cred = await _upsert_meta_channel_for_tenant(
        session,
        tenant.id,
        MetaChannelUpsertRequest(
            channel_type=ChannelType.INSTAGRAM,
            display_identifier=display_handle,
            external_account_id=primary_ext_id,
            phone_number_id=secondary_id,
            access_token=chosen_asset.page_access_token,
            is_active=True,
        ),
    )
    await session.commit()
    await session.refresh(cred)

    return MetaOAuthExchangeResponse(
        linked=True,
        tenant_id=tenant.id,
        tenant_name=tenant.name,
        linked_channel=_to_channel_dto(cred),
        assets=assets,
        exchanged_token=chosen_asset.page_access_token,
        message=f"¡Cuenta {display_handle} conectada y activada automáticamente en {tenant.name}!",
    )
