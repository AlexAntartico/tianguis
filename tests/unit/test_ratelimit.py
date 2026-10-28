"""Unit tests de ratelimit: decisión espejo, validaciones, invariante Lua y errores.

Cubre: ``sliding_window_decision``, ``SlidingWindowRateLimiter.__init__``,
``SlidingWindowRateLimiter.check`` (con Redis falso), invariante estructural de
``SLIDING_WINDOW_LUA``, unicidad de miembro (``_build_member``) y
``RateLimitExceededError``. Sin red ni Redis real.
"""

from __future__ import annotations

from typing import Any, cast

import pytest
import redis.asyncio as redis_async

from tianguis.mcp_server.ratelimit import (
    SLIDING_WINDOW_LUA,
    RateLimitExceededError,
    RateLimitResult,
    SlidingWindowRateLimiter,
    _build_member,
    sliding_window_decision,
)

pytestmark = pytest.mark.unit


# --- sliding_window_decision (espejo puro del Lua) -----------------------------


def test_sliding_window_decision__allows_below_max() -> None:
    """Cubre sliding_window_decision: por debajo del máximo permite sin retry."""
    assert sliding_window_decision(
        count=2, oldest_score_ms=1000.0, now_ms=5000.0, window_ms=2000.0, max_calls=5
    ) == (True, None)


def test_sliding_window_decision__denies_when_count_reaches_max() -> None:
    """Cubre sliding_window_decision: deniega exactamente en count == max."""
    assert sliding_window_decision(
        count=5, oldest_score_ms=4000.0, now_ms=5000.0, window_ms=2000.0, max_calls=5
    ) == (False, 1000.0)


def test_sliding_window_decision__denies_when_count_exceeds_max() -> None:
    """Cubre sliding_window_decision: deniega también con count > max."""
    assert sliding_window_decision(
        count=9, oldest_score_ms=4000.0, now_ms=5000.0, window_ms=2000.0, max_calls=5
    ) == (False, 1000.0)


def test_sliding_window_decision__retry_uses_oldest_score() -> None:
    """Cubre sliding_window_decision: retry = oldest + window - now (en MS)."""
    allowed, retry_ms = sliding_window_decision(
        count=3, oldest_score_ms=1000.0, now_ms=1500.0, window_ms=2000.0, max_calls=3
    )
    assert allowed is False
    assert retry_ms == 1500.0


def test_sliding_window_decision__oldest_outside_window_gives_retry_zero() -> None:
    """Cubre sliding_window_decision: oldest fuera de la ventana → retry 0."""
    assert sliding_window_decision(
        count=3, oldest_score_ms=100.0, now_ms=5000.0, window_ms=1000.0, max_calls=3
    ) == (False, 0.0)


def test_sliding_window_decision__oldest_none_gives_retry_window() -> None:
    """Cubre sliding_window_decision: oldest None → retry = window_ms."""
    assert sliding_window_decision(
        count=3, oldest_score_ms=None, now_ms=5000.0, window_ms=2000.0, max_calls=3
    ) == (False, 2000.0)


def test_sliding_window_decision__retry_never_negative() -> None:
    """Cubre sliding_window_decision: el retry nunca es negativo."""
    for oldest in (-5000.0, -1.0, 0.0):
        _, retry_ms = sliding_window_decision(
            count=2, oldest_score_ms=oldest, now_ms=10_000.0, window_ms=1000.0, max_calls=2
        )
        assert retry_ms is not None
        assert retry_ms >= 0.0


def test_sliding_window_decision__max_calls_one_denies_first_count() -> None:
    """Cubre sliding_window_decision: con max_calls=1, count=1 ya deniega."""
    assert sliding_window_decision(
        count=0, oldest_score_ms=None, now_ms=1000.0, window_ms=2000.0, max_calls=1
    ) == (True, None)
    assert sliding_window_decision(
        count=1, oldest_score_ms=1000.0, now_ms=1500.0, window_ms=2000.0, max_calls=1
    ) == (False, 1500.0)


# --- SLIDING_WINDOW_LUA: invariante estructural --------------------------------


def test_sliding_window_lua__atomic_invariants() -> None:
    """Cubre SLIDING_WINDOW_LUA: cada comando aparece exactamente una vez."""
    for command in ("ZREMRANGEBYSCORE", "ZCARD", "ZADD", "PEXPIRE"):
        assert SLIDING_WINDOW_LUA.count(command) == 1, command
    assert "KEYS[1]" in SLIDING_WINDOW_LUA
    for index in range(1, 5):
        assert f"ARGV[{index}]" in SLIDING_WINDOW_LUA


# --- _build_member: unicidad del miembro ----------------------------------------


def test_build_member__unique_even_with_same_clock() -> None:
    """Cubre _build_member: mismo reloj nunca genera el mismo miembro."""
    first = _build_member(1234)
    second = _build_member(1234)
    assert first != second
    for member in (first, second):
        prefix, _, hex_part = member.partition("-")
        assert prefix == "1234"
        assert len(hex_part) == 32
        int(hex_part, 16)  # es hex válido


# --- SlidingWindowRateLimiter ---------------------------------------------------


def _disconnected_redis() -> redis_async.Redis:
    """Instancia perezosa de Redis (no abre conexión hasta el primer comando)."""
    return redis_async.Redis(host="127.0.0.1", port=6379, decode_responses=True)


def test_sliding_window_rate_limiter_init__validates_arguments() -> None:
    """Cubre SlidingWindowRateLimiter.__init__: valida max_calls y window_seconds."""
    redis = _disconnected_redis()
    with pytest.raises(ValueError, match="max_calls"):
        SlidingWindowRateLimiter(redis, max_calls=0, window_seconds=1.0)
    with pytest.raises(ValueError, match="max_calls"):
        SlidingWindowRateLimiter(redis, max_calls=-3, window_seconds=1.0)
    with pytest.raises(ValueError, match="window_seconds"):
        SlidingWindowRateLimiter(redis, max_calls=1, window_seconds=0.0)
    with pytest.raises(ValueError, match="window_seconds"):
        SlidingWindowRateLimiter(redis, max_calls=1, window_seconds=-2.0)
    limiter = SlidingWindowRateLimiter(redis, max_calls=1, window_seconds=0.001)
    assert limiter is not None


class _FakeRedis:
    """Redis de mentira que registra cada EVAL y devuelve respuestas fijas."""

    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[Any, ...]] = []

    async def eval(self, script: str, numkeys: int, *keys_and_args: Any) -> Any:
        self.calls.append((script, numkeys, *keys_and_args))
        return self._responses.pop(0)


async def test_sliding_window_rate_limiter_check__builds_single_atomic_eval() -> None:
    """Cubre SlidingWindowRateLimiter.check: UNA EVAL con clave, tiempos y member."""
    fake = _FakeRedis(responses=[[1, 0]])
    limiter = SlidingWindowRateLimiter(
        cast(redis_async.Redis, fake), max_calls=2, window_seconds=2.5, now=lambda: 1000.0
    )
    result = await limiter.check("agente-u")
    assert result == RateLimitResult(allowed=True, retry_after=None)
    assert len(fake.calls) == 1
    script, numkeys, *args = fake.calls[0]
    assert script == SLIDING_WINDOW_LUA
    assert numkeys == 1
    assert args[0] == "rl:agente-u"
    assert args[1] == 1_000_000  # now_ms = int(1000.0 * 1000)
    assert args[2] == 2500  # window_ms = int(2.5 * 1000)
    assert args[3] == 2  # max_calls
    # member: "1000000-<hex32>" (unicidad probada en test_build_member)
    assert args[4].startswith("1000000-")
    assert len(args[4]) == len("1000000-") + 32


async def test_sliding_window_rate_limiter_check__maps_denied_response_to_seconds() -> None:
    """Cubre SlidingWindowRateLimiter.check: [0, retry_ms] → retry_after en segundos."""
    fake = _FakeRedis(responses=[[0, 1500]])
    limiter = SlidingWindowRateLimiter(
        cast(redis_async.Redis, fake), max_calls=1, window_seconds=60.0, now=lambda: 0.0
    )
    result = await limiter.check("agente-d")
    assert result == RateLimitResult(allowed=False, retry_after=1.5)


# --- RateLimitExceededError -----------------------------------------------------


def test_rate_limit_exceeded_error__fields_and_value() -> None:
    """Cubre RateLimitExceededError: keyword-only y retry_after accesible."""
    error = RateLimitExceededError(retry_after=1.25)
    assert isinstance(error, Exception)
    assert error.retry_after == 1.25
    with pytest.raises(TypeError):
        RateLimitExceededError(1.25)  # type: ignore[call-arg]  # retry_after es kw-only
