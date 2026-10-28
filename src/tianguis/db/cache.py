"""Caché Redis de la taxonomía con read-through desde Postgres (plan D7).

La caché guarda la taxonomía completa (categorías y subcategorías, entradas
compactas) como un documento JSON en una sola llave con TTL. ``list_all`` y
``list_children`` leen de Redis primero; en un fallo de caché consultan
Postgres y rellenan Redis. ``make seed`` invalida la llave tras sembrar
(ver :mod:`tianguis.db.seed`).
"""

from __future__ import annotations

import json
from typing import Any, Final

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tianguis.domain.models import Category

#: Llave del documento JSON de taxonomía en Redis.
CACHE_KEY: Final[str] = "tianguis:taxonomy:v1"


def taxonomy_entry(category: Category) -> dict[str, Any]:
    """Entrada compacta de un nodo de taxonomía para la caché.

    Omite ``parent_code`` en raíces, ``synonyms``/``excludes`` vacíos y
    ``attr_schema`` nulo: las respuestas no llevan campos vacíos (plan D6).
    """
    entry: dict[str, Any] = {
        "code": category.code,
        "name": category.name,
        "description": category.description,
    }
    if category.parent_code is not None:
        entry["parent_code"] = category.parent_code
    if category.synonyms:
        entry["synonyms"] = list(category.synonyms)
    if category.excludes:
        entry["excludes"] = list(category.excludes)
    if category.attr_schema is not None:
        entry["attr_schema"] = category.attr_schema
    return entry


async def invalidate_taxonomy_cache(redis: Redis) -> int:
    """Borra la llave de la caché; devuelve 1 si existía y 0 si no."""
    return int(await redis.delete(CACHE_KEY))


class TaxonomyCache:
    """Caché read-through de la taxonomía: Redis primero, Postgres después."""

    def __init__(
        self,
        redis: Redis,
        sessionmaker: async_sessionmaker[AsyncSession],
        *,
        ttl_seconds: int,
    ) -> None:
        if ttl_seconds < 1:
            raise ValueError(f"ttl_seconds debe ser >= 1: {ttl_seconds}")
        self._redis = redis
        self._sessionmaker = sessionmaker
        self._ttl_seconds = ttl_seconds

    async def list_all(self) -> list[dict[str, Any]]:
        """Todas las entradas (raíces y subcategorías) ordenadas por código."""
        return [dict(entry) for entry in await self._load()]

    async def list_children(self, parent: str) -> list[dict[str, Any]]:
        """Solo las subcategorías hijas de ``parent`` (vacío si no existe)."""
        return [entry for entry in await self._load() if entry.get("parent_code") == parent]

    async def _load(self) -> list[dict[str, Any]]:
        """Documento completo: Redis primero; en fallo, Postgres + relleno con TTL."""
        raw = await self._redis.get(CACHE_KEY)
        if raw is not None:
            return list(json.loads(raw))
        async with self._sessionmaker() as session:
            rows = await _load_categories(session)
        entries = [taxonomy_entry(row) for row in rows]
        await self._redis.set(
            CACHE_KEY,
            json.dumps(entries, separators=(",", ":")),
            ex=self._ttl_seconds,
        )
        return entries


async def _load_categories(session: AsyncSession) -> list[Category]:
    """Todas las filas de ``categories`` ordenadas por código."""
    result = await session.execute(select(Category).order_by(Category.code.asc()))
    return list(result.scalars().all())
