"""Domain layer: enums and SQLAlchemy 2.0 ORM models."""

from app.domain.enums import (
    ChannelType,
    ConversationStatus,
    KnowledgeCategory,
    MessageDeliveryStatus,
    MessageSenderType,
    ReservationStatus,
    UserRole,
)
from app.domain.models import (
    ChannelCredential,
    Conversation,
    DiningArea,
    KnowledgeDocument,
    Message,
    OperatingHours,
    Reservation,
    RestaurantTable,
    Tenant,
    User,
)

__all__ = [
    "ChannelCredential",
    "ChannelType",
    "Conversation",
    "ConversationStatus",
    "DiningArea",
    "KnowledgeCategory",
    "KnowledgeDocument",
    "Message",
    "MessageDeliveryStatus",
    "MessageSenderType",
    "OperatingHours",
    "Reservation",
    "ReservationStatus",
    "RestaurantTable",
    "Tenant",
    "User",
    "UserRole",
]
