"""Pruebas unitarias de la caché de taxonomía (:mod:`tianguis.db.cache`).

Sin red ni DB: Redis y la sesión son fakes (política de pruebas).
"""

from __future__ import annotations

from typing import Any

import pytest

from tianguis.db.cache import (
    CACHE_KEY,
    TaxonomyCache,
    invalidate_taxonomy_cache,
    taxonomy_entry,
)
from tianguis.domain.models import Category

pytestmark = pytest.mark.unit


class FakeRedis:
    """Doble mínimo de ``redis.asyncio.Redis``: get/set/delete con TTL."""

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


class FakeSession:
    """Sesión que devuelve las categorías fijas al ejecutar el select."""

    def __init__(self, categories: list[Category]) -> None:
        self._categories = categories

    async def execute(self, *_args: Any, **_kwargs: Any) -> Any:
        session = self

        class _Result:
            def scalars(self) -> Any:
                class _Scalars:
                    def all(self) -> list[Category]:
                        return list(session._categories)

                return _Scalars()

        return _Result()


class FakeSessionMaker:
    """Sessionmaker que entrega siempre la misma sesión y cuenta usos."""

    def __init__(self, session: FakeSession) -> None:
        self.session = session
        self.calls = 0

    def __call__(self) -> Any:
        self.calls += 1
        session = self.session

        class _Ctx:
            async def __aenter__(self) -> FakeSession:
                return session

            async def __aexit__(self, *_exc: Any) -> None:
                return None

        return _Ctx()


def _category(
    code: str,
    parent: str | None = None,
    *,
    synonyms: list[str] | None = None,
    excludes: list[str] | None = None,
    attr_schema: dict[str, Any] | None = None,
) -> Category:
    return Category(
        code=code,
        parent_code=parent,
        name=f"name {code}",
        description=f"description {code}",
        synonyms=synonyms if synonyms is not None else [],
        excludes=excludes if excludes is not None else [],
        attr_schema=attr_schema,
    )


# --- taxonomy_entry -------------------------------------------------------------


def test_taxonomy_entry__root_is_compact() -> None:
    """Raíz sin parent ni attr_schema: solo code/name/description."""
    entry = taxonomy_entry(_category("CMP"))

    assert entry == {
        "code": "CMP",
        "name": "name CMP",
        "description": "description CMP",
    }


def test_taxonomy_entry__subcategory_includes_parent_and_schema() -> None:
    schema = {"type": "object", "properties": {"ram": {"type": "number"}}}
    entry = taxonomy_entry(_category("CMP:LAP", "CMP", attr_schema=schema))

    assert entry == {
        "code": "CMP:LAP",
        "parent_code": "CMP",
        "name": "name CMP:LAP",
        "description": "description CMP:LAP",
        "attr_schema": schema,
    }


def test_taxonomy_entry__includes_non_empty_synonyms_and_excludes() -> None:
    entry = taxonomy_entry(_category("CMP:LAP", "CMP", synonyms=["laptop"], excludes=["tablet"]))

    assert entry["synonyms"] == ["laptop"]
    assert entry["excludes"] == ["tablet"]


def test_taxonomy_entry__omits_empty_lists_and_none_schema() -> None:
    entry = taxonomy_entry(_category("CMP:LAP", "CMP"))

    assert "synonyms" not in entry
    assert "excludes" not in entry
    assert "attr_schema" not in entry


# --- invalidate_taxonomy_cache --------------------------------------------------


async def test_invalidate_taxonomy_cache__returns_one_when_key_exists() -> None:
    redis = FakeRedis()
    redis.store[CACHE_KEY] = "[]"

    assert await invalidate_taxonomy_cache(redis) == 1  # type: ignore[arg-type]
    assert CACHE_KEY not in redis.store


async def test_invalidate_taxonomy_cache__returns_zero_when_key_missing() -> None:
    redis = FakeRedis()

    assert await invalidate_taxonomy_cache(redis) == 0  # type: ignore[arg-type]


# --- TaxonomyCache --------------------------------------------------------------


def _cache_with(
    categories: list[Category], redis: FakeRedis | None = None
) -> tuple[TaxonomyCache, FakeSessionMaker]:
    session = FakeSession(categories)
    maker = FakeSessionMaker(session)
    cache = TaxonomyCache(redis or FakeRedis(), maker, ttl_seconds=300)  # type: ignore[arg-type]
    return cache, maker


async def test_taxonomy_cache__list_all__misses_then_hits_postgres_once() -> None:
    categories = [_category("CMP"), _category("CMP:LAP", "CMP")]
    cache, maker = _cache_with(categories)
    redis = cache._redis

    first = await cache.list_all()
    second = await cache.list_all()

    assert [entry["code"] for entry in first] == ["CMP", "CMP:LAP"]
    assert second == first
    assert maker.calls == 1  # la segunda lectura sale de Redis
    assert redis.set_calls == 1
    assert redis.ttls[CACHE_KEY] == 300


async def test_taxonomy_cache__list_all__reads_from_redis_without_postgres() -> None:
    redis = FakeRedis()
    redis.store[CACHE_KEY] = '[{"code":"CMP","name":"n","description":"d"}]'
    cache, maker = _cache_with([_category("CMP")], redis=redis)

    entries = await cache.list_all()

    assert entries == [{"code": "CMP", "name": "n", "description": "d"}]
    assert maker.calls == 0
    assert redis.set_calls == 0


async def test_taxonomy_cache__list_children__filters_by_parent() -> None:
    categories = [
        _category("CMP"),
        _category("CMP:LAP", "CMP"),
        _category("CMP:CEL", "CMP"),
        _category("Vehiculos", None),
    ]
    cache, _maker = _cache_with(categories)

    children = await cache.list_children("CMP")

    assert [entry["code"] for entry in children] == ["CMP:LAP", "CMP:CEL"]


async def test_taxonomy_cache__list_children__unknown_parent_is_empty() -> None:
    cache, _maker = _cache_with([_category("CMP")])

    assert await cache.list_children("NOPE") == []


async def test_taxonomy_cache__rejects_invalid_ttl() -> None:
    with pytest.raises(ValueError):
        TaxonomyCache(FakeRedis(), FakeSessionMaker(FakeSession([])), ttl_seconds=0)  # type: ignore[arg-type]


async def test_taxonomy_cache__refill_after_invalidation() -> None:
    categories = [_category("CMP")]
    cache, maker = _cache_with(categories)
    redis = cache._redis

    await cache.list_all()
    assert await invalidate_taxonomy_cache(redis) == 1
    assert maker.calls == 1

    await cache.list_all()  # fallo de caché → vuelve a Postgres
    assert maker.calls == 2
    assert redis.set_calls == 2
