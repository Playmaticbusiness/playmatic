import json
from typing import Any
import uuid

from fastapi.testclient import TestClient
import pytest

from app.api.deps import get_meta_webhook_service
from app.core.config import settings
from app.core.security import compute_hmac_sha256
from app.domain.enums import ChannelType
from app.main import app
from app.schemas.tenant import ChannelCredentialLookupDTO
from app.services.webhook_service import MetaWebhookService


class FakeRedis:
    """In-memory async Redis stub for unit testing webhook deduplication and caching."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(
        self,
        key: str,
        value: str,
        ex: int | None = None,
        nx: bool = False,
    ) -> bool:
        if nx and key in self.store:
            return False
        self.store[key] = value
        return True


class FakeArqPool:
    """In-memory ARQ pool stub capturing enqueued jobs."""

    def __init__(self) -> None:
        self.jobs: list[tuple[str, dict[str, Any], str | None]] = []

    async def enqueue_job(
        self,
        function_name: str,
        payload: dict[str, Any],
        _job_id: str | None = None,
    ) -> None:
        self.jobs.append((function_name, payload, _job_id))


class FakeSession:
    """Minimal async session stub."""


@pytest.fixture
def webhook_test_context() -> tuple[TestClient, FakeRedis, FakeArqPool]:
    fake_redis = FakeRedis()
    fake_arq = FakeArqPool()
    service = MetaWebhookService(
        session=FakeSession(),  # type: ignore[arg-type]
        redis_client=fake_redis,  # type: ignore[arg-type]
        arq_pool=fake_arq,  # type: ignore[arg-type]
    )

    # Pre-populate tenant credential in Redis lookup cache with a custom tenant secret
    tenant_dto = ChannelCredentialLookupDTO(
        credential_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        channel_type=ChannelType.WHATSAPP,
        external_account_id="WABA_12345",
        phone_number_id="PHONE_67890",
        app_secret="tenant_custom_secret_xyz",
        verify_token="tenant_verify_token",
        is_active=True,
    )
    cache_key = "playmatic:cred_lookup:WHATSAPP:WABA_12345:PHONE_67890"
    fake_redis.store[cache_key] = tenant_dto.model_dump_json()

    app.dependency_overrides[get_meta_webhook_service] = lambda: service
    client = TestClient(app)
    yield client, fake_redis, fake_arq
    app.dependency_overrides.clear()


def test_verify_meta_webhook_success(
    webhook_test_context: tuple[TestClient, FakeRedis, FakeArqPool],
) -> None:
    client, _, _ = webhook_test_context
    response = client.get(
        "/api/v1/webhooks/meta",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": settings.META_MASTER_VERIFY_TOKEN,
            "hub.challenge": "1158201444",
        },
    )
    assert response.status_code == 200
    assert response.text == "1158201444"


def test_receive_whatsapp_webhook_hybrid_signature_and_deduplication(
    webhook_test_context: tuple[TestClient, FakeRedis, FakeArqPool],
) -> None:
    client, _, fake_arq = webhook_test_context
    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA_12345",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "34600000000",
                                "phone_number_id": "PHONE_67890",
                            },
                            "contacts": [
                                {
                                    "profile": {"name": "Carlos Ruiz"},
                                    "wa_id": "34699112233",
                                }
                            ],
                            "messages": [
                                {
                                    "from": "34699112233",
                                    "id": "wamid.HBgLMzQ2OTkxMTIyMzMVAgASGCA1",
                                    "timestamp": "1730800000",
                                    "text": {"body": "Hola, quiero reservar mesa para 4 hoy a las 21:30"},
                                    "type": "text",
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }
    raw_bytes = json.dumps(payload).encode("utf-8")
    signature = compute_hmac_sha256(raw_bytes, "tenant_custom_secret_xyz")

    # First delivery: enqueued
    res1 = client.post(
        "/api/v1/webhooks/meta",
        content=raw_bytes,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": signature,
        },
    )
    assert res1.status_code == 200
    assert res1.json() == {
        "status": "ok",
        "enqueued_events": 1,
        "duplicates_skipped": 0,
        "rate_limited_skipped": 0,
    }
    assert len(fake_arq.jobs) == 1

    # Second delivery (Meta retry with same wamid): deduplicated in Redis
    res2 = client.post(
        "/api/v1/webhooks/meta",
        content=raw_bytes,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": signature,
        },
    )
    assert res2.status_code == 200
    assert res2.json() == {
        "status": "ok",
        "enqueued_events": 0,
        "duplicates_skipped": 1,
        "rate_limited_skipped": 0,
    }
    assert len(fake_arq.jobs) == 1


def test_receive_instagram_dm_extraction_and_mid_deduplication(
    webhook_test_context: tuple[TestClient, FakeRedis, FakeArqPool],
) -> None:
    """Verify Instagram DM payload extracts sender.id, recipient.id, message.mid, and message.text."""
    client, fake_redis, fake_arq = webhook_test_context

    # Pre-cache negative lookup so master secret is used for @playmaticteam (Page ID 1398996086634668)
    fake_redis.store["playmatic:cred_lookup:INSTAGRAM:1398996086634668:none"] = "__NULL__"

    ig_payload = {
        "object": "instagram",
        "entry": [
            {
                "id": "1398996086634668",
                "time": 1730825000000,
                "messaging": [
                    {
                        "sender": {"id": "IGSID_USER_998877"},
                        "recipient": {"id": "1398996086634668"},
                        "timestamp": 1730825000123,
                        "message": {
                            "mid": "m_ig_mid_playmatic_001",
                            "text": "Hola! Tenéis mesa para cenar 2 personas hoy a las 21:30?",
                        },
                    }
                ],
            }
        ],
    }
    raw_bytes = json.dumps(ig_payload).encode("utf-8")
    signature = compute_hmac_sha256(raw_bytes, settings.META_MASTER_APP_SECRET)

    res = client.post(
        "/api/v1/webhooks/meta",
        content=raw_bytes,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": signature,
        },
    )
    assert res.status_code == 200
    assert res.json()["enqueued_events"] == 1
    assert len(fake_arq.jobs) == 1

    fn_name, enqueued_msg, job_id = fake_arq.jobs[0]
    assert fn_name == "process_inbound_meta_message"
    assert job_id == "meta_msg:INSTAGRAM:m_ig_mid_playmatic_001"
    assert enqueued_msg["channel_type"] == "INSTAGRAM"
    assert enqueued_msg["external_user_id"] == "IGSID_USER_998877"
    assert enqueued_msg["phone_number_id"] == "1398996086634668"
    assert enqueued_msg["external_message_id"] == "m_ig_mid_playmatic_001"
    assert "mesa para cenar 2 personas" in enqueued_msg["content"]


@pytest.mark.asyncio
async def test_meta_graph_client_send_instagram_dm() -> None:
    """Verify MetaGraphClient dispatches Instagram DMs to `/me/messages` with Bearer token."""
    import httpx
    from app.services.meta_client import MetaGraphClient

    captured_requests: list[httpx.Request] = []

    def mock_handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(
            200,
            json={"recipient_id": "IGSID_USER_998877", "message_id": "m_out_999"},
        )

    transport = httpx.MockTransport(mock_handler)
    async with httpx.AsyncClient(transport=transport) as http_client:
        meta_client = MetaGraphClient(api_version="v21.0", http_client=http_client)
        result = await meta_client.send_instagram_dm(
            recipient_id="IGSID_USER_998877",
            text="¡Hola! Sí, tenemos mesa libre a las 21:30. ¿A nombre de quién reservamos?",
            access_token="EAAB_real_page_token_123",
        )

    assert result.external_message_id == "m_out_999"
    assert len(captured_requests) == 1
    sent_req = captured_requests[0]
    assert str(sent_req.url) == "https://graph.facebook.com/v21.0/me/messages"
    assert sent_req.headers["Authorization"] == "Bearer EAAB_real_page_token_123"
    sent_body = json.loads(sent_req.content.decode("utf-8"))
    assert sent_body == {
        "recipient": {"id": "IGSID_USER_998877"},
        "messaging_type": "RESPONSE",
        "message": {
            "text": "¡Hola! Sí, tenemos mesa libre a las 21:30. ¿A nombre de quién reservamos?"
        },
    }
