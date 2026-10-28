"""Integración REAL de configure_logging/redact_sensitive (F2-05, parte 2).

Con :func:`tianguis.logging.configure_logging` ACTIVA y un servidor uvicorn
EN PROCESO sobre el stack real de ``build_server`` (helpers de
``tests/integration/test_app.py``), captura el stdout del proceso (structlog
con la configuración de ``configure_logging`` escribe a stdout):

(a) llamada con token válido → línea ``tool_call`` JSON con ``result=ok`` y
    SIN token/hash; TODA línea no vacía de stdout parsea como JSON (la cadena
    activa termina en ``JSONRenderer``, no hay ``ConsoleRenderer``);
(b) token inválido → 401 y NINGUNA línea contiene el token enviado;
(c) fallo SQL de authenticate (``DROP TABLE agents``, token válido) → 503 y
    línea ``auth_failure`` JSON con ``error_type`` pero sin hash/pepper/DSN.

ADVERTENCIA: ``configure_logging`` afecta al PROCESO COMPLETO. Estos tests
corren al final de su archivo (el de ``redact_sensitive`` rompe la tabla
``agents`` de la base del módulo) y RESTAURAN structlog SIEMPRE (``finally``
con la copia de ``structlog.get_config()``) para no contaminar otras pruebas
del proceso.
"""

from __future__ import annotations

import json

import httpx
import pytest
import structlog

from tests.integration.test_app import _create_agent, _mcp_call, _server
from tests.integration.test_auth import _drop_agents_table
from tests.integration.test_tools import (
    _run_seed_cli,
    _settings,
    _temporary_migrated_database,
)
from tianguis.logging import configure_logging
from tianguis.mcp_server.errors import INTERNAL

pytestmark = pytest.mark.integration

#: Pepper sintético del módulo (nunca uno real; solo coincide con settings).
PEPPER = "logging-integration-pepper"


@pytest.fixture(scope="module")
def seeded_services(postgres_dsn, redis_address):
    """URLs de la base temporal (migrada + seed real por CLI) y de Redis."""
    redis_host, redis_port = redis_address
    redis_url = f"redis://{redis_host}:{redis_port}/0"
    with _temporary_migrated_database(postgres_dsn) as async_url:
        seeded = _run_seed_cli(async_url, redis_url)
        assert seeded.returncode == 0, seeded.stderr
        yield async_url, redis_url


async def test_configure_logging__real_entrypoint(
    seeded_services: tuple[str, str],
    capfd: pytest.CaptureFixture[str],
) -> None:
    """configure_logging REAL: las líneas de log del servidor en proceso son JSON.

    Con la configuración activa, una llamada de herramienta con token válido
    produce en stdout al menos una línea ``tool_call`` con ``result=ok``; y
    TODA línea no vacía de stdout parsea como JSON (``JSONRenderer`` de la
    cadena, sin ``ConsoleRenderer``). Se restauran los valores previos de
    structlog SIEMPRE (``finally``): la configuración es de proceso completo.
    """
    async_url, redis_url = seeded_services
    settings = _settings(async_url, redis_url, token_pepper=PEPPER)
    previous = structlog.get_config()
    configure_logging(settings)  # afecta al PROCESO COMPLETO
    try:
        async with _server(settings) as running:
            token, _agent = await _create_agent(
                running.components.sessionmaker, settings, "agent-logging-ok"
            )
            capfd.readouterr()  # descarta lo capturado antes de la llamada
            async with _mcp_call(running.base_url, token, "list_taxonomy", {"cat": "CMP"}) as (
                is_error,
                payload,
            ):
                assert is_error is False, payload
                assert len(payload) == 6
            captured = capfd.readouterr()
            lines = [line for line in captured.out.splitlines() if line.strip()]
            assert lines, "sin líneas de log en stdout"
            events = [json.loads(line) for line in lines]  # TODAS parsean
            tool_calls = [event for event in events if event.get("event") == "tool_call"]
            assert tool_calls, events
            assert any(
                event.get("result") == "ok" and event.get("tool") == "list_taxonomy"
                for event in tool_calls
            )
    finally:
        # RESTAURA SIEMPRE: otras pruebas asumen la config por defecto o propia.
        structlog.configure(**previous)


async def test_redact_sensitive__real_entrypoint(
    seeded_services: tuple[str, str],
    capfd: pytest.CaptureFixture[str],
) -> None:
    """redact_sensitive REAL: token/hash/pepper/DSN jamás en las líneas JSON.

    (a) token válido → línea ``tool_call`` JSON con ``result=ok`` y SIN
    token ni hash (el procesador elimina las claves de ``SENSITIVE_KEYS``);
    (b) token inválido → 401 y NINGUNA línea contiene el token enviado;
    (c) fallo SQL (``DROP TABLE agents``; token válido) → 503 y línea
    ``auth_failure`` JSON con ``error_type`` pero sin hash/pepper/DSN.

    Corre al FINAL del archivo (rompe la tabla ``agents`` de la base del
    módulo) y restaura structlog SIEMPRE (``finally``).
    """
    async_url, redis_url = seeded_services
    settings = _settings(async_url, redis_url, token_pepper=PEPPER)
    invalid_token = "token-invalido-que-nadie-debe-loguear"
    previous = structlog.get_config()
    configure_logging(settings)  # afecta al PROCESO COMPLETO
    try:
        async with _server(settings) as running:
            token, agent = await _create_agent(
                running.components.sessionmaker, settings, "agent-logging-redact"
            )

            # (a) llamada válida: línea tool_call JSON con result=ok, sin token/hash.
            capfd.readouterr()
            async with _mcp_call(running.base_url, token, "list_taxonomy", {"cat": "CMP"}) as (
                is_error,
                payload,
            ):
                assert is_error is False, payload
            captured = capfd.readouterr()
            lines = [line for line in captured.out.splitlines() if line.strip()]
            assert lines, "sin líneas de log en stdout"
            events = [json.loads(line) for line in lines]  # TODAS parsean
            ok_events = [
                event
                for event in events
                if event.get("event") == "tool_call" and event.get("result") == "ok"
            ]
            assert ok_events, events
            combined_a = captured.out + captured.err
            assert token not in combined_a
            assert agent.token_hash not in combined_a
            assert agent.token_hash[:16] not in combined_a
            for key in ("token", "token_hash", "pepper", "untrusted_text"):
                assert all(key not in event for event in ok_events)

            # (b) token inválido → 401; NINGUNA línea contiene el token enviado.
            capfd.readouterr()
            async with httpx.AsyncClient(base_url=running.base_url) as client:
                response = await client.post(
                    "/mcp", headers={"Authorization": f"Bearer {invalid_token}"}
                )
            assert response.status_code == 401
            captured = capfd.readouterr()
            combined_b = captured.out + captured.err
            assert invalid_token not in combined_b
            assert token not in combined_b

            # (c) fallo SQL → 503; línea auth_failure JSON con error_type, sin secretos.
            capfd.readouterr()
            await _drop_agents_table(async_url)
            async with httpx.AsyncClient(base_url=running.base_url) as client:
                response = await client.post("/mcp", headers={"Authorization": f"Bearer {token}"})
            assert response.status_code == 503
            assert response.json() == {"error": {"code": INTERNAL, "detail": "internal error"}}
            captured = capfd.readouterr()
            lines = [line for line in captured.out.splitlines() if line.strip()]
            assert lines, "sin líneas de log en stdout"
            events = [json.loads(line) for line in lines]  # TODAS parsean
            failure = [event for event in events if event.get("event") == "auth_failure"]
            assert failure, events
            assert failure[0]["error_type"]  # presente y no vacío
            combined_c = captured.out + captured.err
            assert agent.token_hash not in combined_c
            assert agent.token_hash[:16] not in combined_c
            assert token not in combined_c
            assert "pepper" not in combined_c
            assert "postgresql://" not in combined_c
    finally:
        # RESTAURA SIEMPRE: otras pruebas asumen la config por defecto o propia.
        structlog.configure(**previous)
