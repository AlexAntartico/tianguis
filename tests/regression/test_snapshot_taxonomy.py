"""Regresión de la taxonomía cargada: snapshot dorado de claves y catálogo.

Congela ``load_taxonomy()`` sobre el archivo real ``seeds/taxonomy.yaml``: la
lista ordenada de claves, los conteos, el catálogo (código → nombre →
subcategorías) y el hash del contenido completo (sinónimos, exclusiones,
descripciones y ``attr_schema``). Cualquier cambio de taxonomía obliga a
actualizar el snapshot **con justificación escrita** en
``docs/phases/FASE-N-REPORT.md`` (ver ``AGENTS.md`` §7).

La función cubierta (``load_taxonomy``) se ejercita contra Postgres en
``tests/integration/test_taxonomy_seed.py`` (flujo real de ``make seed``).
"""

from __future__ import annotations

import hashlib
from typing import Any

import pytest
from syrupy.assertion import SnapshotAssertion

from tests.support import canonical_json
from tianguis.domain.taxonomy import Taxonomy, load_taxonomy

pytestmark = pytest.mark.regression


def _spec_digest(taxonomy: Taxonomy) -> str:
    """SHA-256 del contenido completo de la taxonomía (canónico y estable)."""
    payload: list[dict[str, Any]] = [category.model_dump() for category in taxonomy.categories]
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def test_snapshot_taxonomy__loaded_catalog_matches_golden(snapshot: SnapshotAssertion) -> None:
    taxonomy = load_taxonomy()
    categories = sorted(taxonomy.categories, key=lambda category: category.code)

    payload = {
        "version": taxonomy.version,
        "keys": sorted(taxonomy.all_keys()),
        "counts": {
            "categories": len(categories),
            "subcategories": taxonomy.subcategory_count(),
            "keys": len(taxonomy.all_keys()),
        },
        "categories": [
            {
                "code": category.code,
                "name": category.name,
                "subcategories": [
                    {"code": subcategory.code, "name": subcategory.name}
                    for subcategory in sorted(
                        category.subcategories, key=lambda subcategory: subcategory.code
                    )
                ],
            }
            for category in categories
        ],
        "spec_sha256": _spec_digest(taxonomy),
    }

    assert canonical_json(payload) == snapshot
