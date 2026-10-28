"""Regresión (dorados) de app.py: ``main`` y la pila de ``create_http_app``.

Sin red ni DB (las conexiones de la fábrica son lazy):

- ``test_main__observable_golden`` congela la invocación EXACTA que
  :func:`tianguis.mcp_server.app.main` pasa a ``uvicorn.run`` (host, port,
  ``log_config=None`` y el tipo del app), con settings fijos y
  ``uvicorn.run`` monkeypathead (patrón del dorado de ``serve.main`` en
  ``tests/regression/test_snapshot_tools.py``).
- ``test_create_http_app__middleware_stack_golden`` dora la descripción de
  la pila que devuelve :func:`tianguis.mcp_server.app.create_http_app`
  (clase del middleware + app interno + servicio de auth) SIN valores
  sensibles: el pepper viaja como ``<pepper>`` (jamás el valor real) y solo
  se congela el booleano de que coincide con settings.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from pydantic import SecretStr
from syrupy.assertion import SnapshotAssertion

from tests.support import canonical_json
from tianguis.config import Settings
from tianguis.mcp_server import app as app_module
from tianguis.mcp_server.app import create_http_app

pytestmark = pytest.mark.regression

CURSOR_KEY = "regression-cursor-key"
FIXED_PORT = 8322


def _fixed_settings() -> Settings:
    """Settings deterministas del dorado (sin .env ni entorno)."""
    return Settings(
        _env_file=None,
        mcp_host="127.0.0.1",
        mcp_port=FIXED_PORT,
        cursor_signing_key=SecretStr(CURSOR_KEY),
    )


def _engine_of(asgi_app: Any) -> Any:
    """Engine del app de ``create_http_app`` (campos privados; ver test_app.py)."""
    return asgi_app._service._sessionmaker.kw["bind"]


def test_main__observable_golden(
    snapshot: SnapshotAssertion, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dorado de app.main: congela la invocación a uvicorn (host/port/log_config/app).

    ``uvicorn.run`` se monkeypathea (patrón del dorado de ``serve.main``):
    se congela que ``app.main`` sirve el app de ``create_http_app`` en el
    host/puerto de settings con ``log_config=None``. El engine construido
    (lazy, sin conexiones) se dispone al final para no dejar pools vivos.
    """
    recorded: dict[str, Any] = {}
    served_apps: list[Any] = []

    def fake_run(asgi_app: Any, *, host: str, port: int, log_config: Any = None) -> None:
        recorded.update(
            {
                "app_type": type(asgi_app).__name__,
                "host": host,
                "port": port,
                "log_config": log_config,
            }
        )
        served_apps.append(asgi_app)

    monkeypatch.setattr(app_module, "get_settings", lambda: _fixed_settings())
    monkeypatch.setattr(app_module, "configure_logging", lambda _settings: None)
    monkeypatch.setattr("tianguis.mcp_server.app.uvicorn.run", fake_run)

    app_module.main()

    assert canonical_json(recorded) == snapshot
    assert recorded["app_type"] == "BearerAuthMiddleware"

    # Cleanup: la fábrica no expone sus componentes; el engine sale del middleware.
    engine = _engine_of(served_apps[0])
    asyncio.run(engine.dispose())


def test_create_http_app__middleware_stack_golden(snapshot: SnapshotAssertion) -> None:
    """Dorado de la pila de create_http_app: middleware + servicio, pepper→<pepper>.

    Congela la DESCRIPCIÓN de la pila (clases del middleware, app interno y
    servicio de auth) sin valores sensibles: el pepper aparece como
    ``<pepper>`` (nunca el valor) y solo se congela el booleano de que el
    servicio recibió el de settings. Sin direcciones de objetos: solo nombres
    de clase, para que el dorado sea estable.
    """
    settings = _fixed_settings()
    asgi_app = create_http_app(settings)
    try:
        stack = {
            "middleware": type(asgi_app).__name__,
            "inner_app": type(asgi_app._app).__name__,
            "auth_service": type(asgi_app._service).__name__,
            "sessionmaker": type(asgi_app._service._sessionmaker).__name__,
            "engine": type(_engine_of(asgi_app)).__name__,
            "pepper": "<pepper>",
            "pepper_matches_settings": (
                asgi_app._service._pepper == settings.token_pepper.get_secret_value()
            ),
        }
        assert canonical_json(stack) == snapshot
        assert stack["middleware"] == "BearerAuthMiddleware"
        assert stack["pepper_matches_settings"] is True
    finally:
        asyncio.run(_engine_of(asgi_app).dispose())
