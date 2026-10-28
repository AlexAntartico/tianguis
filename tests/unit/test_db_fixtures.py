"""Pruebas unitarias de las fixtures de base de datos (con fakes, sin contenedores).

Las fixtures viven en ``tests/integration/conftest.py`` y son infraestructura
compartida de la suite (las usa también ``tests/regression/``). Aquí se prueban
sus ramas con dobles, sin levantar testcontainers; su uso real queda cubierto
por todos los tests de integración y de regresión que las consumen.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import pytest

from tests.integration import conftest as db_conftest

pytestmark = pytest.mark.unit

DSN = "postgresql://tianguis:tianguis@localhost:49153/test"


def test_async_database_url__converts_to_the_asyncpg_driver() -> None:
    assert (
        db_conftest.async_database_url.__wrapped__(DSN)
        == "postgresql+asyncpg://tianguis:tianguis@localhost:49153/test"
    )


def test_async_database_url__also_accepts_the_postgres_scheme() -> None:
    assert (
        db_conftest.async_database_url.__wrapped__("postgres://u:p@h:1/db")
        == "postgresql+asyncpg://u:p@h:1/db"
    )


@pytest.mark.parametrize(
    "invalid",
    ["", "mysql://u:p@h/db", "postgresql+asyncpg://u:p@h/db", "sin-esquema"],
)
def test_async_database_url__rejects_unexpected_dsns(invalid: str) -> None:
    with pytest.raises(ValueError):
        db_conftest.async_database_url.__wrapped__(invalid)


def test_migrated_database__runs_upgrade_head_with_an_absolute_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: dict[str, Any] = {}

    class FakeConfig:
        def __init__(self, path: str) -> None:
            calls["path"] = path

        def set_main_option(self, key: str, value: str) -> None:
            calls[key] = value

    def fake_upgrade(config: object, revision: str) -> None:
        calls["upgrade"] = revision

    monkeypatch.setattr(db_conftest, "AlembicConfig", FakeConfig)
    monkeypatch.setattr(db_conftest.command, "upgrade", fake_upgrade)

    url = "postgresql+asyncpg://u:p@h/db"
    result = db_conftest.migrated_database.__wrapped__(url)

    assert result == url
    assert calls["upgrade"] == "head"
    assert calls["sqlalchemy.url"] == url
    assert str(calls["path"]).endswith("alembic.ini")


class _FakeEngine:
    def __init__(self) -> None:
        self.disposed = False
        self.transaction = _FakeTransaction()
        self.session: _FakeSession | None = None

    async def dispose(self) -> None:
        self.disposed = True

    def connect(self) -> _FakeConnectContext:
        return _FakeConnectContext(self)


class _FakeTransaction:
    def __init__(self) -> None:
        self.rolled_back = False

    async def rollback(self) -> None:
        self.rolled_back = True


class _FakeConnection:
    def __init__(self, engine: _FakeEngine) -> None:
        self.engine = engine

    async def begin(self) -> _FakeTransaction:
        return self.engine.transaction


class _FakeConnectContext:
    def __init__(self, engine: _FakeEngine) -> None:
        self.engine = engine

    async def __aenter__(self) -> _FakeConnection:
        return _FakeConnection(self.engine)

    async def __aexit__(self, *exc_info: object) -> bool:
        return False


class _FakeSession:
    def __init__(self, bind: object, expire_on_commit: bool = True) -> None:
        self.bind = bind
        self.expire_on_commit = expire_on_commit
        self.closed = False

    async def close(self) -> None:
        self.closed = True


async def test_db_engine__yields_the_engine_and_disposes_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = _FakeEngine()
    monkeypatch.setattr(db_conftest, "build_engine", lambda _dsn: engine)

    generator: AsyncIterator[object] = db_conftest.db_engine.__wrapped__(
        "postgresql+asyncpg://u:p@h/db"
    )
    yielded = await anext(generator)

    assert yielded is engine
    await generator.aclose()
    assert engine.disposed is True


async def test_db_session__binds_the_connection_and_rolls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = _FakeEngine()
    monkeypatch.setattr(db_conftest, "AsyncSession", _FakeSession)

    generator: AsyncIterator[_FakeSession] = db_conftest.db_session.__wrapped__(engine)
    session = await anext(generator)

    assert session.bind.__class__.__name__ == "_FakeConnection"
    assert session.expire_on_commit is False
    await generator.aclose()
    assert session.closed is True
    assert engine.transaction.rolled_back is True
