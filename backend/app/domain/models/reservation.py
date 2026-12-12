from datetime import datetime, time
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.domain.enums import ReservationStatus

if TYPE_CHECKING:
    from app.domain.models.conversation import Conversation
    from app.domain.models.tenant import Tenant


class OperatingHours(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Defines regular operating shifts per day of the week (0=Monday .. 6=Sunday) for a Tenant."""

    __tablename__ = "operating_hours"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    day_of_week: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        comment="ISO weekday index: 0=Monday through 6=Sunday",
    )
    shift_name: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="Comida",
        server_default="Comida",
        comment="Shift label, e.g. 'Comida', 'Cena', 'Jornada Continua'",
    )
    open_time: Mapped[time] = mapped_column(Time(timezone=False), nullable=False)
    close_time: Mapped[time] = mapped_column(Time(timezone=False), nullable=False)
    is_closed: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    # Relationships
    tenant: Mapped["Tenant"] = relationship("Tenant", back_populates="operating_hours")

    __table_args__ = (
        CheckConstraint(
            "day_of_week >= 0 AND day_of_week <= 6",
            name="valid_day_of_week",
        ),
        UniqueConstraint(
            "tenant_id",
            "day_of_week",
            "shift_name",
            name="uq_operating_hours_tenant_day_shift",
        ),
        Index("ix_operating_hours_tenant_day", "tenant_id", "day_of_week"),
    )


class DiningArea(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Represents a physical zone in the restaurant (e.g., 'Terraza', 'Salón Principal', 'Barra')."""

    __tablename__ = "dining_areas"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    max_capacity: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="Optional total pax cap for this zone if managed by general capacity",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    # Relationships
    tenant: Mapped["Tenant"] = relationship("Tenant", back_populates="dining_areas")
    tables: Mapped[list["RestaurantTable"]] = relationship(
        "RestaurantTable",
        back_populates="dining_area",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_dining_areas_tenant_name"),
    )


class RestaurantTable(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Individual physical table within a DiningArea."""

    __tablename__ = "restaurant_tables"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    area_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("dining_areas.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    table_number: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        comment="Table identifier, e.g. 'T1', 'M-12', 'Barra-3'",
    )
    capacity_min: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=1,
        server_default="1",
    )
    capacity_max: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
    )
    is_combinable: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    # Relationships
    tenant: Mapped["Tenant"] = relationship("Tenant", back_populates="tables")
    dining_area: Mapped["DiningArea"] = relationship("DiningArea", back_populates="tables")
    reservations: Mapped[list["Reservation"]] = relationship(
        "Reservation",
        back_populates="table",
    )

    __table_args__ = (
        CheckConstraint(
            "capacity_min >= 1 AND capacity_max >= capacity_min",
            name="valid_table_capacity_range",
        ),
        UniqueConstraint(
            "tenant_id",
            "table_number",
            name="uq_restaurant_tables_tenant_table_number",
        ),
        Index(
            "ix_restaurant_tables_tenant_area_capacity",
            "tenant_id",
            "area_id",
            "capacity_max",
        ),
    )


class Reservation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Customer reservation record validated and committed via atomic pessimistic locking."""

    __tablename__ = "reservations"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    table_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("restaurant_tables.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    customer_name: Mapped[str] = mapped_column(String(160), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(40), nullable=False)
    customer_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    party_size: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    reservation_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        comment="Start timestamp of the reservation stored in UTC",
    )
    duration_minutes: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=90,
        server_default="90",
    )
    status: Mapped[ReservationStatus] = mapped_column(
        Enum(ReservationStatus, name="reservation_status_enum", native_enum=True),
        nullable=False,
        default=ReservationStatus.CONFIRMED,
        server_default=ReservationStatus.CONFIRMED.value,
    )
    special_requests: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Allergies, dietary restrictions, high-chair requests, or celebration notes",
    )

    # Relationships
    tenant: Mapped["Tenant"] = relationship("Tenant", back_populates="reservations")
    conversation: Mapped["Conversation | None"] = relationship("Conversation")
    table: Mapped["RestaurantTable | None"] = relationship(
        "RestaurantTable",
        back_populates="reservations",
    )

    @property
    def reservation_code(self) -> str:
        """Deterministic alphanumeric reservation locator (e.g. 'PLM-8492')."""
        if self.id is None:
            return "PLM-0000"
        code_num = 1000 + (self.id.int % 9000)
        return f"PLM-{code_num:04d}"

    @property
    def management_url(self) -> str:
        """Customer/staff management link for this reservation locator."""
        from app.core.config import settings

        base_url = settings.DASHBOARD_BASE_URL.rstrip("/")
        return f"{base_url}/r/{self.reservation_code}"

    __table_args__ = (
        CheckConstraint("party_size >= 1", name="positive_party_size"),
        CheckConstraint("duration_minutes >= 15", name="positive_duration_minutes"),
        Index(
            "ix_reservations_tenant_time_status",
            "tenant_id",
            "reservation_time",
            "status",
        ),
        Index(
            "ix_reservations_table_time_status",
            "table_id",
            "reservation_time",
            "status",
        ),
    )
