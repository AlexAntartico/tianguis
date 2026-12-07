"""Integración de ``TianguisError.payload`` desde un flujo MCP REAL (F2-05).

Sigue el patrón de ``tests/integration/test_tools.py``: base temporal migrada +
seed real por CLI (subprocess), engine propio, agente creado con
``AgentsRepository`` y ``MCPTestClient`` sobre el servidor real
(``build_server``) con ``set_current_agent``.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url

from tests.integration.mcp_test_client import MCPTestClient
from tianguis.config import Settings
from tianguis.db.repositories import AgentsRepository
from tianguis.mcp_server.app import ServerComponents, build_server
from tianguis.mcp_server.auth import AgentAuth, _current_agent, set_current_agent
from tianguis.mcp_server.errors import NOT_FOUND, TianguisError
from tianguis.mcp_server.tools import get_ad_impl

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]


# --- Base temporal migrada + seed real (patrón de test_tools.py) ------------------


def _temporary_database_urls(postgres_dsn: str, name: str) -> tuple[str, str]:
    """URLs (asyncpg y planas) de una base temporal a partir del DSN del contenedor."""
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


def _run_seed_cli(dsn: str, redis_url: str) -> subprocess.CompletedProcess[str]:
    """Corre el CLI real del seed contra la base temporal (flujo ``make seed``)."""
    env = os.environ.copy()
    env["TIANGUIS_DATABASE_URL"] = dsn
    cli = [sys.executable, "-m", "tianguis.db.seed", "--redis-url", redis_url]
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
    """Base temporal migrada y sembrada; se destruye al salir."""
    name = f"tianguis_errors_{uuid.uuid4().hex[:12]}"
    async_url, _plain_url = _temporary_database_urls(postgres_dsn, name)
    asyncio.run(_create_database(postgres_dsn, name))
    try:
        _upgrade_database(async_url)
        yield async_url
    finally:
        asyncio.run(_drop_database(postgres_dsn, name))


@pytest.fixture(scope="module")
def seeded_services(postgres_dsn: str, redis_address: tuple[str, int]) -> Iterator[tuple[str, str]]:
    """URLs de la base temporal (migrada + seed real) y de Redis."""
    redis_host, redis_port = redis_address
    redis_url = f"redis://{redis_host}:{redis_port}/0"
    with _temporary_migrated_database(postgres_dsn) as async_url:
        seeded = _run_seed_cli(async_url, redis_url)
        assert seeded.returncode == 0, seeded.stderr
        yield async_url, redis_url


# --- Helpers del servidor de pruebas ----------------------------------------------


def _settings(async_url: str, redis_url: str) -> Settings:
    return Settings(
        _env_file=None,
        database_url=async_url,
        redis_url=redis_url,
        cursor_signing_key="integration-cursor-key",
    )


@asynccontextmanager
async def _components(async_url: str, redis_url: str) -> AsyncIterator[ServerComponents]:
    """Servidor real construido por ``build_server``; limpia engine/Redis al salir."""
    components = build_server(_settings(async_url, redis_url))
    try:
        yield components
    finally:
        await components.engine.dispose()
        await components.redis.aclose()


async def _create_agent(components: ServerComponents, name: str) -> AgentAuth:
    """Crea un agente con transacción propia sobre la base temporal."""
    async with components.sessionmaker() as session, session.begin():
        agent = await AgentsRepository(session).create(
            display_name=name, token_hash=uuid.uuid4().hex
        )
    return AgentAuth(
        agent_id=agent.id, display_name=agent.display_name, token_hash=agent.token_hash
    )


@asynccontextmanager
async def _agent(auth: AgentAuth) -> AsyncIterator[AgentAuth]:
    """Fija el agente autenticado en el contexto (contextvar) y lo restaura."""
    ctx = set_current_agent(auth)
    try:
        yield auth
    finally:
        # En 3.12 el Token no tiene .reset(); se restaura con la propia var.
        _current_agent.reset(ctx)


async def test_tianguiserror_payload__real_entrypoint(
    seeded_services: tuple[str, str],
) -> None:
    """Cubre ``TianguisError.payload`` desde un flujo MCP REAL (F2-05).

    Llama ``get_ad`` con un id inexistente vía el cliente MCP sobre el servidor
    real → ``isError`` con JSON estable; después captura el ``TianguisError``
    REAL llamando ``get_ad_impl`` directamente con los mismos servicios:
    ``exc.payload`` es EXACTAMENTE el JSON que recibió el cliente,
    ``error_payload`` omite los valores vacíos y no basta con que
    ``str(error)`` funcione (se verifica como JSON, no como texto).
    """
    async_url, redis_url = seeded_services
    async with (
        _components(async_url, redis_url) as components,
        _agent(await _create_agent(components, "agent-errors")),
    ):
        client = MCPTestClient(components.app)
        missing_id = str(uuid.uuid4())

        result = await client.call_tool("get_ad", {"ad_id": missing_id})
        assert result.isError is True
        client_text = result.content[0].text  # type: ignore[union-attr]
        assert "Traceback" not in client_text
        client_payload = json.loads(client_text)
        assert set(client_payload) == {"error"}

        with pytest.raises(TianguisError) as excinfo:
            await get_ad_impl(components.tools_services, ad_id=missing_id)
        exc = excinfo.value

        # La propiedad payload coincide con el JSON que recibió el cliente.
        assert exc.payload == client_payload
        assert exc.code == NOT_FOUND
        assert client_payload["error"]["code"] == NOT_FOUND

        # error_payload omite vacíos: ningún valor del error es None/""/[]/{}.
        error = exc.payload["error"]
        assert set(error) == {"code", "detail"}
        for value in error.values():
            assert value is not None
            assert value not in ("", [], {})

        # No aceptar solo que str(error) funcione: es el JSON compacto del payload.
        assert json.loads(str(exc)) == exc.payload
        assert str(exc) == json.dumps(exc.payload, separators=(",", ":"))
