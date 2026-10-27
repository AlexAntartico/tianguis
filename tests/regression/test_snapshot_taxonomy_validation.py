"""Regresión del validador de claves: corpus dorado de entradas y veredictos.

Congela el resultado observable de :mod:`tianguis.domain.taxonomy` para un corpus
fijo de claves válidas e inválidas (alfabeto prohibido, longitudes, separadores y
mayúsculas). Si cambia el veredicto de cualquier caso hay que actualizar el
snapshot con justificación escrita en ``docs/phases/FASE-N-REPORT.md``
(ver ``AGENTS.md`` §7).

Las funciones cubiertas (``is_valid_category``, ``is_valid_subcat``,
``validate_category``, ``validate_subcat``) son puras; el flujo real que las usa
(``load_taxonomy`` + seed contra Postgres) se ejercita en
``tests/integration/test_taxonomy_seed.py``.
"""

from __future__ import annotations

from typing import Any

import pytest
from syrupy.assertion import SnapshotAssertion

from tests.support import canonical_json
from tianguis.domain.taxonomy import (
    InvalidTaxonomyKey,
    is_valid_category,
    is_valid_subcat,
    validate_category,
    validate_subcat,
)

pytestmark = pytest.mark.regression

#: Corpus fijo y ordenado: no reordenar sin justificarlo (rompe el snapshot).
CORPUS = [
    "CMP",
    "CMP:LAP",
    "A2Z",
    "A2Z:999",
    "ZZZ:ZZZ",
    "999",
    "CMP",
    "CM",
    "CMPX",
    "CMO",
    "CMI",
    "CM0",
    "CM1",
    "cmp",
    "cmp:lap",
    "CMP:",
    ":LAP",
    "CMPLAP",
    "CMP::LAP",
    "CMP:LAP:EXTRA",
    "CMP:LAPX",
    "CM:LAP",
    "CMP:LAP ",
    " CMP:LAP",
    "",
]


def _verdict(validate: Any, value: str) -> dict[str, Any]:
    """Resultado estable de un validador para una entrada del corpus."""
    try:
        returned: str = validate(value)
    except InvalidTaxonomyKey as exc:
        return {"ok": False, "code": exc.code}
    return {"ok": True, "returned": returned}


def _classify(value: str) -> dict[str, Any]:
    """Clasificación completa de una clave según el validador."""
    return {
        "input": value,
        "is_valid_category": is_valid_category(value),
        "is_valid_subcat": is_valid_subcat(value),
        "validate_category": _verdict(validate_category, value),
        "validate_subcat": _verdict(validate_subcat, value),
    }


def test_snapshot_taxonomy_validation__corpus_verdicts_match_golden(
    snapshot: SnapshotAssertion,
) -> None:
    verdicts = [_classify(value) for value in CORPUS]

    assert canonical_json(verdicts) == snapshot
