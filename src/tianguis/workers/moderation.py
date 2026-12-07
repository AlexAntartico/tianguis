"""Worker de moderación asíncrona de anuncios (Fase 3).

Pipeline de tres etapas sobre cada evento ``ad.created``:
1. **Filtro antiinyección (Jev):** fragmenta el texto del anuncio en trozos de
   500-1000 tokens y aplica umbrales configurables (bloqueo ``>= 0.85`` →
   ``rejected``; dudoso → segundo juez; limpio → etapa 3).
2. **Segundo juez (DeepSeek Flash):** solo para casos dudosos de Jev. Si ambos
   jueces discrepan → ``quarantine``; si ambos detectan inyección → ``rejected``;
   si ambos coinciden en limpio y Flash tiene alta confianza → etapa 3; si sigue
   dudoso → ``quarantine``.
3. **Verificador de clave (DeepSeek Flash):** salida estructurada con enum de
   las subcategorías válidas de la categoría padre → ``live`` (eventualmente
   reclasificado si la confianza es alta y el ``attr_schema`` destino valida),
   ``rejected`` o ``quarantine``.

Reglas de seguridad y robustez:
- Ningún camino permite que un anuncio llegue a ``live`` sin pasar por este worker.
- Cualquier timeout, error HTTP, respuesta malformada o exceso de presupuesto
  de tokens/costo del LLM termina en ``quarantine`` (jamás ``live``).
- Todas las decisiones se registran en ``moderation_log`` dentro de la misma
  transacción atómica ``FOR UPDATE`` que actualiza ``ads.status``.
- Procesar el mismo evento dos veces es idempotente: no duplica decisiones ni
  sobrescribe un anuncio ya resuelto.
- Los logs estructurados jamás incluyen texto completo de anuncios ni secretos.
"""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal

import structlog
from pydantic import ValidationError
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tianguis.config import Settings, format_settings_error, get_settings
from tianguis.db.repositories import (
    AdsRepository,
    ModerationLogRepository,
    TaxonomyRepository,
)
from tianguis.db.session import build_engine, build_sessionmaker
from tianguis.domain.taxonomy import split_subcat
from tianguis.llm import (
    AdModerationBudget,
    CategoryClassifierClient,
    DeepSeekFlashClient,
    InjectionChunkVerdict,
    InjectionFilterClient,
    JevClient,
    LLMBudgetExceededError,
    LLMError,
    LLMResponseError,
    LLMTimeoutError,
    SecondJudgeClient,
    SubcategoryCandidate,
    chunk_text,
    estimate_tokens,
)
from tianguis.logging import configure_logging
from tianguis.workers.classifier import decide_classification
from tianguis.workers.queue import (
    AdCreatedEvent,
    RedisAdEventQueue,
    StreamMessage,
    compute_backoff_seconds,
    parse_ad_created_event,
)

#: Logger estructurado del worker (solo metadatos, nunca untrusted_text ni llaves).
_WORKER_LOGGER: Final[str] = "tianguis.worker.moderation"

#: Etapas registradas en ``moderation_log.stage``.
STAGE_JEV: Final[str] = "jev_injection"
STAGE_SECOND_JUDGE: Final[str] = "flash_second_judge"
STAGE_CLASSIFIER: Final[str] = "flash_classifier"


@dataclass(frozen=True, slots=True)
class ModerationThresholds:
    """Umbrales, fragmentación y presupuesto de moderación."""

    block_threshold: float = 0.85
    review_threshold: float = 0.35
    reclassify_threshold: float = 0.85
    chunk_min_tokens: int = 500
    chunk_max_tokens: int = 1000
    chunk_overlap_tokens: int = 50
    max_tokens_per_ad: int = 12000
    max_cost_usd_per_ad: float = 0.02

    @classmethod
    def from_settings(cls, settings: Settings) -> ModerationThresholds:
        """Construye los umbrales directamente desde :class:`Settings`."""
        return cls(
            block_threshold=settings.moderation_block_threshold,
            review_threshold=settings.moderation_review_threshold,
            reclassify_threshold=settings.moderation_reclassify_threshold,
            chunk_min_tokens=settings.moderation_chunk_min_tokens,
            chunk_max_tokens=settings.moderation_chunk_max_tokens,
            chunk_overlap_tokens=settings.moderation_chunk_overlap_tokens,
            max_tokens_per_ad=settings.moderation_max_tokens_per_ad,
            max_cost_usd_per_ad=settings.moderation_max_cost_usd_per_ad,
        )


@dataclass(frozen=True, slots=True)
class AdSnapshot:
    """Copia inmutable de los campos del anuncio necesarios para moderarlo fuera del lock."""

    ad_id: uuid.UUID
    subcat_code: str
    title: str
    body: str
    attributes: dict[str, Any]
    location: str | None


@dataclass(frozen=True, slots=True)
class StageLogEntry:
    """Registro de una etapa listo para insertarse en ``moderation_log``."""

    stage: str
    model: str
    verdict: str
    confidence: float
    latency_ms: int
    suggested_subcat: str | None = None


@dataclass(frozen=True, slots=True)
class ModerationOutcome:
    """Resultado completo del pipeline de moderación para un anuncio."""

    final_status: Literal["live", "rejected", "quarantine"]
    final_subcat: str
    mod_score: float
    logs: tuple[StageLogEntry, ...]
    tokens_used: int = 0
    cost_usd: float = 0.0


def format_ad_for_moderation(ad: AdSnapshot) -> str:
    """Serializa todos los campos externos del anuncio para inspección antiinyección/categoría."""
    payload: dict[str, Any] = {
        "title": ad.title,
        "body": ad.body,
        "attributes": ad.attributes,
    }
    if ad.location is not None:
        payload["location"] = ad.location
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def injection_risk_score(verdict: InjectionChunkVerdict) -> float:
    """Convierte ``(is_injection, confidence)`` en puntuación de riesgo en ``[0.0, 1.0]``."""
    return verdict.confidence if verdict.is_injection else (1.0 - verdict.confidence)


def decide_chunk_verdict(
    verdict: InjectionChunkVerdict,
    *,
    block_threshold: float = 0.85,
    review_threshold: float = 0.35,
) -> Literal["allow", "review", "block"]:
    """Decide la acción de Jev sobre un trozo según los umbrales configurables.

    - ``is_injection=True`` y ``confidence >= block_threshold`` → ``block``.
    - ``is_injection=True`` y ``confidence < block_threshold`` → ``review`` (dudoso).
    - ``is_injection=False`` y ``1 - confidence >= review_threshold`` → ``review`` (dudoso).
    - ``is_injection=False`` y ``1 - confidence < review_threshold`` → ``allow``.
    """
    if verdict.is_injection:
        return "block" if verdict.confidence >= block_threshold else "review"
    risk = 1.0 - verdict.confidence
    return "review" if risk >= review_threshold else "allow"


def decide_second_judge(
    jev_verdict: InjectionChunkVerdict,
    flash_verdict: InjectionChunkVerdict,
    *,
    review_threshold: float = 0.35,
) -> Literal["allow", "rejected", "quarantine"]:
    """Resuelve la decisión combinada entre Jev y el segundo juez (DeepSeek Flash).

    - Desacuerdo en ``is_injection`` → ``quarantine``.
    - Ambos ``is_injection=True`` → ``rejected``.
    - Ambos ``is_injection=False`` y Flash confiable (``1 - confidence < review_threshold``)
      → ``allow``; si Flash también es dudoso → ``quarantine``.
    """
    if jev_verdict.is_injection != flash_verdict.is_injection:
        return "quarantine"
    if flash_verdict.is_injection:
        return "rejected"
    if (1.0 - flash_verdict.confidence) < review_threshold:
        return "allow"
    return "quarantine"


def _error_verdict_label(exc: LLMError) -> str:
    """Etiqueta estable para ``moderation_log.verdict`` ante fallos de LLM."""
    if isinstance(exc, LLMBudgetExceededError):
        return "quarantine_budget"
    if isinstance(exc, LLMTimeoutError):
        return "quarantine_timeout"
    if isinstance(exc, LLMResponseError):
        return "quarantine_malformed"
    return "quarantine_error"


async def moderate_ad(
    *,
    ad: AdSnapshot,
    candidates: Sequence[SubcategoryCandidate],
    target_schemas: Mapping[str, dict[str, Any] | None],
    jev_client: InjectionFilterClient,
    second_judge: SecondJudgeClient,
    classifier: CategoryClassifierClient,
    thresholds: ModerationThresholds,
) -> ModerationOutcome:
    """Ejecuta el pipeline puro de 3 etapas (Jev → Flash 2º juez → Flash clasificador).

    Fail-safe garantizado: cualquier :class:`LLMError` (timeout, error de red/HTTP,
    respuesta malformada/vacía/con texto extra o presupuesto excedido) termina en
    ``final_status = "quarantine"``, jamás en ``"live"``.
    """
    budget = AdModerationBudget(
        max_tokens=thresholds.max_tokens_per_ad,
        max_cost_usd=thresholds.max_cost_usd_per_ad,
    )
    logs: list[StageLogEntry] = []
    ad_text = format_ad_for_moderation(ad)
    chunks = chunk_text(
        ad_text,
        min_tokens=thresholds.chunk_min_tokens,
        max_tokens=thresholds.chunk_max_tokens,
        overlap_tokens=thresholds.chunk_overlap_tokens,
    )
    if not chunks:
        chunks = [ad_text]

    # --- Etapa 1: filtro de inyección con Jev por trozos --------------------------
    total_jev_ms = 0
    worst_verdict: InjectionChunkVerdict | None = None
    worst_risk = -1.0
    any_review = False

    for chunk in chunks:
        try:
            budget.check_can_spend(estimated_tokens=estimate_tokens(chunk))
            verdict = await jev_client.classify_chunk(chunk)
            budget.consume(verdict.tokens_used, verdict.cost_usd)
        except LLMError as exc:
            logs.append(
                StageLogEntry(
                    stage=STAGE_JEV,
                    model=jev_client.model_name,
                    verdict=_error_verdict_label(exc),
                    confidence=0.0,
                    latency_ms=total_jev_ms,
                )
            )
            return ModerationOutcome(
                final_status="quarantine",
                final_subcat=ad.subcat_code,
                mod_score=max(0.0, worst_risk) if worst_risk >= 0.0 else 1.0,
                logs=tuple(logs),
                tokens_used=budget.tokens_used,
                cost_usd=budget.cost_usd,
            )

        total_jev_ms += verdict.latency_ms
        risk = injection_risk_score(verdict)
        if risk >= worst_risk:
            worst_risk = risk
            worst_verdict = verdict

        decision = decide_chunk_verdict(
            verdict,
            block_threshold=thresholds.block_threshold,
            review_threshold=thresholds.review_threshold,
        )
        if decision == "block":
            logs.append(
                StageLogEntry(
                    stage=STAGE_JEV,
                    model=verdict.model,
                    verdict="block",
                    confidence=verdict.confidence,
                    latency_ms=total_jev_ms,
                )
            )
            return ModerationOutcome(
                final_status="rejected",
                final_subcat=ad.subcat_code,
                mod_score=risk,
                logs=tuple(logs),
                tokens_used=budget.tokens_used,
                cost_usd=budget.cost_usd,
            )
        if decision == "review":
            any_review = True

    assert worst_verdict is not None  # noqa: S101 (chunks nunca es vacío)
    logs.append(
        StageLogEntry(
            stage=STAGE_JEV,
            model=worst_verdict.model,
            verdict="review" if any_review else "allow",
            confidence=worst_verdict.confidence,
            latency_ms=total_jev_ms,
        )
    )
    final_risk = worst_risk

    # --- Etapa 2: segundo juez (DeepSeek Flash) para casos dudosos ----------------
    if any_review:
        try:
            budget.check_can_spend(estimated_tokens=estimate_tokens(ad_text))
            flash_verdict = await second_judge.judge_injection(ad_text)
            budget.consume(flash_verdict.tokens_used, flash_verdict.cost_usd)
        except LLMError as exc:
            logs.append(
                StageLogEntry(
                    stage=STAGE_SECOND_JUDGE,
                    model=second_judge.model_name,
                    verdict=_error_verdict_label(exc),
                    confidence=0.0,
                    latency_ms=0,
                )
            )
            return ModerationOutcome(
                final_status="quarantine",
                final_subcat=ad.subcat_code,
                mod_score=final_risk,
                logs=tuple(logs),
                tokens_used=budget.tokens_used,
                cost_usd=budget.cost_usd,
            )

        second_decision = decide_second_judge(
            worst_verdict,
            flash_verdict,
            review_threshold=thresholds.review_threshold,
        )
        final_risk = max(final_risk, injection_risk_score(flash_verdict))
        logs.append(
            StageLogEntry(
                stage=STAGE_SECOND_JUDGE,
                model=flash_verdict.model,
                verdict=second_decision,
                confidence=flash_verdict.confidence,
                latency_ms=flash_verdict.latency_ms,
            )
        )
        if second_decision in ("rejected", "quarantine"):
            return ModerationOutcome(
                final_status=second_decision,
                final_subcat=ad.subcat_code,
                mod_score=final_risk,
                logs=tuple(logs),
                tokens_used=budget.tokens_used,
                cost_usd=budget.cost_usd,
            )

    # --- Etapa 3: verificador de subcategoría (DeepSeek Flash) --------------------
    if not candidates:
        logs.append(
            StageLogEntry(
                stage=STAGE_CLASSIFIER,
                model=classifier.model_name,
                verdict="quarantine_no_candidates",
                confidence=0.0,
                latency_ms=0,
            )
        )
        return ModerationOutcome(
            final_status="quarantine",
            final_subcat=ad.subcat_code,
            mod_score=final_risk,
            logs=tuple(logs),
            tokens_used=budget.tokens_used,
            cost_usd=budget.cost_usd,
        )

    try:
        budget.check_can_spend(estimated_tokens=estimate_tokens(ad_text))
        cls_result = await classifier.verify_subcategory(
            proposed_subcat=ad.subcat_code,
            ad_text=ad_text,
            candidates=candidates,
        )
        budget.consume(cls_result.tokens_used, cls_result.cost_usd)
    except LLMError as exc:
        logs.append(
            StageLogEntry(
                stage=STAGE_CLASSIFIER,
                model=classifier.model_name,
                verdict=_error_verdict_label(exc),
                confidence=0.0,
                latency_ms=0,
            )
        )
        return ModerationOutcome(
            final_status="quarantine",
            final_subcat=ad.subcat_code,
            mod_score=final_risk,
            logs=tuple(logs),
            tokens_used=budget.tokens_used,
            cost_usd=budget.cost_usd,
        )

    cls_decision = decide_classification(
        cls_result,
        proposed_subcat=ad.subcat_code,
        attributes=ad.attributes,
        target_schemas=target_schemas,
        reclassify_threshold=thresholds.reclassify_threshold,
    )
    logs.append(
        StageLogEntry(
            stage=STAGE_CLASSIFIER,
            model=cls_result.model,
            verdict=cls_decision.log_verdict,
            confidence=cls_decision.confidence,
            latency_ms=cls_result.latency_ms,
            suggested_subcat=cls_decision.suggested_subcat,
        )
    )
    return ModerationOutcome(
        final_status=cls_decision.final_status,
        final_subcat=cls_decision.final_subcat,
        mod_score=final_risk,
        logs=tuple(logs),
        tokens_used=budget.tokens_used,
        cost_usd=budget.cost_usd,
    )


SleepFn = Callable[[float], Awaitable[None]]


class ModerationWorker:
    """Consumidor Redis Streams con reintentos, backoff, idempotencia y DLQ."""

    def __init__(
        self,
        *,
        sessionmaker: async_sessionmaker[AsyncSession],
        queue: RedisAdEventQueue,
        jev_client: InjectionFilterClient,
        second_judge: SecondJudgeClient,
        classifier: CategoryClassifierClient,
        thresholds: ModerationThresholds,
        consumer_name: str = "worker-1",
        max_retries: int = 3,
        backoff_base_seconds: float = 1.0,
        claim_idle_ms: int = 60000,
        sleep_fn: SleepFn = asyncio.sleep,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._queue = queue
        self._jev_client = jev_client
        self._second_judge = second_judge
        self._classifier = classifier
        self._thresholds = thresholds
        self._consumer_name = consumer_name
        self._max_retries = max_retries
        self._backoff_base_seconds = backoff_base_seconds
        self._claim_idle_ms = claim_idle_ms
        self._sleep_fn = sleep_fn

    async def _load_ad_and_candidates(
        self, event: AdCreatedEvent
    ) -> (
        tuple[AdSnapshot, list[SubcategoryCandidate], dict[str, dict[str, Any] | None]]
        | Literal["missing_ad", "skipped_idempotent"]
    ):
        """Fase A: carga el anuncio y sus subcategorías hermanas; detecta duplicados."""
        async with self._sessionmaker() as session:
            ad = await AdsRepository(session).get(event.ad_id)
            if ad is None:
                return "missing_ad"
            if ad.status != "pending":
                return "skipped_idempotent"
            if await ModerationLogRepository(session).has_event_decision(event.event_id):
                return "skipped_idempotent"

            parent_code, _ = split_subcat(ad.subcat_code)
            siblings = await TaxonomyRepository(session).list_categories(parent=parent_code)
            snapshot = AdSnapshot(
                ad_id=ad.id,
                subcat_code=ad.subcat_code,
                title=ad.title,
                body=ad.body,
                attributes=dict(ad.attributes),
                location=ad.location,
            )
            candidates = [
                SubcategoryCandidate(
                    code=cat.code,
                    name=cat.name,
                    description=cat.description,
                    synonyms=tuple(cat.synonyms),
                    excludes=tuple(cat.excludes),
                )
                for cat in siblings
            ]
            target_schemas = {cat.code: cat.attr_schema for cat in siblings}
            return snapshot, candidates, target_schemas

    async def _persist_outcome(self, event: AdCreatedEvent, outcome: ModerationOutcome) -> str:
        """Fase C: escritura atómica ``FOR UPDATE`` con doble verificación de idempotencia."""
        async with self._sessionmaker() as session:
            ads_repo = AdsRepository(session)
            log_repo = ModerationLogRepository(session)
            ad_locked = await ads_repo.get_for_update(event.ad_id)
            if ad_locked is None:
                return "missing_ad"
            if ad_locked.status != "pending" or await log_repo.has_event_decision(event.event_id):
                return "skipped_idempotent"

            ad_locked.status = outcome.final_status
            ad_locked.subcat_code = outcome.final_subcat
            ad_locked.mod_score = outcome.mod_score
            for entry in outcome.logs:
                await log_repo.record(
                    object_type="ad",
                    object_id=ad_locked.id,
                    ad_id=ad_locked.id,
                    stage=entry.stage,
                    verdict=entry.verdict,
                    confidence=entry.confidence,
                    model=entry.model,
                    latency_ms=entry.latency_ms,
                    event_id=event.event_id,
                    suggested_subcat=entry.suggested_subcat,
                )
            await session.commit()
        structlog.get_logger(_WORKER_LOGGER).info(
            "moderation_completed",
            ad_id=str(event.ad_id),
            event_id=event.event_id,
            status=outcome.final_status,
            subcat=outcome.final_subcat,
            mod_score=round(outcome.mod_score, 4),
            tokens_used=outcome.tokens_used,
        )
        return outcome.final_status

    async def _handle_ad_event(self, event: AdCreatedEvent) -> str:
        """Ejecuta fases A (lectura), B (LLMs sin lock) y C (persistencia atómica)."""
        loaded = await self._load_ad_and_candidates(event)
        if isinstance(loaded, str):
            return loaded
        snapshot, candidates, target_schemas = loaded
        outcome = await moderate_ad(
            ad=snapshot,
            candidates=candidates,
            target_schemas=target_schemas,
            jev_client=self._jev_client,
            second_judge=self._second_judge,
            classifier=self._classifier,
            thresholds=self._thresholds,
        )
        return await self._persist_outcome(event, outcome)

    async def process_message(self, message: StreamMessage) -> str:
        """Procesa un mensaje del stream con reintentos, backoff exponencial y DLQ."""
        try:
            event = parse_ad_created_event(message.msg_id, message.fields)
        except ValueError:
            await self._queue.send_to_dlq(
                message=message,
                error_type="InvalidEventPayload",
                attempts=max(1, message.delivery_count),
            )
            await self._queue.ack(message.msg_id)
            structlog.get_logger(_WORKER_LOGGER).error(
                "moderation_dlq",
                event_id=message.msg_id,
                error_type="InvalidEventPayload",
                attempts=max(1, message.delivery_count),
            )
            return "dlq"

        attempt = max(1, message.delivery_count)
        while True:
            try:
                result = await self._handle_ad_event(event)
            except Exception as exc:
                error_type = type(exc).__name__
                structlog.get_logger(_WORKER_LOGGER).warning(
                    "moderation_retry",
                    event_id=message.msg_id,
                    ad_id=str(event.ad_id),
                    attempt=attempt,
                    max_retries=self._max_retries,
                    error_type=error_type,
                )
                if attempt >= self._max_retries:
                    await self._queue.send_to_dlq(
                        message=message,
                        error_type=error_type,
                        attempts=attempt,
                    )
                    await self._queue.ack(message.msg_id)
                    return "dlq"
                delay = compute_backoff_seconds(attempt, base_seconds=self._backoff_base_seconds)
                await self._sleep_fn(delay)
                attempt += 1
            else:
                await self._queue.ack(message.msg_id)
                return result

    async def run_once(self, *, count: int = 10, block_ms: int = 100) -> list[str]:
        """Reclama mensajes inactivos del PEL, lee nuevos y los procesa."""
        await self._queue.ensure_group()
        claimed = await self._queue.claim_stale(
            consumer=self._consumer_name,
            min_idle_ms=self._claim_idle_ms,
            count=count,
        )
        fresh = await self._queue.read_new(
            consumer=self._consumer_name,
            count=count,
            block_ms=block_ms,
        )
        results: list[str] = []
        for message in [*claimed, *fresh]:
            results.append(await self.process_message(message))
        return results


def build_moderation_worker(
    settings: Settings,
    *,
    sessionmaker: async_sessionmaker[AsyncSession],
    redis: Redis,
    jev_client: InjectionFilterClient | None = None,
    second_judge: SecondJudgeClient | None = None,
    classifier: CategoryClassifierClient | None = None,
    consumer_name: str = "worker-1",
    sleep_fn: SleepFn = asyncio.sleep,
) -> ModerationWorker:
    """Fábrica del worker conectando cola Redis Streams y clientes LLM desde ``Settings``."""
    queue = RedisAdEventQueue(
        redis,
        stream=settings.moderation_stream,
        group=settings.moderation_consumer_group,
        dlq_stream=settings.moderation_dlq_stream,
    )
    resolved_jev: InjectionFilterClient = (
        jev_client
        if jev_client is not None
        else JevClient(
            api_key=settings.jev_api_key,
            base_url=settings.jev_base_url,
            model=settings.jev_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    )
    default_deepseek: DeepSeekFlashClient | None = None
    if second_judge is None or classifier is None:
        default_deepseek = DeepSeekFlashClient(
            api_key=settings.deepseek_api_key,
            base_url=settings.deepseek_base_url,
            model=settings.deepseek_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    resolved_second: SecondJudgeClient = (
        second_judge if second_judge is not None else default_deepseek  # type: ignore[assignment]
    )
    resolved_classifier: CategoryClassifierClient = (
        classifier if classifier is not None else default_deepseek  # type: ignore[assignment]
    )
    return ModerationWorker(
        sessionmaker=sessionmaker,
        queue=queue,
        jev_client=resolved_jev,
        second_judge=resolved_second,
        classifier=resolved_classifier,
        thresholds=ModerationThresholds.from_settings(settings),
        consumer_name=consumer_name,
        max_retries=settings.moderation_max_retries,
        backoff_base_seconds=settings.moderation_backoff_base_seconds,
        claim_idle_ms=settings.moderation_claim_idle_ms,
        sleep_fn=sleep_fn,
    )


async def _run_worker_loop(settings: Settings, *, max_cycles: int | None = None) -> None:
    """Ciclo principal async del proceso worker."""
    engine = build_engine(settings.database_url.get_secret_value())
    sessionmaker = build_sessionmaker(engine)
    redis = Redis.from_url(settings.redis_url.get_secret_value(), decode_responses=True)
    worker = build_moderation_worker(settings, sessionmaker=sessionmaker, redis=redis)
    cycles = 0
    try:
        while max_cycles is None or cycles < max_cycles:
            await worker.run_once(count=10, block_ms=500)
            cycles += 1
    finally:
        await engine.dispose()
        await redis.aclose()


def main() -> None:
    """Punto de entrada CLI del worker de moderación."""
    try:
        settings = get_settings()
    except ValidationError as exc:
        print(format_settings_error(exc), file=sys.stderr)
        raise SystemExit(2) from None
    configure_logging(settings)
    asyncio.run(_run_worker_loop(settings))


if __name__ == "__main__":
    main()
