import hmac

from fastapi import APIRouter, Header, Query, Request, status
from fastapi.responses import PlainTextResponse
from pydantic import ValidationError
import structlog

from app.api.deps import MetaWebhookServiceDep
from app.core.config import settings
from app.core.exceptions import PlaymaticError, WebhookVerificationError
from app.schemas.webhook import MetaWebhookPayload, WebhookAckResponse

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/webhooks", tags=["Webhooks - Meta Graph API"])


@router.get(
    "/meta",
    response_class=PlainTextResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify Meta Webhook Subscription (WhatsApp & Instagram)",
)
async def verify_meta_webhook(
    webhook_service: MetaWebhookServiceDep,
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
) -> PlainTextResponse:
    """Handle Meta Graph API webhook verification challenge (`hub.mode`, `hub.verify_token`, `hub.challenge`).

    Validates `hub.mode == "subscribe"` and compares `hub.verify_token` against
    `META_MASTER_VERIFY_TOKEN` (with fallback to tenant-specific tokens), returning
    `hub.challenge` as `text/plain` (HTTP 200) or raising HTTP 403 on mismatch.
    """
    if hub_mode != "subscribe" or not hub_verify_token or hub_challenge is None:
        logger.warning(
            "meta_webhook_verification_invalid_params",
            hub_mode=hub_mode,
            has_token=bool(hub_verify_token),
        )
        raise WebhookVerificationError(
            "Missing or invalid hub.mode, hub.verify_token, or hub.challenge parameters."
        )

    if settings.META_MASTER_VERIFY_TOKEN and hmac.compare_digest(
        hub_verify_token.encode("utf-8"),
        settings.META_MASTER_VERIFY_TOKEN.encode("utf-8"),
    ):
        logger.info("meta_webhook_verified_master_token")
        return PlainTextResponse(
            content=hub_challenge,
            status_code=status.HTTP_200_OK,
            media_type="text/plain",
        )

    challenge = await webhook_service.verify_subscription(
        hub_mode=hub_mode,
        hub_verify_token=hub_verify_token,
        hub_challenge=hub_challenge,
    )
    return PlainTextResponse(
        content=challenge,
        status_code=status.HTTP_200_OK,
        media_type="text/plain",
    )


@router.post(
    "/meta",
    response_model=WebhookAckResponse,
    status_code=status.HTTP_200_OK,
    summary="Ingest Meta Webhook Events with HMAC-SHA256 Validation & Async Queueing",
)
async def receive_meta_webhook(
    request: Request,
    webhook_service: MetaWebhookServiceDep,
    x_hub_signature_256: str | None = Header(default=None, alias="X-Hub-Signature-256"),
) -> WebhookAckResponse:
    """Validate `X-Hub-Signature-256` against raw request bytes and enqueue events into Redis/ARQ in < 300ms."""
    raw_body: bytes = await request.body()
    logger.info(
        "meta_webhook_raw_payload_received",
        raw_preview=raw_body.decode("utf-8", errors="replace")[:1200],
    )

    try:
        payload = MetaWebhookPayload.model_validate_json(raw_body)
    except ValidationError as exc:
        logger.warning(
            "meta_webhook_invalid_payload_schema",
            errors=exc.errors(),
        )
        raise PlaymaticError(
            message="Invalid Meta webhook payload structure.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="WEBHOOK_PAYLOAD_INVALID",
            details={"validation_errors": exc.errors()},
        ) from exc

    return await webhook_service.validate_and_enqueue(
        raw_body=raw_body,
        signature_header=x_hub_signature_256,
        payload=payload,
    )
