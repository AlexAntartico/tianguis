"""Snapshot dorado del esquema que produce la migración inicial (Fase 1, T1).

Snapshots NUEVOS de la Fase 1: se crean junto con la migración ``0001`` y
congelan el esquema estable leído de Postgres (tablas → columnas con
tipo/nullability/default, índices con su definición y la extensión ``vector``).
El Lead justifica su creación en el reporte de la fase; solo se actualizan con
justificación escrita (política §7).

Los fixtures de DB se importan de ``tests/integration/conftest.py`` porque son
infraestructura compartida de la suite.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from syrupy.assertion import SnapshotAssertion

from tests.integration.conftest import (  # noqa: F401 (fixtures compartidos)
    async_database_url,
    db_engine,
    migrated_database,
    postgres_container,
    postgres_dsn,
)
from tests.support import canonical_json

pytestmark = pytest.mark.regression

COLUMNS_SQL = (
    "SELECT c.relname AS table_name, a.attname AS column_name, "
    "format_type(a.atttypid, a.atttypmod) AS data_type, "
    "NOT a.attnotnull AS is_nullable, "
    "pg_get_expr(ad.adbin, ad.adrelid) AS column_default "
    "FROM pg_attribute a "
    "JOIN pg_class c ON c.oid = a.attrelid "
    "JOIN pg_namespace n ON n.oid = c.relnamespace "
    "LEFT JOIN pg_attrdef ad ON ad.adrelid = a.attrelid AND ad.adnum = a.attnum "
    "WHERE n.nspname = 'public' AND c.relkind = 'r' "
    "AND a.attnum > 0 AND NOT a.attisdropped "
    "ORDER BY c.relname, a.attnum"
)

INDEXES_SQL = (
    "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' ORDER BY indexname"
)

EXTENSIONS_SQL = "SELECT extname FROM pg_extension WHERE extname = 'vector' ORDER BY extname"

CONSTRAINTS_SQL = (
    "SELECT c.conname, c.contype, t.relname AS table_name, "
    "pg_get_constraintdef(c.oid) AS definition "
    "FROM pg_constraint c "
    "JOIN pg_class t ON t.oid = c.conrelid "
    "JOIN pg_namespace n ON n.oid = t.relnamespace "
    "WHERE n.nspname = 'public' AND t.relkind = 'r' "
    "AND c.contype IN ('c', 'f', 'p', 'u') "
    "ORDER BY t.relname, c.conname"
)


async def test_snapshot_schema__initial_migration_matches_golden(
    db_engine: AsyncEngine,  # noqa: F811 (fixture importado)
    snapshot: SnapshotAssertion,
) -> None:
    """Congela el esquema completo tras ``alembic upgrade head``."""
    async with db_engine.connect() as conn:
        column_rows = (await conn.execute(text(COLUMNS_SQL))).fetchall()
        index_rows = (await conn.execute(text(INDEXES_SQL))).fetchall()
        extension_rows = (await conn.execute(text(EXTENSIONS_SQL))).fetchall()
        constraint_rows = (await conn.execute(text(CONSTRAINTS_SQL))).fetchall()

    tables: dict[str, list[dict[str, Any]]] = {}
    for row in column_rows:
        table_name, column_name, data_type, is_nullable, column_default = row
        tables.setdefault(table_name, []).append(
            {
                "column": column_name,
                "type": data_type,
                "nullable": is_nullable,
                "default": column_default,
            }
        )

    observable = {
        "tables": tables,
        "indexes": [{"name": row[0], "definition": row[1]} for row in index_rows],
        "extensions": [row[0] for row in extension_rows],
        "constraints": [
            {
                "name": row[0],
                "type": row[1].decode() if isinstance(row[1], bytes) else row[1],
                "table": row[2],
                "definition": row[3],
            }
            for row in constraint_rows
        ],
    }

    assert "vector" in observable["extensions"]
    assert canonical_json(observable) == snapshot
