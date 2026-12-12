from datetime import datetime, timedelta, timezone
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUserDep, DBSessionDep
from app.core.config import settings
from app.core.exceptions import ResourceNotFoundError
from app.domain.models.reservation import Reservation
from app.repositories.reservation_repository import ReservationRepository
from app.schemas.dashboard import (
    DiningAreaRead,
    FloorPlanSummaryStats,
    TableLiveStatusItem,
    TableLiveStatusResponse,
    TableOccupancyState,
)
from app.schemas.reservation import ReservationRead
from app.services.reservation_service import ReservationService

router = APIRouter(
    prefix="/dashboard/tables",
    tags=["Dashboard - Interactive Floor Plan"],
)


def _resolve_tz(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("Europe/Madrid")


def _ensure_utc(dt: datetime, *, default_tz: ZoneInfo) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=default_tz)
    return dt.astimezone(timezone.utc)


def _to_reservation_read(
    r: Reservation,
    *,
    table_number: str | None = None,
    area_name: str | None = None,
) -> ReservationRead:
    return ReservationRead(
        id=r.id,
        tenant_id=r.tenant_id,
        conversation_id=r.conversation_id,
        table_id=r.table_id,
        table_number=table_number or (r.table.table_number if r.table else None),
        area_name=area_name
        or (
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


@router.get(
    "/live-status",
    response_model=TableLiveStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Consolidated Live Floor Plan Status for All Tables by Shift and Timestamp",
)
@router.get(
    "/status",
    response_model=TableLiveStatusResponse,
    status_code=status.HTTP_200_OK,
    include_in_schema=False,
)
async def get_tables_live_status(
    current_user: CurrentUserDep,
    session: DBSessionDep,
    target_datetime: datetime | None = Query(
        default=None,
        description="Target timestamp (ISO-8601) to evaluate table occupancy. Defaults to current time (now).",
    ),
    area_id: uuid.UUID | None = Query(
        default=None,
        description="Optional DiningArea UUID filter.",
    ),
    lookahead_minutes: int = Query(
        default=150,
        ge=15,
        le=720,
        description="Lookahead window in minutes to mark tables with upcoming bookings as RESERVED.",
    ),
) -> TableLiveStatusResponse:
    """Compute real-time floor plan state (`VACANT`, `RESERVED`, `OCCUPIED`, `INACTIVE`) for each table."""
    repo = ReservationRepository(session)
    tenant = await repo.get_tenant(current_user.tenant_id)
    if tenant is None:
        raise ResourceNotFoundError("Tenant", str(current_user.tenant_id))

    tz = _resolve_tz(tenant.timezone)
    target_utc = (
        _ensure_utc(target_datetime, default_tz=tz)
        if target_datetime is not None
        else datetime.now(tz=timezone.utc)
    )
    target_local = target_utc.astimezone(tz)

    default_duration = int(
        tenant.settings.get(
            "default_reservation_duration_minutes",
            settings.DEFAULT_RESERVATION_DURATION_MINUTES,
        )
    )

    res_service = ReservationService(session)
    matching_shift = await res_service._find_matching_shift(
        tenant_id=current_user.tenant_id,
        target_local=target_local,
        duration_minutes=default_duration,
    )

    areas = await repo.list_all_dining_areas(current_user.tenant_id)
    tables = await repo.list_all_tables(current_user.tenant_id, area_id=area_id)

    window_start = target_utc - timedelta(hours=6)
    window_end = target_utc + timedelta(hours=12)
    reservations = await repo.list_reservations_in_window(
        tenant_id=current_user.tenant_id,
        window_start=window_start,
        window_end=window_end,
        area_id=area_id,
    )

    reservations_by_table: dict[uuid.UUID, list[Reservation]] = {}
    for r in reservations:
        if r.table_id is not None:
            reservations_by_table.setdefault(r.table_id, []).append(r)

    for tbl_res_list in reservations_by_table.values():
        tbl_res_list.sort(key=lambda item: item.reservation_time)

    lookahead_cutoff = target_utc + timedelta(minutes=lookahead_minutes)

    table_items: list[TableLiveStatusItem] = []
    vacant_count = 0
    reserved_count = 0
    occupied_count = 0
    inactive_count = 0
    total_capacity_pax = 0
    seated_pax = 0
    occupied_or_reserved_pax = 0

    for t in tables:
        area_name = t.dining_area.name if t.dining_area else "Sala General"
        area_is_active = t.dining_area.is_active if t.dining_area else True
        table_effectively_active = bool(t.is_active and area_is_active)

        if not table_effectively_active:
            inactive_count += 1
            table_items.append(
                TableLiveStatusItem(
                    id=t.id,
                    tenant_id=t.tenant_id,
                    area_id=t.area_id,
                    area_name=area_name,
                    table_number=t.table_number,
                    capacity_min=t.capacity_min,
                    capacity_max=t.capacity_max,
                    is_combinable=t.is_combinable,
                    is_active=False,
                    occupancy_state=TableOccupancyState.INACTIVE,
                )
            )
            continue

        total_capacity_pax += t.capacity_max
        tbl_reservations = reservations_by_table.get(t.id, [])

        current_occupied_res: Reservation | None = None
        current_release_utc: datetime | None = None
        upcoming_res: Reservation | None = None

        for r in tbl_reservations:
            r_start = _ensure_utc(r.reservation_time, default_tz=tz)
            r_end = r_start + timedelta(minutes=r.duration_minutes)

            if r_start <= target_utc < r_end:
                current_occupied_res = r
                current_release_utc = r_end
                break
            elif r_start > target_utc and upcoming_res is None:
                upcoming_res = r

        if current_occupied_res is not None and current_release_utc is not None:
            occupied_count += 1
            seated_pax += current_occupied_res.party_size
            occupied_or_reserved_pax += current_occupied_res.party_size
            rem_minutes = max(
                0,
                int((current_release_utc - target_utc).total_seconds() // 60),
            )

            # Find next reservation after current one ends
            next_after_current = next(
                (
                    cand
                    for cand in tbl_reservations
                    if _ensure_utc(cand.reservation_time, default_tz=tz)
                    >= current_release_utc
                ),
                None,
            )

            table_items.append(
                TableLiveStatusItem(
                    id=t.id,
                    tenant_id=t.tenant_id,
                    area_id=t.area_id,
                    area_name=area_name,
                    table_number=t.table_number,
                    capacity_min=t.capacity_min,
                    capacity_max=t.capacity_max,
                    is_combinable=t.is_combinable,
                    is_active=True,
                    occupancy_state=TableOccupancyState.OCCUPIED,
                    active_reservation=_to_reservation_read(
                        current_occupied_res,
                        table_number=t.table_number,
                        area_name=area_name,
                    ),
                    next_reservation=(
                        _to_reservation_read(
                            next_after_current,
                            table_number=t.table_number,
                            area_name=area_name,
                        )
                        if next_after_current
                        else None
                    ),
                    remaining_minutes=rem_minutes,
                    minutes_until_reservation=0,
                    estimated_release_time=current_release_utc,
                )
            )
            continue

        if upcoming_res is not None:
            up_start = _ensure_utc(upcoming_res.reservation_time, default_tz=tz)
            up_end = up_start + timedelta(minutes=upcoming_res.duration_minutes)
            mins_until = max(
                0,
                int((up_start - target_utc).total_seconds() // 60),
            )

            if up_start <= lookahead_cutoff:
                reserved_count += 1
                occupied_or_reserved_pax += upcoming_res.party_size
                table_items.append(
                    TableLiveStatusItem(
                        id=t.id,
                        tenant_id=t.tenant_id,
                        area_id=t.area_id,
                        area_name=area_name,
                        table_number=t.table_number,
                        capacity_min=t.capacity_min,
                        capacity_max=t.capacity_max,
                        is_combinable=t.is_combinable,
                        is_active=True,
                        occupancy_state=TableOccupancyState.RESERVED,
                        active_reservation=_to_reservation_read(
                            upcoming_res,
                            table_number=t.table_number,
                            area_name=area_name,
                        ),
                        next_reservation=_to_reservation_read(
                            upcoming_res,
                            table_number=t.table_number,
                            area_name=area_name,
                        ),
                        remaining_minutes=upcoming_res.duration_minutes,
                        minutes_until_reservation=mins_until,
                        estimated_release_time=up_end,
                    )
                )
                continue

        # Table is VACANT in the active window
        vacant_count += 1
        next_dto = (
            _to_reservation_read(
                upcoming_res,
                table_number=t.table_number,
                area_name=area_name,
            )
            if upcoming_res is not None
            else None
        )
        mins_until_next = (
            max(
                0,
                int(
                    (
                        _ensure_utc(upcoming_res.reservation_time, default_tz=tz)
                        - target_utc
                    ).total_seconds()
                    // 60
                ),
            )
            if upcoming_res is not None
            else None
        )

        table_items.append(
            TableLiveStatusItem(
                id=t.id,
                tenant_id=t.tenant_id,
                area_id=t.area_id,
                area_name=area_name,
                table_number=t.table_number,
                capacity_min=t.capacity_min,
                capacity_max=t.capacity_max,
                is_combinable=t.is_combinable,
                is_active=True,
                occupancy_state=TableOccupancyState.VACANT,
                active_reservation=None,
                next_reservation=next_dto,
                remaining_minutes=None,
                minutes_until_reservation=mins_until_next,
                estimated_release_time=None,
            )
        )

    active_tables_count = len(tables) - inactive_count
    occupancy_pct = (
        round(min(100.0, (occupied_or_reserved_pax / total_capacity_pax) * 100.0), 1)
        if total_capacity_pax > 0
        else 0.0
    )

    summary = FloorPlanSummaryStats(
        total_tables=len(tables),
        active_tables=active_tables_count,
        vacant_tables=vacant_count,
        reserved_tables=reserved_count,
        occupied_tables=occupied_count,
        inactive_tables=inactive_count,
        total_capacity_pax=total_capacity_pax,
        occupied_or_reserved_pax=occupied_or_reserved_pax,
        seated_pax=seated_pax,
        occupancy_percentage=occupancy_pct,
    )

    return TableLiveStatusResponse(
        evaluated_at_utc=target_utc,
        evaluated_at_local_iso=target_local.isoformat(),
        timezone=tenant.timezone,
        shift_name=matching_shift.shift_name if matching_shift else None,
        is_within_operating_hours=matching_shift is not None,
        summary=summary,
        areas=[DiningAreaRead.model_validate(a) for a in areas],
        tables=table_items,
    )
