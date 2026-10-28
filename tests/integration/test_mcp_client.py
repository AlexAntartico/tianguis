"""Pruebas de integración del cliente MCP de prueba (transporte en memoria)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from mcp.types import TextContent

from tests.integration.mcp_test_client import MCPTestClient
from tests.support import canonical_json
from tianguis.config import get_settings
from tianguis.mcp_server.app import create_app

pytestmark = pytest.mark.integration


async def test_mcp_client__lists_registered_tools(
    mcp_client: MCPTestClient, test_tool_name: str
) -> None:
    result = await mcp_client.list_tools()

    # Desde la Fase 2 el app de pruebas expone test_echo + las 6 herramientas.
    assert test_tool_name in [tool.name for tool in result.tools]


async def test_mcp_client__calls_tool_roundtrip(
    mcp_client: MCPTestClient, test_tool_name: str
) -> None:
    result = await mcp_client.call_tool(test_tool_name, {"text": "hola tianguis"})

    assert result.isError is False
    assert result.content
    first = result.content[0]
    assert isinstance(first, TextContent)
    assert first.text == "hola tianguis"


async def test_get_settings__create_app_uses_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TIANGUIS_APP_NAME", "tianguis-integracion")
    get_settings.cache_clear()
    try:
        client = MCPTestClient(create_app())
        initialized = await client.initialize()
    finally:
        get_settings.cache_clear()

    assert initialized.serverInfo.name == "tianguis-integracion"


async def test_canonical_json__serializes_real_mcp_tool_listing(
    mcp_client: MCPTestClient, test_tool_name: str
) -> None:
    """``canonical_json`` invocado sobre la salida real de una llamada MCP."""
    result = await mcp_client.list_tools()

    rendered = canonical_json({"tools": [tool.name for tool in result.tools]})

    assert test_tool_name in json.loads(rendered)["tools"]
    assert rendered == canonical_json(json.loads(rendered))
