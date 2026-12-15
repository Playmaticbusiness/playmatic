import asyncio
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from typing import Any
import uuid
from zoneinfo import ZoneInfo

import pytest

from app.core.exceptions import ReservationConflictError
from app.domain.enums import (
    ChannelType,
    ConversationStatus,
    ReservationStatus,
)
from app.domain.models.conversation import Conversation
from app.domain.models.reservation import (
    DiningArea,
    OperatingHours,
    Reservation,
    RestaurantTable,
)
from app.domain.models.tenant import Tenant
from app.llm.tools import get_playmatic_tool_declarations
from app.schemas.reservation import ReservationCreateCommand
from app.services.agent_service import AgentService
from app.services.reservation_service import ReservationService


class InMemoryReservationRepository:
    """In-memory repository with an async mutex simulating PostgreSQL `SELECT ... FOR UPDATE` row locks."""

    def __init__(
        self,
        tenant: Tenant,
        hours: list[OperatingHours],
        areas: list[DiningArea],
        tables: list[RestaurantTable],
    ) -> None:
        self.tenant = tenant
        self.hours = hours
        self.areas = areas
        self.tables = tables
        self.reservations: list[Reservation] = []
        self._row_lock = asyncio.Lock()

    async def get_tenant(
        self,
        tenant_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Tenant | None:
        if tenant_id != self.tenant.id or not self.tenant.is_active:
            return None
        if for_update:
            await self._row_lock.acquire()
        return self.tenant

    def release_locks(self) -> None:
        if self._row_lock.locked():
            self._row_lock.release()

    async def list_operating_hours_for_day(
        self,
        tenant_id: uuid.UUID,
        day_of_week: int,
    ) -> list[OperatingHours]:
        return [
            h
            for h in self.hours
            if h.tenant_id == tenant_id and h.day_of_week == day_of_week
        ]

    async def list_all_operating_hours(
        self,
        tenant_id: uuid.UUID,
    ) -> list[OperatingHours]:
        return [h for h in self.hours if h.tenant_id == tenant_id]

    async def list_active_dining_areas(
        self,
        tenant_id: uuid.UUID,
    ) -> list[DiningArea]:
        return [a for a in self.areas if a.tenant_id == tenant_id and a.is_active]

    async def resolve_area_by_name(
        self,
        tenant_id: uuid.UUID,
        area_name: str,
    ) -> DiningArea | None:
        target = area_name.strip().lower()
        for a in self.areas:
            if a.tenant_id == tenant_id and a.is_active and a.name.lower() == target:
                return a
        return None

    async def get_candidate_tables(
        self,
        *,
        tenant_id: uuid.UUID,
        party_size: int,
        area_id: uuid.UUID | None = None,
        for_update: bool = False,
    ) -> list[RestaurantTable]:
        # Simulate slight DB I/O context switch to exercise concurrent race condition locking
        await asyncio.sleep(0.005)
        candidates = [
            t
            for t in self.tables
            if t.tenant_id == tenant_id
            and t.is_active
            and t.capacity_min <= party_size <= t.capacity_max
            and (area_id is None or t.area_id == area_id)
        ]
        candidates.sort(key=lambda x: (x.capacity_max, str(x.id)))
        return candidates

    async def get_max_table_capacity(self, tenant_id: uuid.UUID) -> int:
        caps = [t.capacity_max for t in self.tables if t.tenant_id == tenant_id and t.is_active]
        return max(caps) if caps else 0

    async def list_reservations_in_window(
        self,
        *,
        tenant_id: uuid.UUID,
        window_start: datetime,
        window_end: datetime,
        area_id: uuid.UUID | None = None,
    ) -> list[Reservation]:
        return [
            r
            for r in self.reservations
            if r.tenant_id == tenant_id
            and r.status in (ReservationStatus.CONFIRMED, ReservationStatus.PENDING_CONFIRMATION)
            and window_start <= r.reservation_time <= window_end
        ]

    async def get_table_by_id(
        self,
        *,
        tenant_id: uuid.UUID,
        table_id: uuid.UUID,
    ) -> RestaurantTable | None:
        for t in self.tables:
            if t.tenant_id == tenant_id and t.id == table_id:
                return t
        return None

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
        now = datetime.now(tz=timezone.utc)
        res = Reservation(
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
            created_at=now,
            updated_at=now,
        )
        self.reservations.append(res)
        return res


class FakeSession:
    """Records commits; `on_commit` simulates PostgreSQL releasing FOR UPDATE locks."""

    def __init__(self) -> None:
        self.commit_calls = 0
        self.on_commit = None

    async def commit(self) -> None:
        self.commit_calls += 1
        if self.on_commit is not None:
            self.on_commit()


class RecordingEventPublisher:
    def __init__(self, session: FakeSession, *, fail: bool = False) -> None:
        self._session = session
        self._fail = fail
        self.published: list[dict[str, Any]] = []
        self.commit_calls_at_publish: list[int] = []

    async def publish_reservation_created(self, *, tenant_id: uuid.UUID, reservation: dict[str, Any]) -> None:
        self.commit_calls_at_publish.append(self._session.commit_calls)
        if self._fail:
            raise RuntimeError("event bus unavailable")
        self.published.append(reservation)


@pytest.fixture
def restaurant_fixture() -> tuple[ReservationService, InMemoryReservationRepository, Tenant]:
    tenant_id = uuid.uuid4()
    tenant = Tenant(
        id=tenant_id,
        name="Asador Playmatic Madrid",
        slug="asador-playmatic-madrid",
        timezone="Europe/Madrid",
        contact_email="reservas@playmatic.es",
        contact_phone="+34910001122",
        is_active=True,
        settings={
            "auto_assign_tables": True,
            "default_reservation_duration_minutes": 90,
            "turnover_buffer_minutes": 15,
        },
    )

    area_id = uuid.uuid4()
    salon = DiningArea(
        id=area_id,
        tenant_id=tenant_id,
        name="Salón Principal",
        description="Comedor interior climatizado",
        is_active=True,
    )

    # Single 4-pax table to test exact capacity, alternatives, and concurrent double-booking prevention
    table_t1 = RestaurantTable(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        area_id=area_id,
        table_number="M-01",
        capacity_min=2,
        capacity_max=4,
        is_combinable=False,
        is_active=True,
    )
    table_t1.dining_area = salon

    # Friday (day_of_week=4): Dinner shift 20:00 - 23:30
    friday_dinner = OperatingHours(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        day_of_week=4,
        shift_name="Cena",
        open_time=time(20, 0),
        close_time=time(23, 30),
        is_closed=False,
    )

    repo = InMemoryReservationRepository(
        tenant=tenant,
        hours=[friday_dinner],
        areas=[salon],
        tables=[table_t1],
    )
    session = FakeSession()
    session.on_commit = repo.release_locks
    service = ReservationService(
        session=session,  # type: ignore[arg-type]
        event_publisher=RecordingEventPublisher(session),  # type: ignore[arg-type]
        # Fixed clock before the November 2026 slots used across this module,
        # so past/horizon validation is deterministic.
        now_provider=lambda: datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc),
    )
    service._repo = repo  # type: ignore[assignment]
    return service, repo, tenant


@pytest.mark.asyncio
async def test_availability_and_operating_hours(
    restaurant_fixture: tuple[ReservationService, InMemoryReservationRepository, Tenant],
) -> None:
    service, _, tenant = restaurant_fixture
    madrid_tz = ZoneInfo("Europe/Madrid")

    # 1. Request outside operating hours (Friday 18:00 local -> closed)
    closed_dt = datetime(2026, 11, 6, 18, 0, tzinfo=madrid_tz)
    closed_check = await service.check_availability(
        tenant_id=tenant.id,
        target_time=closed_dt,
        party_size=4,
    )
    assert closed_check.is_available is False
    assert closed_check.reason_code == "OUTSIDE_OPERATING_HOURS"

    # 2. Request inside operating hours (Friday 21:00 local -> available)
    open_dt = datetime(2026, 11, 6, 21, 0, tzinfo=madrid_tz)
    open_check = await service.check_availability(
        tenant_id=tenant.id,
        target_time=open_dt,
        party_size=4,
    )
    assert open_check.is_available is True
    assert open_check.reason_code == "AVAILABLE"
    assert len(open_check.candidate_tables) == 1
    assert open_check.candidate_tables[0].table_number == "M-01"


@pytest.mark.asyncio
async def test_overnight_shift_crossing_midnight(
    restaurant_fixture: tuple[ReservationService, InMemoryReservationRepository, Tenant],
) -> None:
    """Verify shifts crossing midnight (e.g. Friday 20:00 -> Saturday 01:30) allow 00:30 Saturday bookings."""
    service, repo, tenant = restaurant_fixture
    madrid_tz = ZoneInfo("Europe/Madrid")

    # Configure Friday (day 4) dinner shift as 20:00 -> 01:30 (overnight into Saturday)
    repo.hours[0].close_time = time(1, 30)

    # Request Saturday 00:30 local (which belongs to Friday night's overnight shift)
    post_midnight_dt = datetime(2026, 11, 7, 0, 30, tzinfo=madrid_tz)
    check = await service.check_availability(
        tenant_id=tenant.id,
        target_time=post_midnight_dt,
        party_size=4,
    )
    assert check.is_available is True
    assert check.shift_name == "Cena"

    # Request Friday 00:30 local (Thursday had no overnight shift) -> must be rejected
    thursday_tail_dt = datetime(2026, 11, 6, 0, 30, tzinfo=madrid_tz)
    closed_check = await service.check_availability(
        tenant_id=tenant.id,
        target_time=thursday_tail_dt,
        party_size=4,
    )
    assert closed_check.is_available is False
    assert closed_check.reason_code == "OUTSIDE_OPERATING_HOURS"



@pytest.mark.asyncio
async def test_atomic_concurrent_booking_prevents_overbooking(
    restaurant_fixture: tuple[ReservationService, InMemoryReservationRepository, Tenant],
) -> None:
    """Simulate two customers attempting to book the last 4-pax table at the exact same millisecond."""
    service, repo, tenant = restaurant_fixture
    madrid_tz = ZoneInfo("Europe/Madrid")
    slot_dt = datetime(2026, 11, 6, 21, 0, tzinfo=madrid_tz)

    async def transactional_booking_attempt(customer_name: str, phone: str) -> Any:
        try:
            cmd = ReservationCreateCommand(
                customer_name=customer_name,
                customer_phone=phone,
                party_size=4,
                reservation_time=slot_dt,
            )
            return await service.create_reservation_atomic(
                tenant_id=tenant.id,
                reservation_data=cmd,
            )
        finally:
            repo.release_locks()

    results = await asyncio.gather(
        transactional_booking_attempt("Ana Gómez", "+34600111222"),
        transactional_booking_attempt("Luis Pérez", "+34600333444"),
        return_exceptions=True,
    )

    successes = [r for r in results if not isinstance(r, Exception)]
    conflicts = [r for r in results if isinstance(r, ReservationConflictError)]

    assert len(successes) == 1
    assert len(conflicts) == 1
    assert conflicts[0].code == "NO_TABLES_AVAILABLE"
    assert len(repo.reservations) == 1

    # Verify that checking availability at 20:00 (when 21:00 is occupied for 90m) offers alternatives or blocks overlap
    overlap_check = await service.check_availability(
        tenant_id=tenant.id,
        target_time=datetime(2026, 11, 6, 21, 30, tzinfo=madrid_tz),
        party_size=4,
    )
    assert overlap_check.is_available is False
    assert overlap_check.reason_code == "NO_CAPACITY_AT_REQUESTED_TIME"


@dataclass
class FakeStep:
    type: str
    id: str = ""
    name: str = ""
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class FakeInteractionResponse:
    id: str
    steps: list[FakeStep]
    output_text: str | None = None


class FakeInteractionsClient:
    """Stub for Google GenAI `client.aio.interactions` verifying multi-step Function Calling."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> FakeInteractionResponse:
        self.calls.append(kwargs)
        call_index = len(self.calls)
        if call_index == 1:
            # First turn: model invokes `book_table` function call
            return FakeInteractionResponse(
                id="inter_turn_1",
                steps=[
                    FakeStep(
                        type="function_call",
                        id="call_book_01",
                        name="book_table",
                        arguments={
                            "customer_name": "Elena Martín",
                            "customer_phone": "+34611223344",
                            "party_size": 4,
                            "reservation_datetime": "2026-11-06T21:00:00",
                            "area_preference": "Salón Principal",
                            "special_requests": "Sin gluten",
                        },
                    )
                ],
                output_text=None,
            )

        # Second turn: receives `function_result` and produces final confirmation text
        return FakeInteractionResponse(
            id="inter_turn_2",
            steps=[FakeStep(type="model_output")],
            output_text="¡Perfecto, Elena! Tu reserva para 4 personas el viernes 6 a las 21:00 en Salón Principal (Mesa M-01) ha quedado confirmada.",
        )


@pytest.mark.asyncio
async def test_agent_service_function_calling_commits_atomic_reservation(
    restaurant_fixture: tuple[ReservationService, InMemoryReservationRepository, Tenant],
) -> None:
    service, repo, tenant = restaurant_fixture
    conv_id = uuid.uuid4()
    conversation = Conversation(
        id=conv_id,
        tenant_id=tenant.id,
        channel_type=ChannelType.WHATSAPP,
        external_user_id="34611223344",
        external_user_name="Elena Martín",
        status=ConversationStatus.BOT_ACTIVE,
        context_state={},
    )

    class FakeConvRepo:
        async def get_conversation_by_id(
            self,
            *,
            tenant_id: uuid.UUID,
            conversation_id: uuid.UUID,
        ) -> Conversation | None:
            return conversation

        async def get_recent_messages(
            self,
            *,
            tenant_id: uuid.UUID,
            conversation_id: uuid.UUID,
            limit: int = 10,
        ) -> list[Any]:
            return []

        async def update_conversation_state(
            self,
            *,
            conversation: Conversation,
            context_state: dict[str, Any] | None = None,
            status: ConversationStatus | None = None,
        ) -> Conversation:
            if context_state is not None:
                conversation.context_state = dict(context_state)
            if status is not None:
                conversation.status = status
            return conversation

    fake_interactions = FakeInteractionsClient()
    agent = AgentService(
        session=None,  # type: ignore[arg-type]
        interactions_client=fake_interactions,
    )
    agent._res_repo = repo  # type: ignore[assignment]
    agent._conv_repo = FakeConvRepo()  # type: ignore[assignment]

    # Wrap create_reservation_atomic to release simulated in-memory lock
    orig_create = service.create_reservation_atomic

    async def wrapped_create(*args: Any, **kwargs: Any) -> Any:
        try:
            return await orig_create(*args, **kwargs)
        finally:
            repo.release_locks()

    service.create_reservation_atomic = wrapped_create  # type: ignore[method-assign]
    agent._reservation_service = service

    turn_result = await agent.process_turn(
        tenant_id=tenant.id,
        conversation_id=conv_id,
        inbound_text="Confírmame la reserva para 4 hoy viernes a las 21:00 a nombre de Elena Martín, somos celíacos.",
    )

    assert turn_result.booked_reservation_id is not None
    assert turn_result.reply_text is not None
    assert "confirmada" in turn_result.reply_text
    assert turn_result.updated_context_state["confirmed_table_number"] == "M-01"
    assert str(turn_result.updated_context_state.get("confirmed_reservation_code", "")).startswith("PLM-")
    assert len(repo.reservations) == 1
    assert repo.reservations[0].special_requests == "Sin gluten"
    assert repo.reservations[0].reservation_code.startswith("PLM-")


@pytest.mark.asyncio
async def test_kitchen_closing_and_simultaneous_quota_and_instagram_phone_validation(
    restaurant_fixture: tuple[ReservationService, InMemoryReservationRepository, Tenant],
) -> None:
    """Verify kitchen closing cutoff, simultaneous venue quota in check_availability, and Instagram IGSID rejection."""
    service, repo, tenant = restaurant_fixture
    madrid_tz = ZoneInfo("Europe/Madrid")

    # 1. Request at 23:15 when shift closes at 23:30 (90m reservation ends at 00:45 > 23:30 + 30m grace)
    late_dt = datetime(2026, 11, 6, 23, 15, tzinfo=madrid_tz)
    late_check = await service.check_availability(
        tenant_id=tenant.id,
        target_time=late_dt,
        party_size=2,
    )
    assert late_check.is_available is False
    assert late_check.reason_code == "OUTSIDE_OPERATING_HOURS"

    # 2. Simultaneous capacity quota exceeded even when physical table exists
    tenant.settings["max_concurrent_party_size"] = 2
    quota_check = await service.check_availability(
        tenant_id=tenant.id,
        target_time=datetime(2026, 11, 6, 21, 0, tzinfo=madrid_tz),
        party_size=4,
    )
    assert quota_check.is_available is False
    assert quota_check.reason_code == "NO_CAPACITY_AT_REQUESTED_TIME"
    tenant.settings["max_concurrent_party_size"] = 50

    # 3. Instagram IGSID passed as customer_phone must be rejected with VALIDATION_ERROR
    ig_conv = Conversation(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        channel_type=ChannelType.INSTAGRAM,
        external_user_id="1589376202478812",
        external_user_name="ig_user",
        status=ConversationStatus.BOT_ACTIVE,
        context_state={},
    )
    agent = AgentService(session=None)  # type: ignore[arg-type]
    agent._res_repo = repo  # type: ignore[assignment]
    agent._reservation_service = service
    tool_output, _ = await agent._execute_tool(
        tool_name="book_table",
        raw_args={
            "customer_name": "Elena Martín",
            "customer_phone": "1589376202478812",
            "party_size": 2,
            "reservation_datetime": "2026-11-06T21:00:00",
        },
        tenant=tenant,
        conversation=ig_conv,
    )
    assert tool_output["status"] == "VALIDATION_ERROR"



def _booking_cmd(
    slot_dt: datetime,
    *,
    name: str = "Ana Gómez",
    phone: str = "+34600111222",
    party_size: int = 4,
) -> ReservationCreateCommand:
    return ReservationCreateCommand(
        customer_name=name,
        customer_phone=phone,
        party_size=party_size,
        reservation_time=slot_dt,
    )


@pytest.mark.asyncio
async def test_event_published_only_after_commit_and_publish_failure_is_swallowed(
    restaurant_fixture: tuple[ReservationService, InMemoryReservationRepository, Tenant],
) -> None:
    """P0-1: commit precedes publish; a publish failure never breaks a confirmed booking."""
    service, repo, tenant = restaurant_fixture
    madrid_tz = ZoneInfo("Europe/Madrid")
    slot_dt = datetime(2026, 11, 6, 21, 0, tzinfo=madrid_tz)
    publisher = service._event_publisher  # type: ignore[attr-defined]
    session = service._session  # type: ignore[attr-defined]

    created = await service.create_reservation_atomic(
        tenant_id=tenant.id,
        reservation_data=_booking_cmd(slot_dt),
    )
    assert session.commit_calls == 1
    # At publish time the commit had already happened (locks released).
    assert publisher.commit_calls_at_publish == [1]
    assert len(publisher.published) == 1
    assert publisher.published[0]["id"] == str(created.id)

    # Second booking with a failing publisher: still confirmed, no exception.
    failing = RecordingEventPublisher(session, fail=True)
    service._event_publisher = failing  # type: ignore[assignment]
    created_2 = await service.create_reservation_atomic(
        tenant_id=tenant.id,
        reservation_data=_booking_cmd(
            datetime(2026, 11, 13, 21, 0, tzinfo=madrid_tz),
            name="Luis Pérez",
            phone="+34600333444",
        ),
    )
    assert created_2.status == ReservationStatus.CONFIRMED
    assert len(repo.reservations) == 2
    assert session.commit_calls == 2


def test_tool_descriptions_route_cancellations_and_changes_to_human() -> None:
    """P0-2: book_table must never be used to cancel/modify; escalate_to_human must."""
    declarations = {d["name"]: d["description"] for d in get_playmatic_tool_declarations()}
    book_desc = declarations["book_table"].lower()
    escalate_desc = declarations["escalate_to_human"].lower()
    assert "cancelar o modificar" in book_desc
    assert "escalate_to_human" in book_desc
    assert "cancelación o modificación" in escalate_desc
    assert "book_table" in escalate_desc


@pytest.mark.asyncio
async def test_past_and_too_far_in_advance_reservations_are_rejected(
    restaurant_fixture: tuple[ReservationService, InMemoryReservationRepository, Tenant],
) -> None:
    """P0-3: past slots and bookings beyond the 90-day horizon are rejected."""
    service, repo, tenant = restaurant_fixture
    madrid_tz = ZoneInfo("Europe/Madrid")
    # Fixture clock: 2026-11-01 12:00 UTC.
    past_dt = datetime(2026, 10, 30, 21, 0, tzinfo=madrid_tz)
    far_dt = datetime(2026, 11, 1, 21, 0, tzinfo=madrid_tz) + timedelta(days=120)

    past_check = await service.check_availability(
        tenant_id=tenant.id, target_time=past_dt, party_size=4
    )
    assert past_check.is_available is False
    assert past_check.reason_code == "PAST_RESERVATION_TIME"

    far_check = await service.check_availability(
        tenant_id=tenant.id, target_time=far_dt, party_size=4
    )
    assert far_check.is_available is False
    assert far_check.reason_code == "TOO_FAR_IN_ADVANCE"

    with pytest.raises(ReservationConflictError) as past_exc:
        await service.create_reservation_atomic(
            tenant_id=tenant.id, reservation_data=_booking_cmd(past_dt)
        )
    assert past_exc.value.code == "PAST_RESERVATION_TIME"
    repo.release_locks()

    with pytest.raises(ReservationConflictError) as far_exc:
        await service.create_reservation_atomic(
            tenant_id=tenant.id, reservation_data=_booking_cmd(far_dt)
        )
    assert far_exc.value.code == "TOO_FAR_IN_ADVANCE"
    repo.release_locks()
    assert repo.reservations == []


@pytest.mark.asyncio
async def test_emergency_pause_blocks_create_reservation_atomic(
    restaurant_fixture: tuple[ReservationService, InMemoryReservationRepository, Tenant],
) -> None:
    """P0-4: emergency_booking_pause is enforced on create, not only on check."""
    service, repo, tenant = restaurant_fixture
    madrid_tz = ZoneInfo("Europe/Madrid")
    slot_dt = datetime(2026, 11, 6, 21, 0, tzinfo=madrid_tz)
    tenant.settings["emergency_booking_pause"] = {
        "enabled": True,
        "date": "2026-11-06",
        "shift": "cena",
    }

    check = await service.check_availability(
        tenant_id=tenant.id, target_time=slot_dt, party_size=4
    )
    assert check.is_available is False
    assert check.reason_code == "SHIFT_CLOSED_BY_MANAGER"

    with pytest.raises(ReservationConflictError) as exc:
        await service.create_reservation_atomic(
            tenant_id=tenant.id, reservation_data=_booking_cmd(slot_dt)
        )
    assert exc.value.code == "SHIFT_CLOSED_BY_MANAGER"
    repo.release_locks()
    assert repo.reservations == []


@pytest.mark.asyncio
async def test_duplicate_create_is_idempotent(
    restaurant_fixture: tuple[ReservationService, InMemoryReservationRepository, Tenant],
) -> None:
    """P0-5: retrying the same booking returns the existing reservation, no second table."""
    service, repo, tenant = restaurant_fixture
    madrid_tz = ZoneInfo("Europe/Madrid")
    slot_dt = datetime(2026, 11, 6, 21, 0, tzinfo=madrid_tz)
    publisher = service._event_publisher  # type: ignore[attr-defined]

    first = await service.create_reservation_atomic(
        tenant_id=tenant.id,
        reservation_data=_booking_cmd(slot_dt, phone="+34 600 111 222"),
    )
    # Retry with the same number in national format.
    replay = await service.create_reservation_atomic(
        tenant_id=tenant.id,
        reservation_data=_booking_cmd(slot_dt, phone="600111222"),
    )
    assert replay.id == first.id
    assert replay.reservation_code == first.reservation_code
    assert replay.table_number == first.table_number
    assert len(repo.reservations) == 1
    # The event is published once, for the original creation only.
    assert len(publisher.published) == 1
