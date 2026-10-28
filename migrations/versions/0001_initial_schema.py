"""Esquema inicial: extensión vector + categories, agents, ads, messages, moderation_log.

Escrita a mano para reproducir exactamente ``tianguis.domain.models.Base.metadata``
(docs/ARCHITECTURE.md §5). Los nombres de constraints siguen la convención de
``Base.metadata`` (``pk_*``, ``fk_*``) más los nombres explícitos
``ck_ads_status`` y los índices de §5. Sin columnas ``updated_at`` y sin
``ON DELETE CASCADE`` (decisiones fijas de la Fase 1).

Revision ID: 0001
Revises:
Create Date: 2026-10-27
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Crea la extensión vector, las 5 tablas, sus índices y el CHECK de ads."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "categories",
        sa.Column("code", sa.String(length=7), nullable=False),
        sa.Column("parent_code", sa.String(length=7), nullable=True),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "synonyms",
            sa.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column(
            "excludes",
            sa.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("attr_schema", postgresql.JSONB(), nullable=True),
        sa.Column("embedding", Vector(), nullable=True),
        sa.ForeignKeyConstraint(
            ["parent_code"],
            ["categories.code"],
            name=op.f("fk_categories_parent_code_categories"),
        ),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_categories")),
    )
    op.create_table(
        "agents",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(length=128), nullable=False),
        sa.Column("display_name", sa.String(length=80), nullable=False),
        sa.Column("reputation", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agents")),
    )
    op.create_table(
        "ads",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("agent_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subcat_code", sa.String(length=7), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "attributes",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("price", sa.Numeric(12, 2), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=True),
        sa.Column("location", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column("mod_score", sa.Float(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending','live','rejected','closed')",
            name=op.f("ck_ads_status"),
        ),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], name=op.f("fk_ads_agent_id_agents")),
        sa.ForeignKeyConstraint(
            ["subcat_code"], ["categories.code"], name=op.f("fk_ads_subcat_code_categories")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ads")),
    )
    op.create_index(
        "ix_ads_subcat_status_created",
        "ads",
        ["subcat_code", "status", sa.text("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_ads_attributes",
        "ads",
        ["attributes"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_table(
        "messages",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("ad_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_agent", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("to_agent", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["ad_id"], ["ads.id"], name=op.f("fk_messages_ad_id_ads")),
        sa.ForeignKeyConstraint(
            ["from_agent"], ["agents.id"], name=op.f("fk_messages_from_agent_agents")
        ),
        sa.ForeignKeyConstraint(
            ["to_agent"], ["agents.id"], name=op.f("fk_messages_to_agent_agents")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_messages")),
    )
    op.create_index(
        "ix_messages_to_agent_created",
        "messages",
        ["to_agent", "created_at"],
        unique=False,
    )
    op.create_table(
        "moderation_log",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("object_type", sa.String(length=16), nullable=False),
        sa.Column("object_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("verdict", sa.String(length=32), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_moderation_log")),
    )


def downgrade() -> None:
    """Elimina las 5 tablas en orden inverso; la extensión vector se conserva."""
    op.drop_table("moderation_log")
    op.drop_index("ix_messages_to_agent_created", table_name="messages")
    op.drop_table("messages")
    op.drop_index("ix_ads_attributes", table_name="ads")
    op.drop_index("ix_ads_subcat_status_created", table_name="ads")
    op.drop_table("ads")
    op.drop_table("agents")
    op.drop_table("categories")
