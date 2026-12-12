from typing import Any


class PlaymaticError(Exception):
    """Base domain and infrastructure exception for Playmatic."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 500,
        code: str = "INTERNAL_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details or {}


class WebhookSignatureError(PlaymaticError):
    """Raised when X-Hub-Signature-256 verification fails."""

    def __init__(self, message: str = "Invalid or missing X-Hub-Signature-256 header.") -> None:
        super().__init__(
            message=message,
            status_code=401,
            code="WEBHOOK_SIGNATURE_INVALID",
        )


class WebhookVerificationError(PlaymaticError):
    """Raised when Meta webhook subscription verification (GET) fails."""

    def __init__(self, message: str = "Webhook verification token mismatch.") -> None:
        super().__init__(
            message=message,
            status_code=403,
            code="WEBHOOK_VERIFY_TOKEN_MISMATCH",
        )


class TenantNotFoundError(PlaymaticError):
    """Raised when a tenant or channel credential cannot be resolved."""

    def __init__(self, identifier: str) -> None:
        super().__init__(
            message=f"No active tenant or channel found for identifier '{identifier}'.",
            status_code=404,
            code="TENANT_NOT_FOUND",
            details={"identifier": identifier},
        )


class ReservationConflictError(PlaymaticError):
    """Raised when a requested reservation slot or table is unavailable or outside operating hours."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "RESERVATION_UNAVAILABLE",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=409,
            code=code,
            details=details,
        )


class AuthenticationError(PlaymaticError):
    """Raised when JWT authentication or login credentials are invalid."""

    def __init__(
        self,
        message: str = "Invalid authentication credentials.",
        *,
        code: str = "AUTHENTICATION_FAILED",
    ) -> None:
        super().__init__(
            message=message,
            status_code=401,
            code=code,
        )


class PermissionDeniedError(PlaymaticError):
    """Raised when an authenticated user lacks the required RBAC role or tenant ownership."""

    def __init__(
        self,
        message: str = "Insufficient permissions to perform this action.",
        *,
        code: str = "FORBIDDEN",
    ) -> None:
        super().__init__(
            message=message,
            status_code=403,
            code=code,
        )


class ResourceNotFoundError(PlaymaticError):
    """Raised when a tenant-scoped resource (reservation, conversation, table) does not exist."""

    def __init__(
        self,
        resource_name: str,
        identifier: str,
    ) -> None:
        super().__init__(
            message=f"{resource_name} '{identifier}' not found.",
            status_code=404,
            code=f"{resource_name.upper()}_NOT_FOUND",
            details={"identifier": identifier},
        )


class RateLimitExceededError(PlaymaticError):
    """Raised when a client IP or external user exceeds the Redis Sliding Window rate limit."""

    def __init__(
        self,
        message: str = "Rate limit exceeded. Please try again later.",
        *,
        retry_after_seconds: int = 60,
    ) -> None:
        super().__init__(
            message=message,
            status_code=429,
            code="RATE_LIMIT_EXCEEDED",
            details={"retry_after_seconds": retry_after_seconds},
        )



