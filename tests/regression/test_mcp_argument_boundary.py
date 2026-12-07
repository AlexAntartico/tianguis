"""Golden outputs at StableJsonErrorTool.run's raw argument boundary."""

from __future__ import annotations

from typing import Any

import pytest

from tianguis.mcp_server.errors import TianguisError
from tianguis.mcp_server.tools import StableJsonErrorTool, _validate_post_input

pytestmark = pytest.mark.regression


async def test_stable_json_error_tool_run__raw_arguments_golden() -> None:
    """Freeze extra-key/coercion errors and literal optional strings, not SDK text."""

    async def post(
        attributes: dict[str, Any], price: float | None = None, location: str | None = None
    ) -> dict[str, Any]:
        return {"attributes": attributes, "price": price, "location": location}

    tool = StableJsonErrorTool.from_function(post)
    cases = [
        {"attributes": {}, "ignored": "EXTERNAL_MARKER"},
        {"attributes": "{}"},
        {"attributes": {}, "price": True},
        {"attributes": {}, "price": "12"},
        {"attributes": {}, "location": "null"},
        {"attributes": {}, "price": 0},
    ]
    observed = []
    for arguments in cases:
        try:
            observed.append(await tool.run(arguments))
        except TianguisError as exc:
            observed.append(exc.payload)
    error = {"error": {"code": "SCHEMA_VIOLATION", "detail": "invalid arguments"}}
    assert observed == [
        error,
        error,
        error,
        error,
        {"attributes": {}, "price": None, "location": "null"},
        {"attributes": {}, "price": 0.0, "location": None},
    ]


def test_validate_post_input__numeric_and_currency_error_golden() -> None:
    """Freeze errors for currency newline and NUMERIC overflow/nonfinite prices."""
    observed = []
    for overrides in [
        {"currency": "USD\n"},
        {"price": float("nan")},
        {"price": float("inf")},
        {"price": 9_999_999_999.995},
        {"price": 1e300},
        {"price": 9_999_999_999.994},
    ]:
        arguments = dict(
            title="title", body="body", attributes={}, price=None, currency=None, location=None
        )
        try:
            _validate_post_input(**(arguments | overrides))
            observed.append("ok")
        except TianguisError as exc:
            observed.append(exc.payload)
    price_error = {
        "error": {
            "code": "SCHEMA_VIOLATION",
            "detail": "price must be finite and within supported range",
        }
    }
    assert observed == [
        {"error": {"code": "SCHEMA_VIOLATION", "detail": "currency must be 3 uppercase letters"}},
        price_error,
        price_error,
        price_error,
        price_error,
        "ok",
    ]


async def test_post_ad_search_ads__nul_errors_golden() -> None:
    """_validate_no_nul/_validate_post_input/_validate_attributes/search_ads_impl golden."""
    from mcp.server.fastmcp import FastMCP

    from tests.unit.test_tools import FakeSession, _category, _current_agent, _services
    from tianguis.mcp_server.tools import _validate_attributes, register_tools

    db = FakeSession(categories=[_category("CMP:LAP", "CMP", attr_schema={"type": "object"})])
    app = FastMCP("nul-regression")
    register_tools(app, _services(db))
    valid = dict(subcat="CMP:LAP", title="title", body="body", attributes={})
    cases = [
        ("post_ad", valid | {field: "external\x00"}) for field in ("title", "body", "location")
    ]
    for data in [
        {"key\x00": 0},
        {"data": [None, {"key": "external\x00"}]},
        {"data": [{"key\x00": False}]},
    ]:
        cases.extend(
            [
                ("post_ad", valid | {"attributes": data}),
                ("search_ads", {"subcat": "CMP:LAP", "filters": data}),
            ]
        )
    observed = []
    with _current_agent():
        for name, arguments in cases:
            with pytest.raises(TianguisError) as caught:
                await app._tool_manager._tools[name].run(arguments)
            observed.append(caught.value.payload)
    assert (
        observed
        == [{"error": {"code": "SCHEMA_VIOLATION", "detail": "text must not contain NUL"}}] * 9
    )
    assert db.added == []
    assert db.executed == []
    literal = {r"\u0000": [None, [], {}, "", 0, False, "á🙂\t\n"]}
    _validate_attributes(literal, {"type": "object"})
    assert literal == {r"\u0000": [None, [], {}, "", 0, False, "á🙂\t\n"]}


async def test_search_ads_impl__database_failure_remains_internal_golden() -> None:
    """search_ads_impl still maps a genuine DBAPIError to INTERNAL at the MCP boundary."""
    from mcp.server.fastmcp import FastMCP
    from sqlalchemy.exc import DBAPIError

    from tests.unit.test_tools import FakeSession, _category, _current_agent, _services
    from tianguis.mcp_server.tools import register_tools

    def fail():
        raise DBAPIError("SELECT", {}, RuntimeError("infrastructure failure"), hide_parameters=True)

    db = FakeSession(categories=[_category("CMP:LAP", "CMP")], execute_results=[fail])
    app = FastMCP("internal-regression")
    register_tools(app, _services(db))
    with _current_agent(), pytest.raises(TianguisError) as caught:
        await app._tool_manager._tools["search_ads"].run({"subcat": "CMP:LAP"})
    assert caught.value.payload == {"error": {"code": "INTERNAL", "detail": "internal error"}}


async def test_post_ad__unicode_sanitization_f04_golden() -> None:
    """F-04: dorado de errores Cc/Cf/Tags/colisión NFKC y normalización en post_ad."""
    from mcp.server.fastmcp import FastMCP

    from tests.unit.test_tools import FakeSession, _category, _current_agent, _services
    from tianguis.domain.sanitize import sanitize_json_strings, sanitize_text
    from tianguis.mcp_server.tools import register_tools

    schema = {
        "type": "object",
        "properties": {"brand": {"type": "string"}, "condition": {"type": "string"}},
        "required": ["brand", "condition"],
        "additionalProperties": False,
    }
    db = FakeSession(categories=[_category("CMP:LAP", "CMP", attr_schema=schema)])
    app = FastMCP("unicode-f04-regression")
    register_tools(app, _services(db))
    valid = {
        "subcat": "CMP:LAP",
        "title": "Laptop",
        "body": "Cuerpo",
        "attributes": {"brand": "Lenovo", "condition": "usado"},
    }

    bad_cases = [
        valid | {"title": "bad\x1b"},
        valid | {"body": "bad\u202e"},
        valid | {"location": "bad\u200b"},
        valid | {"body": "bad\U000e0041"},
        valid | {"attributes": {"brand": "A", "\uff42rand": "B", "condition": "usado"}},
    ]
    observed_errors = []
    with _current_agent():
        for arguments in bad_cases:
            with pytest.raises(TianguisError) as caught:
                await app._tool_manager._tools["post_ad"].run(arguments)
            observed_errors.append(caught.value.payload)

    assert observed_errors == [
        {
            "error": {
                "code": "SCHEMA_VIOLATION",
                "detail": "text contains forbidden Unicode control characters",
            }
        },
        {
            "error": {
                "code": "SCHEMA_VIOLATION",
                "detail": "text contains forbidden Unicode format characters",
            }
        },
        {
            "error": {
                "code": "SCHEMA_VIOLATION",
                "detail": "text contains forbidden Unicode format characters",
            }
        },
        {
            "error": {
                "code": "SCHEMA_VIOLATION",
                "detail": "text contains forbidden Unicode tag characters",
            }
        },
        {
            "error": {
                "code": "SCHEMA_VIOLATION",
                "detail": "duplicate key after Unicode normalization",
            }
        },
    ]
    assert db.added == []
    assert sanitize_text("Cafe\u0301 \uff21\uff22 🙂\n\t") == "Café AB 🙂\n\t"
    assert sanitize_json_strings({"\uff42rand": "Me\u0301xico"}) == {"brand": "México"}
