"""Pruebas de integración de la migración inicial (``0001_initial_schema``).

Corrección P2b de la verificación Codex: las pruebas ya no dependen del orden.
Cada prueba asegura su propio estado con :func:`_ensure_head` (``upgrade head``
es idempotente: Alembic no hace nada si ya está en ``head``) y el ciclo completo
``upgrade → downgrade → upgrade`` vive en una única prueba autocontenida
(:func:`test_migration_cycle__upgrade_downgrade_upgrade_is_self_contained`) que
restaura ``head`` al final. Los comandos de alembic se invocan de forma síncrona
(sin loop activo, como exige ``migrations/env.py``); la inspección del esquema se
hace con asyncpg.
"""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from tianguis.db.repositories import AgentsRepository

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


async def _ensure_head(url: str) -> None:
    """Deja la base en ``head`` (no-op si ya está ahí): pruebas sin orden implícito.

    Corre en un hilo aparte porque ``migrations/env.py`` usa ``asyncio.run`` y no
    puede ejecutarse dentro del loop del test.
    """
    await asyncio.to_thread(command.upgrade, _alembic_config(url), "head")


async def _upgrade(url: str) -> None:
    """Aplica ``upgrade head`` de forma explícita (hilo aparte, sin loop activo)."""
    await asyncio.to_thread(command.upgrade, _alembic_config(url), "head")


async def _downgrade(url: str) -> None:
    """Baja a ``base`` de forma explícita (hilo aparte, sin loop activo)."""
    await asyncio.to_thread(command.downgrade, _alembic_config(url), "base")


async def _table_names(conn: asyncpg.Connection) -> set[str]:
    rows = await conn.fetch("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    return {row["tablename"] for row in rows}


async def _index_defs(conn: asyncpg.Connection) -> dict[str, str]:
    rows = await conn.fetch(
        "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'"
    )
    return {row["indexname"]: row["indexdef"] for row in rows}


async def test_upgrade_head__creates_five_tables_and_vector_extension(
    postgres_dsn: str, async_database_url: str
) -> None:
    await _ensure_head(async_database_url)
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
    postgres_dsn: str, async_database_url: str
) -> None:
    await _ensure_head(async_database_url)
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
    postgres_dsn: str, async_database_url: str
) -> None:
    await _ensure_head(async_database_url)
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


async def test_migration_cycle__upgrade_downgrade_upgrade_is_self_contained(
    postgres_dsn: str, async_database_url: str
) -> None:
    """Ciclo completo: prepara head, baja a base, verifica y restaura head.

    Sustituye a las antiguas ``after_downgrade``/``after_second_upgrade`` con
    fixtures de módulo cacheados (corrección P2b): ese diseño hacía depender el
    resultado del orden de ejecución. Aquí el estado se prepara y se restaura
    dentro de la propia prueba.
    """
    try:
        await _ensure_head(async_database_url)
        conn = await asyncpg.connect(postgres_dsn)
        try:
            tables = await _table_names(conn)
            assert set(EXPECTED_TABLES) <= tables
        finally:
            await conn.close()

        await _downgrade(async_database_url)
        conn = await asyncpg.connect(postgres_dsn)
        try:
            tables = await _table_names(conn)
            assert not (set(EXPECTED_TABLES) & tables)

            index_defs = await _index_defs(conn)
            assert not (set(EXPECTED_INDEXES) & set(index_defs))
        finally:
            await conn.close()

        await _upgrade(async_database_url)
        conn = await asyncpg.connect(postgres_dsn)
        try:
            tables = await _table_names(conn)
            assert set(EXPECTED_TABLES) <= tables

            index_defs = await _index_defs(conn)
            assert set(EXPECTED_INDEXES) <= set(index_defs)
        finally:
            await conn.close()
    finally:
        # Restaura el estado compartido pase lo que pase (orden independiente).
        await _upgrade(async_database_url)


async def test_constraints__check_and_foreign_keys_are_enforced_against_postgres(
    postgres_dsn: str, async_database_url: str
) -> None:
    """La migración manual crea el CHECK de status y las FK, y Postgres los exige.

    Todo ocurre dentro de una transacción explícita que se revierte al final
    (con ``SAVEPOINT`` anidados para los statements que deben fallar): no
    contamina el esquema ni los datos compartidos por el resto de la suite.
    """
    await _ensure_head(async_database_url)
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


async def test_upgrade_0002__enforces_primary_keys_on_all_tables_and_unique_agents_token_hash(
    postgres_dsn: str, async_database_url: str, db_engine: AsyncEngine
) -> None:
    """Cubre ``upgrade()`` de ``0002_unique_agents_token_hash.py`` contra Postgres real.

    Verifica:
    1. Todas las tablas públicas (las 5 de dominio + ``alembic_version``) tienen ``PRIMARY KEY``.
    2. ``agents`` tiene la restricción ``UNIQUE (token_hash)`` ``uq_agents_token_hash`` y su
       índice único en ``pg_indexes``.
    3. Postgres rechaza con ``UniqueViolationError`` duplicados en ``categories.code``,
       ``agents.id``, ``agents.token_hash``, ``ads.id``, ``messages.id`` y ``moderation_log.id``.
    4. ``AgentsRepository.create`` propaga ``IntegrityError`` ante un ``token_hash`` duplicado.
    """
    await _ensure_head(async_database_url)
    conn = await asyncpg.connect(postgres_dsn)
    transaction = conn.transaction()
    await transaction.start()
    try:
        pk_rows = await conn.fetch(
            "SELECT t.relname AS table_name, c.conname, pg_get_constraintdef(c.oid) AS defn "
            "FROM pg_constraint c "
            "JOIN pg_class t ON t.oid = c.conrelid "
            "JOIN pg_namespace n ON n.oid = t.relnamespace "
            "WHERE n.nspname = 'public' AND t.relkind = 'r' AND c.contype = 'p'"
        )
        pk_by_table = {row["table_name"]: (row["conname"], row["defn"]) for row in pk_rows}
        assert pk_by_table == {
            "categories": ("pk_categories", "PRIMARY KEY (code)"),
            "agents": ("pk_agents", "PRIMARY KEY (id)"),
            "ads": ("pk_ads", "PRIMARY KEY (id)"),
            "messages": ("pk_messages", "PRIMARY KEY (id)"),
            "moderation_log": ("pk_moderation_log", "PRIMARY KEY (id)"),
            "alembic_version": ("alembic_version_pkc", "PRIMARY KEY (version_num)"),
        }

        uq_rows = await conn.fetch(
            "SELECT t.relname AS table_name, c.conname, pg_get_constraintdef(c.oid) AS defn "
            "FROM pg_constraint c "
            "JOIN pg_class t ON t.oid = c.conrelid "
            "JOIN pg_namespace n ON n.oid = t.relnamespace "
            "WHERE n.nspname = 'public' AND t.relkind = 'r' AND c.contype = 'u'"
        )
        assert [(r["table_name"], r["conname"], r["defn"]) for r in uq_rows] == [
            ("agents", "uq_agents_token_hash", "UNIQUE (token_hash)")
        ]

        index_defs = await _index_defs(conn)
        assert index_defs["uq_agents_token_hash"] == (
            "CREATE UNIQUE INDEX uq_agents_token_hash ON public.agents USING btree (token_hash)"
        )

        await conn.execute(
            "INSERT INTO categories (code, name, description) "
            "VALUES ('ZPK', 'Cat PK', 'Prueba PK') ON CONFLICT DO NOTHING"
        )
        await conn.execute(
            "INSERT INTO categories (code, parent_code, name, description) "
            "VALUES ('ZPK:SUB', 'ZPK', 'Sub PK', 'Prueba PK') ON CONFLICT DO NOTHING"
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            async with conn.transaction():
                await conn.execute(
                    "INSERT INTO categories (code, name, description) VALUES ('ZPK', 'Dup', 'Dup')"
                )

        dup_hash = f"hash-uq-{uuid.uuid4().hex}"
        agent_a = await conn.fetchval(
            "INSERT INTO agents (token_hash, display_name) VALUES ($1, 'agente-a') RETURNING id",
            dup_hash,
        )
        agent_b = await conn.fetchval(
            "INSERT INTO agents (token_hash, display_name) VALUES ($1, 'agente-b') RETURNING id",
            f"hash-uq-{uuid.uuid4().hex}",
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            async with conn.transaction():
                await conn.execute(
                    "INSERT INTO agents (id, token_hash, display_name) VALUES ($1, $2, 'dup-id')",
                    agent_a,
                    f"hash-uq-{uuid.uuid4().hex}",
                )
        with pytest.raises(asyncpg.UniqueViolationError):
            async with conn.transaction():
                await conn.execute(
                    "INSERT INTO agents (token_hash, display_name) VALUES ($1, 'dup-hash')",
                    dup_hash,
                )

        ad_id = await conn.fetchval(
            "INSERT INTO ads (agent_id, subcat_code, title, body) "
            "VALUES ($1, 'ZPK:SUB', 'titulo', 'cuerpo') RETURNING id",
            agent_a,
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            async with conn.transaction():
                await conn.execute(
                    "INSERT INTO ads (id, agent_id, subcat_code, title, body) "
                    "VALUES ($1, $2, 'ZPK:SUB', 'dup', 'dup')",
                    ad_id,
                    agent_a,
                )

        msg_id = await conn.fetchval(
            "INSERT INTO messages (ad_id, from_agent, to_agent, body) "
            "VALUES ($1, $2, $3, 'hola') RETURNING id",
            ad_id,
            agent_b,
            agent_a,
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            async with conn.transaction():
                await conn.execute(
                    "INSERT INTO messages (id, ad_id, from_agent, to_agent, body) "
                    "VALUES ($1, $2, $3, $4, 'dup')",
                    msg_id,
                    ad_id,
                    agent_b,
                    agent_a,
                )

        mod_id = await conn.fetchval(
            "INSERT INTO moderation_log (object_type, object_id, verdict, confidence, model) "
            "VALUES ('ad', $1, 'clean', 0.99, 'jev') RETURNING id",
            ad_id,
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            async with conn.transaction():
                await conn.execute(
                    "INSERT INTO moderation_log "
                    "(id, object_type, object_id, verdict, confidence, model) "
                    "VALUES ($1, 'ad', $2, 'clean', 0.99, 'jev')",
                    mod_id,
                    ad_id,
                )
    finally:
        await transaction.rollback()
        await conn.close()

    repo_hash = f"repo-uq-{uuid.uuid4().hex}"
    async with db_engine.connect() as sa_conn:
        sa_tx = await sa_conn.begin()
        try:
            session = AsyncSession(bind=sa_conn, expire_on_commit=False)
            repo = AgentsRepository(session)
            await repo.create(display_name="primero", token_hash=repo_hash)
            with pytest.raises(IntegrityError):
                async with session.begin_nested():
                    await repo.create(display_name="duplicado", token_hash=repo_hash)
            await session.close()
        finally:
            await sa_tx.rollback()


async def test_downgrade_0002__drops_and_upgrade_restores_uq_agents_token_hash(
    postgres_dsn: str, async_database_url: str
) -> None:
    """Cubre ``downgrade()`` y ``upgrade()`` de ``0002_unique_agents_token_hash.py`` en Postgres."""
    try:
        await _ensure_head(async_database_url)
        await asyncio.to_thread(command.downgrade, _alembic_config(async_database_url), "0001")
        conn = await asyncpg.connect(postgres_dsn)
        try:
            tables = await _table_names(conn)
            assert set(EXPECTED_TABLES) <= tables
            has_uq = await conn.fetchval(
                "SELECT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_agents_token_hash')"
            )
            assert has_uq is False
        finally:
            await conn.close()

        await _upgrade(async_database_url)
        conn = await asyncpg.connect(postgres_dsn)
        try:
            has_uq_after = await conn.fetchval(
                "SELECT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_agents_token_hash')"
            )
            assert has_uq_after is True
        finally:
            await conn.close()
    finally:
        await _upgrade(async_database_url)


async def test_upgrade_0003__enforces_quarantine_and_moderation_log_extensions(
    postgres_dsn: str, async_database_url: str
) -> None:
    """Cubre ``upgrade()`` de ``0003_moderation_phase3.py`` contra Postgres real."""
    await _ensure_head(async_database_url)
    conn = await asyncpg.connect(postgres_dsn)
    transaction = conn.transaction()
    await transaction.start()
    try:
        index_defs = await _index_defs(conn)
        assert "ix_moderation_log_ad_id" in index_defs
        assert "ix_moderation_log_object_created" in index_defs
        assert "ix_moderation_log_event_stage" in index_defs
        assert "WHERE (event_id IS NOT NULL)" in index_defs["ix_moderation_log_event_stage"]

        await conn.execute(
            "INSERT INTO categories (code, name, description) "
            "VALUES ('ZMD', 'Cat Mod', 'Prueba Mod') ON CONFLICT DO NOTHING"
        )
        await conn.execute(
            "INSERT INTO categories (code, parent_code, name, description) "
            "VALUES ('ZMD:SUB', 'ZMD', 'Sub Mod', 'Prueba Mod') ON CONFLICT DO NOTHING"
        )
        agent_id = await conn.fetchval(
            "INSERT INTO agents (token_hash, display_name) VALUES ($1, 'ag-mod') RETURNING id",
            f"hash-mod-{uuid.uuid4().hex}",
        )
        # Estado 'quarantine' permitido tras migración 0003.
        ad_id = await conn.fetchval(
            "INSERT INTO ads (agent_id, subcat_code, title, body, status) "
            "VALUES ($1, 'ZMD:SUB', 't', 'b', 'quarantine') RETURNING id",
            agent_id,
        )
        assert ad_id is not None

        # Inserción en moderation_log con las columnas nuevas.
        await conn.execute(
            "INSERT INTO moderation_log "
            "(object_type, object_id, ad_id, stage, verdict, confidence, model, "
            "latency_ms, event_id, suggested_subcat) "
            "VALUES ('ad', $1, $1, 'jev_injection', 'review', 0.62, 'jev-guard-v1', "
            "45, '1700000000000-0', NULL)",
            ad_id,
        )
        # Índice único parcial (event_id, stage): rechaza duplicado del mismo evento+etapa.
        with pytest.raises(asyncpg.UniqueViolationError):
            async with conn.transaction():
                await conn.execute(
                    "INSERT INTO moderation_log "
                    "(object_type, object_id, ad_id, stage, verdict, confidence, model, "
                    "latency_ms, event_id) "
                    "VALUES ('ad', $1, $1, 'jev_injection', 'review', 0.62, 'jev-guard-v1', "
                    "45, '1700000000000-0')",
                    ad_id,
                )
        # FK ad_id → ads.id exigida por Postgres.
        with pytest.raises(asyncpg.ForeignKeyViolationError):
            async with conn.transaction():
                await conn.execute(
                    "INSERT INTO moderation_log "
                    "(object_type, object_id, ad_id, stage, verdict, confidence, model) "
                    "VALUES ('ad', $1, $1, 'jev_injection', 'allow', 0.99, 'jev-guard-v1')",
                    uuid.uuid4(),
                )
    finally:
        await transaction.rollback()
        await conn.close()


async def test_downgrade_0003__reverts_quarantine_and_moderation_log_and_upgrade_restores(
    postgres_dsn: str, async_database_url: str
) -> None:
    """Cubre ``downgrade()`` y ``upgrade()`` de ``0003_moderation_phase3.py`` en Postgres."""
    try:
        await _ensure_head(async_database_url)
        await asyncio.to_thread(command.downgrade, _alembic_config(async_database_url), "0002")
        conn = await asyncpg.connect(postgres_dsn)
        try:
            check_def = await conn.fetchval(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conname = 'ck_ads_status'"
            )
            assert "quarantine" not in check_def
            cols = {
                row["column_name"]
                for row in await conn.fetch(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = 'moderation_log'"
                )
            }
            assert "stage" not in cols
            assert "latency_ms" not in cols
            assert "ad_id" not in cols
            assert "event_id" not in cols
        finally:
            await conn.close()

        await _upgrade(async_database_url)
        conn = await asyncpg.connect(postgres_dsn)
        try:
            check_def_after = await conn.fetchval(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conname = 'ck_ads_status'"
            )
            assert "quarantine" in check_def_after
            cols_after = {
                row["column_name"]
                for row in await conn.fetch(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = 'moderation_log'"
                )
            }
            assert {"ad_id", "stage", "latency_ms", "event_id", "suggested_subcat"} <= cols_after
        finally:
            await conn.close()
    finally:
        await _upgrade(async_database_url)
