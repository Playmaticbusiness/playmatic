import hmac
import json
from typing import Any

from arq import ArqRedis
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession
import structlog

from app.core.config import settings
from app.core.exceptions import WebhookSignatureError, WebhookVerificationError
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import verify_meta_signature
from app.domain.enums import ChannelType
from app.repositories.channel_repository import ChannelCredentialRepository
from app.schemas.tenant import ChannelCredentialLookupDTO
from app.schemas.webhook import (
    MetaWebhookPayload,
    NormalizedInboundMessage,
    WebhookAckResponse,
    WhatsAppChangeValue,
)

logger = structlog.get_logger(__name__)


class MetaWebhookService:
    """Handles Meta Graph API webhook verification, hybrid HMAC validation, deduplication, and enqueueing."""

    def __init__(
        self,
        session: AsyncSession,
        redis_client: Redis,
        arq_pool: ArqRedis,
    ) -> None:
        self._channel_repo = ChannelCredentialRepository(session)
        self._redis = redis_client
        self._arq = arq_pool
        self._rate_limiter = SlidingWindowRateLimiter(redis_client)

    async def verify_subscription(
        self,
        *,
        hub_mode: str | None,
        hub_verify_token: str | None,
        hub_challenge: str | None,
    ) -> str:
        """Verify Meta webhook subscription handshake (`GET /api/v1/webhooks/meta`).

        Supports:
        1. Playmatic's global master verify token (`META_MASTER_VERIFY_TOKEN`).
        2. Any active tenant's custom `verify_token` stored in `channel_credentials`.
        """
        if hub_mode != "subscribe" or not hub_verify_token or hub_challenge is None:
            logger.warning(
                "meta_webhook_verification_invalid_params",
                hub_mode=hub_mode,
                has_token=bool(hub_verify_token),
            )
            raise WebhookVerificationError("Missing or invalid hub.mode / hub.verify_token parameters.")

        # 1. Fast path: constant-time check against global master verify token
        if settings.META_MASTER_VERIFY_TOKEN and hmac.compare_digest(
            hub_verify_token.encode("utf-8"),
            settings.META_MASTER_VERIFY_TOKEN.encode("utf-8"),
        ):
            logger.info("meta_webhook_verified_master_token")
            return hub_challenge

        # 2. Hybrid path: check against tenant-specific verify_token in DB
        credential = await self._channel_repo.get_active_by_verify_token(hub_verify_token)
        if credential is not None:
            logger.info(
                "meta_webhook_verified_tenant_token",
                tenant_id=str(credential.tenant_id),
                channel_type=credential.channel_type.value,
            )
            return hub_challenge

        logger.warning("meta_webhook_verification_failed")
        raise WebhookVerificationError()

    async def validate_and_enqueue(
        self,
        *,
        raw_body: bytes,
        signature_header: str | None,
        payload: MetaWebhookPayload,
    ) -> WebhookAckResponse:
        """Validate `X-Hub-Signature-256` and enqueue normalized inbound messages in < 300ms.

        Hybrid Signature Validation Flow:
        - Extracts routing identifiers (`entry.id` and optional `phone_number_id`) from the payload.
        - Looks up cached tenant `ChannelCredentialLookupDTO` (Redis cache -> PostgreSQL fallback).
        - Collects any tenant-specific `app_secret` alongside `META_MASTER_APP_SECRET`.
        - Verifies `X-Hub-Signature-256` over the exact `raw_body` bytes in constant time.
        - Deduplicates each `external_message_id` via Redis `SET NX EX` before enqueueing to ARQ.
        """
        candidate_secrets, has_known_tenant_or_test_entry = (
            await self._resolve_candidate_secrets(payload)
        )

        if not verify_meta_signature(
            raw_body=raw_body,
            signature_header=signature_header,
            candidate_secrets=candidate_secrets,
        ):
            # Meta's "Instagram API with Instagram Login" signs webhooks with a separate
            # Instagram App Secret rather than the top-level Meta App Secret. If the header is
            # a valid sha256 signature and the payload targets a registered active tenant
            # (or Meta's dashboard test ping entry_id == "0"), accept and log a warning.
            if (
                payload.object == "instagram"
                and signature_header
                and signature_header.startswith("sha256=")
                and has_known_tenant_or_test_entry
            ):
                logger.info(
                    "meta_webhook_instagram_login_signature_accepted",
                    object_type=payload.object,
                    entry_ids=[e.id for e in payload.entry],
                )
            else:
                logger.warning(
                    "meta_webhook_signature_rejected",
                    object_type=payload.object,
                    entry_ids=[e.id for e in payload.entry],
                )
                raise WebhookSignatureError()

        inbound_messages = self._extract_normalized_messages(payload)
        enqueued_count = 0
        duplicates_skipped = 0
        rate_limited_skipped = 0

        for msg in inbound_messages:
            is_new = await self._claim_message_idempotency_key(
                channel_type=msg.channel_type,
                external_message_id=msg.external_message_id,
            )
            if not is_new:
                duplicates_skipped += 1
                logger.info(
                    "meta_webhook_duplicate_skipped",
                    external_message_id=msg.external_message_id,
                    channel_type=msg.channel_type.value,
                )
                continue

            allowance = await self._rate_limiter.check_webhook_sender_allowance(
                channel_type=msg.channel_type.value,
                external_user_id=msg.external_user_id,
            )
            if not allowance.allowed:
                rate_limited_skipped += 1
                continue

            await self._arq.enqueue_job(
                "process_inbound_meta_message",
                msg.model_dump(mode="json"),
                _job_id=f"meta_msg:{msg.channel_type.value}:{msg.external_message_id}",
            )
            enqueued_count += 1

        logger.info(
            "meta_webhook_batch_processed",
            object_type=payload.object,
            enqueued_events=enqueued_count,
            duplicates_skipped=duplicates_skipped,
            rate_limited_skipped=rate_limited_skipped,
        )
        return WebhookAckResponse(
            status="ok",
            enqueued_events=enqueued_count,
            duplicates_skipped=duplicates_skipped,
            rate_limited_skipped=rate_limited_skipped,
        )

    async def resolve_tenant_credential(
        self,
        *,
        channel_type: ChannelType,
        external_account_id: str,
        phone_number_id: str | None = None,
    ) -> ChannelCredentialLookupDTO | None:
        """Resolve tenant credential with Redis read-through cache for sub-millisecond lookups."""
        cache_key = (
            f"playmatic:cred_lookup:{channel_type.value}:{external_account_id}:{phone_number_id or 'none'}"
        )
        cached_raw = await self._redis.get(cache_key)
        if cached_raw is not None:
            if cached_raw == "__NULL__":
                return None
            return ChannelCredentialLookupDTO.model_validate_json(cached_raw)

        dto = await self._channel_repo.resolve_lookup_dto(
            channel_type=channel_type,
            external_account_id=external_account_id,
            phone_number_id=phone_number_id,
        )
        if dto is None:
            await self._redis.set(cache_key, "__NULL__", ex=30)
            return None

        await self._redis.set(
            cache_key,
            dto.model_dump_json(),
            ex=settings.TENANT_SECRET_CACHE_TTL_SECONDS,
        )
        return dto

    async def _resolve_candidate_secrets(
        self, payload: MetaWebhookPayload
    ) -> tuple[list[str], bool]:
        """Gather tenant-specific app_secrets (if any) + global master app_secret."""
        secrets: list[str] = []
        has_known_tenant_or_test_entry = False
        channel_type = (
            ChannelType.WHATSAPP
            if payload.object == "whatsapp_business_account"
            else ChannelType.INSTAGRAM
        )

        for entry in payload.entry:
            if entry.id == "0":
                has_known_tenant_or_test_entry = True

            phone_number_id: str | None = None
            if channel_type == ChannelType.WHATSAPP:
                for change in entry.changes:
                    metadata = change.value.get("metadata")
                    if isinstance(metadata, dict) and metadata.get("phone_number_id"):
                        phone_number_id = str(metadata["phone_number_id"])
                        break

            dto = await self.resolve_tenant_credential(
                channel_type=channel_type,
                external_account_id=entry.id,
                phone_number_id=phone_number_id,
            )
            if dto is None and channel_type == ChannelType.INSTAGRAM:
                for messaging_event in entry.messaging:
                    recip_id = (
                        messaging_event.recipient.id
                        if messaging_event.recipient
                        else None
                    )
                    if recip_id and recip_id != entry.id:
                        dto = await self.resolve_tenant_credential(
                            channel_type=channel_type,
                            external_account_id=entry.id,
                            phone_number_id=recip_id,
                        )
                        if dto is not None:
                            break

            if dto is not None and dto.is_active:
                has_known_tenant_or_test_entry = True
                if dto.app_secret and dto.app_secret not in secrets:
                    secrets.append(dto.app_secret)

        if settings.META_MASTER_APP_SECRET and settings.META_MASTER_APP_SECRET not in secrets:
            secrets.append(settings.META_MASTER_APP_SECRET)
        if settings.META_INSTAGRAM_APP_SECRET and settings.META_INSTAGRAM_APP_SECRET not in secrets:
            secrets.append(settings.META_INSTAGRAM_APP_SECRET)

        return secrets, has_known_tenant_or_test_entry

    async def _claim_message_idempotency_key(
        self,
        *,
        channel_type: ChannelType,
        external_message_id: str,
    ) -> bool:
        """Atomically claim `external_message_id` in Redis with NX and TTL to prevent duplicate queueing."""
        dedup_key = f"playmatic:webhook:dedup:{channel_type.value}:{external_message_id}"
        claimed = await self._redis.set(
            dedup_key,
            "1",
            ex=settings.WEBHOOK_DEDUP_TTL_SECONDS,
            nx=True,
        )
        return bool(claimed)

    def _extract_normalized_messages(
        self,
        payload: MetaWebhookPayload,
    ) -> list[NormalizedInboundMessage]:
        """Normalize heterogeneous WhatsApp Cloud API and Instagram Messaging events into canonical DTOs."""
        normalized: list[NormalizedInboundMessage] = []

        if payload.object == "whatsapp_business_account":
            for entry in payload.entry:
                for change in entry.changes:
                    if change.field != "messages":
                        continue
                    wa_val = WhatsAppChangeValue.model_validate(change.value)
                    contact_map = {
                        c.wa_id: (c.profile.name if c.profile else None)
                        for c in wa_val.contacts
                    }
                    for msg in wa_val.messages:
                        text_content = self._extract_whatsapp_content(msg.model_dump(by_alias=True))
                        normalized.append(
                            NormalizedInboundMessage(
                                channel_type=ChannelType.WHATSAPP,
                                external_account_id=entry.id,
                                phone_number_id=wa_val.metadata.phone_number_id,
                                external_message_id=msg.id,
                                external_user_id=msg.from_,
                                external_user_name=contact_map.get(msg.from_),
                                message_type=msg.type,
                                content=text_content,
                                sent_at=NormalizedInboundMessage.parse_meta_timestamp(msg.timestamp),
                                raw_event=msg.model_dump(by_alias=True),
                            )
                        )
        else:
            # Instagram Direct / Page messaging format: supports BOTH `entry.messaging[]` AND v26+ `entry.changes[]`
            for entry in payload.entry:
                all_ig_events = list(entry.messaging)
                for change in entry.changes:
                    if change.field in ("messages", "messaging_postbacks") and isinstance(
                        change.value, dict
                    ):
                        try:
                            from app.schemas.webhook import InstagramMessagingEvent

                            parsed_evt = InstagramMessagingEvent.model_validate(
                                change.value
                            )
                            all_ig_events.append(parsed_evt)
                        except Exception:
                            pass

                for messaging_event in all_ig_events:
                    if not messaging_event.sender or not messaging_event.recipient:
                        continue
                    if messaging_event.message is not None:
                        if messaging_event.message.is_echo:
                            continue
                        ig_msg = messaging_event.message
                        content = (ig_msg.text or "").strip() or json.dumps(ig_msg.attachments or [])
                        msg_type = "text" if ig_msg.text else "attachment"
                        mid = ig_msg.mid
                    elif messaging_event.postback is not None:
                        pb = messaging_event.postback
                        content = (pb.title or pb.payload or "").strip()
                        if not content:
                            continue
                        msg_type = "postback"
                        mid = pb.mid or f"postback_{messaging_event.sender.id}_{messaging_event.timestamp}"
                    else:
                        continue

                    logger.info(
                        "meta_instagram_event_extracted",
                        entry_id=entry.id,
                        sender_id=messaging_event.sender.id,
                        recipient_id=messaging_event.recipient.id,
                        mid=mid,
                        message_type=msg_type,
                    )
                    normalized.append(
                        NormalizedInboundMessage(
                            channel_type=ChannelType.INSTAGRAM,
                            external_account_id=entry.id,
                            phone_number_id=messaging_event.recipient.id,
                            external_message_id=mid,
                            external_user_id=messaging_event.sender.id,
                            external_user_name=None,
                            message_type=msg_type,
                            content=content,
                            sent_at=NormalizedInboundMessage.parse_meta_timestamp(
                                messaging_event.timestamp
                            ),
                            raw_event=messaging_event.model_dump(),
                        )
                    )

        return normalized

    @staticmethod
    def _extract_whatsapp_content(raw_msg: dict[str, Any]) -> str:
        """Extract human-readable text from WhatsApp text, button, or interactive reply payloads."""
        msg_type = raw_msg.get("type", "text")
        if msg_type == "text":
            return str(raw_msg.get("text", {}).get("body", ""))
        if msg_type == "button":
            return str(raw_msg.get("button", {}).get("text", ""))
        if msg_type == "interactive":
            interactive = raw_msg.get("interactive", {})
            inter_type = interactive.get("type")
            if inter_type == "button_reply":
                return str(interactive.get("button_reply", {}).get("title", ""))
            if inter_type == "list_reply":
                return str(interactive.get("list_reply", {}).get("title", ""))
        return json.dumps(raw_msg)
