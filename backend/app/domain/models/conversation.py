from datetime import datetime
from typing import TYPE_CHECKING, Any
import uuid

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.domain.enums import (
    ChannelType,
    ConversationStatus,
    MessageDeliveryStatus,
    MessageSenderType,
)

if TYPE_CHECKING:
    from app.domain.models.channel_credential import ChannelCredential
    from app.domain.models.tenant import Tenant


class Conversation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Represents a stateful customer thread isolated per Tenant and Channel."""

    __tablename__ = "conversations"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    channel_credential_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("channel_credentials.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    channel_type: Mapped[ChannelType] = mapped_column(
        Enum(ChannelType, name="channel_type_enum", native_enum=True, create_type=False),
        nullable=False,
    )
    external_user_id: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        comment="Customer WA_ID (phone number) or Instagram Scoped User ID (IGSID)",
    )
    external_user_name: Mapped[str | None] = mapped_column(
        String(160),
        nullable=True,
        comment="Customer profile name reported by WhatsApp or Instagram",
    )
    status: Mapped[ConversationStatus] = mapped_column(
        Enum(ConversationStatus, name="conversation_status_enum", native_enum=True),
        nullable=False,
        default=ConversationStatus.BOT_ACTIVE,
        server_default=ConversationStatus.BOT_ACTIVE.value,
    )
    last_message_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    # Deterministic state machine context (e.g., partial booking slots collected before confirmation)
    context_state: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    # Relationships
    tenant: Mapped["Tenant"] = relationship("Tenant", back_populates="conversations")
    channel_credential: Mapped["ChannelCredential | None"] = relationship(
        "ChannelCredential",
        back_populates="conversations",
    )
    messages: Mapped[list["Message"]] = relationship(
        "Message",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="Message.sent_at.asc()",
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "channel_type",
            "external_user_id",
            name="uq_conversations_tenant_channel_external_user",
        ),
        Index(
            "ix_conversations_tenant_status_last_msg",
            "tenant_id",
            "status",
            "last_message_at",
        ),
    )


class Message(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Individual message within a Conversation with idempotent external_message_id constraint."""

    __tablename__ = "messages"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    external_message_id: Mapped[str | None] = mapped_column(
        String(191),
        nullable=True,
        comment="Meta wamid (WhatsApp) or mid (Instagram) for strict database-level idempotency",
    )
    channel_type: Mapped[ChannelType] = mapped_column(
        Enum(ChannelType, name="channel_type_enum", native_enum=True, create_type=False),
        nullable=False,
    )
    sender_type: Mapped[MessageSenderType] = mapped_column(
        Enum(MessageSenderType, name="message_sender_type_enum", native_enum=True),
        nullable=False,
    )
    message_type: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default="text",
        server_default="text",
        comment="text, interactive, button, image, audio, location, template, etc.",
    )
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
    )
    raw_payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )
    delivery_status: Mapped[MessageDeliveryStatus] = mapped_column(
        Enum(MessageDeliveryStatus, name="message_delivery_status_enum", native_enum=True),
        nullable=False,
        default=MessageDeliveryStatus.RECEIVED,
        server_default=MessageDeliveryStatus.RECEIVED.value,
    )
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    tenant: Mapped["Tenant"] = relationship("Tenant", back_populates="messages")
    conversation: Mapped["Conversation"] = relationship("Conversation", back_populates="messages")

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "external_message_id",
            name="uq_messages_tenant_external_message_id",
        ),
        Index("ix_messages_conversation_sent_at", "conversation_id", "sent_at"),
    )
