"""Workers de moderación, clasificación y cola Redis Streams (Fase 3)."""

from __future__ import annotations

from tianguis.workers.classifier import (
    ClassificationDecision,
    attributes_match_schema,
    decide_classification,
)
from tianguis.workers.moderation import (
    STAGE_CLASSIFIER,
    STAGE_JEV,
    STAGE_SECOND_JUDGE,
    AdSnapshot,
    ModerationOutcome,
    ModerationThresholds,
    ModerationWorker,
    StageLogEntry,
    build_moderation_worker,
    decide_chunk_verdict,
    decide_second_judge,
    format_ad_for_moderation,
    injection_risk_score,
    moderate_ad,
)
from tianguis.workers.queue import (
    EVENT_AD_CREATED,
    AdCreatedEvent,
    AdEventPublisher,
    RedisAdEventQueue,
    StreamMessage,
    compute_backoff_seconds,
    parse_ad_created_event,
)

__all__ = [
    "EVENT_AD_CREATED",
    "STAGE_CLASSIFIER",
    "STAGE_JEV",
    "STAGE_SECOND_JUDGE",
    "AdCreatedEvent",
    "AdEventPublisher",
    "AdSnapshot",
    "ClassificationDecision",
    "ModerationOutcome",
    "ModerationThresholds",
    "ModerationWorker",
    "RedisAdEventQueue",
    "StageLogEntry",
    "StreamMessage",
    "attributes_match_schema",
    "build_moderation_worker",
    "compute_backoff_seconds",
    "decide_chunk_verdict",
    "decide_classification",
    "decide_second_judge",
    "format_ad_for_moderation",
    "injection_risk_score",
    "moderate_ad",
    "parse_ad_created_event",
]
