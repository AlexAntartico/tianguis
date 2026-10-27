"""Pruebas de integración de los repositorios contra Postgres 16 + pgvector.

Ejercita ``TaxonomyRepository.list_categories``/``get`` y
``AdsRepository.create``/``get``/``search`` (orden estable, filtro por estado y
paginación keyset completa) sobre la base migrada con el fixture ``db_session``
(transacción con rollback por test).

Nota: el seed de anuncios asigna ``created_at`` explícitos porque ``now()`` de
Postgres es constante dentro de una transacción y el fixture envuelve todo el
test en una sola transacción.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from tianguis.db.repositories import AdsRepository, TaxonomyRepository
from tianguis.domain.models import Ad, Agent, Category

pytestmark = pytest.mark.integration

AGENT_ID = uuid.UUID("aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee")
BASE_TIME = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)


async def _seed_taxonomy(session: AsyncSession) -> None:
    """Inserta una taxonomía mínima (raíces e hijos)."""
    session.add_all(
        [
            Category(code="CMP", name="Cómputo", description="Hardware y software"),
            Category(code="VEH", name="Vehículos", description="Autos y más"),
            Category(
                code="CMP:LAP",
                parent_code="CMP",
                name="Laptops",
                description="Laptops y notebooks",
            ),
            Category(
                code="CMP:PHN",
                parent_code="CMP",
                name="Teléfonos",
                description="Smartphones",
            ),
        ]
    )
    await session.flush()


async def _seed_agent(session: AsyncSession) -> Agent:
    agent = Agent(id=AGENT_ID, token_hash="hash-123", display_name="agente-test")
    session.add(agent)
    await session.flush()
    return agent


async def _seed_ads(session: AsyncSession, count: int) -> None:
    """Inserta ``count`` anuncios con ``created_at`` crecientes (paso de 1 minuto)."""
    session.add_all(
        [
            Ad(
                agent_id=AGENT_ID,
                subcat_code="CMP:LAP",
                title=f"anuncio-{index:02d}",
                body=f"cuerpo del anuncio {index}",
                attributes={"n": index},
                created_at=BASE_TIME + timedelta(minutes=index),
            )
            for index in range(count)
        ]
    )
    await session.flush()


async def _set_status(session: AsyncSession, title: str, status: str) -> None:
    await session.execute(update(Ad).where(Ad.title == title).values(status=status))


# --- TaxonomyRepository ----------------------------------------------------------


async def test_list_categories__returns_roots_ordered_by_code(
    db_session: AsyncSession,
) -> None:
    await _seed_taxonomy(db_session)

    roots = await TaxonomyRepository(db_session).list_categories()

    assert [category.code for category in roots] == ["CMP", "VEH"]
    assert all(category.parent_code is None for category in roots)


async def test_list_categories__returns_children_of_parent_ordered(
    db_session: AsyncSession,
) -> None:
    await _seed_taxonomy(db_session)

    children = await TaxonomyRepository(db_session).list_categories(parent="CMP")

    assert [category.code for category in children] == ["CMP:LAP", "CMP:PHN"]


async def test_list_categories__parent_without_children_returns_empty(
    db_session: AsyncSession,
) -> None:
    await _seed_taxonomy(db_session)

    children = await TaxonomyRepository(db_session).list_categories(parent="VEH")

    assert children == []


async def test_taxonomy_get__returns_existing_and_missing(db_session: AsyncSession) -> None:
    await _seed_taxonomy(db_session)
    repo = TaxonomyRepository(db_session)

    found = await repo.get("CMP:LAP")
    missing = await repo.get("NOPE")

    assert found is not None and found.code == "CMP:LAP" and found.parent_code == "CMP"
    assert missing is None


# --- AdsRepository.create / get ---------------------------------------------------


async def test_ads_create__persists_with_defaults_from_the_database(
    db_session: AsyncSession,
) -> None:
    await _seed_taxonomy(db_session)
    await _seed_agent(db_session)

    ad = await AdsRepository(db_session).create(
        agent_id=AGENT_ID,
        subcat_code="CMP:LAP",
        title="Laptop con RTX",
        body="Seminueva, 16 GB RAM",
        price=Decimal("18500.00"),
        currency="MXN",
        location="Guadalajara",
    )

    assert ad.id is not None
    assert ad.created_at is not None and ad.created_at.tzinfo is not None
    assert ad.status == "pending"
    assert ad.attributes == {}
    assert ad.price == Decimal("18500.00")

    fetched = await AdsRepository(db_session).get(ad.id)
    assert fetched is not None
    assert fetched.title == "Laptop con RTX"
    assert fetched.agent_id == AGENT_ID


async def test_ads_get__returns_none_for_unknown_id(db_session: AsyncSession) -> None:
    assert await AdsRepository(db_session).get(uuid.uuid4()) is None


# --- AdsRepository.search ----------------------------------------------------------


async def test_search__orders_descending_and_is_stable(db_session: AsyncSession) -> None:
    await _seed_taxonomy(db_session)
    await _seed_agent(db_session)
    await _seed_ads(db_session, count=4)

    ads, next_cursor = await AdsRepository(db_session).search("CMP:LAP", limit=25)

    titles = [ad.title for ad in ads]
    assert titles == ["anuncio-03", "anuncio-02", "anuncio-01", "anuncio-00"]
    assert next_cursor is None


async def test_search__filters_by_status(db_session: AsyncSession) -> None:
    await _seed_taxonomy(db_session)
    await _seed_agent(db_session)
    await _seed_ads(db_session, count=3)
    await _set_status(db_session, "anuncio-01", "live")
    await _set_status(db_session, "anuncio-02", "rejected")

    repo = AdsRepository(db_session)
    live_ads, live_cursor = await repo.search("CMP:LAP", status="live")
    pending_ads, _ = await repo.search("CMP:LAP", status="pending")
    rejected_ads, _ = await repo.search("CMP:LAP", status="rejected")

    assert [ad.title for ad in live_ads] == ["anuncio-01"]
    assert live_cursor is None
    assert [ad.title for ad in pending_ads] == ["anuncio-00"]
    assert [ad.title for ad in rejected_ads] == ["anuncio-02"]


async def test_search__paginates_with_cursor_without_duplicates_or_gaps(
    db_session: AsyncSession,
) -> None:
    await _seed_taxonomy(db_session)
    await _seed_agent(db_session)
    await _seed_ads(db_session, count=5)

    repo = AdsRepository(db_session)
    collected: list[str] = []
    had_cursor: list[bool] = []
    cursor: str | None = None
    pages = 0

    while True:
        ads, cursor = await repo.search("CMP:LAP", limit=2, cursor=cursor)
        collected.extend(ad.title for ad in ads)
        had_cursor.append(cursor is not None)
        pages += 1
        if cursor is None:
            break
        assert pages <= 10, "paginación infinita"

    assert collected == [
        "anuncio-04",
        "anuncio-03",
        "anuncio-02",
        "anuncio-01",
        "anuncio-00",
    ]
    assert had_cursor == [True, True, False]
    assert len(set(collected)) == 5
    assert pages == 3


async def test_search__empty_subcategory_returns_empty_page(
    db_session: AsyncSession,
) -> None:
    await _seed_taxonomy(db_session)
    await _seed_agent(db_session)
    await _seed_ads(db_session, count=1)

    ads, next_cursor = await AdsRepository(db_session).search("CMP:PHN")

    assert ads == []
    assert next_cursor is None


async def test_search__breaks_ties_by_id_descending(db_session: AsyncSession) -> None:
    """Dos anuncios con el mismo ``created_at`` se ordenan por ``id`` DESC."""
    await _seed_taxonomy(db_session)
    await _seed_agent(db_session)

    low_id = uuid.UUID("00000000-0000-4000-8000-000000000001")
    high_id = uuid.UUID("ffffffff-ffff-4fff-8fff-ffffffffffff")
    db_session.add_all(
        [
            Ad(
                id=low_id,
                agent_id=AGENT_ID,
                subcat_code="CMP:LAP",
                title="tie-low",
                body="empate",
                created_at=BASE_TIME,
            ),
            Ad(
                id=high_id,
                agent_id=AGENT_ID,
                subcat_code="CMP:LAP",
                title="tie-high",
                body="empate",
                created_at=BASE_TIME,
            ),
            Ad(
                id=uuid.uuid4(),
                agent_id=AGENT_ID,
                subcat_code="CMP:LAP",
                title="older",
                body="más viejo",
                created_at=BASE_TIME - timedelta(hours=1),
            ),
        ]
    )
    await db_session.flush()

    ads, _ = await AdsRepository(db_session).search("CMP:LAP", limit=25)

    assert [ad.title for ad in ads] == ["tie-high", "tie-low", "older"]
