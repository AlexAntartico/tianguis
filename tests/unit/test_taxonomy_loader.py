"""Pruebas unitarias del parser del seed de taxonomía y de los datos del YAML.

Cubren ``tianguis.domain.taxonomy.load_taxonomy`` y los modelos Pydantic del
seed (``Taxonomy``, ``CategorySpec``, ``SubcategorySpec``), además de las
invariantes del archivo real ``seeds/taxonomy.yaml``. No tocan base de datos.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError as JsonSchemaValidationError

from tianguis.domain.taxonomy import (
    DEFAULT_TAXONOMY_PATH,
    ERROR_INVALID_CAT,
    ERROR_INVALID_SUBCAT,
    CategorySpec,
    InvalidTaxonomyKey,
    Taxonomy,
    TaxonomyError,
    load_taxonomy,
)

pytestmark = pytest.mark.unit


def _base_spec() -> dict[str, Any]:
    """Especificación mínima válida (una categoría con una subcategoría)."""
    return {
        "version": 1,
        "categories": [
            {
                "code": "CMP",
                "name": "Cómputo",
                "description": "Equipo de cómputo y accesorios.",
                "synonyms": ["pc", "computadora"],
                "excludes": ["audio"],
                "subcategories": [
                    {
                        "code": "CMP:LAP",
                        "name": "Laptops",
                        "description": "Computadoras portátiles.",
                        "synonyms": ["notebook"],
                        "excludes": ["desktops"],
                        "attr_schema": {
                            "type": "object",
                            "properties": {
                                "brand": {"type": "string", "description": "Marca"},
                            },
                            "required": ["brand"],
                            "additionalProperties": False,
                        },
                    }
                ],
            }
        ],
    }


def _write(tmp_path: Path, spec: object, *, name: str = "taxonomy.yaml") -> Path:
    """Escribe ``spec`` como YAML en ``tmp_path`` y devuelve la ruta."""
    path = tmp_path / name
    path.write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path


def _write_raw(tmp_path: Path, text: str, *, name: str = "taxonomy.yaml") -> Path:
    """Escribe YAML crudo (para probar archivos malformados)."""
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_load_taxonomy__accepts_a_valid_file(tmp_path: Path) -> None:
    taxonomy = load_taxonomy(_write(tmp_path, _base_spec()))

    assert taxonomy.version == 1
    assert taxonomy.all_keys() == ["CMP", "CMP:LAP"]
    assert taxonomy.subcategory_count() == 1
    assert taxonomy.rows()[1].parent_code == "CMP"


def test_load_taxonomy__accepts_a_string_path(tmp_path: Path) -> None:
    path = _write(tmp_path, _base_spec())

    assert load_taxonomy(str(path)).all_keys() == ["CMP", "CMP:LAP"]


def test_load_taxonomy__reports_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(TaxonomyError) as exc_info:
        load_taxonomy(tmp_path / "no-existe.yaml")

    assert "cannot read taxonomy file" in str(exc_info.value)


def test_load_taxonomy__rejects_malformed_yaml(tmp_path: Path) -> None:
    with pytest.raises(TaxonomyError) as exc_info:
        load_taxonomy(_write_raw(tmp_path, "categories: [unclosed"))

    assert "invalid YAML" in str(exc_info.value)


def test_load_taxonomy__rejects_non_mapping_documents(tmp_path: Path) -> None:
    with pytest.raises(TaxonomyError) as exc_info:
        load_taxonomy(_write_raw(tmp_path, "- solo\n- una lista\n"))

    assert "mapping" in str(exc_info.value)


def test_load_taxonomy__rejects_missing_categories(tmp_path: Path) -> None:
    with pytest.raises(TaxonomyError):
        load_taxonomy(_write(tmp_path, {"version": 1}))


def test_load_taxonomy__rejects_empty_categories(tmp_path: Path) -> None:
    with pytest.raises(TaxonomyError):
        load_taxonomy(_write(tmp_path, {"version": 1, "categories": []}))


def test_load_taxonomy__rejects_invalid_category_key(tmp_path: Path) -> None:
    spec = _base_spec()
    spec["categories"][0]["code"] = "CM"

    with pytest.raises(InvalidTaxonomyKey) as exc_info:
        load_taxonomy(_write(tmp_path, spec))

    assert exc_info.value.code == ERROR_INVALID_CAT


def test_load_taxonomy__rejects_invalid_subcategory_key(tmp_path: Path) -> None:
    spec = _base_spec()
    subcategory = spec["categories"][0]["subcategories"][0]
    subcategory["code"] = "CMP:OAP"  # O prohibida
    subcategory["name"] = "Otra"

    with pytest.raises(InvalidTaxonomyKey) as exc_info:
        load_taxonomy(_write(tmp_path, spec))

    assert exc_info.value.code == ERROR_INVALID_SUBCAT


def test_load_taxonomy__rejects_duplicate_category_codes(tmp_path: Path) -> None:
    spec = _base_spec()
    spec["categories"].append(dict(spec["categories"][0]))

    with pytest.raises(TaxonomyError) as exc_info:
        load_taxonomy(_write(tmp_path, spec))

    assert "duplicated category codes" in str(exc_info.value)


def test_load_taxonomy__rejects_duplicate_subcategory_codes(tmp_path: Path) -> None:
    spec = _base_spec()
    subcategories = spec["categories"][0]["subcategories"]
    subcategories.append(dict(subcategories[0]))

    with pytest.raises(TaxonomyError) as exc_info:
        load_taxonomy(_write(tmp_path, spec))

    assert "duplicated subcategory codes" in str(exc_info.value)


def test_load_taxonomy__rejects_subcategory_with_wrong_parent(tmp_path: Path) -> None:
    spec = _base_spec()
    spec["categories"][0]["subcategories"][0]["code"] = "TEL:SMT"

    with pytest.raises(TaxonomyError) as exc_info:
        load_taxonomy(_write(tmp_path, spec))

    assert "does not belong" in str(exc_info.value)


def test_load_taxonomy__rejects_missing_attr_schema(tmp_path: Path) -> None:
    spec = _base_spec()
    del spec["categories"][0]["subcategories"][0]["attr_schema"]

    with pytest.raises(TaxonomyError):
        load_taxonomy(_write(tmp_path, spec))


def test_load_taxonomy__rejects_an_invalid_json_schema(tmp_path: Path) -> None:
    spec = _base_spec()
    spec["categories"][0]["subcategories"][0]["attr_schema"]["properties"]["brand"] = {
        "type": "not-a-json-schema-type",
        "description": "Marca",
    }

    with pytest.raises(TaxonomyError) as exc_info:
        load_taxonomy(_write(tmp_path, spec))

    assert "invalid JSON Schema" in str(exc_info.value)


def test_load_taxonomy__rejects_non_object_attr_schema(tmp_path: Path) -> None:
    spec = _base_spec()
    spec["categories"][0]["subcategories"][0]["attr_schema"] = {
        "type": "array",
        "items": {"type": "string"},
        "additionalProperties": False,
    }

    with pytest.raises(TaxonomyError) as exc_info:
        load_taxonomy(_write(tmp_path, spec))

    assert "type 'object'" in str(exc_info.value)


def test_load_taxonomy__rejects_open_attr_schema(tmp_path: Path) -> None:
    spec = _base_spec()
    del spec["categories"][0]["subcategories"][0]["attr_schema"]["additionalProperties"]

    with pytest.raises(TaxonomyError) as exc_info:
        load_taxonomy(_write(tmp_path, spec))

    assert "additionalProperties" in str(exc_info.value)


def test_load_taxonomy__rejects_required_fields_not_defined_in_properties(
    tmp_path: Path,
) -> None:
    spec = _base_spec()
    spec["categories"][0]["subcategories"][0]["attr_schema"]["required"] = ["brand", "price"]

    with pytest.raises(TaxonomyError) as exc_info:
        load_taxonomy(_write(tmp_path, spec))

    assert "required fields" in str(exc_info.value)


def test_load_taxonomy__rejects_property_without_type(tmp_path: Path) -> None:
    spec = _base_spec()
    spec["categories"][0]["subcategories"][0]["attr_schema"]["properties"]["brand"] = {
        "description": "Marca"
    }

    with pytest.raises(TaxonomyError) as exc_info:
        load_taxonomy(_write(tmp_path, spec))

    assert "must declare a JSON Schema type" in str(exc_info.value)


def test_load_taxonomy__rejects_unknown_fields(tmp_path: Path) -> None:
    spec = _base_spec()
    spec["categories"][0]["subcategories"][0]["precio"] = 10

    with pytest.raises(TaxonomyError):
        load_taxonomy(_write(tmp_path, spec))


def test_load_taxonomy__rejects_missing_required_fields(tmp_path: Path) -> None:
    spec = _base_spec()
    del spec["categories"][0]["subcategories"][0]["name"]

    with pytest.raises(TaxonomyError):
        load_taxonomy(_write(tmp_path, spec))


def test_load_taxonomy__rejects_categories_without_subcategories(tmp_path: Path) -> None:
    spec = _base_spec()
    spec["categories"][0]["subcategories"] = []

    with pytest.raises(TaxonomyError):
        load_taxonomy(_write(tmp_path, spec))


def test_taxonomy__rows_yield_parents_before_children() -> None:
    taxonomy = Taxonomy.model_validate(
        {
            "categories": [
                {
                    "code": "TEL",
                    "name": "Telefonía",
                    "description": "Equipo móvil.",
                    "subcategories": [
                        {
                            "code": "TEL:SMT",
                            "name": "Smartphones",
                            "description": "Teléfonos.",
                            "attr_schema": _strict_object_schema("brand"),
                        }
                    ],
                },
                {
                    "code": "CMP",
                    "name": "Cómputo",
                    "description": "Equipo de cómputo.",
                    "subcategories": [
                        {
                            "code": "CMP:LAP",
                            "name": "Laptops",
                            "description": "Portátiles.",
                            "attr_schema": _strict_object_schema("brand"),
                        }
                    ],
                },
            ]
        }
    )

    keys = taxonomy.all_keys()

    assert keys == ["CMP", "CMP:LAP", "TEL", "TEL:SMT"]
    assert all(key.split(":")[0] in keys for key in keys if ":" in key)


def test_taxonomy__subcategory_count_sums_every_category() -> None:
    taxonomy = load_taxonomy()

    assert taxonomy.subcategory_count() == 42


def test_default_taxonomy_path__points_to_the_repository_seed() -> None:
    assert DEFAULT_TAXONOMY_PATH.name == "taxonomy.yaml"
    assert DEFAULT_TAXONOMY_PATH.parent.name == "seeds"
    assert DEFAULT_TAXONOMY_PATH.is_file()


def test_default_taxonomy__has_8_to_10_categories() -> None:
    taxonomy = load_taxonomy()

    assert 8 <= len(taxonomy.categories) <= 10


def test_default_taxonomy__starts_with_computing_category() -> None:
    taxonomy = load_taxonomy()

    assert taxonomy.categories[0].code == "CMP"
    assert taxonomy.categories[0].name == "Cómputo"


def test_default_taxonomy__each_category_has_4_to_6_subcategories() -> None:
    taxonomy = load_taxonomy()

    for category in taxonomy.categories:
        assert 4 <= len(category.subcategories) <= 6, category.code


def test_default_taxonomy__all_keys_are_unique_and_well_formed() -> None:
    taxonomy = load_taxonomy()

    keys = taxonomy.all_keys()
    assert len(keys) == len(set(keys))
    assert all(key.count(":") in {0, 1} for key in keys if key != "")
    for category in taxonomy.categories:
        for subcategory in category.subcategories:
            assert subcategory.code.startswith(f"{category.code}:")


def test_default_taxonomy__catalog_metadata_is_present() -> None:
    taxonomy = load_taxonomy()

    for category in taxonomy.categories:
        assert category.synonyms and category.excludes, category.code
        for subcategory in category.subcategories:
            assert subcategory.synonyms and subcategory.excludes, subcategory.code
            assert len(subcategory.description) >= 20, subcategory.code


def test_default_taxonomy__subcategories_define_strict_attr_schemas() -> None:
    taxonomy = load_taxonomy()

    for category in taxonomy.categories:
        for subcategory in category.subcategories:
            schema = subcategory.attr_schema
            assert schema["type"] == "object", subcategory.code
            assert schema["additionalProperties"] is False, subcategory.code
            assert schema["properties"], subcategory.code
            assert schema["required"], subcategory.code
            assert set(schema["required"]) <= set(schema["properties"]), subcategory.code


def test_default_taxonomy__laptop_attr_schema_validates_attributes() -> None:
    laptop = load_taxonomy().categories[0].subcategories[0]
    validator = Draft202012Validator(laptop.attr_schema)

    validator.validate({"brand": "Lenovo", "condition": "usado", "ram_gb": 16})
    with pytest.raises(JsonSchemaValidationError):
        validator.validate({"condition": "usado"})  # falta brand
    with pytest.raises(JsonSchemaValidationError):
        validator.validate({"brand": "Lenovo", "condition": "usado", "extra": 1})
    with pytest.raises(JsonSchemaValidationError):
        validator.validate({"brand": "Lenovo", "condition": "usado", "ram_gb": "16"})


def _strict_object_schema(required_field: str) -> dict[str, Any]:
    """JSON Schema estricto mínimo para usar en especificaciones de prueba."""
    return {
        "type": "object",
        "properties": {required_field: {"type": "string", "description": "Valor"}},
        "required": [required_field],
        "additionalProperties": False,
    }


@pytest.mark.parametrize(
    ("spec", "expected_message"),
    [
        (
            {"version": 1, "categories": ["texto"]},
            "each category must be a mapping",
        ),
        (
            {"version": 1, "categories": [{"code": 123}]},
            "must define a string 'code'",
        ),
        (
            {
                "version": 1,
                "categories": [
                    {"code": "CMP", "name": "Cómputo", "description": "x", "subcategories": "no"}
                ],
            },
            "'subcategories' of 'CMP' must be a list",
        ),
        (
            {
                "version": 1,
                "categories": [
                    {
                        "code": "CMP",
                        "name": "Cómputo",
                        "description": "x",
                        "subcategories": ["texto"],
                    }
                ],
            },
            "each subcategory of 'CMP' must be a mapping",
        ),
        (
            {
                "version": 1,
                "categories": [
                    {
                        "code": "CMP",
                        "name": "Cómputo",
                        "description": "x",
                        "subcategories": [{"code": 123}],
                    }
                ],
            },
            "must define a string 'code'",
        ),
    ],
)
def test_load_taxonomy__rejects_malformed_structure(
    tmp_path: Path,
    spec: object,
    expected_message: str,
) -> None:
    with pytest.raises(TaxonomyError) as exc_info:
        load_taxonomy(_write(tmp_path, spec))

    assert expected_message in str(exc_info.value)


def test_category_spec__accepts_an_explicit_null_attr_schema() -> None:
    category = load_taxonomy().categories[0]
    payload = category.model_dump()
    payload["attr_schema"] = None

    rebuilt = CategorySpec.model_validate(payload)

    assert rebuilt.attr_schema is None


def test_category_spec__validates_an_explicit_attr_schema() -> None:
    category = load_taxonomy().categories[0]
    schema = {
        "type": "object",
        "properties": {"modelo": {"type": "string", "description": "Modelo"}},
        "required": ["modelo"],
        "additionalProperties": False,
    }
    payload = category.model_dump()
    payload["attr_schema"] = schema

    rebuilt = CategorySpec.model_validate(payload)

    assert rebuilt.attr_schema == schema
