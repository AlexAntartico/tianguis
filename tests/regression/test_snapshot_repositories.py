"""Snapshots dorados de ``TaxonomyRepository`` y ``AdsRepository`` (Fase 1, T5).

Snapshots NUEVOS de la Fase 1: se crean junto con los repositorios y congelan
la salida observable (orden y campos serializados) sobre un dataset fijo con
UUIDs y ``created_at`` literales, contra Postgres real. El Lead justifica su
creación en el reporte de la fase; solo se actualizan con justificación
escrita (política §7).

Los fixtures de DB se importan de ``tests/integration/conftest.py`` porque son
infraestructura compartida de la suite.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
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
from tianguis.db.repositories import AdsRepository, AgentsRepository, TaxonomyRepository
from tianguis.domain.models import Ad, Agent, Category

pytestmark = pytest.mark.regression

AGENT_ID = uuid.UUID("2f0b7a1e-6c3d-4e5f-8a9b-0c1d2e3f4a5b")

ADS: tuple[dict[str, Any], ...] = (
    {
        "id": "11111111-1111-4111-8111-111111111111",
        "title": "Laptop ThinkPad X1",
        "status": "live",
        "attributes": {"ram_gb": 16, "ssd_gb": 512},
        "price": Decimal("18500.00"),
        "currency": "MXN",
        "created_at": "2026-01-05T12:00:00+00:00",
    },
    {
        "id": "22222222-2222-4222-8222-222222222222",
        "title": "Laptop MacBook Air M2",
        "status": "live",
        "attributes": {"ram_gb": 8},
        "price": Decimal("22000.00"),
        "currency": "MXN",
        "created_at": "2026-01-05T10:30:00+00:00",
    },
    {
        "id": "33333333-3333-4333-8333-333333333333",
        "title": "Laptop gamer refacciones",
        "status": "pending",
        "attributes": {},
        "price": None,
        "currency": None,
        "created_at": "2026-01-04T18:45:00+00:00",
    },
    {
        "id": "44444444-4444-4444-8444-444444444444",
        "title": "Laptop Dell Latitude (empate A)",
        "status": "live",
        "attributes": {"ram_gb": 16},
        "price": Decimal("9500.00"),
        "currency": "MXN",
        "created_at": "2026-01-03T09:00:00+00:00",
    },
    {
        "id": "55555555-5555-4555-8555-555555555555",
        "title": "Laptop HP EliteBook (empate B)",
        "status": "rejected",
        "attributes": {},
        "price": None,
        "currency": None,
        "created_at": "2026-01-03T09:00:00+00:00",
    },
)

PHONE_AD: dict[str, Any] = {
    "id": "66666666-6666-4666-8666-666666666666",
    "title": "Teléfono Pixel 8",
    "status": "live",
    "attributes": {"storage_gb": 128},
    "price": Decimal("7500.00"),
    "currency": "MXN",
    "created_at": "2026-01-02T08:00:00+00:00",
}


def _ad_orm(spec: dict[str, Any], subcat_code: str) -> Ad:
    return Ad(
        id=uuid.UUID(spec["id"]),
        agent_id=AGENT_ID,
        subcat_code=subcat_code,
        title=spec["title"],
        body="cuerpo del anuncio",
        attributes=spec["attributes"],
        price=spec["price"],
        currency=spec["currency"],
        status=spec["status"],
        created_at=datetime.fromisoformat(spec["created_at"]),
    )


async def _seed(session: AsyncSession) -> None:
    """Dataset fijo: taxonomía, un agente y los anuncios literales.

    Se hace ``flush`` entre niveles de la jerarquía: con SQLAlchemy 2.1 el
    flush de mappers sin ``relationship()`` no garantiza ordenar INSERTs por
    dependencia FK entre tablas (empíricamente inserta hijos primero), y
    Postgres sí exige la FK.
    """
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

    session.add(Agent(id=AGENT_ID, token_hash="hash-regresion", display_name="agente-regresion"))
    await session.flush()

    session.add_all([_ad_orm(spec, "CMP:LAP") for spec in ADS])
    session.add(_ad_orm(PHONE_AD, "CMP:PHN"))
    await session.flush()


def _serialize_ad(ad: Ad) -> dict[str, Any]:
    """Serialización estable de un anuncio (orden fijo de claves por canonical_json)."""
    return {
        "id": str(ad.id),
        "subcat_code": ad.subcat_code,
        "title": ad.title,
        "status": ad.status,
        "attributes": ad.attributes,
        "price": str(ad.price) if ad.price is not None else None,
        "currency": ad.currency,
        "created_at": ad.created_at.isoformat() if ad.created_at is not None else None,
    }


async def test_list_categories__roots_and_children_golden_snapshot(
    db_session: AsyncSession,  # noqa: F811 (fixture importado)
    snapshot: SnapshotAssertion,
) -> None:
    """Snapshot de ``list_categories`` (raíces y hijos de CMP) con el dataset fijo."""
    await _seed(db_session)

    repository = TaxonomyRepository(db_session)
    roots = await repository.list_categories()
    children = await repository.list_categories(parent="CMP")

    observable = {
        "roots": [{"code": c.code, "name": c.name, "parent_code": c.parent_code} for c in roots],
        "children_cmp": [
            {"code": c.code, "name": c.name, "parent_code": c.parent_code} for c in children
        ],
    }

    assert canonical_json(observable) == snapshot


async def test_search__golden_snapshot_ordered_results(
    db_session: AsyncSession,  # noqa: F811 (fixture importado)
    snapshot: SnapshotAssertion,
) -> None:
    """Snapshot de ``search`` sin filtros: orden descendente con desempate por id."""
    await _seed(db_session)

    ads, next_cursor = await AdsRepository(db_session).search("CMP:LAP", limit=25)

    observable = {
        "ads": [_serialize_ad(ad) for ad in ads],
        "next_cursor": next_cursor,
    }

    assert canonical_json(observable) == snapshot


async def test_search__golden_snapshot_status_filter_and_full_pagination(
    db_session: AsyncSession,  # noqa: F811 (fixture importado)
    snapshot: SnapshotAssertion,
) -> None:
    """Snapshot de ``search`` con ``status='live'`` y paginación completa (limit=2)."""
    await _seed(db_session)

    repository = AdsRepository(db_session)
    pages: list[dict[str, Any]] = []
    cursor: str | None = None
    while True:
        ads, cursor = await repository.search("CMP:LAP", status="live", limit=2, cursor=cursor)
        pages.append(
            {"ids": [str(ad.id) for ad in ads], "next_cursor": cursor},
        )
        if cursor is None:
            break

    observable = {"pages": pages, "total_live": sum(len(page["ids"]) for page in pages)}

    assert canonical_json(observable) == snapshot


def _serialize_created_ad(ad: Ad) -> dict[str, Any]:
    """Serializa un anuncio creado por ``create`` con campos generados normalizados."""
    return {
        "id": "<uuid-generado>",
        "subcat_code": ad.subcat_code,
        "title": ad.title,
        "body": ad.body,
        "status": ad.status,
        "attributes": ad.attributes,
        "price": str(ad.price) if ad.price is not None else None,
        "currency": ad.currency,
        "location": ad.location,
        "created_at": "<timestamp-generado>",
    }


async def test_create__golden_snapshot_created_ads(
    db_session: AsyncSession,  # noqa: F811 (fixture importado)
    snapshot: SnapshotAssertion,
) -> None:
    """Snapshot de ``AdsRepository.create``: campos provistos y defaults de la DB."""
    await _seed(db_session)
    repository = AdsRepository(db_session)

    full = await repository.create(
        agent_id=AGENT_ID,
        subcat_code="CMP:LAP",
        title="Laptop nueva",
        body="cuerpo nuevo",
        attributes={"ram_gb": 32},
        price=Decimal("1234.50"),
        currency="USD",
        location="CDMX",
    )
    with_defaults = await repository.create(
        agent_id=AGENT_ID,
        subcat_code="CMP:LAP",
        title="Laptop sin extras",
        body="cuerpo por defecto",
    )

    # Los campos generados son válidos aunque su valor exacto no sea estable.
    assert isinstance(full.id, uuid.UUID)
    assert full.created_at is not None
    assert full.created_at.tzinfo is not None
    assert with_defaults.id != full.id

    observable = {
        "full": _serialize_created_ad(full),
        "with_defaults": _serialize_created_ad(with_defaults),
    }

    assert canonical_json(observable) == snapshot


async def test_get__golden_snapshot_found_and_missing(
    db_session: AsyncSession,  # noqa: F811 (fixture importado)
    snapshot: SnapshotAssertion,
) -> None:
    """Snapshot de ``get`` (entidad y ``None``) en ambos repositorios."""
    await _seed(db_session)
    taxonomy = TaxonomyRepository(db_session)
    ads = AdsRepository(db_session)

    found_category = await taxonomy.get("CMP")
    found_ad = await ads.get(uuid.UUID(ADS[0]["id"]))

    assert found_category is not None
    assert found_ad is not None
    observable = {
        "taxonomy_found": {
            "code": found_category.code,
            "name": found_category.name,
            "parent_code": found_category.parent_code,
        },
        "taxonomy_missing": await taxonomy.get("ZZZ"),
        "ad_found": _serialize_ad(found_ad),
        "ad_missing": await ads.get(uuid.UUID("99999999-9999-4999-8999-999999999999")),
    }

    assert canonical_json(observable) == snapshot


# --- AgentsRepository (F2-05): dorados con sesión fake determinista ---------------


class _AgentResult:
    """Resultado fake de ``execute`` para ``get_by_token_hash`` (``scalars().first()``)."""

    def __init__(self, agent: Agent | None) -> None:
        self._agent = agent

    def scalars(self) -> _AgentResult:
        return self

    def first(self) -> Agent | None:
        return self._agent


class _AgentLookupSession:
    """Sesión fake determinista: resuelve ``Agent`` por el ``token_hash`` del SELECT real.

    Extrae el valor del bind ``token_hash`` de la cláusula WHERE que construye
    ``AgentsRepository.get_by_token_hash`` (sentencia SQLALchemy REAL).
    """

    def __init__(self, agents_by_hash: dict[str, Agent]) -> None:
        self._agents = agents_by_hash
        self.executed: list[Any] = []

    async def execute(self, stmt: Any) -> _AgentResult:
        self.executed.append(stmt)
        return _AgentResult(self._agents.get(stmt.whereclause.right.value))


class _AgentCreateSession:
    """Sesión fake determinista para ``create``: asigna defaults de DB en ``refresh``."""

    def __init__(self) -> None:
        self.added: list[Any] = []
        self.flush_calls = 0
        self.refreshed: list[Any] = []

    def add(self, instance: Any) -> None:
        self.added.append(instance)

    async def flush(self) -> None:
        self.flush_calls += 1

    async def refresh(self, instance: Any) -> None:
        self.refreshed.append(instance)
        instance.id = uuid.UUID("33333333-3333-4333-8333-333333333333")
        instance.created_at = datetime(2026, 1, 6, 9, 0, tzinfo=UTC)
        instance.status = "active"


#: Hash sintético FIJO del dorado (nunca el hash de un token real).
GOLDEN_AGENT_HASH = "d" * 64

#: Agente fijo que devuelve la sesión fake del dorado de ``get_by_token_hash``.
GOLDEN_AGENT = Agent(
    id=uuid.UUID("22222222-2222-4222-8222-222222222222"),
    token_hash=GOLDEN_AGENT_HASH,
    display_name="agente-regresion",
    status="active",
    created_at=datetime(2026, 1, 6, 8, 0, tzinfo=UTC),
)


def _agent_observable(agent: Agent | None) -> dict[str, Any] | None:
    """Serializa un ``Agent`` con uuid/created_at normalizados (si no es ``None``)."""
    if agent is None:
        return None
    return {
        "id": "<uuid>" if isinstance(agent.id, uuid.UUID) else repr(agent.id),
        "display_name": agent.display_name,
        "token_hash": agent.token_hash,
        "status": agent.status,
        "created_at": "<iso>" if agent.created_at is not None else None,
    }


def test_agentsrepository_init__observable_golden(snapshot: SnapshotAssertion) -> None:
    """Cubre ``AgentsRepository.__init__``: conserva la sesión recibida (dorados)."""
    session = _AgentLookupSession({})
    repository = AgentsRepository(session)  # type: ignore[arg-type]

    observable = {
        "repository": type(repository).__name__,
        "session_kept": repository._session is session,
    }
    assert observable["session_kept"] is True
    assert canonical_json(observable) == snapshot


async def test_agentsrepository_get_by_token_hash__observable_golden(
    snapshot: SnapshotAssertion,
) -> None:
    """Cubre ``AgentsRepository.get_by_token_hash``: resuelve la fila o ``None``.

    La sesión fake (dependencia) resuelve por hash con el SELECT real; se congela
    el agente encontrado (uuid→``<uuid>``, created_at→``<iso>``) y ``None`` para
    un hash inexistente.
    """
    session = _AgentLookupSession({GOLDEN_AGENT_HASH: GOLDEN_AGENT})
    repository = AgentsRepository(session)  # type: ignore[arg-type]

    found = await repository.get_by_token_hash(GOLDEN_AGENT_HASH)
    missing = await repository.get_by_token_hash("f" * 64)

    assert found is GOLDEN_AGENT
    observable = {
        "found": _agent_observable(found),
        "missing": _agent_observable(missing),
        "queries": len(session.executed),
    }
    assert canonical_json(observable) == snapshot


async def test_agentsrepository_create__observable_golden(
    snapshot: SnapshotAssertion,
) -> None:
    """Cubre ``AgentsRepository.create``: congela la fila añadida (sin token crudo).

    La sesión fake (dependencia) asigna los defaults de DB en el ``refresh``; el
    dorado congela ``display_name``, el ``token_hash`` sintético FIJO inyectado,
    ``status`` y los efectos de sesión (add/flush/refresh), con uuid/created_at
    normalizados. La fila nunca lleva token crudo (``Agent`` no tiene campo).
    """
    session = _AgentCreateSession()

    agent = await AgentsRepository(session).create(  # type: ignore[arg-type]
        display_name="agente-regresion", token_hash=GOLDEN_AGENT_HASH
    )

    assert not hasattr(agent, "token")  # nunca un token crudo
    observable = {
        "row": _agent_observable(agent),
        "session": {
            "added": len(session.added),
            "flush_calls": session.flush_calls,
            "refreshed": len(session.refreshed),
        },
    }
    assert observable["row"] is not None
    assert observable["row"]["token_hash"] == GOLDEN_AGENT_HASH
    assert canonical_json(observable) == snapshot
