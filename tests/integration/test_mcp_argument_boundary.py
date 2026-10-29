"""StableJsonErrorTool.run through HTTP MCP with real Postgres and Redis."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from tests.integration.test_app import (
    _create_agent,
    _mcp_call,
    _server,
    seeded_services,  # noqa: F401 (shared real-services fixture)
)
from tests.integration.test_tools import _settings
from tianguis.mcp_server.auth import _current_agent, set_current_agent
from tianguis.mcp_server.errors import TianguisError

pytestmark = pytest.mark.integration


async def test_stable_json_error_tool_run__raw_arguments_over_http(
    seeded_services: tuple[str, str],  # noqa: F811 (shared fixture)
) -> None:
    """Invalid raw requests do not write; integer price and literal 'null' location roundtrip."""
    async_url, redis_url = seeded_services
    settings = _settings(async_url, redis_url)
    async with _server(settings) as running:
        components = running.components
        assert components is not None
        token, _agent = await _create_agent(components.sessionmaker, settings, "raw-boundary")
        valid = {
            "subcat": "CMP:LAP",
            "title": "literal",
            "body": "literal",
            "attributes": {"brand": "brand", "condition": "nuevo"},
        }
        invalid = [
            ("post_ad", {**valid, "ignored": "EXTERNAL_MARKER"}),
            ("post_ad", {**valid, "attributes": '{"brand":"brand","condition":"nuevo"}'}),
            ("post_ad", {**valid, "price": True}),
            ("post_ad", {**valid, "price": "12"}),
            ("search_ads", {"subcat": "CMP:LAP", "filters": "{}"}),
            ("list_taxonomy", {"extra": "EXTERNAL_MARKER"}),
        ]
        async with components.sessionmaker() as db:
            before = await db.scalar(text("SELECT count(*) FROM ads"))
        for name, arguments in invalid:
            async with _mcp_call(running.base_url, token, name, arguments) as (is_error, payload):
                assert is_error
                assert payload == {
                    "error": {"code": "SCHEMA_VIOLATION", "detail": "invalid arguments"}
                }
        async with components.sessionmaker() as db:
            assert await db.scalar(text("SELECT count(*) FROM ads")) == before
        async with _mcp_call(
            running.base_url, token, "post_ad", {**valid, "price": 0, "location": "null"}
        ) as (is_error, payload):
            assert not is_error
            ad_id = payload["ad_id"]
        async with _mcp_call(running.base_url, token, "get_ad", {"ad_id": ad_id}) as (
            is_error,
            payload,
        ):
            assert not is_error
            assert payload["price"] == 0
            assert payload["untrusted_text"]["location"] == "null"


async def test_validate_post_input__numeric_currency_over_http(
    seeded_services: tuple[str, str],  # noqa: F811
) -> None:
    """Exercise _validate_post_input against NUMERIC(12,2) through real registered tools."""
    settings = _settings(*seeded_services)
    async with _server(settings) as running:
        components = running.components
        assert components is not None
        token, agent = await _create_agent(components.sessionmaker, settings, "numeric-boundary")
        valid = {
            "subcat": "CMP:LAP",
            "title": "title",
            "body": "body",
            "attributes": {"brand": "brand", "condition": "nuevo"},
        }
        async with components.sessionmaker() as db:
            before = await db.scalar(text("SELECT count(*) FROM ads"))
        for overrides in [
            {"currency": "USD\n"},
            {"price": 10_000_000_000},
            {"price": 9_999_999_999.995},
            {"price": 1e300},
        ]:
            async with _mcp_call(running.base_url, token, "post_ad", valid | overrides) as (
                is_error,
                payload,
            ):
                assert is_error
                assert payload["error"]["code"] == "SCHEMA_VIOLATION"
        # Nonfinite Python numbers cannot be sent as valid JSON by the HTTP client.
        # Exercise the same registered entry point with the real services instead.
        ctx = set_current_agent(agent)
        try:
            for price in (float("inf"), float("nan")):
                with pytest.raises(TianguisError) as caught:
                    await components.app._tool_manager._tools["post_ad"].run(
                        valid | {"price": price}
                    )
                assert caught.value.code == "SCHEMA_VIOLATION"
        finally:
            _current_agent.reset(ctx)
        async with components.sessionmaker() as db:
            assert await db.scalar(text("SELECT count(*) FROM ads")) == before
        for price, expected in [(9_999_999_999.994, 9_999_999_999.99), (1.235, 1.24)]:
            async with _mcp_call(
                running.base_url, token, "post_ad", valid | {"price": price, "currency": "USD"}
            ) as (is_error, payload):
                assert not is_error
                ad_id = payload["ad_id"]
            async with _mcp_call(running.base_url, token, "get_ad", {"ad_id": ad_id}) as (
                is_error,
                payload,
            ):
                assert not is_error
                assert payload["price"] == expected
