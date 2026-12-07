"""Seed idempotente de la taxonomía inicial en Postgres.

Uso normal (desarrollo, tras ``make migrate``)::

    make seed
    # equivalente a: python -m tianguis.db.seed

El comando lee ``seeds/taxonomy.yaml``, valida las claves y los ``attr_schema``
con :func:`tianguis.domain.taxonomy.load_taxonomy` y hace *upsert* por código en
la tabla ``categories``. Correrlo dos veces deja exactamente el mismo contenido:
la segunda corrida reporta ``inserted=0 updated=0`` y el número de filas sin
cambios.

Las filas se insertan en el orden que devuelve ``Taxonomy.rows()`` (cada
categoría antes que sus subcategorías) para respetar la llave foránea
``categories.parent_code``.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from redis import asyncio as redis_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from tianguis.config import get_settings
from tianguis.db.cache import invalidate_taxonomy_cache
from tianguis.db.session import build_engine, build_sessionmaker
from tianguis.domain.models import Category
from tianguis.domain.taxonomy import (
    DEFAULT_TAXONOMY_PATH,
    InvalidTaxonomyKey,
    Taxonomy,
    TaxonomyError,
    TaxonomyRow,
    load_taxonomy,
)

#: Campos de ``categories`` que el seed mantiene sincronizados con el YAML.
SYNCED_FIELDS = ("parent_code", "name", "description", "synonyms", "excludes", "attr_schema")


@dataclass(frozen=True, slots=True)
class SeedResult:
    """Conteo de las filas afectadas por una corrida del seed."""

    inserted: int
    updated: int
    unchanged: int

    @property
    def total(self) -> int:
        """Total de filas de la taxonomía procesadas."""
        return self.inserted + self.updated + self.unchanged


@dataclass(frozen=True, slots=True)
class SeedChanges:
    """Cambios necesarios para llevar la base al estado del YAML."""

    inserts: list[TaxonomyRow]
    updates: list[TaxonomyRow]
    unchanged: list[str]


def _matches(category: Category, row: TaxonomyRow) -> bool:
    """Indica si la fila persistida ya coincide con la fila del seed."""
    return (
        category.parent_code == row.parent_code
        and category.name == row.name
        and category.description == row.description
        and list(category.synonyms) == list(row.synonyms)
        and list(category.excludes) == list(row.excludes)
        and category.attr_schema == row.attr_schema
    )


def _diff(rows: Sequence[TaxonomyRow], existing: Mapping[str, Category]) -> SeedChanges:
    """Calcula inserciones, actualizaciones y filas sin cambios (sin tocar la DB)."""
    inserts: list[TaxonomyRow] = []
    updates: list[TaxonomyRow] = []
    unchanged: list[str] = []
    for row in rows:
        current = existing.get(row.code)
        if current is None:
            inserts.append(row)
        elif _matches(current, row):
            unchanged.append(row.code)
        else:
            updates.append(row)
    return SeedChanges(inserts=inserts, updates=updates, unchanged=unchanged)


def _new_category(row: TaxonomyRow) -> Category:
    """Construye una fila nueva de ``categories`` a partir del seed."""
    return Category(
        code=row.code,
        parent_code=row.parent_code,
        name=row.name,
        description=row.description,
        synonyms=list(row.synonyms),
        excludes=list(row.excludes),
        attr_schema=row.attr_schema,
    )


def _apply_row(category: Category, row: TaxonomyRow) -> None:
    """Actualiza una fila existente con el contenido del seed."""
    category.parent_code = row.parent_code
    category.name = row.name
    category.description = row.description
    category.synonyms = list(row.synonyms)
    category.excludes = list(row.excludes)
    category.attr_schema = row.attr_schema


async def seed_taxonomy(session: AsyncSession, taxonomy: Taxonomy) -> SeedResult:
    """Sincroniza ``categories`` con ``taxonomy`` (upsert idempotente por código).

    No hace ``commit``: el llamador controla la transacción (el CLI hace commit
    al terminar, los tests usan una transacción con rollback).
    """
    # Bases sembradas antes del fix P2a guardaban las raíces como JSON 'null';
    # se normaliza a SQL NULL antes del diff para que una re-siembra repare las
    # filas legacy y las marque como ``unchanged`` (ambas lecturas son ``None``).
    await session.execute(
        text("UPDATE categories SET attr_schema = NULL WHERE attr_schema = 'null'::jsonb")
    )
    rows = taxonomy.rows()
    codes = [row.code for row in rows]
    result = await session.execute(select(Category).where(Category.code.in_(codes)))
    existing = {category.code: category for category in result.scalars()}

    changes = _diff(rows, existing)
    for row in changes.inserts:
        session.add(_new_category(row))
    for row in changes.updates:
        _apply_row(existing[row.code], row)
    await session.flush()

    return SeedResult(
        inserted=len(changes.inserts),
        updated=len(changes.updates),
        unchanged=len(changes.unchanged),
    )


async def _seed_from_dsn(dsn: str, path: Path) -> SeedResult:
    """Carga el YAML, abre una sesión contra ``dsn`` y aplica el seed con commit."""
    taxonomy = load_taxonomy(path)
    engine = build_engine(dsn)
    try:
        sessionmaker = build_sessionmaker(engine)
        async with sessionmaker() as session:
            result = await seed_taxonomy(session, taxonomy)
            await session.commit()
        return result
    finally:
        await engine.dispose()


async def _invalidate_cache(redis_url: str) -> int:
    """Borra la caché de taxonomía en Redis; 1 si la llave existía, 0 si no."""
    client = redis_asyncio.Redis.from_url(redis_url, decode_responses=True)
    try:
        return await invalidate_taxonomy_cache(client)
    finally:
        await client.aclose()


def _build_parser() -> argparse.ArgumentParser:
    """Argumentos del comando de seed."""
    parser = argparse.ArgumentParser(
        prog="python -m tianguis.db.seed",
        description="Carga idempotente de seeds/taxonomy.yaml en la tabla categories.",
    )
    parser.add_argument(
        "--dsn",
        default=None,
        help="DSN de SQLAlchemy async (por defecto TIANGUIS_DATABASE_URL).",
    )
    parser.add_argument(
        "--file",
        default=None,
        help=f"Archivo de taxonomía (por defecto {DEFAULT_TAXONOMY_PATH}).",
    )
    parser.add_argument(
        "--redis-url",
        default=None,
        help=(
            "URL de Redis para invalidar la caché de taxonomía tras sembrar "
            "(por defecto TIANGUIS_REDIS_URL)."
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada del CLI ``python -m tianguis.db.seed``."""
    args = _build_parser().parse_args(argv)
    dsn: str = args.dsn or get_settings().database_url.get_secret_value()
    path = Path(args.file) if args.file else DEFAULT_TAXONOMY_PATH
    redis_url: str = args.redis_url or get_settings().redis_url.get_secret_value()
    try:
        result = asyncio.run(_seed_from_dsn(dsn, path))
    except (TaxonomyError, InvalidTaxonomyKey) as exc:
        print(f"taxonomy seed: error={exc}", file=sys.stderr)
        return 1
    print(
        f"taxonomy seed: inserted={result.inserted} "
        f"updated={result.updated} unchanged={result.unchanged}"
    )
    # Invalidar la caché de taxonomía (plan D7): best-effort. El seed a la base
    # ya tuvo éxito; si Redis no responde, el TTL acota la desactualización y
    # se reporta el problema en stderr sin traceback.
    try:
        deleted = asyncio.run(_invalidate_cache(redis_url))
    except Exception as exc:  # reporte corto, sin traceback
        print(f"taxonomy cache: no invalidada ({type(exc).__name__})", file=sys.stderr)
        return 0
    print(f"taxonomy cache: deleted_keys={deleted}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
