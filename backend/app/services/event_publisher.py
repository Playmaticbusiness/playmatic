from datetime import datetime, timezone
from enum import Enum
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field
import structlog

from app.core.redis import get_redis_client

logger = structlog.get_logger(__name__)


class EventType(str, Enum):
    """Real-time domain event types broadcast over tenant-scoped Redis Pub/Sub channels."""

    MESSAGE_RECEIVED = "MESSAGE_RECEIVED"
    MESSAGE_SENT = "MESSAGE_SENT"
    CONVERSATION_STATUS_CHANGED = "CONVERSATION_STATUS_CHANGED"
    STATUS_CHANGED = "STATUS_CHANGED"
    RESERVATION_CREATED = "RESERVATION_CREATED"
    RESERVATION_STATUS_UPDATED = "RESERVATION_STATUS_UPDATED"


class RealtimeEventEnvelope(BaseModel):
    """Strict Pydantic v2 envelope serialized to JSON and published to `tenant:{tenant_id}:events`."""

    model_config = ConfigDict(frozen=True)

    event_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    event_type: EventType
    tenant_id: uuid.UUID
    timestamp: datetime = Field(default_factory=lambda: datetime.now(tz=timezone.utc))
    data: dict[str, Any]


def get_tenant_events_channel(tenant_id: uuid.UUID | str) -> str:
    """Return the strictly isolated Redis Pub/Sub channel name for a specific tenant."""
    return f"tenant:{tenant_id}:events"


class EventPublisher:
    """Asynchronous Redis Pub/Sub publisher with strict multi-tenant channel isolation.

    Designed to be non-blocking and resilient: if Redis is unavailable (e.g. during
    isolated unit tests without a live Redis pool), publication failures are logged
    without aborting the caller's database transaction.
    """

    def __init__(self, redis_client: Any | None = None) -> None:
        self._redis_client = redis_client

    def _resolve_redis(self) -> Any | None:
        if self._redis_client is not None:
            return self._redis_client
        try:
            return get_redis_client()
        except RuntimeError:
            return None

    async def publish_event(
        self,
        *,
        tenant_id: uuid.UUID,
        event_type: EventType,
        data: dict[str, Any],
    ) -> RealtimeEventEnvelope | None:
        """Validate and publish a typed event to `tenant:{tenant_id}:events`."""
        envelope = RealtimeEventEnvelope(
            event_type=event_type,
            tenant_id=tenant_id,
            data=data,
        )
        redis_conn = self._resolve_redis()
        if redis_conn is None:
            logger.debug(
                "realtime_event_skipped_no_redis",
                tenant_id=str(tenant_id),
                event_type=event_type.value,
            )
            return None

        channel = get_tenant_events_channel(tenant_id)
        payload_json = envelope.model_dump_json()

        try:
            receivers = await redis_conn.publish(channel, payload_json)
            logger.info(
                "realtime_event_published",
                channel=channel,
                event_id=str(envelope.event_id),
                event_type=event_type.value,
                tenant_id=str(tenant_id),
                receivers=receivers,
            )
            return envelope
        except Exception as exc:
            logger.warning(
                "realtime_event_publish_failed",
                channel=channel,
                event_type=event_type.value,
                tenant_id=str(tenant_id),
                error=str(exc),
            )
            return None

    async def publish_message_received(
        self,
        *,
        tenant_id: uuid.UUID,
        message: dict[str, Any],
        conversation: dict[str, Any],
    ) -> RealtimeEventEnvelope | None:
        """Broadcast `MESSAGE_RECEIVED` when a customer message arrives from WhatsApp or Instagram."""
        return await self.publish_event(
            tenant_id=tenant_id,
            event_type=EventType.MESSAGE_RECEIVED,
            data={
                "message": message,
                "conversation": conversation,
            },
        )

    async def publish_message_sent(
        self,
        *,
        tenant_id: uuid.UUID,
        message: dict[str, Any],
        conversation: dict[str, Any],
    ) -> RealtimeEventEnvelope | None:
        """Broadcast `MESSAGE_SENT` when the AI bot or a human agent replies to a customer."""
        return await self.publish_event(
            tenant_id=tenant_id,
            event_type=EventType.MESSAGE_SENT,
            data={
                "message": message,
                "conversation": conversation,
            },
        )

    async def publish_conversation_status_changed(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation: dict[str, Any],
        reason: str | None = None,
    ) -> RealtimeEventEnvelope | None:
        """Broadcast `CONVERSATION_STATUS_CHANGED` on transition between `BOT_ACTIVE` and `HUMAN_HANDOFF`."""
        return await self.publish_event(
            tenant_id=tenant_id,
            event_type=EventType.CONVERSATION_STATUS_CHANGED,
            data={
                "conversation": conversation,
                "reason": reason,
            },
        )

    async def publish_reservation_created(
        self,
        *,
        tenant_id: uuid.UUID,
        reservation: dict[str, Any],
    ) -> RealtimeEventEnvelope | None:
        """Broadcast `RESERVATION_CREATED` when a new reservation is confirmed."""
        return await self.publish_event(
            tenant_id=tenant_id,
            event_type=EventType.RESERVATION_CREATED,
            data={"reservation": reservation},
        )

    async def publish_reservation_status_updated(
        self,
        *,
        tenant_id: uuid.UUID,
        reservation: dict[str, Any],
    ) -> RealtimeEventEnvelope | None:
        """Broadcast `RESERVATION_STATUS_UPDATED` when a reservation status or table changes."""
        return await self.publish_event(
            tenant_id=tenant_id,
            event_type=EventType.RESERVATION_STATUS_UPDATED,
            data={"reservation": reservation},
        )
