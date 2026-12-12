from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm.attributes import flag_modified

from app.api.deps import CurrentUserDep, DBSessionDep, require_roles
from app.core.exceptions import PlaymaticError, ResourceNotFoundError
from app.domain.enums import UserRole
from app.domain.models.conversation import Conversation
from app.domain.models.reservation import (
    DiningArea,
    OperatingHours,
    RestaurantTable,
)
from app.repositories.reservation_repository import ReservationRepository
from app.schemas.auth import AuthenticatedUserDTO
from app.schemas.dashboard import (
    DiningAreaCreateRequest,
    DiningAreaRead,
    DiningAreaUpdateRequest,
    OperatingHoursRead,
    OperatingHoursUpsertItem,
    RestaurantTableCreateRequest,
    RestaurantTableRead,
    RestaurantTableUpdateRequest,
    TenantSettingsUpdateRequest,
)
from app.schemas.tenant import TenantRead
from app.services.agent_service import invalidate_tenant_business_cache

router = APIRouter(
    prefix="/dashboard/settings",
    tags=["Dashboard - Restaurant Settings & Layout"],
)

OwnerOrManagerDep = Annotated[
    AuthenticatedUserDTO,
    Depends(require_roles([UserRole.OWNER, UserRole.MANAGER])),
]


@router.get(
    "/tenant",
    response_model=TenantRead,
    status_code=status.HTTP_200_OK,
    summary="Get Current Tenant Profile, Settings JSONB, and System Prompt",
)
async def get_tenant_settings(
    current_user: CurrentUserDep,
    session: DBSessionDep,
) -> TenantRead:
    """Return the authenticated user's Tenant configuration."""
    repo = ReservationRepository(session)
    tenant = await repo.get_tenant(current_user.tenant_id)
    if tenant is None:
        raise ResourceNotFoundError("Tenant", str(current_user.tenant_id))
    return TenantRead.model_validate(tenant)


@router.patch(
    "/tenant",
    response_model=TenantRead,
    status_code=status.HTTP_200_OK,
    summary="Update Tenant Settings, Timezone, and Custom AI System Prompt (OWNER/MANAGER)",
)
async def update_tenant_settings(
    payload: TenantSettingsUpdateRequest,
    current_user: OwnerOrManagerDep,
    session: DBSessionDep,
) -> TenantRead:
    """Update Tenant operational configuration and `system_prompt_override`."""
    repo = ReservationRepository(session)
    tenant = await repo.get_tenant(current_user.tenant_id, for_update=True)
    if tenant is None:
        raise ResourceNotFoundError("Tenant", str(current_user.tenant_id))

    if payload.name is not None:
        tenant.name = payload.name.strip()
    if payload.timezone is not None:
        tenant.timezone = payload.timezone.strip()
    if payload.contact_email is not None:
        tenant.contact_email = payload.contact_email.strip()
    if payload.contact_phone is not None:
        tenant.contact_phone = payload.contact_phone.strip()
    if "system_prompt_override" in payload.model_fields_set:
        tenant.system_prompt_override = payload.system_prompt_override
    if payload.settings is not None:
        merged_settings = dict(tenant.settings or {})
        merged_settings.update(payload.settings)
        tenant.settings = merged_settings
        flag_modified(tenant, "settings")

    # Reset cached LLM interaction session IDs on active conversations so newly added dishes take effect immediately
    conv_stmt = select(Conversation).where(
        Conversation.tenant_id == current_user.tenant_id
    )
    conv_rows = (await session.execute(conv_stmt)).scalars().all()
    for conv in conv_rows:
        if conv.context_state and "last_interaction_id" in conv.context_state:
            next_ctx = dict(conv.context_state)
            next_ctx.pop("last_interaction_id", None)
            conv.context_state = next_ctx
            flag_modified(conv, "context_state")

    await session.commit()
    await session.refresh(tenant)
    invalidate_tenant_business_cache(current_user.tenant_id)
    return TenantRead.model_validate(tenant)


@router.get(
    "/operating-hours",
    response_model=list[OperatingHoursRead],
    status_code=status.HTTP_200_OK,
    summary="List Weekly Operating Hours for the Tenant",
)
async def list_operating_hours(
    current_user: CurrentUserDep,
    session: DBSessionDep,
) -> list[OperatingHoursRead]:
    """List all weekly operating shifts configured for `current_user.tenant_id`."""
    repo = ReservationRepository(session)
    hours = await repo.list_all_operating_hours(current_user.tenant_id)
    return [OperatingHoursRead.model_validate(h) for h in hours]


@router.put(
    "/operating-hours",
    response_model=list[OperatingHoursRead],
    status_code=status.HTTP_200_OK,
    summary="Upsert Weekly Operating Hours Shifts for the Tenant (OWNER/MANAGER)",
)
async def upsert_operating_hours(
    items: list[OperatingHoursUpsertItem],
    current_user: OwnerOrManagerDep,
    session: DBSessionDep,
) -> list[OperatingHoursRead]:
    """Upsert operating hours by `(tenant_id, day_of_week, shift_name)`."""
    for item in items:
        insert_stmt = pg_insert(OperatingHours).values(
            id=uuid.uuid4(),
            tenant_id=current_user.tenant_id,
            day_of_week=item.day_of_week,
            shift_name=item.shift_name.strip(),
            open_time=item.open_time,
            close_time=item.close_time,
            is_closed=item.is_closed,
        )
        upsert_stmt = insert_stmt.on_conflict_do_update(
            constraint="uq_operating_hours_tenant_day_shift",
            set_={
                "open_time": item.open_time,
                "close_time": item.close_time,
                "is_closed": item.is_closed,
            },
        )
        await session.execute(upsert_stmt)

    await session.commit()
    repo = ReservationRepository(session)
    updated_hours = await repo.list_all_operating_hours(current_user.tenant_id)
    return [OperatingHoursRead.model_validate(h) for h in updated_hours]


@router.delete(
    "/operating-hours/{hours_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an Operating Hours Shift (OWNER/MANAGER)",
)
async def delete_operating_hours(
    hours_id: uuid.UUID,
    current_user: OwnerOrManagerDep,
    session: DBSessionDep,
) -> Response:
    """Delete an OperatingHours record scoped strictly to `current_user.tenant_id`."""
    stmt = delete(OperatingHours).where(
        OperatingHours.id == hours_id,
        OperatingHours.tenant_id == current_user.tenant_id,
    )
    result = await session.execute(stmt)
    if result.rowcount == 0:
        raise ResourceNotFoundError("OperatingHours", str(hours_id))
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/areas",
    response_model=list[DiningAreaRead],
    status_code=status.HTTP_200_OK,
    summary="List All Dining Areas for the Tenant",
)
async def list_dining_areas(
    current_user: CurrentUserDep,
    session: DBSessionDep,
) -> list[DiningAreaRead]:
    """List dining areas (e.g. Terraza, Salón Principal) for `current_user.tenant_id`."""
    repo = ReservationRepository(session)
    areas = await repo.list_all_dining_areas(current_user.tenant_id)
    return [DiningAreaRead.model_validate(a) for a in areas]


@router.post(
    "/areas",
    response_model=DiningAreaRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a New Dining Area (OWNER/MANAGER)",
)
async def create_dining_area(
    payload: DiningAreaCreateRequest,
    current_user: OwnerOrManagerDep,
    session: DBSessionDep,
) -> DiningAreaRead:
    """Create a DiningArea scoped to `current_user.tenant_id`."""
    repo = ReservationRepository(session)
    existing = await repo.resolve_area_by_name(current_user.tenant_id, payload.name)
    if existing is not None:
        raise PlaymaticError(
            message=f"DiningArea '{payload.name}' already exists for this tenant.",
            status_code=status.HTTP_409_CONFLICT,
            code="DINING_AREA_ALREADY_EXISTS",
        )

    area = DiningArea(
        id=uuid.uuid4(),
        tenant_id=current_user.tenant_id,
        name=payload.name.strip(),
        description=payload.description,
        max_capacity=payload.max_capacity,
        is_active=payload.is_active,
    )
    session.add(area)
    await session.commit()
    await session.refresh(area)
    return DiningAreaRead.model_validate(area)


@router.patch(
    "/areas/{area_id}",
    response_model=DiningAreaRead,
    status_code=status.HTTP_200_OK,
    summary="Update a Dining Area (OWNER/MANAGER)",
)
async def update_dining_area(
    area_id: uuid.UUID,
    payload: DiningAreaUpdateRequest,
    current_user: OwnerOrManagerDep,
    session: DBSessionDep,
) -> DiningAreaRead:
    """Update a DiningArea strictly owned by `current_user.tenant_id`."""
    repo = ReservationRepository(session)
    area = await repo.get_dining_area_by_id(
        tenant_id=current_user.tenant_id,
        area_id=area_id,
    )
    if area is None:
        raise ResourceNotFoundError("DiningArea", str(area_id))

    if payload.name is not None:
        area.name = payload.name.strip()
    if "description" in payload.model_fields_set:
        area.description = payload.description
    if "max_capacity" in payload.model_fields_set:
        area.max_capacity = payload.max_capacity
    if payload.is_active is not None:
        area.is_active = payload.is_active

    await session.commit()
    await session.refresh(area)
    return DiningAreaRead.model_validate(area)


@router.get(
    "/tables",
    response_model=list[RestaurantTableRead],
    status_code=status.HTTP_200_OK,
    summary="List Restaurant Tables for the Tenant",
)
async def list_tables(
    current_user: CurrentUserDep,
    session: DBSessionDep,
    area_id: uuid.UUID | None = None,
) -> list[RestaurantTableRead]:
    """List physical tables scoped to `current_user.tenant_id`."""
    repo = ReservationRepository(session)
    tables = await repo.list_all_tables(current_user.tenant_id, area_id=area_id)
    return [RestaurantTableRead.model_validate(t) for t in tables]


@router.post(
    "/tables",
    response_model=RestaurantTableRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a New Restaurant Table (OWNER/MANAGER)",
)
async def create_table(
    payload: RestaurantTableCreateRequest,
    current_user: OwnerOrManagerDep,
    session: DBSessionDep,
) -> RestaurantTableRead:
    """Create a physical table within a DiningArea belonging to `current_user.tenant_id`."""
    if payload.capacity_max < payload.capacity_min:
        raise PlaymaticError(
            message="capacity_max must be greater than or equal to capacity_min.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="INVALID_CAPACITY_RANGE",
        )

    repo = ReservationRepository(session)
    area = await repo.get_dining_area_by_id(
        tenant_id=current_user.tenant_id,
        area_id=payload.area_id,
    )
    if area is None:
        raise ResourceNotFoundError("DiningArea", str(payload.area_id))

    table = RestaurantTable(
        id=uuid.uuid4(),
        tenant_id=current_user.tenant_id,
        area_id=area.id,
        table_number=payload.table_number.strip(),
        capacity_min=payload.capacity_min,
        capacity_max=payload.capacity_max,
        is_combinable=payload.is_combinable,
        is_active=payload.is_active,
    )
    session.add(table)
    await session.commit()
    await session.refresh(table)
    return RestaurantTableRead.model_validate(table)


@router.patch(
    "/tables/{table_id}",
    response_model=RestaurantTableRead,
    status_code=status.HTTP_200_OK,
    summary="Update a Restaurant Table (OWNER/MANAGER)",
)
async def update_table(
    table_id: uuid.UUID,
    payload: RestaurantTableUpdateRequest,
    current_user: OwnerOrManagerDep,
    session: DBSessionDep,
) -> RestaurantTableRead:
    """Update a RestaurantTable strictly scoped to `current_user.tenant_id`."""
    repo = ReservationRepository(session)
    table = await repo.get_table_by_id(
        tenant_id=current_user.tenant_id,
        table_id=table_id,
    )
    if table is None:
        raise ResourceNotFoundError("RestaurantTable", str(table_id))

    if payload.area_id is not None:
        area = await repo.get_dining_area_by_id(
            tenant_id=current_user.tenant_id,
            area_id=payload.area_id,
        )
        if area is None:
            raise ResourceNotFoundError("DiningArea", str(payload.area_id))
        table.area_id = area.id

    if payload.table_number is not None:
        table.table_number = payload.table_number.strip()
    if payload.capacity_min is not None:
        table.capacity_min = payload.capacity_min
    if payload.capacity_max is not None:
        table.capacity_max = payload.capacity_max
    if table.capacity_max < table.capacity_min:
        raise PlaymaticError(
            message="capacity_max must be greater than or equal to capacity_min.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="INVALID_CAPACITY_RANGE",
        )
    if payload.is_combinable is not None:
        table.is_combinable = payload.is_combinable
    if payload.is_active is not None:
        table.is_active = payload.is_active

    await session.commit()
    await session.refresh(table)
    return RestaurantTableRead.model_validate(table)
