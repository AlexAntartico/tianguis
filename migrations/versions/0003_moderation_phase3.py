"""Fase 3: estado ``quarantine`` en ``ads.status`` y columnas/índices de ``moderation_log``.

Cambios aprobados en ``docs/phases/FASE-3-PLAN.md``:
1. Amplía ``ck_ads_status`` para admitir ``quarantine``.
2. Añade a ``moderation_log`` las columnas ``ad_id`` (FK ``ads.id``), ``stage``,
   ``latency_ms``, ``event_id`` y ``suggested_subcat``, junto con los índices
   ``ix_moderation_log_ad_id``, ``ix_moderation_log_object_created`` y el
   índice único parcial ``ix_moderation_log_event_stage`` (idempotencia).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Añade ``quarantine`` a ``ck_ads_status`` y extiende ``moderation_log``."""
    op.drop_constraint(op.f("ck_ads_status"), "ads", type_="check")
    op.create_check_constraint(
        op.f("ck_ads_status"),
        "ads",
        "status IN ('pending','live','quarantine','rejected','closed')",
    )

    op.add_column(
        "moderation_log",
        sa.Column("ad_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "moderation_log",
        sa.Column(
            "stage",
            sa.String(length=32),
            server_default=sa.text("'unknown'"),
            nullable=False,
        ),
    )
    op.add_column(
        "moderation_log",
        sa.Column(
            "latency_ms",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )
    op.add_column(
        "moderation_log",
        sa.Column("event_id", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "moderation_log",
        sa.Column("suggested_subcat", sa.String(length=7), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_moderation_log_ad_id_ads"),
        "moderation_log",
        "ads",
        ["ad_id"],
        ["id"],
    )
    op.create_index("ix_moderation_log_ad_id", "moderation_log", ["ad_id"], unique=False)
    op.create_index(
        "ix_moderation_log_object_created",
        "moderation_log",
        ["object_type", "object_id", sa.text("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_moderation_log_event_stage",
        "moderation_log",
        ["event_id", "stage"],
        unique=True,
        postgresql_where=sa.text("event_id IS NOT NULL"),
    )


def downgrade() -> None:
    """Revierte ``moderation_log`` y quita ``quarantine`` de ``ck_ads_status``."""
    op.drop_index("ix_moderation_log_event_stage", table_name="moderation_log")
    op.drop_index("ix_moderation_log_object_created", table_name="moderation_log")
    op.drop_index("ix_moderation_log_ad_id", table_name="moderation_log")
    op.drop_constraint(
        op.f("fk_moderation_log_ad_id_ads"),
        "moderation_log",
        type_="foreignkey",
    )
    op.drop_column("moderation_log", "suggested_subcat")
    op.drop_column("moderation_log", "event_id")
    op.drop_column("moderation_log", "latency_ms")
    op.drop_column("moderation_log", "stage")
    op.drop_column("moderation_log", "ad_id")

    op.drop_constraint(op.f("ck_ads_status"), "ads", type_="check")
    op.create_check_constraint(
        op.f("ck_ads_status"),
        "ads",
        "status IN ('pending','live','rejected','closed')",
    )
