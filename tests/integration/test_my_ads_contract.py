"""F2-04: my_ads por HTTP con Bearer real, paginación propia y validación."""

from __future__ import annotations

import pytest

from tests.integration.test_app import _create_agent, _mcp_call, _server
from tests.integration.test_tools import _settings, seeded_services  # noqa: F401
from tianguis.db.repositories import AdsRepository

pytestmark = pytest.mark.integration


async def test_my_ads__contract_arguments_over_http(
    seeded_services: tuple[str, str],  # noqa: F811
) -> None:
    """register_tools.my_ads/my_ads_impl: solo propios, todos estados, límites y cursor."""
    async_url, redis_url = seeded_services
    settings = _settings(async_url, redis_url, token_pepper="contract-test-pepper")
    async with _server(settings) as running:
        maker = running.components.sessionmaker
        token, owner = await _create_agent(maker, settings, "contract-owner")
        _, other = await _create_agent(maker, settings, "contract-other")
        own_ids: set[str] = set()
        async with maker() as session, session.begin():
            repository = AdsRepository(session)
            for status in ("pending", "live", "closed", "rejected"):
                ad = await repository.create(
                    agent_id=owner.agent_id,
                    subcat_code="CMP:MNT",
                    title=f"propio {status}",
                    body="dato externo",
                    attributes={"brand": "LG", "size_inches": 24},
                )
                ad.status = status
                own_ids.add(str(ad.id))
            foreign = await repository.create(
                agent_id=other.agent_id,
                subcat_code="CMP:MNT",
                title="ajeno",
                body="dato externo",
                attributes={"brand": "LG", "size_inches": 24},
            )
            foreign_id = str(foreign.id)

        async with _mcp_call(running.base_url, token, "my_ads", {}) as (failed, payload):
            assert failed is False
            assert {ad["ad_id"] for ad in payload["ads"]} == own_ids
            assert {ad["status"] for ad in payload["ads"]} == {
                "pending",
                "live",
                "closed",
                "rejected",
            }
            assert "next_cursor" not in payload

        cursor = None
        seen: list[str] = []
        while True:
            arguments = {"limit": 1}
            if cursor is not None:
                arguments["cursor"] = cursor
            async with _mcp_call(running.base_url, token, "my_ads", arguments) as (failed, payload):
                assert failed is False
                assert len(payload["ads"]) == 1
                seen.append(payload["ads"][0]["ad_id"])
                cursor = payload.get("next_cursor")
            if cursor is None:
                break
            assert len(seen) < 4
        assert len(seen) == len(set(seen)) == 4
        assert set(seen) == own_ids
        assert foreign_id not in seen

        for arguments in (
            {"ad_id": foreign_id},
            {"limit": True},
            {"limit": "2"},
            {"limit": 0},
            {"limit": 26},
        ):
            async with _mcp_call(running.base_url, token, "my_ads", arguments) as (failed, payload):
                assert failed is True
                assert payload["error"]["code"] == "SCHEMA_VIOLATION"
        async with _mcp_call(running.base_url, token, "my_ads", {"cursor": "alterado"}) as (
            failed,
            payload,
        ):
            assert failed is True
            assert payload == {"error": {"code": "NOT_FOUND", "detail": "invalid cursor"}}
        async with _mcp_call(running.base_url, token, "my_ads", {"limit": 25}) as (failed, payload):
            assert failed is False
            assert {ad["ad_id"] for ad in payload["ads"]} == own_ids
