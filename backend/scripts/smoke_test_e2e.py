"""End-to-End (E2E) Smoke Test simulating the complete Playmatic pipeline:
Meta Webhook POST (HMAC-SHA256) -> Redis Deduplication & Rate Limit -> ARQ Worker ->
AgentService Function Calling (RAG + Atomic Booking) -> Outbound Meta Dispatch.

Usage:
    python -m scripts.smoke_test_e2e
"""
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, time, timezone
import json
from typing import Any
import uuid

import structlog

from app.core.config import settings
from app.core.logging import setup_logging
from app.core.security import compute_hmac_sha256
from app.domain.enums import (
    ChannelType,
    ConversationStatus,
    KnowledgeCategory,
    ReservationStatus,
)
from app.domain.models.conversation import Conversation
from app.domain.models.knowledge import KnowledgeDocument
from app.domain.models.reservation import (
    DiningArea,
    OperatingHours,
    RestaurantTable,
)
from app.domain.models.tenant import Tenant
from app.schemas.tenant import ChannelCredentialLookupDTO
from app.schemas.webhook import MetaWebhookPayload
from app.services.agent_service import AgentService
from app.services.rag_service import RAGService
from app.services.reservation_service import ReservationService
from app.services.webhook_service import MetaWebhookService
from scripts.seed_demo_restaurant import deterministic_fallback_vector

logger = structlog.get_logger(__name__)


@dataclass
class _SmokeStep:
    type: str
    id: str = ""
    name: str = ""
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class _SmokeInteraction:
    id: str
    steps: list[_SmokeStep]
    output_text: str | None = None


class _SmokeInteractionsClient:
    """Simulates a 2-step Gemini 3.8 Flash interaction: RAG query + atomic table booking."""

    def __init__(self) -> None:
        self.turn_count = 0

    async def create(self, **kwargs: Any) -> _SmokeInteraction:
        self.turn_count += 1
        if self.turn_count == 1:
            return _SmokeInteraction(
                id="smoke_inter_1",
                steps=[
                    _SmokeStep(
                        type="function_call",
                        id="call_rag_1",
                        name="search_menu_and_policies",
                        arguments={
                            "query": "risotto trufa sin gluten",
                            "category": "MENU_ITEM",
                        },
                    ),
                    _SmokeStep(
                        type="function_call",
                        id="call_book_1",
                        name="book_table",
                        arguments={
                            "customer_name": "Javier Ortega",
                            "customer_phone": "+34655443322",
                            "customer_email": "javier@example.com",
                            "party_size": 4,
                            "reservation_datetime": "2026-11-06T21:00:00",
                            "area_preference": "Salón Principal",
                            "special_requests": "1 persona celíaca (Risotto sin gluten)",
                        },
                    ),
                ],
            )
        return _SmokeInteraction(
            id="smoke_inter_2",
            steps=[_SmokeStep(type="model_output")],
            output_text=(
                "¡Hola Javier! Sí, nuestro Risotto Tartufato e Funghi (17,90 €) se puede preparar "
                "sin gluten. He confirmado tu reserva para 4 personas el viernes 6 a las 21:00 "
                "en Salón Principal (Mesa S-02)."
            ),
        )


async def run_e2e_smoke_test() -> dict[str, Any]:
    """Execute the full webhook -> queue -> RAG + booking -> confirmation pipeline and assert invariants."""
    setup_logging()
    tenant_id = uuid.uuid4()
    credential_id = uuid.uuid4()

    # 1. Verify HMAC-SHA256 Webhook Ingestion & Enqueueing
    class _InMemRedis:
        def __init__(self) -> None:
            self.kv: dict[str, str] = {}

        async def get(self, key: str) -> str | None:
            return self.kv.get(key)

        async def set(
            self,
            key: str,
            val: str,
            ex: int | None = None,
            nx: bool = False,
        ) -> bool:
            if nx and key in self.kv:
                return False
            self.kv[key] = val
            return True

    class _InMemArq:
        def __init__(self) -> None:
            self.enqueued: list[tuple[str, dict[str, Any]]] = []

        async def enqueue_job(
            self,
            fn_name: str,
            payload: dict[str, Any],
            _job_id: str | None = None,
        ) -> None:
            self.enqueued.append((fn_name, payload))

    redis_stub = _InMemRedis()
    arq_stub = _InMemArq()
    cred_dto = ChannelCredentialLookupDTO(
        credential_id=credential_id,
        tenant_id=tenant_id,
        channel_type=ChannelType.WHATSAPP,
        external_account_id="WABA_MALAGA_001",
        phone_number_id="PHONE_MALAGA_001",
        app_secret=None,
        verify_token="lamafia_malaga_verify_token",
        is_active=True,
    )
    redis_stub.kv["playmatic:cred_lookup:WHATSAPP:WABA_MALAGA_001:PHONE_MALAGA_001"] = (
        cred_dto.model_dump_json()
    )

    webhook_service = MetaWebhookService(
        session=None,  # type: ignore[arg-type]
        redis_client=redis_stub,  # type: ignore[arg-type]
        arq_pool=arq_stub,  # type: ignore[arg-type]
    )

    raw_webhook = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA_MALAGA_001",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "34952001122",
                                "phone_number_id": "PHONE_MALAGA_001",
                            },
                            "contacts": [
                                {"profile": {"name": "Javier Ortega"}, "wa_id": "34655443322"}
                            ],
                            "messages": [
                                {
                                    "from": "34655443322",
                                    "id": "wamid.SMOKE_E2E_001",
                                    "timestamp": "1762420000",
                                    "type": "text",
                                    "text": {
                                        "body": (
                                            "Hola, ¿tenéis risotto de trufa sin gluten? "
                                            "Quiero reservar para 4 este viernes 6 a las 21:00 a nombre de Javier Ortega."
                                        )
                                    },
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }
    raw_bytes = json.dumps(raw_webhook).encode("utf-8")
    sig = compute_hmac_sha256(raw_bytes, settings.META_MASTER_APP_SECRET)
    ack = await webhook_service.validate_and_enqueue(
        raw_body=raw_bytes,
        signature_header=sig,
        payload=MetaWebhookPayload.model_validate_json(raw_bytes),
    )
    assert ack.enqueued_events == 1
    assert len(arq_stub.enqueued) == 1

    # 2. Execute AgentService with RAG + ReservationService
    tenant = Tenant(
        id=tenant_id,
        name="La Mafia Se Sienta a la Mesa (Málaga Centro)",
        slug="la-mafia-malaga-centro",
        timezone="Europe/Madrid",
        is_active=True,
        settings={"auto_assign_tables": True},
    )
    area = DiningArea(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        name="Salón Principal",
        is_active=True,
    )
    table = RestaurantTable(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        area_id=area.id,
        table_number="S-02",
        capacity_min=2,
        capacity_max=4,
        is_active=True,
    )
    table.dining_area = area
    shift = OperatingHours(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        day_of_week=4,
        shift_name="Cena",
        open_time=time(20, 0),
        close_time=time(23, 30),
        is_closed=False,
    )
    doc = KnowledgeDocument(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        category=KnowledgeCategory.MENU_ITEM,
        title="Risotto Tartufato e Funghi con Ibérico",
        content="Arroz carnaroli cremoso con trufa negra. Precio: 17,90 €. Opción sin gluten disponible.",
        doc_metadata={"price_eur": 17.90, "gluten_free_available": True},
        embedding=deterministic_fallback_vector("risotto trufa sin gluten"),
        is_active=True,
    )

    class _SmokeEmbedder:
        async def embed_text(self, text: str, *, task_type: str = "RETRIEVAL_QUERY") -> list[float]:
            return deterministic_fallback_vector(text)

    class _SmokeKnowledgeRepo:
        async def search_by_cosine_similarity(self, **kwargs: Any) -> list[tuple[KnowledgeDocument, float]]:
            return [(doc, 0.94)]

    class _SmokeResRepo:
        def __init__(self) -> None:
            self.reservations: list[Any] = []

        async def get_tenant(self, tid: uuid.UUID, *, for_update: bool = False) -> Tenant | None:
            return tenant if tid == tenant_id else None

        async def resolve_area_by_name(self, tid: uuid.UUID, name: str) -> DiningArea | None:
            return area

        async def list_operating_hours_for_day(self, tid: uuid.UUID, day: int) -> list[OperatingHours]:
            return [shift] if day == 4 else []

        async def get_candidate_tables(self, **kwargs: Any) -> list[RestaurantTable]:
            return [table]

        async def list_reservations_in_window(self, **kwargs: Any) -> list[Any]:
            return self.reservations

        async def create_reservation(self, **kwargs: Any) -> Any:
            from app.domain.models.reservation import Reservation

            res = Reservation(
                id=uuid.uuid4(),
                created_at=datetime.now(tz=timezone.utc),
                updated_at=datetime.now(tz=timezone.utc),
                **kwargs,
            )
            self.reservations.append(res)
            return res

    conv = Conversation(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        channel_type=ChannelType.WHATSAPP,
        external_user_id="34655443322",
        external_user_name="Javier Ortega",
        status=ConversationStatus.BOT_ACTIVE,
        context_state={},
    )

    class _SmokeConvRepo:
        async def get_conversation_by_id(self, **kwargs: Any) -> Conversation:
            return conv

        async def get_recent_messages(self, **kwargs: Any) -> list[Any]:
            return []

        async def update_conversation_state(
            self,
            *,
            conversation: Conversation,
            context_state: dict[str, Any] | None = None,
            status: ConversationStatus | None = None,
        ) -> Conversation:
            if context_state is not None:
                conversation.context_state = dict(context_state)
            if status is not None:
                conversation.status = status
            return conversation

    res_repo = _SmokeResRepo()
    res_service = ReservationService(session=None)  # type: ignore[arg-type]
    res_service._repo = res_repo  # type: ignore[assignment]

    rag_service = RAGService(
        session=None,  # type: ignore[arg-type]
        embedding_provider=_SmokeEmbedder(),
        knowledge_repo=_SmokeKnowledgeRepo(),  # type: ignore[arg-type]
    )

    agent = AgentService(
        session=None,  # type: ignore[arg-type]
        interactions_client=_SmokeInteractionsClient(),
        rag_service=rag_service,
    )
    agent._res_repo = res_repo  # type: ignore[assignment]
    agent._conv_repo = _SmokeConvRepo()  # type: ignore[assignment]
    agent._reservation_service = res_service

    enqueued_msg = arq_stub.enqueued[0][1]
    turn_result = await agent.process_turn(
        tenant_id=tenant_id,
        conversation_id=conv.id,
        inbound_text=enqueued_msg["content"],
    )

    assert turn_result.booked_reservation_id is not None
    assert turn_result.updated_context_state["confirmed_table_number"] == "S-02"
    assert len(res_repo.reservations) == 1
    assert res_repo.reservations[0].status == ReservationStatus.CONFIRMED

    logger.info(
        "smoke_test_e2e_passed",
        booked_reservation_id=turn_result.booked_reservation_id,
        assigned_table=turn_result.updated_context_state["confirmed_table_number"],
        reply_text=turn_result.reply_text,
    )
    return {
        "status": "PASSED",
        "booked_reservation_id": turn_result.booked_reservation_id,
        "reply_text": turn_result.reply_text,
    }


if __name__ == "__main__":
    asyncio.run(run_e2e_smoke_test())
