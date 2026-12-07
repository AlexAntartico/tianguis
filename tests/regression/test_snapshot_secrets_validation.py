"""Regresión de validación de secretos por entorno (F-02) y redacción de llaves LLM."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from tianguis.config import Settings, format_settings_error
from tianguis.logging import SENSITIVE_KEYS, configure_logging, redact_sensitive

pytestmark = pytest.mark.regression


def test_format_settings_error__production_violations_golden() -> None:
    """F-02: congela el formato de error de Settings en production sin exponer valores."""
    with pytest.raises(ValidationError) as excinfo:
        Settings(
            _env_file=None,
            environment="production",
            token_pepper="",  # type: ignore[arg-type]
            cursor_signing_key="cambia-valor-secreto-de-ejemplo-largo-1234",  # type: ignore[arg-type]
            jev_api_key="demasiado-corto-12345",  # type: ignore[arg-type]
            # deepseek_api_key queda con default dev-only-*
        )

    rendered = format_settings_error(excinfo.value)

    assert "cambia-valor-secreto" not in rendered
    assert "demasiado-corto" not in rendered
    assert "dev-only-" not in rendered
    assert rendered == (
        "invalid configuration:\n"
        "  - settings: Value error, invalid secrets for environment 'production': "
        "TIANGUIS_TOKEN_PEPPER (token_pepper) must not be empty; "
        "TIANGUIS_CURSOR_SIGNING_KEY (cursor_signing_key) must not use a default or "
        "example placeholder; "
        "TIANGUIS_JEV_API_KEY (jev_api_key) must be at least 32 characters long; "
        "TIANGUIS_DEEPSEEK_API_KEY (deepseek_api_key) must not use a default or "
        "example placeholder"
    )


def test_redact_sensitive__phase3_llm_keys_golden() -> None:
    """D8/F-02: redact_sensitive elimina las llaves LLM y de cursor además de las de Fase 2."""
    configure_logging(Settings(_env_file=None))
    event = {
        "event": "moderation_stage",
        "stage": "jev_injection",
        "api_key": "secret-1",
        "jev_api_key": "secret-2",
        "deepseek_api_key": "secret-3",
        "cursor_signing_key": "secret-4",
    }

    redacted = redact_sensitive(None, "info", dict(event))

    assert redacted == {"event": "moderation_stage", "stage": "jev_injection"}
    assert set(SENSITIVE_KEYS) >= {
        "api_key",
        "jev_api_key",
        "deepseek_api_key",
        "cursor_signing_key",
    }
    assert json.dumps(redacted, sort_keys=True) == (
        '{"event": "moderation_stage", "stage": "jev_injection"}'
    )
