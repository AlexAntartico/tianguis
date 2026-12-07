"""Normalización NFKC y saneamiento Unicode para entradas externas (hallazgo F-04).

Reglas aplicadas en ``post_ad`` a ``title``, ``body``, ``location`` y a todas
las claves y valores ``str`` (recursivos) de ``attributes``:

1. NUL (``\\x00``) se rechaza con el detalle fijo ``text must not contain NUL``
   (conservando compatibilidad exacta con R2-01).
2. Categoría Unicode ``Cc`` (controles C0/C1) se rechaza salvo ``\\n`` y ``\\t``.
3. Categoría Unicode ``Cf`` (controles bidi ``U+202A-202E`` y ``U+2066-2069``,
   zero-width ``U+200B-200D``, ``U+FEFF``, ``U+2060``, ``U+00AD``, etc.) se rechaza.
4. Bloque Tags completo ``U+E0000-U+E007F`` (incluido ``U+E0000`` no asignado) se rechaza.
5. Se normaliza a ``NFKC`` y se vuelve a validar que la normalización no produzca
   caracteres prohibidos ni colisiones de claves dentro del mismo objeto JSON.
6. El texto normal en español (acentos, ``ñ``, ``ü``, signos ``¿¡``) y emojis
   estándar pasan intactos o normalizados a su forma compuesta NFKC.
"""

from __future__ import annotations

import unicodedata
from typing import Any, Final

#: Caracteres de control (categoría Cc) explícitamente permitidos.
ALLOWED_CONTROL_CHARS: Final[frozenset[str]] = frozenset({"\n", "\t"})

#: Rango inclusivo del bloque Unicode Tags (``U+E0000`` .. ``U+E007F``).
TAGS_BLOCK_START: Final[int] = 0xE0000
TAGS_BLOCK_END: Final[int] = 0xE007F

#: Mensajes fijos de error (nunca reflejan el contenido externo).
DETAIL_NUL: Final[str] = "text must not contain NUL"
DETAIL_CONTROL: Final[str] = "text contains forbidden Unicode control characters"
DETAIL_FORMAT: Final[str] = "text contains forbidden Unicode format characters"
DETAIL_TAGS: Final[str] = "text contains forbidden Unicode tag characters"
DETAIL_KEY_COLLISION: Final[str] = "duplicate key after Unicode normalization"


class UnsafeUnicodeError(ValueError):
    """Entrada rechazada por contener caracteres Unicode prohibidos o colisión NFKC."""

    def __init__(self, detail: str, *, reason: str) -> None:
        super().__init__(detail)
        self.detail = detail
        self.reason = reason


def _check_string_characters(text: str) -> None:
    """Valida que ``text`` no contenga NUL, Cc (salvo \\n/\\t), Cf ni Tags."""
    for char in text:
        if char == "\x00":
            raise UnsafeUnicodeError(DETAIL_NUL, reason="nul")
        codepoint = ord(char)
        if TAGS_BLOCK_START <= codepoint <= TAGS_BLOCK_END:
            raise UnsafeUnicodeError(DETAIL_TAGS, reason="tag_char")
        category = unicodedata.category(char)
        if category == "Cc" and char not in ALLOWED_CONTROL_CHARS:
            raise UnsafeUnicodeError(DETAIL_CONTROL, reason="control_char")
        if category == "Cf":
            raise UnsafeUnicodeError(DETAIL_FORMAT, reason="format_char")


def sanitize_text(text: str) -> str:
    """Valida caracteres prohibidos y normaliza ``text`` con Unicode NFKC."""
    _check_string_characters(text)
    normalized = unicodedata.normalize("NFKC", text)
    _check_string_characters(normalized)
    return normalized


def sanitize_json_strings(value: Any) -> Any:
    """Normaliza NFKC y valida recursivamente claves y valores ``str`` sin mutar ``value``.

    Conserva literalmente ``int``, ``float``, ``bool``, ``None`` y contenedores vacíos.
    """
    if isinstance(value, str):
        return sanitize_text(value)
    if isinstance(value, dict):
        cleaned: dict[Any, Any] = {}
        for key, item in value.items():
            clean_key = sanitize_text(key) if isinstance(key, str) else key
            if clean_key in cleaned:
                raise UnsafeUnicodeError(DETAIL_KEY_COLLISION, reason="key_collision")
            cleaned[clean_key] = sanitize_json_strings(item)
        return cleaned
    if isinstance(value, list):
        return [sanitize_json_strings(item) for item in value]
    return value
