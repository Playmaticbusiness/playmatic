from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import (
    ArqPoolDep,
    CurrentUserDep,
    DBSessionDep,
    EventPublisherDep,
    require_roles,
)
from app.core.exceptions import ResourceNotFoundError
from app.domain.enums import ReservationStatus, UserRole
from app.repositories.reservation_repository import ReservationRepository
from app.schemas.auth import AuthenticatedUserDTO
from app.schemas.dashboard import (
    DashboardReservationCreateRequest,
    DashboardReservationUpdateRequest,
    PaginatedReservationsResponse,
)
from app.schemas.reservation import ReservationCreateCommand, ReservationRead
from app.services.notification_service import NotificationService
from app.services.reservation_service import ReservationService

router = APIRouter(
    prefix="/dashboard/reservations",
    tags=["Dashboard - Reservations"],
)


def _resolve_tz(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("Europe/Madrid")


@router.get(
    "",
    response_model=PaginatedReservationsResponse,
    status_code=status.HTTP_200_OK,
    summary="List Tenant Reservations Filtered by Date, Status, and Dining Area",
)
async def list_reservations(
    current_user: CurrentUserDep,
    session: DBSessionDep,
    target_date: date | None = Query(
        default=None,
        description="Filter reservations falling on this local date (YYYY-MM-DD) in tenant timezone.",
    ),
    reservation_status: ReservationStatus | None = Query(default=None, alias="status"),
    area_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> PaginatedReservationsResponse:
    """Return paginated reservations strictly scoped to `current_user.tenant_id`."""
    repo = ReservationRepository(session)
    tenant = await repo.get_tenant(current_user.tenant_id)
    tz = _resolve_tz(tenant.timezone if tenant else "Europe/Madrid")

    window_start: datetime | None = None
    window_end: datetime | None = None
    if target_date is not None:
        local_start = datetime.combine(target_date, time.min, tzinfo=tz)
        local_end = local_start + timedelta(days=1)
        window_start = local_start.astimezone(timezone.utc)
        window_end = local_end.astimezone(timezone.utc)

    total, records = await repo.list_reservations_filtered(
        tenant_id=current_user.tenant_id,
        window_start=window_start,
        window_end=window_end,
        status=reservation_status,
        area_id=area_id,
        limit=limit,
        offset=offset,
    )

    items = [
        ReservationRead(
            id=r.id,
            tenant_id=r.tenant_id,
            conversation_id=r.conversation_id,
            table_id=r.table_id,
            table_number=r.table.table_number if r.table else None,
            area_name=(
                r.table.dining_area.name
                if r.table and r.table.dining_area
                else None
            ),
            customer_name=r.customer_name,
            customer_phone=r.customer_phone,
            customer_email=r.customer_email,
            party_size=r.party_size,
            reservation_time=r.reservation_time,
            duration_minutes=r.duration_minutes,
            status=r.status,
            special_requests=r.special_requests,
            created_at=r.created_at,
        )
        for r in records
    ]

    return PaginatedReservationsResponse(
        total=total,
        limit=limit,
        offset=offset,
        target_date=target_date,
        items=items,
    )


@router.post(
    "",
    response_model=ReservationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a Manual Reservation Atomically from Reception",
)
async def create_manual_reservation(
    payload: DashboardReservationCreateRequest,
    current_user: CurrentUserDep,
    session: DBSessionDep,
    arq_pool: ArqPoolDep,
) -> ReservationRead:
    """Create a manual reservation using `ReservationService.create_reservation_atomic` and enqueue Brevo confirmation."""
    service = ReservationService(session)
    cmd = ReservationCreateCommand(
        conversation_id=None,
        customer_name=payload.customer_name,
        customer_phone=payload.customer_phone,
        customer_email=payload.customer_email,
        party_size=payload.party_size,
        reservation_time=payload.reservation_time,
        duration_minutes=payload.duration_minutes,
        area_id=payload.area_id,
        table_id=payload.table_id,
        special_requests=payload.special_requests,
    )
    created = await service.create_reservation_atomic(
        tenant_id=current_user.tenant_id,
        reservation_data=cmd,
    )

    repo = ReservationRepository(session)
    tenant = await repo.get_tenant(current_user.tenant_id)
    await session.commit()

    if tenant is not None:
        tz = _resolve_tz(tenant.timezone)
        notif_email = tenant.settings.get("notification_email") or tenant.contact_email
        email_payload = NotificationService.build_reservation_confirmation_payload(
            tenant_id=tenant.id,
            restaurant_name=tenant.name,
            notification_email=notif_email,
            reservation_id=created.id,
            customer_name=created.customer_name,
            customer_phone=created.customer_phone,
            customer_email=created.customer_email,
            party_size=created.party_size,
            reservation_time_utc=created.reservation_time,
            reservation_time_local_str=created.reservation_time.astimezone(tz).strftime(
                "%Y-%m-%d %H:%M"
            ),
            duration_minutes=created.duration_minutes,
            table_number=created.table_number,
            area_name=created.area_name,
            special_requests=created.special_requests,
        )
        if email_payload is not None:
            await arq_pool.enqueue_job(
                "dispatch_transactional_email",
                email_payload.model_dump(mode="json"),
            )

    return created


@router.patch(
    "/{reservation_id}",
    response_model=ReservationRead,
    status_code=status.HTTP_200_OK,
    summary="Update Reservation Status, Reassign Table, or Edit Notes",
)
async def update_reservation(
    reservation_id: uuid.UUID,
    payload: DashboardReservationUpdateRequest,
    session: DBSessionDep,
    event_publisher: EventPublisherDep,
    current_user: Annotated[
        AuthenticatedUserDTO,
        Depends(require_roles([UserRole.OWNER, UserRole.MANAGER, UserRole.STAFF])),
    ],
) -> ReservationRead:
    """Modify reservation status (`COMPLETED`, `CANCELLED`, `NO_SHOW`) or reassign table within the user's tenant."""
    repo = ReservationRepository(session)
    reservation = await repo.get_reservation_by_id(
        tenant_id=current_user.tenant_id,
        reservation_id=reservation_id,
    )
    if reservation is None:
        raise ResourceNotFoundError("Reservation", str(reservation_id))

    if payload.table_id is not None and payload.table_id != reservation.table_id:
        target_table = await repo.get_table_by_id(
            tenant_id=current_user.tenant_id,
            table_id=payload.table_id,
        )
        if target_table is None:
            raise ResourceNotFoundError("RestaurantTable", str(payload.table_id))

        effective_party_size = payload.party_size or reservation.party_size
        if not (target_table.capacity_min <= effective_party_size <= target_table.capacity_max):
            from app.core.exceptions import ReservationConflictError

            raise ReservationConflictError(
                message=(
                    f"La mesa {target_table.table_number} (capacidad {target_table.capacity_min}-"
                    f"{target_table.capacity_max}) no es compatible con {effective_party_size} comensales."
                ),
                code="TABLE_CAPACITY_MISMATCH",
            )

        # Verify target table has no overlapping active reservations in the slot window
        window_reservations = await repo.list_reservations_in_window(
            tenant_id=current_user.tenant_id,
            window_start=reservation.reservation_time - timedelta(hours=6),
            window_end=reservation.reservation_time + timedelta(hours=6),
        )
        new_start = reservation.reservation_time
        new_end = new_start + timedelta(minutes=reservation.duration_minutes)
        for existing in window_reservations:
            if existing.id == reservation.id or existing.table_id != target_table.id:
                continue
            if ReservationService._intervals_overlap(
                new_start=new_start,
                new_end=new_end,
                existing_reservation=existing,
            ):
                from app.core.exceptions import ReservationConflictError

                raise ReservationConflictError(
                    message=f"La mesa {target_table.table_number} ya está ocupada en esa franja horaria.",
                    code="TABLE_ALREADY_OCCUPIED",
                )

        reservation.table_id = target_table.id
        reservation.table = target_table

    if payload.status is not None:
        reservation.status = payload.status
    if payload.party_size is not None:
        reservation.party_size = payload.party_size
    if payload.special_requests is not None:
        reservation.special_requests = payload.special_requests

    await session.commit()
    await session.refresh(reservation)

    updated_dto = ReservationRead(
        id=reservation.id,
        tenant_id=reservation.tenant_id,
        conversation_id=reservation.conversation_id,
        table_id=reservation.table_id,
        table_number=reservation.table.table_number if reservation.table else None,
        area_name=(
            reservation.table.dining_area.name
            if reservation.table and reservation.table.dining_area
            else None
        ),
        customer_name=reservation.customer_name,
        customer_phone=reservation.customer_phone,
        customer_email=reservation.customer_email,
        party_size=reservation.party_size,
        reservation_time=reservation.reservation_time,
        duration_minutes=reservation.duration_minutes,
        status=reservation.status,
        special_requests=reservation.special_requests,
        created_at=reservation.created_at,
    )

    await event_publisher.publish_reservation_status_updated(
        tenant_id=current_user.tenant_id,
        reservation=updated_dto.model_dump(mode="json"),
    )

    return updated_dto
