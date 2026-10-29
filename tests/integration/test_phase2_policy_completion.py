"""Entradas reales que faltaban en la matriz de la Fase 2."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys

import pytest

from tests.integration.test_serve import (
    EXPECTED_TOOLS,
    PEPPER,
    REPO_ROOT,
    _client_flow,
    _create_agent_before_serve,
    _free_port,
    _wait_port,
    serve_services,  # noqa: F401
)
from tianguis.mcp_server.auth import hash_token, new_agent_token

pytestmark = pytest.mark.integration


def test_app_main__subprocess_real_sdk(
    serve_services: str,  # noqa: F811
    redis_address: tuple[str, int],
) -> None:
    """app.main arranca realmente uvicorn, auth y las herramientas contra DB/Redis."""
    token = new_agent_token()
    asyncio.run(_create_agent_before_serve(serve_services, token))
    port = _free_port()
    host, redis_port = redis_address
    env = os.environ.copy()
    env.update(
        TIANGUIS_DATABASE_URL=serve_services,
        TIANGUIS_REDIS_URL=f"redis://{host}:{redis_port}/0",
        TIANGUIS_TOKEN_PEPPER=PEPPER,
        TIANGUIS_CURSOR_SIGNING_KEY="policy-cursor-key",
        TIANGUIS_MCP_HOST="127.0.0.1",
        TIANGUIS_MCP_PORT=str(port),
        PYTHONUNBUFFERED="1",
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", "from tianguis.mcp_server.app import main; main()"],
        cwd=REPO_ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _wait_port(port)
        name, names, taxonomy = asyncio.run(_client_flow(f"http://127.0.0.1:{port}/mcp", token))
        assert name == "tianguis"
        assert set(names) == EXPECTED_TOOLS
        assert len(taxonomy) == 6
    finally:
        proc.terminate()
        out, err = proc.communicate(timeout=15)
    events = [json.loads(line) for line in out.splitlines() if line.strip()]
    assert any(e.get("event") == "tool_call" and e.get("result") == "ok" for e in events)
    for secret in (token, hash_token(token, pepper=PEPPER), PEPPER):
        assert secret not in out + err
