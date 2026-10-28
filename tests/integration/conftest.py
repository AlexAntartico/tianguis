"""Fixtures reutilizables de integración: contenedores reales y cliente MCP.

El cliente MCP usa el transporte **en memoria** del SDK oficial (ver
``mcp_test_client.py``): no abre puertos ni depende de red externa.

Los fixtures de contenedores requieren Docker/Podman (testcontainers). Si no hay
runtime disponible se hace ``skip`` con un motivo explícito; en CI se define
``TIANGUIS_REQUIRE_CONTAINERS=1`` para que la ausencia de runtime sea un fallo,
nunca un skip silencioso.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from mcp.server.fastmcp import FastMCP
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from tests.integration.mcp_test_client import TEST_TOOL_NAME, MCPTestClient, build_test_app
from tianguis.db.session import build_engine

#: Imagen de Postgres 16 con la extensión pgvector preinstalada.
POSTGRES_IMAGE = "pgvector/pgvector:pg16"
#: Imagen de Redis 7.
REDIS_IMAGE = "redis:7"

CONTAINER_SKIP_REASON = (
    "No hay runtime de contenedores disponible (Docker/Podman). "
    "En CI estas pruebas corren con docker:dind y TIANGUIS_REQUIRE_CONTAINERS=1."
)


def _containers_available() -> bool:
    """Comprueba si el runtime de contenedores responde (API de Docker)."""
    try:
        from docker import DockerClient

        client = DockerClient.from_env()
        try:
            return bool(client.ping())
        finally:
            client.close()
    except Exception:
        return False


CONTAINERS_AVAILABLE = _containers_available()


def _require_containers() -> None:
    """Salta el test o falla (en CI) si no hay runtime de contenedores."""
    if CONTAINERS_AVAILABLE:
        return
    if os.environ.get("TIANGUIS_REQUIRE_CONTAINERS") == "1":
        pytest.fail(
            f"{CONTAINER_SKIP_REASON} (TIANGUIS_REQUIRE_CONTAINERS=1)",
            pytrace=False,
        )
    pytest.skip(CONTAINER_SKIP_REASON)


@pytest.fixture
def mcp_app() -> FastMCP[object]:
    """Servidor FastMCP de pruebas (con la herramienta ``test_echo``)."""
    return build_test_app()


@pytest.fixture
def mcp_client(mcp_app: FastMCP[object]) -> MCPTestClient:
    """Cliente MCP de prueba conectado en memoria al servidor de pruebas."""
    return MCPTestClient(mcp_app)


@pytest.fixture
def test_tool_name() -> str:
    """Nombre de la herramienta de prueba registrada por el fixture ``mcp_app``."""
    return TEST_TOOL_NAME


@pytest.fixture(scope="session")
def postgres_container() -> Iterator[PostgresContainer]:
    """Contenedor Postgres 16 + pgvector (se reutiliza durante toda la sesión)."""
    _require_containers()
    with PostgresContainer(POSTGRES_IMAGE, driver=None) as container:
        yield container


@pytest.fixture(scope="session")
def postgres_dsn(postgres_container: PostgresContainer) -> str:
    """DSN ``postgresql://...`` (sin driver SQLAlchemy) del Postgres de pruebas."""
    return postgres_container.get_connection_url()


@pytest.fixture(scope="session")
def redis_container() -> Iterator[RedisContainer]:
    """Contenedor Redis 7 (se reutiliza durante toda la sesión)."""
    _require_containers()
    with RedisContainer(REDIS_IMAGE) as container:
        yield container


@pytest.fixture(scope="session")
def redis_address(redis_container: RedisContainer) -> tuple[str, int]:
    """Host y puerto publicados del Redis de pruebas."""
    return redis_container.get_container_host_ip(), int(redis_container.get_exposed_port(6379))


# --- Fixtures de base de datos (Fase 1: T1) ------------------------------------

#: Raíz del reposatorio (para resolver ``alembic.ini`` por ruta absoluta).
REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def async_database_url(postgres_dsn: str) -> str:
    """DSN del contenedor Postgres convertido a ``postgresql+asyncpg://...``."""
    scheme, separator, rest = postgres_dsn.partition("://")
    if not separator or scheme not in {"postgres", "postgresql"}:
        raise ValueError(f"DSN de Postgres inesperado: {postgres_dsn!r}")
    return f"postgresql+asyncpg://{rest}"


@pytest.fixture(scope="session")
def migrated_database(async_database_url: str) -> str:
    """Corre ``alembic upgrade head`` UNA vez por sesión y devuelve la URL async.

    Es síncrona a propósito: ``migrations/env.py`` ejecuta ``asyncio.run`` y no
    debe llamarse dentro de un loop de eventos activo.
    """
    cfg = AlembicConfig(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", async_database_url)
    command.upgrade(cfg, "head")
    return async_database_url


@pytest.fixture
async def db_engine(migrated_database: str) -> AsyncIterator[AsyncEngine]:
    """Engine async sobre la base de datos ya migrada (se desecha por test)."""
    engine = build_engine(migrated_database)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
async def db_session(db_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Sesión con aislamiento por test: transacción propia con rollback final.

    Los tests que escriben deben usar ``await session.flush()`` para que sus
    filas sean visibles dentro de la misma transacción.
    """
    async with db_engine.connect() as conn:
        trans = await conn.begin()
        session = AsyncSession(bind=conn, expire_on_commit=False)
        try:
            yield session
        finally:
            await session.close()
            await trans.rollback()
