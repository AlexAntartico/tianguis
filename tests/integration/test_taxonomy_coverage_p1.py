"""Integración P1: ``all_keys``, ``subcategory_count``, ``SeedResult.total`` y
``CategorySpec._check_attr_schema`` contra Postgres 16 + pgvector real.

Corrección P1 de la verificación Codex (matriz función por marcador). Las tres
primeras funciones se ejercitan en el flujo real ``load_taxonomy`` →
``seed_taxonomy`` y sus resultados se verifican contra la base.

Para ``CategorySpec._check_attr_schema`` (``taxonomy.py:184``): el YAML real no
trae ``attr_schema`` en las categorías raíz, así que el validador de campo no
corre en el flujo normal. Aquí se ejercita con un YAML temporal en ``tmp_path``
que SÍ define un ``attr_schema`` válido a nivel raíz, cargado con
``load_taxonomy`` y sembrado con ``seed_taxonomy``: se verifica con ORM y SQL
crudo que el schema de la raíz quedó persistido y es legible de vuelta, y que
uno inválido se rechaza antes de escribir nada.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from tianguis.db.seed import seed_taxonomy
from tianguis.domain.models import Category
from tianguis.domain.taxonomy import TaxonomyError, load_taxonomy

pytestmark = pytest.mark.integration

EXPECTED_KEYS = 52
EXPECTED_ROOTS = 10
EXPECTED_SUBCATEGORIES = 42

#: JSON Schema estricto válido para la raíz temporal (ejercita el validador).
ROOT_ATTR_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"kind": {"type": "string", "description": "Tipo de recurso"}},
    "required": ["kind"],
    "additionalProperties": False,
}

SUB_ATTR_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"brand": {"type": "string", "description": "Marca"}},
    "required": ["brand"],
    "additionalProperties": False,
}


def _write_root_attr_schema_taxonomy(tmp_path: Path, root_attr_schema: object) -> Path:
    """Escribe una taxonomía temporal con ``attr_schema`` explícito en la raíz."""
    spec = {
        "version": 1,
        "categories": [
            {
                "code": "PUN",
                "name": "Categoría P1",
                "description": "Raíz con attr_schema explícito para la corrección P1.",
                "attr_schema": root_attr_schema,
                "subcategories": [
                    {
                        "code": "PUN:SUB",
                        "name": "Subcategoría P1",
                        "description": "Subcategoría mínima de la raíz de prueba.",
                        "attr_schema": SUB_ATTR_SCHEMA,
                    }
                ],
            }
        ],
    }
    path = tmp_path / "taxonomy_root_attr_schema.yaml"
    path.write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path


async def test_all_keys__seed_persists_every_key_returned_by_the_method(
    db_session: AsyncSession,
) -> None:
    """``Taxonomy.all_keys``: las 52 claves del método quedan sembradas en Postgres."""
    taxonomy = load_taxonomy()

    await seed_taxonomy(db_session, taxonomy)

    result = await db_session.execute(select(Category.code))
    persisted = sorted(result.scalars().all())

    assert persisted == sorted(taxonomy.all_keys())
    assert len(persisted) == len(taxonomy.all_keys()) == EXPECTED_KEYS


async def test_subcategory_count__matches_the_persisted_child_rows(
    db_session: AsyncSession,
) -> None:
    """``Taxonomy.subcategory_count``: coincide con las filas con padre persistidas."""
    taxonomy = load_taxonomy()

    await seed_taxonomy(db_session, taxonomy)

    children = await db_session.scalar(
        select(func.count()).select_from(Category).where(Category.parent_code.is_not(None))
    )
    roots = await db_session.scalar(
        select(func.count()).select_from(Category).where(Category.parent_code.is_(None))
    )

    assert children == taxonomy.subcategory_count() == EXPECTED_SUBCATEGORIES
    assert roots == len(taxonomy.categories) == EXPECTED_ROOTS


async def test_seed_result__total_equals_the_persisted_row_count(
    db_session: AsyncSession,
) -> None:
    """``SeedResult.total``: filas procesadas = filas persistidas, en ambas corridas."""
    taxonomy = load_taxonomy()

    first = await seed_taxonomy(db_session, taxonomy)
    second = await seed_taxonomy(db_session, taxonomy)

    count = await db_session.scalar(select(func.count()).select_from(Category))

    assert first.total == first.inserted + first.updated + first.unchanged
    assert first.total == count == EXPECTED_KEYS
    # La segunda corrida no cambia nada, pero ``total`` cuenta procesadas.
    assert second.total == count == EXPECTED_KEYS
    assert second.unchanged == EXPECTED_KEYS


async def test_category_spec_check_attr_schema__root_schema_is_persisted_and_readable(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    """``CategorySpec._check_attr_schema``: un schema raíz válido se valida y persiste."""
    path = _write_root_attr_schema_taxonomy(tmp_path, ROOT_ATTR_SCHEMA)

    taxonomy = load_taxonomy(path)
    root_spec = taxonomy.categories[0]
    assert root_spec.attr_schema == ROOT_ATTR_SCHEMA

    result = await seed_taxonomy(db_session, taxonomy)
    assert result.inserted == 2

    root = await db_session.get(Category, "PUN")
    assert root is not None
    assert root.attr_schema == ROOT_ATTR_SCHEMA
    subcategory = await db_session.get(Category, "PUN:SUB")
    assert subcategory is not None
    assert subcategory.attr_schema == SUB_ATTR_SCHEMA

    raw = (
        await db_session.execute(text("SELECT attr_schema FROM categories WHERE code = 'PUN'"))
    ).scalar_one()
    assert raw == ROOT_ATTR_SCHEMA


async def test_category_spec_check_attr_schema__invalid_root_schema_is_rejected_before_writing(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    """``CategorySpec._check_attr_schema``: un schema raíz inválido aborta la carga."""
    invalid_schema = {"type": "object", "properties": {"kind": {"type": "string"}}}
    path = _write_root_attr_schema_taxonomy(tmp_path, invalid_schema)

    with pytest.raises(TaxonomyError):
        load_taxonomy(path)

    count = await db_session.scalar(select(func.count()).select_from(Category))
    assert count == 0
