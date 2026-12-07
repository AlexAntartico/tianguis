"""Pruebas unitarias del verificador de subcategoría (``tianguis.workers.classifier``)."""

from __future__ import annotations

from typing import Any

import pytest

from tianguis.llm import NO_MATCH_SUBCAT, CategoryVerificationResult
from tianguis.workers.classifier import attributes_match_schema, decide_classification

pytestmark = pytest.mark.unit

LAP_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"brand": {"type": "string"}, "condition": {"type": "string"}},
    "required": ["brand", "condition"],
    "additionalProperties": False,
}

DES_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"brand": {"type": "string"}, "condition": {"type": "string"}},
    "required": ["brand", "condition"],
    "additionalProperties": False,
}

MNT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"brand": {"type": "string"}, "size_inches": {"type": "number"}},
    "required": ["brand", "size_inches"],
    "additionalProperties": False,
}


def _cls(matches: bool, chosen: str, confidence: float) -> CategoryVerificationResult:
    return CategoryVerificationResult(
        matches=matches,
        chosen_subcat=chosen,
        confidence=confidence,
        model="deepseek-flash",
        latency_ms=42,
    )


def test_attributes_match_schema__validates_compatible_incompatible_and_none() -> None:
    assert attributes_match_schema({"brand": "Dell", "condition": "usado"}, DES_SCHEMA) is True
    assert attributes_match_schema({"brand": "Dell", "condition": "usado"}, MNT_SCHEMA) is False
    assert attributes_match_schema({"anything": 1}, None) is True


@pytest.mark.parametrize(
    ("result", "attributes", "expected_status", "expected_subcat", "expected_verdict"),
    [
        # Coincide con alta confianza → live
        (
            _cls(True, "CMP:LAP", 0.92),
            {"brand": "Dell", "condition": "usado"},
            "live",
            "CMP:LAP",
            "live",
        ),
        # Coincide en borde 0.50 → live
        (
            _cls(True, "CMP:LAP", 0.50),
            {"brand": "Dell", "condition": "usado"},
            "live",
            "CMP:LAP",
            "live",
        ),
        # Coincide pero con baja confianza → quarantine
        (
            _cls(True, "CMP:LAP", 0.49),
            {"brand": "Dell", "condition": "usado"},
            "quarantine",
            "CMP:LAP",
            "quarantine_low_confidence",
        ),
        # No coincide, alta confianza (>= 0.85) y attr_schema compatible → reclasifica a live
        (
            _cls(False, "CMP:DES", 0.85),
            {"brand": "Dell", "condition": "usado"},
            "live",
            "CMP:DES",
            "reclassified",
        ),
        # No coincide, alta confianza, pero atributos incompatibles con destino → rejected
        (
            _cls(False, "CMP:MNT", 0.95),
            {"brand": "LG", "condition": "usado"},
            "rejected",
            "CMP:LAP",
            "rejected_wrong_category",
        ),
        # No coincide, baja confianza (< 0.85) → rejected (no reclasifica)
        (
            _cls(False, "CMP:DES", 0.84),
            {"brand": "Dell", "condition": "usado"},
            "rejected",
            "CMP:LAP",
            "rejected_wrong_category",
        ),
        # No coincide y modelo indica NONE → rejected
        (
            _cls(False, NO_MATCH_SUBCAT, 0.99),
            {"brand": "Dell", "condition": "usado"},
            "rejected",
            "CMP:LAP",
            "rejected_wrong_category",
        ),
        # Subcategoría destino fuera del mapa permitido → rejected
        (
            _cls(False, "VEH:AUT", 0.99),
            {"brand": "Dell", "condition": "usado"},
            "rejected",
            "CMP:LAP",
            "rejected_wrong_category",
        ),
    ],
    ids=[
        "match-high",
        "match-boundary",
        "match-low-quarantine",
        "reclassify-high-compatible",
        "reclassify-incompatible-schema-rejects",
        "mismatch-low-confidence-rejects",
        "mismatch-none-rejects",
        "mismatch-unknown-target-rejects",
    ],
)
def test_decide_classification__decision_table(
    result: CategoryVerificationResult,
    attributes: dict[str, Any],
    expected_status: str,
    expected_subcat: str,
    expected_verdict: str,
) -> None:
    """decide_classification cubre toda la tabla de verificación, reclasificación y rechazo."""
    decision = decide_classification(
        result,
        proposed_subcat="CMP:LAP",
        attributes=attributes,
        target_schemas={"CMP:LAP": LAP_SCHEMA, "CMP:DES": DES_SCHEMA, "CMP:MNT": MNT_SCHEMA},
        reclassify_threshold=0.85,
    )

    assert decision.final_status == expected_status
    assert decision.final_subcat == expected_subcat
    assert decision.log_verdict == expected_verdict
    assert decision.reclassified is (expected_verdict == "reclassified")
