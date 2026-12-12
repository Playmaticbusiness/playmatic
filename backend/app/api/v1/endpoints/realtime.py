import asyncio
from collections.abc import AsyncGenerator
from datetime import datetime, timezone
import json
from typing import Annotated
import uuid

from fastapi import (
    APIRouter,
    Cookie,
    Depends,
    Query,
    Request,
    Security,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
import structlog

from app.api.deps import RedisClientDep
from app.core.exceptions import AuthenticationError
from app.core.security import decode_jwt_token
from app.db.session import AsyncSessionLocal
from app.repositories.user_repository import UserRepository
from app.schemas.auth import AuthenticatedUserDTO
from app.services.event_publisher import get_tenant_events_channel

logger = structlog.get_logger(__name__)

router = APIRouter(
    prefix="/realtime",
    tags=["Real-Time Events (SSE & WebSocket)"],
)

bearer_scheme = HTTPBearer(auto_error=False)

SSE_HEARTBEAT_INTERVAL_SECONDS = 15.0
REDIS_POLL_TIMEOUT_SECONDS = 1.0


async def authenticate_realtime_client(
    token_query: Annotated[
        str | None,
        Query(
            alias="token",
            description="JWT access token passed via query string for EventSource handshake.",
        ),
    ] = None,
    bearer_creds: Annotated[
        HTTPAuthorizationCredentials | None,
        Security(bearer_scheme),
    ] = None,
    access_token_cookie: Annotated[
        str | None,
        Cookie(alias="playmatic_access_token"),
    ] = None,
) -> AuthenticatedUserDTO:
    """Authenticate an SSE or WebSocket client using query param, Bearer header, or HttpOnly cookie.

    Uses a short-lived `AsyncSessionLocal` context so the PostgreSQL connection is
    immediately returned to the pool before starting the long-lived SSE stream.
    """
    raw_token: str | None = None
    if token_query and token_query.strip():
        raw_token = token_query.strip()
    elif bearer_creds is not None and bearer_creds.credentials:
        raw_token = bearer_creds.credentials
    elif access_token_cookie:
        raw_token = access_token_cookie

    if not raw_token:
        raise AuthenticationError(
            message="Missing JWT token for real-time stream (provide ?token=, Bearer header, or HttpOnly cookie).",
            code="TOKEN_MISSING",
        )

    token_payload = decode_jwt_token(raw_token, expected_type="access")

    async with AsyncSessionLocal() as session:
        user_repo = UserRepository(session)
        user = await user_repo.get_active_by_id_and_tenant(
            user_id=token_payload.sub,
            tenant_id=token_payload.tenant_id,
        )
        if user is None:
            raise AuthenticationError(
                message="User account or tenant is inactive or no longer exists.",
                code="USER_INACTIVE_OR_NOT_FOUND",
            )

        return AuthenticatedUserDTO(
            id=user.id,
            tenant_id=user.tenant_id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            is_active=user.is_active,
        )


RealtimeUserDep = Annotated[AuthenticatedUserDTO, Depends(authenticate_realtime_client)]


def format_sse_frame(
    *,
    data: str,
    event: str | None = None,
    event_id: str | None = None,
    retry_ms: int | None = None,
) -> str:
    """Format a compliant W3C Server-Sent Events frame."""
    lines: list[str] = []
    if event_id:
        lines.append(f"id: {event_id}")
    if event:
        lines.append(f"event: {event}")
    if retry_ms is not None:
        lines.append(f"retry: {retry_ms}")
    for line in data.splitlines() or [""]:
        lines.append(f"data: {line}")
    return "\n".join(lines) + "\n\n"


async def _tenant_sse_generator(
    *,
    request: Request,
    redis_client: Redis,
    user: AuthenticatedUserDTO,
    heartbeat_interval: float = SSE_HEARTBEAT_INTERVAL_SECONDS,
) -> AsyncGenerator[str, None]:
    """Subscribe to `tenant:{tenant_id}:events` on Redis Pub/Sub and yield SSE frames with heartbeats."""
    channel = get_tenant_events_channel(user.tenant_id)
    pubsub = redis_client.pubsub()
    log = logger.bind(
        user_id=str(user.id),
        tenant_id=str(user.tenant_id),
        channel=channel,
    )

    try:
        await pubsub.subscribe(channel)
        log.info("realtime_sse_client_subscribed")

        # Initial handshake frame with reconnection hint (3000ms)
        connected_payload = json.dumps(
            {
                "status": "CONNECTED",
                "tenant_id": str(user.tenant_id),
                "user_id": str(user.id),
                "channel": channel,
                "timestamp": datetime.now(tz=timezone.utc).isoformat(),
            }
        )
        yield format_sse_frame(
            data=connected_payload,
            event="connected",
            event_id=str(uuid.uuid4()),
            retry_ms=3000,
        )

        last_heartbeat = asyncio.get_running_loop().time()

        while True:
            if await request.is_disconnected():
                log.info("realtime_sse_client_disconnected")
                break

            message = await pubsub.get_message(
                ignore_subscribe_messages=True,
                timeout=REDIS_POLL_TIMEOUT_SECONDS,
            )

            now_monotonic = asyncio.get_running_loop().time()

            if message is not None and message.get("type") == "message":
                raw_data = message.get("data")
                payload_str = (
                    raw_data.decode("utf-8")
                    if isinstance(raw_data, bytes)
                    else str(raw_data)
                )

                event_name = "message"
                event_id: str | None = None
                try:
                    parsed = json.loads(payload_str)
                    if isinstance(parsed, dict):
                        event_name = str(parsed.get("event_type") or "message")
                        if parsed.get("event_id"):
                            event_id = str(parsed["event_id"])
                except ValueError:
                    pass

                yield format_sse_frame(
                    data=payload_str,
                    event=event_name,
                    event_id=event_id,
                )
                last_heartbeat = now_monotonic

            elif (now_monotonic - last_heartbeat) >= heartbeat_interval:
                heartbeat_payload = json.dumps(
                    {"ts": datetime.now(tz=timezone.utc).isoformat()}
                )
                yield f": keep-alive\n{format_sse_frame(data=heartbeat_payload, event='ping')}"
                last_heartbeat = now_monotonic

    except asyncio.CancelledError:
        log.info("realtime_sse_stream_cancelled")
        raise
    except Exception as exc:
        log.error("realtime_sse_stream_error", error=str(exc))
    finally:
        try:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()
        except Exception as cleanup_exc:
            log.debug("realtime_sse_pubsub_cleanup_warning", error=str(cleanup_exc))
        log.info("realtime_sse_listener_released")


@router.get(
    "/stream",
    summary="Tenant-Isolated Server-Sent Events (SSE) Stream Backed by Redis Pub/Sub",
    response_class=StreamingResponse,
)
async def stream_tenant_events(
    request: Request,
    current_user: RealtimeUserDep,
    redis_client: RedisClientDep,
) -> StreamingResponse:
    """Open a real-time Server-Sent Events (`text/event-stream`) connection scoped strictly to `current_user.tenant_id`."""
    generator = _tenant_sse_generator(
        request=request,
        redis_client=redis_client,
        user=current_user,
    )
    headers = {
        "Cache-Control": "no-cache, no-transform",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers=headers,
    )


@router.websocket("/ws")
async def websocket_tenant_events(
    websocket: WebSocket,
    redis_client: RedisClientDep,
    token: str | None = Query(default=None),
) -> None:
    """WebSocket alternative endpoint for real-time tenant events (`tenant:{tenant_id}:events`)."""
    cookie_token = websocket.cookies.get("playmatic_access_token")
    raw_token = (token or cookie_token or "").strip()
    if not raw_token:
        await websocket.close(code=4401, reason="Missing authentication token")
        return

    try:
        token_payload = decode_jwt_token(raw_token, expected_type="access")
        async with AsyncSessionLocal() as session:
            user_repo = UserRepository(session)
            user = await user_repo.get_active_by_id_and_tenant(
                user_id=token_payload.sub,
                tenant_id=token_payload.tenant_id,
            )
            if user is None:
                await websocket.close(code=4403, reason="Inactive user or tenant")
                return
            tenant_id = user.tenant_id
            user_id = user.id
    except AuthenticationError:
        await websocket.close(code=4401, reason="Invalid or expired token")
        return

    await websocket.accept()
    channel = get_tenant_events_channel(tenant_id)
    pubsub = redis_client.pubsub()
    log = logger.bind(
        user_id=str(user_id),
        tenant_id=str(tenant_id),
        channel=channel,
    )

    try:
        await pubsub.subscribe(channel)
        await websocket.send_json(
            {
                "event_type": "CONNECTED",
                "tenant_id": str(tenant_id),
                "channel": channel,
                "timestamp": datetime.now(tz=timezone.utc).isoformat(),
            }
        )
        last_ping = asyncio.get_running_loop().time()

        while True:
            message = await pubsub.get_message(
                ignore_subscribe_messages=True,
                timeout=REDIS_POLL_TIMEOUT_SECONDS,
            )
            now_monotonic = asyncio.get_running_loop().time()

            if message is not None and message.get("type") == "message":
                raw_data = message.get("data")
                payload_str = (
                    raw_data.decode("utf-8")
                    if isinstance(raw_data, bytes)
                    else str(raw_data)
                )
                await websocket.send_text(payload_str)
                last_ping = now_monotonic
            elif (now_monotonic - last_ping) >= SSE_HEARTBEAT_INTERVAL_SECONDS:
                await websocket.send_json(
                    {
                        "event_type": "PING",
                        "timestamp": datetime.now(tz=timezone.utc).isoformat(),
                    }
                )
                last_ping = now_monotonic

    except WebSocketDisconnect:
        log.info("realtime_ws_client_disconnected")
    except Exception as exc:
        log.warning("realtime_ws_stream_error", error=str(exc))
    finally:
        try:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()
        except Exception:
            pass
