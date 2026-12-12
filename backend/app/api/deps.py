from collections.abc import Callable, Coroutine, Sequence
from typing import Annotated, Any

from arq import ArqRedis
from fastapi import Cookie, Depends, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthenticationError, PermissionDeniedError
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.redis import get_arq_pool, get_redis_client
from app.core.security import decode_jwt_token
from app.db.session import get_db_session
from app.domain.enums import UserRole
from app.repositories.user_repository import UserRepository
from app.schemas.auth import AuthenticatedUserDTO
from app.services.event_publisher import EventPublisher
from app.services.webhook_service import MetaWebhookService

DBSessionDep = Annotated[AsyncSession, Depends(get_db_session)]
RedisClientDep = Annotated[Redis, Depends(get_redis_client)]
ArqPoolDep = Annotated[ArqRedis, Depends(get_arq_pool)]

bearer_scheme = HTTPBearer(auto_error=False)


def get_event_publisher(redis_client: RedisClientDep) -> EventPublisher:
    """Provide Redis-backed EventPublisher for real-time tenant broadcasts."""
    return EventPublisher(redis_client=redis_client)


EventPublisherDep = Annotated[EventPublisher, Depends(get_event_publisher)]


def get_meta_webhook_service(
    session: DBSessionDep,
    redis_client: RedisClientDep,
    arq_pool: ArqPoolDep,
) -> MetaWebhookService:
    """Provide initialized MetaWebhookService with DB session, Redis cache, and ARQ pool."""
    return MetaWebhookService(
        session=session,
        redis_client=redis_client,
        arq_pool=arq_pool,
    )


MetaWebhookServiceDep = Annotated[MetaWebhookService, Depends(get_meta_webhook_service)]


def get_rate_limiter(redis_client: RedisClientDep) -> SlidingWindowRateLimiter:
    """Provide Redis SlidingWindowRateLimiter."""
    return SlidingWindowRateLimiter(redis_client)


RateLimiterDep = Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)]



async def get_current_user(
    session: DBSessionDep,
    bearer_creds: Annotated[HTTPAuthorizationCredentials | None, Security(bearer_scheme)] = None,
    access_token_cookie: Annotated[str | None, Cookie(alias="playmatic_access_token")] = None,
) -> AuthenticatedUserDTO:
    """Validate Bearer JWT (or HttpOnly cookie) and return the active tenant-isolated User DTO."""
    raw_token: str | None = None
    if bearer_creds is not None and bearer_creds.credentials:
        raw_token = bearer_creds.credentials
    elif access_token_cookie:
        raw_token = access_token_cookie

    if not raw_token:
        raise AuthenticationError(
            message="Missing Authorization Bearer token or access cookie.",
            code="TOKEN_MISSING",
        )

    token_payload = decode_jwt_token(raw_token, expected_type="access")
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


CurrentUserDep = Annotated[AuthenticatedUserDTO, Depends(get_current_user)]


def require_roles(
    allowed_roles: Sequence[UserRole],
) -> Callable[[CurrentUserDep], Coroutine[Any, Any, AuthenticatedUserDTO]]:
    """Dependency factory enforcing RBAC role membership within the user's authenticated Tenant."""
    allowed_set = set(allowed_roles)

    async def _role_checker(current_user: CurrentUserDep) -> AuthenticatedUserDTO:
        if current_user.role not in allowed_set:
            raise PermissionDeniedError(
                message=(
                    f"Role '{current_user.role.value}' is not authorized. "
                    f"Required one of: {[r.value for r in allowed_roles]}."
                ),
            )
        return current_user

    return _role_checker
