from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import structlog

from app.api.v1.endpoints import health as health_endpoints
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import PlaymaticError
from app.core.logging import setup_logging
from app.core.redis import close_redis_pools, init_redis_pools
from app.db.session import engine

setup_logging()
logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage startup and graceful teardown of database and Redis/ARQ pools."""
    logger.info("playmatic_api_starting", environment=settings.ENVIRONMENT)
    await init_redis_pools()
    try:
        yield
    finally:
        logger.info("playmatic_api_shutting_down")
        await close_redis_pools()
        await engine.dispose()


def create_application() -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    app = FastAPI(
        title=settings.APP_NAME,
        version="0.4.0",
        docs_url="/docs" if settings.ENVIRONMENT != "production" else None,
        redoc_url="/redoc" if settings.ENVIRONMENT != "production" else None,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(PlaymaticError)
    async def playmatic_exception_handler(
        request: Request,
        exc: PlaymaticError,
    ) -> JSONResponse:
        headers: dict[str, str] = {}
        if exc.status_code == 429 and "retry_after_seconds" in exc.details:
            headers["Retry-After"] = str(exc.details["retry_after_seconds"])
        return JSONResponse(
            status_code=exc.status_code,
            headers=headers,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
        )

    # Mount root `/health`, `/health/live`, `/health/ready` as well as `/api/v1/...`
    app.include_router(health_endpoints.router)
    app.include_router(api_router, prefix=settings.API_V1_PREFIX)
    return app


app = create_application()
