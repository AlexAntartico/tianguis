"""Snapshot de regresión de la configuración observable (sin secretos)."""

from __future__ import annotations

import pytest
from syrupy.assertion import SnapshotAssertion

from tests.support import canonical_json
from tianguis.config import Settings, get_settings

pytestmark = pytest.mark.regression


def test_settings__default_public_json_snapshot(snapshot: SnapshotAssertion) -> None:
    settings = Settings(_env_file=None)

    observable = {
        "app_name": settings.app_name,
        "environment": settings.environment,
        "log_level": settings.log_level,
        "mcp": {
            "host": settings.mcp_host,
            "port": settings.mcp_port,
            "stateless_http": settings.mcp_stateless_http,
            "json_response": settings.mcp_json_response,
        },
        "database_driver": settings.database_url.get_secret_value().split("://", 1)[0],
        "redis_scheme": settings.redis_url.get_secret_value().split("://", 1)[0],
        "fase2": {
            "rate_limit_max": settings.rate_limit_max,
            "rate_limit_window_seconds": settings.rate_limit_window_seconds,
            "taxonomy_cache_ttl_seconds": settings.taxonomy_cache_ttl_seconds,
        },
        "fase3": {
            "deepseek_base_url": settings.deepseek_base_url,
            "deepseek_model": settings.deepseek_model,
            "jev_base_url": settings.jev_base_url,
            "jev_model": settings.jev_model,
            "llm_timeout_seconds": settings.llm_timeout_seconds,
            "moderation_backoff_base_seconds": settings.moderation_backoff_base_seconds,
            "moderation_block_threshold": settings.moderation_block_threshold,
            "moderation_chunk_max_tokens": settings.moderation_chunk_max_tokens,
            "moderation_chunk_min_tokens": settings.moderation_chunk_min_tokens,
            "moderation_chunk_overlap_tokens": settings.moderation_chunk_overlap_tokens,
            "moderation_claim_idle_ms": settings.moderation_claim_idle_ms,
            "moderation_consumer_group": settings.moderation_consumer_group,
            "moderation_dlq_stream": settings.moderation_dlq_stream,
            "moderation_max_cost_usd_per_ad": settings.moderation_max_cost_usd_per_ad,
            "moderation_max_retries": settings.moderation_max_retries,
            "moderation_max_tokens_per_ad": settings.moderation_max_tokens_per_ad,
            "moderation_reclassify_threshold": settings.moderation_reclassify_threshold,
            "moderation_review_threshold": settings.moderation_review_threshold,
            "moderation_stream": settings.moderation_stream,
        },
        "secrets_masked_in_repr": (
            "tianguis:tianguis" not in repr(settings)
            and "dev-only-pepper" not in repr(settings)
            and "dev-only-cursor-key" not in repr(settings)
            and "dev-only-jev-api-key" not in repr(settings)
            and "dev-only-deepseek-api-key" not in repr(settings)
        ),
    }

    assert canonical_json(observable) == snapshot


def test_get_settings__cached_environment_snapshot(
    snapshot: SnapshotAssertion, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Snapshot del comportamiento observable de ``get_settings`` (caché + entorno)."""
    monkeypatch.setenv("TIANGUIS_APP_NAME", "tianguis-snapshot")
    monkeypatch.setenv("TIANGUIS_MCP_PORT", "8765")

    first = get_settings()
    second = get_settings()

    observable = {
        "app_name": first.app_name,
        "environment": first.environment,
        "mcp_port": first.mcp_port,
        "same_instance": first is second,
    }

    assert canonical_json(observable) == snapshot
