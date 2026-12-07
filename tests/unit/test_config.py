"""Pruebas unitarias de :class:`tianguis.config.Settings` y ``get_settings``."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from tianguis.config import Settings, get_settings

pytestmark = pytest.mark.unit


def _settings(**overrides: object) -> Settings:
    """Construye settings sin leer ningún archivo ``.env``."""
    return Settings(_env_file=None, **overrides)


def test_settings__defaults_are_dev_safe() -> None:
    settings = _settings()

    assert settings.app_name == "tianguis"
    assert settings.environment == "dev"
    assert settings.log_level == "INFO"
    assert settings.mcp_host == "127.0.0.1"
    assert settings.mcp_port == 8000
    assert settings.mcp_stateless_http is True
    assert settings.mcp_json_response is True
    assert settings.database_url.get_secret_value().startswith("postgresql+asyncpg://")
    assert settings.redis_url.get_secret_value().startswith("redis://")


def test_settings__fase2_defaults() -> None:
    """Defaults de la Fase 2: pepper/clave de cursor enmascarados, límites sanos."""
    settings = _settings()

    assert settings.token_pepper.get_secret_value()
    assert settings.cursor_signing_key.get_secret_value()
    assert settings.rate_limit_max == 60
    assert settings.rate_limit_window_seconds == 60.0
    assert settings.taxonomy_cache_ttl_seconds == 300


def test_settings__fase2_secrets_are_masked_in_repr() -> None:
    settings = _settings()

    rendered = repr(settings)

    assert settings.token_pepper.get_secret_value() not in rendered
    assert settings.cursor_signing_key.get_secret_value() not in rendered


def test_settings__reads_fase2_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cada variable nueva de la Fase 2 se lee del entorno (prefijo TIANGUIS_)."""
    monkeypatch.setenv("TIANGUIS_TOKEN_PEPPER", "pepper-real")
    monkeypatch.setenv("TIANGUIS_CURSOR_SIGNING_KEY", "clave-real")
    monkeypatch.setenv("TIANGUIS_RATE_LIMIT_MAX", "5")
    monkeypatch.setenv("TIANGUIS_RATE_LIMIT_WINDOW_SECONDS", "30.5")
    monkeypatch.setenv("TIANGUIS_TAXONOMY_CACHE_TTL_SECONDS", "10")

    settings = _settings()

    assert settings.token_pepper.get_secret_value() == "pepper-real"
    assert settings.cursor_signing_key.get_secret_value() == "clave-real"
    assert settings.rate_limit_max == 5
    assert settings.rate_limit_window_seconds == 30.5
    assert settings.taxonomy_cache_ttl_seconds == 10


@pytest.mark.parametrize(
    ("field", "raw"),
    [
        ("rate_limit_max", "0"),
        ("rate_limit_window_seconds", "0"),
        ("taxonomy_cache_ttl_seconds", "0"),
    ],
)
def test_settings__rejects_invalid_fase2_values(
    monkeypatch: pytest.MonkeyPatch, field: str, raw: str
) -> None:
    monkeypatch.setenv(f"TIANGUIS_{field.upper()}", raw)

    with pytest.raises(ValidationError):
        _settings()


def test_settings__secrets_are_masked_in_repr() -> None:
    settings = _settings()

    rendered = repr(settings)

    assert settings.database_url.get_secret_value() not in rendered
    assert "tianguis:tianguis" not in rendered


def test_settings__reads_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TIANGUIS_APP_NAME", "tianguis-entorno")
    monkeypatch.setenv("TIANGUIS_ENVIRONMENT", "test")
    monkeypatch.setenv("TIANGUIS_MCP_PORT", "9100")
    monkeypatch.setenv("TIANGUIS_DATABASE_URL", "postgresql+asyncpg://u:p@db:5432/x")
    monkeypatch.setenv("TIANGUIS_MCP_STATELESS_HTTP", "false")

    settings = _settings()

    assert settings.app_name == "tianguis-entorno"
    assert settings.environment == "test"
    assert settings.mcp_port == 9100
    assert settings.database_url.get_secret_value() == "postgresql+asyncpg://u:p@db:5432/x"
    assert settings.mcp_stateless_http is False


@pytest.mark.parametrize("invalid", ["qa", "produccion", ""])
def test_settings__rejects_invalid_environment(invalid: str) -> None:
    with pytest.raises(ValidationError):
        _settings(environment=invalid)


@pytest.mark.parametrize("invalid_port", [0, -1, 65536])
def test_settings__rejects_out_of_range_port(invalid_port: int) -> None:
    with pytest.raises(ValidationError):
        _settings(mcp_port=invalid_port)


def test_get_settings__caches_the_result() -> None:
    first = get_settings()
    second = get_settings()

    assert first is second

    get_settings.cache_clear()
    third = get_settings()

    assert third is not first


def test_get_settings__uses_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TIANGUIS_APP_NAME", "desde-entorno")

    assert get_settings().app_name == "desde-entorno"


# --- Fase 3: configuración LLM/moderación y validador F-02 -----------------------

_VALID_SECRET_A = "s" * 32
_VALID_SECRET_B = "k" * 40
_VALID_SECRET_C = "j" * 36
_VALID_SECRET_D = "d" * 48


def _prod_secrets(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "token_pepper": _VALID_SECRET_A,
        "cursor_signing_key": _VALID_SECRET_B,
        "jev_api_key": _VALID_SECRET_C,
        "deepseek_api_key": _VALID_SECRET_D,
    }
    base.update(overrides)
    return base


def test_settings__fase3_defaults_and_masking() -> None:
    """Defaults de Fase 3 y enmascarado de llaves Jev/DeepSeek en repr."""
    settings = _settings()

    assert settings.jev_model == "jev-guard-v1"
    assert settings.deepseek_model == "deepseek-flash"
    assert settings.llm_timeout_seconds == 10.0
    assert settings.moderation_block_threshold == 0.85
    assert settings.moderation_review_threshold == 0.35
    assert settings.moderation_reclassify_threshold == 0.85
    assert settings.moderation_chunk_min_tokens == 500
    assert settings.moderation_chunk_max_tokens == 1000
    assert settings.moderation_chunk_overlap_tokens == 50
    assert settings.moderation_max_tokens_per_ad == 12000
    assert settings.moderation_max_cost_usd_per_ad == 0.02
    assert settings.moderation_stream == "tianguis:ads:events"
    assert settings.moderation_consumer_group == "moderation-workers"
    assert settings.moderation_dlq_stream == "tianguis:ads:dlq"
    assert settings.moderation_max_retries == 3
    assert settings.moderation_backoff_base_seconds == 1.0
    assert settings.moderation_claim_idle_ms == 60000

    rendered = repr(settings)
    assert settings.jev_api_key.get_secret_value() not in rendered
    assert settings.deepseek_api_key.get_secret_value() not in rendered


@pytest.mark.parametrize("env", ["staging", "production"])
def test_settings__accepts_strong_secrets_in_strict_environments(env: str) -> None:
    """staging y production aceptan secretos >= 32 chars sin prefijos de ejemplo."""
    settings = _settings(environment=env, **_prod_secrets())

    assert settings.environment == env
    assert len(settings.token_pepper.get_secret_value()) == 32


@pytest.mark.parametrize("env", ["staging", "production"])
@pytest.mark.parametrize(
    "field", ["token_pepper", "cursor_signing_key", "jev_api_key", "deepseek_api_key"]
)
@pytest.mark.parametrize(
    "bad_value",
    [
        "",
        "   ",
        "dev-only-this-is-longer-than-thirty-two-chars-1234",
        "DEV-ONLY-this-is-longer-than-thirty-two-chars-1234",
        "cambia-este-secreto-de-ejemplo-muy-largo-12345",
        "CAMBIA-este-secreto-de-ejemplo-muy-largo-12345",
        "short-secret-only-31-chars-1234",
    ],
    ids=[
        "empty",
        "whitespace",
        "dev-only",
        "dev-only-upper",
        "cambia",
        "cambia-upper",
        "too-short-31",
    ],
)
def test_settings__rejects_weak_secrets_in_strict_environments_without_echo(
    env: str, field: str, bad_value: str
) -> None:
    """F-02: rechaza secretos débiles/ejemplo/vacíos en staging/production sin eco."""
    from tianguis.config import format_settings_error

    with pytest.raises(ValidationError) as excinfo:
        _settings(environment=env, **_prod_secrets(**{field: bad_value}))

    formatted = format_settings_error(excinfo.value)
    assert f"TIANGUIS_{field.upper()}" in formatted
    assert field in formatted
    if bad_value.strip():
        assert bad_value not in formatted
        assert bad_value not in str(excinfo.value)


@pytest.mark.parametrize("env", ["dev", "test"])
def test_settings__allows_dev_defaults_in_dev_and_test(env: str) -> None:
    """dev y test siguen permitiendo los defaults locales sin fricción."""
    settings = _settings(environment=env)

    assert settings.environment == env


@pytest.mark.parametrize(
    "overrides",
    [
        {"moderation_review_threshold": 0.85, "moderation_block_threshold": 0.85},
        {"moderation_review_threshold": 0.90, "moderation_block_threshold": 0.85},
        {"moderation_chunk_min_tokens": 1001, "moderation_chunk_max_tokens": 1000},
        {"moderation_chunk_min_tokens": 500, "moderation_chunk_overlap_tokens": 500},
    ],
)
def test_settings__rejects_inconsistent_moderation_bounds(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        _settings(**overrides)
