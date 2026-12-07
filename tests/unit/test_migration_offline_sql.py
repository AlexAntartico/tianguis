"""Pruebas unitarias de ``upgrade()``/``downgrade()`` reales vía SQL offline.

``alembic.command.upgrade(cfg, "head", sql=True)`` ejecuta ``migrations/env.py``
en modo offline (``run_migrations_offline``) y emite a stdout el DDL que
produce el cuerpo REAL de ``upgrade()`` (``0001_initial_schema.py:27``), sin
tocar ninguna base de datos: la URL es un dummy ``postgresql+asyncpg`` que solo
sirve para resolver el dialecto. ``command.downgrade`` con ``sql=True`` exige
un rango explícito ``desde:hasta`` (se usa ``0001:base``) y ejercita el cuerpo
real de ``downgrade()`` (``0001_initial_schema.py:202``).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]

#: URL dummy: el modo offline la usa para el dialecto y nunca abre conexión.
DUMMY_URL = "postgresql+asyncpg://u:p@localhost:9/tianguis"

EXPECTED_TABLES = ("categories", "agents", "ads", "messages", "moderation_log")


def _offline_config() -> Config:
    """Config de Alembic con la URL dummy inyectada (modo offline, sin DB)."""
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", DUMMY_URL)
    return cfg


def test_upgrade__offline_sql_creates_extension_tables_indexes_and_check(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """El cuerpo real de ``upgrade()`` emite el esquema completo acordado (§5)."""
    command.upgrade(_offline_config(), "head", sql=True)

    sql = capsys.readouterr().out

    assert "CREATE EXTENSION IF NOT EXISTS vector" in sql
    for table in EXPECTED_TABLES:
        assert f"CREATE TABLE {table} (" in sql
    assert (
        "CREATE INDEX ix_ads_subcat_status_created "
        "ON ads (subcat_code, status, created_at DESC)" in sql
    )
    assert "CREATE INDEX ix_ads_attributes ON ads USING gin (attributes)" in sql
    assert "CREATE INDEX ix_messages_to_agent_created ON messages (to_agent, created_at)" in sql
    assert "ck_ads_status CHECK (status IN ('pending','live','rejected','closed'))" in sql
    assert "ALTER TABLE agents ADD CONSTRAINT uq_agents_token_hash UNIQUE (token_hash)" in sql


def test_downgrade__offline_sql_drops_the_five_tables_and_indexes(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """El cuerpo real de ``downgrade()`` elimina tablas e índices y conserva vector."""
    command.downgrade(_offline_config(), "0001:base", sql=True)

    sql = capsys.readouterr().out

    for table in EXPECTED_TABLES:
        assert f"DROP TABLE {table}" in sql
    assert "DROP INDEX ix_ads_attributes" in sql
    assert "DROP INDEX ix_ads_subcat_status_created" in sql
    assert "DROP INDEX ix_messages_to_agent_created" in sql
    # Decisión fija de la Fase 1: la extensión vector NO se elimina.
    assert "DROP EXTENSION" not in sql


def test_upgrade_0002__offline_sql_adds_unique_constraint_on_agents_token_hash(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Cubre ``upgrade()`` de ``0002_unique_agents_token_hash.py`` vía SQL offline."""
    command.upgrade(_offline_config(), "0001:0002", sql=True)

    sql = capsys.readouterr().out

    assert "ALTER TABLE agents ADD CONSTRAINT uq_agents_token_hash UNIQUE (token_hash)" in sql
    assert "UPDATE alembic_version SET version_num='0002'" in sql


def test_downgrade_0002__offline_sql_drops_unique_constraint_on_agents_token_hash(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Cubre ``downgrade()`` de ``0002_unique_agents_token_hash.py`` vía SQL offline."""
    command.downgrade(_offline_config(), "0002:0001", sql=True)

    sql = capsys.readouterr().out

    assert "ALTER TABLE agents DROP CONSTRAINT uq_agents_token_hash" in sql
    assert "UPDATE alembic_version SET version_num='0001'" in sql
    assert "DROP TABLE" not in sql


def test_upgrade_0003__offline_sql_adds_quarantine_and_moderation_log_columns(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Cubre ``upgrade()`` de ``0003_moderation_phase3.py`` vía SQL offline."""
    command.upgrade(_offline_config(), "0002:0003", sql=True)

    sql = capsys.readouterr().out

    assert "ALTER TABLE ads DROP CONSTRAINT ck_ads_status" in sql
    assert "status IN ('pending','live','quarantine','rejected','closed')" in sql
    assert "ALTER TABLE moderation_log ADD COLUMN ad_id UUID" in sql
    assert "ALTER TABLE moderation_log ADD COLUMN stage VARCHAR(32)" in sql
    assert "ALTER TABLE moderation_log ADD COLUMN latency_ms INTEGER" in sql
    assert "ALTER TABLE moderation_log ADD COLUMN event_id VARCHAR(64)" in sql
    assert "ALTER TABLE moderation_log ADD COLUMN suggested_subcat VARCHAR(7)" in sql
    assert "fk_moderation_log_ad_id_ads" in sql
    assert "CREATE INDEX ix_moderation_log_ad_id" in sql
    assert "CREATE INDEX ix_moderation_log_object_created" in sql
    assert "CREATE UNIQUE INDEX ix_moderation_log_event_stage" in sql
    assert "UPDATE alembic_version SET version_num='0003'" in sql


def test_downgrade_0003__offline_sql_reverts_quarantine_and_moderation_log_columns(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Cubre ``downgrade()`` de ``0003_moderation_phase3.py`` vía SQL offline."""
    command.downgrade(_offline_config(), "0003:0002", sql=True)

    sql = capsys.readouterr().out

    assert "DROP INDEX ix_moderation_log_event_stage" in sql
    assert "DROP INDEX ix_moderation_log_object_created" in sql
    assert "DROP INDEX ix_moderation_log_ad_id" in sql
    assert "DROP CONSTRAINT fk_moderation_log_ad_id_ads" in sql
    assert "DROP COLUMN suggested_subcat" in sql
    assert "DROP COLUMN event_id" in sql
    assert "DROP COLUMN latency_ms" in sql
    assert "DROP COLUMN stage" in sql
    assert "DROP COLUMN ad_id" in sql
    assert "status IN ('pending','live','rejected','closed')" in sql
    assert "UPDATE alembic_version SET version_num='0002'" in sql
    assert "DROP TABLE" not in sql
