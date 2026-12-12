"""SQLAlchemy 2.0 domain models exported for Alembic autogenerate and repositories."""

from app.domain.models.channel_credential import ChannelCredential
from app.domain.models.conversation import Conversation, Message
from app.domain.models.knowledge import KnowledgeDocument
from app.domain.models.reservation import (
    DiningArea,
    OperatingHours,
    Reservation,
    RestaurantTable,
)
from app.domain.models.tenant import Tenant
from app.domain.models.user import User

__all__ = [
    "ChannelCredential",
    "Conversation",
    "DiningArea",
    "KnowledgeDocument",
    "Message",
    "OperatingHours",
    "Reservation",
    "RestaurantTable",
    "Tenant",
    "User",
]
