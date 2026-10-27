"""Integración de ``run_migrations_offline`` (``migrations/env.py:38``).

Corrección P1 de la verificación Codex (la fila ``run_migrations_offline`` de la
matriz carecía de unit/integration/regression). La función se ejercita a través
de su **punto de entrada real**: ``alembic.command.upgrade(cfg, "head",
sql=True)`` carga ``migrations/env.py``, detecta el modo offline y delega en
``run_migrations_offline``, que configura el contexto y emite a stdout el SQL
del esquema. El modo offline no abre conexión por definición: la URL dummy
``postgresql+asyncpg`` solo sirve para resolver el dialecto.

El unit de la función (contexto configurado con ``literal_binds`` y la URL
resuelta) vive en ``tests/unit/test_migrations_env.py``; el dorado del script
completo, en ``tests/regression/test_snapshot_migration_cycle.py``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]

#: URL dummy: el modo offline la usa para el dialecto y nunca abre conexión.
DUMMY_URL = "postgresql+asyncpg://u:p@localhost:9/tianguis"


def _offline_config() -> Config:
    """Config de Alembic con la URL dummy inyectada (modo offline, sin DB)."""
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", DUMMY_URL)
    return cfg


def test_run_migrations_offline__upgrade_sql_flows_through_the_alembic_command(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """``command.upgrade(..., sql=True)`` ejecuta ``run_migrations_offline`` real."""
    command.upgrade(_offline_config(), "head", sql=True)

    sql = capsys.readouterr().out

    assert "CREATE EXTENSION IF NOT EXISTS vector" in sql
    assert "CREATE TABLE categories (" in sql
    assert "ix_ads_subcat_status_created" in sql
    assert "created_at DESC" in sql
    assert "USING gin" in sql
    assert "ck_ads_status" in sql


def test_run_migrations_offline__downgrade_sql_flows_through_the_alembic_command(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """``command.downgrade(..., sql=True)`` (rango ``0001:base``) usa la misma función."""
    command.downgrade(_offline_config(), "0001:base", sql=True)

    sql = capsys.readouterr().out

    for table in ("categories", "agents", "ads", "messages", "moderation_log"):
        assert f"DROP TABLE {table}" in sql
    assert "DROP EXTENSION" not in sql
