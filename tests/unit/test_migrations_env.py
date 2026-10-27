"""Pruebas unitarias de ``migrations/env.py`` (entorno Alembic) sin red ni DB.

``migrations/env.py`` se ejecuta al importarse y termina llamando a
``run_migrations_offline`` u ``run_migrations_online`` según el modo. Para
probarlo sin Alembic real ni base de datos, cada test lo carga con
``importlib.util.spec_from_file_location`` tras inyectar un stub de
``alembic.context`` en ``sys.modules`` y como atributo del paquete ``alembic``
(mock con ``config``, ``is_offline_mode``, ``configure``, ``begin_transaction``
y ``run_migrations``). Para el camino online se sustituye además
``sqlalchemy.ext.asyncio.async_engine_from_config`` por una fábrica de engines
fake, de modo que el flujo async completo (``connect`` → ``run_sync`` →
``dispose``) queda observado sin abrir conexiones.
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import alembic
import pytest
from sqlalchemy import pool

from tianguis.config import DEFAULT_DATABASE_URL
from tianguis.domain.models import Base

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = REPO_ROOT / "migrations" / "env.py"

INJECTED_URL = "postgresql+asyncpg://inyectado:secreto@example.com:5432/db"
ENV_URL = "postgresql+asyncpg://de-entorno:secreto@example.com:5432/db"


class _FakeAlembicConfig:
    """Sustituto de ``alembic.config.Config`` para el stub de contexto."""

    def __init__(self, url: str | None) -> None:
        self._url = url
        #: ``None`` evita que ``env.py`` ejecute ``fileConfig`` al importarse.
        self.config_file_name: str | None = None
        self.config_ini_section = "alembic"

    def get_main_option(self, name: str) -> str:
        assert name == "sqlalchemy.url"
        # Alembic devuelve "" (falsy) cuando la opción está vacía en el ini.
        return self._url or ""

    def get_section(self, name: str) -> dict[str, str]:
        assert name == self.config_ini_section
        return {}  # dict nuevo: ``env.py`` lo muta con la URL resuelta


class _FakeTransaction:
    """Context manager síncrono que registra cuántas veces se abrió."""

    def __init__(self, calls: dict[str, Any]) -> None:
        self._calls = calls

    def __enter__(self) -> _FakeTransaction:
        self._calls["begin_transaction"] = self._calls.get("begin_transaction", 0) + 1
        return self

    def __exit__(self, *exc_info: object) -> bool:
        return False


class _FakeSyncConnection:
    """Placeholder de la ``Connection`` síncrona que entrega ``run_sync``."""


class _FakeAsyncConnection:
    """Conexión async fake: ejecuta la función de migraciones vía ``run_sync``."""

    def __init__(self, calls: dict[str, Any]) -> None:
        self._calls = calls

    async def run_sync(self, fn: Any) -> None:
        self._calls["run_sync_fn"] = fn
        fn(_FakeSyncConnection())


class _FakeConnectContext:
    def __init__(self, calls: dict[str, Any]) -> None:
        self._calls = calls

    async def __aenter__(self) -> _FakeAsyncConnection:
        self._calls["connect"] = self._calls.get("connect", 0) + 1
        return _FakeAsyncConnection(self._calls)

    async def __aexit__(self, *exc_info: object) -> bool:
        return False


class _FakeAsyncEngine:
    """Engine async fake con ``connect`` y ``dispose`` observables."""

    def __init__(self, calls: dict[str, Any]) -> None:
        self._calls = calls

    def connect(self) -> _FakeConnectContext:
        return _FakeConnectContext(self._calls)

    async def dispose(self) -> None:
        self._calls["dispose"] = self._calls.get("dispose", 0) + 1


def _context_stub(
    config: _FakeAlembicConfig, *, offline: bool, calls: dict[str, Any]
) -> ModuleType:
    """Módulo stub de ``alembic.context`` que registra las llamadas de ``env.py``."""
    stub = ModuleType("alembic.context")
    stub.config = config
    stub.is_offline_mode = lambda: offline

    def configure(**kwargs: Any) -> None:
        calls.setdefault("configure", []).append(kwargs)

    def run_migrations() -> None:
        calls["run_migrations"] = calls.get("run_migrations", 0) + 1

    stub.configure = configure
    stub.begin_transaction = lambda: _FakeTransaction(calls)
    stub.run_migrations = run_migrations
    return stub


def _engine_factory(calls: dict[str, Any]) -> Any:
    """Fábrica fake de ``async_engine_from_config`` que registra sus argumentos."""

    def factory(configuration: dict[str, str], **kwargs: Any) -> _FakeAsyncEngine:
        calls["engine_configuration"] = dict(configuration)
        calls["engine_kwargs"] = kwargs
        return _FakeAsyncEngine(calls)

    return factory


def _load_env(
    monkeypatch: pytest.MonkeyPatch,
    *,
    offline: bool,
    url: str | None = None,
    with_engine_factory: bool = False,
) -> tuple[ModuleType, _FakeAlembicConfig, dict[str, Any]]:
    """Ejecuta ``migrations/env.py`` con el contexto stub y lo devuelve cargado.

    Al ejecutarse, el módulo corre ``run_migrations_offline`` (``offline=True``)
    o ``run_migrations_online`` (``offline=False``, requiere la fábrica fake).
    """
    config = _FakeAlembicConfig(url)
    calls: dict[str, Any] = {}
    stub = _context_stub(config, offline=offline, calls=calls)
    monkeypatch.setattr(alembic, "context", stub)
    monkeypatch.setitem(sys.modules, "alembic.context", stub)
    if with_engine_factory:
        monkeypatch.setattr(
            "sqlalchemy.ext.asyncio.async_engine_from_config", _engine_factory(calls)
        )
    spec = importlib.util.spec_from_file_location("tianguis_test_migrations_env", ENV_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, config, calls


def test_database_url__prefers_the_injected_sqlalchemy_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``_database_url`` devuelve ``sqlalchemy.url`` cuando viene inyectada."""
    module, _config, calls = _load_env(monkeypatch, offline=True, url=INJECTED_URL)

    assert module._database_url() == INJECTED_URL
    # La URL resuelta es la que ``run_migrations_offline`` pasó al contexto.
    assert calls["configure"][0]["url"] == INJECTED_URL


def test_database_url__falls_back_to_tianguis_database_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sin URL inyectada, ``_database_url`` lee ``TIANGUIS_DATABASE_URL``."""
    monkeypatch.setenv("TIANGUIS_DATABASE_URL", ENV_URL)
    module, _config, _calls = _load_env(monkeypatch, offline=True, url=None)

    assert module._database_url() == ENV_URL


def test_database_url__uses_the_settings_default_when_nothing_is_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sin URL inyectada ni variable de entorno siempre hay default de Settings.

    Documenta el comportamiento real: ``Settings.database_url`` tiene valor por
    defecto, así que ``_database_url`` nunca se queda sin fuente ni lanza error.
    """
    module, _config, _calls = _load_env(monkeypatch, offline=True, url=None)

    assert module._database_url() == DEFAULT_DATABASE_URL


def test_run_migrations_offline__configures_literal_binds_and_runs_migrations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``run_migrations_offline`` configura el contexto offline y corre las migraciones."""
    module, _config, calls = _load_env(monkeypatch, offline=True, url=INJECTED_URL)
    configure_calls_before = len(calls["configure"])

    module.run_migrations_offline()

    assert len(calls["configure"]) == configure_calls_before + 1
    kwargs = calls["configure"][-1]
    assert kwargs == {
        "url": INJECTED_URL,
        "target_metadata": Base.metadata,
        "literal_binds": True,
        "dialect_opts": {"paramstyle": "named"},
        "compare_type": True,
    }
    assert calls["begin_transaction"] == 2  # la importación + la llamada explícita
    assert calls["run_migrations"] == 2


def test_run_migrations_on_connection__configures_context_on_the_given_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``_run_migrations_on_connection`` configura el contexto sobre la conexión dada."""
    module, _config, calls = _load_env(monkeypatch, offline=True, url=INJECTED_URL)
    connection = _FakeSyncConnection()

    module._run_migrations_on_connection(connection)

    kwargs = calls["configure"][-1]
    assert kwargs == {
        "connection": connection,
        "target_metadata": Base.metadata,
        "compare_type": True,
    }
    assert calls["run_migrations"] == 2  # la importación offline + esta llamada


def test_run_async_migrations__builds_engine_runs_migrations_and_disposes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``_run_async_migrations`` crea el engine con la URL, migra y lo dispone."""
    module, _config, calls = _load_env(
        monkeypatch, offline=True, url=INJECTED_URL, with_engine_factory=True
    )

    asyncio.run(module._run_async_migrations())

    assert calls["engine_configuration"] == {"sqlalchemy.url": INJECTED_URL}
    assert calls["engine_kwargs"] == {"prefix": "sqlalchemy.", "poolclass": pool.NullPool}
    assert calls["connect"] == 1
    assert calls["run_sync_fn"] is module._run_migrations_on_connection
    assert calls["dispose"] == 1
    # ``run_sync`` ejecutó el cuerpo real: contexto configurado sobre la conexión.
    assert calls["configure"][-1]["connection"].__class__ is _FakeSyncConnection


def test_run_migrations_online__wraps_the_async_flow_with_asyncio_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``run_migrations_online`` ejecuta el flujo async completo desde contexto síncrono."""
    module, _config, calls = _load_env(
        monkeypatch, offline=True, url=INJECTED_URL, with_engine_factory=True
    )

    module.run_migrations_online()

    assert calls["connect"] == 1
    assert calls["dispose"] == 1
    assert calls["run_migrations"] == 2  # la importación offline + el flujo online
