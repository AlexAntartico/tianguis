"""Regresión del ciclo ``downgrade``/``upgrade`` y dorado del SQL offline.

**Snapshots NUEVOS de la corrección P1** (justificación:
``docs/phases/FASE-1-CORRECCIONES-PLAN.md``; solo se actualizan con
justificación escrita, ``AGENTS.md`` §7):

1. ``test_downgrade__base_leaves_only_alembic_version_and_upgrade_restores_it``
   — regression de ``downgrade`` (``0001_initial_schema.py:202``): con la base
   migrada compartida (``migrated_database``), baja a ``base``, inspecciona
   ``pg_tables``, restaura ``head`` y congela ambos listados. Restaura SIEMPRE
   ``head`` (``try/finally``) para no romper al resto de la suite. Los comandos
   Alembic corren en un hilo aparte porque ``migrations/env.py`` usa
   ``asyncio.run`` y no puede ejecutarse dentro del loop del test (mismo patrón
   que ``tests/integration/test_migration.py``).
2. ``test_run_migrations_offline__emitted_sql_matches_the_golden`` — regression
   de ``run_migrations_offline`` (``migrations/env.py:38``): congela el script
   SQL que emite a través de su punto de entrada real
   (``command.upgrade(..., sql=True)`` / ``command.downgrade(..., sql=True)``),
   como digest SHA-256 completo más las líneas DDL. El script es determinista
   para las versiones fijadas de Alembic/SQLAlchemy; un cambio de dependencias
   o del DDL exige actualizar el dorado con justificación escrita.
"""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from syrupy.assertion import SnapshotAssertion

from tests.integration.conftest import (  # noqa: F401 (fixtures compartidos)
    async_database_url,
    migrated_database,
    postgres_container,
    postgres_dsn,
)
from tests.support import canonical_json

pytestmark = pytest.mark.regression

REPO_ROOT = Path(__file__).resolve().parents[2]

#: URL dummy para el modo offline: resuelve el dialecto sin abrir conexión.
DUMMY_URL = "postgresql+asyncpg://u:p@localhost:9/tianguis"


def _alembic_config(url: str) -> Config:
    """Config de Alembic con la URL inyectada (ruta absoluta del ini)."""
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


async def _public_tables(dsn: str) -> list[str]:
    """Tablas del esquema ``public``, ordenadas (inspección con asyncpg)."""
    conn = await asyncpg.connect(dsn)
    try:
        rows = await conn.fetch("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        return sorted(row["tablename"] for row in rows)
    finally:
        await conn.close()


def _ddl_lines(sql: str) -> list[str]:
    """Líneas DDL principales del script offline (sin cuerpos de CREATE TABLE)."""
    prefixes = ("CREATE", "DROP", "INSERT", "DELETE", "BEGIN", "COMMIT")
    return [line for line in sql.splitlines() if line.startswith(prefixes)]


def _digest(text: str) -> str:
    """SHA-256 del script completo (pin exacto del dorado)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


async def test_downgrade__base_leaves_only_alembic_version_and_upgrade_restores_it(
    postgres_dsn: str,  # noqa: F811 (fixture importado)
    migrated_database: str,  # noqa: F811 (fixture importado)
    snapshot: SnapshotAssertion,
) -> None:
    """Dorado del ciclo: ``base`` deja solo ``alembic_version`` y ``head`` restaura."""
    url = migrated_database
    try:
        await asyncio.to_thread(command.downgrade, _alembic_config(url), "base")
        tables_after_downgrade = await _public_tables(postgres_dsn)

        await asyncio.to_thread(command.upgrade, _alembic_config(url), "head")
        tables_after_upgrade = await _public_tables(postgres_dsn)

        payload = {
            "tables_after_downgrade": tables_after_downgrade,
            "tables_after_upgrade": tables_after_upgrade,
        }
        assert canonical_json(payload) == snapshot
    finally:
        # Restaura el estado compartido pase lo que pase (suite independiente).
        await asyncio.to_thread(command.upgrade, _alembic_config(url), "head")


def test_run_migrations_offline__emitted_sql_matches_the_golden(
    capsys: pytest.CaptureFixture[str],
    snapshot: SnapshotAssertion,
) -> None:
    """Dorado del script SQL de ``run_migrations_offline`` (upgrade y downgrade)."""
    cfg = _alembic_config(DUMMY_URL)
    command.upgrade(cfg, "head", sql=True)
    upgrade_sql = capsys.readouterr().out
    command.downgrade(cfg, "0001:base", sql=True)
    downgrade_sql = capsys.readouterr().out

    payload = {
        "upgrade": {"sha256": _digest(upgrade_sql), "ddl": _ddl_lines(upgrade_sql)},
        "downgrade": {"sha256": _digest(downgrade_sql), "ddl": _ddl_lines(downgrade_sql)},
    }

    assert canonical_json(payload) == snapshot
