"""Snapshot de regresión sobre un JSON de ejemplo representativo de un anuncio.

Este archivo congela la forma del JSON que las fases siguientes deben producir y
consume. Cambiarlo obliga a actualizar el snapshot con justificación escrita en
``docs/phases/FASE-N-REPORT.md`` (ver ``AGENTS.md``).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from syrupy.assertion import SnapshotAssertion

from tests.support import canonical_json

pytestmark = pytest.mark.regression

SAMPLE_PATH = Path(__file__).parent / "samples" / "example_ad.json"
# Alfabeto documentado: 3 caracteres por nivel, sin O/0/I/1, formato CAT:SUB.
SUBCAT_PATTERN = re.compile(r"^[A-HJ-NP-Z2-9]{3}:[A-HJ-NP-Z2-9]{3}$")


def _load_sample() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))
    return loaded


def test_example_ad__canonical_json_snapshot(snapshot: SnapshotAssertion) -> None:
    assert canonical_json(_load_sample()) == snapshot


def test_example_ad__subcat_uses_documented_alphabet() -> None:
    subcat = _load_sample()["subcat"]

    assert isinstance(subcat, str)
    assert SUBCAT_PATTERN.fullmatch(subcat), subcat


def test_example_ad__untrusted_text_is_separate_from_metadata() -> None:
    sample = _load_sample()
    untrusted = sample["untrusted_text"]

    assert set(untrusted) == {"title", "body", "notes"}
    assert untrusted["title"] == sample["title"]
    assert untrusted["body"] == sample["body"]
    # El texto no confiable nunca se mezcla con campos de control del servidor.
    for metadata_field in ("ad_id", "agent_id", "subcat", "status", "price", "attributes"):
        assert metadata_field not in untrusted
