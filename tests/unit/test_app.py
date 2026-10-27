"""Pruebas unitarias de la fábrica de servidor MCP (:func:`create_app`)."""

from __future__ import annotations

import pytest
from mcp.server.fastmcp import FastMCP

from tianguis.config import Settings, get_settings
from tianguis.mcp_server.app import create_app

pytestmark = pytest.mark.unit


def _settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_create_app__returns_fastmcp_with_configured_name() -> None:
    app = create_app(_settings(app_name="tianguis-pruebas"))

    assert isinstance(app, FastMCP)
    assert app.name == "tianguis-pruebas"


def test_create_app__wires_transport_settings() -> None:
    app = create_app(
        _settings(
            # 192.0.2.0/24 (TEST-NET-1) evita "bind to all interfaces" incluso en tests.
            mcp_host="192.0.2.10",
            mcp_port=9090,
            mcp_stateless_http=True,
            mcp_json_response=True,
        )
    )

    assert app.settings.host == "192.0.2.10"
    assert app.settings.port == 9090
    assert app.settings.stateless_http is True
    assert app.settings.json_response is True


async def test_create_app__registers_no_business_tools() -> None:
    tools = await create_app(_settings()).list_tools()

    assert tools == []


def test_create_app__falls_back_to_get_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TIANGUIS_APP_NAME", "desde-entorno")
    get_settings.cache_clear()

    app = create_app()

    assert app.name == "desde-entorno"
