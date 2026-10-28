"""Snapshots de regresión de la caché de taxonomía (Fase 2, plan D7).

Congela las entradas compactas que produce ``taxonomy_entry`` y la identidad
de la llave de Redis, para detectar cambios accidentales del formato cacheado.
"""

from __future__ import annotations

from typing import Any

import pytest
from syrupy.assertion import SnapshotAssertion

from tests.support import canonical_json
from tianguis.db.cache import CACHE_KEY, taxonomy_entry
from tianguis.domain.models import Category

pytestmark = pytest.mark.regression


def _category(**kwargs: Any) -> Category:
    """Categoría sintética determinista (sin UUIDs reales)."""
    defaults: dict[str, Any] = {
        "code": "CMP",
        "parent_code": None,
        "name": "Cómputo",
        "description": "Categoría de cómputo",
        "synonyms": [],
        "excludes": [],
        "attr_schema": None,
    }
    defaults.update(kwargs)
    return Category(**defaults)


def test_taxonomy_entry__golden_snapshot(snapshot: SnapshotAssertion) -> None:
    """Casos dorados de la entrada compacta: raíz, subcategoría y con listas."""
    schema = {
        "type": "object",
        "properties": {"ram": {"type": "number"}},
        "required": ["ram"],
        "additionalProperties": False,
    }
    observable = {
        "cache_key": CACHE_KEY,
        "root": taxonomy_entry(_category()),
        "subcategory": taxonomy_entry(
            _category(
                code="CMP:LAP",
                parent_code="CMP",
                name="Laptops",
                description="Laptops nuevas y usadas",
                attr_schema=schema,
            )
        ),
        "with_lists": taxonomy_entry(
            _category(
                code="CMP:CEL",
                parent_code="CMP",
                name="Celulares",
                description="Teléfonos móviles",
                synonyms=["smartphone"],
                excludes=["tablet"],
                attr_schema=schema,
            )
        ),
    }

    assert canonical_json(observable) == snapshot
