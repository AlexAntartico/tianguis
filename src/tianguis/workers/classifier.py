"""Verificador de subcategoría con DeepSeek Flash (Fase 3, tarea 5).

Evalúa la salida estructurada (con enum de claves válidas de la categoría padre)
y decide entre:
- confirmar ``live`` en la subcategoría propuesta,
- reclasificar automáticamente a otra subcategoría válida de la misma categoría
  cuando la confianza es alta (``>= reclassify_threshold``) y los ``attributes``
  cumplen el ``attr_schema`` destino,
- rechazar (``rejected``) si no corresponde con baja confianza, ``NONE`` o
  atributos incompatibles con la subcategoría sugerida,
- o enviar a ``quarantine`` si ``matches=True`` llega con confianza insuficiente.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final, Literal

from jsonschema import Draft202012Validator

from tianguis.llm.deepseek_client import NO_MATCH_SUBCAT
from tianguis.llm.protocols import CategoryVerificationResult

#: Confianza mínima para aceptar ``matches=True`` directamente como ``live``.
DEFAULT_MIN_MATCH_CONFIDENCE: Final[float] = 0.50


@dataclass(frozen=True, slots=True)
class ClassificationDecision:
    """Decisión del verificador de subcategoría lista para persistir."""

    final_status: Literal["live", "rejected", "quarantine"]
    final_subcat: str
    reclassified: bool
    log_verdict: str
    confidence: float
    suggested_subcat: str | None


def attributes_match_schema(attributes: dict[str, Any], attr_schema: dict[str, Any] | None) -> bool:
    """Indica si ``attributes`` cumple el ``attr_schema`` de una subcategoría destino."""
    if attr_schema is None:
        return True
    validator = Draft202012Validator(attr_schema)
    return next(validator.iter_errors(attributes), None) is None


def decide_classification(
    result: CategoryVerificationResult,
    *,
    proposed_subcat: str,
    attributes: dict[str, Any],
    target_schemas: Mapping[str, dict[str, Any] | None],
    reclassify_threshold: float = 0.85,
    min_match_confidence: float = DEFAULT_MIN_MATCH_CONFIDENCE,
) -> ClassificationDecision:
    """Aplica la política de verificación/reclasificación sobre el resultado del LLM."""
    if result.matches and result.chosen_subcat == proposed_subcat:
        if result.confidence >= min_match_confidence:
            return ClassificationDecision(
                final_status="live",
                final_subcat=proposed_subcat,
                reclassified=False,
                log_verdict="live",
                confidence=result.confidence,
                suggested_subcat=None,
            )
        return ClassificationDecision(
            final_status="quarantine",
            final_subcat=proposed_subcat,
            reclassified=False,
            log_verdict="quarantine_low_confidence",
            confidence=result.confidence,
            suggested_subcat=None,
        )

    suggested = None if result.chosen_subcat == NO_MATCH_SUBCAT else result.chosen_subcat
    can_reclassify = (
        suggested is not None
        and suggested != proposed_subcat
        and suggested in target_schemas
        and result.confidence >= reclassify_threshold
        and attributes_match_schema(attributes, target_schemas[suggested])
    )
    if can_reclassify and suggested is not None:
        return ClassificationDecision(
            final_status="live",
            final_subcat=suggested,
            reclassified=True,
            log_verdict="reclassified",
            confidence=result.confidence,
            suggested_subcat=suggested,
        )

    return ClassificationDecision(
        final_status="rejected",
        final_subcat=proposed_subcat,
        reclassified=False,
        log_verdict="rejected_wrong_category",
        confidence=result.confidence,
        suggested_subcat=suggested,
    )
