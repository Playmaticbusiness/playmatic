from arq import ArqRedis, create_pool
from redis.asyncio import Redis

from app.core.config import settings

_redis_client: Redis | None = None
_arq_pool: ArqRedis | None = None


async def init_redis_pools() -> tuple[Redis, ArqRedis]:
    """Initialize global async Redis client and ARQ connection pool."""
    global _redis_client, _arq_pool
    if _redis_client is None:
        _redis_client = Redis(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            password=settings.REDIS_PASSWORD or None,
            db=settings.REDIS_DB,
            decode_responses=True,
            socket_connect_timeout=3.0,
            socket_timeout=3.0,
            health_check_interval=30,
        )
    if _arq_pool is None:
        _arq_pool = await create_pool(settings.redis_settings)
    return _redis_client, _arq_pool


async def close_redis_pools() -> None:
    """Gracefully close Redis and ARQ connection pools."""
    global _redis_client, _arq_pool
    if _arq_pool is not None:
        await _arq_pool.aclose()
        _arq_pool = None
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None


def get_redis_client() -> Redis:
    """Return active async Redis client."""
    if _redis_client is None:
        raise RuntimeError("Redis client is not initialized. Ensure lifespan startup ran.")
    return _redis_client


def get_arq_pool() -> ArqRedis:
    """Return active ARQ Redis pool for enqueueing jobs."""
    if _arq_pool is None:
        raise RuntimeError("ARQ pool is not initialized. Ensure lifespan startup ran.")
    return _arq_pool
