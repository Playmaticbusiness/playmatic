import math
from typing import Any
import uuid

from fastapi.testclient import TestClient
import pytest

from app.api.v1.endpoints import health as health_module
from app.core.exceptions import RateLimitExceededError
from app.core.rate_limit import SlidingWindowRateLimiter
from app.domain.enums import KnowledgeCategory
from app.domain.models.knowledge import KnowledgeDocument
from app.main import app
from app.services.rag_service import RAGService


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a)) or 1.0
    norm_b = math.sqrt(sum(b * b for b in vec_b)) or 1.0
    return dot / (norm_a * norm_b)


class FakeEmbeddingProvider:
    """Deterministic semantic vector generator for RAG testing (768 dimensions)."""

    async def embed_text(
        self,
        text: str,
        *,
        task_type: str = "RETRIEVAL_QUERY",
    ) -> list[float]:
        lowered = text.lower()
        vec = [0.0] * 768
        # Axis 0: Gluten-free / celiac semantics
        if any(w in lowered for w in ("gluten", "celíac", "celiac", "risotto")):
            vec[0] = 0.9
        # Axis 1: Truffle / mushroom dish semantics
        if any(w in lowered for w in ("trufa", "tartufato", "setas", "funghi", "risotto")):
            vec[1] = 0.85
        # Axis 2: Pet / terrace policy semantics
        if any(w in lowered for w in ("mascota", "perro", "terraza")):
            vec[2] = 0.95
        # Axis 3: Seafood / unrelated tenant B semantics
        if any(w in lowered for w in ("marisco", "langosta", "ostras")):
            vec[3] = 0.95

        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


class InMemoryKnowledgeRepository:
    """In-memory pgvector repository double enforcing strict `tenant_id` filtering and cosine threshold."""

    def __init__(self) -> None:
        self.documents: list[KnowledgeDocument] = []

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
        doc = KnowledgeDocument(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            category=category,
            title=title,
            content=content,
            doc_metadata=metadata,
            embedding=embedding,
            is_active=is_active,
        )
        self.documents.append(doc)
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
        scored: list[tuple[KnowledgeDocument, float]] = []
        for doc in self.documents:
            if doc.tenant_id != tenant_id or not doc.is_active:
                continue
            if category is not None and doc.category != category:
                continue
            score = _cosine_similarity(doc.embedding, query_vector)
            if score >= score_threshold:
                scored.append((doc, score))

        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]


@pytest.mark.asyncio
async def test_multi_tenant_rag_semantic_search_and_isolation() -> None:
    """Verify RAGService retrieves high-similarity chunks for Tenant A and never leaks Tenant B's chunks."""
    tenant_a = uuid.uuid4()
    tenant_b = uuid.uuid4()

    repo = InMemoryKnowledgeRepository()
    embedder = FakeEmbeddingProvider()
    rag = RAGService(
        session=None,  # type: ignore[arg-type]
        embedding_provider=embedder,
        knowledge_repo=repo,  # type: ignore[arg-type]
    )

    # Index documents in Tenant A (Italian restaurant)
    await rag.index_document(
        tenant_id=tenant_a,
        category=KnowledgeCategory.MENU_ITEM,
        title="Risotto Tartufato e Funghi",
        content="Arroz cremoso con trufa negra y setas. Precio: 17,90 €. Sin gluten disponible.",
        metadata={"price_eur": 17.90, "gluten_free_available": True},
    )
    await rag.index_document(
        tenant_id=tenant_a,
        category=KnowledgeCategory.POLICY,
        title="Política de Mascotas en Terraza",
        content="Se admiten perros y mascotas educadas en la Terraza Exterior.",
        metadata={"pets_allowed": True},
    )

    # Index document in Tenant B (Another restaurant with overlapping gluten/truffle terms)
    await rag.index_document(
        tenant_id=tenant_b,
        category=KnowledgeCategory.MENU_ITEM,
        title="Plato Secreto Exclusivo de Tenant B (Trufa y Sin Gluten)",
        content="Receta confidencial de otro restaurante con trufa y sin gluten. Precio: 99,00 €.",
        metadata={"price_eur": 99.00},
    )

    # 1. Query Tenant A for truffle gluten-free options -> only Tenant A's Risotto returned
    hits_a = await rag.search_relevant_knowledge(
        tenant_id=tenant_a,
        query_text="¿Tenéis algún risotto de trufa sin gluten para celíacos?",
        score_threshold=0.65,
    )
    assert len(hits_a) == 1
    assert hits_a[0].tenant_id == tenant_a
    assert hits_a[0].title == "Risotto Tartufato e Funghi"
    assert hits_a[0].metadata["price_eur"] == 17.90
    assert hits_a[0].similarity_score >= 0.85

    # 2. Query Tenant A filtered by POLICY category for pets
    policy_hits = await rag.search_relevant_knowledge(
        tenant_id=tenant_a,
        query_text="¿Puedo ir con mi perro a la terraza?",
        category=KnowledgeCategory.POLICY,
        score_threshold=0.65,
    )
    assert len(policy_hits) == 1
    assert policy_hits[0].category == KnowledgeCategory.POLICY
    assert "Terraza" in policy_hits[0].content


@pytest.mark.asyncio
async def test_redis_sliding_window_rate_limiter_blocks_bursts() -> None:
    """Verify SlidingWindowRateLimiter permits requests up to `max_requests` and blocks subsequent bursts."""

    class FakeSlidingRedis:
        pass

    limiter = SlidingWindowRateLimiter(FakeSlidingRedis())  # type: ignore[arg-type]

    # Simulate 5 allowed login attempts from IP 203.0.113.42
    for attempt in range(1, 6):
        decision = await limiter.enforce_login_ip_limit("203.0.113.42")
        assert decision.allowed is True
        assert decision.current_count == attempt

    # 6th attempt within the same 60s window must raise RateLimitExceededError (HTTP 429)
    with pytest.raises(RateLimitExceededError) as exc_info:
        await limiter.enforce_login_ip_limit("203.0.113.42")

    assert exc_info.value.status_code == 429
    assert exc_info.value.code == "RATE_LIMIT_EXCEEDED"

    # A different IP is unaffected
    other_ip_decision = await limiter.enforce_login_ip_limit("198.51.100.10")
    assert other_ip_decision.allowed is True
    assert other_ip_decision.current_count == 1


def test_health_liveness_and_readiness_probes_on_simulated_outage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify `/health/live` returns 200 and `/health/ready` returns 200 when healthy and 503 on outage."""
    client = TestClient(app)

    # 1. Liveness probe is always 200 OK when Uvicorn is serving
    live_res = client.get("/health/live")
    assert live_res.status_code == 200
    assert live_res.json()["status"] == "alive"

    # 2. Readiness probe when both PostgreSQL and Redis are healthy -> 200 OK
    class HealthySession:
        async def __aenter__(self) -> "HealthySession":
            return self

        async def __aexit__(self, *args: Any) -> None:
            pass

        async def execute(self, stmt: Any) -> None:
            return None

    class HealthyRedis:
        async def ping(self) -> bool:
            return True

    monkeypatch.setattr(health_module, "AsyncSessionLocal", lambda: HealthySession())
    monkeypatch.setattr(health_module, "get_redis_client", lambda: HealthyRedis())

    ready_ok = client.get("/health/ready")
    assert ready_ok.status_code == 200
    assert ready_ok.json() == {
        "status": "ready",
        "components": {
            "database": {"status": "up"},
            "redis": {"status": "up"},
        },
    }

    # 3. Simulate Redis connection outage -> 503 Service Unavailable with component diagnostics
    class FailingRedis:
        async def ping(self) -> bool:
            raise ConnectionError("Redis connection refused on port 6379")

    monkeypatch.setattr(health_module, "get_redis_client", lambda: FailingRedis())

    ready_degraded = client.get("/health/ready")
    assert ready_degraded.status_code == 503
    degraded_body = ready_degraded.json()
    assert degraded_body["status"] == "degraded"
    assert degraded_body["components"]["database"]["status"] == "up"
    assert degraded_body["components"]["redis"]["status"] == "down"
    assert "Redis connection refused" in degraded_body["components"]["redis"]["error"]
