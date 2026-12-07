"""Clientes LLM y protocolos de moderación de tianguis (Fase 3)."""

from __future__ import annotations

from tianguis.llm.deepseek_client import (
    DEEPSEEK_CLASSIFIER_SYSTEM_PROMPT,
    DEEPSEEK_SECOND_JUDGE_SYSTEM_PROMPT,
    NO_MATCH_SUBCAT,
    DeepSeekFlashClient,
    build_classifier_messages,
    build_classifier_response_schema,
    build_second_judge_messages,
    parse_classification_response,
)
from tianguis.llm.jev_client import (
    JEV_SYSTEM_PROMPT,
    JevClient,
    build_jev_messages,
    chunk_text,
    estimate_tokens,
    extract_chat_completion_content,
    parse_injection_response,
)
from tianguis.llm.protocols import (
    AdModerationBudget,
    CategoryClassifierClient,
    CategoryVerificationResult,
    InjectionChunkVerdict,
    InjectionFilterClient,
    LLMBudgetExceededError,
    LLMError,
    LLMResponseError,
    LLMTimeoutError,
    LLMTransportError,
    SecondJudgeClient,
    SubcategoryCandidate,
)

__all__ = [
    "DEEPSEEK_CLASSIFIER_SYSTEM_PROMPT",
    "DEEPSEEK_SECOND_JUDGE_SYSTEM_PROMPT",
    "JEV_SYSTEM_PROMPT",
    "NO_MATCH_SUBCAT",
    "AdModerationBudget",
    "CategoryClassifierClient",
    "CategoryVerificationResult",
    "DeepSeekFlashClient",
    "InjectionChunkVerdict",
    "InjectionFilterClient",
    "JevClient",
    "LLMBudgetExceededError",
    "LLMError",
    "LLMResponseError",
    "LLMTimeoutError",
    "LLMTransportError",
    "SecondJudgeClient",
    "SubcategoryCandidate",
    "build_classifier_messages",
    "build_classifier_response_schema",
    "build_jev_messages",
    "build_second_judge_messages",
    "chunk_text",
    "estimate_tokens",
    "extract_chat_completion_content",
    "parse_classification_response",
    "parse_injection_response",
]
