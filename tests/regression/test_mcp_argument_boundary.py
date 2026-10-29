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
