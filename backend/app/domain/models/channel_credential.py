from typing import TYPE_CHECKING, Any
import uuid

from sqlalchemy import Boolean, Enum, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.crypto import EncryptedText
from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.domain.enums import ChannelType

if TYPE_CHECKING:
    from app.domain.models.conversation import Conversation
    from app.domain.models.tenant import Tenant


class ChannelCredential(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Stores Meta Graph API credentials and webhook identifiers bound to a specific Tenant.

    Supports Playmatic's hybrid multi-tenant model:
    - `external_account_id`: WABA ID (WhatsApp) or Instagram Account / Page ID (`entry[].id`).
    - `phone_number_id`: WhatsApp Cloud API `metadata.phone_number_id` or IG Account ID.
    - `app_secret`: Optional custom Meta App Secret if the tenant uses a dedicated Meta App;
      when NULL, Playmatic validates webhooks using `META_MASTER_APP_SECRET`.
    - `verify_token`: Optional custom webhook subscription verify token for the tenant.
    """

    __tablename__ = "channel_credentials"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    channel_type: Mapped[ChannelType] = mapped_column(
        Enum(ChannelType, name="channel_type_enum", native_enum=True),
        nullable=False,
    )
    external_account_id: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        comment="Meta entry.id (WABA ID for WhatsApp or Page/IG Business ID for Instagram)",
    )
    phone_number_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        comment="WhatsApp Cloud API phone_number_id or secondary channel identifier",
    )
    display_identifier: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        comment="Human-readable phone number (e.g. +34600000000) or Instagram handle (@restaurante)",
    )
    access_token: Mapped[str] = mapped_column(
        EncryptedText,
        nullable=False,
        comment="Meta Graph API System User or Page long-lived access token",
    )
    app_secret: Mapped[str | None] = mapped_column(
        EncryptedText,
        nullable=True,
        comment="Optional tenant-dedicated Meta App Secret override for X-Hub-Signature-256",
    )
    verify_token: Mapped[str | None] = mapped_column(
        String(256),
        nullable=True,
        comment="Optional tenant-dedicated Meta hub.verify_token override",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    extra_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    # Relationships
    tenant: Mapped["Tenant"] = relationship("Tenant", back_populates="channel_credentials")
    conversations: Mapped[list["Conversation"]] = relationship(
        "Conversation",
        back_populates="channel_credential",
    )

    __table_args__ = (
        UniqueConstraint(
            "channel_type",
            "external_account_id",
            "phone_number_id",
            name="uq_channel_credentials_type_account_phone",
        ),
        Index("ix_channel_credentials_external_account_id", "external_account_id"),
        Index("ix_channel_credentials_phone_number_id", "phone_number_id"),
        Index("ix_channel_credentials_verify_token", "verify_token"),
    )
