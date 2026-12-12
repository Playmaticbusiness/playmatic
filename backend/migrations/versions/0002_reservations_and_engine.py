"""Deterministic reservations engine: operating_hours, dining_areas, restaurant_tables, reservations.

Revision ID: 0002_reservations_and_engine
Revises: 0001_initial_core
Create Date: 2026-11-05 09:12:00
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_reservations_and_engine"
down_revision: str | None = "0001_initial_core"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    reservation_status_enum = postgresql.ENUM(
        "PENDING_CONFIRMATION",
        "CONFIRMED",
        "CANCELLED",
        "COMPLETED",
        "NO_SHOW",
        name="reservation_status_enum",
        create_type=False,
    )

    bind = op.get_bind()
    reservation_status_enum.create(bind, checkfirst=True)

    op.create_table(
        "operating_hours",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("day_of_week", sa.SmallInteger(), nullable=False),
        sa.Column(
            "shift_name",
            sa.String(length=64),
            server_default="Comida",
            nullable=False,
        ),
        sa.Column("open_time", sa.Time(timezone=False), nullable=False),
        sa.Column("close_time", sa.Time(timezone=False), nullable=False),
        sa.Column("is_closed", sa.Boolean(), server_default="false", nullable=False),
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
        sa.CheckConstraint(
            "day_of_week >= 0 AND day_of_week <= 6",
            name="ck_operating_hours_valid_day_of_week",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_operating_hours_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_operating_hours"),
        sa.UniqueConstraint(
            "tenant_id",
            "day_of_week",
            "shift_name",
            name="uq_operating_hours_tenant_day_shift",
        ),
    )
    op.create_index(
        "ix_operating_hours_tenant_id",
        "operating_hours",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        "ix_operating_hours_tenant_day",
        "operating_hours",
        ["tenant_id", "day_of_week"],
        unique=False,
    )

    op.create_table(
        "dining_areas",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("max_capacity", sa.Integer(), nullable=True),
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
            name="fk_dining_areas_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_dining_areas"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_dining_areas_tenant_name"),
    )
    op.create_index(
        "ix_dining_areas_tenant_id",
        "dining_areas",
        ["tenant_id"],
        unique=False,
    )

    op.create_table(
        "restaurant_tables",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("area_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("table_number", sa.String(length=32), nullable=False),
        sa.Column(
            "capacity_min",
            sa.SmallInteger(),
            server_default="1",
            nullable=False,
        ),
        sa.Column("capacity_max", sa.SmallInteger(), nullable=False),
        sa.Column(
            "is_combinable",
            sa.Boolean(),
            server_default="false",
            nullable=False,
        ),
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
        sa.CheckConstraint(
            "capacity_min >= 1 AND capacity_max >= capacity_min",
            name="ck_restaurant_tables_valid_table_capacity_range",
        ),
        sa.ForeignKeyConstraint(
            ["area_id"],
            ["dining_areas.id"],
            name="fk_restaurant_tables_area_id_dining_areas",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_restaurant_tables_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_restaurant_tables"),
        sa.UniqueConstraint(
            "tenant_id",
            "table_number",
            name="uq_restaurant_tables_tenant_table_number",
        ),
    )
    op.create_index(
        "ix_restaurant_tables_tenant_id",
        "restaurant_tables",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        "ix_restaurant_tables_area_id",
        "restaurant_tables",
        ["area_id"],
        unique=False,
    )
    op.create_index(
        "ix_restaurant_tables_tenant_area_capacity",
        "restaurant_tables",
        ["tenant_id", "area_id", "capacity_max"],
        unique=False,
    )

    op.create_table(
        "reservations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("table_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("customer_name", sa.String(length=160), nullable=False),
        sa.Column("customer_phone", sa.String(length=40), nullable=False),
        sa.Column("party_size", sa.SmallInteger(), nullable=False),
        sa.Column("reservation_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "duration_minutes",
            sa.SmallInteger(),
            server_default="90",
            nullable=False,
        ),
        sa.Column(
            "status",
            reservation_status_enum,
            server_default="CONFIRMED",
            nullable=False,
        ),
        sa.Column("special_requests", sa.Text(), nullable=True),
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
        sa.CheckConstraint(
            "party_size >= 1",
            name="ck_reservations_positive_party_size",
        ),
        sa.CheckConstraint(
            "duration_minutes >= 15",
            name="ck_reservations_positive_duration_minutes",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name="fk_reservations_conversation_id_conversations",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["table_id"],
            ["restaurant_tables.id"],
            name="fk_reservations_table_id_restaurant_tables",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_reservations_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_reservations"),
    )
    op.create_index(
        "ix_reservations_tenant_id",
        "reservations",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        "ix_reservations_conversation_id",
        "reservations",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(
        "ix_reservations_table_id",
        "reservations",
        ["table_id"],
        unique=False,
    )
    op.create_index(
        "ix_reservations_tenant_time_status",
        "reservations",
        ["tenant_id", "reservation_time", "status"],
        unique=False,
    )
    op.create_index(
        "ix_reservations_table_time_status",
        "reservations",
        ["table_id", "reservation_time", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("reservations")
    op.drop_table("restaurant_tables")
    op.drop_table("dining_areas")
    op.drop_table("operating_hours")

    bind = op.get_bind()
    postgresql.ENUM(name="reservation_status_enum").drop(bind, checkfirst=True)
