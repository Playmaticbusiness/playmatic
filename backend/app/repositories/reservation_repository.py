from datetime import datetime
import uuid

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.domain.enums import ReservationStatus
from app.domain.models.reservation import (
    DiningArea,
    OperatingHours,
    Reservation,
    RestaurantTable,
)
from app.domain.models.tenant import Tenant


ACTIVE_RESERVATION_STATUSES: tuple[ReservationStatus, ...] = (
    ReservationStatus.CONFIRMED,
    ReservationStatus.PENDING_CONFIRMATION,
)


class ReservationRepository:
    """Data access layer for Tenant configuration, OperatingHours, Tables, and Reservations."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_tenant(
        self,
        tenant_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Tenant | None:
        """Fetch a Tenant by ID, optionally acquiring a row-level FOR UPDATE lock."""
        stmt: Select[tuple[Tenant]] = select(Tenant).where(
            Tenant.id == tenant_id,
            Tenant.is_active.is_(True),
        )
        if for_update:
            stmt = stmt.with_for_update()
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_operating_hours_for_day(
        self,
        tenant_id: uuid.UUID,
        day_of_week: int,
    ) -> list[OperatingHours]:
        """List all configured shifts for a tenant on a specific ISO weekday (0=Monday..6=Sunday)."""
        stmt = (
            select(OperatingHours)
            .where(
                OperatingHours.tenant_id == tenant_id,
                OperatingHours.day_of_week == day_of_week,
            )
            .order_by(OperatingHours.open_time.asc())
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_all_operating_hours(
        self,
        tenant_id: uuid.UUID,
    ) -> list[OperatingHours]:
        """List all operating hours across the full week for a tenant."""
        stmt = (
            select(OperatingHours)
            .where(OperatingHours.tenant_id == tenant_id)
            .order_by(OperatingHours.day_of_week.asc(), OperatingHours.open_time.asc())
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_active_dining_areas(
        self,
        tenant_id: uuid.UUID,
    ) -> list[DiningArea]:
        """List active dining areas for a tenant."""
        stmt = (
            select(DiningArea)
            .where(
                DiningArea.tenant_id == tenant_id,
                DiningArea.is_active.is_(True),
            )
            .order_by(DiningArea.name.asc())
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def resolve_area_by_name(
        self,
        tenant_id: uuid.UUID,
        area_name: str,
    ) -> DiningArea | None:
        """Find an active DiningArea by case-insensitive name match."""
        stmt = (
            select(DiningArea)
            .where(
                DiningArea.tenant_id == tenant_id,
                DiningArea.is_active.is_(True),
                func.lower(DiningArea.name) == area_name.strip().lower(),
            )
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_candidate_tables(
        self,
        *,
        tenant_id: uuid.UUID,
        party_size: int,
        area_id: uuid.UUID | None = None,
        for_update: bool = False,
    ) -> list[RestaurantTable]:
        """Fetch active tables capable of seating `party_size`, ordered by best fit (`capacity_max ASC`).

        When `for_update=True`, acquires `SELECT ... FOR UPDATE` locks in deterministic
        `(capacity_max ASC, id ASC)` order to prevent deadlocks and race conditions.
        """
        stmt = (
            select(RestaurantTable)
            .join(DiningArea, DiningArea.id == RestaurantTable.area_id)
            .options(selectinload(RestaurantTable.dining_area))
            .where(
                RestaurantTable.tenant_id == tenant_id,
                RestaurantTable.is_active.is_(True),
                DiningArea.is_active.is_(True),
                RestaurantTable.capacity_min <= party_size,
                RestaurantTable.capacity_max >= party_size,
            )
            .order_by(RestaurantTable.capacity_max.asc(), RestaurantTable.id.asc())
        )

        if area_id is not None:
            stmt = stmt.where(RestaurantTable.area_id == area_id)

        if for_update:
            stmt = stmt.with_for_update(of=RestaurantTable)

        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_max_table_capacity(self, tenant_id: uuid.UUID) -> int:
        """Return the largest single-table capacity configured for the tenant (0 if no tables exist)."""
        stmt = select(func.coalesce(func.max(RestaurantTable.capacity_max), 0)).where(
            RestaurantTable.tenant_id == tenant_id,
            RestaurantTable.is_active.is_(True),
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def list_reservations_in_window(
        self,
        *,
        tenant_id: uuid.UUID,
        window_start: datetime,
        window_end: datetime,
        area_id: uuid.UUID | None = None,
    ) -> list[Reservation]:
        """Fetch active reservations whose start time falls within a broad candidate search window."""
        stmt = select(Reservation).where(
            Reservation.tenant_id == tenant_id,
            Reservation.status.in_(ACTIVE_RESERVATION_STATUSES),
            Reservation.reservation_time >= window_start,
            Reservation.reservation_time <= window_end,
        )
        if area_id is not None:
            stmt = stmt.join(
                RestaurantTable,
                RestaurantTable.id == Reservation.table_id,
            ).where(RestaurantTable.area_id == area_id)

        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def create_reservation(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID | None,
        table_id: uuid.UUID | None,
        customer_name: str,
        customer_phone: str,
        customer_email: str | None = None,
        party_size: int,
        reservation_time: datetime,
        duration_minutes: int,
        status: ReservationStatus,
        special_requests: str | None,
    ) -> Reservation:
        """Insert and flush a new Reservation instance."""
        reservation = Reservation(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            table_id=table_id,
            customer_name=customer_name,
            customer_phone=customer_phone,
            customer_email=customer_email,
            party_size=party_size,
            reservation_time=reservation_time,
            duration_minutes=duration_minutes,
            status=status,
            special_requests=special_requests,
        )
        self._session.add(reservation)
        await self._session.flush()
        return reservation

    async def get_reservation_by_id(
        self,
        *,
        tenant_id: uuid.UUID,
        reservation_id: uuid.UUID,
    ) -> Reservation | None:
        """Fetch a single Reservation strictly scoped to `tenant_id` with its table and area."""
        stmt = (
            select(Reservation)
            .options(
                selectinload(Reservation.table).selectinload(RestaurantTable.dining_area)
            )
            .where(
                Reservation.id == reservation_id,
                Reservation.tenant_id == tenant_id,
            )
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_reservations_filtered(
        self,
        *,
        tenant_id: uuid.UUID,
        window_start: datetime | None = None,
        window_end: datetime | None = None,
        status: ReservationStatus | None = None,
        area_id: uuid.UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[int, list[Reservation]]:
        """List tenant reservations filtered by time range, status, and dining area."""
        conditions = [Reservation.tenant_id == tenant_id]
        if window_start is not None:
            conditions.append(Reservation.reservation_time >= window_start)
        if window_end is not None:
            conditions.append(Reservation.reservation_time < window_end)
        if status is not None:
            conditions.append(Reservation.status == status)

        base_stmt = select(Reservation).options(
            selectinload(Reservation.table).selectinload(RestaurantTable.dining_area)
        )
        count_stmt = select(func.count(Reservation.id))

        if area_id is not None:
            base_stmt = base_stmt.join(
                RestaurantTable,
                RestaurantTable.id == Reservation.table_id,
            )
            count_stmt = count_stmt.join(
                RestaurantTable,
                RestaurantTable.id == Reservation.table_id,
            )
            conditions.append(RestaurantTable.area_id == area_id)

        total = int((await self._session.execute(count_stmt.where(*conditions))).scalar_one())
        items_stmt = (
            base_stmt.where(*conditions)
            .order_by(Reservation.reservation_time.asc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self._session.execute(items_stmt)).scalars().all())
        return total, items

    async def get_table_by_id(
        self,
        *,
        tenant_id: uuid.UUID,
        table_id: uuid.UUID,
    ) -> RestaurantTable | None:
        """Fetch a single RestaurantTable strictly scoped to `tenant_id`."""
        stmt = (
            select(RestaurantTable)
            .options(selectinload(RestaurantTable.dining_area))
            .where(
                RestaurantTable.id == table_id,
                RestaurantTable.tenant_id == tenant_id,
            )
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_all_tables(
        self,
        tenant_id: uuid.UUID,
        *,
        area_id: uuid.UUID | None = None,
    ) -> list[RestaurantTable]:
        """List all tables for a tenant."""
        stmt = (
            select(RestaurantTable)
            .options(selectinload(RestaurantTable.dining_area))
            .where(RestaurantTable.tenant_id == tenant_id)
            .order_by(RestaurantTable.table_number.asc())
        )
        if area_id is not None:
            stmt = stmt.where(RestaurantTable.area_id == area_id)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_all_dining_areas(
        self,
        tenant_id: uuid.UUID,
    ) -> list[DiningArea]:
        """List all dining areas (active and inactive) for a tenant."""
        stmt = (
            select(DiningArea)
            .where(DiningArea.tenant_id == tenant_id)
            .order_by(DiningArea.name.asc())
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_dining_area_by_id(
        self,
        *,
        tenant_id: uuid.UUID,
        area_id: uuid.UUID,
    ) -> DiningArea | None:
        """Fetch a DiningArea strictly scoped to `tenant_id`."""
        stmt = select(DiningArea).where(
            DiningArea.id == area_id,
            DiningArea.tenant_id == tenant_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()


