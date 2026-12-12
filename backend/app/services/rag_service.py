from typing import Any, Protocol
import uuid

from google import genai
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession
import structlog

from app.core.config import settings
from app.domain.enums import KnowledgeCategory
from app.repositories.knowledge_repository import KnowledgeRepository

logger = structlog.get_logger(__name__)

_SHARED_EMBED_CLIENT: genai.Client | None = None
_SHARED_EMBED_API_KEY: str | None = None
_EMBEDDING_CACHE: dict[tuple[str, str], list[float]] = {}
MAX_EMBEDDING_CACHE_ENTRIES = 256


class RetrievedKnowledgeChunk(BaseModel):
    """Structured RAG search hit with cosine similarity score and dish/policy metadata."""

    model_config = ConfigDict(frozen=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    category: KnowledgeCategory
    title: str
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    similarity_score: float


class EmbeddingProviderProtocol(Protocol):
    """Protocol abstracting async text embedding generation (`client.aio.models.embed_content`)."""

    async def embed_text(
        self,
        text: str,
        *,
        task_type: str = "RETRIEVAL_QUERY",
    ) -> list[float]:
        ...


class GoogleGenAIEmbeddingProvider:
    """Production async embedding provider backed by `google-genai` (`gemini-embedding-001` at 768 dims) with warm pooling & caching."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        dimensions: int | None = None,
    ) -> None:
        self._api_key = api_key if api_key is not None else settings.GEMINI_API_KEY
        self._model = model or settings.GEMINI_EMBEDDING_MODEL
        self._dimensions = dimensions or settings.EMBEDDING_DIMENSIONS
        self._client: genai.Client | None = None

    def _get_client(self) -> genai.Client:
        global _SHARED_EMBED_CLIENT, _SHARED_EMBED_API_KEY
        if self._client is not None:
            return self._client
        if _SHARED_EMBED_CLIENT is None or _SHARED_EMBED_API_KEY != self._api_key:
            _SHARED_EMBED_CLIENT = genai.Client(api_key=self._api_key)
            _SHARED_EMBED_API_KEY = self._api_key
        self._client = _SHARED_EMBED_CLIENT
        return self._client

    async def embed_text(
        self,
        text: str,
        *,
        task_type: str = "RETRIEVAL_QUERY",
    ) -> list[float]:
        cache_key = (task_type, text.strip().lower())
        cached_vec = _EMBEDDING_CACHE.get(cache_key)
        if cached_vec is not None:
            return cached_vec

        client = self._get_client()
        response = await client.aio.models.embed_content(
            model=self._model,
            contents=text,
            config=types.EmbedContentConfig(
                output_dimensionality=self._dimensions,
                task_type=task_type,
            ),
        )
        if not response.embeddings or not response.embeddings[0].values:
            raise RuntimeError("Empty embedding response received from Google GenAI API.")
        vector = list(response.embeddings[0].values)
        if len(_EMBEDDING_CACHE) >= MAX_EMBEDDING_CACHE_ENTRIES:
            _EMBEDDING_CACHE.clear()
        _EMBEDDING_CACHE[cache_key] = vector
        return vector


class RAGService:
    """Multi-tenant semantic retrieval and indexing service over PostgreSQL `pgvector`."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        embedding_provider: EmbeddingProviderProtocol | None = None,
        knowledge_repo: KnowledgeRepository | None = None,
    ) -> None:
        self._session = session
        self._repo = knowledge_repo or KnowledgeRepository(session)
        self._embedder = embedding_provider or GoogleGenAIEmbeddingProvider()

    async def index_document(
        self,
        *,
        tenant_id: uuid.UUID,
        category: KnowledgeCategory,
        title: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> RetrievedKnowledgeChunk:
        """Compute a 768-dim document embedding (`RETRIEVAL_DOCUMENT`) and persist it in `knowledge_documents`."""
        combined_text = f"{title.strip()}\n{content.strip()}"
        vector = await self._embedder.embed_text(
            combined_text,
            task_type="RETRIEVAL_DOCUMENT",
        )
        doc = await self._repo.create_document(
            tenant_id=tenant_id,
            category=category,
            title=title,
            content=content,
            metadata=metadata or {},
            embedding=vector,
        )
        return RetrievedKnowledgeChunk(
            id=doc.id,
            tenant_id=doc.tenant_id,
            category=doc.category,
            title=doc.title,
            content=doc.content,
            metadata=doc.doc_metadata,
            similarity_score=1.0,
        )

    async def search_relevant_knowledge(
        self,
        tenant_id: uuid.UUID,
        query_text: str,
        category: KnowledgeCategory | None = None,
        top_k: int = 4,
        score_threshold: float = 0.65,
    ) -> list[RetrievedKnowledgeChunk]:
        """Embed `query_text` and retrieve the top-K matching chunks strictly scoped to `tenant_id`."""
        clean_query = query_text.strip()
        if not clean_query:
            return []

        query_vector = await self._embedder.embed_text(
            clean_query,
            task_type="RETRIEVAL_QUERY",
        )
        matches = await self._repo.search_by_cosine_similarity(
            tenant_id=tenant_id,
            query_vector=query_vector,
            category=category,
            top_k=top_k,
            score_threshold=score_threshold,
        )

        results = [
            RetrievedKnowledgeChunk(
                id=doc.id,
                tenant_id=doc.tenant_id,
                category=doc.category,
                title=doc.title,
                content=doc.content,
                metadata=doc.doc_metadata,
                similarity_score=round(score, 4),
            )
            for doc, score in matches
        ]

        logger.info(
            "rag_semantic_search_completed",
            tenant_id=str(tenant_id),
            query=clean_query,
            category=category.value if category else "ALL",
            hits_count=len(results),
        )
        return results
