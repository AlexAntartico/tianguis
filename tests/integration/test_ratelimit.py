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

from tianguis.mcp_server.ratelimit import (
    SlidingWindowRateLimiter,
    sliding_window_decision,
)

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


# --- F2-05: paridad espejo↔Lua -------------------------------------------
async def test_sliding_window_decision__real_entrypoint(
    redis_client: redis_async.Redis,
) -> None:
    """Cubre ``sliding_window_decision``: PARIDAD exacta con el Lua real (F2-05).

    Con reloj inyectado determinista (``now = base + i*10 ms``) corre ``check()``
    contra Redis real Y ``sliding_window_decision`` con los mismos argumentos de
    reloj y el MISMO estado de la ventana (tras expulsar viejos, como hace el
    script): 20 pasos con max=5 y luego, tras vaciar la ventana con un salto del
    reloj, 10 pasos más. Las decisiones coinciden paso a paso, incluido el
    ``retry_after`` del Lua tras el vaciado.
    """
    base = 1_700_000_000.0  # epoch determinista
    window_seconds = 1.0
    max_calls = 5
    key = "agente-paridad"
    redis_key = f"rl:{key}"
    window_ms = int(window_seconds * 1000)
    # 20 pasos de 10 ms y, tras el salto (ventana vacía), 10 pasos más.
    nows = [base + i * 0.01 for i in range(20)] + [base + 1.5 + j * 0.01 for j in range(10)]
    step = {"i": 0}

    limiter = SlidingWindowRateLimiter(
        redis_client,
        max_calls=max_calls,
        window_seconds=window_seconds,
        now=lambda: nows[step["i"]],
    )

    for i, now in enumerate(nows):
        step["i"] = i
        now_ms = int(now * 1000)
        # Estado que verá el Lua: expulsa viejos (idéntico al script), cuenta y oldest.
        await redis_client.zremrangebyscore(redis_key, 0, now_ms - window_ms)
        count = await redis_client.zcard(redis_key)
        oldest = await redis_client.zrange(redis_key, 0, 0, withscores=True)
        oldest_score_ms = float(oldest[0][1]) if oldest else None

        expected_allowed, expected_retry_ms = sliding_window_decision(
            count=count,
            oldest_score_ms=oldest_score_ms,
            now_ms=now_ms,
            window_ms=window_ms,
            max_calls=max_calls,
        )

        result = await limiter.check(key)

        assert result.allowed is expected_allowed, f"paso {i}: decisiones divergen"
        if expected_allowed:
            assert result.retry_after is None
        else:
            assert result.retry_after == pytest.approx(expected_retry_ms / 1000.0)

    # La ventana se vació con el salto y volvió a permitir tras negar 15 veces.
    assert await redis_client.zcard(redis_key) == max_calls
