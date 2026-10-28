"""Pruebas unitarias de las fábricas de engine y sessionmaker (sin DB real)."""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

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
