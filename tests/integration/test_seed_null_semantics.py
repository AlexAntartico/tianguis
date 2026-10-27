"""Integración de la semántica nula de ``Category.attr_schema`` (bug P2a).

Cubre ``seed_taxonomy`` y ``Category.attr_schema`` (``JSONB(none_as_null=True)``):
las categorías raíz se persisten como SQL ``NULL`` y nunca como el JSON ``'null'``,
y una base legacy con ``'null'::jsonb`` se repara al re-sembrar sin que el diff
la cuente como actualización (ambas lecturas son ``None``). Comprobado con SQL
crudo sobre Postgres 16 + pgvector real.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.integration.conftest import (  # noqa: F401 (fixtures compartidos)
    db_session,
    migrated_database,
)
from tianguis.db.seed import SeedResult, seed_taxonomy
from tianguis.domain.taxonomy import load_taxonomy

pytestmark = pytest.mark.integration

EXPECTED_KEYS = 52
ROOTS = 10
SUBCATEGORIES = 42

#: Conteo de raíces por semántica nula: ``(SQL NULL, JSON 'null')``.
ROOT_NULL_COUNTS_SQL = (
    "SELECT count(*) FILTER (WHERE attr_schema IS NULL), "
    "count(*) FILTER (WHERE attr_schema = 'null'::jsonb) "
    "FROM categories WHERE parent_code IS NULL"
)

#: Subcategorías con ``attr_schema`` JSONB no nulo.
SUBCATEGORY_SCHEMA_COUNT_SQL = (
    "SELECT count(*) FILTER (WHERE attr_schema IS NOT NULL) "
    "FROM categories WHERE parent_code IS NOT NULL"
)

#: Simulación de una base sembrada antes del fix P2a.
LEGACY_JSON_NULL_SQL = "UPDATE categories SET attr_schema = 'null'::jsonb WHERE parent_code IS NULL"


async def _root_null_counts(session: AsyncSession) -> tuple[int, int]:
    """``(SQL NULL, JSON 'null')`` entre las categorías raíz, con SQL crudo."""
    result = await session.execute(text(ROOT_NULL_COUNTS_SQL))
    sql_null, json_null = result.one()
    return int(sql_null), int(json_null)


async def _subcategory_schema_count(session: AsyncSession) -> int:
    """Subcategorías con ``attr_schema`` no nulo, con SQL crudo."""
    result = await session.execute(text(SUBCATEGORY_SCHEMA_COUNT_SQL))
    count: int = int(result.scalar_one())
    return count


async def test_seed_taxonomy__persists_root_attr_schema_as_sql_null(
    db_session: AsyncSession,  # noqa: F811 (fixture importado)
    migrated_database: str,  # noqa: F811 (fixture importado)
) -> None:
    """Tras sembrar, las 10 raíces quedan como SQL ``NULL`` (no JSON ``'null'``)."""
    taxonomy = load_taxonomy()

    result = await seed_taxonomy(db_session, taxonomy)

    assert result == SeedResult(inserted=EXPECTED_KEYS, updated=0, unchanged=0)
    assert await _root_null_counts(db_session) == (ROOTS, 0)
    assert await _subcategory_schema_count(db_session) == SUBCATEGORIES


async def test_seed_taxonomy__reseed_repairs_legacy_json_null_roots(
    db_session: AsyncSession,  # noqa: F811 (fixture importado)
    migrated_database: str,  # noqa: F811 (fixture importado)
) -> None:
    """Una base legacy con ``'null'::jsonb`` se repara al re-sembrar sin updates.

    Simula filas sembradas antes del fix P2a, re-siembra y comprueba que las
    raíces vuelven a ser SQL ``NULL`` con ``SeedResult(0, 0, 52)``.
    """
    taxonomy = load_taxonomy()
    await seed_taxonomy(db_session, taxonomy)
    await db_session.execute(text(LEGACY_JSON_NULL_SQL))
    assert await _root_null_counts(db_session) == (0, ROOTS)  # estado legacy

    result = await seed_taxonomy(db_session, taxonomy)

    assert result == SeedResult(inserted=0, updated=0, unchanged=EXPECTED_KEYS)
    assert await _root_null_counts(db_session) == (ROOTS, 0)
    assert await _subcategory_schema_count(db_session) == SUBCATEGORIES
