"""Pruebas unitarias de normalización NFKC y saneamiento Unicode (F-04)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest

from tianguis.domain.sanitize import (
    DETAIL_CONTROL,
    DETAIL_FORMAT,
    DETAIL_KEY_COLLISION,
    DETAIL_NUL,
    DETAIL_TAGS,
    UnsafeUnicodeError,
    sanitize_json_strings,
    sanitize_text,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Laptop seminueva en México ñ áéíóúü ¿¡", "Laptop seminueva en México ñ áéíóúü ¿¡"),
        ("Cafe\u0301 en Ciudad de Me\u0301xico", "Café en Ciudad de México"),
        ("A\u0301rbol n\u0303o\u0301n\u0303o", "Árbol ñóño"),
        ("Laptop \uff2c\uff45\uff4e\uff4f\uff56\uff4f 16GB", "Laptop Lenovo 16GB"),
        ("Línea 1\n\tLínea 2 con tab", "Línea 1\n\tLínea 2 con tab"),
        ("¡Excelente estado! 💻🔥🙂🚫❤️", "¡Excelente estado! 💻🔥🙂🚫❤️"),
        ("", ""),
    ],
    ids=[
        "spanish-composed",
        "spanish-decomposed-nfkc",
        "spanish-combining-marks",
        "fullwidth-nfkc",
        "newline-and-tab-allowed",
        "emojis-and-spanish-punctuation",
        "empty-string",
    ],
)
def test_sanitize_text__normalizes_valid_spanish_and_emoji(raw: str, expected: str) -> None:
    """sanitize_text aplica NFKC y preserva español con acentos, emoji, \\n y \\t."""
    assert sanitize_text(raw) == expected


def test_sanitize_text__rejects_nul_with_r201_detail() -> None:
    """sanitize_text rechaza NUL conservando el detalle exacto R2-01."""
    with pytest.raises(UnsafeUnicodeError) as excinfo:
        sanitize_text("hola\x00mundo")

    assert excinfo.value.reason == "nul"
    assert excinfo.value.detail == DETAIL_NUL


@pytest.mark.parametrize(
    "char",
    [
        "\x01",
        "\x07",
        "\x08",
        "\x0b",
        "\x0c",
        "\r",
        "\x1b",
        "\x1f",
        "\x7f",
        "\x80",
        "\x85",
        "\x9f",
    ],
    ids=[
        "SOH",
        "BEL",
        "BS",
        "VT",
        "FF",
        "CR",
        "ESC",
        "US",
        "DEL",
        "PAD",
        "NEL",
        "APC",
    ],
)
def test_sanitize_text__rejects_cc_control_characters_except_lf_and_tab(char: str) -> None:
    """sanitize_text rechaza toda categoría Cc salvo \\n y \\t."""
    with pytest.raises(UnsafeUnicodeError) as excinfo:
        sanitize_text(f"texto{char}malicioso")

    assert excinfo.value.reason == "control_char"
    assert excinfo.value.detail == DETAIL_CONTROL
    assert "malicioso" not in excinfo.value.detail


@pytest.mark.parametrize(
    "char",
    [
        "\u202a",  # LRE
        "\u202b",  # RLE
        "\u202c",  # PDF
        "\u202d",  # LRO
        "\u202e",  # RLO
        "\u2066",  # LRI
        "\u2067",  # RLI
        "\u2068",  # FSI
        "\u2069",  # PDI
        "\u200b",  # ZWSP
        "\u200c",  # ZWNJ
        "\u200d",  # ZWJ
        "\u200e",  # LRM
        "\u200f",  # RLM
        "\u2060",  # WORD JOINER
        "\ufeff",  # BOM / ZWNBSP
        "\u00ad",  # SOFT HYPHEN
    ],
    ids=[
        "LRE",
        "RLE",
        "PDF",
        "LRO",
        "RLO",
        "LRI",
        "RLI",
        "FSI",
        "PDI",
        "ZWSP",
        "ZWNJ",
        "ZWJ",
        "LRM",
        "RLM",
        "WJ",
        "BOM",
        "SHY",
    ],
)
def test_sanitize_text__rejects_cf_bidi_and_zero_width_characters(char: str) -> None:
    """sanitize_text rechaza categoría Cf (bidi U+202A-202E, U+2066-2069 y zero-width)."""
    with pytest.raises(UnsafeUnicodeError) as excinfo:
        sanitize_text(f"Laptop{char}ignora")

    assert excinfo.value.reason == "format_char"
    assert excinfo.value.detail == DETAIL_FORMAT
    assert "ignora" not in excinfo.value.detail


@pytest.mark.parametrize(
    "codepoint",
    [0xE0000, 0xE0001, 0xE0020, 0xE0041, 0xE007F],
    ids=["E0000", "E0001", "E0020", "E0041", "E007F"],
)
def test_sanitize_text__rejects_unicode_tags_block(codepoint: int) -> None:
    """sanitize_text rechaza el bloque Tags U+E0000-U+E007F completo."""
    with pytest.raises(UnsafeUnicodeError) as excinfo:
        sanitize_text(f"anuncio{chr(codepoint)}oculto")

    assert excinfo.value.reason == "tag_char"
    assert excinfo.value.detail == DETAIL_TAGS
    assert "oculto" not in excinfo.value.detail


def test_sanitize_json_strings__normalizes_nested_keys_and_values_without_mutating() -> None:
    """sanitize_json_strings normaliza claves/valores recursivamente sin mutar ni podar."""
    raw: dict[str, Any] = {
        "\uff42rand": "Le\u0301novo",
        "ram_gb": 16,
        "flag": False,
        "empty_list": [],
        "empty_dict": {},
        "null_val": None,
        "nested": [{"\uff4eote": "Café\n\t🙂"}],
    }
    snapshot_raw = deepcopy(raw)

    cleaned = sanitize_json_strings(raw)

    assert raw == snapshot_raw  # sin mutar el input del llamador
    assert cleaned == {
        "brand": "Lénovo",
        "ram_gb": 16,
        "flag": False,
        "empty_list": [],
        "empty_dict": {},
        "null_val": None,
        "nested": [{"note": "Café\n\t🙂"}],
    }


@pytest.mark.parametrize(
    ("payload", "expected_reason"),
    [
        ({"brand\u200b": "Acme"}, "format_char"),
        ({"brand": "Acme\u202e"}, "format_char"),
        ({"nested": [{"k": "v\x1b"}]}, "control_char"),
        ({"nested": [{"k\U000e0041": "v"}]}, "tag_char"),
        ({"brand": "A", "\uff42rand": "B"}, "key_collision"),
    ],
    ids=["zwsp-key", "bidi-value", "esc-nested", "tag-nested-key", "nfkc-key-collision"],
)
def test_sanitize_json_strings__rejects_forbidden_unicode_and_key_collisions(
    payload: dict[str, Any], expected_reason: str
) -> None:
    """sanitize_json_strings rechaza caracteres prohibidos y colisiones tras NFKC."""
    with pytest.raises(UnsafeUnicodeError) as excinfo:
        sanitize_json_strings(payload)

    assert excinfo.value.reason == expected_reason
    if expected_reason == "key_collision":
        assert excinfo.value.detail == DETAIL_KEY_COLLISION
