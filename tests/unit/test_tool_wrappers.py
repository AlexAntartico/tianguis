"""F2-A01: ejecuta los wrappers registrados, con implementaciones reales y fakes de I/O."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import pytest
from mcp.server.fastmcp import FastMCP

from tests.unit.test_tools import (
    AGENT_ID,
    CURSOR_KEY,
    LAP_SCHEMA,
    OTHER_AGENT_ID,
    FakeResult,
    FakeSession,
    _ad,
    _category,
    _current_agent,
    _services,
)
from tianguis.mcp_server.cursors import decode_cursor, encode_cursor
from tianguis.mcp_server.errors import TianguisError
from tianguis.mcp_server.tools import register_tools

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("arguments", "expected", "error"),
    [
        ({}, ["CMP", "CMP:LAP", "SRV", "SRV:DEV"], None),
        ({"cat": "CMP"}, ["CMP:LAP"], None),
        ({"cat": "SRV"}, ["SRV:DEV"], None),
        ({"cat": "bad-input"}, [], "INVALID_CAT"),
        ({"cat": "ZZZ"}, [], "NOT_FOUND"),
    ],
)
async def test_register_tools_list_taxonomy__forwards_cat_and_defaults(
    arguments: dict[str, Any], expected: list[str], error: str | None
) -> None:
    """register_tools.list_taxonomy conserva cat/default y propaga errores de su flujo."""
    session = FakeSession(
        categories=[
            _category("CMP"),
            _category("CMP:LAP", "CMP"),
            _category("SRV"),
            _category("SRV:DEV", "SRV"),
        ]
    )
    app = FastMCP("wrapper-unit")
    register_tools(app, _services(session))
    tool = app._tool_manager.get_tool("list_taxonomy")
    assert tool is not None
    with _current_agent():
        if error:
            with pytest.raises(TianguisError) as caught:
                await tool.run(arguments)
            assert caught.value.code == error
        else:
            rows = json.loads(await tool.run(arguments))
            assert [row["code"] for row in rows] == expected


@pytest.mark.parametrize("optional", [{}, {"price": 0, "currency": "MXN", "location": "null"}])
async def test_register_tools_post_ad__forwards_every_argument_and_defaults(
    optional: dict[str, Any],
) -> None:
    """register_tools.post_ad conserva subcat/texto/atributos/opcionales hasta la escritura."""
    session = FakeSession(categories=[_category("CMP:MNT", "CMP", attr_schema=LAP_SCHEMA)])
    app = FastMCP("wrapper-unit")
    register_tools(app, _services(session))
    tool = app._tool_manager.get_tool("post_ad")
    assert tool is not None
    arguments = {
        "subcat": "CMP:MNT",
        "title": "Título explícito",
        "body": "Cuerpo literal",
        "attributes": {"ram": 16},
        **optional,
    }
    with _current_agent():
        payload = json.loads(await tool.run(arguments))
    (ad,) = session.added
    assert payload == {"ad_id": str(ad.id), "status": "pending"}
    assert (ad.agent_id, ad.subcat_code, ad.title, ad.body, ad.attributes) == (
        AGENT_ID,
        "CMP:MNT",
        "Título explícito",
        "Cuerpo literal",
        {"ram": 16},
    )
    assert ad.price == (Decimal("0") if optional else None)
    assert ad.currency == optional.get("currency")
    assert ad.location == optional.get("location")
    assert session.commits == 1


@pytest.mark.parametrize("invalid", [{"title": ""}, {"attributes": {}}, {"price": -1}])
async def test_register_tools_post_ad__propagates_validation_without_writing(
    invalid: dict[str, Any],
) -> None:
    """register_tools.post_ad llega a la validación real y no escribe entradas rechazadas."""
    session = FakeSession(categories=[_category("CMP:LAP", "CMP", attr_schema=LAP_SCHEMA)])
    app = FastMCP("wrapper-unit")
    register_tools(app, _services(session))
    tool = app._tool_manager.get_tool("post_ad")
    assert tool is not None
    with _current_agent(), pytest.raises(TianguisError) as caught:
        await tool.run(
            {"subcat": "CMP:LAP", "title": "title", "body": "body", "attributes": {"ram": 8}}
            | invalid
        )
    assert caught.value.code == "SCHEMA_VIOLATION"
    assert session.added == []
    assert session.commits == 0


@pytest.mark.parametrize("selection", ["second", "missing", "malformed"])
async def test_register_tools_get_ad__uses_requested_id_and_propagates_not_found(
    selection: str,
) -> None:
    """register_tools.get_ad lee el ID solicitado, no otro anuncio ni una constante."""
    first, second = _ad(1), _ad(2, attributes={"ram": 0, "note": "literal"})
    session = FakeSession(
        ads=[first, second], categories=[_category("CMP:LAP", "CMP", attr_schema=LAP_SCHEMA)]
    )
    app = FastMCP("wrapper-unit")
    register_tools(app, _services(session))
    tool = app._tool_manager.get_tool("get_ad")
    assert tool is not None
    ad_id = {"second": str(second.id), "missing": str(_ad(3).id), "malformed": "external-id"}[
        selection
    ]
    with _current_agent():
        if selection == "second":
            payload = json.loads(await tool.run({"ad_id": ad_id}))
            assert payload["ad_id"] == str(second.id)
            assert payload["attributes"] == {"ram": 0}
            assert payload["untrusted_text"] == {
                "title": "title-2",
                "body": "body-2",
                "attributes": {"note": "literal"},
            }
        else:
            with pytest.raises(TianguisError) as caught:
                await tool.run({"ad_id": ad_id})
            assert caught.value.payload == {
                "error": {"code": "NOT_FOUND", "detail": "ad not found"}
            }


@pytest.mark.parametrize("explicit", [False, True])
async def test_register_tools_my_ads__forwards_cursor_limit_and_defaults(explicit: bool) -> None:
    """register_tools.my_ads conserva límite/cursor en la consulta real y página resultante."""
    boundary, second, first = _ad(3), _ad(2), _ad(1)
    cursor = encode_cursor(boundary.created_at, boundary.id, signing_key=CURSOR_KEY)
    session = FakeSession(execute_results=[FakeResult([second, first])])
    app = FastMCP("wrapper-unit")
    register_tools(app, _services(session))
    tool = app._tool_manager.get_tool("my_ads")
    assert tool is not None
    with _current_agent():
        payload = json.loads(await tool.run({"cursor": cursor, "limit": 1} if explicit else {}))
    statement = session.executed[0]
    params = statement.compile().params.values()
    assert AGENT_ID in params
    assert statement._limit_clause.value == (2 if explicit else 26)
    assert [ad["ad_id"] for ad in payload["ads"]] == (
        [str(second.id)] if explicit else [str(second.id), str(first.id)]
    )
    if explicit:
        assert boundary.created_at in params
        assert boundary.id in params
        assert decode_cursor(payload["next_cursor"], signing_key=CURSOR_KEY) == (
            second.created_at,
            second.id,
        )
    else:
        assert boundary.id not in params
        assert "next_cursor" not in payload


@pytest.mark.parametrize("arguments", [{"limit": 0}, {"limit": 26}, {"cursor": "invalid"}])
async def test_register_tools_my_ads__rejects_invalid_pagination(arguments: dict[str, Any]) -> None:
    """register_tools.my_ads ejecuta el guard de límites/cursor antes del repositorio."""
    session = FakeSession()
    app = FastMCP("wrapper-unit")
    register_tools(app, _services(session))
    tool = app._tool_manager.get_tool("my_ads")
    assert tool is not None
    with _current_agent(), pytest.raises(TianguisError) as caught:
        await tool.run(arguments)
    assert caught.value.code == ("NOT_FOUND" if "cursor" in arguments else "SCHEMA_VIOLATION")
    assert session.executed == []


@pytest.mark.parametrize("status", ["pending", "live", "closed", "rejected", "foreign"])
async def test_register_tools_close_ad__uses_requested_id_and_checks_owner_status(
    status: str,
) -> None:
    """register_tools.close_ad solo cambia el anuncio pedido; conserva idempotencia/errores."""
    first = _ad(1)
    second = _ad(
        2,
        status="live" if status == "foreign" else status,
        agent_id=OTHER_AGENT_ID if status == "foreign" else AGENT_ID,
    )
    session = FakeSession(ads=[first, second])
    app = FastMCP("wrapper-unit")
    register_tools(app, _services(session))
    tool = app._tool_manager.get_tool("close_ad")
    assert tool is not None
    with _current_agent():
        if status in {"rejected", "foreign"}:
            with pytest.raises(TianguisError) as caught:
                await tool.run({"ad_id": str(second.id)})
            assert caught.value.code == "FORBIDDEN"
            assert session.commits == 0
        else:
            assert json.loads(await tool.run({"ad_id": str(second.id)})) == {
                "ad_id": str(second.id),
                "status": "closed",
            }
            assert second.status == "closed"
            assert session.commits == (0 if status == "closed" else 1)
    assert first.status == "live"


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("list_taxonomy", {}),
        ("post_ad", {"subcat": "CMP:LAP", "title": "t", "body": "b", "attributes": {}}),
        ("get_ad", {"ad_id": "external-id"}),
        ("my_ads", {}),
        ("close_ad", {"ad_id": "external-id"}),
    ],
)
async def test_register_tools_wrappers__propagate_unauthorized(
    name: str, arguments: dict[str, Any]
) -> None:
    """register_tools.list_taxonomy/post_ad/get_ad/my_ads/close_ad ejecutan require_agent."""
    session = FakeSession()
    app = FastMCP("wrapper-unit")
    register_tools(app, _services(session))
    tool = app._tool_manager.get_tool(name)
    assert tool is not None
    with pytest.raises(TianguisError) as caught:
        await tool.run(arguments)
    assert caught.value.code == "UNAUTHORIZED"
    assert session.executed == session.added == []
