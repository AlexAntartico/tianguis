"""Pruebas unitarias de la configuración structlog (:mod:`tianguis.logging`)."""

from __future__ import annotations

import json
from typing import Any

import pytest
import structlog

from tianguis.config import Settings
from tianguis.logging import SENSITIVE_KEYS, configure_logging, redact_sensitive

pytestmark = pytest.mark.unit


def _settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)


def _run_chain(event: dict[str, Any]) -> str:
    """Corre la cadena de procesadores configurada sobre ``event`` y renderiza."""
    rendered: Any = dict(event)
    for processor in structlog.get_config()["processors"]:
        rendered = processor(None, "info", rendered)
    assert isinstance(rendered, str)
    return rendered


# --- redact_sensitive --------------------------------------------------------------


def test_redact_sensitive__removes_every_sensitive_key() -> None:
    """El procesador ELIMINA del evento toda clave de SENSITIVE_KEYS."""
    event: dict[str, Any] = {
        "event": "tool_call",
        "token": "secreto",
        "agent_token": "secreto",
        "token_hash": "abc" * 21,
        "pepper": "dev-only-pepper",
        "authorization": "Bearer secreto",
        "password": "secreto",
        "untrusted_text": {"title": "titulo", "body": "cuerpo"},
        "api_key": "secreto-api",
        "jev_api_key": "secreto-jev",
        "deepseek_api_key": "secreto-deepseek",
        "cursor_signing_key": "secreto-cursor",
    }

    redacted = redact_sensitive(None, "info", dict(event))

    for key in SENSITIVE_KEYS:
        assert key not in redacted
    assert redacted["event"] == "tool_call"


def test_redact_sensitive__keeps_non_sensitive_keys() -> None:
    """Las claves no sensibles quedan intactas."""
    event: dict[str, Any] = {
        "event": "tool_call",
        "tool": "post_ad",
        "agent_id": "00000000-0000-4000-8000-000000000001",
        "result": "ok",
    }

    redacted = redact_sensitive(None, "info", dict(event))

    assert redacted == event


def test_redact_sensitive__handles_missing_keys() -> None:
    """Un evento sin claves sensibles se devuelve igual (sin KeyError)."""
    event: dict[str, Any] = {"event": "otro"}

    assert redact_sensitive(None, "info", dict(event)) == event


def test_sensitive_keys__contains_expected_set() -> None:
    """El conjunto sensible es exacto (tokens, hashes, pepper, llaves LLM y untrusted)."""
    assert (
        frozenset(
            {
                "token",
                "agent_token",
                "token_hash",
                "pepper",
                "authorization",
                "password",
                "untrusted_text",
                "api_key",
                "jev_api_key",
                "deepseek_api_key",
                "cursor_signing_key",
            }
        )
        == SENSITIVE_KEYS
    )


# --- configure_logging -------------------------------------------------------------


def test_configure_logging__chain_renders_json_without_sensitive_keys() -> None:
    """La cadena configurada redacta y renderiza un evento JSON válido."""
    configure_logging(_settings())

    rendered = _run_chain(
        {
            "event": "tool_call",
            "tool": "list_taxonomy",
            "agent_id": "00000000-0000-4000-8000-000000000001",
            "result": "ok",
            "token": "secreto",
            "token_hash": "f" * 64,
            "untrusted_text": {"title": "titulo", "body": "cuerpo"},
        }
    )

    parsed = json.loads(rendered)
    assert parsed["event"] == "tool_call"
    assert parsed["tool"] == "list_taxonomy"
    assert parsed["agent_id"] == "00000000-0000-4000-8000-000000000001"
    assert parsed["result"] == "ok"
    assert parsed["level"] == "info"
    assert "timestamp" in parsed  # ISO-8601 UTC del TimeStamper
    for key in SENSITIVE_KEYS:
        assert key not in parsed


def test_configure_logging__first_processor_is_redact_sensitive() -> None:
    """redact_sensitive encabeza la cadena (nada sensible pasa al render)."""
    configure_logging(_settings())

    processors = structlog.get_config()["processors"]
    assert processors[0] is redact_sensitive
    assert len(processors) == 4


def test_configure_logging__is_idempotent() -> None:
    """Dos llamadas seguidas no explotan y dejan la cadena operativa."""
    configure_logging(_settings())
    configure_logging(_settings())

    rendered = _run_chain({"event": "tool_call", "tool": "get_ad", "result": "ok"})

    parsed = json.loads(rendered)
    assert parsed["tool"] == "get_ad"
    assert parsed["result"] == "ok"
