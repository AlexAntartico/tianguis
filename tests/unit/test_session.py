"""Pruebas unitarias de las fábricas de engine y sessionmaker (sin DB real)."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

import tianguis.db.session as session_module
from tianguis.db.session import build_engine, build_sessionmaker

pytestmark = pytest.mark.unit

DSN = "postgresql+asyncpg://usuario:clave@localhost:5432/tianguis"


async def test_build_engine__creates_an_async_engine_with_pre_ping() -> None:
    engine = build_engine(DSN)
    try:
        assert isinstance(engine, AsyncEngine)
        assert engine.url.drivername == "postgresql+asyncpg"
        assert engine.pool._pre_ping is True  # type: ignore[attr-defined]
    finally:
        await engine.dispose()


async def test_build_sessionmaker__binds_the_engine_without_expiring_on_commit() -> None:
    engine = build_engine(DSN)
    try:
        sessionmaker = build_sessionmaker(engine)

        assert isinstance(sessionmaker, async_sessionmaker)
        assert sessionmaker.kw["bind"] is engine
        assert sessionmaker.kw["expire_on_commit"] is False
    finally:
        await engine.dispose()


# --- build_engine: hide_parameters (F2-01) ---------------------------------------


def test_build_engine__passes_hide_parameters_to_create_async_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """build_engine exige ``hide_parameters=True`` en ``create_async_engine`` (F2-01).

    Spy sobre ``tianguis.db.session.create_async_engine`` (monkeypatch): el
    flag evita que SQLAlchemy formatee los parámetros SQL en los mensajes de
    error, de modo que un fallo de infraestructura no persista el
    ``token_hash`` ni otros valores en los logs.
    """
    captured: dict[str, Any] = {}

    def _spy(dsn: str, **kwargs: Any) -> object:
        captured["dsn"] = dsn
        captured["kwargs"] = kwargs
        return object()

    monkeypatch.setattr(session_module, "create_async_engine", _spy)
    build_engine(DSN)
    assert captured["dsn"] == DSN
    assert captured["kwargs"]["pool_pre_ping"] is True
    assert captured["kwargs"]["hide_parameters"] is True


async def test_build_engine__real_engine_hides_sql_parameters() -> None:
    """El engine real construido oculta parámetros SQL: ``hide_parameters is True``.

    Nota sobre el atributo observado: la corrección F2-01 esperaba el atributo
    privado ``engine.sync_engine._hide_parameters`` (única vía en SQLAlchemy
    2.0), pero en SQLAlchemy 2.1 el flag se expone como la PROPIEDAD PÚBLICA
    ``Engine.hide_parameters`` y el privado ya no existe; se observa la
    propiedad pública porque es la interfaz estable de esta versión.
    """
    engine = build_engine(DSN)
    try:
        assert isinstance(engine, AsyncEngine)
        assert engine.sync_engine.hide_parameters is True
    finally:
        await engine.dispose()
