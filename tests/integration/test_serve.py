"""Integración REAL de serve.main por SUBPROCESO (F2-05, parte 2).

``test_serve_main__real_entrypoint`` lanza el CLI REAL
``python -m tianguis.mcp_server.serve --host 127.0.0.1 --port <libre>`` como
subprocess (env con la base temporal migrada+sembrada y Redis de pruebas),
espera el puerto con un loop de connect y ejercita de punta a punta con el
CLIENTE SDK OFICIAL: ``initialize`` → ``list_tools`` (6 herramientas) →
``list_taxonomy(cat="CMP")`` (6 hijas). Las líneas de log del subprocess
(``configure_logging`` activo dentro de ``serve.main``) son JSON en stdout y
NO contienen el token usado ni su hash. Cubre
:func:`tianguis.mcp_server.serve.main` de punta a punta.
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from typing import Any

import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from mcp.types import Implementation
from sqlalchemy.ext.asyncio import async_sessionmaker

from tests.integration.test_tools import (
    REPO_ROOT,
    _run_seed_cli,
    _temporary_migrated_database,
)
from tianguis.db.repositories import AgentsRepository
from tianguis.db.session import build_engine
from tianguis.mcp_server.auth import hash_token, new_agent_token

pytestmark = pytest.mark.integration

#: Pepper sintético del módulo (coincide con el env del subprocess).
PEPPER = "serve-integration-pepper"

#: Las 6 herramientas del contrato §4 (ver docs/ARCHITECTURE.md §4).
EXPECTED_TOOLS = frozenset(
    {"close_ad", "get_ad", "list_taxonomy", "my_ads", "post_ad", "search_ads"}
)


def _free_port() -> int:
    """Puerto TCP libre en 127.0.0.1: bind efímero y close (patrón F2-01)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_port(port: int, timeout: float = 30.0) -> None:
    """Espera a que serve.main acepte conexiones en el puerto (loop de connect)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise AssertionError(f"serve.main no atendió el puerto {port} en {timeout}s")


async def _create_agent_before_serve(async_url: str, token: str) -> None:
    """Emite el agente en la base ANTES de arrancar el subprocess.

    Como ``issue_token``: solo el ``token_hash`` (con el pepper del env)
    llega a la base; el token crudo viaja después en el header Bearer.
    """
    engine = build_engine(async_url)
    try:
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as session, session.begin():
            await AgentsRepository(session).create(
                display_name="agent-serve-main",
                token_hash=hash_token(token, pepper=PEPPER),
            )
    finally:
        await engine.dispose()


async def _client_flow(url: str, token: str) -> tuple[str, list[str], list[Any]]:
    """initialize → list_tools → list_taxonomy(cat="CMP") con el cliente SDK real."""
    headers = {"Authorization": f"Bearer {token}"}
    async with (
        streamablehttp_client(url, headers=headers) as (read, write, _session_id),
        ClientSession(
            read, write, client_info=Implementation(name="it-serve", version="1")
        ) as session,
    ):
        initialized = await session.initialize()
        tools = await session.list_tools()
        result = await session.call_tool("list_taxonomy", {"cat": "CMP"})
        text = result.content[0].text if result.content else ""
        assert result.isError is False, text
        return initialized.serverInfo.name, [tool.name for tool in tools.tools], json.loads(text)


@pytest.fixture(scope="module")
def serve_services(postgres_dsn: str, redis_address: tuple[str, int]) -> Iterator[str]:
    """URL de la base temporal (migrada + seed real por CLI) para el subprocess."""
    redis_host, redis_port = redis_address
    redis_url = f"redis://{redis_host}:{redis_port}/0"
    with _temporary_migrated_database(postgres_dsn) as async_url:
        seeded = _run_seed_cli(async_url, redis_url)
        assert seeded.returncode == 0, seeded.stderr
        yield async_url


def test_serve_main__real_entrypoint(serve_services: str, redis_address: tuple[str, int]) -> None:
    """serve.main de punta a punta: CLI real en subprocess + cliente SDK real.

    Lanza ``<venv>/bin/python -m tianguis.mcp_server.serve --host 127.0.0.1
    --port <libre>`` con ``TIANGUIS_DATABASE_URL``/``TIANGUIS_REDIS_URL``
    apuntando a la base temporal migrada+sembrada (la URL asyncpg, patrón del
    wrapper del seed) y stdout/stderr a pipes. El cliente SDK hace
    ``initialize`` → ``list_tools`` (6 herramientas) → ``list_taxonomy`` con
    ``cat="CMP"`` (6 hijas). Al terminar (terminate/wait) las líneas de log
    acumuladas en stdout son JSON (``configure_logging`` activo en
    ``serve.main``) y NINGUNA línea contiene el token usado ni su hash
    (grep). ``sys.executable`` ES el ``.venv/bin/python`` del runner estándar.
    """
    async_url = serve_services
    redis_host, redis_port = redis_address
    redis_url = f"redis://{redis_host}:{redis_port}/0"
    token = new_agent_token()
    token_hash = hash_token(token, pepper=PEPPER)
    asyncio.run(_create_agent_before_serve(async_url, token))

    port = _free_port()
    env = os.environ.copy()
    env["TIANGUIS_DATABASE_URL"] = async_url
    env["TIANGUIS_REDIS_URL"] = redis_url
    env["TIANGUIS_TOKEN_PEPPER"] = PEPPER
    env["TIANGUIS_CURSOR_SIGNING_KEY"] = "serve-integration-cursor-key"
    # stdout del subprocess a pipe: sin PYTHONUNBUFFERED el buffer de bloques
    # perdería las líneas de structlog al SIGTERM (sin flush).
    env["PYTHONUNBUFFERED"] = "1"
    proc = subprocess.Popen(  # noqa: S603 (argumentos controlados por el test)
        [
            sys.executable,
            "-m",
            "tianguis.mcp_server.serve",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        cwd=REPO_ROOT,
        text=True,
    )
    try:
        _wait_port(port)
        server_name, tool_names, taxonomy = asyncio.run(
            _client_flow(f"http://127.0.0.1:{port}/mcp", token)
        )
        assert server_name == "tianguis"
        assert set(tool_names) == EXPECTED_TOOLS
        assert len(tool_names) == 6
        assert len(taxonomy) == 6
        assert all(entry["code"].startswith("CMP:") for entry in taxonomy)
    finally:
        proc.terminate()
        out, err = proc.communicate(timeout=15)

    # Logs de serve.main: JSON en stdout y sin token/hash (grep del veredicto).
    lines = [line for line in out.splitlines() if line.strip()]
    assert lines, "sin líneas de log en stdout del subprocess"
    events = [json.loads(line) for line in lines]  # TODAS las líneas parsean como JSON
    assert any(
        event.get("event") == "tool_call" and event.get("result") == "ok" for event in events
    ), lines
    combined = out + err
    assert token not in combined
    assert token_hash not in combined
    assert token_hash[:16] not in combined
    assert PEPPER not in combined
    assert "postgresql://" not in combined


@pytest.mark.parametrize("env_name", ["production", "staging"])
def test_serve_main__fails_without_secrets_in_strict_env_and_never_leaks_stderr(
    env_name: str,
) -> None:
    """F-02: arrancar el servidor en production/staging sin secretos sale != 0 sin fugas."""
    leaked_marker = "cambia-este-secreto-super-sensible-que-jamas-debe-salir"
    short_marker = "mi-llave-corta-12345"
    env = {
        "PATH": os.environ.get("PATH", ""),
        "TIANGUIS_ENVIRONMENT": env_name,
        "TIANGUIS_TOKEN_PEPPER": leaked_marker,
        "TIANGUIS_CURSOR_SIGNING_KEY": short_marker,
        "TIANGUIS_JEV_API_KEY": "",
        # TIANGUIS_DEEPSEEK_API_KEY omitida (usa default dev-only-*)
    }

    for module in ("tianguis.mcp_server.serve", "tianguis.mcp_server.app"):
        cmd = (
            [sys.executable, "-m", module]
            if module.endswith(".serve")
            else [sys.executable, "-c", "from tianguis.mcp_server.app import main; main()"]
        )
        proc = subprocess.run(  # noqa: S603 (comando fijo controlado por el test)
            cmd,
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert proc.returncode != 0, f"{module} arrancó en {env_name} sin secretos válidos"
        combined = proc.stdout + proc.stderr
        assert "TIANGUIS_TOKEN_PEPPER" in combined
        assert "TIANGUIS_CURSOR_SIGNING_KEY" in combined
        assert "TIANGUIS_JEV_API_KEY" in combined
        assert "TIANGUIS_DEEPSEEK_API_KEY" in combined
        assert leaked_marker not in combined
        assert short_marker not in combined
        assert "dev-only-" not in combined
