"""Pruebas unitarias del cliente MCP de prueba y su fábrica (transporte en memoria).

Cubre :func:`build_test_app`, la herramienta ``echo`` y los métodos públicos de
:class:`MCPTestClient`. No usa red, puertos ni DB: el transporte en memoria del
SDK cumple la definición de prueba unitaria (dependencias externas simuladas).
"""

from __future__ import annotations

import pytest
from mcp.types import TextContent

from tests.integration.mcp_test_client import TEST_TOOL_NAME, MCPTestClient, build_test_app
from tianguis.mcp_server.app import create_app

pytestmark = pytest.mark.unit


def test_build_test_app__wraps_real_create_app_with_single_test_tool() -> None:
    app = build_test_app()

    assert app.name == create_app().name  # misma fábrica real (create_app)
    assert app.settings.streamable_http_path == "/mcp"


async def test_build_test_app__registers_echo_plus_fase2_tools() -> None:
    """Desde la Fase 2 el app de pruebas expone test_echo + las 6 herramientas."""
    tools = await build_test_app().list_tools()

    assert sorted(tool.name for tool in tools) == [
        "close_ad",
        "get_ad",
        "list_taxonomy",
        "my_ads",
        "post_ad",
        "search_ads",
        TEST_TOOL_NAME,
    ]


async def test_echo__returns_received_text() -> None:
    # La herramienta echo (closure de build_test_app) se ejercita por su punto
    # de entrada real en las suites: una llamada MCP con MCPTestClient.
    client = MCPTestClient(build_test_app())
    result = await client.call_tool(TEST_TOOL_NAME, {"text": "eco unitario"})

    assert result.isError is False
    first = result.content[0]
    assert isinstance(first, TextContent)
    assert first.text == "eco unitario"


def test_mcp_test_client__init__keeps_reference_to_app() -> None:
    app = build_test_app()
    client = MCPTestClient(app)

    assert client.app is app


async def test_mcp_test_client__initialize_returns_server_info() -> None:
    client = MCPTestClient(build_test_app())

    initialized = await client.initialize()

    assert initialized.serverInfo.name == "tianguis"


async def test_mcp_test_client__list_tools_exposes_test_tool() -> None:
    result = await MCPTestClient(build_test_app()).list_tools()

    assert TEST_TOOL_NAME in [tool.name for tool in result.tools]


async def test_mcp_test_client__call_tool_roundtrip() -> None:
    result = await MCPTestClient(build_test_app()).call_tool(TEST_TOOL_NAME, {"text": "ida"})

    assert result.isError is False
    assert isinstance(result.content[0], TextContent)
    assert result.content[0].text == "ida"


async def test_mcp_test_client__call_tool_defaults_to_empty_arguments() -> None:
    # La herramienta exige 'text'; sin argumentos debe devolver error de la
    # herramienta (isError=True), no explotar el cliente.
    result = await MCPTestClient(build_test_app()).call_tool(TEST_TOOL_NAME)

    assert result.isError is True


async def test_mcp_test_client__session_yields_initialized_session() -> None:
    client = MCPTestClient(build_test_app())

    async with client.session() as session:
        tools = await session.list_tools()

    assert TEST_TOOL_NAME in [tool.name for tool in tools.tools]
