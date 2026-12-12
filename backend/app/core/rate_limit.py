import time
import uuid

from pydantic import BaseModel, ConfigDict
from redis.asyncio import Redis
import structlog

from app.core.config import settings
from app.core.exceptions import RateLimitExceededError

logger = structlog.get_logger(__name__)

# Atomic Lua script for Redis ZSET Sliding Window rate limiting:
# KEYS[1]: rate limit sorted set key
# ARGV[1]: now_ms (current epoch milliseconds)
# ARGV[2]: window_ms (sliding window size in milliseconds)
# ARGV[3]: max_requests (maximum allowed events within window)
# ARGV[4]: unique member ID for this event
# Returns: {allowed (1 or 0), current_count}
SLIDING_WINDOW_LUA_SCRIPT = """
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local max_requests = tonumber(ARGV[3])
local member = ARGV[4]

local window_start = now_ms - window_ms
redis.call('ZREMRANGEBYSCORE', key, '-inf', window_start)
local current_count = redis.call('ZCARD', key)

if current_count >= max_requests then
    return {0, current_count}
end

redis.call('ZADD', key, now_ms, member)
redis.call('PEXPIRE', key, window_ms)
return {1, current_count + 1}
"""


class RateLimitDecision(BaseModel):
    """Result of evaluating a Sliding Window rate limit check."""

    model_config = ConfigDict(frozen=True)

    allowed: bool
    current_count: int
    limit: int
    window_seconds: int
    retry_after_seconds: int


class SlidingWindowRateLimiter:
    """Distributed Sliding Window rate limiter backed by Redis Sorted Sets (`ZSET`)."""

    def __init__(self, redis_client: Redis) -> None:
        self._redis = redis_client

    async def check_rate_limit(
        self,
        *,
        namespace: str,
        identifier: str,
        max_requests: int,
        window_seconds: int,
    ) -> RateLimitDecision:
        """Atomically evaluate and record a request in the sliding window `[now - window, now]`."""
        key = f"playmatic:ratelimit:{namespace}:{identifier}"
        now_ms = int(time.time() * 1000)
        window_ms = window_seconds * 1000
        member = f"{now_ms}:{uuid.uuid4().hex[:8]}"

        eval_fn = getattr(self._redis, "eval", None)
        if callable(eval_fn):
            raw_res = await eval_fn(
                SLIDING_WINDOW_LUA_SCRIPT,
                1,
                key,
                str(now_ms),
                str(window_ms),
                str(max_requests),
                member,
            )
            allowed = bool(int(raw_res[0]) == 1)
            count = int(raw_res[1])
        else:
            # Fallback for lightweight test stubs that do not implement Lua `eval`
            allowed, count = await self._fallback_check(
                key=key,
                now_ms=now_ms,
                window_ms=window_ms,
                max_requests=max_requests,
                member=member,
            )

        return RateLimitDecision(
            allowed=allowed,
            current_count=count,
            limit=max_requests,
            window_seconds=window_seconds,
            retry_after_seconds=window_seconds if not allowed else 0,
        )

    async def enforce_login_ip_limit(self, client_ip: str) -> RateLimitDecision:
        """Enforce brute-force rate limit on `/api/v1/auth/login` by client IP."""
        decision = await self.check_rate_limit(
            namespace="auth_login_ip",
            identifier=client_ip or "unknown",
            max_requests=settings.RATE_LIMIT_LOGIN_MAX_REQUESTS,
            window_seconds=settings.RATE_LIMIT_LOGIN_WINDOW_SECONDS,
        )
        if not decision.allowed:
            logger.warning(
                "rate_limit_login_ip_exceeded",
                client_ip=client_ip,
                current_count=decision.current_count,
                limit=decision.limit,
            )
            raise RateLimitExceededError(
                message=(
                    f"Demasiados intentos de inicio de sesión desde esta IP. "
                    f"Inténtalo de nuevo en {decision.retry_after_seconds} segundos."
                ),
                retry_after_seconds=decision.retry_after_seconds,
            )
        return decision

    async def check_webhook_sender_allowance(
        self,
        *,
        channel_type: str,
        external_user_id: str,
    ) -> RateLimitDecision:
        """Check whether an external sender (`wa_id` / `IGSID`) is within the per-minute message quota."""
        decision = await self.check_rate_limit(
            namespace=f"webhook_sender:{channel_type}",
            identifier=external_user_id,
            max_requests=settings.RATE_LIMIT_WEBHOOK_SENDER_MAX_MESSAGES,
            window_seconds=settings.RATE_LIMIT_WEBHOOK_SENDER_WINDOW_SECONDS,
        )
        if not decision.allowed:
            logger.warning(
                "rate_limit_webhook_sender_throttled",
                channel_type=channel_type,
                external_user_id=external_user_id,
                current_count=decision.current_count,
                limit=decision.limit,
            )
        return decision

    async def _fallback_check(
        self,
        *,
        key: str,
        now_ms: int,
        window_ms: int,
        max_requests: int,
        member: str,
    ) -> tuple[bool, int]:
        """Fallback sliding window implementation for in-memory test Redis doubles."""
        zsets: dict[str, list[tuple[int, str]]] = getattr(self._redis, "_zsets", {})
        if not hasattr(self._redis, "_zsets"):
            setattr(self._redis, "_zsets", zsets)

        window_start = now_ms - window_ms
        entries = [
            (ts, m) for ts, m in zsets.get(key, []) if ts > window_start
        ]
        if len(entries) >= max_requests:
            zsets[key] = entries
            return False, len(entries)

        entries.append((now_ms, member))
        zsets[key] = entries
        return True, len(entries)
