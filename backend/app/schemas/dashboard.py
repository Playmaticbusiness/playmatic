from datetime import date, datetime, time
from enum import Enum
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import (
    ChannelType,
    ConversationStatus,
    ReservationStatus,
)
from app.schemas.reservation import ReservationRead
from app.schemas.tenant import ConversationRead, MessageRead


class PaginatedReservationsResponse(BaseModel):
    """Paginated response of tenant reservations for the real-time booking book."""

    model_config = ConfigDict(frozen=True)

    total: int
    limit: int
    offset: int
    target_date: date | None = None
    items: list[ReservationRead]


class DashboardReservationCreateRequest(BaseModel):
    """Payload for manual reservation creation from restaurant reception."""

    model_config = ConfigDict(extra="ignore")

    customer_name: str = Field(min_length=2, max_length=160)
    customer_phone: str = Field(min_length=5, max_length=40)
    customer_email: str | None = Field(default=None, max_length=255)
    party_size: int = Field(ge=1, le=50)
    reservation_time: datetime
    duration_minutes: int | None = Field(default=None, ge=15, le=360)
    area_id: uuid.UUID | None = None
    table_id: uuid.UUID | None = None
    special_requests: str | None = None


class DashboardReservationUpdateRequest(BaseModel):
    """Payload to modify a reservation's status, assigned table, party size, or special notes."""

    model_config = ConfigDict(extra="ignore")

    status: ReservationStatus | None = None
    table_id: uuid.UUID | None = None
    party_size: int | None = Field(default=None, ge=1, le=50)
    special_requests: str | None = None


class PaginatedConversationsResponse(BaseModel):
    """Paginated list of active tenant conversations."""

    model_config = ConfigDict(frozen=True)

    total: int
    limit: int
    offset: int
    items: list[ConversationRead]


class PaginatedMessagesResponse(BaseModel):
    """Paginated chronological message history for a conversation."""

    model_config = ConfigDict(frozen=True)

    conversation_id: uuid.UUID
    total: int
    limit: int
    offset: int
    items: list[MessageRead]


class ConversationTakeoverRequest(BaseModel):
    """Payload to switch a conversation between human staff control (`HUMAN_HANDOFF`) and AI (`BOT_ACTIVE`)."""

    model_config = ConfigDict(extra="ignore")

    status: ConversationStatus = Field(
        description="Target status: HUMAN_HANDOFF (pause bot, manual staff control) or BOT_ACTIVE (resume bot)."
    )
    reason: str | None = Field(
        default=None,
        max_length=500,
        description="Optional internal note explaining the takeover or handback.",
    )


class ConversationManualReplyRequest(BaseModel):
    """Payload for a human agent (waiter/manager/owner) to send a direct message to the customer."""

    model_config = ConfigDict(extra="ignore")

    content: str = Field(min_length=1, max_length=4096)
    keep_in_human_handoff: bool = Field(
        default=True,
        description="Ensure conversation remains in HUMAN_HANDOFF so the bot stays paused.",
    )


class OperatingHoursUpsertItem(BaseModel):
    """Single shift entry for configuring a tenant's weekly schedule."""

    model_config = ConfigDict(extra="ignore")

    day_of_week: int = Field(ge=0, le=6, description="0=Monday .. 6=Sunday")
    shift_name: str = Field(min_length=1, max_length=64, default="Comida")
    open_time: time
    close_time: time
    is_closed: bool = False


class OperatingHoursRead(BaseModel):
    """Read DTO for an OperatingHours record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    day_of_week: int
    shift_name: str
    open_time: time
    close_time: time
    is_closed: bool


class DiningAreaCreateRequest(BaseModel):
    """Payload to create a new DiningArea (e.g. 'Terraza', 'Salón Principal')."""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=100)
    description: str | None = None
    max_capacity: int | None = Field(default=None, ge=1)
    is_active: bool = True


class DiningAreaUpdateRequest(BaseModel):
    """Payload to update an existing DiningArea."""

    model_config = ConfigDict(extra="ignore")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None
    max_capacity: int | None = Field(default=None, ge=1)
    is_active: bool | None = None


class DiningAreaRead(BaseModel):
    """Read DTO for a DiningArea."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    description: str | None
    max_capacity: int | None
    is_active: bool


class RestaurantTableCreateRequest(BaseModel):
    """Payload to create a physical table in a DiningArea."""

    model_config = ConfigDict(extra="ignore")

    area_id: uuid.UUID
    table_number: str = Field(min_length=1, max_length=32)
    capacity_min: int = Field(default=1, ge=1, le=50)
    capacity_max: int = Field(ge=1, le=50)
    is_combinable: bool = False
    is_active: bool = True


class RestaurantTableUpdateRequest(BaseModel):
    """Payload to update a physical table."""

    model_config = ConfigDict(extra="ignore")

    area_id: uuid.UUID | None = None
    table_number: str | None = Field(default=None, min_length=1, max_length=32)
    capacity_min: int | None = Field(default=None, ge=1, le=50)
    capacity_max: int | None = Field(default=None, ge=1, le=50)
    is_combinable: bool | None = None
    is_active: bool | None = None


class RestaurantTableRead(BaseModel):
    """Read DTO for a RestaurantTable."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    area_id: uuid.UUID
    table_number: str
    capacity_min: int
    capacity_max: int
    is_combinable: bool
    is_active: bool


class TenantSettingsUpdateRequest(BaseModel):
    """Payload for updating Tenant prompt overrides, timezone, and operational settings."""

    model_config = ConfigDict(extra="ignore")

    name: str | None = Field(default=None, min_length=2, max_length=160)
    timezone: str | None = Field(default=None, max_length=64)
    contact_email: str | None = Field(default=None, max_length=255)
    contact_phone: str | None = Field(default=None, max_length=32)
    system_prompt_override: str | None = None
    settings: dict[str, Any] | None = None


class TableOccupancyState(str, Enum):
    """Real-time floor plan state of a physical restaurant table."""

    VACANT = "VACANT"
    RESERVED = "RESERVED"
    OCCUPIED = "OCCUPIED"
    INACTIVE = "INACTIVE"


class TableLiveStatusItem(BaseModel):
    """Enriched status of a single physical table for the interactive floor plan."""

    model_config = ConfigDict(frozen=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    area_id: uuid.UUID
    area_name: str
    table_number: str
    capacity_min: int
    capacity_max: int
    is_combinable: bool
    is_active: bool
    occupancy_state: TableOccupancyState
    active_reservation: ReservationRead | None = None
    next_reservation: ReservationRead | None = None
    remaining_minutes: int | None = None
    minutes_until_reservation: int | None = None
    estimated_release_time: datetime | None = None


class FloorPlanSummaryStats(BaseModel):
    """Aggregated floor plan occupancy metrics for the selected shift/timestamp."""

    model_config = ConfigDict(frozen=True)

    total_tables: int
    active_tables: int
    vacant_tables: int
    reserved_tables: int
    occupied_tables: int
    inactive_tables: int
    total_capacity_pax: int
    occupied_or_reserved_pax: int
    seated_pax: int
    occupancy_percentage: float


class TableLiveStatusResponse(BaseModel):
    """Consolidated response for `GET /api/v1/dashboard/tables/live-status`."""

    model_config = ConfigDict(frozen=True)

    evaluated_at_utc: datetime
    evaluated_at_local_iso: str
    timezone: str
    shift_name: str | None = None
    is_within_operating_hours: bool = True
    summary: FloorPlanSummaryStats
    areas: list[DiningAreaRead]
    tables: list[TableLiveStatusItem]
