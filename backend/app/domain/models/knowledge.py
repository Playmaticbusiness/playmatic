from typing import TYPE_CHECKING, Any
import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, Enum, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import settings
from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.domain.enums import KnowledgeCategory

if TYPE_CHECKING:
    from app.domain.models.tenant import Tenant


class KnowledgeDocument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Multi-tenant knowledge base chunk with 768-dim vector embedding for semantic RAG."""

    __tablename__ = "knowledge_documents"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category: Mapped[KnowledgeCategory] = mapped_column(
        Enum(KnowledgeCategory, name="knowledge_category_enum", native_enum=True),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
        comment="Dish name, allergen topic, policy title, or FAQ question",
    )
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Normalized plain-text chunk indexed for semantic search",
    )
    doc_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
        comment="Structured attributes: price_eur, allergens[], dietary_tags[], course",
    )
    embedding: Mapped[list[float]] = mapped_column(
        Vector(settings.EMBEDDING_DIMENSIONS),
        nullable=False,
        comment="768-dimensional normalized vector embedding",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    # Relationships
    tenant: Mapped["Tenant"] = relationship("Tenant", back_populates="knowledge_documents")

    __table_args__ = (
        Index(
            "ix_knowledge_documents_tenant_category_active",
            "tenant_id",
            "category",
            "is_active",
        ),
        Index(
            "ix_knowledge_documents_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )
