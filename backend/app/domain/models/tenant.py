from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.domain.models.channel_credential import ChannelCredential
    from app.domain.models.conversation import Conversation, Message
    from app.domain.models.knowledge import KnowledgeDocument
    from app.domain.models.reservation import (
        DiningArea,
        OperatingHours,
        Reservation,
        RestaurantTable,
    )
    from app.domain.models.user import User


class Tenant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Multi-tenant entity representing a restaurant or local business."""

    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, unique=True, index=True)
    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="Europe/Madrid",
        server_default="Europe/Madrid",
    )
    contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    # JSONB configuration storing operating hours, table layout rules, LLM persona, and RAG settings
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )
    system_prompt_override: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    channel_credentials: Mapped[list["ChannelCredential"]] = relationship(
        "ChannelCredential",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
    conversations: Mapped[list["Conversation"]] = relationship(
        "Conversation",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
    messages: Mapped[list["Message"]] = relationship(
        "Message",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
    operating_hours: Mapped[list["OperatingHours"]] = relationship(
        "OperatingHours",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
    dining_areas: Mapped[list["DiningArea"]] = relationship(
        "DiningArea",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
    tables: Mapped[list["RestaurantTable"]] = relationship(
        "RestaurantTable",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
    reservations: Mapped[list["Reservation"]] = relationship(
        "Reservation",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
    users: Mapped[list["User"]] = relationship(
        "User",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
    knowledge_documents: Mapped[list["KnowledgeDocument"]] = relationship(
        "KnowledgeDocument",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_tenants_is_active", "is_active"),
    )
