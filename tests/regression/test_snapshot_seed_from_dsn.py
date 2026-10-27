"""Regresión de ``_seed_from_dsn`` sin mocks y dorado de ``build_sessionmaker``.

**Snapshots NUEVOS de la corrección P1** (justificación:
``docs/phases/FASE-1-CORRECCIONES-PLAN.md``; solo se actualizan con justificación
escrita, ``AGENTS.md`` §7):

1. ``test_seed_from_dsn__two_real_runs_match_golden_and_engines_are_disposed`` —
   regression de ``_seed_from_dsn`` (``seed.py:146``) SIN mocks: corre dos veces
   contra la base migrada del fixture (engine real, sesión real, ``commit``
   real) y congela ``{inserted, updated, unchanged, total}`` de cada corrida
   (idempotencia; ``total`` cierra además la celda regression de
   ``SeedResult.total``, ``seed.py:56``). La disposición del engine se observa
   con espías que NO sustituyen el motor: ``build_engine`` queda envuelto para
   registrar las instancias y ``AsyncEngine.dispose`` para registrar las
   llamadas, pero todo el trabajo de base de datos es real. La prueba deja
   ``categories`` como la encontró (vacía, con un ``DELETE`` + commit en
   ``finally``) para no contaminar al resto de la suite, que comparte la base.
2. ``test_build_sessionmaker__observable_config_matches_the_golden`` — dorado
   de la configuración observable de ``build_sessionmaker`` (``session.py:22``)
   contra el engine real del fixture: ``kw["bind"]`` es ese engine,
   ``expire_on_commit=False`` y una sesión de la fábrica ejecuta un
   ``SELECT 1`` vivo (sin introspección interna frágil).
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from syrupy.assertion import SnapshotAssertion

from tests.integration.conftest import (  # noqa: F401 (fixtures compartidos)
    async_database_url,
    db_engine,
    migrated_database,
    postgres_container,
    postgres_dsn,
)
from tests.support import canonical_json
from tianguis.db import seed as seed_module
from tianguis.db.seed import SeedResult, _seed_from_dsn
from tianguis.db.session import build_sessionmaker
from tianguis.domain.taxonomy import DEFAULT_TAXONOMY_PATH

pytestmark = pytest.mark.regression

EXPECTED_KEYS = 52


def _counts(result: SeedResult) -> dict[str, int]:
    """Conteos observables de una corrida (incluye ``SeedResult.total``)."""
    return {
        "inserted": result.inserted,
        "updated": result.updated,
        "unchanged": result.unchanged,
        "total": result.total,
    }


async def test_seed_from_dsn__two_real_runs_match_golden_and_engines_are_disposed(
    migrated_database: str,  # noqa: F811 (fixture importado)
    db_engine: AsyncEngine,  # noqa: F811 (fixture importado)
    monkeypatch: pytest.MonkeyPatch,
    snapshot: SnapshotAssertion,
) -> None:
    """Dorado de dos corridas reales e idempotentes; cada engine queda dispuesto."""
    created: list[AsyncEngine] = []
    disposed: list[AsyncEngine] = []
    real_build_engine = seed_module.build_engine
    real_dispose = AsyncEngine.dispose

    def recording_build_engine(dsn: str) -> AsyncEngine:
        """Envuelve al ``build_engine`` real: solo registra la instancia creada."""
        engine = real_build_engine(dsn)
        created.append(engine)
        return engine

    async def spy_dispose(self: AsyncEngine) -> None:
        """Espía de ``AsyncEngine.dispose``: registra y delega en el real."""
        disposed.append(self)
        await real_dispose(self)

    monkeypatch.setattr(seed_module, "build_engine", recording_build_engine)
    monkeypatch.setattr(AsyncEngine, "dispose", spy_dispose)

    try:
        first = await _seed_from_dsn(migrated_database, DEFAULT_TAXONOMY_PATH)
        second = await _seed_from_dsn(migrated_database, DEFAULT_TAXONOMY_PATH)

        payload = {
            "first_run": _counts(first),
            "second_run": _counts(second),
            "engines_created": len(created),
            "engines_disposed": len(disposed),
            "all_engines_disposed": all(engine in disposed for engine in created),
        }
        assert first.total == EXPECTED_KEYS
        assert second.total == EXPECTED_KEYS
        assert canonical_json(payload) == snapshot
    finally:
        # Limpieza con commit real: la base compartida queda como se encontró.
        async with db_engine.connect() as connection:
            await connection.execute(text("DELETE FROM categories"))
            await connection.commit()


async def test_build_sessionmaker__observable_config_matches_the_golden(
    db_engine: AsyncEngine,  # noqa: F811 (fixture importado)
    snapshot: SnapshotAssertion,
) -> None:
    """Dorado de la fábrica: liga el engine real, no expira al commit y sirve sesiones."""
    sessionmaker = build_sessionmaker(db_engine)

    async with sessionmaker() as session:
        one = await session.scalar(text("SELECT 1"))
        session_bind_is_engine = session.bind is db_engine

    observable = {
        "class": sessionmaker.class_.__name__,
        "kw_bind_is_the_fixture_engine": sessionmaker.kw["bind"] is db_engine,
        "kw_expire_on_commit": sessionmaker.kw["expire_on_commit"],
        "session_bind_is_the_fixture_engine": session_bind_is_engine,
        "live_select_1": one,
    }

    assert canonical_json(observable) == snapshot
