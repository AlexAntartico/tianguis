"""Pruebas unitarias de :func:`tests.support.canonical_json`."""

from __future__ import annotations

import pytest

from tests.support import canonical_json

pytestmark = pytest.mark.unit


def test_canonical_json__orders_keys_deterministically() -> None:
    first = canonical_json({"z": 1, "a": {"y": 2, "b": 3}})
    second = canonical_json({"a": {"b": 3, "y": 2}, "z": 1})

    assert first == second
    assert first == '{\n  "a": {\n    "b": 3,\n    "y": 2\n  },\n  "z": 1\n}'


def test_canonical_json__preserves_unicode_unescaped() -> None:
    rendered = canonical_json({"texto": "años — tíanguis"})

    assert "años — tíanguis" in rendered
    assert "\\u" not in rendered


def test_canonical_json__indents_two_spaces() -> None:
    assert canonical_json({"lista": [1, 2]}) == '{\n  "lista": [\n    1,\n    2\n  ]\n}'


def test_canonical_json__roundtrips_through_json_loads() -> None:
    import json

    original = {"b": [1, {"c": None}], "a": True}

    assert json.loads(canonical_json(original)) == original
