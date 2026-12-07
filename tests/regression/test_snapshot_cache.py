"""Snapshots de regresión de la caché de taxonomía (Fase 2, plan D7).

Congela las entradas compactas que produce ``taxonomy_entry`` y la identidad
de la llave de Redis, para detectar cambios accidentales del formato cacheado.

F2-05 añade dorados de ``invalidate_taxonomy_cache`` (delete=1 luego 0) y de
``TaxonomyCache.list_all`` (miss consulta DB y llena Redis con TTL; hit no
toca DB), con sesión/Redis fakes deterministas (dependencias).
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from syrupy.assertion import SnapshotAssertion

from tests.support import canonical_json
from tianguis.db.cache import CACHE_KEY, TaxonomyCache, invalidate_taxonomy_cache, taxonomy_entry
from tianguis.domain.models import Category

pytestmark = pytest.mark.regression


def _category(**kwargs: Any) -> Category:
    """Categoría sintética determinista (sin UUIDs reales)."""
    defaults: dict[str, Any] = {
        "code": "CMP",
        "parent_code": None,
        "name": "Cómputo",
        "description": "Categoría de cómputo",
        "synonyms": [],
        "excludes": [],
        "attr_schema": None,
    }
    defaults.update(kwargs)
    return Category(**defaults)


def test_taxonomy_entry__golden_snapshot(snapshot: SnapshotAssertion) -> None:
    """Casos dorados de la entrada compacta: raíz, subcategoría y con listas."""
    schema = {
        "type": "object",
        "properties": {"ram": {"type": "number"}},
        "required": ["ram"],
        "additionalProperties": False,
    }
    observable = {
        "cache_key": CACHE_KEY,
        "root": taxonomy_entry(_category()),
        "subcategory": taxonomy_entry(
            _category(
                code="CMP:LAP",
                parent_code="CMP",
                name="Laptops",
                description="Laptops nuevas y usadas",
                attr_schema=schema,
            )
        ),
        "with_lists": taxonomy_entry(
            _category(
                code="CMP:CEL",
                parent_code="CMP",
                name="Celulares",
                description="Teléfonos móviles",
                synonyms=["smartphone"],
                excludes=["tablet"],
                attr_schema=schema,
            )
        ),
    }

    assert canonical_json(observable) == snapshot


# --- F2-05: dorados de invalidate_taxonomy_cache y TaxonomyCache.list_all ----------


class _GoldenRedis:
    """Doble mínimo determinista de ``redis.asyncio.Redis``: get/set/delete con TTL."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.set_calls = 0

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self.set_calls += 1
        self.store[key] = value
        self.ttls[key] = int(ex) if ex is not None else 0
        return True

    async def delete(self, key: str) -> int:
        return int(self.store.pop(key, None) is not None)


class _GoldenResult:
    """Resultado fake de ``execute``: ``scalars().all()`` con las categorías fijas."""

    def __init__(self, categories: list[Category]) -> None:
        self._categories = categories

    def scalars(self) -> Any:
        outer = self

        class _Scalars:
            def all(self) -> list[Category]:
                return list(outer._categories)

        return _Scalars()


class _GoldenSession:
    """Sesión fake determinista: devuelve el catálogo fijo y cuenta lecturas a DB."""

    def __init__(self, categories: list[Category]) -> None:
        self._categories = categories
        self.execute_calls = 0

    async def execute(self, *_args: Any, **_kwargs: Any) -> _GoldenResult:
        self.execute_calls += 1
        return _GoldenResult(self._categories)


class _GoldenSessionMaker:
    """Sessionmaker fake que entrega siempre la misma sesión."""

    def __init__(self, session: _GoldenSession) -> None:
        self.session = session

    def __call__(self) -> Any:
        session = self.session

        class _Ctx:
            async def __aenter__(self) -> _GoldenSession:
                return session

            async def __aexit__(self, *_exc: Any) -> None:
                return None

        return _Ctx()


async def test_invalidate_taxonomy_cache__observable_golden(
    snapshot: SnapshotAssertion,
) -> None:
    """Cubre ``invalidate_taxonomy_cache``: delete=1 luego 0, dorado por caso.

    Con la llave poblada la invalidación devuelve 1 (y la llave desaparece);
    repetida con la llave ausente devuelve 0. El dorado congela el valor de
    retorno de cada caso y la llave afectada.
    """
    redis = _GoldenRedis()
    redis.store[CACHE_KEY] = "[]"

    first = await invalidate_taxonomy_cache(redis)  # type: ignore[arg-type]
    second = await invalidate_taxonomy_cache(redis)  # type: ignore[arg-type]

    assert first == 1
    assert second == 0
    observable = {
        "cache_key": CACHE_KEY,
        "populated_delete": first,
        "absent_delete": second,
        "key_gone_after": CACHE_KEY not in redis.store,
    }
    assert observable["key_gone_after"] is True
    assert canonical_json(observable) == snapshot


async def test_taxonomycache_list_all__observable_golden(
    snapshot: SnapshotAssertion,
) -> None:
    """Cubre ``TaxonomyCache.list_all``: miss consulta DB y llena Redis; hit no toca DB.

    Catálogo determinista en sesión+Redis fakes (dependencias): la primera
    lectura (miss) consulta Postgres, llena Redis con TTL y devuelve las
    entradas ordenadas; la segunda (hit) sale de Redis sin tocar la DB. El
    dorado congela las entradas, el documento JSON guardado (compacto) y el TTL.
    """
    schema = {"type": "object", "properties": {"ram": {"type": "number"}}}
    categories = [
        _category(code="CMP", name="Cómputo", description="Categoría de cómputo"),
        _category(
            code="CMP:LAP",
            parent_code="CMP",
            name="Laptops",
            description="Laptops y notebooks",
            attr_schema=schema,
        ),
        _category(
            code="CMP:CEL",
            parent_code="CMP",
            name="Celulares",
            description="Teléfonos móviles",
            synonyms=["smartphone"],
            excludes=["tablet"],
        ),
    ]
    session = _GoldenSession(categories)
    maker = _GoldenSessionMaker(session)
    redis = _GoldenRedis()
    cache = TaxonomyCache(redis, maker, ttl_seconds=300)  # type: ignore[arg-type]

    first = await cache.list_all()
    second = await cache.list_all()

    assert second == first  # el hit devuelve lo mismo
    observable = {
        "entries": first,
        "document_json": redis.store[CACHE_KEY],
        "ttl_seconds": redis.ttls[CACHE_KEY],
        "db_reads": session.execute_calls,
        "redis_writes": redis.set_calls,
    }
    assert session.execute_calls == 1  # la segunda lectura no tocó la DB
    assert redis.set_calls == 1
    assert json.loads(redis.store[CACHE_KEY]) == first  # el documento son las entradas
    assert canonical_json(observable) == snapshot
