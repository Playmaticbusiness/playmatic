from functools import lru_cache
from typing import Literal

from arq.connections import RedisSettings
from pydantic import Field, PostgresDsn, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings validated via Pydantic v2."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    APP_NAME: str = "Playmatic Core API"
    ENVIRONMENT: Literal["development", "staging", "production"] = "development"
    DEBUG: bool = False
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    API_V1_PREFIX: str = "/api/v1"

    # PostgreSQL Configuration
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "playmatic"
    POSTGRES_PASSWORD: str = "playmatic_secret"
    POSTGRES_DB: str = "playmatic_db"
    DB_POOL_SIZE: int = Field(default=20, ge=5, le=100)
    DB_MAX_OVERFLOW: int = Field(default=10, ge=0, le=50)

    # Redis Configuration
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str | None = "playmatic_redis_secret"
    REDIS_DB: int = 0
    WEBHOOK_DEDUP_TTL_SECONDS: int = Field(default=86400, ge=60)
    TENANT_SECRET_CACHE_TTL_SECONDS: int = Field(default=300, ge=30)

    # Meta Graph API Hybrid Configuration
    META_GRAPH_API_VERSION: str = "v21.0"
    META_APP_ID: str = "1412249054133616"
    META_INSTAGRAM_APP_ID: str = "1381584746822382"
    META_INSTAGRAM_APP_SECRET: str = "678baf4d73b238f97709387480b785d6"
    META_MASTER_VERIFY_TOKEN: str = "playmatic_master_verify_token_change_me"
    META_MASTER_APP_SECRET: str = "playmatic_master_app_secret_change_me"
    META_PAGE_ID: str = "1398996086634668"
    META_PAGE_ACCESS_TOKEN: str = ""

    # LLM & Agent Orchestration (Google GenAI Interactions API)
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_MAX_OUTPUT_TOKENS: int = Field(default=180, ge=50, le=2048)
    GEMINI_FALLBACK_MODELS: list[str] = Field(
        default=[
            "gemini-3.5-flash-lite",
            "gemini-2.5-flash-lite",
            "gemini-3.5-flash",
            "gemini-2.5-flash",
        ]
    )
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"
    EMBEDDING_DIMENSIONS: int = 768
    DEFAULT_RESERVATION_DURATION_MINUTES: int = Field(default=90, ge=30, le=360)
    RESERVATION_TURNOVER_BUFFER_MINUTES: int = Field(default=15, ge=0, le=120)

    # Distributed Rate Limiting (Redis Sliding Window)
    RATE_LIMIT_LOGIN_MAX_REQUESTS: int = Field(default=5, ge=1, le=100)
    RATE_LIMIT_LOGIN_WINDOW_SECONDS: int = Field(default=60, ge=10, le=3600)
    RATE_LIMIT_WEBHOOK_SENDER_MAX_MESSAGES: int = Field(default=15, ge=1, le=500)
    RATE_LIMIT_WEBHOOK_SENDER_WINDOW_SECONDS: int = Field(default=60, ge=10, le=3600)

    # Brevo Transactional Notifications (API v3 + SMTP fallback)
    BREVO_API_KEY: str = ""
    BREVO_API_URL: str = "https://api.brevo.com/v3/smtp/email"
    BREVO_SENDER_EMAIL: str = "no-reply@playmatic.es"
    BREVO_SENDER_NAME: str = "Playmatic Reservas"
    DASHBOARD_BASE_URL: str = "https://app.playmatic.es"

    # Security & JWT RBAC
    SECRET_KEY: str = "change_this_to_a_64_char_random_hex_string_in_production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=60, ge=5, le=1440)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=14, ge=1, le=90)
    CORS_ORIGINS: list[str] = Field(
        default=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "https://playmatic.es",
            "https://www.playmatic.es",
            "https://app.playmatic.es",
        ]
    )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def sqlalchemy_database_uri(self) -> str:
        """Build asyncpg SQLAlchemy connection URI."""
        dsn = PostgresDsn.build(
            scheme="postgresql+asyncpg",
            username=self.POSTGRES_USER,
            password=self.POSTGRES_PASSWORD,
            host=self.POSTGRES_HOST,
            port=self.POSTGRES_PORT,
            path=self.POSTGRES_DB,
        )
        return str(dsn)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def redis_settings(self) -> RedisSettings:
        """Build ARQ RedisSettings object."""
        return RedisSettings(
            host=self.REDIS_HOST,
            port=self.REDIS_PORT,
            password=self.REDIS_PASSWORD or None,
            database=self.REDIS_DB,
        )


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()


settings = get_settings()
