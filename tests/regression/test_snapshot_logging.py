"""Regresión del logging D8: dorado del evento redactado y renderizado.

Congela la línea JSON que produce la cadena de structlog para un
``tool_call`` con claves sensibles: el dorado NO contiene token, hash,
pepper, Authorization ni ``untrusted_text`` (D8).
"""

from __future__ import annotations

import json
from typing import Any

import pytest
import structlog
from syrupy.assertion import SnapshotAssertion

from tests.support import canonical_json
from tianguis.config import Settings
from tianguis.logging import configure_logging

pytestmark = pytest.mark.regression


def _run_chain(event: dict[str, Any]) -> str:
    """Corre la cadena de procesadores configurada sobre ``event`` y renderiza."""
    rendered: Any = dict(event)
    for processor in structlog.get_config()["processors"]:
        rendered = processor(None, "info", rendered)
    assert isinstance(rendered, str)
    return rendered


def test_configure_logging__redacted_event_line_golden_snapshot(
    snapshot: SnapshotAssertion,
) -> None:
    """La línea renderizada de un tool_call con secretos queda redactada (D8)."""
    configure_logging(Settings(_env_file=None))

    rendered = _run_chain(
        {
            "event": "tool_call",
            "tool": "post_ad",
            "agent_id": "00000000-0000-4000-8000-000000000001",
            "result": "ok",
            "token": "secreto-de-prueba",
            "token_hash": "f" * 64,
            "pepper": "dev-only-pepper",
            "authorization": "Bearer secreto",
            "untrusted_text": {"title": "titulo", "body": "cuerpo"},
        }
    )

    parsed = json.loads(rendered)
    for sensitive in ("token", "token_hash", "pepper", "authorization", "untrusted_text"):
        assert sensitive not in parsed
    parsed["timestamp"] = "<ts>"  # único campo volátil de la línea
    assert canonical_json(parsed) == snapshot
