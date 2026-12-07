"""Pruebas unitarias de ``tianguis.db.repositories`` (sin red ni DB).

La sesión es un stub (``_FakeSession``) que registra ``add``/``flush``/
``refresh``/``execute``/``get``; las aserciones verifican la sentencia
generada y el valor devuelto. Cubre ``TaxonomyRepository.list_categories``,
``TaxonomyRepository.get``, ``AdsRepository.create``, ``AdsRepository.get``,
``AdsRepository.search``, ``AgentsRepository.create`` y los helpers privados
``_encode_cursor``/``_decode_cursor`` (con unit tests dedicados, como exige
la política §7).
"""

from __future__ import annotations

import base64
import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.dialects import postgresql

from tianguis.db.repositories import (
    AdsRepository,
    AgentsRepository,
    TaxonomyRepository,
    _decode_cursor,
    _encode_cursor,
)
from tianguis.domain.models import Ad, Agent, Category

pytestmark = pytest.mark.unit

POSTGRES_DIALECT = postgresql.dialect()

AGENT_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")


def _compiled(statement: Any, *, literal_binds: bool = False) -> str:
    return str(
        statement.compile(
            dialect=POSTGRES_DIALECT,
            compile_kwargs={"literal_binds": True} if literal_binds else {},
        )
    )


class _FakeScalars:
    """Doble de ``Result.scalars()``."""

    def __init__(self, items: list[Any]) -> None:
        self._items = items

    def all(self) -> list[Any]:
        return self._items


class _FakeResult:
    """Doble de ``Result`` que solo soporta ``scalars().all()``."""

    def __init__(self, items: list[Any]) -> None:
        self._items = items

    def scalars(self) -> _FakeScalars:
        return _FakeScalars(self._items)


class _FakeSession:
    """Stub de ``AsyncSession``: registra todo lo que hace el repositorio."""

    def __init__(self, execute_results: list[Any] | None = None) -> None:
        self._execute_results = list(execute_results or [])
        self.executed: list[Any] = []
        self.get_calls: list[tuple[type[Any], Any]] = []
        self.added: list[Any] = []
        self.flush_calls = 0
        self.refreshed: list[Any] = []
        self.get_return: Any = None

    async def execute(self, statement: Any) -> Any:
        self.executed.append(statement)
        result = self._execute_results.pop(0)
        return result() if callable(result) else result

    async def get(self, entity: type[Any], key: Any) -> Any:
        self.get_calls.append((entity, key))
        return self.get_return

    def add(self, instance: Any) -> None:
        self.added.append(instance)

    async def flush(self) -> None:
        self.flush_calls += 1

    async def refresh(self, instance: Any) -> None:
        self.refreshed.append(instance)


def _ad_stub(number: int) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.UUID(int=number),
        created_at=datetime(2026, 1, number, 12, 0, tzinfo=UTC),
        status="live",
        title=f"ad-{number}",
    )


# --- TaxonomyRepository.list_categories -----------------------------------------


async def test_list_categories__returns_only_roots_when_parent_is_none() -> None:
    roots = [Category(code="CMP"), Category(code="VEH")]
    session = _FakeSession(execute_results=[_FakeResult(roots)])

    result = await TaxonomyRepository(session).list_categories()  # type: ignore[arg-type]

    assert result == roots
    (statement,) = session.executed
    sql = _compiled(statement)
    assert "categories.parent_code IS NULL" in sql
    assert "ORDER BY categories.code ASC" in sql


async def test_list_categories__filters_children_of_parent_and_orders_by_code() -> None:
    children = [Category(code="CMP:LAP"), Category(code="CMP:PHN")]
    session = _FakeSession(execute_results=[_FakeResult(children)])

    result = await TaxonomyRepository(session).list_categories(parent="CMP")  # type: ignore[arg-type]

    assert result == children
    (statement,) = session.executed
    sql = _compiled(statement)
    assert "categories.parent_code = " in sql
    assert "IS NULL" not in sql
    assert "ORDER BY categories.code ASC" in sql


async def test_list_categories__returns_empty_list_when_no_rows() -> None:
    session = _FakeSession(execute_results=[_FakeResult([])])

    result = await TaxonomyRepository(session).list_categories()  # type: ignore[arg-type]

    assert result == []


# --- TaxonomyRepository.get ------------------------------------------------------


async def test_taxonomy_get__returns_category_when_found() -> None:
    session = _FakeSession()
    category = Category(code="CMP")
    session.get_return = category

    result = await TaxonomyRepository(session).get("CMP")  # type: ignore[arg-type]

    assert result is category
    assert session.get_calls == [(Category, "CMP")]


async def test_taxonomy_get__returns_none_when_missing() -> None:
    session = _FakeSession()

    result = await TaxonomyRepository(session).get("NOPE")  # type: ignore[arg-type]

    assert result is None
    assert session.get_calls == [(Category, "NOPE")]


# --- AdsRepository.create --------------------------------------------------------


async def test_ads_create__defaults_pending_status_and_empty_attributes() -> None:
    session = _FakeSession()

    ad = await AdsRepository(session).create(  # type: ignore[arg-type]
        agent_id=AGENT_ID,
        subcat_code="CMP:LAP",
        title="Laptop usada",
        body="Descripción",
        attributes=None,
    )

    assert isinstance(ad, Ad)
    assert ad.status == "pending"
    assert ad.attributes == {}
    assert ad.agent_id == AGENT_ID
    assert ad.subcat_code == "CMP:LAP"
    assert session.added == [ad]
    assert session.flush_calls == 1
    assert session.refreshed == [ad]


async def test_ads_create__passes_through_optional_fields() -> None:
    session = _FakeSession()

    ad = await AdsRepository(session).create(  # type: ignore[arg-type]
        agent_id=AGENT_ID,
        subcat_code="CMP:LAP",
        title="Laptop usada",
        body="Descripción",
        attributes={"ram_gb": 16},
        price=Decimal("12500.50"),
        currency="MXN",
        location="CDMX",
    )

    assert ad.attributes == {"ram_gb": 16}
    assert ad.price == Decimal("12500.50")
    assert ad.currency == "MXN"
    assert ad.location == "CDMX"
    assert ad.status == "pending"


# --- AdsRepository.get -----------------------------------------------------------


async def test_ads_get__returns_ad_when_found() -> None:
    session = _FakeSession()
    ad_id = uuid.uuid4()
    found = Ad(id=ad_id)
    session.get_return = found

    result = await AdsRepository(session).get(ad_id)  # type: ignore[arg-type]

    assert result is found
    assert session.get_calls == [(Ad, ad_id)]


async def test_ads_get__returns_none_when_missing() -> None:
    session = _FakeSession()
    ad_id = uuid.uuid4()

    result = await AdsRepository(session).get(ad_id)  # type: ignore[arg-type]

    assert result is None
    assert session.get_calls == [(Ad, ad_id)]


# --- AdsRepository.search: validación de limit -----------------------------------


@pytest.mark.parametrize("limit", [0, -1, 26, 100])
async def test_search__rejects_limit_out_of_range(limit: int) -> None:
    repo = AdsRepository(_FakeSession())  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="limit"):
        await repo.search("CMP:LAP", limit=limit)


@pytest.mark.parametrize("limit", ["25", 2.5, None], ids=["str", "float", "none"])
async def test_search__rejects_non_integer_limit(limit: Any) -> None:
    repo = AdsRepository(_FakeSession())  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="entero"):
        await repo.search("CMP:LAP", limit=limit)


async def test_search__rejects_boolean_limit() -> None:
    repo = AdsRepository(_FakeSession())  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="entero"):
        await repo.search("CMP:LAP", limit=True)  # type: ignore[call-overload]


# --- AdsRepository.search: sentencia generada ------------------------------------


async def test_search__orders_desc_by_created_at_and_id_with_limit_plus_one() -> None:
    session = _FakeSession(execute_results=[_FakeResult([])])

    await AdsRepository(session).search("CMP:LAP", limit=25)  # type: ignore[arg-type]

    (statement,) = session.executed
    sql = _compiled(statement, literal_binds=True)
    assert "WHERE ads.subcat_code = 'CMP:LAP'" in sql
    assert "ORDER BY ads.created_at DESC, ads.id DESC" in sql
    assert sql.rstrip().endswith("LIMIT 26")


async def test_search__applies_status_filter_only_when_given() -> None:
    with_status = _FakeSession(execute_results=[_FakeResult([]), _FakeResult([])])
    await AdsRepository(with_status).search("CMP:LAP", status="live")  # type: ignore[arg-type]
    without_status = _FakeSession(execute_results=[_FakeResult([])])
    await AdsRepository(without_status).search("CMP:LAP")  # type: ignore[arg-type]

    sql_with = _compiled(with_status.executed[0])
    sql_without = _compiled(without_status.executed[0])
    assert "ads.status = " in sql_with
    assert "ads.status = " not in sql_without


async def test_search__applies_keyset_predicate_from_cursor() -> None:
    session = _FakeSession(execute_results=[_FakeResult([])])
    cursor = _encode_cursor(datetime(2026, 1, 3, 9, 0, tzinfo=UTC), AGENT_ID)

    await AdsRepository(session).search("CMP:LAP", cursor=cursor)  # type: ignore[arg-type]

    sql = _compiled(session.executed[0])
    assert "ads.created_at <" in sql
    assert "ads.created_at =" in sql
    assert "ads.id <" in sql


# --- AdsRepository.search: resultados y next_cursor -------------------------------


async def test_search__returns_none_cursor_when_no_more_pages() -> None:
    items = [_ad_stub(1), _ad_stub(2), _ad_stub(3)]
    session = _FakeSession(execute_results=[_FakeResult(items)])

    ads, next_cursor = await AdsRepository(session).search("CMP:LAP", limit=3)  # type: ignore[arg-type]

    assert ads == items
    assert next_cursor is None


async def test_search__returns_cursor_of_last_element_when_more_pages() -> None:
    items = [_ad_stub(1), _ad_stub(2), _ad_stub(3)]
    session = _FakeSession(execute_results=[_FakeResult(items)])

    ads, next_cursor = await AdsRepository(session).search("CMP:LAP", limit=2)  # type: ignore[arg-type]

    assert ads == items[:2]
    assert next_cursor == _encode_cursor(items[1].created_at, items[1].id)


async def test_search__walks_all_pages_without_duplicates_or_gaps() -> None:
    items = [_ad_stub(1), _ad_stub(2), _ad_stub(3)]
    session = _FakeSession(
        execute_results=[
            _FakeResult(list(items)),
            lambda: _FakeResult([items[2]]),
        ]
    )
    repo = AdsRepository(session)  # type: ignore[arg-type]

    page_one, cursor_one = await repo.search("CMP:LAP", limit=2)
    page_two, cursor_two = await repo.search("CMP:LAP", limit=2, cursor=cursor_one)

    assert [ad.id for ad in page_one + page_two] == [ad.id for ad in items]
    assert len({ad.id for ad in page_one + page_two}) == 3
    assert cursor_two is None


async def test_search__propagates_value_error_for_malformed_cursor() -> None:
    repo = AdsRepository(_FakeSession())  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="cursor malformado"):
        await repo.search("CMP:LAP", cursor="$$$no-base64$$$")


# --- Helpers de cursor: unit tests dedicados -------------------------------------


def test_encode_cursor__embeds_json_iso8601_and_uuid_in_base64url() -> None:
    created_at = datetime(2026, 1, 5, 10, 30, tzinfo=UTC)
    ad_id = uuid.UUID("11111111-2222-4333-8444-555555555555")

    cursor = _encode_cursor(created_at, ad_id)

    payload = json.loads(base64.urlsafe_b64decode(cursor))
    assert payload == {"created_at": "2026-01-05T10:30:00+00:00", "id": str(ad_id)}
    assert "+" not in cursor and "/" not in cursor  # base64url estricto


def test_encode_cursor__decode_roundtrip() -> None:
    created_at = datetime(2026, 2, 1, 23, 59, 59, 123456, tzinfo=UTC)
    ad_id = uuid.uuid4()

    decoded_created_at, decoded_id = _decode_cursor(_encode_cursor(created_at, ad_id))

    assert decoded_created_at == created_at
    assert decoded_id == ad_id


@pytest.mark.parametrize(
    "cursor",
    [
        "",
        "no-es-base64!!!",
        "YWJj",  # base64url de "abc": JSON inválido
        "e30=",  # base64url de "{}": faltan claves
        "eyJjcmVhdGVkX2F0IjogIjIwMjYifQ==",  # created_at sin hora ni timezone
        "eyJjcmVhdGVkX2F0IjogIjIwMjYtMDEtMDFUMDA6MDA6MDAiLCAiaWQiOiAixeCJIn0=",
    ],
    ids=["vacio", "no-base64", "json-invalido", "sin-claves", "fecha-invalida", "uuid-invalido"],
)
def test_decode_cursor__rejects_malformed_cursors(cursor: str) -> None:
    with pytest.raises(ValueError, match="cursor"):
        _decode_cursor(cursor)


def test_decode_cursor__rejects_naive_datetime_without_timezone() -> None:
    payload = json.dumps({"created_at": "2026-01-01T00:00:00", "id": str(AGENT_ID)})
    cursor = base64.urlsafe_b64encode(payload.encode()).decode()

    with pytest.raises(ValueError, match="zona horaria"):
        _decode_cursor(cursor)


# --- AgentsRepository.create (F2-05) ----------------------------------------------


class _AgentSession(_FakeSession):
    """Sesión fake que asigna los defaults de la DB (``id``/``created_at``) en ``refresh``.

    El ``Agent`` real no lleva token crudo: solo ``display_name``/``token_hash``;
    los demás campos los pone la base en el ``refresh`` y aquí se simulan fijos.
    """

    def __init__(self, *, flush_error: Exception | None = None) -> None:
        super().__init__()
        self._agent_number = 0
        self._flush_error = flush_error

    async def flush(self) -> None:
        self.flush_calls += 1
        if self._flush_error is not None:
            raise self._flush_error

    async def refresh(self, instance: Any) -> None:
        self.refreshed.append(instance)
        if isinstance(instance, Agent):
            self._agent_number += 1
            instance.id = uuid.uuid5(uuid.UUID(int=0), f"tianguis-unit-agent-{self._agent_number}")
            instance.created_at = datetime(2026, 2, self._agent_number, 12, 0, tzinfo=UTC)
            instance.status = "active"


async def test_agentsrepository_create__happy_edges_and_errors() -> None:
    """Cubre ``AgentsRepository.create``: happy path, borde documentado y error de flush.

    - Happy: ``add`` + UN ``flush`` + ``refresh`` de una fila ``Agent`` que lleva
      SOLO ``token_hash`` (``Agent`` ni siquiera tiene campo para el token
      crudo); ``status`` queda ``'active'`` y ``id``/``created_at`` se asignan
      en el ``refresh`` (defaults de la DB).
    - Borde: ``display_name`` vacío NO se valida aquí: el repositorio no valida
      (quien llama decide); la fila se crea igual y se documenta en el MR.
    - Error: un fallo del ``flush`` se propaga sin alterar la sesión (la fila
      quedó añadida, no se refrescó nada).
    """
    session = _AgentSession()

    agent = await AgentsRepository(session).create(  # type: ignore[arg-type]
        display_name="agente-unit", token_hash="a" * 64
    )

    assert isinstance(agent, Agent)
    assert session.added == [agent]
    assert session.flush_calls == 1
    assert session.refreshed == [agent]
    assert agent.display_name == "agente-unit"
    assert agent.token_hash == "a" * 64
    assert agent.status == "active"
    assert isinstance(agent.id, uuid.UUID)  # asignado en refresh
    assert agent.created_at is not None  # asignado en refresh
    assert not hasattr(agent, "token")  # nunca un token crudo en la fila

    # Borde: display_name vacío pasa igual (el repositorio no valida).
    empty_session = _AgentSession()
    empty_agent = await AgentsRepository(empty_session).create(  # type: ignore[arg-type]
        display_name="", token_hash="b" * 64
    )
    assert empty_agent.display_name == ""
    assert empty_session.added == [empty_agent]

    # Error: el fallo del flush se propaga y la sesión queda como estaba.
    failing = _AgentSession(flush_error=RuntimeError("flush falló"))
    with pytest.raises(RuntimeError, match="flush falló"):
        await AgentsRepository(failing).create(  # type: ignore[arg-type]
            display_name="agente-roto", token_hash="c" * 64
        )
    assert len(failing.added) == 1  # la fila se añadió antes del flush
    assert failing.flush_calls == 1
    assert failing.refreshed == []  # el refresh nunca llegó


# --- Fase 3: AdsRepository.get_for_update y ModerationLogRepository ---------------


class _FirstScalars(_FakeScalars):
    def first(self) -> Any:
        return self._items[0] if self._items else None


class _FirstResult(_FakeResult):
    def scalars(self) -> _FirstScalars:
        return _FirstScalars(self._items)


async def test_ads_get_for_update__emits_for_update_clause() -> None:
    ad_id = uuid.uuid4()
    ad = Ad(id=ad_id)
    session = _FakeSession(execute_results=[_FirstResult([ad])])

    result = await AdsRepository(session).get_for_update(ad_id)  # type: ignore[arg-type]

    assert result is ad
    sql = _compiled(session.executed[0])
    assert "FOR UPDATE" in sql


async def test_moderation_log_repository__record_has_event_and_list() -> None:
    from tianguis.db.repositories import ModerationLogRepository
    from tianguis.domain.models import ModerationLog

    ad_id = uuid.uuid4()
    existing_entry = ModerationLog(
        object_type="ad",
        object_id=ad_id,
        ad_id=ad_id,
        stage="jev_injection",
        verdict="allow",
        confidence=0.98,
        model="jev-guard-v1",
        latency_ms=12,
        event_id="1700-0",
    )
    session = _FakeSession(
        execute_results=[
            _FirstResult([uuid.uuid4()]),
            _FirstResult([]),
            _FirstResult([existing_entry]),
        ]
    )
    repo = ModerationLogRepository(session)  # type: ignore[arg-type]

    recorded = await repo.record(
        object_type="ad",
        object_id=ad_id,
        ad_id=ad_id,
        stage="jev_injection",
        verdict="allow",
        confidence=0.98,
        model="jev-guard-v1",
        latency_ms=12,
        event_id="1700-0",
    )
    assert isinstance(recorded, ModerationLog)
    assert session.flush_calls == 1
    assert await repo.has_event_decision("1700-0") is True
    assert await repo.has_event_decision("1700-9") is False
    assert await repo.list_for_ad(ad_id) == [existing_entry]
