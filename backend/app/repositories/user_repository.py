import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import UserRole
from app.domain.models.tenant import Tenant
from app.domain.models.user import User


class UserRepository:
    """Data access layer for multi-tenant User authentication and management."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_active_by_id_and_tenant(
        self,
        *,
        user_id: uuid.UUID,
        tenant_id: uuid.UUID,
    ) -> User | None:
        """Fetch an active User strictly isolated by `(id, tenant_id)` and active Tenant."""
        stmt = (
            select(User)
            .join(Tenant, Tenant.id == User.tenant_id)
            .where(
                User.id == user_id,
                User.tenant_id == tenant_id,
                User.is_active.is_(True),
                Tenant.is_active.is_(True),
            )
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_email_for_login(
        self,
        *,
        email: str,
        tenant_slug: str | None = None,
    ) -> User | None:
        """Find an active User by normalized email (and optional `tenant_slug`)."""
        stmt = (
            select(User)
            .join(Tenant, Tenant.id == User.tenant_id)
            .where(
                func.lower(User.email) == email.strip().lower(),
                User.is_active.is_(True),
                Tenant.is_active.is_(True),
            )
        )
        if tenant_slug:
            stmt = stmt.where(func.lower(Tenant.slug) == tenant_slug.strip().lower())

        stmt = stmt.order_by(User.created_at.asc()).limit(1)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_tenant_and_email(
        self,
        *,
        tenant_id: uuid.UUID,
        email: str,
    ) -> User | None:
        """Check if a user email already exists within a specific tenant."""
        stmt = (
            select(User)
            .where(
                User.tenant_id == tenant_id,
                func.lower(User.email) == email.strip().lower(),
            )
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_user(
        self,
        *,
        tenant_id: uuid.UUID,
        email: str,
        hashed_password: str,
        full_name: str,
        role: UserRole,
    ) -> User:
        """Create and flush a new tenant User."""
        user = User(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            email=email.strip().lower(),
            hashed_password=hashed_password,
            full_name=full_name.strip(),
            role=role,
            is_active=True,
        )
        self._session.add(user)
        await self._session.flush()
        return user
