from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import ChannelType


class WhatsAppProfile(BaseModel):
    """WhatsApp sender profile metadata."""

    model_config = ConfigDict(extra="ignore")
    name: str | None = None


class WhatsAppContact(BaseModel):
    """WhatsApp contact entry in value.contacts."""

    model_config = ConfigDict(extra="ignore")
    wa_id: str
    profile: WhatsAppProfile | None = None


class WhatsAppTextBody(BaseModel):
    """WhatsApp text message payload."""

    model_config = ConfigDict(extra="ignore")
    body: str


class WhatsAppMessageItem(BaseModel):
    """Single inbound message item inside WhatsApp Cloud API value.messages."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    id: str
    from_: str = Field(alias="from")
    timestamp: str
    type: str = "text"
    text: WhatsAppTextBody | None = None
    interactive: dict[str, Any] | None = None
    button: dict[str, Any] | None = None


class WhatsAppMetadata(BaseModel):
    """WhatsApp Cloud API business phone metadata."""

    model_config = ConfigDict(extra="ignore")
    display_phone_number: str | None = None
    phone_number_id: str


class WhatsAppChangeValue(BaseModel):
    """Value object inside a WhatsApp webhook change item."""

    model_config = ConfigDict(extra="ignore")
    messaging_product: str = "whatsapp"
    metadata: WhatsAppMetadata
    contacts: list[WhatsAppContact] = Field(default_factory=list)
    messages: list[WhatsAppMessageItem] = Field(default_factory=list)
    statuses: list[dict[str, Any]] = Field(default_factory=list)


class WhatsAppChange(BaseModel):
    """Change wrapper inside a Meta webhook entry."""

    model_config = ConfigDict(extra="ignore")
    field: str
    value: dict[str, Any]


class InstagramActor(BaseModel):
    """Instagram sender or recipient identifier."""

    model_config = ConfigDict(extra="ignore")
    id: str


class InstagramMessageContent(BaseModel):
    """Instagram Direct message content inside messaging[].message."""

    model_config = ConfigDict(extra="ignore")
    mid: str
    text: str | None = None
    attachments: list[dict[str, Any]] | None = None
    quick_reply: dict[str, Any] | None = None
    is_echo: bool = False


class InstagramPostbackContent(BaseModel):
    """Instagram Direct postback payload inside messaging[].postback."""

    model_config = ConfigDict(extra="ignore")
    mid: str | None = None
    title: str | None = None
    payload: str | None = None


class InstagramMessagingEvent(BaseModel):
    """Single messaging event inside an Instagram webhook entry."""

    model_config = ConfigDict(extra="ignore")
    sender: InstagramActor | None = None
    recipient: InstagramActor | None = None
    timestamp: int | str = 0
    message: InstagramMessageContent | None = None
    postback: InstagramPostbackContent | None = None


class MetaWebhookEntry(BaseModel):
    """Top-level entry in Meta webhook payload (`entry[]`)."""

    model_config = ConfigDict(extra="ignore")
    id: str
    time: int | None = None
    changes: list[WhatsAppChange] = Field(default_factory=list)
    messaging: list[InstagramMessagingEvent] = Field(default_factory=list)


class MetaWebhookPayload(BaseModel):
    """Root webhook payload sent by Meta Graph API for WhatsApp and Instagram."""

    model_config = ConfigDict(extra="ignore")
    object: Literal["whatsapp_business_account", "instagram", "page"]
    entry: list[MetaWebhookEntry] = Field(default_factory=list)


class NormalizedInboundMessage(BaseModel):
    """Canonical representation of an inbound message across WhatsApp and Instagram."""

    model_config = ConfigDict(frozen=True)

    channel_type: ChannelType
    external_account_id: str
    phone_number_id: str | None = None
    external_message_id: str
    external_user_id: str
    external_user_name: str | None = None
    message_type: str
    content: str
    sent_at: datetime
    raw_event: dict[str, Any]

    @staticmethod
    def parse_meta_timestamp(raw_ts: str | int) -> datetime:
        """Convert Meta epoch seconds (WhatsApp) or milliseconds (Instagram) to UTC datetime."""
        ts_float = float(raw_ts)
        # Instagram timestamps are in milliseconds (> 1e11)
        if ts_float > 1e11:
            ts_float /= 1000.0
        return datetime.fromtimestamp(ts_float, tz=timezone.utc)


class WebhookAckResponse(BaseModel):
    """Standard fast acknowledgment returned to Meta Webhook caller."""

    status: str = "ok"
    enqueued_events: int
    duplicates_skipped: int
    rate_limited_skipped: int = 0

