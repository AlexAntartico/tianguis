"""Protocolos, tipos de resultado, presupuesto y errores de los clientes LLM (Fase 3).

Todos los clientes externos (Jev, DeepSeek Flash) implementan estas interfaces
``Protocol`` para inyectar fakes deterministas en pruebas y desacoplar el worker
del transporte HTTP. Ninguna excepción incluye llaves API ni texto completo de
anuncios.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


class LLMError(RuntimeError):
    """Error base de los clientes LLM (siempre lleva al anuncio a ``quarantine``)."""


class LLMTimeoutError(LLMError):
    """La llamada al LLM excedió el timeout configurado."""


class LLMTransportError(LLMError):
    """Error de red, conexión o código HTTP distinto de 200 al llamar al LLM."""


class LLMResponseError(LLMError):
    """La respuesta del LLM llegó vacía, malformada, con texto extra o inconsistente."""


class LLMBudgetExceededError(LLMError):
    """El anuncio excedió el presupuesto de tokens o costo USD permitido."""


@dataclass(frozen=True, slots=True)
class InjectionChunkVerdict:
    """Resultado de evaluación antiinyección sobre un trozo o anuncio."""

    is_injection: bool
    confidence: float
    model: str
    latency_ms: int
    tokens_used: int = 0
    cost_usd: float = 0.0


@dataclass(frozen=True, slots=True)
class SubcategoryCandidate:
    """Subcategoría válida de una categoría padre para el verificador de clave."""

    code: str
    name: str
    description: str
    synonyms: tuple[str, ...] = ()
    excludes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CategoryVerificationResult:
    """Resultado del verificador de subcategoría (salida estructurada con enum)."""

    matches: bool
    chosen_subcat: str
    confidence: float
    model: str
    latency_ms: int
    tokens_used: int = 0
    cost_usd: float = 0.0


@dataclass(slots=True)
class AdModerationBudget:
    """Control de presupuesto de tokens y costo USD por anuncio moderado."""

    max_tokens: int
    max_cost_usd: float
    tokens_used: int = 0
    cost_usd: float = 0.0

    def __post_init__(self) -> None:
        if self.max_tokens < 1:
            raise ValueError("max_tokens must be >= 1")
        if self.max_cost_usd <= 0:
            raise ValueError("max_cost_usd must be > 0")

    def check_can_spend(self, estimated_tokens: int = 0, estimated_cost_usd: float = 0.0) -> None:
        """Verifica antes de llamar al LLM que hay presupuesto disponible."""
        if estimated_tokens < 0 or estimated_cost_usd < 0:
            raise ValueError("budget estimates must be non-negative")
        if self.tokens_used + estimated_tokens > self.max_tokens:
            raise LLMBudgetExceededError("token budget per ad exceeded")
        if self.cost_usd + estimated_cost_usd > self.max_cost_usd:
            raise LLMBudgetExceededError("cost budget per ad exceeded")

    def consume(self, tokens: int, cost_usd: float) -> None:
        """Registra tokens y costo consumidos; falla si supera el límite."""
        if tokens < 0 or cost_usd < 0:
            raise ValueError("consumed tokens and cost must be non-negative")
        self.tokens_used += tokens
        self.cost_usd += cost_usd
        if self.tokens_used > self.max_tokens:
            raise LLMBudgetExceededError("token budget per ad exceeded")
        if self.cost_usd > self.max_cost_usd:
            raise LLMBudgetExceededError("cost budget per ad exceeded")


@runtime_checkable
class InjectionFilterClient(Protocol):
    """Contrato del primer juez antiinyección (Jev)."""

    @property
    def model_name(self) -> str:
        """Identificador estable del modelo registrado en ``moderation_log``."""
        ...

    async def classify_chunk(self, chunk: str) -> InjectionChunkVerdict:
        """Clasifica un trozo de texto no confiable como inyección (true/false + confianza)."""
        ...


@runtime_checkable
class SecondJudgeClient(Protocol):
    """Contrato del segundo juez antiinyección para casos dudosos (DeepSeek Flash)."""

    @property
    def model_name(self) -> str:
        """Identificador estable del modelo registrado en ``moderation_log``."""
        ...

    async def judge_injection(self, text: str) -> InjectionChunkVerdict:
        """Emite un segundo veredicto independiente sobre texto dudoso."""
        ...


@runtime_checkable
class CategoryClassifierClient(Protocol):
    """Contrato del verificador de subcategoría con salida estructurada (DeepSeek Flash)."""

    @property
    def model_name(self) -> str:
        """Identificador estable del modelo registrado en ``moderation_log``."""
        ...

    async def verify_subcategory(
        self,
        *,
        proposed_subcat: str,
        ad_text: str,
        candidates: Sequence[SubcategoryCandidate],
    ) -> CategoryVerificationResult:
        """Verifica si el anuncio corresponde a ``proposed_subcat`` o a otra clave válida."""
        ...
