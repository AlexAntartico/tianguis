"""Integración de la caché de taxonomía contra Postgres y Redis reales.

Ejercicio de punta a punta del flujo de la Fase 2 (plan D7): el CLI del seed
(``make seed``) invalida la caché en Redis tras sembrar, y ``TaxonomyCache``
hace read-through desde Postgres real.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import asyncpg
import pytest
import redis.asyncio as redis_async
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url

from tianguis.config import Settings
from tianguis.db.cache import CACHE_KEY, TaxonomyCache
from tianguis.db.session import build_engine, build_sessionmaker

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_KEYS = 52


def _temporary_database_urls(postgres_dsn: str, name: str) -> tuple[str, str]:
    """URLs (asyncpg y plana) de una base temporal a partir del DSN del contenedor."""
    url = make_url(postgres_dsn)
    plain = f"postgresql://{url.username}:{url.password}@{url.host}:{url.port}/{name}"
    async_url = f"postgresql+asyncpg://{url.username}:{url.password}@{url.host}:{url.port}/{name}"
    return async_url, plain


async def _create_database(postgres_dsn: str, name: str) -> None:
    connection = await asyncpg.connect(postgres_dsn)
    try:
        await connection.execute(f'CREATE DATABASE "{name}"')
    finally:
        await connection.close()


async def _drop_database(postgres_dsn: str, name: str) -> None:
    connection = await asyncpg.connect(postgres_dsn)
    try:
        await connection.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = $1 AND pid <> pg_backend_pid()",
            name,
        )
        await connection.execute(f'DROP DATABASE IF EXISTS "{name}"')
    finally:
        await connection.close()


def _upgrade_database(dsn: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", dsn.replace("%", "%%"))
    command.upgrade(config, "head")


def _run_seed_cli(
    dsn: str, redis_url: str, *, file: str | None = None
) -> subprocess.CompletedProcess[str]:
    """Corre el CLI real del seed con invalidación de caché (flujo ``make seed``)."""
    env = os.environ.copy()
    env["TIANGUIS_DATABASE_URL"] = dsn
    cli = [sys.executable, "-m", "tianguis.db.seed", "--redis-url", redis_url]
    if file is not None:
        cli += ["--file", file]
    return subprocess.run(  # noqa: S603 (argumentos controlados por el test)
        cli,
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


@contextmanager
def _temporary_migrated_database(postgres_dsn: str) -> Iterator[str]:
    """Base temporal migrada; se destruye al salir."""
    name = f"tianguis_cache_{uuid.uuid4().hex[:12]}"
    async_url, _plain_url = _temporary_database_urls(postgres_dsn, name)
    asyncio.run(_create_database(postgres_dsn, name))
    try:
        _upgrade_database(async_url)
        yield async_url
    finally:
        asyncio.run(_drop_database(postgres_dsn, name))


async def _build_cache(async_url: str, redis: redis_async.Redis) -> TaxonomyCache:
    """Construye el cache con un engine propio sobre la base temporal."""
    engine = build_engine(async_url)
    try:
        settings = Settings(_env_file=None)
        return TaxonomyCache(
            redis,
            build_sessionmaker(engine),
            ttl_seconds=settings.taxonomy_cache_ttl_seconds,
        )
    finally:
        # el engine se desecha: la sesión del cache solo vive durante cada llamada
        await engine.dispose()


def test_seed_cli__invalidates_taxonomy_cache_and_cache_reads_through(
    postgres_dsn: str, redis_address: tuple[str, int]
) -> None:
    """Flujo D7 completo: seed real → caché llena → seed invalida → recarga."""
    redis_host, redis_port = redis_address
    redis_url = f"redis://{redis_host}:{redis_port}/0"

    with _temporary_migrated_database(postgres_dsn) as async_url:
        # 0) Redis es compartido entre pruebas: garantiza que la llave de la
        #    caché no exista para que la invalidación del primer seed sea 0.
        asyncio.run(_delete_cache_key(redis_url))

        # 1) Primer seed real: la caché no existe → deleted_keys=0.
        first = _run_seed_cli(async_url, redis_url)
        assert first.returncode == 0, first.stderr
        assert "taxonomy cache: deleted_keys=0" in first.stdout, first.stdout

        asyncio.run(
            _exercise_read_through_and_invalidation(async_url, redis_url, redis_host, redis_port)
        )


async def _delete_cache_key(redis_url: str) -> None:
    """Borra la llave de la caché del Redis compartido entre pruebas."""
    redis = redis_async.Redis.from_url(redis_url, decode_responses=True)
    try:
        await redis.delete(CACHE_KEY)
    finally:
        await redis.aclose()


async def _exercise_read_through_and_invalidation(
    async_url: str, redis_url: str, redis_host: str, redis_port: int
) -> None:
    """Pasos 2 a 5 del flujo D7 dentro de un loop propio."""
    redis = redis_async.Redis(host=redis_host, port=redis_port, decode_responses=True)
    try:
        await redis.flushdb()
        cache = await _build_cache(async_url, redis)

        # 2) Read-through: la primera lectura llena Redis desde Postgres.
        entries = await cache.list_all()
        assert len(entries) == EXPECTED_KEYS
        keys = [entry["code"] for entry in entries]
        assert keys == sorted(keys)
        assert "CMP" in keys
        assert "CMP:LAP" in keys

        assert await redis.exists(CACHE_KEY)
        ttl = await redis.ttl(CACHE_KEY)
        assert 0 < ttl <= Settings(_env_file=None).taxonomy_cache_ttl_seconds

        # 3) La segunda lectura sale de la caché (mismo contenido).
        assert await cache.list_all() == entries

        # 4) Segundo seed real: la llave existe → deleted_keys=1 y desaparece.
        second = _run_seed_cli(async_url, redis_url)
        assert second.returncode == 0, second.stderr
        assert "taxonomy cache: deleted_keys=1" in second.stdout, second.stdout
        assert not await redis.exists(CACHE_KEY)

        # 5) Nueva lectura: read-through de nuevo, mismo contenido.
        assert await cache.list_all() == entries
    finally:
        await redis.aclose()


async def _exercise_list_children(async_url: str, redis_host: str, redis_port: int) -> None:
    """Cuerpo async del test de ``list_children``."""
    redis = redis_async.Redis(host=redis_host, port=redis_port, decode_responses=True)
    try:
        await redis.flushdb()
        cache = await _build_cache(async_url, redis)
        children = await cache.list_children("CMP")

        assert children
        assert all(entry["parent_code"] == "CMP" for entry in children)
        assert all(":" in entry["code"] for entry in children)
        assert await cache.list_children("ZZZ") == []
    finally:
        await redis.flushdb()
        await redis.aclose()


def test_taxonomy_cache__list_children_against_real_services(
    postgres_dsn: str, redis_address: tuple[str, int]
) -> None:
    """``list_children`` filtra por padre sobre Postgres y Redis reales."""
    redis_host, redis_port = redis_address
    redis_url = f"redis://{redis_host}:{redis_port}/0"

    with _temporary_migrated_database(postgres_dsn) as async_url:
        seeded = _run_seed_cli(async_url, redis_url)
        assert seeded.returncode == 0, seeded.stderr

        asyncio.run(_exercise_list_children(async_url, redis_host, redis_port))
