import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.domain.enums import ChannelType
from app.domain.models.channel_credential import ChannelCredential
from app.domain.models.tenant import Tenant
from app.schemas.tenant import ChannelCredentialLookupDTO


class ChannelCredentialRepository:
    """Repository for resolving tenant channel credentials and custom Meta secrets."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_active_by_verify_token(self, verify_token: str) -> ChannelCredential | None:
        """Find an active ChannelCredential matching a custom verify_token."""
        stmt = (
            select(ChannelCredential)
            .join(Tenant, Tenant.id == ChannelCredential.tenant_id)
            .where(
                ChannelCredential.verify_token == verify_token,
                ChannelCredential.is_active.is_(True),
                Tenant.is_active.is_(True),
            )
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def resolve_lookup_dto(
        self,
        *,
        channel_type: ChannelType,
        external_account_id: str,
        phone_number_id: str | None = None,
    ) -> ChannelCredentialLookupDTO | None:
        """Resolve an active tenant channel credential by Meta account/phone identifiers.

        If `phone_number_id` is provided (WhatsApp), matches either the exact `phone_number_id`
        or falls back to a credential registered at the WABA `external_account_id` level.
        """
        conditions = [
            ChannelCredential.channel_type == channel_type,
            ChannelCredential.is_active.is_(True),
            Tenant.is_active.is_(True),
        ]

        if phone_number_id:
            conditions.append(
                or_(
                    ChannelCredential.phone_number_id == phone_number_id,
                    ChannelCredential.external_account_id == phone_number_id,
                    ChannelCredential.external_account_id == external_account_id,
                    ChannelCredential.phone_number_id == external_account_id,
                )
            )
        else:
            conditions.append(
                or_(
                    ChannelCredential.external_account_id == external_account_id,
                    ChannelCredential.phone_number_id == external_account_id,
                )
            )

        stmt = (
            select(ChannelCredential)
            .join(Tenant, Tenant.id == ChannelCredential.tenant_id)
            .where(*conditions)
            .order_by(ChannelCredential.phone_number_id.desc().nulls_last())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        record = result.scalar_one_or_none()
        if record is None:
            return None

        return ChannelCredentialLookupDTO(
            credential_id=record.id,
            tenant_id=record.tenant_id,
            channel_type=record.channel_type,
            external_account_id=record.external_account_id,
            phone_number_id=record.phone_number_id,
            app_secret=record.app_secret,
            verify_token=record.verify_token,
            is_active=record.is_active,
        )

    async def get_by_id(
        self,
        *,
        tenant_id: uuid.UUID,
        credential_id: uuid.UUID,
    ) -> ChannelCredential | None:
        """Fetch full ChannelCredential including access_token for outbound messaging."""
        stmt = select(ChannelCredential).where(
            ChannelCredential.id == credential_id,
            ChannelCredential.tenant_id == tenant_id,
            ChannelCredential.is_active.is_(True),
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def resolve_or_create_fallback_credential(
        self,
        *,
        channel_type: ChannelType,
        external_account_id: str,
        phone_number_id: str | None = None,
    ) -> ChannelCredentialLookupDTO | None:
        """Resolve an existing active tenant (or create default Playmatic tenant) and bind a fallback ChannelCredential.

        Used when `META_PAGE_ACCESS_TOKEN` is configured in `.env` so live Instagram/WhatsApp
        DMs to `@playmaticteam` work immediately even before manual multi-tenant onboarding.
        """
        tenant_stmt = (
            select(Tenant)
            .where(Tenant.is_active.is_(True))
            .order_by(Tenant.created_at.asc())
            .limit(1)
        )
        tenant = (await self._session.execute(tenant_stmt)).scalar_one_or_none()

        if tenant is None:
            tenant = Tenant(
                id=uuid.uuid4(),
                name="Playmatic Demo Restaurant (@playmaticteam)",
                slug="playmatic-default",
                timezone="Europe/Madrid",
                contact_email="info@playmatic.es",
                contact_phone="+34951000000",
                is_active=True,
                settings={
                    "auto_assign_tables": True,
                    "default_reservation_duration_minutes": 90,
                    "turnover_buffer_minutes": 15,
                    "max_concurrent_party_size": 50,
                },
            )
            self._session.add(tenant)
            await self._session.flush()

        fallback_token = settings.META_PAGE_ACCESS_TOKEN or "META_PAGE_ACCESS_TOKEN_NOT_SET"
        new_cred = ChannelCredential(
            id=uuid.uuid4(),
            tenant_id=tenant.id,
            channel_type=channel_type,
            external_account_id=external_account_id,
            phone_number_id=phone_number_id,
            access_token=fallback_token,
            app_secret=None,
            verify_token=None,
            is_active=True,
        )
        self._session.add(new_cred)
        await self._session.flush()

        return ChannelCredentialLookupDTO(
            credential_id=new_cred.id,
            tenant_id=tenant.id,
            channel_type=new_cred.channel_type,
            external_account_id=new_cred.external_account_id,
            phone_number_id=new_cred.phone_number_id,
            app_secret=new_cred.app_secret,
            verify_token=new_cred.verify_token,
            is_active=new_cred.is_active,
        )

