"""Initial multi-tenant schema: tenants, channel_credentials, conversations, messages.

Revision ID: 0001_initial_core
Revises: None
Create Date: 2026-11-05 09:05:00
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_core"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    channel_type_enum = postgresql.ENUM(
        "WHATSAPP",
        "INSTAGRAM",
        name="channel_type_enum",
        create_type=False,
    )
    conversation_status_enum = postgresql.ENUM(
        "BOT_ACTIVE",
        "HUMAN_HANDOFF",
        "RESOLVED",
        "ARCHIVED",
        name="conversation_status_enum",
        create_type=False,
    )
    message_sender_type_enum = postgresql.ENUM(
        "CUSTOMER",
        "BOT",
        "HUMAN_AGENT",
        "SYSTEM",
        name="message_sender_type_enum",
        create_type=False,
    )
    message_delivery_status_enum = postgresql.ENUM(
        "RECEIVED",
        "QUEUED",
        "SENT",
        "DELIVERED",
        "READ",
        "FAILED",
        name="message_delivery_status_enum",
        create_type=False,
    )

    bind = op.get_bind()
    channel_type_enum.create(bind, checkfirst=True)
    conversation_status_enum.create(bind, checkfirst=True)
    message_sender_type_enum.create(bind, checkfirst=True)
    message_delivery_status_enum.create(bind, checkfirst=True)

    op.create_table(
        "tenants",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column(
            "timezone",
            sa.String(length=64),
            server_default="Europe/Madrid",
            nullable=False,
        ),
        sa.Column("contact_email", sa.String(length=255), nullable=True),
        sa.Column("contact_phone", sa.String(length=32), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column(
            "settings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("system_prompt_override", sa.Text(), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name="pk_tenants"),
        sa.UniqueConstraint("slug", name="uq_tenants_slug"),
    )
    op.create_index("ix_tenants_slug", "tenants", ["slug"], unique=True)
    op.create_index("ix_tenants_is_active", "tenants", ["is_active"], unique=False)

    op.create_table(
        "channel_credentials",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("channel_type", channel_type_enum, nullable=False),
        sa.Column("external_account_id", sa.String(length=128), nullable=False),
        sa.Column("phone_number_id", sa.String(length=128), nullable=True),
        sa.Column("display_identifier", sa.String(length=128), nullable=True),
        sa.Column("access_token", sa.Text(), nullable=False),
        sa.Column("app_secret", sa.String(length=256), nullable=True),
        sa.Column("verify_token", sa.String(length=256), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column(
            "extra_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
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
            name="fk_channel_credentials_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_channel_credentials"),
        sa.UniqueConstraint(
            "channel_type",
            "external_account_id",
            "phone_number_id",
            name="uq_channel_credentials_type_account_phone",
        ),
    )
    op.create_index(
        "ix_channel_credentials_tenant_id",
        "channel_credentials",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        "ix_channel_credentials_external_account_id",
        "channel_credentials",
        ["external_account_id"],
        unique=False,
    )
    op.create_index(
        "ix_channel_credentials_phone_number_id",
        "channel_credentials",
        ["phone_number_id"],
        unique=False,
    )
    op.create_index(
        "ix_channel_credentials_verify_token",
        "channel_credentials",
        ["verify_token"],
        unique=False,
    )

    op.create_table(
        "conversations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("channel_credential_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("channel_type", channel_type_enum, nullable=False),
        sa.Column("external_user_id", sa.String(length=128), nullable=False),
        sa.Column("external_user_name", sa.String(length=160), nullable=True),
        sa.Column(
            "status",
            conversation_status_enum,
            server_default="BOT_ACTIVE",
            nullable=False,
        ),
        sa.Column(
            "last_message_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "context_state",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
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
            ["channel_credential_id"],
            ["channel_credentials.id"],
            name="fk_conversations_channel_credential_id_channel_credentials",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_conversations_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_conversations"),
        sa.UniqueConstraint(
            "tenant_id",
            "channel_type",
            "external_user_id",
            name="uq_conversations_tenant_channel_external_user",
        ),
    )
    op.create_index(
        "ix_conversations_tenant_id",
        "conversations",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        "ix_conversations_channel_credential_id",
        "conversations",
        ["channel_credential_id"],
        unique=False,
    )
    op.create_index(
        "ix_conversations_tenant_status_last_msg",
        "conversations",
        ["tenant_id", "status", "last_message_at"],
        unique=False,
    )

    op.create_table(
        "messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("external_message_id", sa.String(length=191), nullable=True),
        sa.Column("channel_type", channel_type_enum, nullable=False),
        sa.Column("sender_type", message_sender_type_enum, nullable=False),
        sa.Column(
            "message_type",
            sa.String(length=40),
            server_default="text",
            nullable=False,
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "raw_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column(
            "delivery_status",
            message_delivery_status_enum,
            server_default="RECEIVED",
            nullable=False,
        ),
        sa.Column(
            "sent_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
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
            ["conversation_id"],
            ["conversations.id"],
            name="fk_messages_conversation_id_conversations",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_messages_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_messages"),
        sa.UniqueConstraint(
            "tenant_id",
            "external_message_id",
            name="uq_messages_tenant_external_message_id",
        ),
    )
    op.create_index("ix_messages_tenant_id", "messages", ["tenant_id"], unique=False)
    op.create_index(
        "ix_messages_conversation_id",
        "messages",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(
        "ix_messages_conversation_sent_at",
        "messages",
        ["conversation_id", "sent_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("messages")
    op.drop_table("conversations")
    op.drop_table("channel_credentials")
    op.drop_table("tenants")

    bind = op.get_bind()
    postgresql.ENUM(name="message_delivery_status_enum").drop(bind, checkfirst=True)
    postgresql.ENUM(name="message_sender_type_enum").drop(bind, checkfirst=True)
    postgresql.ENUM(name="conversation_status_enum").drop(bind, checkfirst=True)
    postgresql.ENUM(name="channel_type_enum").drop(bind, checkfirst=True)
