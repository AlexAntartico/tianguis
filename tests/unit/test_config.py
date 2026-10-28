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
