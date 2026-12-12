import json
from typing import Any
import uuid

import pytest

from app.api.v1.endpoints.realtime import format_sse_frame
from app.services.event_publisher import (
    EventPublisher,
    EventType,
    get_tenant_events_channel,
)


class FakeRedisPubSubClient:
    """In-memory fake Redis client capturing published messages per channel."""

    def __init__(self) -> None:
        self.published: list[tuple[str, str]] = []

    async def publish(self, channel: str, message: str) -> int:
        self.published.append((channel, message))
        return 1


@pytest.mark.asyncio
async def test_event_publisher_strict_tenant_channel_isolation() -> None:
    """Verify each tenant's events are published exclusively to `tenant:{tenant_id}:events`."""
    fake_redis = FakeRedisPubSubClient()
    publisher = EventPublisher(redis_client=fake_redis)

    tenant_a = uuid.uuid4()
    tenant_b = uuid.uuid4()

    env_a = await publisher.publish_message_received(
        tenant_id=tenant_a,
        message={"id": str(uuid.uuid4()), "content": "Hola, mesa para 4"},
        conversation={"id": str(uuid.uuid4()), "status": "BOT_ACTIVE"},
    )
    env_b = await publisher.publish_reservation_created(
        tenant_id=tenant_b,
        reservation={"id": str(uuid.uuid4()), "party_size": 2, "status": "CONFIRMED"},
    )

    assert env_a is not None
    assert env_b is not None
    assert len(fake_redis.published) == 2

    ch_a, raw_a = fake_redis.published[0]
    ch_b, raw_b = fake_redis.published[1]

    assert ch_a == get_tenant_events_channel(tenant_a)
    assert ch_b == get_tenant_events_channel(tenant_b)
    assert ch_a != ch_b

    parsed_a: dict[str, Any] = json.loads(raw_a)
    parsed_b: dict[str, Any] = json.loads(raw_b)

    assert parsed_a["event_type"] == EventType.MESSAGE_RECEIVED.value
    assert parsed_a["tenant_id"] == str(tenant_a)
    assert parsed_a["data"]["message"]["content"] == "Hola, mesa para 4"

    assert parsed_b["event_type"] == EventType.RESERVATION_CREATED.value
    assert parsed_b["tenant_id"] == str(tenant_b)
    assert parsed_b["data"]["reservation"]["party_size"] == 2


@pytest.mark.asyncio
async def test_all_event_types_serialization() -> None:
    """Verify all 5 domain EventType helpers serialize valid RealtimeEventEnvelope payloads."""
    fake_redis = FakeRedisPubSubClient()
    publisher = EventPublisher(redis_client=fake_redis)
    tenant_id = uuid.uuid4()

    await publisher.publish_message_received(
        tenant_id=tenant_id,
        message={"id": "m1"},
        conversation={"id": "c1"},
    )
    await publisher.publish_message_sent(
        tenant_id=tenant_id,
        message={"id": "m2"},
        conversation={"id": "c1"},
    )
    await publisher.publish_conversation_status_changed(
        tenant_id=tenant_id,
        conversation={"id": "c1", "status": "HUMAN_HANDOFF"},
        reason="Grupo grande",
    )
    await publisher.publish_reservation_created(
        tenant_id=tenant_id,
        reservation={"id": "r1", "status": "CONFIRMED"},
    )
    await publisher.publish_reservation_status_updated(
        tenant_id=tenant_id,
        reservation={"id": "r1", "status": "COMPLETED"},
    )

    emitted_types = [json.loads(payload)["event_type"] for _, payload in fake_redis.published]
    assert emitted_types == [
        "MESSAGE_RECEIVED",
        "MESSAGE_SENT",
        "CONVERSATION_STATUS_CHANGED",
        "RESERVATION_CREATED",
        "RESERVATION_STATUS_UPDATED",
    ]


def test_format_sse_frame() -> None:
    """Verify W3C Server-Sent Events frame formatting."""
    frame = format_sse_frame(
        data='{"hello":"world"}',
        event="MESSAGE_RECEIVED",
        event_id="evt-123",
        retry_ms=3000,
    )
    assert "id: evt-123\n" in frame
    assert "event: MESSAGE_RECEIVED\n" in frame
    assert "retry: 3000\n" in frame
    assert 'data: {"hello":"world"}\n\n' in frame


def test_floor_plan_live_status_schemas() -> None:
    """Verify FloorPlanSummaryStats and TableLiveStatusItem Pydantic v2 schemas."""
    from datetime import datetime, timezone
    from app.schemas.dashboard import (
        FloorPlanSummaryStats,
        TableLiveStatusItem,
        TableLiveStatusResponse,
        TableOccupancyState,
    )

    now = datetime.now(tz=timezone.utc)
    tenant_id = uuid.uuid4()
    area_id = uuid.uuid4()
    table_id = uuid.uuid4()

    item = TableLiveStatusItem(
        id=table_id,
        tenant_id=tenant_id,
        area_id=area_id,
        area_name="Salón Principal",
        table_number="S-01",
        capacity_min=2,
        capacity_max=4,
        is_combinable=True,
        is_active=True,
        occupancy_state=TableOccupancyState.VACANT,
    )
    summary = FloorPlanSummaryStats(
        total_tables=1,
        active_tables=1,
        vacant_tables=1,
        reserved_tables=0,
        occupied_tables=0,
        inactive_tables=0,
        total_capacity_pax=4,
        occupied_or_reserved_pax=0,
        seated_pax=0,
        occupancy_percentage=0.0,
    )
    resp = TableLiveStatusResponse(
        evaluated_at_utc=now,
        evaluated_at_local_iso=now.isoformat(),
        timezone="Europe/Madrid",
        shift_name="Cena",
        is_within_operating_hours=True,
        summary=summary,
        areas=[],
        tables=[item],
    )
    assert resp.tables[0].occupancy_state == TableOccupancyState.VACANT
    assert resp.summary.total_capacity_pax == 4
