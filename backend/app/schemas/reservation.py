from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.config import settings
from app.domain.enums import ReservationStatus


def format_reservation_locator(reservation_id: uuid.UUID) -> str:
    """Format a deterministic 4-digit Playmatic locator (`PLM-XXXX`) from a reservation UUID."""
    code_num = 1000 + (reservation_id.int % 9000)
    return f"PLM-{code_num:04d}"


def format_reservation_management_url(reservation_code: str) -> str:
    """Build the management URL for a given reservation locator."""
    base_url = settings.DASHBOARD_BASE_URL.rstrip("/")
    return f"{base_url}/r/{reservation_code}"


class CandidateTableDTO(BaseModel):
    """Summary of a compatible available table."""

    model_config = ConfigDict(from_attributes=True, frozen=True)

    id: uuid.UUID
    area_id: uuid.UUID
    area_name: str
    table_number: str
    capacity_min: int
    capacity_max: int


class AvailabilityCheckResult(BaseModel):
    """Deterministic result of an availability check for a requested timestamp and party size."""

    model_config = ConfigDict(frozen=True)

    is_available: bool
    reason_code: str = Field(
        description="AVAILABLE, OUTSIDE_OPERATING_HOURS, NO_CAPACITY_AT_REQUESTED_TIME, or PARTY_SIZE_EXCEEDS_MAX"
    )
    message: str
    requested_time_utc: datetime
    requested_time_local_iso: str
    shift_name: str | None = None
    candidate_tables: list[CandidateTableDTO] = Field(default_factory=list)
    alternative_times_local: list[str] = Field(
        default_factory=list,
        description="Suggested alternative local times (e.g. -30m, +30m) that have verified availability",
    )


class ReservationCreateCommand(BaseModel):
    """Command payload for atomic reservation creation."""

    model_config = ConfigDict(frozen=True)

    conversation_id: uuid.UUID | None = None
    customer_name: str = Field(min_length=2, max_length=160)
    customer_phone: str = Field(min_length=5, max_length=40)
    customer_email: str | None = Field(default=None, max_length=255)
    party_size: int = Field(ge=1, le=50)
    reservation_time: datetime
    duration_minutes: int | None = Field(default=None, ge=15, le=360)
    area_id: uuid.UUID | None = None
    table_id: uuid.UUID | None = None
    area_preference: str | None = None
    special_requests: str | None = None


class ReservationRead(BaseModel):
    """Read DTO for a confirmed or pending reservation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    reservation_code: str = Field(
        default="",
        description="Unique alphanumeric reservation locator (e.g. PLM-8492)",
    )
    management_url: str = Field(
        default="",
        description="URL for viewing or managing the reservation",
    )
    tenant_id: uuid.UUID
    conversation_id: uuid.UUID | None
    table_id: uuid.UUID | None
    table_number: str | None = None
    area_name: str | None = None
    customer_name: str
    customer_phone: str
    customer_email: str | None = None
    party_size: int
    reservation_time: datetime
    duration_minutes: int
    status: ReservationStatus
    special_requests: str | None
    created_at: datetime

    @model_validator(mode="after")
    def _populate_locator_fields(self) -> "ReservationRead":
        if not self.reservation_code:
            self.reservation_code = format_reservation_locator(self.id)
        if not self.management_url:
            self.management_url = format_reservation_management_url(self.reservation_code)
        return self
