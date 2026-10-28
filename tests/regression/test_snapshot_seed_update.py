"""Regresión de ``_apply_row`` (``seed.py:111``): dorado del flujo de ACTUALIZACIÓN.

**Snapshot NUEVO de la corrección P1** (justificación:
``docs/phases/FASE-1-CORRECCIONES-PLAN.md``; solo se actualiza con justificación
escrita, ``AGENTS.md`` §7). Flujo real contra Postgres: siembra una taxonomía
temporal, muta una fila persistida (nombre, descripción, sinónimos, exclusiones
y ``attr_schema``), re-siembra y congela el ``SeedResult`` (``updated=1``) y el
catálogo final restaurado — el cuerpo real de ``_apply_row`` queda ejercido en
regression (el snapshot del seed original solo inserta y repite sin cambios).

La taxonomía temporal lleva además ``attr_schema`` explícito en la RAÍZ, de modo
que ``CategorySpec._check_attr_schema`` (``taxonomy.py:184``) corre de verdad al
cargar y su resultado persistido queda congelado en el dorado (celda regression
de la matriz Codex para ese validador).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from syrupy.assertion import SnapshotAssertion

from tests.integration.conftest import (  # noqa: F401 (fixtures compartidos)
    async_database_url,
    db_engine,
    db_session,
    migrated_database,
    postgres_container,
    postgres_dsn,
)
from tests.support import canonical_json
from tianguis.db.seed import SeedResult, seed_taxonomy
from tianguis.domain.models import Category
from tianguis.domain.taxonomy import load_taxonomy

pytestmark = pytest.mark.regression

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


def _write_taxonomy(tmp_path: Path) -> Path:
    """Taxonomía temporal con ``attr_schema`` explícito en la raíz."""
    spec = {
        "version": 1,
        "categories": [
            {
                "code": "PUN",
                "name": "Categoría P1",
                "description": "Raíz con attr_schema explícito para la corrección P1.",
                "attr_schema": ROOT_ATTR_SCHEMA,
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


def _counts(result: SeedResult) -> dict[str, int]:
    """Conteos observables de una corrida (incluye ``SeedResult.total``)."""
    return {
        "inserted": result.inserted,
        "updated": result.updated,
        "unchanged": result.unchanged,
        "total": result.total,
    }


async def test_apply_row__reseed_after_mutation_restores_the_golden_catalog(
    db_session: AsyncSession,  # noqa: F811 (fixture importado)
    tmp_path: Path,
    snapshot: SnapshotAssertion,
) -> None:
    """Dorado: mutar una fila y re-sembrar la restaura con ``updated=1``."""
    taxonomy = load_taxonomy(_write_taxonomy(tmp_path))

    first = await seed_taxonomy(db_session, taxonomy)

    subcategory = await db_session.get(Category, "PUN:SUB")
    assert subcategory is not None
    subcategory.name = "Nombre viejo"
    subcategory.description = "Descripción vieja."
    subcategory.synonyms = ["viejo"]
    subcategory.excludes = ["nada"]
    subcategory.attr_schema = {"type": "object", "properties": {}, "additionalProperties": False}
    await db_session.flush()

    second = await seed_taxonomy(db_session, taxonomy)
    assert second.updated == 1

    result = await db_session.execute(
        select(Category).where(Category.code.in_(["PUN", "PUN:SUB"])).order_by(Category.code)
    )
    catalog = [
        {
            "code": category.code,
            "parent_code": category.parent_code,
            "name": category.name,
            "description": category.description,
            "synonyms": list(category.synonyms),
            "excludes": list(category.excludes),
            "attr_schema": category.attr_schema,
        }
        for category in result.scalars().all()
    ]
    payload = {
        "first_run": _counts(first),
        "second_run": _counts(second),
        "catalog": catalog,
    }

    assert canonical_json(payload) == snapshot
