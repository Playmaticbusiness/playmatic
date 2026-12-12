import base64
from datetime import datetime, timezone
from typing import Any
import uuid

from fastapi.testclient import TestClient
import pytest

from app.api.deps import get_arq_pool, get_db_session, get_rate_limiter, get_redis_client
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import (
    create_token_pair,
    decode_jwt_token,
    hash_password,
    verify_password,
)
from app.domain.enums import (
    ChannelType,
    ConversationStatus,
    MessageDeliveryStatus,
    MessageSenderType,
    ReservationStatus,
    UserRole,
)
from app.domain.models.conversation import Conversation, Message
from app.domain.models.reservation import Reservation
from app.domain.models.tenant import Tenant
from app.domain.models.user import User
from app.main import app
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.reservation_repository import ReservationRepository
from app.repositories.user_repository import UserRepository
from app.services.agent_service import AgentService
from app.services.meta_client import MetaGraphClient, OutboundDispatchResult
from app.services.notification_service import NotificationService


class FakeArqPool:
    """In-memory ARQ pool stub capturing enqueued jobs."""

    def __init__(self) -> None:
        self.jobs: list[tuple[str, dict[str, Any]]] = []

    async def enqueue_job(self, function_name: str, payload: dict[str, Any]) -> None:
        self.jobs.append((function_name, payload))


class FakeMultiTenantStore:
    """In-memory multi-tenant state backing repository methods for dashboard & auth tests."""

    def __init__(self) -> None:
        now = datetime.now(tz=timezone.utc)
        self.tenant_a = Tenant(
            id=uuid.uuid4(),
            name="Restaurante Tenant A",
            slug="tenant-a",
            timezone="Europe/Madrid",
            contact_email="reservas@tenanta.es",
            is_active=True,
            settings={"notification_email": "alertas@tenanta.es"},
            created_at=now,
            updated_at=now,
        )
        self.tenant_b = Tenant(
            id=uuid.uuid4(),
            name="Restaurante Tenant B",
            slug="tenant-b",
            timezone="Europe/Madrid",
            contact_email="reservas@tenantb.es",
            is_active=True,
            settings={"notification_email": "alertas@tenantb.es"},
            created_at=now,
            updated_at=now,
        )

        self.user_a_owner = User(
            id=uuid.uuid4(),
            tenant_id=self.tenant_a.id,
            email="owner@tenanta.es",
            hashed_password=hash_password("SecretPass123!"),
            full_name="Owner Tenant A",
            role=UserRole.OWNER,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        self.user_b_owner = User(
            id=uuid.uuid4(),
            tenant_id=self.tenant_b.id,
            email="owner@tenantb.es",
            hashed_password=hash_password("SecretPass456!"),
            full_name="Owner Tenant B",
            role=UserRole.OWNER,
            is_active=True,
            created_at=now,
            updated_at=now,
        )

        self.res_b = Reservation(
            id=uuid.uuid4(),
            tenant_id=self.tenant_b.id,
            conversation_id=None,
            table_id=None,
            customer_name="Cliente Privado B",
            customer_phone="+34600999888",
            customer_email="cliente@tenantb.es",
            party_size=2,
            reservation_time=now,
            duration_minutes=90,
            status=ReservationStatus.CONFIRMED,
            special_requests="Mesa tranquila",
            created_at=now,
            updated_at=now,
        )

        self.conv_a = Conversation(
            id=uuid.uuid4(),
            tenant_id=self.tenant_a.id,
            channel_credential_id=None,
            channel_type=ChannelType.WHATSAPP,
            external_user_id="34611000111",
            external_user_name="Carlos Cliente A",
            status=ConversationStatus.BOT_ACTIVE,
            last_message_at=now,
            context_state={},
            created_at=now,
            updated_at=now,
        )
        self.conv_b = Conversation(
            id=uuid.uuid4(),
            tenant_id=self.tenant_b.id,
            channel_credential_id=None,
            channel_type=ChannelType.WHATSAPP,
            external_user_id="34622000222",
            external_user_name="Lucía Cliente B",
            status=ConversationStatus.BOT_ACTIVE,
            last_message_at=now,
            context_state={},
            created_at=now,
            updated_at=now,
        )
        self.messages: list[Message] = []


class DummyAsyncSession:
    async def commit(self) -> None:
        pass

    async def refresh(self, obj: Any) -> None:
        pass

    async def flush(self) -> None:
        pass


@pytest.fixture
def dashboard_test_env(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[TestClient, FakeMultiTenantStore, FakeArqPool]:
    store = FakeMultiTenantStore()
    fake_arq = FakeArqPool()

    # Patch UserRepository methods against FakeMultiTenantStore
    async def _get_by_email_for_login(
        self: Any,
        *,
        email: str,
        tenant_slug: str | None = None,
    ) -> User | None:
        for u in (store.user_a_owner, store.user_b_owner):
            if u.email == email.lower():
                return u
        return None

    async def _get_active_by_id_and_tenant(
        self: Any,
        *,
        user_id: uuid.UUID,
        tenant_id: uuid.UUID,
    ) -> User | None:
        for u in (store.user_a_owner, store.user_b_owner):
            if u.id == user_id and u.tenant_id == tenant_id and u.is_active:
                return u
        return None

    async def _get_tenant(
        self: Any,
        tenant_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Tenant | None:
        for t in (store.tenant_a, store.tenant_b):
            if t.id == tenant_id:
                return t
        return None

    async def _get_reservation_by_id(
        self: Any,
        *,
        tenant_id: uuid.UUID,
        reservation_id: uuid.UUID,
    ) -> Reservation | None:
        if store.res_b.id == reservation_id and store.res_b.tenant_id == tenant_id:
            return store.res_b
        return None

    async def _get_conversation_by_id(
        self: Any,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> Conversation | None:
        for c in (store.conv_a, store.conv_b):
            if c.id == conversation_id and c.tenant_id == tenant_id:
                return c
        return None

    async def _update_conversation_state(
        self: Any,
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

    async def _create_message_idempotent(
        self: Any,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        external_message_id: str,
        channel_type: ChannelType,
        sender_type: MessageSenderType,
        message_type: str,
        content: str,
        raw_payload: dict[str, Any],
        delivery_status: MessageDeliveryStatus,
        sent_at: datetime,
    ) -> Message | None:
        now = datetime.now(tz=timezone.utc)
        msg = Message(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            external_message_id=external_message_id,
            channel_type=channel_type,
            sender_type=sender_type,
            message_type=message_type,
            content=content,
            raw_payload=raw_payload,
            delivery_status=delivery_status,
            sent_at=sent_at,
            created_at=now,
            updated_at=now,
        )
        store.messages.append(msg)
        return msg

    async def _send_text_message(self: Any, **kwargs: Any) -> OutboundDispatchResult:
        return OutboundDispatchResult(
            external_message_id=f"wamid.test_{uuid.uuid4().hex[:12]}",
            raw_response={"messages": [{"id": "wamid.test"}]},
        )

    monkeypatch.setattr(MetaGraphClient, "send_text_message", _send_text_message)
    monkeypatch.setattr(UserRepository, "get_by_email_for_login", _get_by_email_for_login)
    monkeypatch.setattr(
        UserRepository, "get_active_by_id_and_tenant", _get_active_by_id_and_tenant
    )
    monkeypatch.setattr(ReservationRepository, "get_tenant", _get_tenant)
    monkeypatch.setattr(
        ReservationRepository, "get_reservation_by_id", _get_reservation_by_id
    )
    monkeypatch.setattr(
        ConversationRepository, "get_conversation_by_id", _get_conversation_by_id
    )
    monkeypatch.setattr(
        ConversationRepository, "update_conversation_state", _update_conversation_state
    )
    monkeypatch.setattr(
        ConversationRepository, "create_message_idempotent", _create_message_idempotent
    )

    async def _override_db() -> Any:
        yield DummyAsyncSession()

    class DummyRedis:
        async def publish(self, channel: str, message: str) -> int:
            return 1

    dummy_redis = DummyRedis()

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_redis_client] = lambda: dummy_redis
    app.dependency_overrides[get_arq_pool] = lambda: fake_arq
    app.dependency_overrides[get_rate_limiter] = lambda: SlidingWindowRateLimiter(dummy_redis)  # type: ignore[arg-type]

    client = TestClient(app)
    yield client, store, fake_arq
    app.dependency_overrides.clear()


def test_password_hashing_and_jwt_login_flow(
    dashboard_test_env: tuple[TestClient, FakeMultiTenantStore, FakeArqPool],
) -> None:
    client, store, _ = dashboard_test_env

    # Verify scrypt password hash & constant-time verification
    hashed = hash_password("PlaymaticSecure2026!")
    assert verify_password("PlaymaticSecure2026!", hashed) is True
    assert verify_password("WrongPassword", hashed) is False

    # Login via POST /api/v1/auth/login
    res = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@tenanta.es", "password": "SecretPass123!"},
    )
    assert res.status_code == 200
    body = res.json()
    assert "access_token" in body
    assert "refresh_token" in body
    assert body["user"]["tenant_id"] == str(store.tenant_a.id)
    assert body["user"]["role"] == "OWNER"

    decoded = decode_jwt_token(body["access_token"], expected_type="access")
    assert decoded.tenant_id == store.tenant_a.id
    assert decoded.sub == store.user_a_owner.id


def test_strict_multi_tenant_isolation_blocks_cross_tenant_access(
    dashboard_test_env: tuple[TestClient, FakeMultiTenantStore, FakeArqPool],
) -> None:
    """Ensure Tenant A's JWT cannot access or mutate Tenant B's reservations or conversations."""
    client, store, _ = dashboard_test_env

    access_token_a, _ = create_token_pair(
        user_id=store.user_a_owner.id,
        tenant_id=store.tenant_a.id,
        role=UserRole.OWNER,
    )
    headers_a = {"Authorization": f"Bearer {access_token_a}"}

    # 1. Attempt to PATCH Tenant B's reservation using Tenant A's token -> 404 Not Found
    patch_res = client.patch(
        f"/api/v1/dashboard/reservations/{store.res_b.id}",
        headers=headers_a,
        json={"status": "CANCELLED"},
    )
    assert patch_res.status_code == 404
    assert store.res_b.status == ReservationStatus.CONFIRMED

    # 2. Attempt to read messages or reply to Tenant B's conversation using Tenant A's token -> 404 Not Found
    msg_res = client.get(
        f"/api/v1/dashboard/conversations/{store.conv_b.id}/messages",
        headers=headers_a,
    )
    assert msg_res.status_code == 404

    reply_res = client.post(
        f"/api/v1/dashboard/conversations/{store.conv_b.id}/reply",
        headers=headers_a,
        json={"content": "Intento de intrusión desde Tenant A"},
    )
    assert reply_res.status_code == 404


@pytest.mark.asyncio
async def test_manual_takeover_and_reply_pauses_bot_and_enqueues_alert(
    dashboard_test_env: tuple[TestClient, FakeMultiTenantStore, FakeArqPool],
) -> None:
    """Verify taking over a conversation switches it to HUMAN_HANDOFF, sends HUMAN_AGENT message, and pauses AgentService."""
    client, store, fake_arq = dashboard_test_env

    access_token_a, _ = create_token_pair(
        user_id=store.user_a_owner.id,
        tenant_id=store.tenant_a.id,
        role=UserRole.OWNER,
    )
    headers_a = {"Authorization": f"Bearer {access_token_a}"}

    # 1. Takeover conversation -> HUMAN_HANDOFF
    takeover_res = client.post(
        f"/api/v1/dashboard/conversations/{store.conv_a.id}/takeover",
        headers=headers_a,
        json={
            "status": "HUMAN_HANDOFF",
            "reason": "Grupo de 18 personas solicita menú degustación cerrado",
        },
    )
    assert takeover_res.status_code == 200
    assert takeover_res.json()["status"] == "HUMAN_HANDOFF"
    assert store.conv_a.status == ConversationStatus.HUMAN_HANDOFF
    assert len(fake_arq.jobs) == 1
    assert fake_arq.jobs[0][0] == "dispatch_transactional_email"
    assert fake_arq.jobs[0][1]["event_type"] == "human_handoff_alert"

    # 2. Send manual reply as HUMAN_AGENT
    reply_res = client.post(
        f"/api/v1/dashboard/conversations/{store.conv_a.id}/reply",
        headers=headers_a,
        json={"content": "Hola Carlos, soy el encargado. Te paso las opciones de grupo."},
    )
    assert reply_res.status_code == 201
    reply_data = reply_res.json()
    assert reply_data["sender_type"] == "HUMAN_AGENT"
    assert reply_data["content"] == "Hola Carlos, soy el encargado. Te paso las opciones de grupo."

    # 3. Verify AgentService skips auto-reply while conversation is in HUMAN_HANDOFF
    agent = AgentService(session=DummyAsyncSession())  # type: ignore[arg-type]
    turn_outcome = await agent.process_turn(
        tenant_id=store.tenant_a.id,
        conversation_id=store.conv_a.id,
        inbound_text="Vale, muchas gracias, quedo a la espera.",
    )
    assert turn_outcome.reply_text is None
    assert turn_outcome.conversation_status == ConversationStatus.HUMAN_HANDOFF


def test_notification_service_generates_valid_ics_attachment() -> None:
    res_id = uuid.uuid4()
    start_utc = datetime(2026, 11, 6, 20, 0, tzinfo=timezone.utc)
    payload = NotificationService.build_reservation_confirmation_payload(
        tenant_id=uuid.uuid4(),
        restaurant_name="Asador Playmatic",
        notification_email="reservas@playmatic.es",
        reservation_id=res_id,
        customer_name="Marta Sánchez",
        customer_phone="+34600112233",
        customer_email="marta@example.com",
        party_size=4,
        reservation_time_utc=start_utc,
        reservation_time_local_str="2026-11-06 21:00",
        duration_minutes=90,
        table_number="M-04",
        area_name="Salón Principal",
        special_requests="Alergia a frutos secos",
    )
    assert payload is not None
    assert len(payload.to) == 2
    assert len(payload.attachment) == 1
    ics_decoded = base64.b64decode(payload.attachment[0].content).decode("utf-8")
    assert "BEGIN:VCALENDAR" in ics_decoded
    assert f"UID:res-{res_id}@playmatic.es" in ics_decoded
    assert "SUMMARY:Reserva en Asador Playmatic (4 pax)" in ics_decoded


def test_analytics_after_hours_and_customer_recurrence_helpers() -> None:
    from datetime import time
    from zoneinfo import ZoneInfo
    from app.api.v1.endpoints.dashboard_analytics import (
        _is_timestamp_within_open_hours,
        _normalize_customer_key,
    )
    from app.domain.models.reservation import OperatingHours

    tz = ZoneInfo("Europe/Madrid")
    tenant_id = uuid.uuid4()
    monday_shifts = [
        OperatingHours(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            day_of_week=0,
            shift_name="Comida",
            open_time=time(13, 0),
            close_time=time(16, 30),
            is_closed=False,
        ),
        OperatingHours(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            day_of_week=0,
            shift_name="Cena",
            open_time=time(20, 0),
            close_time=time(23, 30),
            is_closed=False,
        ),
    ]
    hours_by_day = {0: monday_shifts}

    # Monday 2026-11-09 at 14:15 (inside Comida shift) -> True (open)
    in_hours_dt = datetime(2026, 11, 9, 14, 15, tzinfo=tz)
    assert _is_timestamp_within_open_hours(in_hours_dt, hours_by_day) is True

    # Monday 2026-11-09 at 02:30 AM (after hours) -> False (closed)
    after_hours_night = datetime(2026, 11, 9, 2, 30, tzinfo=tz)
    assert _is_timestamp_within_open_hours(after_hours_night, hours_by_day) is False

    # Monday 2026-11-09 at 18:10 (between Comida and Cena) -> False (closed)
    between_shifts_dt = datetime(2026, 11, 9, 18, 10, tzinfo=tz)
    assert _is_timestamp_within_open_hours(between_shifts_dt, hours_by_day) is False

    # Customer normalization matches +34 and local Spanish phone numbers
    assert _normalize_customer_key("Carlos", "+34 611 22 33 44") == _normalize_customer_key(
        "Carlos Ruiz", "611223344"
    )
    assert _normalize_customer_key("@maria_gomez", "") == "ig:@maria_gomez"

