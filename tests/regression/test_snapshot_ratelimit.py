"""Snapshot de regresión del rate limit: tabla dorada y estructura del resultado.

Cubre ``sliding_window_decision`` (tabla dorada con casos fijos, sin reloj real)
y la estructura observable de ``RateLimitResult`` (allowed False → retry_after
> 0). No congela nada que dependa del reloj real.
"""

from __future__ import annotations

import dataclasses

import pytest
from syrupy.assertion import SnapshotAssertion

from tests.support import canonical_json
from tianguis.mcp_server.ratelimit import RateLimitResult, sliding_window_decision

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
