from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict

from app.domain.enums import (
    ChannelType,
    ConversationStatus,
    MessageDeliveryStatus,
    MessageSenderType,
)


class TenantRead(BaseModel):
    """Read schema for a Tenant."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    timezone: str
    contact_email: str | None
    contact_phone: str | None
    is_active: bool
    settings: dict[str, Any]
    system_prompt_override: str | None = None
    created_at: datetime
    updated_at: datetime


class ChannelCredentialLookupDTO(BaseModel):
    """Lightweight cacheable DTO used for high-speed webhook signature and routing resolution."""

    model_config = ConfigDict(from_attributes=True, frozen=True)

    credential_id: uuid.UUID
    tenant_id: uuid.UUID
    channel_type: ChannelType
    external_account_id: str
    phone_number_id: str | None
    app_secret: str | None
    verify_token: str | None
    is_active: bool


class MessageRead(BaseModel):
    """Read schema for a persisted Message."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    conversation_id: uuid.UUID
    external_message_id: str | None
    channel_type: ChannelType
    sender_type: MessageSenderType
    message_type: str
    content: str
    delivery_status: MessageDeliveryStatus
    sent_at: datetime
    created_at: datetime


class ConversationRead(BaseModel):
    """Read schema for a persisted Conversation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    channel_credential_id: uuid.UUID | None
    channel_type: ChannelType
    external_user_id: str
    external_user_name: str | None
    status: ConversationStatus
    last_message_at: datetime
    context_state: dict[str, Any]
    created_at: datetime
    updated_at: datetime
