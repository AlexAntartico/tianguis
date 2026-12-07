"""StableJsonErrorTool.run validates original MCP arguments before SDK coercion."""

from __future__ import annotations

from typing import Any

import pytest
from mcp.server.fastmcp import Context
from mcp.shared.exceptions import UrlElicitationRequiredError
from structlog.testing import capture_logs

from tianguis.mcp_server.errors import SCHEMA_VIOLATION, TianguisError
from tianguis.mcp_server.tools import StableJsonErrorTool, _validate_post_input

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "arguments",
    [
        {"attributes": {}, "unexpected_instruction": "do something"},
        {"attributes": "{}"},
        {"attributes": {}, "price": True},
        {"attributes": {}, "price": "1.25"},
        {"attributes": {}, "location": "null"},
    ],
)
async def test_stable_json_error_tool_run__rejects_raw_coercions_and_extra_keys(
    arguments: dict[str, Any],
) -> None:
    """Invalid raw types never reach the callable; a literal 'null' string is preserved."""
    calls: list[dict[str, Any]] = []

    async def post(
        attributes: dict[str, Any], price: float | None = None, location: str | None = None
    ) -> str:
        calls.append({"attributes": attributes, "price": price, "location": location})
        return "ok"

    tool = StableJsonErrorTool.from_function(post)
    if arguments.get("location") == "null":
        assert await tool.run(arguments) == "ok"
        assert calls[0]["location"] == "null"
    else:
        with capture_logs() as logs, pytest.raises(TianguisError) as caught:
            await tool.run(arguments)
        assert caught.value.payload == {
            "error": {"code": SCHEMA_VIOLATION, "detail": "invalid arguments"}
        }
        assert calls == []
        assert logs == [
            {
                "event": "tool_call",
                "tool": "post",
                "agent_id": None,
                "result": "SCHEMA_VIOLATION",
                "error_type": "ValidationError",
                "log_level": "error",
            }
        ]


@pytest.mark.parametrize("price", [None, 0, 12, 1.25])
async def test_stable_json_error_tool_run__keeps_legitimate_numbers(price: float | None) -> None:
    """JSON integer and fractional prices stay valid, including zero and omitted optional data."""

    async def post(attributes: dict[str, Any], price: float | None = None) -> float | None:
        assert attributes == {"brand": "literal"}
        return price

    tool = StableJsonErrorTool.from_function(post)
    assert await tool.run({"attributes": {"brand": "literal"}, "price": price}) == price


async def test_stable_json_error_tool_run__preserves_context_sync_and_result_conversion() -> None:
    """Sync tools keep server context and SDK output conversion through the strict boundary."""
    context = Context()

    def echo(value: str, ctx: Context) -> dict[str, str]:
        assert ctx is context
        return {"literal": value}

    tool = StableJsonErrorTool.from_function(echo)
    content, structured = await tool.run({"value": "null"}, context=context, convert_result=True)
    assert structured == {"literal": "null"}
    assert '"null"' in content[0].text


async def test_stable_json_error_tool_run__preserves_sdk_elicitation() -> None:
    """SDK elicitation keeps its identity for the protocol handler, without INTERNAL mapping."""
    error = UrlElicitationRequiredError([])

    async def elicit() -> str:
        raise error

    tool = StableJsonErrorTool.from_function(elicit)
    with pytest.raises(UrlElicitationRequiredError) as caught:
        await tool.run({})
    assert caught.value is error


@pytest.mark.parametrize(
    "overrides",
    [
        {"currency": "USD\n"},
        {"price": float("inf")},
        {"price": float("nan")},
        {"price": 10_000_000_000},
        {"price": 9_999_999_999.995},
        {"price": 1e300},
    ],
)
def test_validate_post_input__rejects_unrepresentable_price_and_currency(
    overrides: dict[str, Any],
) -> None:
    """Currency has exactly three letters; NUMERIC(12,2) never overflows after rounding."""
    arguments = dict(
        title="title", body="body", attributes={}, price=None, currency=None, location=None
    )
    with pytest.raises(TianguisError) as caught:
        _validate_post_input(**(arguments | overrides))
    assert caught.value.code == SCHEMA_VIOLATION


@pytest.mark.parametrize("price", [None, 0, 1.234, 9_999_999_999.99, 9_999_999_999.994])
def test_validate_post_input__accepts_numeric_storage_edges(price: float | None) -> None:
    """Keep fractions that PostgreSQL can round into the declared NUMERIC precision."""
    _validate_post_input(
        title="title", body="body", attributes={}, price=price, currency="USD", location=None
    )


@pytest.mark.parametrize("field", ["title", "body", "location"])
@pytest.mark.parametrize("value", ["\x00external", "external\x00data", "external\x00"])
def test_validate_post_input__rejects_nul_without_echo(field: str, value: str) -> None:
    """_validate_post_input/_validate_no_nul reject NUL without reflecting input."""
    args = dict(title="title", body="body", attributes={}, price=None, currency=None, location=None)
    with pytest.raises(TianguisError) as caught:
        _validate_post_input(**(args | {field: value}))
    assert caught.value.payload == {
        "error": {"code": "SCHEMA_VIOLATION", "detail": "text must not contain NUL"}
    }


@pytest.mark.parametrize(
    "attributes",
    [
        {"key\x00": 0},
        {"data": [False, {"key": "value\x00"}]},
        {"data": [{"key\x00": None}]},
    ],
)
def test_validate_attributes__rejects_nested_nul(attributes: dict[str, Any]) -> None:
    """_validate_attributes/_validate_no_nul reject NUL even under a permissive schema."""
    from tianguis.mcp_server.tools import _validate_attributes

    with pytest.raises(TianguisError) as caught:
        _validate_attributes(attributes, {"type": "object"})
    assert caught.value.payload == {
        "error": {"code": "SCHEMA_VIOLATION", "detail": "text must not contain NUL"}
    }


@pytest.mark.parametrize(
    "filters",
    [
        {"key\x00": 0},
        {"data": [False, {"key": "value\x00"}]},
        {"data": [{"key\x00": None}]},
    ],
)
async def test_search_ads_impl__rejects_nul_filters_before_repository(
    filters: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """search_ads_impl/_validate_no_nul reject before the search repository executes."""
    from unittest.mock import AsyncMock

    from tests.unit.test_tools import FakeSession, _category, _current_agent, _services
    from tianguis.db.repositories import AdsRepository
    from tianguis.mcp_server.tools import search_ads_impl

    search = AsyncMock(side_effect=AssertionError("invalid filter reached repository"))
    monkeypatch.setattr(AdsRepository, "search_visible", search)
    session = FakeSession(categories=[_category("CMP:LAP", "CMP", attr_schema={})])
    with _current_agent(), pytest.raises(TianguisError) as caught:
        await search_ads_impl(_services(session), subcat="CMP:LAP", filters=filters)
    assert caught.value.payload == {
        "error": {"code": "SCHEMA_VIOLATION", "detail": "text must not contain NUL"}
    }
    search.assert_not_awaited()


@pytest.mark.parametrize(
    "filters", [None, {}, {"literal": r"\u0000", "data": [None, {}, [], "", 0, False]}]
)
async def test_search_ads_impl__preserves_valid_json_and_text(filters: dict | None) -> None:
    """search_ads_impl, _validate_attributes/_post_input and _validate_no_nul never rewrite."""
    from copy import deepcopy

    from tests.unit.test_tools import FakeResult, FakeSession, _category, _current_agent, _services
    from tianguis.mcp_server.tools import _validate_attributes, search_ads_impl

    literal = "Español 🙂\t\n" + r"\u0000"
    original = deepcopy(filters)
    _validate_post_input(
        title=literal, body=literal, attributes={}, price=None, currency=None, location=literal
    )
    _validate_attributes(filters or {}, {"type": "object"})
    session = FakeSession(
        categories=[_category("CMP:LAP", "CMP")], execute_results=[FakeResult([])]
    )
    with _current_agent():
        assert await search_ads_impl(_services(session), subcat="CMP:LAP", filters=filters) == "{}"
    assert filters == original
    assert len(session.executed) == 1
    if filters:
        assert filters in session.executed[0].compile().params.values()
