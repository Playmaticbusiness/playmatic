import time
from typing import Any

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
import structlog

from app.core.redis import get_redis_client
from app.db.session import AsyncSessionLocal

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/health", tags=["Infrastructure & Health Probes"])


@router.get(
    "/live",
    status_code=status.HTTP_200_OK,
    summary="Liveness Probe (Uvicorn Process Alive)",
)
async def liveness_probe() -> dict[str, Any]:
    """Fast liveness probe confirming the ASGI worker loop is responsive."""
    return {
        "status": "alive",
        "timestamp": int(time.time()),
    }


@router.get(
    "/ready",
    summary="Readiness Probe (PostgreSQL SELECT 1 & Redis PING)",
)
async def readiness_probe() -> JSONResponse:
    """Deep readiness probe checking active PostgreSQL and Redis connectivity."""
    db_ok = False
    redis_ok = False
    db_error: str | None = None
    redis_error: str | None = None

    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
            db_ok = True
    except Exception as exc:
        db_error = str(exc)
        logger.error("readiness_probe_db_failed", error=db_error)

    try:
        redis_client = get_redis_client()
        redis_ok = bool(await redis_client.ping())
    except Exception as exc:
        redis_error = str(exc)
        logger.error("readiness_probe_redis_failed", error=redis_error)

    overall_ready = db_ok and redis_ok
    http_status = (
        status.HTTP_200_OK
        if overall_ready
        else status.HTTP_503_SERVICE_UNAVAILABLE
    )
    components: dict[str, Any] = {
        "database": {"status": "up" if db_ok else "down"},
        "redis": {"status": "up" if redis_ok else "down"},
    }
    if db_error:
        components["database"]["error"] = db_error
    if redis_error:
        components["redis"]["error"] = redis_error

    return JSONResponse(
        status_code=http_status,
        content={
            "status": "ready" if overall_ready else "degraded",
            "components": components,
        },
    )


@router.get(
    "",
    include_in_schema=False,
)
async def legacy_healthcheck() -> JSONResponse:
    """Backward-compatible `/health` alias delegating to `/health/ready`."""
    return await readiness_probe()
