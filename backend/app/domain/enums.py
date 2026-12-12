from enum import StrEnum


class ChannelType(StrEnum):
    """Supported omnichannel messaging platforms."""

    WHATSAPP = "WHATSAPP"
    INSTAGRAM = "INSTAGRAM"


class ConversationStatus(StrEnum):
    """Lifecycle and orchestration states of a customer conversation."""

    BOT_ACTIVE = "BOT_ACTIVE"
    HUMAN_HANDOFF = "HUMAN_HANDOFF"
    RESOLVED = "RESOLVED"
    ARCHIVED = "ARCHIVED"


class MessageSenderType(StrEnum):
    """Actor originating a message within a conversation."""

    CUSTOMER = "CUSTOMER"
    BOT = "BOT"
    HUMAN_AGENT = "HUMAN_AGENT"
    SYSTEM = "SYSTEM"


class MessageDeliveryStatus(StrEnum):
    """Delivery lifecycle state synchronized with Meta webhooks."""

    RECEIVED = "RECEIVED"
    QUEUED = "QUEUED"
    SENT = "SENT"
    DELIVERED = "DELIVERED"
    READ = "READ"
    FAILED = "FAILED"


class ReservationStatus(StrEnum):
    """Lifecycle states of a deterministic restaurant reservation."""

    PENDING_CONFIRMATION = "PENDING_CONFIRMATION"
    CONFIRMED = "CONFIRMED"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"
    NO_SHOW = "NO_SHOW"


class UserRole(StrEnum):
    """Multi-tenant RBAC roles for restaurant dashboard users."""

    OWNER = "OWNER"
    MANAGER = "MANAGER"
    STAFF = "STAFF"


class KnowledgeCategory(StrEnum):
    """Semantic categories for multi-tenant RAG documents (menu items, allergens, policies, FAQs)."""

    MENU_ITEM = "MENU_ITEM"
    ALLERGEN_INFO = "ALLERGEN_INFO"
    POLICY = "POLICY"
    FAQ = "FAQ"



