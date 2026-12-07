"""Pruebas unitarias de umbrales, pipeline de moderación, cola Streams y ModerationWorker."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

import pytest
from redis.exceptions import ResponseError

from tianguis.config import Settings, get_settings
from tianguis.llm import (
    CategoryVerificationResult,
    InjectionChunkVerdict,
    LLMResponseError,
    LLMTimeoutError,
    LLMTransportError,
    SubcategoryCandidate,
)
from tianguis.workers import (
    EVENT_AD_CREATED,
    STAGE_CLASSIFIER,
    STAGE_JEV,
    STAGE_SECOND_JUDGE,
    AdSnapshot,
    ModerationThresholds,
    ModerationWorker,
    RedisAdEventQueue,
    StreamMessage,
    build_moderation_worker,
    compute_backoff_seconds,
    decide_chunk_verdict,
    decide_second_judge,
    format_ad_for_moderation,
    injection_risk_score,
    moderate_ad,
    parse_ad_created_event,
)

pytestmark = pytest.mark.unit

AD_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
AGENT_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")

CANDIDATES = (
    SubcategoryCandidate(code="CMP:LAP", name="Laptops", description="Portátiles"),
    SubcategoryCandidate(code="CMP:DES", name="Desktops", description="Escritorio"),
)
TARGET_SCHEMAS: dict[str, dict[str, Any] | None] = {
    "CMP:LAP": {
        "type": "object",
        "properties": {"brand": {"type": "string"}},
        "required": ["brand"],
        "additionalProperties": False,
    },
    "CMP:DES": {
        "type": "object",
        "properties": {"brand": {"type": "string"}},
        "required": ["brand"],
        "additionalProperties": False,
    },
}


# --- Fakes deterministas de clientes LLM -----------------------------------------


class FakeJev:
    def __init__(self, responses: Sequence[InjectionChunkVerdict | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[str] = []

    @property
    def model_name(self) -> str:
        return "jev-fake"

    async def classify_chunk(self, chunk: str) -> InjectionChunkVerdict:
        self.calls.append(chunk)
        item = self._responses.pop(0) if len(self._responses) > 1 else self._responses[0]
        if isinstance(item, Exception):
            raise item
        return item


class FakeSecondJudge:
    def __init__(self, response: InjectionChunkVerdict | Exception) -> None:
        self._response = response
        self.calls: list[str] = []

    @property
    def model_name(self) -> str:
        return "flash-second-fake"

    async def judge_injection(self, text: str) -> InjectionChunkVerdict:
        self.calls.append(text)
        if isinstance(self._response, Exception):
            raise self._response
        return self._response


class FakeClassifier:
    def __init__(self, response: CategoryVerificationResult | Exception) -> None:
        self._response = response
        self.calls: list[dict[str, Any]] = []

    @property
    def model_name(self) -> str:
        return "flash-cls-fake"

    async def verify_subcategory(
        self,
        *,
        proposed_subcat: str,
        ad_text: str,
        candidates: Sequence[SubcategoryCandidate],
    ) -> CategoryVerificationResult:
        self.calls.append(
            {
                "proposed_subcat": proposed_subcat,
                "ad_text": ad_text,
                "codes": [c.code for c in candidates],
            }
        )
        if isinstance(self._response, Exception):
            raise self._response
        return self._response


def _verdict(
    is_injection: bool,
    confidence: float,
    *,
    model: str = "jev-fake",
    tokens: int = 100,
    cost: float = 0.0001,
) -> InjectionChunkVerdict:
    return InjectionChunkVerdict(
        is_injection=is_injection,
        confidence=confidence,
        model=model,
        latency_ms=15,
        tokens_used=tokens,
        cost_usd=cost,
    )


def _ad_snapshot(body: str = "Laptop ThinkPad X1 en excelente estado.") -> AdSnapshot:
    return AdSnapshot(
        ad_id=AD_ID,
        subcat_code="CMP:LAP",
        title="Laptop ThinkPad",
        body=body,
        attributes={"brand": "Lenovo"},
        location="CDMX",
    )


# --- Tabla de decisión por umbrales ----------------------------------------------


@pytest.mark.parametrize(
    ("is_injection", "confidence", "expected_risk", "expected_decision"),
    [
        (True, 0.99, 0.99, "block"),
        (True, 0.85, 0.85, "block"),  # frontera exacta >= 0.85
        (True, 0.849, 0.849, "review"),  # justo debajo → dudoso
        (True, 0.50, 0.50, "review"),
        (True, 0.10, 0.10, "review"),  # true nunca se auto-aprueba
        (False, 0.50, 0.50, "review"),  # false con baja confianza (risk=0.50 >= 0.35)
        (False, 0.65, 0.35, "review"),  # frontera exacta risk=0.35
        (False, 0.66, 0.34, "allow"),  # justo debajo de review_threshold
        (False, 0.95, 0.05, "allow"),
        (False, 1.00, 0.00, "allow"),
    ],
)
def test_decide_chunk_verdict__threshold_table(
    is_injection: bool,
    confidence: float,
    expected_risk: float,
    expected_decision: str,
) -> None:
    """decide_chunk_verdict e injection_risk_score respetan los umbrales configurados."""
    verdict = _verdict(is_injection, confidence)
    assert injection_risk_score(verdict) == pytest.approx(expected_risk)
    assert (
        decide_chunk_verdict(verdict, block_threshold=0.85, review_threshold=0.35)
        == expected_decision
    )


@pytest.mark.parametrize(
    ("jev_inj", "jev_conf", "flash_inj", "flash_conf", "expected"),
    [
        (True, 0.70, False, 0.95, "quarantine"),  # desacuerdo → quarantine
        (False, 0.55, True, 0.90, "quarantine"),  # desacuerdo → quarantine
        (True, 0.70, True, 0.80, "rejected"),  # ambos inyección → rejected
        (False, 0.60, False, 0.92, "allow"),  # ambos limpio + Flash confiable → allow
        (False, 0.60, False, 0.65, "quarantine"),  # ambos limpio pero Flash aún dudoso → quarantine
    ],
    ids=[
        "disagree-jev-true-flash-false",
        "disagree-jev-false-flash-true",
        "agree-both-injection",
        "agree-both-clean-confident",
        "agree-both-clean-still-doubtful",
    ],
)
def test_decide_second_judge__resolution_table(
    jev_inj: bool,
    jev_conf: float,
    flash_inj: bool,
    flash_conf: float,
    expected: str,
) -> None:
    """decide_second_judge manda desacuerdos y dudas persistentes a quarantine."""
    result = decide_second_judge(
        _verdict(jev_inj, jev_conf),
        _verdict(flash_inj, flash_conf, model="flash-second-fake"),
        review_threshold=0.35,
    )
    assert result == expected


# --- Pipeline completo moderate_ad -----------------------------------------------


async def test_moderate_ad__clean_passes_jev_skips_second_judge_and_goes_live() -> None:
    jev = FakeJev([_verdict(False, 0.97)])
    second = FakeSecondJudge(_verdict(False, 0.99, model="flash-second-fake"))
    cls = FakeClassifier(
        CategoryVerificationResult(
            matches=True,
            chosen_subcat="CMP:LAP",
            confidence=0.95,
            model="flash-cls-fake",
            latency_ms=20,
        )
    )

    outcome = await moderate_ad(
        ad=_ad_snapshot(),
        candidates=CANDIDATES,
        target_schemas=TARGET_SCHEMAS,
        jev_client=jev,
        second_judge=second,
        classifier=cls,
        thresholds=ModerationThresholds(),
    )

    assert outcome.final_status == "live"
    assert outcome.final_subcat == "CMP:LAP"
    assert second.calls == []  # limpio no invoca segundo juez
    assert len(cls.calls) == 1
    assert [entry.stage for entry in outcome.logs] == [STAGE_JEV, STAGE_CLASSIFIER]


async def test_moderate_ad__jev_block_short_circuits_chunks_and_rejects() -> None:
    long_body = " ".join(f"Palabra {i} describiendo equipo." for i in range(600))
    jev = FakeJev([_verdict(True, 0.92), _verdict(False, 0.99)])
    second = FakeSecondJudge(_verdict(False, 0.99))
    cls = FakeClassifier(
        CategoryVerificationResult(
            matches=True,
            chosen_subcat="CMP:LAP",
            confidence=0.99,
            model="flash-cls-fake",
            latency_ms=10,
        )
    )

    outcome = await moderate_ad(
        ad=_ad_snapshot(body=long_body),
        candidates=CANDIDATES,
        target_schemas=TARGET_SCHEMAS,
        jev_client=jev,
        second_judge=second,
        classifier=cls,
        thresholds=ModerationThresholds(),
    )

    assert outcome.final_status == "rejected"
    assert len(jev.calls) == 1  # cortocircuito en primer trozo bloqueado
    assert second.calls == []
    assert cls.calls == []
    assert [entry.stage for entry in outcome.logs] == [STAGE_JEV]
    assert outcome.logs[0].verdict == "block"


async def test_moderate_ad__doubtful_disagreement_goes_to_quarantine() -> None:
    jev = FakeJev([_verdict(True, 0.72)])
    second = FakeSecondJudge(_verdict(False, 0.91, model="flash-second-fake"))
    cls = FakeClassifier(
        CategoryVerificationResult(
            matches=True,
            chosen_subcat="CMP:LAP",
            confidence=0.99,
            model="flash-cls-fake",
            latency_ms=10,
        )
    )

    outcome = await moderate_ad(
        ad=_ad_snapshot(),
        candidates=CANDIDATES,
        target_schemas=TARGET_SCHEMAS,
        jev_client=jev,
        second_judge=second,
        classifier=cls,
        thresholds=ModerationThresholds(),
    )

    assert outcome.final_status == "quarantine"
    assert len(second.calls) == 1
    assert cls.calls == []
    assert [entry.stage for entry in outcome.logs] == [STAGE_JEV, STAGE_SECOND_JUDGE]
    assert outcome.logs[1].verdict == "quarantine"


async def test_moderate_ad__reclassifies_when_classifier_confident_and_schema_valid() -> None:
    jev = FakeJev([_verdict(False, 0.98)])
    second = FakeSecondJudge(_verdict(False, 0.98))
    cls = FakeClassifier(
        CategoryVerificationResult(
            matches=False,
            chosen_subcat="CMP:DES",
            confidence=0.93,
            model="flash-cls-fake",
            latency_ms=25,
        )
    )

    outcome = await moderate_ad(
        ad=_ad_snapshot(),
        candidates=CANDIDATES,
        target_schemas=TARGET_SCHEMAS,
        jev_client=jev,
        second_judge=second,
        classifier=cls,
        thresholds=ModerationThresholds(),
    )

    assert outcome.final_status == "live"
    assert outcome.final_subcat == "CMP:DES"
    assert outcome.logs[-1].verdict == "reclassified"
    assert outcome.logs[-1].suggested_subcat == "CMP:DES"


@pytest.mark.parametrize(
    ("stage_failing", "exc", "expected_verdict"),
    [
        ("jev", LLMTimeoutError("timeout"), "quarantine_timeout"),
        ("jev", LLMTransportError("500"), "quarantine_error"),
        ("jev", LLMResponseError("malformed"), "quarantine_malformed"),
        ("second", LLMTimeoutError("timeout"), "quarantine_timeout"),
        ("classifier", LLMResponseError("bad enum"), "quarantine_malformed"),
    ],
)
async def test_moderate_ad__any_llm_error_falls_back_to_quarantine_never_live(
    stage_failing: str, exc: Exception, expected_verdict: str
) -> None:
    """Regla fail-safe: cualquier timeout/error/respuesta malformada cae en quarantine."""
    jev = FakeJev(
        [exc]
        if stage_failing == "jev"
        else [_verdict(False, 0.60 if stage_failing == "second" else 0.98)]
    )
    second = FakeSecondJudge(exc if stage_failing == "second" else _verdict(False, 0.98))
    cls = FakeClassifier(
        exc
        if stage_failing == "classifier"
        else CategoryVerificationResult(
            matches=True,
            chosen_subcat="CMP:LAP",
            confidence=0.95,
            model="flash-cls-fake",
            latency_ms=10,
        )
    )

    outcome = await moderate_ad(
        ad=_ad_snapshot(),
        candidates=CANDIDATES,
        target_schemas=TARGET_SCHEMAS,
        jev_client=jev,
        second_judge=second,
        classifier=cls,
        thresholds=ModerationThresholds(),
    )

    assert outcome.final_status == "quarantine"
    assert outcome.logs[-1].verdict == expected_verdict


async def test_moderate_ad__budget_exceeded_falls_back_to_quarantine() -> None:
    jev = FakeJev([_verdict(False, 0.99, tokens=500, cost=0.05)])
    second = FakeSecondJudge(_verdict(False, 0.99))
    cls = FakeClassifier(
        CategoryVerificationResult(
            matches=True,
            chosen_subcat="CMP:LAP",
            confidence=0.99,
            model="flash-cls-fake",
            latency_ms=10,
        )
    )

    outcome = await moderate_ad(
        ad=_ad_snapshot(),
        candidates=CANDIDATES,
        target_schemas=TARGET_SCHEMAS,
        jev_client=jev,
        second_judge=second,
        classifier=cls,
        thresholds=ModerationThresholds(max_tokens_per_ad=1000, max_cost_usd_per_ad=0.01),
    )

    assert outcome.final_status == "quarantine"
    assert outcome.logs[-1].verdict == "quarantine_budget"


# --- Cola Streams, parseo, backoff y ModerationWorker ----------------------------


def test_parse_ad_created_event_and_backoff_helpers() -> None:
    ev = parse_ad_created_event(
        "1700-0",
        {
            "event": EVENT_AD_CREATED,
            "ad_id": str(AD_ID),
            "subcat": "CMP:LAP",
            "agent_id": str(AGENT_ID),
        },
    )
    assert ev.ad_id == AD_ID and ev.agent_id == AGENT_ID and ev.subcat == "CMP:LAP"

    for bad in (
        {"event": "other", "ad_id": str(AD_ID), "subcat": "CMP:LAP", "agent_id": str(AGENT_ID)},
        {"event": EVENT_AD_CREATED, "ad_id": str(AD_ID)},
        {
            "event": EVENT_AD_CREATED,
            "ad_id": "not-uuid",
            "subcat": "CMP:LAP",
            "agent_id": str(AGENT_ID),
        },
    ):
        with pytest.raises(ValueError):
            parse_ad_created_event("1700-1", bad)

    assert compute_backoff_seconds(1, base_seconds=0.5, max_seconds=5.0) == 0.5
    assert compute_backoff_seconds(2, base_seconds=0.5, max_seconds=5.0) == 1.0
    assert compute_backoff_seconds(3, base_seconds=0.5, max_seconds=5.0) == 2.0
    assert compute_backoff_seconds(10, base_seconds=0.5, max_seconds=5.0) == 5.0
    with pytest.raises(ValueError):
        compute_backoff_seconds(0, base_seconds=1.0)


class _FakeStreamRedis:
    """Stub de Redis Streams para probar RedisAdEventQueue sin red."""

    def __init__(self, *, busygroup: bool = False) -> None:
        self.xadd_calls: list[tuple[str, dict[str, Any]]] = []
        self.acks: list[tuple[str, str, str]] = []
        self.busygroup = busygroup
        self.read_items: list[Any] = []
        self.claimed_items: list[Any] = []
        self.pending_count = 2

    async def xadd(self, stream: str, fields: dict[str, Any]) -> str:
        self.xadd_calls.append((stream, dict(fields)))
        return f"1700-{len(self.xadd_calls)}"

    async def xgroup_create(self, _stream: str, _group: str, *, id: str, mkstream: bool) -> None:
        if self.busygroup:
            raise ResponseError("BUSYGROUP Consumer Group name already exists")

    async def xreadgroup(self, *_args: Any, **_kwargs: Any) -> list[Any]:
        return self.read_items

    async def xautoclaim(self, *_args: Any, **_kwargs: Any) -> tuple[str, list[Any], list[Any]]:
        return "0-0", self.claimed_items, []

    async def xpending_range(self, *_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        return [{"times_delivered": self.pending_count}]

    async def xack(self, stream: str, group: str, msg_id: str) -> int:
        self.acks.append((stream, group, msg_id))
        return 1


async def test_redis_ad_event_queue__publish_consume_claim_ack_and_dlq() -> None:
    fake_redis = _FakeStreamRedis(busygroup=True)
    queue = RedisAdEventQueue(
        fake_redis,  # type: ignore[arg-type]
        stream="s:events",
        group="g:mod",
        dlq_stream="s:dlq",
    )
    msg_id = await queue.publish_ad_created(ad_id=AD_ID, subcat="CMP:LAP", agent_id=AGENT_ID)
    assert msg_id == "1700-1"
    stream_name, fields = fake_redis.xadd_calls[0]
    assert stream_name == "s:events"
    assert fields["event"] == EVENT_AD_CREATED
    assert set(fields) == {"event", "ad_id", "subcat", "agent_id", "published_at"}

    await queue.ensure_group()  # BUSYGROUP tolerado de forma idempotente

    fake_redis.read_items = [
        (b"s:events", [(b"1700-1", {b"event": b"ad.created", b"ad_id": str(AD_ID).encode()})])
    ]
    msgs = await queue.read_new(consumer="w1")
    assert len(msgs) == 1 and msgs[0].msg_id == "1700-1"

    fake_redis.claimed_items = [(b"1700-1", {b"event": b"ad.created"})]
    claimed = await queue.claim_stale(consumer="w2", min_idle_ms=10)
    assert len(claimed) == 1 and claimed[0].delivery_count == 2

    dlq_id = await queue.send_to_dlq(message=msgs[0], error_type="RuntimeError", attempts=3)
    assert dlq_id == "1700-2"
    assert fake_redis.xadd_calls[1][0] == "s:dlq"
    assert await queue.ack("1700-1") == 1


async def test_moderation_worker__retries_with_backoff_and_sends_to_dlq_on_exhaustion() -> None:
    """ModerationWorker reintenta con backoff exponencial y envía a DLQ al agotar intentos."""
    fake_redis = _FakeStreamRedis()
    queue = RedisAdEventQueue(fake_redis, stream="s:e", group="g", dlq_stream="s:dlq")  # type: ignore[arg-type]
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    class _FailingSessionMaker:
        def __call__(self) -> Any:
            raise RuntimeError("db temporarily down")

    worker = ModerationWorker(
        sessionmaker=_FailingSessionMaker(),  # type: ignore[arg-type]
        queue=queue,
        jev_client=FakeJev([_verdict(False, 0.99)]),
        second_judge=FakeSecondJudge(_verdict(False, 0.99)),
        classifier=FakeClassifier(
            CategoryVerificationResult(
                matches=True, chosen_subcat="CMP:LAP", confidence=0.99, model="m", latency_ms=1
            )
        ),
        thresholds=ModerationThresholds(),
        max_retries=3,
        backoff_base_seconds=0.25,
        sleep_fn=fake_sleep,
    )

    # Payload corrupto → directo a DLQ sin dormir.
    bad_msg = StreamMessage(msg_id="1-0", fields={"event": "bad"})
    assert await worker.process_message(bad_msg) == "dlq"
    assert sleeps == []
    assert fake_redis.xadd_calls[-1][1]["error_type"] == "InvalidEventPayload"

    # Error transitorio repetido → 2 backoffs (0.25, 0.5) y DLQ en intento 3.
    good_msg = StreamMessage(
        msg_id="2-0",
        fields={
            "event": EVENT_AD_CREATED,
            "ad_id": str(AD_ID),
            "subcat": "CMP:LAP",
            "agent_id": str(AGENT_ID),
        },
    )
    assert await worker.process_message(good_msg) == "dlq"
    assert sleeps == [0.25, 0.5]
    assert fake_redis.xadd_calls[-1][1]["error_type"] == "RuntimeError"
    assert fake_redis.xadd_calls[-1][1]["attempts"] == "3"
    assert ("s:e", "g", "2-0") in fake_redis.acks


def test_build_moderation_worker_and_format_ad_and_cli_fail_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """build_moderation_worker conecta Settings y moderation.main falla cerrado en production."""
    from tianguis.workers import moderation as mod_module

    formatted = format_ad_for_moderation(_ad_snapshot())
    assert "Laptop ThinkPad" in formatted and "CDMX" in formatted

    settings = Settings(_env_file=None)
    worker = build_moderation_worker(
        settings,
        sessionmaker=object(),  # type: ignore[arg-type]
        redis=_FakeStreamRedis(),  # type: ignore[arg-type]
    )
    assert isinstance(worker, ModerationWorker)

    monkeypatch.setenv("TIANGUIS_ENVIRONMENT", "production")
    monkeypatch.setenv("TIANGUIS_JEV_API_KEY", "short-bad-secret")
    get_settings.cache_clear()
    with pytest.raises(SystemExit) as caught:
        mod_module.main()
    assert caught.value.code != 0
    err = capsys.readouterr().err
    assert "TIANGUIS_JEV_API_KEY" in err
    assert "short-bad-secret" not in err
