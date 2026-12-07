"""Snapshot de regresión del rate limit: tabla dorada y estructura del resultado.

Cubre ``sliding_window_decision`` (tabla dorada con casos fijos, sin reloj real)
y la estructura observable de ``RateLimitResult`` (allowed False → retry_after
> 0). No congela nada que dependa del reloj real.

F2-05 añade dorados del limiter.__init__`` y ``check`` (secuencia
determinista ejecutando el Lua REAL, no el espejo).
"""

from __future__ import annotations

import dataclasses
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
import redis.asyncio as redis_async
from syrupy.assertion import SnapshotAssertion

from tests.integration.conftest import (  # noqa: F401 (fixtures compartidos)
    redis_address,
    redis_container,
)
from tests.support import canonical_json
from tianguis.mcp_server.ratelimit import (
    RateLimitResult,
    SlidingWindowRateLimiter,
    sliding_window_decision,
)

pytestmark = pytest.mark.regression

#: Casos fijos (entradas y salidas deterministas) de la decisión espejo del Lua.
GOLDEN_DECISION_CASES = [
    {
        "case": "allowed_below_max",
        "count": 2,
        "oldest_score_ms": 1000.0,
        "now_ms": 5000.0,
        "window_ms": 2000.0,
        "max_calls": 5,
    },
    {
        "case": "denied_at_max_retry_from_oldest",
        "count": 5,
        "oldest_score_ms": 4000.0,
        "now_ms": 5000.0,
        "window_ms": 2000.0,
        "max_calls": 5,
    },
    {
        "case": "denied_above_max",
        "count": 7,
        "oldest_score_ms": 4000.0,
        "now_ms": 5000.0,
        "window_ms": 2000.0,
        "max_calls": 5,
    },
    {
        "case": "oldest_outside_window_retry_zero",
        "count": 3,
        "oldest_score_ms": 100.0,
        "now_ms": 5000.0,
        "window_ms": 1000.0,
        "max_calls": 3,
    },
    {
        "case": "oldest_none_retry_window",
        "count": 3,
        "oldest_score_ms": None,
        "now_ms": 5000.0,
        "window_ms": 2000.0,
        "max_calls": 3,
    },
    {
        "case": "never_negative_retry",
        "count": 2,
        "oldest_score_ms": -5000.0,
        "now_ms": 10_000.0,
        "window_ms": 1000.0,
        "max_calls": 2,
    },
    {
        "case": "max_calls_one",
        "count": 1,
        "oldest_score_ms": 1000.0,
        "now_ms": 1500.0,
        "window_ms": 2000.0,
        "max_calls": 1,
    },
]


def test_sliding_window_decision__golden_table_snapshot(snapshot: SnapshotAssertion) -> None:
    """Cubre sliding_window_decision: congela la tabla dorada allowed/denied/retry."""
    table = []
    for case in GOLDEN_DECISION_CASES:
        allowed, retry_ms = sliding_window_decision(
            count=case["count"],
            oldest_score_ms=case["oldest_score_ms"],
            now_ms=case["now_ms"],
            window_ms=case["window_ms"],
            max_calls=case["max_calls"],
        )
        table.append({"case": case["case"], "allowed": allowed, "retry_after_ms": retry_ms})
    assert canonical_json(table) == snapshot


def test_rate_limit_result__structure_snapshot(snapshot: SnapshotAssertion) -> None:
    """Cubre RateLimitResult: estructura congelada; allowed False → retry_after > 0."""
    allowed_result = RateLimitResult(allowed=True, retry_after=None)
    denied_result = RateLimitResult(allowed=False, retry_after=1.25)

    # Invariante estructural explícita (no solo el snapshot).
    assert denied_result.retry_after is not None
    assert denied_result.retry_after > 0
    assert allowed_result.retry_after is None
    # Estructura exacta: allowed + retry_after, sin campos vacíos.
    assert dataclasses.asdict(denied_result) == {"allowed": False, "retry_after": 1.25}

    observable = {
        "allowed": dataclasses.asdict(allowed_result),
        "denied": dataclasses.asdict(denied_result),
    }
    assert canonical_json(observable) == snapshot


# --- F2-05: dorados del error real, _build_member, __init__ y check (Lua real) -----

#: Base de reloj determinista de los dorados (epoch fijo, sin reloj real).
GOLDEN_CLOCK_BASE = 1_700_000_000.0


@asynccontextmanager
async def _golden_redis(address: tuple[str, int]) -> AsyncIterator[redis_async.Redis]:
    """Redis real aislado para los dorados: FLUSHDB al inicio de cada uso."""
    host, port = address
    client = redis_async.Redis(host=host, port=port, decode_responses=True)
    try:
        await client.flushdb()
        yield client
    finally:
        await client.aclose()


async def test_slidingwindowratelimiter_init__observable_golden(
    redis_address: tuple[str, int],  # noqa: F811 (fixture importado)
    snapshot: SnapshotAssertion,
) -> None:
    """Cubre ``SlidingWindowRateLimiter.__init__``: atributos, llave ``rl:`` y errores.

    Congela los atributos ``max_calls``/``window_seconds``/redis recibidos, la
    llave Redis que ``check`` construye con el prefijo ``rl:`` y los mensajes
    exactos de ``ValueError`` por ``max_calls < 1`` y ``window_seconds <= 0``.
    """
    async with _golden_redis(redis_address) as redis:
        limiter = SlidingWindowRateLimiter(redis, max_calls=5, window_seconds=2.0)

        with pytest.raises(ValueError) as exc_max:
            SlidingWindowRateLimiter(redis, max_calls=0, window_seconds=1.0)
        with pytest.raises(ValueError) as exc_window:
            SlidingWindowRateLimiter(redis, max_calls=5, window_seconds=0.0)

        # La llave que construye ``check`` usa el prefijo ``rl:`` (en Redis).
        assert (await limiter.check("init-golden")).allowed
        keys = sorted(await redis.keys("rl:*"))

        observable = {
            "attributes": {
                "max_calls": limiter._max_calls,
                "window_seconds": limiter._window_seconds,
                "redis_kept": limiter._redis is redis,
            },
            "redis_keys": keys,
            "errors": {
                "max_calls": str(exc_max.value),
                "window_seconds": str(exc_window.value),
            },
        }
        assert observable["redis_keys"] == ["rl:init-golden"]
        assert canonical_json(observable) == snapshot


async def test_slidingwindowratelimiter_check__observable_golden(
    redis_address: tuple[str, int],  # noqa: F811 (fixture importado)
    snapshot: SnapshotAssertion,
) -> None:
    """Cubre ``SlidingWindowRateLimiter.check``: dorado determinista del Lua REAL.

    Ejecuta el script Lua REAL (NO el espejo) contra Redis con reloj inyectado
    (``now = base + i*10 ms``, max=5, ventana 1 s): 20 pasos (5 permitidos y 15
    denegados con ``retry_after`` decreciente), un salto que vacía la ventana y
    10 pasos más. Congela la secuencia completa de decisiones y ``retry_after``
    normalizados a 3 decimales.
    """
    nows = [GOLDEN_CLOCK_BASE + i * 0.01 for i in range(20)] + [
        GOLDEN_CLOCK_BASE + 1.5 + j * 0.01 for j in range(10)
    ]
    step = {"i": 0}

    async with _golden_redis(redis_address) as redis:
        limiter = SlidingWindowRateLimiter(
            redis,
            max_calls=5,
            window_seconds=1.0,
            now=lambda: nows[step["i"]],
        )

        decisions = []
        for i, _now in enumerate(nows):
            step["i"] = i
            result = await limiter.check("golden-check")
            decisions.append(
                {
                    "step": i,
                    "allowed": result.allowed,
                    "retry_after": None
                    if result.retry_after is None
                    else round(result.retry_after, 3),
                }
            )

        assert [d["allowed"] for d in decisions[:20]] == [True] * 5 + [False] * 15
        assert [d["allowed"] for d in decisions[20:]] == [True] * 5 + [False] * 5
        observable = {"decisions": decisions, "total_steps": len(decisions)}
        assert canonical_json(observable) == snapshot
