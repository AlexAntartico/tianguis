"""Dorados observables de huecos reales de la política de Fase 2."""

from __future__ import annotations

import asyncio
import json
import uuid

import pytest
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.integration.conftest import (  # noqa: F401
    async_database_url,
    postgres_container,
    postgres_dsn,
    redis_address,
    redis_container,
)
from tests.regression.test_snapshot_tools import (
    CURSOR_KEY,
    FakeSession,
    _ad,
    _category,
    _current_agent,
    _Result,
    _services,
)
from tianguis.db.session import build_engine
from tianguis.mcp_server.cursors import encode_cursor
from tianguis.mcp_server.errors import TianguisError
from tianguis.mcp_server.ratelimit import SlidingWindowRateLimiter
from tianguis.mcp_server.tools import search_ads_impl

pytestmark = pytest.mark.regression


async def test_decode_cursor_or_raise__search_page_and_tampering_golden() -> None:
    """_decode_cursor_or_raise decodifica la posición SQL y rechaza firma alterada."""
    boundary, older = _ad(2), _ad(1)
    cursor = encode_cursor(boundary.created_at, boundary.id, signing_key=CURSOR_KEY)
    session = FakeSession(
        categories=[_category("CMP:LAP", "CMP")], execute_results=[_Result([older])]
    )
    services = _services(session)
    with _current_agent():
        page = json.loads(await search_ads_impl(services, subcat="CMP:LAP", cursor=cursor))
        assert [ad["ad_id"] for ad in page["ads"]] == [str(older.id)]
        assert "next_cursor" not in page
        params = session.executed[0].compile().params.values()
        assert boundary.created_at in params
        assert boundary.id in params
        with pytest.raises(TianguisError) as error:
            await search_ads_impl(services, subcat="CMP:LAP", cursor="x" + cursor[1:])
    assert json.loads(str(error.value)) == {
        "error": {"code": "NOT_FOUND", "detail": "invalid cursor"}
    }
    assert len(session.executed) == 1


async def test_build_engine__sql_error_parameters_redacted_golden(
    async_database_url: str,  # noqa: F811
) -> None:
    """build_engine oculta parámetros al renderizar una excepción SQL real."""
    engine = build_engine(async_database_url)
    sentinel = "synthetic-sensitive-policy-parameter"
    try:
        async with engine.connect() as connection:
            with pytest.raises(DBAPIError) as error:
                await connection.execute(
                    text("SELECT id FROM policy_missing_relation WHERE id = :secret"),
                    {"secret": sentinel},
                )
        rendered = str(error.value)
        assert "[SQL parameters hidden due to hide_parameters=True]" in rendered
        assert sentinel not in rendered
        assert error.value.hide_parameters is True
    finally:
        await engine.dispose()


async def test_build_member__equal_clock_real_redis_golden(
    redis_address: tuple[str, int],  # noqa: F811
) -> None:
    """_build_member conserva miembros distintos aunque el reloj empate."""
    host, port = redis_address
    redis = Redis(host=host, port=port, decode_responses=True)
    key = f"policy-{uuid.uuid4().hex}"
    limiter = SlidingWindowRateLimiter(redis, max_calls=5, window_seconds=2, now=lambda: 1000)
    try:
        decisions = await asyncio.gather(*(limiter.check(key) for _ in range(20)))
        members = await redis.zrange(f"rl:{key}", 0, -1, withscores=True)
        assert {
            "allowed": sum(d.allowed for d in decisions),
            "denied": sum(not d.allowed for d in decisions),
            "members": len(members),
            "distinct_members": len({member for member, _score in members}),
            "scores": sorted({score for _member, score in members}),
        } == {
            "allowed": 5,
            "denied": 15,
            "members": 5,
            "distinct_members": 5,
            "scores": [1000000.0],
        }
    finally:
        await redis.delete(f"rl:{key}")
        await redis.aclose()
