from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.enums import UserRole


class LoginRequest(BaseModel):
    """Multi-tenant login credentials payload."""

    model_config = ConfigDict(extra="ignore")

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    tenant_slug: str | None = Field(
        default=None,
        description="Optional tenant slug if the same email manages multiple restaurants.",
    )

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned:
            raise ValueError("Invalid email address format.")
        return cleaned


class RefreshTokenRequest(BaseModel):
    """Payload to exchange a refresh_token for a new token pair."""

    model_config = ConfigDict(extra="ignore")

    refresh_token: str | None = None


class AuthenticatedUserDTO(BaseModel):
    """Context of the currently authenticated tenant user injected into dashboard endpoints."""

    model_config = ConfigDict(from_attributes=True, frozen=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    email: str
    full_name: str
    role: UserRole
    is_active: bool


class TokenResponse(BaseModel):
    """JWT token pair and user profile returned on successful login or refresh."""

    model_config = ConfigDict(frozen=True)

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: AuthenticatedUserDTO


class UserCreateRequest(BaseModel):
    """Payload for OWNER/MANAGER to create a new staff/manager user within their tenant."""

    model_config = ConfigDict(extra="ignore")

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=160)
    role: UserRole = UserRole.STAFF

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned:
            raise ValueError("Invalid email address format.")
        return cleaned


class UserRead(BaseModel):
    """Read schema for a tenant User."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime
