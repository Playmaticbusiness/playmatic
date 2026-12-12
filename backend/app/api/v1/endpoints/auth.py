from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response, status
import structlog

from app.api.deps import CurrentUserDep, DBSessionDep, RateLimiterDep, require_roles
from app.core.config import settings
from app.core.exceptions import (
    AuthenticationError,
    PermissionDeniedError,
    PlaymaticError,
)
from app.core.security import (
    create_token_pair,
    decode_jwt_token,
    hash_password,
    verify_password,
)
from app.domain.enums import UserRole
from app.repositories.user_repository import UserRepository
from app.schemas.auth import (
    AuthenticatedUserDTO,
    LoginRequest,
    RefreshTokenRequest,
    TokenResponse,
    UserCreateRequest,
    UserRead,
)

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentication & Multi-Tenant RBAC"])


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    """Attach HttpOnly Secure SameSite=Lax JWT cookies alongside the JSON token response."""
    secure_cookie = settings.ENVIRONMENT == "production"
    response.set_cookie(
        key="playmatic_access_token",
        value=access_token,
        httponly=True,
        secure=secure_cookie,
        samesite="lax",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )
    response.set_cookie(
        key="playmatic_refresh_token",
        value=refresh_token,
        httponly=True,
        secure=secure_cookie,
        samesite="lax",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/api/v1/auth",
    )


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Authenticate Restaurant User and Issue Multi-Tenant JWT Pair",
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: DBSessionDep,
    rate_limiter: RateLimiterDep,
) -> TokenResponse:
    """Validate email/password credentials with IP rate limiting and return `access_token` + `refresh_token`."""
    client_ip = (
        request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        or (request.client.host if request.client else "unknown")
    )
    await rate_limiter.enforce_login_ip_limit(client_ip)

    user_repo = UserRepository(session)
    user = await user_repo.get_by_email_for_login(
        email=payload.email,
        tenant_slug=payload.tenant_slug,
    )
    if user is None or not verify_password(payload.password, user.hashed_password):
        logger.warning("auth_login_failed", email=payload.email)
        raise AuthenticationError(
            message="Email o contraseña incorrectos.",
            code="INVALID_CREDENTIALS",
        )

    access_token, refresh_token = create_token_pair(
        user_id=user.id,
        tenant_id=user.tenant_id,
        role=user.role,
    )
    _set_auth_cookies(response, access_token, refresh_token)

    user_dto = AuthenticatedUserDTO(
        id=user.id,
        tenant_id=user.tenant_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
    )
    logger.info(
        "auth_login_succeeded",
        user_id=str(user.id),
        tenant_id=str(user.tenant_id),
        role=user.role.value,
    )
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=user_dto,
    )


@router.post(
    "/refresh",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Exchange Refresh Token for a New Multi-Tenant JWT Pair",
)
async def refresh_tokens(
    response: Response,
    session: DBSessionDep,
    payload: RefreshTokenRequest | None = None,
    refresh_cookie: Annotated[str | None, Cookie(alias="playmatic_refresh_token")] = None,
) -> TokenResponse:
    """Validate refresh token from JSON body or HttpOnly cookie and issue fresh tokens."""
    raw_refresh = (payload.refresh_token if payload else None) or refresh_cookie
    if not raw_refresh:
        raise AuthenticationError(
            message="Missing refresh_token in body or cookie.",
            code="REFRESH_TOKEN_MISSING",
        )

    decoded = decode_jwt_token(raw_refresh, expected_type="refresh")
    user_repo = UserRepository(session)
    user = await user_repo.get_active_by_id_and_tenant(
        user_id=decoded.sub,
        tenant_id=decoded.tenant_id,
    )
    if user is None:
        raise AuthenticationError(
            message="User account or tenant is inactive.",
            code="USER_INACTIVE_OR_NOT_FOUND",
        )

    access_token, new_refresh_token = create_token_pair(
        user_id=user.id,
        tenant_id=user.tenant_id,
        role=user.role,
    )
    _set_auth_cookies(response, access_token, new_refresh_token)

    return TokenResponse(
        access_token=access_token,
        refresh_token=new_refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=AuthenticatedUserDTO(
            id=user.id,
            tenant_id=user.tenant_id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            is_active=user.is_active,
        ),
    )


@router.get(
    "/me",
    response_model=AuthenticatedUserDTO,
    status_code=status.HTTP_200_OK,
    summary="Get Current Authenticated Tenant User Profile",
)
async def get_me(current_user: CurrentUserDep) -> AuthenticatedUserDTO:
    """Return the currently authenticated user profile and tenant context."""
    return current_user


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Clear Authentication Cookies and End Dashboard Session",
)
async def logout(response: Response) -> Response:
    """Clear HttpOnly access and refresh cookies."""
    response.delete_cookie(key="playmatic_access_token", path="/")
    response.delete_cookie(key="playmatic_refresh_token", path="/api/v1/auth")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response



@router.post(
    "/users",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a Team Member User Within the Authenticated Tenant (OWNER/MANAGER only)",
)
async def create_tenant_user(
    payload: UserCreateRequest,
    session: DBSessionDep,
    current_user: Annotated[
        AuthenticatedUserDTO,
        Depends(require_roles([UserRole.OWNER, UserRole.MANAGER])),
    ],
) -> UserRead:
    """Allow an OWNER or MANAGER to provision a new user bound strictly to `current_user.tenant_id`."""
    if current_user.role == UserRole.MANAGER and payload.role == UserRole.OWNER:
        raise PermissionDeniedError(
            message="Managers cannot create users with OWNER role.",
        )

    user_repo = UserRepository(session)
    existing = await user_repo.get_by_tenant_and_email(
        tenant_id=current_user.tenant_id,
        email=payload.email,
    )
    if existing is not None:
        raise PlaymaticError(
            message=f"User with email '{payload.email}' already exists in this tenant.",
            status_code=status.HTTP_409_CONFLICT,
            code="USER_EMAIL_ALREADY_EXISTS",
        )

    created = await user_repo.create_user(
        tenant_id=current_user.tenant_id,
        email=payload.email,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name,
        role=payload.role,
    )
    await session.commit()
    return UserRead.model_validate(created)
