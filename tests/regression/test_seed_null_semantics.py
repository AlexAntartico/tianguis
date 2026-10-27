"""Dorados SQL de seed_taxonomy y Category.attr_schema contra Postgres real.

Complementa tests/integration/test_seed_null_semantics.py; sin snapshots.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.integration.conftest import (  # noqa: F401 (fixtures compartidos)
    async_database_url,
    db_engine,
    db_session,
    migrated_database,
    postgres_container,
    postgres_dsn,
)
from tianguis.db.seed import SeedResult, seed_taxonomy
from tianguis.domain.taxonomy import load_taxonomy

pytestmark = pytest.mark.regression

# Total, raíces, raíces SQL NULL, raíces JSON null, subcategorías, objetos.
CATALOG_COUNTS_SQL = text(
    "SELECT count(*), "
    "count(*) FILTER (WHERE parent_code IS NULL), "
    "count(*) FILTER (WHERE parent_code IS NULL AND attr_schema IS NULL), "
    "count(*) FILTER (WHERE parent_code IS NULL AND attr_schema = 'null'::jsonb), "
    "count(*) FILTER (WHERE parent_code IS NOT NULL), "
    "count(*) FILTER (WHERE parent_code IS NOT NULL "
    "AND jsonb_typeof(attr_schema) = 'object') FROM categories"
)


async def test_seed_taxonomy__fresh_seed_sql_null_golden_counts(
    db_session: AsyncSession,  # noqa: F811 (fixture importado)
) -> None:
    """seed_taxonomy/Category.attr_schema: dorado fresco e idempotencia.

    Integration: test_seed_taxonomy__persists_root_attr_schema_as_sql_null
    en tests/integration/test_seed_null_semantics.py. Revertir none_as_null
    rompe el dorado inicial antes de que otra siembra pueda repararlo.
    """
    taxonomy = load_taxonomy()

    first = await seed_taxonomy(db_session, taxonomy)
    assert first == SeedResult(inserted=52, updated=0, unchanged=0)
    assert first.total == 52
    assert tuple((await db_session.execute(CATALOG_COUNTS_SQL)).one()) == (52, 10, 10, 0, 42, 42)

    repeated = await seed_taxonomy(db_session, taxonomy)
    assert repeated == SeedResult(inserted=0, updated=0, unchanged=52)
    assert repeated.total == 52
    assert tuple((await db_session.execute(CATALOG_COUNTS_SQL)).one()) == (52, 10, 10, 0, 42, 42)


async def test_seed_taxonomy__legacy_json_null_repair_golden_counts(
    db_session: AsyncSession,  # noqa: F811 (fixture importado)
) -> None:
    """seed_taxonomy: reproduce P2a legacy, repara y repite sin cambios.

    Integration: test_seed_taxonomy__reseed_repairs_legacy_json_null_roots
    en tests/integration/test_seed_null_semantics.py. Quitar la normalización
    legacy rompe el dorado reparado aunque none_as_null siga activo.
    """
    taxonomy = load_taxonomy()
    first = await seed_taxonomy(db_session, taxonomy)
    assert first == SeedResult(inserted=52, updated=0, unchanged=0)
    assert first.total == 52

    await db_session.execute(
        text("UPDATE categories SET attr_schema = 'null'::jsonb WHERE parent_code IS NULL")
    )
    assert tuple((await db_session.execute(CATALOG_COUNTS_SQL)).one()) == (52, 10, 0, 10, 42, 42)

    repaired = await seed_taxonomy(db_session, taxonomy)
    assert repaired == SeedResult(inserted=0, updated=0, unchanged=52)
    assert repaired.total == 52
    assert tuple((await db_session.execute(CATALOG_COUNTS_SQL)).one()) == (52, 10, 10, 0, 42, 42)

    repeated = await seed_taxonomy(db_session, taxonomy)
    assert repeated == SeedResult(inserted=0, updated=0, unchanged=52)
    assert repeated.total == 52
    assert tuple((await db_session.execute(CATALOG_COUNTS_SQL)).one()) == (52, 10, 10, 0, 42, 42)
