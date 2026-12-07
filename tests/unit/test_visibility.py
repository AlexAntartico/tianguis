"""Pruebas unitarias de la matriz de visibilidad estado x (dueño | otro agente) (F-03 / D5)."""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from sqlalchemy.dialects import postgresql

from tests.unit.test_tools import (
    AGENT_ID,
    OTHER_AGENT_ID,
    FakeResult,
    FakeSession,
    _ad,
    _category,
    _current_agent,
    _services,
)
from tianguis.db.repositories import AdsRepository
from tianguis.domain.models import AD_STATUSES
from tianguis.mcp_server.errors import NOT_FOUND, TianguisError
from tianguis.mcp_server.tools import get_ad_impl, search_ads_impl

pytestmark = pytest.mark.unit

POSTGRES_DIALECT = postgresql.dialect()


@pytest.mark.parametrize("status", AD_STATUSES)
@pytest.mark.parametrize("viewer_role", ["owner", "other"])
async def test_get_visible__enforces_status_x_viewer_matrix(status: str, viewer_role: str) -> None:
    """AdsRepository.get_visible: live es público; dueño ve todos; otro solo live."""
    ad = _ad(1, agent_id=AGENT_ID, status=status)
    viewer_id = AGENT_ID if viewer_role == "owner" else OTHER_AGENT_ID
    session = FakeSession(ads=[ad])

    found = await AdsRepository(session).get_visible(ad.id, viewer_id)  # type: ignore[arg-type]

    (statement,) = session.executed
    sql = str(statement.compile(dialect=POSTGRES_DIALECT, compile_kwargs={"literal_binds": True}))
    assert "ads.status = 'live'" in sql
    assert "ads.agent_id =" in sql

    should_be_visible = status == "live" or viewer_role == "owner"
    if should_be_visible:
        assert found is ad
    else:
        assert found is None


@pytest.mark.parametrize("status", AD_STATUSES)
@pytest.mark.parametrize("viewer_role", ["owner", "other"])
async def test_get_ad_impl__visibility_matrix_and_no_existence_oracle(
    status: str, viewer_role: str
) -> None:
    """get_ad_impl: oculto para otro agente devuelve NOT_FOUND idéntico a inexistente."""
    ad = _ad(1, agent_id=AGENT_ID, status=status)
    viewer_id = AGENT_ID if viewer_role == "owner" else OTHER_AGENT_ID
    session = FakeSession(
        ads=[ad],
        categories=[_category("CMP:LAP", "CMP", attr_schema={"properties": {}})],
    )
    services = _services(session)

    # Referencia: respuesta byte a byte de un anuncio inexistente.
    missing_services = _services(FakeSession(ads=[]))
    with _current_agent(viewer_id), pytest.raises(TianguisError) as missing_exc:
        await get_ad_impl(missing_services, ad_id=str(uuid.uuid4()))
    missing_raw = str(missing_exc.value).encode("utf-8")

    with _current_agent(viewer_id):
        if status == "live" or viewer_role == "owner":
            rendered = await get_ad_impl(services, ad_id=str(ad.id))
            payload = json.loads(rendered)
            assert payload["ad_id"] == str(ad.id)
            assert payload["status"] == status
        else:
            with pytest.raises(TianguisError) as hidden_exc:
                await get_ad_impl(services, ad_id=str(ad.id))
            assert hidden_exc.value.code == NOT_FOUND
            # Sin oráculo de existencia: exactamente los mismos bytes que inexistente.
            assert str(hidden_exc.value).encode("utf-8") == missing_raw


async def test_search_ads_impl__queries_only_live_ads() -> None:
    """search_ads_impl (reversión de D5): solo consulta status='live'."""
    live_ad = _ad(1, status="live")
    session = FakeSession(
        categories=[_category("CMP"), _category("CMP:LAP", "CMP", attr_schema={"properties": {}})],
        execute_results=[FakeResult([live_ad])],
    )
    services = _services(session)

    with _current_agent(OTHER_AGENT_ID):
        rendered = await search_ads_impl(services, subcat="CMP:LAP")

    payload: dict[str, Any] = json.loads(rendered)
    assert [item["ad_id"] for item in payload["ads"]] == [str(live_ad.id)]
    sql = str(
        session.executed[0].compile(
            dialect=POSTGRES_DIALECT, compile_kwargs={"literal_binds": True}
        )
    )
    assert "ads.status = 'live'" in sql
    assert "'pending'" not in sql
    assert "'quarantine'" not in sql
