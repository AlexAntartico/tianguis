"""Contrato aprobado F2-04: my_ads paginado y close_ad unitario."""

from __future__ import annotations

import pytest

from tianguis.config import Settings
from tianguis.mcp_server.app import create_app

pytestmark = pytest.mark.unit


async def test_register_tools__my_ads_contract_schema() -> None:
    """register_tools publica cursor/limit opcionales y close_ad conserva ad_id requerido."""
    tools = {tool.name: tool for tool in await create_app(Settings(_env_file=None)).list_tools()}
    mine = tools["my_ads"].inputSchema
    close = tools["close_ad"].inputSchema

    assert set(mine["properties"]) == {"cursor", "limit"}
    assert mine.get("required", []) == []
    assert mine["properties"]["cursor"]["default"] is None
    assert mine["properties"]["limit"]["default"] == 25
    assert mine["properties"]["limit"]["type"] == "integer"
    assert set(close["properties"]) == {"ad_id"}
    assert close["required"] == ["ad_id"]
    assert close["properties"]["ad_id"]["type"] == "string"
