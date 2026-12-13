import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import structlog
from arq import cron

from sqlalchemy import select

from app.core.config import settings
from app.core.logging import setup_logging
from app.core.redis import close_redis_pools, init_redis_pools
from app.db.session import AsyncSessionLocal, engine
from app.domain.enums import (
    ChannelType,
    ConversationStatus,
    MessageDeliveryStatus,
    MessageSenderType,
)
from app.domain.models.channel_credential import ChannelCredential
from app.repositories.channel_repository import ChannelCredentialRepository
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.reservation_repository import ReservationRepository
from app.schemas.tenant import ConversationRead, MessageRead
from app.schemas.webhook import NormalizedInboundMessage
from app.services.agent_service import AgentService, get_shared_genai_client
from app.services.event_publisher import EventPublisher
from app.services.meta_client import (
    MetaGraphClient,
    close_shared_meta_http_client,
    get_shared_meta_http_client,
)
from app.services.notification_service import (
    NotificationService,
    TransactionalEmailPayload,
)

logger = structlog.get_logger(__name__)


def _resolve_tz(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("Europe/Madrid")


async def dispatch_transactional_email(
    ctx: dict[str, Any],
    email_payload_dict: dict[str, Any],
) -> dict[str, Any]:
    """ARQ background task that sends transactional emails via Brevo API v3 without blocking the main thread."""
    payload = TransactionalEmailPayload.model_validate(email_payload_dict)
    notification_service: NotificationService = (
        ctx.get("notification_service") or NotificationService()
    )
    return await notification_service.send_email(payload)


async def process_inbound_meta_message(
    ctx: dict[str, Any],
    message_payload: dict[str, Any],
) -> dict[str, Any]:
    """Low-latency ARQ background task that processes inbound Meta messages and dispatches replies."""
    inbound = NormalizedInboundMessage.model_validate(message_payload)
    recipient_account_id = inbound.phone_number_id or inbound.external_account_id
    log = logger.bind(
        mid=inbound.external_message_id,
        external_message_id=inbound.external_message_id,
        channel_type=inbound.channel_type.value,
        sender_id=inbound.external_user_id,
        recipient_id=recipient_account_id,
        external_account_id=inbound.external_account_id,
        text_preview=inbound.content[:120],
    )
    log.info("worker_dequeued_meta_message")

    # 1. Worker-level Redis deduplication by `mid`
    redis_pool = ctx.get("redis")
    if redis_pool is not None and hasattr(redis_pool, "set"):
        worker_dedup_key = (
            f"playmatic:worker:mid_dedup:{inbound.channel_type.value}:{inbound.external_message_id}"
        )
        try:
            claimed = await redis_pool.set(
                worker_dedup_key,
                "1",
                ex=settings.WEBHOOK_DEDUP_TTL_SECONDS,
                nx=True,
            )
            if not claimed:
                log.info("worker_duplicate_mid_skipped_at_redis")
                return {
                    "status": "duplicate_ignored",
                    "external_message_id": inbound.external_message_id,
                }
        except Exception as dedup_exc:
            log.warning("worker_redis_dedup_check_failed", error=str(dedup_exc))

    async with AsyncSessionLocal() as session:
        channel_repo = ChannelCredentialRepository(session)
        conv_repo = ConversationRepository(session)
        res_repo = ReservationRepository(session)

        credential_dto = await channel_repo.resolve_lookup_dto(
            channel_type=inbound.channel_type,
            external_account_id=inbound.external_account_id,
            phone_number_id=inbound.phone_number_id,
        )

        if credential_dto is None:
            if settings.META_PAGE_ACCESS_TOKEN.strip():
                log.info(
                    "worker_auto_binding_fallback_tenant_credential",
                    external_account_id=inbound.external_account_id,
                    recipient_id=recipient_account_id,
                )
                credential_dto = await channel_repo.resolve_or_create_fallback_credential(
                    channel_type=inbound.channel_type,
                    external_account_id=inbound.external_account_id,
                    phone_number_id=inbound.phone_number_id,
                )
                await session.commit()
            else:
                log.error("worker_unmapped_tenant_channel_credential")
                return {
                    "status": "unmapped_tenant",
                    "external_message_id": inbound.external_message_id,
                }

        if credential_dto is None:
            log.error("worker_unmapped_tenant_channel_credential")
            return {
                "status": "unmapped_tenant",
                "external_message_id": inbound.external_message_id,
            }

        full_credential = await channel_repo.get_by_id(
            tenant_id=credential_dto.tenant_id,
            credential_id=credential_dto.credential_id,
        )
        raw_cred_token = full_credential.access_token if full_credential is not None else None
        effective_access_token = MetaGraphClient.resolve_effective_token(raw_cred_token)
        meta_client: MetaGraphClient = ctx.get("meta_client") or MetaGraphClient()

        if inbound.channel_type == ChannelType.WHATSAPP:
            sender_identifier = (
                (full_credential.phone_number_id if full_credential else None)
                or inbound.phone_number_id
                or inbound.external_account_id
            )
        else:
            sender_identifier = (
                (full_credential.external_account_id if full_credential else None)
                or inbound.external_account_id
                or settings.META_PAGE_ID
                or "me"
            )

        # 2. Fire `typing_on` and Instagram `@username` lookup immediately in background (non-blocking)
        typing_task: asyncio.Task[bool] | None = None
        if (
            effective_access_token
            and inbound.channel_type == ChannelType.INSTAGRAM
            and hasattr(meta_client, "send_sender_action")
        ):
            typing_task = asyncio.create_task(
                meta_client.send_sender_action(
                    recipient_id=inbound.external_user_id,
                    sender_action="typing_on",
                    access_token=effective_access_token,
                    sender_identifier=sender_identifier,
                    channel_type=inbound.channel_type,
                )
            )

        profile_task: asyncio.Task[str | None] | None = None
        if (
            not inbound.external_user_name
            and inbound.channel_type == ChannelType.INSTAGRAM
            and effective_access_token
            and hasattr(meta_client, "fetch_instagram_user_profile")
        ):
            profile_task = asyncio.create_task(
                meta_client.fetch_instagram_user_profile(
                    igsid=inbound.external_user_id,
                    access_token=effective_access_token,
                )
            )

        conversation = await conv_repo.upsert_conversation(
            tenant_id=credential_dto.tenant_id,
            channel_credential_id=credential_dto.credential_id,
            channel_type=inbound.channel_type,
            external_user_id=inbound.external_user_id,
            external_user_name=inbound.external_user_name,
            message_timestamp=inbound.sent_at,
        )

        persisted_msg = await conv_repo.create_message_idempotent(
            tenant_id=credential_dto.tenant_id,
            conversation_id=conversation.id,
            external_message_id=inbound.external_message_id,
            channel_type=inbound.channel_type,
            sender_type=MessageSenderType.CUSTOMER,
            message_type=inbound.message_type,
            content=inbound.content,
            raw_payload=inbound.raw_event,
            delivery_status=MessageDeliveryStatus.RECEIVED,
            sent_at=inbound.sent_at,
        )

        await session.commit()

        if persisted_msg is None:
            if typing_task is not None and not typing_task.done():
                typing_task.cancel()
            if profile_task is not None and not profile_task.done():
                profile_task.cancel()
            log.info(
                "worker_duplicate_message_ignored_at_db",
                tenant_id=str(credential_dto.tenant_id),
                conversation_id=str(conversation.id),
            )
            return {
                "status": "duplicate_ignored",
                "tenant_id": str(credential_dto.tenant_id),
                "conversation_id": str(conversation.id),
            }

        event_publisher = EventPublisher(redis_client=ctx.get("redis"))
        # Publish inbound SSE event in background while LLM starts immediately
        inbound_sse_task = asyncio.create_task(
            event_publisher.publish_message_received(
                tenant_id=credential_dto.tenant_id,
                message=MessageRead.model_validate(persisted_msg).model_dump(mode="json"),
                conversation=ConversationRead.model_validate(conversation).model_dump(mode="json"),
            )
        )

        previous_status = conversation.status

        # 3. Invoke LLM Agent Orchestrator immediately (while typing_on & profile lookup run concurrently)
        interactions_override = ctx.get("interactions_client")
        agent_service = AgentService(
            session=session,
            interactions_client=interactions_override,
        )
        try:
            turn_result = await agent_service.process_turn(
                tenant_id=credential_dto.tenant_id,
                conversation_id=conversation.id,
                inbound_text=inbound.content,
            )
        except Exception as agent_exc:
            for bg_task in (typing_task, profile_task, inbound_sse_task):
                if bg_task is not None and not bg_task.done():
                    bg_task.cancel()
            log.error(
                "worker_agent_process_turn_failed",
                tenant_id=str(credential_dto.tenant_id),
                conversation_id=str(conversation.id),
                error_type=type(agent_exc).__name__,
                error=str(agent_exc),
            )
            raise

        # 4. SEND-FIRST: Dispatch outbound reply to Instagram/WhatsApp IMMEDIATELY before secondary DB/SSE work
        outbound_external_id: str | None = None
        delivery_status = MessageDeliveryStatus.SENT
        raw_outbound_payload: dict[str, Any] = {}

        if turn_result.reply_text:
            if effective_access_token:
                try:
                    dispatch_res = await meta_client.send_text_message(
                        channel_type=inbound.channel_type,
                        access_token=effective_access_token,
                        sender_identifier=sender_identifier,
                        recipient_id=inbound.external_user_id,
                        text=turn_result.reply_text,
                    )
                    outbound_external_id = dispatch_res.external_message_id
                    raw_outbound_payload = dispatch_res.raw_response
                except Exception as exc:
                    log.error("worker_outbound_dispatch_failed", error=str(exc))
                    delivery_status = MessageDeliveryStatus.FAILED
                    raw_outbound_payload = {"error": str(exc)}
            else:
                log.error("worker_outbound_skipped_no_access_token")
                delivery_status = MessageDeliveryStatus.FAILED
                raw_outbound_payload = {
                    "error": "No access_token or META_PAGE_ACCESS_TOKEN configured"
                }

        # 5. Collect background tasks (profile lookup, typing_on, inbound SSE) & persist state
        if profile_task is not None:
            try:
                resolved_handle = await profile_task
                if resolved_handle and not conversation.external_user_name:
                    conversation.external_user_name = resolved_handle
            except Exception:
                pass

        for bg_task in (typing_task, inbound_sse_task):
            if bg_task is not None:
                try:
                    await bg_task
                except Exception:
                    pass

        if not turn_result.reply_text:
            await session.commit()
            return {
                "status": "processed_no_reply",
                "tenant_id": str(credential_dto.tenant_id),
                "conversation_id": str(conversation.id),
                "conversation_status": turn_result.conversation_status.value,
            }

        bot_message_ext_id = outbound_external_id or f"bot_local_{uuid.uuid4()}"
        bot_msg = await conv_repo.create_message_idempotent(
            tenant_id=credential_dto.tenant_id,
            conversation_id=conversation.id,
            external_message_id=bot_message_ext_id,
            channel_type=inbound.channel_type,
            sender_type=MessageSenderType.BOT,
            message_type="text",
            content=turn_result.reply_text,
            raw_payload=raw_outbound_payload,
            delivery_status=delivery_status,
            sent_at=datetime.now(tz=timezone.utc),
        )
        await session.commit()
        await session.refresh(conversation)

        log.info(
            "worker_agent_turn_generated",
            tenant_id=str(credential_dto.tenant_id),
            conversation_id=str(conversation.id),
            conversation_status=turn_result.conversation_status.value,
            booked_reservation_id=turn_result.booked_reservation_id,
            escalated_to_human=turn_result.escalated_to_human,
            reply_preview=(turn_result.reply_text or "")[:160],
        )

        if turn_result.escalated_to_human or conversation.status != previous_status:
            await event_publisher.publish_conversation_status_changed(
                tenant_id=credential_dto.tenant_id,
                conversation=ConversationRead.model_validate(conversation).model_dump(mode="json"),
                reason=str(turn_result.updated_context_state.get("handoff_reason", "")) or None,
            )

        if bot_msg is not None:
            await event_publisher.publish_message_sent(
                tenant_id=credential_dto.tenant_id,
                message=MessageRead.model_validate(bot_msg).model_dump(mode="json"),
                conversation=ConversationRead.model_validate(conversation).model_dump(mode="json"),
            )

        await _enqueue_turn_notifications(
            ctx=ctx,
            res_repo=res_repo,
            tenant_id=credential_dto.tenant_id,
            conversation_id=conversation.id,
            inbound=inbound,
            booked_reservation_id=turn_result.booked_reservation_id,
            escalated_to_human=turn_result.escalated_to_human,
            context_state=turn_result.updated_context_state,
        )

        return {
            "status": "replied",
            "tenant_id": str(credential_dto.tenant_id),
            "conversation_id": str(conversation.id),
            "inbound_message_id": str(persisted_msg.id),
            "bot_message_id": str(bot_msg.id) if bot_msg else None,
            "booked_reservation_id": turn_result.booked_reservation_id,
            "conversation_status": turn_result.conversation_status.value,
        }


async def _enqueue_turn_notifications(
    *,
    ctx: dict[str, Any],
    res_repo: ReservationRepository,
    tenant_id: uuid.UUID,
    conversation_id: uuid.UUID,
    inbound: NormalizedInboundMessage,
    booked_reservation_id: str | None,
    escalated_to_human: bool,
    context_state: dict[str, Any],
) -> None:
    """Build and enqueue Brevo email jobs on ARQ Redis without blocking the turn."""
    if not booked_reservation_id and not escalated_to_human:
        return

    tenant = await res_repo.get_tenant(tenant_id)
    if tenant is None:
        return

    notif_email = tenant.settings.get("notification_email") or tenant.contact_email
    redis_pool = ctx.get("redis")

    if booked_reservation_id:
        reservation = await res_repo.get_reservation_by_id(
            tenant_id=tenant_id,
            reservation_id=uuid.UUID(booked_reservation_id),
        )
        if reservation is not None:
            tz = _resolve_tz(tenant.timezone)
            email_payload = NotificationService.build_reservation_confirmation_payload(
                tenant_id=tenant.id,
                restaurant_name=tenant.name,
                notification_email=notif_email,
                reservation_id=reservation.id,
                customer_name=reservation.customer_name,
                customer_phone=reservation.customer_phone,
                customer_email=reservation.customer_email,
                party_size=reservation.party_size,
                reservation_time_utc=reservation.reservation_time,
                reservation_time_local_str=reservation.reservation_time.astimezone(tz).strftime(
                    "%Y-%m-%d %H:%M"
                ),
                duration_minutes=reservation.duration_minutes,
                table_number=reservation.table.table_number if reservation.table else None,
                area_name=(
                    reservation.table.dining_area.name
                    if reservation.table and reservation.table.dining_area
                    else None
                ),
                special_requests=reservation.special_requests,
            )
            if email_payload is not None and redis_pool is not None:
                await redis_pool.enqueue_job(
                    "dispatch_transactional_email",
                    email_payload.model_dump(mode="json"),
                )

    if escalated_to_human:
        alert_payload = NotificationService.build_human_handoff_alert_payload(
            tenant_id=tenant.id,
            restaurant_name=tenant.name,
            notification_email=notif_email,
            conversation_id=conversation_id,
            channel_type=inbound.channel_type.value,
            external_user_id=inbound.external_user_id,
            external_user_name=inbound.external_user_name,
            reason=str(context_state.get("handoff_reason", "Solicitud de atención humana")),
            urgency=str(context_state.get("handoff_urgency", "medium")),
            last_customer_message=inbound.content,
        )
        if alert_payload is not None and redis_pool is not None:
            await redis_pool.enqueue_job(
                "dispatch_transactional_email",
                alert_payload.model_dump(mode="json"),
            )


def token_needs_refresh(extra_metadata: dict[str, Any] | None, now: datetime | None = None) -> bool:
    """True si el token caduca en menos de 10 días o no consta su caducidad."""
    now = now or datetime.now(timezone.utc)
    meta = extra_metadata or {}
    expires_raw = meta.get("token_expires_at")
    if expires_raw:
        try:
            expires = datetime.fromisoformat(str(expires_raw).replace("Z", "+00:00"))
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            return expires - now < timedelta(days=10)
        except ValueError:
            return True
    refreshed_at = meta.get("refreshed_at_epoch")
    expires_in = meta.get("expires_in_seconds")
    if refreshed_at and expires_in:
        expires = datetime.fromtimestamp(int(refreshed_at) + int(expires_in), tz=timezone.utc)
        return expires - now < timedelta(days=10)
    return True

async def refresh_expiring_meta_tokens(ctx: dict[str, Any]) -> dict[str, Any]:
    """Background task that refreshes long-lived Meta tokens and synchronizes Playmatic master-managed channels."""
    meta_client: MetaGraphClient = ctx.get("meta_client") or MetaGraphClient()
    master_count = 0
    refreshed_count = 0

    async with AsyncSessionLocal() as session:
        stmt = select(ChannelCredential).where(ChannelCredential.is_active.is_(True))
        creds = list((await session.execute(stmt)).scalars().all())
        for cred in creds:
            tok = (cred.access_token or "").strip()
            if MetaGraphClient.is_master_managed_marker(tok) or (
                bool(settings.META_PAGE_ACCESS_TOKEN.strip())
                and tok == settings.META_PAGE_ACCESS_TOKEN.strip()
            ):
                master_count += 1
                continue
            if not token_needs_refresh(cred.extra_metadata):
                continue
            new_tok, info = await meta_client.refresh_long_lived_token(tok)
            if new_tok and new_tok != tok:
                cred.access_token = new_tok
                refreshed_count += 1
            meta_dict = dict(cred.extra_metadata or {})
            meta_dict.update(info)
            if info.get("refreshed") and info.get("expires_in_seconds"):
                meta_dict["token_expires_at"] = (
                    datetime.now(timezone.utc) + timedelta(seconds=int(info["expires_in_seconds"]))
                ).isoformat()
                meta_dict.pop("token_refresh_error", None)
            elif not info.get("refreshed"):
                meta_dict["token_refresh_error"] = str(info.get("error") or info.get("reason") or "unknown")
                meta_dict["token_refresh_error_at"] = datetime.now(timezone.utc).isoformat()
            cred.extra_metadata = meta_dict
        await session.commit()

    return {
        "total_channels": master_count + refreshed_count,
        "master_managed_channels": master_count,
        "refreshed_custom_channels": refreshed_count,
    }


async def startup(ctx: dict[str, Any]) -> None:
    """Initialize structured logging and warm shared Redis/DB/HTTP/GenAI pools on ARQ worker startup."""
    setup_logging()
    await init_redis_pools()
    ctx["meta_client"] = MetaGraphClient(http_client=get_shared_meta_http_client())
    if settings.GEMINI_API_KEY:
        try:
            get_shared_genai_client()
        except Exception:
            pass
    logger.info("playmatic_arq_worker_started", environment=settings.ENVIRONMENT)


async def shutdown(ctx: dict[str, Any]) -> None:
    """Dispose SQLAlchemy, HTTP, and Redis connection pools on ARQ worker shutdown."""
    await close_shared_meta_http_client()
    await close_redis_pools()
    await engine.dispose()
    logger.info("playmatic_arq_worker_stopped")


class WorkerSettings:
    """ARQ Worker configuration class with ultra-low `poll_delay` (50ms) for real-time messaging."""

    functions = [
        process_inbound_meta_message,
        dispatch_transactional_email,
        refresh_expiring_meta_tokens,
    ]
    redis_settings = settings.redis_settings
    on_startup = startup
    on_shutdown = shutdown
    max_jobs = 50
    job_timeout = 60
    keep_result = 3600
    max_tries = 5
    poll_delay = 0.05
    cron_jobs = [cron(refresh_expiring_meta_tokens, hour=4, minute=0)]  # diario 04:00 UTC
