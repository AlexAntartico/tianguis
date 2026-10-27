"""Taxonomía de tianguis: claves ``CAT:SUB`` y su validación.

Reglas del formato (``docs/ARCHITECTURE.md`` §5):

- cada nivel de la clave usa **3 caracteres** del alfabeto de **32 símbolos**
  ``A-Z`` + ``2-9`` **sin** ``O``, ``I``, ``0`` ni ``1``;
- el nivel de categoría es un solo segmento (``CMP``) y el de subcategoría usa
  el formato ``CAT:SUB`` (``CMP:LAP``), con ``:`` como único separador.

El alfabeto excluye los caracteres que se confunden al leer o transcribir
(``O``/``0`` e ``I``/``1``). Los códigos son estrictos: se exigen mayúsculas y
no se normaliza la entrada; cualquier variante se rechaza con un código de
error estable para que un agente reaccione sin interpretar texto libre.
"""

from __future__ import annotations

#: Alfabeto permitido: 24 letras (A-Z sin O ni I) y 8 dígitos (2-9). 32 símbolos.
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
#: Longitud de cada nivel de la clave.
SEGMENT_LEN = 3
#: Separador entre el nivel de categoría y el de subcategoría.
SEPARATOR = ":"
#: Longitud de un código de categoría (``CMP``).
CATEGORY_CODE_LEN = SEGMENT_LEN
#: Longitud de un código de subcategoría (``CMP:LAP``).
SUBCAT_CODE_LEN = 2 * SEGMENT_LEN + len(SEPARATOR)

#: Código estable de error para una clave de categoría inválida.
ERROR_INVALID_CAT = "INVALID_CAT"
#: Código estable de error para una clave de subcategoría inválida.
ERROR_INVALID_SUBCAT = "INVALID_SUBCAT"


class InvalidTaxonomyKey(ValueError):
    """Clave de taxonomía inválida (código estable en ``code``).

    ``code`` es ``INVALID_CAT`` o ``INVALID_SUBCAT`` para que los llamadores
    (y, más adelante, las herramientas MCP) puedan responder sin analizar el
    mensaje en lenguaje natural.
    """

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def is_valid_segment(segment: str) -> bool:
    """Indica si ``segment`` es un nivel válido (3 caracteres del alfabeto)."""
    return len(segment) == SEGMENT_LEN and all(char in ALPHABET for char in segment)


def is_valid_category(code: str) -> bool:
    """Indica si ``code`` es una clave de categoría válida (``CMP``)."""
    return is_valid_segment(code)


def is_valid_subcat(code: str) -> bool:
    """Indica si ``code`` es una clave de subcategoría válida (``CMP:LAP``)."""
    parts = code.split(SEPARATOR)
    return len(parts) == 2 and all(is_valid_segment(part) for part in parts)


def validate_category(code: str) -> str:
    """Valida una clave de categoría y la devuelve; si no, lanza la excepción."""
    if not is_valid_category(code):
        raise InvalidTaxonomyKey(
            f"invalid category code {code!r}: expected {SEGMENT_LEN} characters "
            f"from the allowed alphabet {ALPHABET!r}",
            code=ERROR_INVALID_CAT,
        )
    return code


def validate_subcat(code: str) -> str:
    """Valida una clave de subcategoría y la devuelve; si no, lanza la excepción."""
    if not is_valid_subcat(code):
        raise InvalidTaxonomyKey(
            f"invalid subcategory code {code!r}: expected format 'CAT:SUB' with "
            f"{SEGMENT_LEN} characters per level from the allowed alphabet {ALPHABET!r}",
            code=ERROR_INVALID_SUBCAT,
        )
    return code


def split_subcat(code: str) -> tuple[str, str]:
    """Divide una subcategoría validada en ``(categoría, subcategoría)``."""
    validate_subcat(code)
    parent, child = code.split(SEPARATOR)
    return parent, child
