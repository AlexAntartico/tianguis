"""Ejemplos representativos de ``attr_schema`` por subcategoría (corrección P2c).

La verificación Codex encontró que ``SRV:CLA`` prometía clases «para todos los
niveles» mientras su ``attr_schema`` restringe ``level`` a
``primaria, secundaria, universidad, adultos``. La descripción se alineó con el
enum (sin cambiar vocabulario); estos tests congelan ejemplos válidos e
inválidos para que la coherencia semántica no se pierda de nuevo.
"""

from __future__ import annotations

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError as JsonSchemaValidationError

from tianguis.domain.taxonomy import load_taxonomy

pytestmark = pytest.mark.unit


def _schema(code: str) -> Draft202012Validator:
    taxonomy = load_taxonomy()
    parent = code.split(":")[0]
    category = next(item for item in taxonomy.categories if item.code == parent)
    subcategory = next(item for item in category.subcategories if item.code == code)
    return Draft202012Validator(subcategory.attr_schema)


def test_srv_cla__description_matches_enum_levels() -> None:
    taxonomy = load_taxonomy()
    category = next(item for item in taxonomy.categories if item.code == "SRV")
    subcategory = next(item for item in category.subcategories if item.code == "SRV:CLA")

    levels = subcategory.attr_schema["properties"]["level"]["enum"]

    assert levels == ["primaria", "secundaria", "universidad", "adultos"]
    for level in levels:
        assert level in subcategory.description
    assert "todos los niveles" not in subcategory.description


def test_srv_cla__accepts_representative_valid_example() -> None:
    _schema("SRV:CLA").validate(
        {"subject": "Matemáticas", "level": "universidad", "mode": "en_linea"}
    )
    _schema("SRV:CLA").validate(
        {"subject": "Lectura", "level": "primaria", "mode": "presencial", "duration_min": 45}
    )


def test_srv_cla__rejects_levels_outside_the_enum() -> None:
    for invalid_level in ("preparatoria", "preescolar", "kinder", "maestría", ""):
        with pytest.raises(JsonSchemaValidationError):
            _schema("SRV:CLA").validate(
                {"subject": "Matemáticas", "level": invalid_level, "mode": "en_linea"}
            )


def test_srv_cla__rejects_missing_required_fields() -> None:
    with pytest.raises(JsonSchemaValidationError):
        _schema("SRV:CLA").validate({"subject": "Matemáticas", "mode": "en_linea"})
