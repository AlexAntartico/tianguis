"""Integración de ratelimit contra Redis 7 REAL (ventana deslizante atómica).

Cubre ``SlidingWindowRateLimiter.check`` a través de su punto de entrada real:
un ``redis.asyncio.Redis`` contra el Redis 7 de pruebas (fixture
``redis_address``). ``FLUSHDB`` antes de cada test: no depende del orden.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest
import redis.asyncio as redis_async

from tianguis.mcp_server.ratelimit import SlidingWindowRateLimiter

pytestmark = pytest.mark.integration


@pytest.fixture
async def redis_client(redis_address: tuple[str, int]) -> AsyncIterator[redis_async.Redis]:
    """Redis real aislado: FLUSHDB al inicio de cada test."""
    host, port = redis_address
    client = redis_async.Redis(host=host, port=port, decode_responses=True)
    try:
        await client.flushdb()
        yield client
    finally:
        await client.aclose()


async def test_sliding_window_rate_limiter_check__allows_max_then_denies_with_retry(
    redis_client: redis_async.Redis,
) -> None:
    """Cubre check: max=3 → 3 permitidos, el 4.º denegado con retry en (0, 2]."""
    limiter = SlidingWindowRateLimiter(redis_client, max_calls=3, window_seconds=2.0)
    for call_number in range(1, 4):
        result = await limiter.check("agente-a")
        assert result.allowed, f"la llamada {call_number} debía permitirse"
        assert result.retry_after is None
    denied = await limiter.check("agente-a")
    assert denied.allowed is False
    assert denied.retry_after is not None
    assert 0.0 < denied.retry_after <= 2.0


async def test_sliding_window_rate_limiter_check__window_slides_and_allows_again(
    redis_client: redis_async.Redis,
) -> None:
    """Cubre check: la ventana desliza; tras ~2.1s (window=2s) vuelve a permitir."""
    limiter = SlidingWindowRateLimiter(redis_client, max_calls=3, window_seconds=2.0)
    for _ in range(3):
        assert (await limiter.check("agente-slide")).allowed
    assert not (await limiter.check("agente-slide")).allowed
    await asyncio.sleep(2.1)
    assert (await limiter.check("agente-slide")).allowed


async def test_sliding_window_rate_limiter_check__atomic_under_concurrency(
    redis_client: redis_async.Redis,
) -> None:
    """Cubre check (atomicidad Lua): 20 checks concurrentes con max=5 → 5 allowed."""
    limiter = SlidingWindowRateLimiter(redis_client, max_calls=5, window_seconds=10.0)
    results = await asyncio.gather(*(limiter.check("agente-burst") for _ in range(20)))
    allowed = [result for result in results if result.allowed]
    denied = [result for result in results if not result.allowed]
    assert len(allowed) == 5
    assert len(denied) == 15
    for result in denied:
        assert result.retry_after is not None
        assert 0.0 < result.retry_after <= 10.0


async def test_sliding_window_rate_limiter_check__distinct_keys_are_independent(
    redis_client: redis_async.Redis,
) -> None:
    """Cubre check: claves distintas (ZSET distintos) no comparten cuota."""
    limiter = SlidingWindowRateLimiter(redis_client, max_calls=2, window_seconds=30.0)
    assert (await limiter.check("agente-x")).allowed
    assert (await limiter.check("agente-y")).allowed
    assert (await limiter.check("agente-x")).allowed
    assert not (await limiter.check("agente-x")).allowed  # agente-x agotó su cuota
    assert (await limiter.check("agente-y")).allowed  # agente-y sigue independiente


async def test_sliding_window_rate_limiter_check__sets_pexpire_ttl(
    redis_client: redis_async.Redis,
) -> None:
    """Cubre check: la clave rl:<key> queda con PEXPIRE (pttl > 0)."""
    limiter = SlidingWindowRateLimiter(redis_client, max_calls=5, window_seconds=30.0)
    assert (await limiter.check("agente-ttl")).allowed
    ttl_ms = await redis_client.pttl("rl:agente-ttl")
    assert isinstance(ttl_ms, int)
    assert 0 < ttl_ms <= 30_000
    assert await redis_client.zcard("rl:agente-ttl") == 1
