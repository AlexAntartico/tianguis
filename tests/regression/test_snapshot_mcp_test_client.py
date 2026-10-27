"""Snapshots de regresión del cliente MCP de prueba (infraestructura de tests).

Congela la salida observable de ``MCPTestClient``/``build_test_app`` para
detectar cambios accidentales en la herramienta de prueba o en el cliente.
"""

from __future__ import annotations

import pytest
from syrupy.assertion import SnapshotAssertion

from tests.integration.mcp_test_client import TEST_TOOL_NAME, MCPTestClient, build_test_app
from tests.support import canonical_json

pytestmark = pytest.mark.regression


async def test_mcp_test_client__list_tools_snapshot(snapshot: SnapshotAssertion) -> None:
    result = await MCPTestClient(build_test_app()).list_tools()

    observable = {
        "tools": [{"name": tool.name, "description": tool.description} for tool in result.tools],
    }

    assert canonical_json(observable) == snapshot


async def test_mcp_test_client__call_tool_snapshot(snapshot: SnapshotAssertion) -> None:
    result = await MCPTestClient(build_test_app()).call_tool(
        TEST_TOOL_NAME, {"text": "caso dorado"}
    )

    observable = {
        "is_error": result.isError,
        "content_types": [type(item).__name__ for item in result.content],
        "text": getattr(result.content[0], "text", None),
    }

    assert canonical_json(observable) == snapshot


def test_build_test_app__app_identity_snapshot(snapshot: SnapshotAssertion) -> None:
    app = build_test_app()

    observable = {
        "name": app.name,
        "tool_registered": TEST_TOOL_NAME,
        "transport": app.settings.streamable_http_path,
    }

    assert canonical_json(observable) == snapshot


async def test_mcp_test_client__initialize_snapshot(snapshot: SnapshotAssertion) -> None:
    """Salida observable del método ``initialize`` del wrapper (caso dorado)."""
    initialized = await MCPTestClient(build_test_app()).initialize()

    capabilities = initialized.capabilities.model_dump(exclude_none=True)
    observable = {
        "server": initialized.serverInfo.name,
        "protocol_version": initialized.protocolVersion,
        "capabilities": sorted(capabilities),
    }

    assert canonical_json(observable) == snapshot
