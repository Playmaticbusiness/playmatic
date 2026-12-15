from datetime import datetime, time, timedelta, timezone
from collections.abc import Callable
from typing import Any
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.ext.asyncio import AsyncSession
import structlog

from app.core.config import settings
from app.core.exceptions import ReservationConflictError, TenantNotFoundError
from app.domain.enums import ReservationStatus
from app.domain.models.reservation import OperatingHours, Reservation, RestaurantTable
from app.domain.models.tenant import Tenant
from app.repositories.reservation_repository import ReservationRepository
from app.schemas.reservation import (
    AvailabilityCheckResult,
    CandidateTableDTO,
    ReservationCreateCommand,
    ReservationRead,
)
from app.services.event_publisher import EventPublisher

logger = structlog.get_logger(__name__)

WEEKDAY_NAMES_ES: dict[int, str] = {
    0: "Lunes",
    1: "Martes",
    2: "Miércoles",
    3: "Jueves",
    4: "Viernes",
    5: "Sábado",
    6: "Domingo",
}


class ReservationService:
    """Deterministic engine for shift validation, table allocation, and atomic bookings."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        event_publisher: EventPublisher | None = None,
        now_provider: Callable[[], datetime] | None = None,
    ) -> None:
        self._session = session
        self._repo = ReservationRepository(session)
        self._event_publisher = event_publisher or EventPublisher()
        self._now_provider = now_provider or (lambda: datetime.now(timezone.utc))

    async def get_business_info_summary(self, tenant_id: uuid.UUID) -> dict[str, Any]:
        """Return structured restaurant metadata, operating hours, and active dining areas."""
        tenant = await self._repo.get_tenant(tenant_id)
        if tenant is None:
            raise TenantNotFoundError(str(tenant_id))

        all_hours = await self._repo.list_all_operating_hours(tenant_id)
        areas = await self._repo.list_active_dining_areas(tenant_id)

        schedule_by_day: list[dict[str, Any]] = []
        for h in all_hours:
            schedule_by_day.append(
                {
                    "day_of_week": h.day_of_week,
                    "day_name": WEEKDAY_NAMES_ES.get(h.day_of_week, str(h.day_of_week)),
                    "shift_name": h.shift_name,
                    "open_time": h.open_time.strftime("%H:%M"),
                    "close_time": h.close_time.strftime("%H:%M"),
                    "is_closed": h.is_closed,
                }
            )

        return {
            "restaurant_name": tenant.name,
            "timezone": tenant.timezone,
            "contact_phone": tenant.contact_phone,
            "contact_email": tenant.contact_email,
            "dining_areas": [
                {
                    "id": str(a.id),
                    "name": a.name,
                    "description": a.description,
                }
                for a in areas
            ],
            "operating_hours": schedule_by_day,
            "policies": tenant.settings.get("policies", {}),
            "location": tenant.settings.get("location", {}),
            "allergens_info": tenant.settings.get("allergens_info", ""),
        }

    async def check_availability(
        self,
        tenant_id: uuid.UUID,
        target_time: datetime,
        party_size: int,
        area_id: uuid.UUID | None = None,
        *,
        duration_minutes: int | None = None,
        _compute_alternatives: bool = True,
    ) -> AvailabilityCheckResult:
        """Deterministically verify if `party_size` can be seated at `target_time`.

        1. Converts `target_time` to the Tenant's local timezone and checks `OperatingHours`.
        2. Evaluates table-level conflicts (or general shift capacity if `auto_assign_tables=False`)
           within `[target_time - buffer, target_time + duration + buffer]`.
        3. When full at `target_time`, computes verified alternative slots (+/- 30 min, +/- 60 min).
        """
        tenant = await self._repo.get_tenant(tenant_id)
        if tenant is None:
            raise TenantNotFoundError(str(tenant_id))

        tz = self._resolve_tz(tenant.timezone)
        target_utc = self._ensure_utc(target_time, default_tz=tz)
        target_local = target_utc.astimezone(tz)
        duration = duration_minutes or int(
            tenant.settings.get(
                "default_reservation_duration_minutes",
                settings.DEFAULT_RESERVATION_DURATION_MINUTES,
            )
        )
        buffer_minutes = int(
            tenant.settings.get(
                "turnover_buffer_minutes",
                settings.RESERVATION_TURNOVER_BUFFER_MINUTES,
            )
        )

        # 0. Reject past / excessively distant reservations before any other check.
        window_error = self._validate_reservation_window(
            tenant=tenant,
            target_utc=target_utc,
            target_local=target_local,
        )
        if window_error is not None:
            code, message = window_error
            return AvailabilityCheckResult(
                is_available=False,
                reason_code=code,
                message=message,
                requested_time_utc=target_utc,
                requested_time_local_iso=target_local.isoformat(),
                shift_name=None,
                candidate_tables=[],
                alternative_times_local=[],
            )

        # 0b. Check if manager activated an emergency booking pause for this local date
        if self._is_emergency_paused(tenant, target_local):
            target_date_iso = target_local.strftime("%Y-%m-%d")
            return AvailabilityCheckResult(
                is_available=False,
                reason_code="SHIFT_CLOSED_BY_MANAGER",
                message=(
                    f"El encargado de sala ha cerrado temporalmente la admisión de nuevas "
                    f"reservas online para el servicio solicitado ({target_date_iso}) por aforo completo."
                ),
                requested_time_utc=target_utc,
                requested_time_local_iso=target_local.isoformat(),
                shift_name=None,
                candidate_tables=[],
                alternative_times_local=[],
            )

        # 1. Validate operating hours and kitchen closing window in tenant local timezone
        post_close_grace = int(tenant.settings.get("post_close_dining_grace_minutes", 30))
        matching_shift = await self._find_matching_shift(
            tenant_id=tenant_id,
            target_local=target_local,
            duration_minutes=duration,
            post_close_grace_minutes=post_close_grace,
        )
        if matching_shift is None:
            return AvailabilityCheckResult(
                is_available=False,
                reason_code="OUTSIDE_OPERATING_HOURS",
                message=(
                    f"El restaurante se encuentra cerrado o fuera de horario de cocina a las "
                    f"{target_local.strftime('%H:%M')} ({WEEKDAY_NAMES_ES.get(target_local.weekday(), '')})."
                ),
                requested_time_utc=target_utc,
                requested_time_local_iso=target_local.isoformat(),
                shift_name=None,
                candidate_tables=[],
                alternative_times_local=[],
            )

        # 2. Check simultaneous venue capacity quota before table assignment
        has_quota = await self._check_general_quota(
            tenant=tenant,
            target_utc=target_utc,
            party_size=party_size,
            duration_minutes=duration,
            buffer_minutes=buffer_minutes,
        )

        # 3. Check table capacity vs party_size
        auto_assign = bool(tenant.settings.get("auto_assign_tables", True))
        if auto_assign:
            max_table_cap = await self._repo.get_max_table_capacity(tenant_id)
            if max_table_cap > 0 and party_size > max_table_cap:
                return AvailabilityCheckResult(
                    is_available=False,
                    reason_code="PARTY_SIZE_EXCEEDS_MAX",
                    message=(
                        f"El grupo de {party_size} personas supera la capacidad máxima por mesa "
                        f"({max_table_cap} comensales). Requiere atención directa del personal."
                    ),
                    requested_time_utc=target_utc,
                    requested_time_local_iso=target_local.isoformat(),
                    shift_name=matching_shift.shift_name,
                    candidate_tables=[],
                    alternative_times_local=[],
                )

            if has_quota:
                free_tables = await self._find_free_tables(
                    tenant_id=tenant_id,
                    target_utc=target_utc,
                    party_size=party_size,
                    duration_minutes=duration,
                    buffer_minutes=buffer_minutes,
                    area_id=area_id,
                    for_update=False,
                )
            else:
                free_tables = []

            if free_tables:
                candidates = [
                    CandidateTableDTO(
                        id=t.id,
                        area_id=t.area_id,
                        area_name=t.dining_area.name if t.dining_area else "General",
                        table_number=t.table_number,
                        capacity_min=t.capacity_min,
                        capacity_max=t.capacity_max,
                    )
                    for t in free_tables
                ]
                return AvailabilityCheckResult(
                    is_available=True,
                    reason_code="AVAILABLE",
                    message=(
                        f"Disponibilidad confirmada para {party_size} personas a las "
                        f"{target_local.strftime('%H:%M')} en turno {matching_shift.shift_name}."
                    ),
                    requested_time_utc=target_utc,
                    requested_time_local_iso=target_local.isoformat(),
                    shift_name=matching_shift.shift_name,
                    candidate_tables=candidates,
                    alternative_times_local=[],
                )
        else:
            if has_quota:
                return AvailabilityCheckResult(
                    is_available=True,
                    reason_code="AVAILABLE",
                    message=(
                        f"Disponibilidad de aforo confirmada para {party_size} personas a las "
                        f"{target_local.strftime('%H:%M')}."
                    ),
                    requested_time_utc=target_utc,
                    requested_time_local_iso=target_local.isoformat(),
                    shift_name=matching_shift.shift_name,
                    candidate_tables=[],
                    alternative_times_local=[],
                )

        # 3. Slot is full: compute verified +/- 30 min and +/- 60 min alternatives
        alternatives: list[str] = []
        if _compute_alternatives:
            for offset_minutes in (-30, 30, -60, 60):
                alt_utc = target_utc + timedelta(minutes=offset_minutes)
                alt_check = await self.check_availability(
                    tenant_id=tenant_id,
                    target_time=alt_utc,
                    party_size=party_size,
                    area_id=area_id,
                    duration_minutes=duration,
                    _compute_alternatives=False,
                )
                if alt_check.is_available:
                    alt_local = alt_utc.astimezone(tz)
                    alternatives.append(alt_local.strftime("%H:%M"))

        alt_msg = (
            f" Horarios alternativos disponibles: {', '.join(alternatives)}."
            if alternatives
            else " No quedan huecos cercanos en ese turno."
        )
        return AvailabilityCheckResult(
            is_available=False,
            reason_code="NO_CAPACITY_AT_REQUESTED_TIME",
            message=(
                f"No hay mesas disponibles para {party_size} personas a las "
                f"{target_local.strftime('%H:%M')}.{alt_msg}"
            ),
            requested_time_utc=target_utc,
            requested_time_local_iso=target_local.isoformat(),
            shift_name=matching_shift.shift_name,
            candidate_tables=[],
            alternative_times_local=alternatives,
        )

    async def create_reservation_atomic(
        self,
        tenant_id: uuid.UUID,
        reservation_data: ReservationCreateCommand,
    ) -> ReservationRead:
        """Create a reservation atomically using pessimistic `SELECT ... FOR UPDATE` locks.

        Prevents race conditions when two concurrent requests attempt to book the last
        compatible table (or remaining capacity quota) at the exact same second.
        """
        # Acquire row lock on Tenant to serialize capacity checks and read fresh settings
        tenant = await self._repo.get_tenant(tenant_id, for_update=True)
        if tenant is None:
            raise TenantNotFoundError(str(tenant_id))

        tz = self._resolve_tz(tenant.timezone)
        target_utc = self._ensure_utc(reservation_data.reservation_time, default_tz=tz)
        target_local = target_utc.astimezone(tz)

        duration = reservation_data.duration_minutes or int(
            tenant.settings.get(
                "default_reservation_duration_minutes",
                settings.DEFAULT_RESERVATION_DURATION_MINUTES,
            )
        )
        buffer_minutes = int(
            tenant.settings.get(
                "turnover_buffer_minutes",
                settings.RESERVATION_TURNOVER_BUFFER_MINUTES,
            )
        )

        # Idempotency first (still under the Tenant FOR UPDATE lock): a retry of
        # the exact same booking returns the existing reservation instead of
        # taking a second table, even if a pause was activated meanwhile.
        duplicate = await self._find_duplicate_reservation(
            tenant_id=tenant_id,
            reservation_data=reservation_data,
            target_utc=target_utc,
        )
        if duplicate is not None:
            duplicate_dto = await self._reservation_to_dto(tenant_id, duplicate)
            # Commit only to release the FOR UPDATE locks; nothing was written
            # and no event is re-published for an idempotent replay.
            await self._session.commit()
            logger.info(
                "reservation_duplicate_replay_returned",
                tenant_id=str(tenant_id),
                reservation_id=str(duplicate.id),
                reservation_code=duplicate.reservation_code,
            )
            return duplicate_dto

        window_error = self._validate_reservation_window(
            tenant=tenant,
            target_utc=target_utc,
            target_local=target_local,
        )
        if window_error is not None:
            code, message = window_error
            raise ReservationConflictError(message=message, code=code)

        if self._is_emergency_paused(tenant, target_local):
            raise ReservationConflictError(
                message=(
                    "El encargado de sala ha cerrado temporalmente la admisión de nuevas "
                    f"reservas online para el servicio solicitado ({target_local.strftime('%Y-%m-%d')}) "
                    "por aforo completo."
                ),
                code="SHIFT_CLOSED_BY_MANAGER",
            )

        # Resolve optional area_id from area_preference string if provided
        resolved_area_id = reservation_data.area_id
        if resolved_area_id is None and reservation_data.area_preference:
            area_obj = await self._repo.resolve_area_by_name(
                tenant_id,
                reservation_data.area_preference,
            )
            if area_obj is not None:
                resolved_area_id = area_obj.id

        # 1. Verify OperatingHours & kitchen closing window
        post_close_grace = int(tenant.settings.get("post_close_dining_grace_minutes", 30))
        matching_shift = await self._find_matching_shift(
            tenant_id=tenant_id,
            target_local=target_local,
            duration_minutes=duration,
            post_close_grace_minutes=post_close_grace,
        )
        if matching_shift is None:
            raise ReservationConflictError(
                message=(
                    f"El restaurante está cerrado o fuera de horario de cocina a las {target_local.strftime('%H:%M')} "
                    f"({WEEKDAY_NAMES_ES.get(target_local.weekday(), '')})."
                ),
                code="OUTSIDE_OPERATING_HOURS",
            )

        # 2. Verify simultaneous venue capacity quota
        has_quota = await self._check_general_quota(
            tenant=tenant,
            target_utc=target_utc,
            party_size=reservation_data.party_size,
            duration_minutes=duration,
            buffer_minutes=buffer_minutes,
        )
        if not has_quota:
            raise ReservationConflictError(
                message=(
                    f"Aforo simultáneo completo para {reservation_data.party_size} personas "
                    f"a las {target_local.strftime('%H:%M')}."
                ),
                code="QUOTA_EXCEEDED",
            )

        auto_assign = bool(tenant.settings.get("auto_assign_tables", True))
        assigned_table: RestaurantTable | None = None

        if auto_assign or reservation_data.table_id is not None:
            # Lock candidate tables with SELECT ... FOR UPDATE in deterministic order
            free_tables = await self._find_free_tables(
                tenant_id=tenant_id,
                target_utc=target_utc,
                party_size=reservation_data.party_size,
                duration_minutes=duration,
                buffer_minutes=buffer_minutes,
                area_id=resolved_area_id,
                for_update=True,
            )
            if reservation_data.table_id is not None:
                matched_specific = next(
                    (t for t in free_tables if t.id == reservation_data.table_id),
                    None,
                )
                if matched_specific is None:
                    raise ReservationConflictError(
                        message=(
                            f"La mesa seleccionada no está disponible o no admite "
                            f"{reservation_data.party_size} comensales a las {target_local.strftime('%H:%M')}."
                        ),
                        code="SPECIFIC_TABLE_UNAVAILABLE",
                    )
                assigned_table = matched_specific
            else:
                if not free_tables:
                    raise ReservationConflictError(
                        message=(
                            f"Lo sentimos, la última mesa disponible para {reservation_data.party_size} "
                            f"personas a las {target_local.strftime('%H:%M')} acaba de ser ocupada."
                        ),
                        code="NO_TABLES_AVAILABLE",
                    )
                assigned_table = free_tables[0]

        reservation = await self._repo.create_reservation(
            tenant_id=tenant_id,
            conversation_id=reservation_data.conversation_id,
            table_id=assigned_table.id if assigned_table else None,
            customer_name=reservation_data.customer_name.strip(),
            customer_phone=reservation_data.customer_phone.strip(),
            customer_email=(
                reservation_data.customer_email.strip().lower()
                if reservation_data.customer_email
                else None
            ),
            party_size=reservation_data.party_size,
            reservation_time=target_utc,
            duration_minutes=duration,
            status=ReservationStatus.CONFIRMED,
            special_requests=reservation_data.special_requests,
        )

        logger.info(
            "reservation_created_atomic",
            tenant_id=str(tenant_id),
            reservation_id=str(reservation.id),
            reservation_code=reservation.reservation_code,
            table_id=str(assigned_table.id) if assigned_table else None,
            table_number=assigned_table.table_number if assigned_table else None,
            party_size=reservation.party_size,
            reservation_time_utc=target_utc.isoformat(),
        )

        reservation_dto = self._build_reservation_dto(reservation, assigned_table)

        # Commit BEFORE publishing: this releases the FOR UPDATE locks and
        # guarantees the event never announces a reservation that a later
        # caller-side commit failure could roll back (phantom booking).
        await self._session.commit()

        try:
            await self._event_publisher.publish_reservation_created(
                tenant_id=tenant_id,
                reservation=reservation_dto.model_dump(mode="json"),
            )
        except Exception:
            # The reservation is already durable; a notification failure must
            # not surface as a booking error or provoke a duplicate retry.
            logger.exception(
                "reservation_created_event_publish_failed",
                tenant_id=str(tenant_id),
                reservation_id=str(reservation.id),
                reservation_code=reservation.reservation_code,
            )

        return reservation_dto

    def _validate_reservation_window(
        self,
        *,
        tenant: Tenant,
        target_utc: datetime,
        target_local: datetime,
    ) -> tuple[str, str] | None:
        """Reject past reservations and bookings beyond the advance horizon.

        Configurable per tenant via ``min_reservation_lead_minutes`` (default
        0) and ``max_reservation_advance_days`` (default 90).
        """
        settings_dict = tenant.settings if isinstance(tenant.settings, dict) else {}
        min_lead_minutes = self._safe_non_negative_int(
            settings_dict.get("min_reservation_lead_minutes"), default=0
        )
        max_advance_days = self._safe_non_negative_int(
            settings_dict.get("max_reservation_advance_days"), default=90
        )

        now_utc = self._now_provider()
        if now_utc.tzinfo is None:
            now_utc = now_utc.replace(tzinfo=timezone.utc)
        now_utc = now_utc.astimezone(timezone.utc)

        if target_utc < now_utc + timedelta(minutes=min_lead_minutes):
            return (
                "PAST_RESERVATION_TIME",
                "La fecha y hora solicitadas ya han pasado o no respetan la "
                "antelación mínima de reserva. Elige un horario futuro.",
            )

        today_local = now_utc.astimezone(target_local.tzinfo).date()
        if target_local.date() > today_local + timedelta(days=max_advance_days):
            return (
                "TOO_FAR_IN_ADVANCE",
                f"Solo se aceptan reservas con un máximo de {max_advance_days} "
                "días de antelación.",
            )
        return None

    @staticmethod
    def _safe_non_negative_int(value: Any, *, default: int) -> int:
        try:
            return max(0, int(value))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _is_emergency_paused(tenant: Tenant, target_local: datetime) -> bool:
        """Whether the manager's emergency pause covers `target_local`'s shift."""
        raw_pause = (
            tenant.settings.get("emergency_booking_pause")
            if isinstance(tenant.settings, dict)
            else None
        )
        if not (isinstance(raw_pause, dict) and raw_pause.get("enabled") is True):
            return False
        paused_date = str(raw_pause.get("date") or "").strip()
        paused_shift = str(raw_pause.get("shift") or "all").strip().lower()
        target_date_iso = target_local.strftime("%Y-%m-%d")
        is_comida = (target_local.hour, target_local.minute) < (17, 30)
        shift_matches = (
            paused_shift == "all"
            or (paused_shift == "comida" and is_comida)
            or (paused_shift == "cena" and not is_comida)
        )
        return (not paused_date or paused_date == target_date_iso) and shift_matches

    async def _find_duplicate_reservation(
        self,
        *,
        tenant_id: uuid.UUID,
        reservation_data: ReservationCreateCommand,
        target_utc: datetime,
    ) -> Reservation | None:
        """Find an active reservation that makes this create an idempotent replay.

        Same tenant, exact start time and party size, and either the same
        normalized customer phone or the same conversation.
        """
        candidates = await self._repo.list_reservations_in_window(
            tenant_id=tenant_id,
            window_start=target_utc,
            window_end=target_utc,
        )
        incoming_phone = self._normalize_phone(reservation_data.customer_phone)
        for existing in candidates:
            existing_time = existing.reservation_time
            if existing_time.tzinfo is None:
                existing_time = existing_time.replace(tzinfo=timezone.utc)
            if existing_time.astimezone(timezone.utc) != target_utc:
                continue
            if existing.party_size != reservation_data.party_size:
                continue
            same_phone = (
                bool(incoming_phone)
                and self._normalize_phone(existing.customer_phone) == incoming_phone
            )
            same_conversation = (
                reservation_data.conversation_id is not None
                and existing.conversation_id == reservation_data.conversation_id
            )
            if same_phone or same_conversation:
                return existing
        return None

    @staticmethod
    def _normalize_phone(phone: str | None) -> str:
        """Digits-only phone key; Spanish numbers compare by their last 9 digits."""
        digits = "".join(ch for ch in (phone or "") if ch.isdigit())
        if digits.startswith("00"):
            digits = digits[2:]
        if len(digits) > 9:
            digits = digits[-9:]
        return digits

    @staticmethod
    def _build_reservation_dto(
        reservation: Reservation,
        table: RestaurantTable | None,
    ) -> ReservationRead:
        return ReservationRead(
            id=reservation.id,
            reservation_code=reservation.reservation_code,
            management_url=reservation.management_url,
            tenant_id=reservation.tenant_id,
            conversation_id=reservation.conversation_id,
            table_id=reservation.table_id,
            table_number=table.table_number if table else None,
            area_name=table.dining_area.name if table and table.dining_area else None,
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

    async def _reservation_to_dto(
        self,
        tenant_id: uuid.UUID,
        reservation: Reservation,
    ) -> ReservationRead:
        table: RestaurantTable | None = None
        if reservation.table_id is not None:
            get_table = getattr(self._repo, "get_table_by_id", None)
            if get_table is not None:
                table = await get_table(
                    tenant_id=tenant_id,
                    table_id=reservation.table_id,
                )
        return self._build_reservation_dto(reservation, table)

    async def _find_matching_shift(
        self,
        *,
        tenant_id: uuid.UUID,
        target_local: datetime,
        duration_minutes: int,
        post_close_grace_minutes: int = 30,
    ) -> OperatingHours | None:
        """Check whether `target_local` falls within an open shift and finishes within kitchen/service closing."""
        weekday = target_local.weekday()
        requested_time_of_day = target_local.time().replace(tzinfo=None)
        naive_start = target_local.replace(tzinfo=None)
        naive_end = naive_start + timedelta(minutes=duration_minutes)

        # 1. Check shifts configured on the target calendar weekday
        shifts = await self._repo.list_operating_hours_for_day(tenant_id, weekday)
        for shift in shifts:
            if shift.is_closed:
                continue
            if shift.open_time <= shift.close_time:
                if shift.open_time <= requested_time_of_day <= shift.close_time:
                    shift_close_dt = datetime.combine(naive_start.date(), shift.close_time)
                    if naive_end <= shift_close_dt + timedelta(minutes=post_close_grace_minutes):
                        return shift
            else:
                # Overnight shift starting today (e.g. 20:00 -> 01:30 tomorrow): valid if requested >= open_time
                if requested_time_of_day >= shift.open_time:
                    shift_close_dt = datetime.combine(
                        naive_start.date() + timedelta(days=1), shift.close_time
                    )
                    if naive_end <= shift_close_dt + timedelta(minutes=post_close_grace_minutes):
                        return shift

        # 2. Check if requested_time_of_day is in the post-midnight tail (00:00..close_time) of yesterday's overnight shift
        prev_weekday = (weekday - 1) % 7
        prev_shifts = await self._repo.list_operating_hours_for_day(tenant_id, prev_weekday)
        for prev_shift in prev_shifts:
            if prev_shift.is_closed:
                continue
            if prev_shift.open_time > prev_shift.close_time:
                if requested_time_of_day <= prev_shift.close_time:
                    shift_close_dt = datetime.combine(naive_start.date(), prev_shift.close_time)
                    if naive_end <= shift_close_dt + timedelta(minutes=post_close_grace_minutes):
                        return prev_shift

        return None

    @staticmethod
    def _is_time_within_shift(
        *,
        requested: time,
        open_time: time,
        close_time: time,
    ) -> bool:
        """Support both standard shifts (13:00-16:00) and overnight shifts crossing midnight (20:00-01:00)."""
        if open_time <= close_time:
            return open_time <= requested <= close_time
        # Overnight shift (e.g. 20:00 to 02:00)
        return requested >= open_time or requested <= close_time

    async def _find_free_tables(
        self,
        *,
        tenant_id: uuid.UUID,
        target_utc: datetime,
        party_size: int,
        duration_minutes: int,
        buffer_minutes: int,
        area_id: uuid.UUID | None,
        for_update: bool,
    ) -> list[RestaurantTable]:
        """Return candidate tables that have zero overlapping active reservations in `[start - buffer, end + buffer]`."""
        candidate_tables = await self._repo.get_candidate_tables(
            tenant_id=tenant_id,
            party_size=party_size,
            area_id=area_id,
            for_update=for_update,
        )
        if not candidate_tables:
            return []

        # Broad search window of +/- 6 hours around target_utc to capture any potentially overlapping bookings
        broad_start = target_utc - timedelta(hours=6)
        broad_end = target_utc + timedelta(hours=6)
        existing_reservations = await self._repo.list_reservations_in_window(
            tenant_id=tenant_id,
            window_start=broad_start,
            window_end=broad_end,
            area_id=area_id,
        )

        new_start_with_buffer = target_utc - timedelta(minutes=buffer_minutes)
        new_end_with_buffer = target_utc + timedelta(minutes=duration_minutes + buffer_minutes)

        occupied_table_ids: set[uuid.UUID] = set()
        for existing in existing_reservations:
            if existing.table_id is None:
                continue
            if self._intervals_overlap(
                new_start=new_start_with_buffer,
                new_end=new_end_with_buffer,
                existing_reservation=existing,
            ):
                occupied_table_ids.add(existing.table_id)

        return [t for t in candidate_tables if t.id not in occupied_table_ids]

    async def _check_general_quota(
        self,
        *,
        tenant: Tenant,
        target_utc: datetime,
        party_size: int,
        duration_minutes: int,
        buffer_minutes: int,
    ) -> bool:
        """Verify total concurrent party size against `tenant.settings['max_concurrent_party_size']`."""
        max_quota = int(tenant.settings.get("max_concurrent_party_size", 50))
        broad_start = target_utc - timedelta(hours=6)
        broad_end = target_utc + timedelta(hours=6)
        existing_reservations = await self._repo.list_reservations_in_window(
            tenant_id=tenant.id,
            window_start=broad_start,
            window_end=broad_end,
        )

        new_start_with_buffer = target_utc - timedelta(minutes=buffer_minutes)
        new_end_with_buffer = target_utc + timedelta(minutes=duration_minutes + buffer_minutes)

        concurrent_pax = sum(
            r.party_size
            for r in existing_reservations
            if self._intervals_overlap(
                new_start=new_start_with_buffer,
                new_end=new_end_with_buffer,
                existing_reservation=r,
            )
        )
        return (concurrent_pax + party_size) <= max_quota

    @staticmethod
    def _intervals_overlap(
        *,
        new_start: datetime,
        new_end: datetime,
        existing_reservation: Reservation,
    ) -> bool:
        """Check whether `[new_start, new_end)` overlaps with an existing reservation's `[start, end)`."""
        existing_start = existing_reservation.reservation_time
        if existing_start.tzinfo is None:
            existing_start = existing_start.replace(tzinfo=timezone.utc)
        existing_end = existing_start + timedelta(minutes=existing_reservation.duration_minutes)
        return existing_start < new_end and existing_end > new_start

    @staticmethod
    def _resolve_tz(timezone_name: str) -> ZoneInfo:
        try:
            return ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            return ZoneInfo("Europe/Madrid")

    @staticmethod
    def _ensure_utc(dt: datetime, *, default_tz: ZoneInfo) -> datetime:
        """Attach `default_tz` if naive, then convert to UTC."""
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=default_tz)
        return dt.astimezone(timezone.utc)
