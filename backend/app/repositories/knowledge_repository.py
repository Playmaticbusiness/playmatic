from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import KnowledgeCategory
from app.domain.models.knowledge import KnowledgeDocument


class KnowledgeRepository:
    """Multi-tenant repository for storing and querying pgvector `KnowledgeDocument` chunks."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_document(
        self,
        *,
        tenant_id: uuid.UUID,
        category: KnowledgeCategory,
        title: str,
        content: str,
        metadata: dict[str, Any],
        embedding: list[float],
        is_active: bool = True,
    ) -> KnowledgeDocument:
        """Insert and flush a KnowledgeDocument bound to `tenant_id`."""
        doc = KnowledgeDocument(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            category=category,
            title=title.strip(),
            content=content.strip(),
            doc_metadata=metadata,
            embedding=embedding,
            is_active=is_active,
        )
        self._session.add(doc)
        await self._session.flush()
        return doc

    async def search_by_cosine_similarity(
        self,
        *,
        tenant_id: uuid.UUID,
        query_vector: list[float],
        category: KnowledgeCategory | None = None,
        top_k: int = 4,
        score_threshold: float = 0.65,
    ) -> list[tuple[KnowledgeDocument, float]]:
        """Execute a pgvector cosine similarity query strictly isolated by `tenant_id`.

        Computes `similarity = 1.0 - KnowledgeDocument.embedding.cosine_distance(query_vector)`
        and filters by `similarity >= score_threshold`.
        """
        distance_expr = KnowledgeDocument.embedding.cosine_distance(query_vector)
        similarity_expr = (1.0 - distance_expr).label("similarity_score")

        conditions = [
            KnowledgeDocument.tenant_id == tenant_id,
            KnowledgeDocument.is_active.is_(True),
            (1.0 - distance_expr) >= score_threshold,
        ]
        if category is not None:
            conditions.append(KnowledgeDocument.category == category)

        stmt = (
            select(KnowledgeDocument, similarity_expr)
            .where(*conditions)
            .order_by(distance_expr.asc())
            .limit(top_k)
        )
        result = await self._session.execute(stmt)
        rows = result.all()
        return [(row[0], float(row[1])) for row in rows]
