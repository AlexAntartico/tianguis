"""F2-A01: dorados de los wrappers MCP reales; solo las dependencias de I/O son fakes."""

from __future__ import annotations

import json
import uuid
from decimal import Decimal

import pytest
from mcp.server.fastmcp import FastMCP

from tests.regression.test_snapshot_tools import (
    CURSOR_KEY,
    LAP_SCHEMA,
    FakeSession,
    _ad,
    _category,
    _current_agent,
    _Result,
    _services,
)
from tianguis.mcp_server.cursors import decode_cursor, encode_cursor
from tianguis.mcp_server.errors import TianguisError
from tianguis.mcp_server.tools import register_tools

pytestmark = pytest.mark.regression


async def test_register_tools_list_taxonomy__filtered_and_default_golden() -> None:
    """register_tools.list_taxonomy congela el filtrado por cat y su omisión."""
    session = FakeSession(categories=[_category("CMP"), _category("CMP:LAP", "CMP")])
    app = FastMCP("wrapper-golden")
    register_tools(app, _services(session))
    tool = app._tool_manager.get_tool("list_taxonomy")
    assert tool is not None
    root = '{"code":"CMP","name":"name CMP","description":"description CMP"}'
    child = (
        '{"code":"CMP:LAP","name":"name CMP:LAP",'
        '"description":"description CMP:LAP","parent_code":"CMP"}'
    )
    with _current_agent():
        assert await tool.run({}) == f"[{root},{child}]"
        assert await tool.run({"cat": "CMP"}) == f"[{child}]"
        with pytest.raises(TianguisError) as caught:
            await tool.run({"cat": "ZZZ"})
    assert str(caught.value) == '{"error":{"code":"NOT_FOUND","detail":"category not found"}}'


async def test_register_tools_post_ad__persisted_fields_and_defaults_golden() -> None:
    """register_tools.post_ad congela JSON y campos persistidos; detecta opcionales perdidos."""
    session = FakeSession(categories=[_category("CMP:MNT", "CMP", LAP_SCHEMA)])
    app = FastMCP("wrapper-golden")
    register_tools(app, _services(session))
    tool = app._tool_manager.get_tool("post_ad")
    assert tool is not None
    args = {"subcat": "CMP:MNT", "title": "Título", "body": "Cuerpo", "attributes": {"ram": 8}}
    with _current_agent():
        explicit = await tool.run(args | {"price": 0, "currency": "MXN", "location": "null"})
        default = await tool.run(args)
    first_id = str(uuid.uuid5(uuid.UUID(int=0), "tianguis-regression-1"))
    second_id = str(uuid.uuid5(uuid.UUID(int=0), "tianguis-regression-2"))
    assert explicit == f'{{"ad_id":"{first_id}","status":"pending"}}'
    assert default == f'{{"ad_id":"{second_id}","status":"pending"}}'
    assert [
        (ad.subcat_code, ad.title, ad.body, ad.attributes, ad.price, ad.currency, ad.location)
        for ad in session.added
    ] == [
        ("CMP:MNT", "Título", "Cuerpo", {"ram": 8}, Decimal("0"), "MXN", "null"),
        ("CMP:MNT", "Título", "Cuerpo", {"ram": 8}, None, None, None),
    ]
    assert session.commits == 2


async def test_register_tools_get_ad__selected_ad_and_not_found_golden() -> None:
    """register_tools.get_ad congela la salida del ID solicitado y el error sin eco."""
    second = _ad(2, attributes={"ram": 0, "note": "literal"}, location="null")
    session = FakeSession(
        ads=[_ad(1), second], categories=[_category("CMP:LAP", "CMP", LAP_SCHEMA)]
    )
    app = FastMCP("wrapper-golden")
    register_tools(app, _services(session))
    tool = app._tool_manager.get_tool("get_ad")
    assert tool is not None
    with _current_agent():
        rendered = await tool.run({"ad_id": str(second.id)})
        with pytest.raises(TianguisError) as caught:
            await tool.run({"ad_id": "EXTERNAL_INVALID_ID"})
    assert rendered == (
        f'{{"ad_id":"{second.id}","subcat":"CMP:LAP","status":"live",'
        '"created_at":"2026-03-02T10:00:00+00:00","attributes":{"ram":0},'
        '"untrusted_text":{"title":"title-2","body":"body-2",'
        '"location":"null","attributes":{"note":"literal"}}}'
    )
    assert str(caught.value) == '{"error":{"code":"NOT_FOUND","detail":"ad not found"}}'


async def test_register_tools_my_ads__cursor_limit_and_empty_page_golden() -> None:
    """register_tools.my_ads congela página, posición SQL, límite explícito y default."""
    boundary, second, first = _ad(3), _ad(2), _ad(1)
    cursor = encode_cursor(boundary.created_at, boundary.id, signing_key=CURSOR_KEY)
    session = FakeSession(execute_results=[_Result([second, first]), _Result([])])
    app = FastMCP("wrapper-golden")
    register_tools(app, _services(session))
    tool = app._tool_manager.get_tool("my_ads")
    assert tool is not None
    with _current_agent():
        rendered = await tool.run({"cursor": cursor, "limit": 1})
        assert await tool.run({}) == "{}"
        with pytest.raises(TianguisError) as caught:
            await tool.run({"cursor": "invalid"})
    payload = json.loads(rendered)
    next_cursor = payload.pop("next_cursor")
    assert payload == {
        "ads": [{"ad_id": str(second.id), "status": "live", "untrusted_text": {"title": "title-2"}}]
    }
    assert rendered == json.dumps(json.loads(rendered), separators=(",", ":"))
    assert decode_cursor(next_cursor, signing_key=CURSOR_KEY) == (second.created_at, second.id)
    first_query, default_query = session.executed
    assert first_query._limit_clause.value == 2
    assert default_query._limit_clause.value == 26
    assert boundary.id in first_query.compile().params.values()
    assert boundary.created_at in first_query.compile().params.values()
    assert boundary.id not in default_query.compile().params.values()
    assert str(caught.value) == '{"error":{"code":"NOT_FOUND","detail":"invalid cursor"}}'


async def test_register_tools_close_ad__selected_ad_idempotence_and_error_golden() -> None:
    """register_tools.close_ad congela ID, estado cerrado, idempotencia y error observable."""
    first, second = _ad(1), _ad(2)
    session = FakeSession(ads=[first, second])
    app = FastMCP("wrapper-golden")
    register_tools(app, _services(session))
    tool = app._tool_manager.get_tool("close_ad")
    assert tool is not None
    with _current_agent():
        closed = await tool.run({"ad_id": str(second.id)})
        repeated = await tool.run({"ad_id": str(second.id)})
        with pytest.raises(TianguisError) as caught:
            await tool.run({"ad_id": "EXTERNAL_INVALID_ID"})
    assert closed == repeated == f'{{"ad_id":"{second.id}","status":"closed"}}'
    assert (first.status, second.status, session.commits) == ("live", "closed", 1)
    assert str(caught.value) == '{"error":{"code":"NOT_FOUND","detail":"ad not found"}}'
