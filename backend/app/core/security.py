import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Any, Literal
import uuid

import jwt
from pydantic import BaseModel, ConfigDict

from app.core.config import settings
from app.core.exceptions import AuthenticationError
from app.domain.enums import UserRole


class TokenPayload(BaseModel):
    """Validated JWT claims enforcing strict tenant_id and role binding."""

    model_config = ConfigDict(frozen=True)

    sub: uuid.UUID
    tenant_id: uuid.UUID
    role: UserRole
    token_type: Literal["access", "refresh"]
    exp: int
    iat: int


def compute_hmac_sha256(raw_body: bytes, secret: str) -> str:
    """Compute HMAC-SHA256 hex digest formatted as 'sha256=<digest>'."""
    digest = hmac.new(
        key=secret.encode("utf-8"),
        msg=raw_body,
        digestmod=hashlib.sha256,
    ).hexdigest()
    return f"sha256={digest}"


def verify_meta_signature(
    raw_body: bytes,
    signature_header: str | None,
    candidate_secrets: list[str],
) -> bool:
    """Verify Meta's X-Hub-Signature-256 header in constant time against candidate secrets."""
    if not signature_header or not signature_header.startswith("sha256="):
        return False

    clean_header = signature_header.strip()
    for secret in candidate_secrets:
        if not secret:
            continue
        expected_signature = compute_hmac_sha256(raw_body=raw_body, secret=secret)
        if hmac.compare_digest(clean_header, expected_signature):
            return True

    return False


def hash_password(plain_password: str) -> str:
    """Hash a user password using memory-hard scrypt (`n=16384, r=8, p=1`) with a 128-bit cryptographic salt."""
    salt = secrets.token_bytes(16)
    n, r, p = 16384, 8, 1
    derived = hashlib.scrypt(
        plain_password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=64,
    )
    salt_b64 = base64.b64encode(salt).decode("ascii")
    hash_b64 = base64.b64encode(derived).decode("ascii")
    return f"scrypt${n}${r}${p}${salt_b64}${hash_b64}"


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Verify a password against a stored scrypt hash in constant time."""
    try:
        parts = stored_hash.split("$")
        if len(parts) != 6 or parts[0] != "scrypt":
            return False
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = base64.b64decode(parts[4].encode("ascii"))
        expected = base64.b64decode(parts[5].encode("ascii"))
        derived = hashlib.scrypt(
            plain_password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
        )
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


def create_jwt_token(
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    role: UserRole,
    token_type: Literal["access", "refresh"],
    expires_delta: timedelta | None = None,
) -> str:
    """Issue a signed JWT embedding `sub` (user_id), `tenant_id`, `role`, and `token_type`."""
    now = datetime.now(tz=timezone.utc)
    if expires_delta is None:
        if token_type == "access":
            expires_delta = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
        else:
            expires_delta = timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    expire = now + expires_delta
    claims: dict[str, Any] = {
        "sub": str(user_id),
        "tenant_id": str(tenant_id),
        "role": role.value,
        "token_type": token_type,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_token_pair(
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    role: UserRole,
) -> tuple[str, str]:
    """Create both `(access_token, refresh_token)` for an authenticated tenant user."""
    access_token = create_jwt_token(
        user_id=user_id,
        tenant_id=tenant_id,
        role=role,
        token_type="access",
    )
    refresh_token = create_jwt_token(
        user_id=user_id,
        tenant_id=tenant_id,
        role=role,
        token_type="refresh",
    )
    return access_token, refresh_token


def decode_jwt_token(
    token: str,
    *,
    expected_type: Literal["access", "refresh"] = "access",
) -> TokenPayload:
    """Verify and decode a JWT token, enforcing token type and expiration."""
    try:
        decoded: dict[str, Any] = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        payload = TokenPayload.model_validate(decoded)
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError(
            message="Authentication token has expired.",
            code="TOKEN_EXPIRED",
        ) from exc
    except Exception as exc:
        raise AuthenticationError(
            message="Could not validate authentication token.",
            code="TOKEN_INVALID",
        ) from exc

    if payload.token_type != expected_type:
        raise AuthenticationError(
            message=f"Expected '{expected_type}' token, got '{payload.token_type}'.",
            code="TOKEN_TYPE_MISMATCH",
        )
    return payload
