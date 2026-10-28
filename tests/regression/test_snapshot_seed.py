"""Regresión del seed idempotente: snapshot dorado del catálogo en Postgres.

**Snapshot nuevo de la Fase 1** (justificación en
``docs/phases/FASE-1-REPORT.md``): congela el resultado observable de correr
``seed_taxonomy`` dos veces contra Postgres 16 + pgvector: conteos de cada
corrida y el catálogo ordenado (código, padre, nombre, descripción, sinónimos,
exclusiones y hash del ``attr_schema``). Cualquier cambio de datos o de
comportamiento del seed obliga a actualizar el snapshot **con justificación
escrita** (``AGENTS.md`` §7).
"""

from __future__ import annotations

import hashlib
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from syrupy.assertion import SnapshotAssertion

from tests.integration.conftest import (  # noqa: F401 (fixtures compartidos)
    async_database_url,
    db_engine,
    db_session,
    migrated_database,
    postgres_container,
    postgres_dsn,
)
from tests.support import canonical_json
from tianguis.db import seed as seed_module
from tianguis.db.seed import SeedResult, seed_taxonomy
from tianguis.domain.models import Category
from tianguis.domain.taxonomy import TaxonomyError, load_taxonomy

pytestmark = pytest.mark.regression


def _digest(value: Any) -> str:
    """SHA-256 canónico de un valor JSON (attr_schema)."""
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


async def test_snapshot_seed__idempotent_catalog_matches_golden(
    db_session: AsyncSession,  # noqa: F811 (fixture importado)
    snapshot: SnapshotAssertion,
) -> None:
    taxonomy = load_taxonomy()

    first = await seed_taxonomy(db_session, taxonomy)
    second = await seed_taxonomy(db_session, taxonomy)

    result = await db_session.execute(select(Category).order_by(Category.code))
    catalog = [
        {
            "code": category.code,
            "parent_code": category.parent_code,
            "name": category.name,
            "description": category.description,
            "synonyms": list(category.synonyms),
            "excludes": list(category.excludes),
            "attr_schema_sha256": _digest(category.attr_schema),
        }
        for category in result.scalars().all()
    ]
    payload = {
        "first_run": asdict(first),
        "second_run": asdict(second),
        "catalog": catalog,
    }

    assert canonical_json(payload) == snapshot


def test_snapshot_seed__cli_output_matches_golden(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    snapshot: SnapshotAssertion,
) -> None:
    """Congela el contrato observable del CLI (código de salida y stdout)."""

    async def fake_seed(_dsn: str, _path: Path) -> SeedResult:
        return SeedResult(inserted=52, updated=0, unchanged=0)

    monkeypatch.setattr(seed_module, "_seed_from_dsn", fake_seed)

    exit_code = seed_module.main(["--dsn", "postgresql+asyncpg://u:p@h/db"])

    assert canonical_json({"exit_code": exit_code, "stdout": capsys.readouterr().out}) == snapshot


def test_snapshot_seed__cli_error_output_matches_golden(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    snapshot: SnapshotAssertion,
) -> None:
    """Congela el contrato observable del CLI cuando la taxonomía es inválida."""

    async def failing_seed(_dsn: str, _path: Path) -> SeedResult:
        raise TaxonomyError("invalid taxonomy in seeds/taxonomy.yaml")

    monkeypatch.setattr(seed_module, "_seed_from_dsn", failing_seed)

    exit_code = seed_module.main(["--dsn", "postgresql+asyncpg://u:p@h/db"])

    captured = capsys.readouterr()
    observable = {"exit_code": exit_code, "stdout": captured.out, "stderr": captured.err}

    assert canonical_json(observable) == snapshot


# --- F2-05: dorado de _invalidate_cache vía el CLI (Redis sustituido por fake) -----


def test_invalidate_cache__observable_golden(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    snapshot: SnapshotAssertion,
) -> None:
    """Cubre ``seed._invalidate_cache`` vía ``main`` con Redis falso (F2-05).

    El CLI (con ``_seed_from_dsn`` sustituido, como los dorados existentes) y
    ``Redis.from_url`` monkeypatcheado por un fake (dependencia): la primera
    invalidación reporta ``deleted_keys=1``, la segunda ``0`` (llave ya
    borrada); si ``DEL`` falla, el cliente se cierra igual, stderr lleva el
    warning corto y la salida sigue 0. Dorado de stdout/stderr normalizados.
    """
    from tianguis.db.cache import CACHE_KEY

    async def fake_seed(_dsn: str, _path: Path) -> SeedResult:
        return SeedResult(inserted=52, updated=0, unchanged=0)

    monkeypatch.setattr(seed_module, "_seed_from_dsn", fake_seed)

    state: dict[str, Any] = {"has_key": True, "closed": 0, "delete_calls": 0, "key": None}

    class _FakeRedisClient:
        async def delete(self, key: str) -> int:
            state["delete_calls"] += 1
            state["key"] = key
            if state["has_key"]:
                state["has_key"] = False
                return 1
            return 0

        async def aclose(self) -> None:
            state["closed"] += 1

    class _FakeRedisCls:
        @classmethod
        def from_url(cls, url: str, **_kwargs: object) -> _FakeRedisClient:
            state["url"] = url
            return _FakeRedisClient()

    monkeypatch.setattr(seed_module.redis_asyncio, "Redis", _FakeRedisCls)

    # 1) Con la llave poblada: deleted_keys=1.
    rc_first = seed_module.main(["--dsn", "postgresql+asyncpg://u:p@h/db"])
    first = capsys.readouterr()

    # 2) Repetida con la llave ya borrada: deleted_keys=0.
    rc_second = seed_module.main(["--dsn", "postgresql+asyncpg://u:p@h/db"])
    second = capsys.readouterr()

    # 3) DEL falla: warning corto en stderr, exit 0 y el cliente se cierra igual.
    class _FailingRedisClient:
        async def delete(self, key: str) -> int:
            raise OSError("redis caído")

        async def aclose(self) -> None:
            state["closed"] += 1

    class _FailingRedisCls:
        @classmethod
        def from_url(cls, url: str, **_kwargs: object) -> _FailingRedisClient:
            return _FailingRedisClient()

    monkeypatch.setattr(seed_module.redis_asyncio, "Redis", _FailingRedisCls)
    rc_third = seed_module.main(["--dsn", "postgresql+asyncpg://u:p@h/db"])
    third = capsys.readouterr()

    assert (rc_first, rc_second, rc_third) == (0, 0, 0)
    assert "deleted_keys=1" in first.out
    assert "deleted_keys=0" in second.out
    assert "no invalidada" in third.err and "Traceback" not in third.err
    assert state["closed"] == 3  # el cliente se cierra SIEMPRE, incluso si DEL falla
    assert state["delete_calls"] == 2
    assert state["key"] == CACHE_KEY

    observable = {
        "first_run": {"exit_code": rc_first, "stdout": first.out, "stderr": first.err},
        "second_run": {"exit_code": rc_second, "stdout": second.out, "stderr": second.err},
        "failing_run": {"exit_code": rc_third, "stdout": third.out, "stderr": third.err},
        "clients_closed": state["closed"],
        "delete_calls": state["delete_calls"],
        "deleted_key": state["key"],
    }
    assert canonical_json(observable) == snapshot
