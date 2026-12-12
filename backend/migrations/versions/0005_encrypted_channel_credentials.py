"""Widen app_secret to Text for encrypted channel credentials.

Revision ID: 0005_encrypted_channel_credentials
Revises: 0004_pgvector_and_knowledge_base
Create Date: 2026-12-13 00:45:00

access_token ya era Text. app_secret pasa de VARCHAR(256) a TEXT porque el
valor cifrado (prefijo enc:v1: + Fernet base64) supera los 256 caracteres.
Los valores existentes en claro se leen tal cual y se cifran al reescribirse.
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0005_encrypted_channel_credentials"
down_revision: str | None = "0004_pgvector_and_knowledge_base"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "channel_credentials",
        "app_secret",
        type_=sa.Text(),
        existing_type=sa.String(length=256),
        existing_nullable=True,
    )


def downgrade() -> None:
    op.alter_column(
        "channel_credentials",
        "app_secret",
        type_=sa.String(length=256),
        existing_type=sa.Text(),
        existing_nullable=True,
    )
