"""Taxonomía de tianguis: claves ``CAT:SUB``, su validación y carga del seed.

Reglas del formato (``docs/ARCHITECTURE.md`` §5):

- cada nivel de la clave usa **3 caracteres** del alfabeto de **32 símbolos**
  ``A-Z`` + ``2-9`` **sin** ``O``, ``I``, ``0`` ni ``1``;
- el nivel de categoría es un solo segmento (``CMP``) y el de subcategoría usa
  el formato ``CAT:SUB`` (``CMP:LAP``), con ``:`` como único separador.

El alfabeto excluye los caracteres que se confunden al leer o transcribir
(``O``/``0`` e ``I``/``1``). Los códigos son estrictos: se exigen mayúsculas y
no se normaliza la entrada; cualquier variante se rechaza con un código de
error estable para que un agente reaccione sin interpretar texto libre.

Además del validador, este módulo define el modelo del archivo semilla
(``seeds/taxonomy.yaml``) y :func:`load_taxonomy`, que valida las claves y los
``attr_schema`` (JSON Schema) antes de que el seed toque la base de datos.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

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


#: Ruta por defecto del seed dentro del repositorio (``seeds/taxonomy.yaml``).
DEFAULT_TAXONOMY_PATH = Path(__file__).resolve().parents[3] / "seeds" / "taxonomy.yaml"


class TaxonomyError(ValueError):
    """El archivo de taxonomía no se puede leer o no respeta el formato esperado."""


def _validate_attr_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Valida que ``schema`` sea un JSON Schema de objeto estricto y lo devuelve."""
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise ValueError(f"invalid JSON Schema: {exc.message}") from exc
    if schema.get("type") != "object":
        raise ValueError("attr_schema must be a JSON Schema with type 'object'")
    if schema.get("additionalProperties") is not False:
        raise ValueError("attr_schema must set additionalProperties: false")
    # ``check_schema`` ya garantiza los tipos del meta-esquema; estas guardas
    # son defensivas para no depender de esa implementación.
    properties = schema.get("properties", {})
    if not isinstance(properties, dict):  # pragma: no cover - meta-esquema inválido
        raise ValueError("attr_schema properties must be a mapping")
    required = schema.get("required", [])
    if not isinstance(required, list):  # pragma: no cover - meta-esquema inválido
        raise ValueError("attr_schema required must be a list")
    unknown = [name for name in required if name not in properties]
    if unknown:
        raise ValueError(f"required fields are not defined in properties: {unknown!r}")
    for name, property_schema in properties.items():
        if not isinstance(property_schema, dict) or "type" not in property_schema:
            raise ValueError(f"property {name!r} must declare a JSON Schema type")
    return schema


class SubcategorySpec(BaseModel):
    """Subcategoría de la taxonomía (nivel que usan los anuncios)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1)
    synonyms: list[str] = Field(default_factory=list)
    excludes: list[str] = Field(default_factory=list)
    attr_schema: dict[str, Any]

    @field_validator("code")
    @classmethod
    def _check_code(cls, value: str) -> str:
        return validate_subcat(value)

    @field_validator("attr_schema")
    @classmethod
    def _check_attr_schema(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _validate_attr_schema(value)


class CategorySpec(BaseModel):
    """Categoría raíz de la taxonomía y sus subcategorías."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1)
    synonyms: list[str] = Field(default_factory=list)
    excludes: list[str] = Field(default_factory=list)
    attr_schema: dict[str, Any] | None = None
    subcategories: list[SubcategorySpec] = Field(min_length=1)

    @field_validator("code")
    @classmethod
    def _check_code(cls, value: str) -> str:
        return validate_category(value)

    @field_validator("attr_schema")
    @classmethod
    def _check_attr_schema(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return None
        return _validate_attr_schema(value)

    @model_validator(mode="after")
    def _check_subcategories(self) -> CategorySpec:
        codes = [subcategory.code for subcategory in self.subcategories]
        if len(set(codes)) != len(codes):
            raise ValueError(f"duplicated subcategory codes in {self.code!r}: {codes!r}")
        for subcategory in self.subcategories:
            parent, _ = split_subcat(subcategory.code)
            if parent != self.code:
                raise ValueError(
                    f"subcategory {subcategory.code!r} does not belong to {self.code!r}"
                )
        return self


@dataclass(frozen=True, slots=True)
class TaxonomyRow:
    """Fila de ``categories`` que produce el seed (categoría o subcategoría)."""

    code: str
    parent_code: str | None
    name: str
    description: str
    synonyms: list[str]
    excludes: list[str]
    attr_schema: dict[str, Any] | None


class Taxonomy(BaseModel):
    """Contenido validado de ``seeds/taxonomy.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: int = Field(default=1, ge=1)
    categories: list[CategorySpec] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_unique_keys(self) -> Taxonomy:
        codes = [category.code for category in self.categories]
        if len(set(codes)) != len(codes):
            raise ValueError(f"duplicated category codes: {codes!r}")
        keys = [row.code for row in self.rows()]
        if len(set(keys)) != len(keys):  # pragma: no cover - imposible por los validadores
            raise ValueError("duplicated taxonomy keys")
        return self

    def rows(self) -> list[TaxonomyRow]:
        """Filas ordenadas por código, con cada categoría antes que sus hijas."""
        rows: list[TaxonomyRow] = []
        for category in sorted(self.categories, key=lambda item: item.code):
            rows.append(
                TaxonomyRow(
                    code=category.code,
                    parent_code=None,
                    name=category.name,
                    description=category.description,
                    synonyms=list(category.synonyms),
                    excludes=list(category.excludes),
                    attr_schema=category.attr_schema,
                )
            )
            for subcategory in sorted(category.subcategories, key=lambda item: item.code):
                rows.append(
                    TaxonomyRow(
                        code=subcategory.code,
                        parent_code=category.code,
                        name=subcategory.name,
                        description=subcategory.description,
                        synonyms=list(subcategory.synonyms),
                        excludes=list(subcategory.excludes),
                        attr_schema=subcategory.attr_schema,
                    )
                )
        return rows

    def all_keys(self) -> list[str]:
        """Todas las claves (categorías y subcategorías) en el orden del seed."""
        return [row.code for row in self.rows()]

    def subcategory_count(self) -> int:
        """Número de subcategorías del archivo."""
        return sum(len(category.subcategories) for category in self.categories)


def _prevalidate_keys(raw: object) -> None:
    """Valida las claves del YAML crudo para conservar el código estable de error."""
    if not isinstance(raw, dict):
        raise TaxonomyError("top-level YAML value must be a mapping")
    categories = raw.get("categories")
    if not isinstance(categories, list) or not categories:
        raise TaxonomyError("taxonomy must define a non-empty 'categories' list")
    for category in categories:
        if not isinstance(category, dict):
            raise TaxonomyError("each category must be a mapping")
        code = category.get("code")
        if not isinstance(code, str):
            raise TaxonomyError("each category must define a string 'code'")
        validate_category(code)
        subcategories = category.get("subcategories", [])
        if not isinstance(subcategories, list):
            raise TaxonomyError(f"'subcategories' of {code!r} must be a list")
        for subcategory in subcategories:
            if not isinstance(subcategory, dict):
                raise TaxonomyError(f"each subcategory of {code!r} must be a mapping")
            sub_code = subcategory.get("code")
            if not isinstance(sub_code, str):
                raise TaxonomyError(f"each subcategory of {code!r} must define a string 'code'")
            validate_subcat(sub_code)


def load_taxonomy(path: str | Path = DEFAULT_TAXONOMY_PATH) -> Taxonomy:
    """Carga y valida ``seeds/taxonomy.yaml``.

    Raises:
        InvalidTaxonomyKey: si alguna clave no cumple el formato ``CAT:SUB``.
        TaxonomyError: si el archivo no se puede leer, no es YAML o no cumple
            el esquema del seed (incluidos ``attr_schema`` inválidos).
    """
    taxonomy_path = Path(path)
    try:
        text = taxonomy_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise TaxonomyError(f"cannot read taxonomy file {taxonomy_path}: {exc}") from exc
    try:
        raw: object = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise TaxonomyError(f"invalid YAML in {taxonomy_path}: {exc}") from exc
    _prevalidate_keys(raw)
    try:
        return Taxonomy.model_validate(raw)
    except ValidationError as exc:
        raise TaxonomyError(f"invalid taxonomy in {taxonomy_path}: {exc}") from exc
