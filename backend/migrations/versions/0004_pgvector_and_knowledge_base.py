"""Enable pgvector extension and create knowledge_documents table with HNSW cosine index.

Revision ID: 0004_pgvector_and_knowledge_base
Revises: 0003_auth_and_notifications
Create Date: 2026-11-05 09:29:00
"""
from collections.abc import Sequence

from alembic import op
from pgvector.sqlalchemy import Vector
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0004_pgvector_and_knowledge_base"
down_revision: str | None = "0003_auth_and_notifications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    knowledge_category_enum = postgresql.ENUM(
        "MENU_ITEM",
        "ALLERGEN_INFO",
        "POLICY",
        "FAQ",
        name="knowledge_category_enum",
        create_type=False,
    )
    bind = op.get_bind()
    knowledge_category_enum.create(bind, checkfirst=True)

    op.create_table(
        "knowledge_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("category", knowledge_category_enum, nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("embedding", Vector(768), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_knowledge_documents_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_knowledge_documents"),
    )
    op.create_index(
        "ix_knowledge_documents_tenant_id",
        "knowledge_documents",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        "ix_knowledge_documents_tenant_category_active",
        "knowledge_documents",
        ["tenant_id", "category", "is_active"],
        unique=False,
    )
    op.create_index(
        "ix_knowledge_documents_embedding_hnsw",
        "knowledge_documents",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_with={"m": 16, "ef_construction": 64},
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )


def downgrade() -> None:
    op.drop_index(
        "ix_knowledge_documents_embedding_hnsw",
        table_name="knowledge_documents",
    )
    op.drop_index(
        "ix_knowledge_documents_tenant_category_active",
        table_name="knowledge_documents",
    )
    op.drop_index(
        "ix_knowledge_documents_tenant_id",
        table_name="knowledge_documents",
    )
    op.drop_table("knowledge_documents")

    bind = op.get_bind()
    postgresql.ENUM(name="knowledge_category_enum").drop(bind, checkfirst=True)
