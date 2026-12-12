from datetime import datetime, timezone
from typing import Any
import uuid

from fastapi import APIRouter, Query, status
import structlog

from app.api.deps import (
    ArqPoolDep,
    CurrentUserDep,
    DBSessionDep,
    EventPublisherDep,
)
from app.core.exceptions import PlaymaticError, ResourceNotFoundError
from app.domain.enums import (
    ChannelType,
    ConversationStatus,
    MessageDeliveryStatus,
    MessageSenderType,
)
from app.repositories.channel_repository import ChannelCredentialRepository
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.reservation_repository import ReservationRepository
from app.schemas.dashboard import (
    ConversationManualReplyRequest,
    ConversationTakeoverRequest,
    PaginatedConversationsResponse,
    PaginatedMessagesResponse,
)
from app.schemas.tenant import ConversationRead, MessageRead
from app.services.meta_client import MetaGraphClient
from app.services.notification_service import NotificationService

logger = structlog.get_logger(__name__)

router = APIRouter(
    prefix="/dashboard/conversations",
    tags=["Dashboard - Omnichannel Conversations"],
)


@router.get(
    "",
    response_model=PaginatedConversationsResponse,
    status_code=status.HTTP_200_OK,
    summary="List Active Tenant Conversations Filtered by Channel and Status",
)
async def list_conversations(
    current_user: CurrentUserDep,
    session: DBSessionDep,
    channel_type: ChannelType | None = Query(default=None),
    conversation_status: ConversationStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> PaginatedConversationsResponse:
    """List customer conversations strictly isolated by `current_user.tenant_id`."""
    conv_repo = ConversationRepository(session)
    total, items = await conv_repo.list_conversations_paginated(
        tenant_id=current_user.tenant_id,
        channel_type=channel_type,
        status=conversation_status,
        limit=limit,
        offset=offset,
    )
    return PaginatedConversationsResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[ConversationRead.model_validate(c) for c in items],
    )


@router.get(
    "/{conversation_id}/messages",
    response_model=PaginatedMessagesResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Paginated Chronological Message History for a Conversation",
)
async def list_conversation_messages(
    conversation_id: uuid.UUID,
    current_user: CurrentUserDep,
    session: DBSessionDep,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> PaginatedMessagesResponse:
    """Fetch chronological message history for a conversation belonging to `current_user.tenant_id`."""
    conv_repo = ConversationRepository(session)
    conversation = await conv_repo.get_conversation_by_id(
        tenant_id=current_user.tenant_id,
        conversation_id=conversation_id,
    )
    if conversation is None:
        raise ResourceNotFoundError("Conversation", str(conversation_id))

    total, messages = await conv_repo.list_messages_paginated(
        tenant_id=current_user.tenant_id,
        conversation_id=conversation_id,
        limit=limit,
        offset=offset,
    )
    return PaginatedMessagesResponse(
        conversation_id=conversation.id,
        total=total,
        limit=limit,
        offset=offset,
        items=[MessageRead.model_validate(m) for m in messages],
    )


@router.post(
    "/{conversation_id}/takeover",
    response_model=ConversationRead,
    status_code=status.HTTP_200_OK,
    summary="Switch Conversation Between Human Control (HUMAN_HANDOFF) and Bot (BOT_ACTIVE)",
)
async def takeover_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationTakeoverRequest,
    current_user: CurrentUserDep,
    session: DBSessionDep,
    arq_pool: ArqPoolDep,
    event_publisher: EventPublisherDep,
) -> ConversationRead:
    """Pause or resume automated AI responses on a tenant conversation."""
    conv_repo = ConversationRepository(session)
    conversation = await conv_repo.get_conversation_by_id(
        tenant_id=current_user.tenant_id,
        conversation_id=conversation_id,
    )
    if conversation is None:
        raise ResourceNotFoundError("Conversation", str(conversation_id))

    updated_context = dict(conversation.context_state or {})
    updated_context["last_status_changed_by_user_id"] = str(current_user.id)
    updated_context["last_status_changed_at_utc"] = datetime.now(tz=timezone.utc).isoformat()
    if payload.reason:
        updated_context["handoff_reason"] = payload.reason

    await conv_repo.update_conversation_state(
        conversation=conversation,
        context_state=updated_context,
        status=payload.status,
    )
    await session.commit()
    await session.refresh(conversation)

    if payload.status == ConversationStatus.HUMAN_HANDOFF:
        res_repo = ReservationRepository(session)
        tenant = await res_repo.get_tenant(current_user.tenant_id)
        if tenant is not None:
            notif_email = tenant.settings.get("notification_email") or tenant.contact_email
            alert_payload = NotificationService.build_human_handoff_alert_payload(
                tenant_id=tenant.id,
                restaurant_name=tenant.name,
                notification_email=notif_email,
                conversation_id=conversation.id,
                channel_type=conversation.channel_type.value,
                external_user_id=conversation.external_user_id,
                external_user_name=conversation.external_user_name,
                reason=payload.reason or f"Takeover manual por {current_user.full_name}",
                urgency="medium",
            )
            if alert_payload is not None:
                await arq_pool.enqueue_job(
                    "dispatch_transactional_email",
                    alert_payload.model_dump(mode="json"),
                )

    conversation_dto = ConversationRead.model_validate(conversation)
    await event_publisher.publish_conversation_status_changed(
        tenant_id=current_user.tenant_id,
        conversation=conversation_dto.model_dump(mode="json"),
        reason=payload.reason,
    )
    return conversation_dto


@router.post(
    "/{conversation_id}/reply",
    response_model=MessageRead,
    status_code=status.HTTP_201_CREATED,
    summary="Send Manual Reply from Restaurant Staff to Customer via Meta Graph API",
)
async def send_manual_reply(
    conversation_id: uuid.UUID,
    payload: ConversationManualReplyRequest,
    current_user: CurrentUserDep,
    session: DBSessionDep,
    event_publisher: EventPublisherDep,
) -> MessageRead:
    """Dispatch a human agent message to WhatsApp/Instagram and persist as `MessageSenderType.HUMAN_AGENT`."""
    conv_repo = ConversationRepository(session)
    channel_repo = ChannelCredentialRepository(session)

    conversation = await conv_repo.get_conversation_by_id(
        tenant_id=current_user.tenant_id,
        conversation_id=conversation_id,
    )
    if conversation is None:
        raise ResourceNotFoundError("Conversation", str(conversation_id))

    status_changed_to_handoff = False
    if payload.keep_in_human_handoff and conversation.status != ConversationStatus.HUMAN_HANDOFF:
        await conv_repo.update_conversation_state(
            conversation=conversation,
            status=ConversationStatus.HUMAN_HANDOFF,
        )
        status_changed_to_handoff = True

    outbound_external_id: str | None = None
    delivery_status = MessageDeliveryStatus.SENT
    raw_outbound_payload: dict[str, Any] = {
        "sent_by_user_id": str(current_user.id),
        "sent_by_user_name": current_user.full_name,
    }

    credential = None
    if conversation.channel_credential_id is not None:
        credential = await channel_repo.get_by_id(
            tenant_id=current_user.tenant_id,
            credential_id=conversation.channel_credential_id,
        )

    effective_token = MetaGraphClient.resolve_effective_token(
        credential.access_token if credential is not None else None
    )
    if effective_token:
        if conversation.channel_type == ChannelType.WHATSAPP and credential is not None:
            sender_identifier = credential.phone_number_id or credential.external_account_id
        else:
            sender_identifier = (
                credential.external_account_id if credential is not None else "me"
            )
        meta_client = MetaGraphClient()
        dispatch_res = await meta_client.send_text_message(
            channel_type=conversation.channel_type,
            access_token=effective_token,
            sender_identifier=sender_identifier,
            recipient_id=conversation.external_user_id,
            text=payload.content,
        )
        outbound_external_id = dispatch_res.external_message_id
        raw_outbound_payload["meta_response"] = dispatch_res.raw_response

    now_utc = datetime.now(tz=timezone.utc)
    conversation.last_message_at = now_utc

    ext_id = outbound_external_id or f"human_agent_{uuid.uuid4()}"
    message = await conv_repo.create_message_idempotent(
        tenant_id=current_user.tenant_id,
        conversation_id=conversation.id,
        external_message_id=ext_id,
        channel_type=conversation.channel_type,
        sender_type=MessageSenderType.HUMAN_AGENT,
        message_type="text",
        content=payload.content,
        raw_payload=raw_outbound_payload,
        delivery_status=delivery_status,
        sent_at=now_utc,
    )
    if message is None:
        raise PlaymaticError(
            message="Duplicate outbound message identifier.",
            status_code=status.HTTP_409_CONFLICT,
            code="DUPLICATE_MESSAGE",
        )

    await session.commit()
    await session.refresh(conversation)

    message_dto = MessageRead.model_validate(message)
    conversation_dto = ConversationRead.model_validate(conversation)

    if status_changed_to_handoff:
        await event_publisher.publish_conversation_status_changed(
            tenant_id=current_user.tenant_id,
            conversation=conversation_dto.model_dump(mode="json"),
            reason=f"Respuesta manual enviada por {current_user.full_name}",
        )

    await event_publisher.publish_message_sent(
        tenant_id=current_user.tenant_id,
        message=message_dto.model_dump(mode="json"),
        conversation=conversation_dto.model_dump(mode="json"),
    )

    return message_dto
