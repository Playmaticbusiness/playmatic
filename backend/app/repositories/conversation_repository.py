from datetime import datetime
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import (
    ChannelType,
    ConversationStatus,
    MessageDeliveryStatus,
    MessageSenderType,
)
from app.domain.models.conversation import Conversation, Message


class ConversationRepository:
    """Multi-tenant repository for atomic Conversation and Message persistence."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def upsert_conversation(
        self,
        *,
        tenant_id: uuid.UUID,
        channel_credential_id: uuid.UUID | None,
        channel_type: ChannelType,
        external_user_id: str,
        external_user_name: str | None,
        message_timestamp: datetime,
    ) -> Conversation:
        """Atomically create or update a Conversation for (tenant_id, channel_type, external_user_id)."""
        insert_stmt = pg_insert(Conversation).values(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            channel_credential_id=channel_credential_id,
            channel_type=channel_type,
            external_user_id=external_user_id,
            external_user_name=external_user_name,
            status=ConversationStatus.BOT_ACTIVE,
            last_message_at=message_timestamp,
            context_state={},
        )

        update_values: dict[str, Any] = {
            "last_message_at": message_timestamp,
            "channel_credential_id": channel_credential_id,
        }
        if external_user_name:
            update_values["external_user_name"] = external_user_name

        upsert_stmt = (
            insert_stmt.on_conflict_do_update(
                constraint="uq_conversations_tenant_channel_external_user",
                set_=update_values,
            )
            .returning(Conversation)
        )

        result = await self._session.execute(upsert_stmt)
        return result.scalar_one()

    async def create_message_idempotent(
        self,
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
        """Insert a Message idempotently using ON CONFLICT DO NOTHING on (tenant_id, external_message_id).

        Returns the created `Message` instance, or `None` if a message with the same
        `external_message_id` was already processed for this tenant.
        """
        insert_stmt = (
            pg_insert(Message)
            .values(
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
            )
            .on_conflict_do_nothing(
                constraint="uq_messages_tenant_external_message_id",
            )
            .returning(Message)
        )
        result = await self._session.execute(insert_stmt)
        return result.scalar_one_or_none()

    async def get_conversation_by_id(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> Conversation | None:
        """Fetch a conversation enforcing strict tenant_id isolation."""
        stmt = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.tenant_id == tenant_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_recent_messages(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        limit: int = 12,
    ) -> list[Message]:
        """Fetch the most recent messages of a conversation ordered chronologically."""
        stmt = (
            select(Message)
            .where(
                Message.tenant_id == tenant_id,
                Message.conversation_id == conversation_id,
            )
            .order_by(Message.sent_at.desc())
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        messages = list(result.scalars().all())
        messages.reverse()
        return messages

    async def update_conversation_state(
        self,
        *,
        conversation: Conversation,
        context_state: dict[str, Any] | None = None,
        status: ConversationStatus | None = None,
    ) -> Conversation:
        """Update conversation context_state JSONB and/or orchestration status."""
        if context_state is not None:
            conversation.context_state = dict(context_state)
        if status is not None:
            conversation.status = status
        await self._session.flush()
        return conversation

    async def list_conversations_paginated(
        self,
        *,
        tenant_id: uuid.UUID,
        channel_type: ChannelType | None = None,
        status: ConversationStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[int, list[Conversation]]:
        """List conversations for a tenant with optional channel/status filters and pagination."""
        from sqlalchemy import func as sa_func

        conditions = [Conversation.tenant_id == tenant_id]
        if channel_type is not None:
            conditions.append(Conversation.channel_type == channel_type)
        if status is not None:
            conditions.append(Conversation.status == status)

        count_stmt = select(sa_func.count(Conversation.id)).where(*conditions)
        total = int((await self._session.execute(count_stmt)).scalar_one())

        items_stmt = (
            select(Conversation)
            .where(*conditions)
            .order_by(Conversation.last_message_at.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self._session.execute(items_stmt)).scalars().all())
        return total, items

    async def list_messages_paginated(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[int, list[Message]]:
        """List chronological messages for a specific tenant conversation."""
        from sqlalchemy import func as sa_func

        conditions = [
            Message.tenant_id == tenant_id,
            Message.conversation_id == conversation_id,
        ]
        count_stmt = select(sa_func.count(Message.id)).where(*conditions)
        total = int((await self._session.execute(count_stmt)).scalar_one())

        items_stmt = (
            select(Message)
            .where(*conditions)
            .order_by(Message.sent_at.asc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self._session.execute(items_stmt)).scalars().all())
        return total, items


