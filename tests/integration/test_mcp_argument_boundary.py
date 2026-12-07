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


async def test_post_ad_search_ads__nul_inputs_over_http(
    seeded_services: tuple[str, str],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R2-01: _validate_no_nul, _validate_post_input, _validate_attributes y search_ads_impl."""
    from unittest.mock import AsyncMock

    from tianguis.db.repositories import AdsRepository
    from tianguis.domain.models import Category

    settings = _settings(*seeded_services)
    async with _server(settings) as running:
        components = running.components
        assert components is not None
        token, _ = await _create_agent(components.sessionmaker, settings, "nul-boundary")
        async with components.sessionmaker() as db, db.begin():
            db.add(Category(code="TST", name="test", description="test", synonyms=[], excludes=[]))
            await db.flush()
            db.add(
                Category(
                    code="TST:NUL",
                    parent_code="TST",
                    name="test",
                    description="test",
                    synonyms=[],
                    excludes=[],
                    attr_schema={"type": "object"},
                )
            )
        valid = dict(subcat="TST:NUL", title="literal", body="literal", attributes={})
        cases = [
            ("post_ad", valid | {field: "external\x00"}) for field in ("title", "body", "location")
        ]
        for data in [
            {"brand": "external\x00"},
            {"key\x00": 0},
            {"nested": [{"key": "external\x00"}]},
            {"nested": [{"key\x00": False}]},
        ]:
            cases.extend(
                [
                    ("post_ad", valid | {"attributes": data}),
                    ("search_ads", {"subcat": "TST:NUL", "filters": data}),
                ]
            )
        async with components.sessionmaker() as db:
            before = await db.scalar(text("SELECT count(*) FROM ads"))
        # No invalid write/search may reach the repository; taxonomy reads still occur.
        with monkeypatch.context() as guarded:
            create = AsyncMock(side_effect=AssertionError("invalid write reached repository"))
            search = AsyncMock(side_effect=AssertionError("invalid search reached repository"))
            guarded.setattr(AdsRepository, "create", create)
            guarded.setattr(AdsRepository, "search_visible", search)
            for name, args in cases:
                async with _mcp_call(running.base_url, token, name, args) as (failed, payload):
                    assert failed
                    assert payload == {
                        "error": {"code": "SCHEMA_VIOLATION", "detail": "text must not contain NUL"}
                    }
            create.assert_not_awaited()
            search.assert_not_awaited()
        async with components.sessionmaker() as db:
            assert await db.scalar(text("SELECT count(*) FROM ads")) == before
        literal = "Español 🙂\t\n" + r"\u0000"
        attributes = {r"\u0000": [None, {}, [], "", 0, False, literal]}
        async with _mcp_call(
            running.base_url,
            token,
            "post_ad",
            valid
            | {
                "title": literal,
                "body": literal,
                "location": literal,
                "attributes": attributes,
            },
        ) as (failed, payload):
            assert not failed
            assert payload["status"] == "pending"
            ad_id = payload["ad_id"]
        async with _mcp_call(running.base_url, token, "get_ad", {"ad_id": ad_id}) as (
            failed,
            payload,
        ):
            assert not failed
            assert payload["untrusted_text"] == {
                "title": literal,
                "body": literal,
                "location": literal,
                "attributes": attributes,
            }
        for filters in [None, {}, attributes]:
            async with _mcp_call(
                running.base_url,
                token,
                "search_ads",
                {
                    "subcat": "TST:NUL",
                    "filters": filters,
                },
            ) as (failed, payload):
                assert not failed
                assert [ad["ad_id"] for ad in payload["ads"]] == [ad_id]
        async with components.sessionmaker() as db:
            assert await db.scalar(text("SELECT count(*) FROM ads")) == before + 1

        # Real SQL failure, without changing any schema/data, must stay INTERNAL.
        async def broken_search(repository, *args, **kwargs):
            await repository._session.execute(text("SELECT * FROM r201_missing_relation"))

        monkeypatch.setattr(AdsRepository, "search_visible", broken_search)
        async with _mcp_call(running.base_url, token, "search_ads", {"subcat": "TST:NUL"}) as (
            failed,
            payload,
        ):
            assert failed
            assert payload == {"error": {"code": "INTERNAL", "detail": "internal error"}}
