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
