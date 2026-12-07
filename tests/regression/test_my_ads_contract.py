"""Dorados inline del contrato aprobado F2-04, sin actualizar snapshots ajenos."""

from __future__ import annotations

import json

import pytest

from tests.regression.test_snapshot_tools import (
    FakeSession,
    _ad,
    _current_agent,
    _Result,
    _services,
)
from tianguis.config import Settings
from tianguis.mcp_server.app import create_app
from tianguis.mcp_server.tools import my_ads_impl

pytestmark = pytest.mark.regression


async def test_my_ads__input_contract_golden() -> None:
    """register_tools: congela inputs de my_ads y close_ad aprobados en §4."""
    tools = {tool.name: tool for tool in await create_app(Settings(_env_file=None)).list_tools()}
    observed = {}
    for name in ("my_ads", "close_ad"):
        schema = tools[name].inputSchema
        observed[name] = {
            "properties": schema["properties"],
            "required": schema.get("required", []),
        }
    assert observed == {
        "my_ads": {
            "properties": {
                "cursor": {
                    "anyOf": [{"type": "string"}, {"type": "null"}],
                    "default": None,
                    "title": "Cursor",
                },
                "limit": {"default": 25, "title": "Limit", "type": "integer"},
            },
            "required": [],
        },
        "close_ad": {
            "properties": {"ad_id": {"title": "Ad Id", "type": "string"}},
            "required": ["ad_id"],
        },
    }


@pytest.mark.parametrize("status", ["pending", "live", "closed", "rejected"])
async def test_my_ads_impl__all_states_output_contract_golden(status: str) -> None:
    """my_ads_impl devuelve resumen propio de cualquier estado sin campos opcionales vacíos."""
    ad = _ad(1, status=status)
    with _current_agent():
        payload = json.loads(
            await my_ads_impl(_services(FakeSession(execute_results=[_Result([ad])])))
        )
    assert payload == {
        "ads": [{"ad_id": str(ad.id), "status": status, "untrusted_text": {"title": "title-1"}}]
    }


async def test_my_ads_impl__empty_output_contract_golden() -> None:
    """my_ads_impl sin anuncios omite ads y next_cursor según contrato compacto."""
    with _current_agent():
        payload = await my_ads_impl(_services(FakeSession(execute_results=[_Result([])])))
    assert payload == "{}"
