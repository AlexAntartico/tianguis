"""Snapshot de regresión de los metadatos observables del servidor MCP."""

from __future__ import annotations

import pytest
from syrupy.assertion import SnapshotAssertion

from tests.support import canonical_json
from tianguis.config import Settings
from tianguis.mcp_server.app import create_app

pytestmark = pytest.mark.regression


async def test_create_app__server_metadata_snapshot(snapshot: SnapshotAssertion) -> None:
    app = create_app(Settings(_env_file=None))
    tools = await app.list_tools()

    observable = {
        "name": app.name,
        "transport": {
            "host": app.settings.host,
            "port": app.settings.port,
            "stateless_http": app.settings.stateless_http,
            "json_response": app.settings.json_response,
            "streamable_http_path": app.settings.streamable_http_path,
        },
        "tools": [tool.name for tool in tools],
    }

    assert canonical_json(observable) == snapshot
