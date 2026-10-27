"""Pruebas de integración de la migración inicial (``0001_initial_schema``).

Ejercita ``alembic upgrade head`` → ``downgrade base`` → ``upgrade head``
contra el contenedor Postgres 16 + pgvector real. Los comandos de alembic se
invocan desde fixtures síncronos (sin loop activo, como exige
``migrations/env.py``); la inspección del esquema se hace con asyncpg.
"""

from __future__ import annotations

from pathlib import Path

import asyncpg
import pytest
from alembic import command
from alembic.config import Config

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]

EXPECTED_TABLES = ["ads", "agents", "categories", "messages", "moderation_log"]

EXPECTED_INDEXES = {
    "ix_ads_subcat_status_created": (
        "CREATE INDEX ix_ads_subcat_status_created "
        "ON public.ads USING btree (subcat_code, status, created_at DESC)"
    ),
    "ix_ads_attributes": ("CREATE INDEX ix_ads_attributes ON public.ads USING gin (attributes)"),
    "ix_messages_to_agent_created": (
        "CREATE INDEX ix_messages_to_agent_created "
        "ON public.messages USING btree (to_agent, created_at)"
    ),
}


def _alembic_config(url: str) -> Config:
    """Config de alembic con la URL async inyectada (ruta absoluta del ini)."""
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


@pytest.fixture(scope="module")
def after_first_upgrade(async_database_url: str) -> str:
    """Aplica ``upgrade head`` por primera vez (síncrono: sin loop activo)."""
    command.upgrade(_alembic_config(async_database_url), "head")
    return async_database_url


@pytest.fixture(scope="module")
def after_downgrade(after_first_upgrade: str) -> str:
    """Baja a ``base`` después de la primera subida."""
    command.downgrade(_alembic_config(after_first_upgrade), "base")
    return after_first_upgrade


@pytest.fixture(scope="module")
def after_second_upgrade(after_downgrade: str) -> str:
    """Vuelve a aplicar ``upgrade head`` tras el downgrade."""
    command.upgrade(_alembic_config(after_downgrade), "head")
    return after_downgrade


async def _table_names(conn: asyncpg.Connection) -> set[str]:
    rows = await conn.fetch("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    return {row["tablename"] for row in rows}


async def _index_defs(conn: asyncpg.Connection) -> dict[str, str]:
    rows = await conn.fetch(
        "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'"
    )
    return {row["indexname"]: row["indexdef"] for row in rows}


async def test_upgrade_head__creates_five_tables_and_vector_extension(
    postgres_dsn: str, after_first_upgrade: str
) -> None:
    conn = await asyncpg.connect(postgres_dsn)
    try:
        tables = await _table_names(conn)

        assert set(EXPECTED_TABLES) <= tables
        assert tables - set(EXPECTED_TABLES) == {"alembic_version"}

        extension = await conn.fetchval("SELECT extname FROM pg_extension WHERE extname = 'vector'")
        assert extension == "vector"
    finally:
        await conn.close()


async def test_upgrade_head__creates_the_three_required_indexes(
    postgres_dsn: str, after_first_upgrade: str
) -> None:
    conn = await asyncpg.connect(postgres_dsn)
    try:
        index_defs = await _index_defs(conn)

        assert (
            index_defs["ix_ads_subcat_status_created"]
            == (EXPECTED_INDEXES["ix_ads_subcat_status_created"])
        )
        assert index_defs["ix_ads_attributes"] == EXPECTED_INDEXES["ix_ads_attributes"]
        assert (
            index_defs["ix_messages_to_agent_created"]
            == (EXPECTED_INDEXES["ix_messages_to_agent_created"])
        )
    finally:
        await conn.close()


async def test_upgrade_head__embedding_column_has_vector_udt(
    postgres_dsn: str, after_first_upgrade: str
) -> None:
    conn = await asyncpg.connect(postgres_dsn)
    try:
        udt_name = await conn.fetchval(
            "SELECT udt_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = 'categories' "
            "AND column_name = 'embedding'"
        )
        assert udt_name == "vector"
    finally:
        await conn.close()


async def test_downgrade_base__drops_the_five_tables_and_indexes(
    postgres_dsn: str, after_downgrade: str
) -> None:
    conn = await asyncpg.connect(postgres_dsn)
    try:
        tables = await _table_names(conn)

        assert not (set(EXPECTED_TABLES) & tables)

        index_defs = await _index_defs(conn)
        assert not (set(EXPECTED_INDEXES) & set(index_defs))
    finally:
        await conn.close()


async def test_upgrade_head_again__recreates_the_five_tables(
    postgres_dsn: str, after_second_upgrade: str
) -> None:
    conn = await asyncpg.connect(postgres_dsn)
    try:
        tables = await _table_names(conn)

        assert set(EXPECTED_TABLES) <= tables

        index_defs = await _index_defs(conn)
        assert set(EXPECTED_INDEXES) <= set(index_defs)
    finally:
        await conn.close()


async def test_constraints__check_and_foreign_keys_are_enforced_against_postgres(
    postgres_dsn: str, after_second_upgrade: str
) -> None:
    """La migración manual crea el CHECK de status y las FK, y Postgres los exige.

    Todo ocurre dentro de una transacción explícita que se revierte al final
    (con ``SAVEPOINT`` anidados para los statements que deben fallar): no
    contamina el esquema ni los datos compartidos por el resto de la suite.
    """
    conn = await asyncpg.connect(postgres_dsn)
    transaction = conn.transaction()
    await transaction.start()
    try:
        constraints = {
            row["conname"]
            for row in await conn.fetch(
                "SELECT conname FROM pg_constraint "
                "WHERE conrelid IN ('ads'::regclass, 'messages'::regclass) "
                "AND contype IN ('c', 'f')"
            )
        }
        assert "ck_ads_status" in constraints
        assert "fk_ads_subcat_code_categories" in constraints
        assert "fk_messages_to_agent_agents" in constraints

        await conn.execute(
            "INSERT INTO categories (code, name, description) VALUES ('CMP', 'Cómputo', 'Hardware')"
        )
        await conn.execute(
            "INSERT INTO categories (code, parent_code, name, description) "
            "VALUES ('CMP:LAP', 'CMP', 'Laptops', 'Portátiles')"
        )
        agent_id = await conn.fetchval(
            "INSERT INTO agents (token_hash, display_name) "
            "VALUES ('hash-constraints', 'agente-de-prueba') RETURNING id"
        )

        with pytest.raises(asyncpg.CheckViolationError):
            async with conn.transaction():
                await conn.execute(
                    "INSERT INTO ads (agent_id, subcat_code, title, body, status) "
                    "VALUES ($1, 'CMP:LAP', 't', 'b', 'borrador')",
                    agent_id,
                )

        with pytest.raises(asyncpg.ForeignKeyViolationError):
            async with conn.transaction():
                await conn.execute(
                    "INSERT INTO ads (agent_id, subcat_code, title, body) "
                    "VALUES ($1, 'ZZZ:ZZZ', 't', 'b')",
                    agent_id,
                )

        assert await conn.fetchval("SELECT count(*) FROM ads") == 0
    finally:
        await transaction.rollback()
        await conn.close()
