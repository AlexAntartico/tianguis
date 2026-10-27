"""Integración del seed idempotente contra Postgres 16 + pgvector real.

Cubre ``seed_taxonomy`` (upsert contra la base) y el flujo real ``make seed``
(``python -m tianguis.db.seed``) sobre una base de datos temporal creada en el
contenedor de pruebas: la primera corrida inserta las 52 claves y la segunda no
cambia nada.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from tianguis.db.seed import SeedResult, seed_taxonomy
from tianguis.domain.models import Category
from tianguis.domain.taxonomy import InvalidTaxonomyKey, TaxonomyRow, load_taxonomy

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_KEYS = 52


async def _catalog(session: AsyncSession) -> dict[str, dict[str, Any]]:
    """Contenido observable de ``categories`` indexado por código."""
    result = await session.execute(select(Category).order_by(Category.code))
    return {
        category.code: {
            "parent_code": category.parent_code,
            "name": category.name,
            "description": category.description,
            "synonyms": list(category.synonyms),
            "excludes": list(category.excludes),
            "attr_schema": category.attr_schema,
            "embedding": category.embedding,
        }
        for category in result.scalars().all()
    }


async def _category_count(session: AsyncSession) -> int:
    result = await session.execute(select(Category.code))
    return len(result.scalars().all())


def _assert_row_was_persisted(row: TaxonomyRow, persisted: dict[str, Any]) -> None:
    """Comprueba que una fila del YAML quedó tal cual en la base."""
    assert persisted["parent_code"] == row.parent_code, row.code
    assert persisted["name"] == row.name, row.code
    assert persisted["description"] == row.description, row.code
    assert persisted["synonyms"] == list(row.synonyms), row.code
    assert persisted["excludes"] == list(row.excludes), row.code
    assert persisted["attr_schema"] == row.attr_schema, row.code
    assert persisted["embedding"] is None, row.code


async def test_seed_taxonomy__inserts_the_full_taxonomy(db_session: AsyncSession) -> None:
    taxonomy = load_taxonomy()

    result = await seed_taxonomy(db_session, taxonomy)

    assert result == SeedResult(inserted=EXPECTED_KEYS, updated=0, unchanged=0)
    catalog = await _catalog(db_session)
    assert len(catalog) == EXPECTED_KEYS
    assert sum(1 for row in catalog.values() if row["parent_code"] is None) == 10
    for row in taxonomy.rows():
        _assert_row_was_persisted(row, catalog[row.code])


async def test_seed_taxonomy__second_run_is_idempotent(db_session: AsyncSession) -> None:
    taxonomy = load_taxonomy()
    first = await seed_taxonomy(db_session, taxonomy)
    catalog_after_first = await _catalog(db_session)

    second = await seed_taxonomy(db_session, taxonomy)
    catalog_after_second = await _catalog(db_session)

    assert first == SeedResult(inserted=EXPECTED_KEYS, updated=0, unchanged=0)
    assert second == SeedResult(inserted=0, updated=0, unchanged=EXPECTED_KEYS)
    assert catalog_after_first == catalog_after_second


async def test_seed_taxonomy__updates_modified_rows(db_session: AsyncSession) -> None:
    taxonomy = load_taxonomy()
    await seed_taxonomy(db_session, taxonomy)
    category = await db_session.get(Category, "CMP")
    assert category is not None
    category.name = "Nombre viejo"
    await db_session.flush()

    result = await seed_taxonomy(db_session, taxonomy)

    assert result == SeedResult(inserted=0, updated=1, unchanged=EXPECTED_KEYS - 1)
    await db_session.refresh(category)
    assert category.name == "Cómputo"


async def test_seed_taxonomy__parent_links_match_the_spec(db_session: AsyncSession) -> None:
    taxonomy = load_taxonomy()

    await seed_taxonomy(db_session, taxonomy)

    catalog = await _catalog(db_session)
    for row in taxonomy.rows():
        if row.parent_code is None:
            continue
        assert row.parent_code in catalog, row.code
        assert catalog[row.code]["parent_code"] == row.parent_code, row.code
        assert catalog[row.code]["parent_code"] in catalog, row.code


async def test_seed_flow__rejects_an_invalid_key_before_writing(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    invalid = REPO_ROOT / "seeds" / "taxonomy.yaml"
    text = invalid.read_text(encoding="utf-8").replace("CMP:LAP", "CMP:OAP", 1)
    invalid_copy = tmp_path / "taxonomy.yaml"
    invalid_copy.write_text(text, encoding="utf-8")

    with pytest.raises(InvalidTaxonomyKey) as exc_info:
        load_taxonomy(invalid_copy)

    assert exc_info.value.code == "INVALID_SUBCAT"
    assert await _category_count(db_session) == 0


# --- CLI real (`python -m tianguis.db.seed`) sobre una base temporal ---------


async def _create_database(admin_dsn: str, name: str) -> None:
    connection = await asyncpg.connect(admin_dsn)
    try:
        await connection.execute(f'CREATE DATABASE "{name}"')
    finally:
        await connection.close()


async def _drop_database(admin_dsn: str, name: str) -> None:
    connection = await asyncpg.connect(admin_dsn)
    try:
        await connection.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    finally:
        await connection.close()


async def _count_rows(dsn: str) -> int:
    connection = await asyncpg.connect(dsn)
    try:
        value: int = await connection.fetchval("SELECT count(*) FROM categories")
    finally:
        await connection.close()
    return value


def _temporary_database_urls(admin_dsn: str, name: str) -> tuple[str, str]:
    """Devuelve ``(dsn_asyncpg_para_cli, dsn_asyncpg_para_asyncpg)``."""
    url = make_url(admin_dsn).set(database=name)
    async_url = url.set(drivername="postgresql+asyncpg").render_as_string(hide_password=False)
    plain_url = url.set(drivername="postgresql").render_as_string(hide_password=False)
    return async_url, plain_url


def _upgrade_database(dsn: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", dsn.replace("%", "%%"))
    command.upgrade(config, "head")


def _run_seed_cli(dsn: str, *, file: str | None = None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["TIANGUIS_DATABASE_URL"] = dsn
    command = [sys.executable, "-m", "tianguis.db.seed"]
    if file is not None:
        command += ["--file", file]
    return subprocess.run(  # noqa: S603 (argumentos controlados por el test)
        command,
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_seed_cli__runs_twice_idempotently_on_a_fresh_database(postgres_dsn: str) -> None:
    name = f"tianguis_seed_cli_{uuid.uuid4().hex[:12]}"
    async_url, plain_url = _temporary_database_urls(postgres_dsn, name)
    asyncio.run(_create_database(postgres_dsn, name))
    try:
        _upgrade_database(async_url)

        first = _run_seed_cli(async_url)
        second = _run_seed_cli(async_url)

        assert first.returncode == 0, first.stderr
        assert first.stdout.strip() == "taxonomy seed: inserted=52 updated=0 unchanged=0"
        assert second.returncode == 0, second.stderr
        assert second.stdout.strip() == "taxonomy seed: inserted=0 updated=0 unchanged=52"
        assert asyncio.run(_count_rows(plain_url)) == EXPECTED_KEYS
    finally:
        asyncio.run(_drop_database(postgres_dsn, name))


def test_seed_cli__reports_invalid_taxonomy_without_traceback(tmp_path: Path) -> None:
    """El CLI real falla limpio (código 1, sin traceback) ante una clave inválida."""
    invalid = tmp_path / "taxonomy.yaml"
    invalid.write_text(
        "version: 1\n"
        "categories:\n"
        "  - code: CM\n"
        "    name: Cómputo\n"
        "    description: clave inválida a propósito\n",
        encoding="utf-8",
    )

    result = _run_seed_cli("postgresql+asyncpg://u:p@localhost:1/db", file=str(invalid))

    assert result.returncode == 1
    assert "taxonomy seed: error=" in result.stderr
    assert "Traceback" not in result.stderr
