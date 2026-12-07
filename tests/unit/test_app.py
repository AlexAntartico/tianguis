"""Pruebas unitarias de la fábrica de servidor MCP (:func:`create_app`/`build_server`)."""

from __future__ import annotations

import pytest
from mcp.server.fastmcp import FastMCP

from tianguis.config import Settings, get_settings
from tianguis.mcp_server.app import build_server, create_app, create_http_app
from tianguis.mcp_server.auth import BearerAuthMiddleware

pytestmark = pytest.mark.unit

#: Las 6 herramientas de la Fase 2 (contrato §4), en orden alfabético.
FASE2_TOOLS = ["close_ad", "get_ad", "list_taxonomy", "my_ads", "post_ad", "search_ads"]


def _settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_create_app__returns_fastmcp_with_configured_name() -> None:
    app = create_app(_settings(app_name="tianguis-pruebas"))

    assert isinstance(app, FastMCP)
    assert app.name == "tianguis-pruebas"


def test_create_app__wires_transport_settings() -> None:
    app = create_app(
        _settings(
            # 192.0.2.0/24 (TEST-NET-1) evita "bind to all interfaces" incluso en tests.
            mcp_host="192.0.2.10",
            mcp_port=9090,
            mcp_stateless_http=True,
            mcp_json_response=True,
        )
    )

    assert app.settings.host == "192.0.2.10"
    assert app.settings.port == 9090
    assert app.settings.stateless_http is True
    assert app.settings.json_response is True


async def test_create_app__registers_fase2_tools() -> None:
    """create_app registra EXACTAMENTE las 6 herramientas de la Fase 2."""
    tools = await create_app(_settings()).list_tools()

    assert sorted(tool.name for tool in tools) == FASE2_TOOLS


def test_create_app__falls_back_to_get_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TIANGUIS_APP_NAME", "desde-entorno")
    get_settings.cache_clear()

    app = create_app()

    assert app.name == "desde-entorno"


# --- build_server: conexión settings → servicios ----------------------------------


def test_build_server__wires_rate_limit_from_settings() -> None:
    """build_server conecta rate_limit_max/window de Settings al rate limiter."""
    settings = _settings(rate_limit_max=7, rate_limit_window_seconds=42.5)
    components = build_server(settings)

    limiter = components.tools_services.rate_limiter
    assert limiter._max_calls == 7
    assert limiter._window_seconds == 42.5


def test_build_server__wires_cache_ttl_and_pepper_from_settings() -> None:
    """build_server conecta el TTL de la caché y el pepper del hash al servicio."""
    settings = _settings(taxonomy_cache_ttl_seconds=1234, token_pepper="pepper-unit-test")
    components = build_server(settings)

    assert components.tools_services.cache._ttl_seconds == 1234
    assert components.auth_service._pepper == "pepper-unit-test"


def test_build_server__components_are_the_services_of_tools() -> None:
    """ToolServices reúne settings, sessionmaker, redis, caché, rate limiter y cola."""
    from tianguis.workers.queue import RedisAdEventQueue

    settings = _settings(
        moderation_stream="custom:ads:events",
        moderation_consumer_group="custom-group",
        moderation_dlq_stream="custom:ads:dlq",
    )
    components = build_server(settings)

    services = components.tools_services
    assert services.settings is settings
    assert services.sessionmaker is components.sessionmaker
    assert services.redis is components.redis
    assert services.cache._redis is components.redis
    assert isinstance(services.event_publisher, RedisAdEventQueue)
    assert services.event_publisher.stream == "custom:ads:events"
    assert services.event_publisher.group == "custom-group"
    assert services.event_publisher.dlq_stream == "custom:ads:dlq"
    assert components.app.name == settings.app_name


def test_create_http_app__returns_pure_asgi_callable() -> None:
    """create_http_app devuelve un callable ASGI (lazy: no abre conexiones)."""
    http_app = create_http_app(_settings())

    assert callable(http_app)
    assert isinstance(http_app, BearerAuthMiddleware)


# --- main() / serve.main(): entrada para uvicorn ---------------------------------


def _fake_uvicorn_run(monkeypatch: pytest.MonkeyPatch, target: str) -> dict[str, object]:
    """Sustituye ``uvicorn.run`` y devuelve lo que recibe (app/host/port/log_config)."""
    recorded: dict[str, object] = {}

    def fake_run(app: object, *, host: str, port: int, log_config: object = None) -> None:
        recorded["app"] = app
        recorded["host"] = host
        recorded["port"] = port
        recorded["log_config"] = log_config

    monkeypatch.setattr(f"{target}.uvicorn.run", fake_run)
    return recorded


def test_main__configures_logging_and_serves_with_uvicorn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """app.main(): configure_logging + uvicorn.run sobre create_http_app."""
    from tianguis.mcp_server import app as app_module

    settings = _settings(mcp_host="127.0.0.1", mcp_port=8123)
    recorded = _fake_uvicorn_run(monkeypatch, "tianguis.mcp_server.app")
    configured: list[Settings] = []
    monkeypatch.setattr(app_module, "get_settings", lambda: settings)
    monkeypatch.setattr(app_module, "configure_logging", configured.append)

    app_module.main()

    assert recorded["host"] == "127.0.0.1"
    assert recorded["port"] == 8123
    assert recorded["log_config"] is None
    assert callable(recorded["app"])
    assert configured == [settings]


def test_serve_main__uses_settings_host_and_port(monkeypatch: pytest.MonkeyPatch) -> None:
    """serve.main() sin flags: sirve con el host/puerto de Settings."""
    from tianguis.mcp_server import serve

    settings = _settings(mcp_host="127.0.0.1", mcp_port=8124)
    recorded = _fake_uvicorn_run(monkeypatch, "tianguis.mcp_server.serve")
    monkeypatch.setattr(serve, "get_settings", lambda: settings)
    monkeypatch.setattr(serve, "configure_logging", lambda _settings: None)

    serve.main([])

    assert recorded["host"] == "127.0.0.1"
    assert recorded["port"] == 8124
    assert recorded["log_config"] is None
    assert callable(recorded["app"])


def test_serve_main__host_port_flags_override_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """--host/--port PISAN settings (model_copy) y llegan a uvicorn."""
    from tianguis.mcp_server import serve

    settings = _settings(mcp_host="127.0.0.1", mcp_port=8125)
    recorded = _fake_uvicorn_run(monkeypatch, "tianguis.mcp_server.serve")
    monkeypatch.setattr(serve, "get_settings", lambda: settings)
    monkeypatch.setattr(serve, "configure_logging", lambda _settings: None)

    serve.main(["--host", "192.0.2.20", "--port", "9999"])

    assert recorded["host"] == "192.0.2.20"
    assert recorded["port"] == 9999
    # La configuración original no muta.
    assert settings.mcp_host == "127.0.0.1"
    assert settings.mcp_port == 8125


def test_main__exits_nonzero_on_invalid_production_secrets_without_leaking(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """app.main(): falla con exit code != 0 y stderr sin valores en production."""
    from tianguis.mcp_server import app as app_module

    short_secret = "secreto-corto-no-debe-salir"
    monkeypatch.setenv("TIANGUIS_ENVIRONMENT", "production")
    monkeypatch.setenv("TIANGUIS_TOKEN_PEPPER", short_secret)
    get_settings.cache_clear()

    with pytest.raises(SystemExit) as caught:
        app_module.main()

    assert caught.value.code != 0
    err = capsys.readouterr().err
    assert "TIANGUIS_TOKEN_PEPPER" in err
    assert short_secret not in err
    assert "dev-only-" not in err


def test_serve_main__exits_nonzero_on_invalid_production_secrets_without_leaking(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """serve.main(): falla con exit code != 0 y stderr sin valores en production."""
    from tianguis.mcp_server import serve

    placeholder = "cambia-secreto-de-ejemplo-que-no-se-imprime-1234"
    monkeypatch.setenv("TIANGUIS_ENVIRONMENT", "staging")
    monkeypatch.setenv("TIANGUIS_JEV_API_KEY", placeholder)
    get_settings.cache_clear()

    with pytest.raises(SystemExit) as caught:
        serve.main([])

    assert caught.value.code != 0
    err = capsys.readouterr().err
    assert "TIANGUIS_JEV_API_KEY" in err
    assert placeholder not in err
    assert "dev-only-" not in err
