"""Preservación de atributos a través del transporte MCP y Postgres reales."""

from __future__ import annotations

import pytest

from tests.integration.mcp_test_client import MCPTestClient
from tests.integration.test_tools import (
    _agent,
    _components,
    _create_agent,
    _ok_payload,
    seeded_services,  # noqa: F401 (fixture compartido)
)

pytestmark = pytest.mark.integration


async def test_get_ad_impl__empty_stack_roundtrips_through_mcp(
    seeded_services: tuple[str, str],  # noqa: F811 (fixture importado)
) -> None:
    """post_ad_impl/get_ad_impl: stack=[] válido en SRV:DEV no desaparece."""
    async_url, redis_url = seeded_services
    async with _components(async_url, redis_url) as components:
        auth = await _create_agent(components, "empty-stack-boundary")
        async with _agent(auth):
            client = MCPTestClient(components.app)
            attributes = {"modality": "backend", "mode": "remoto", "stack": []}
            posted = _ok_payload(
                await client.call_tool(
                    "post_ad",
                    {
                        "subcat": "SRV:DEV",
                        "title": "literal",
                        "body": "literal",
                        "attributes": attributes,
                    },
                )
            )
            read = _ok_payload(await client.call_tool("get_ad", {"ad_id": posted["ad_id"]}))
            assert read["untrusted_text"]["attributes"] == attributes
            assert "attributes" not in read


async def test_get_ad_impl__pattern_property_boundary_through_mcp(
    seeded_services: tuple[str, str],  # noqa: F811 (fixture importado)
) -> None:
    """get_ad_impl/_split_attributes y _validate_attributes/_attr_error_key vía MCP."""
    from tests.integration.test_tools import _error_payload
    from tianguis.domain.models import Category
    from tianguis.domain.taxonomy import SubcategorySpec

    async_url, redis_url = seeded_services
    schema = {
        "type": "object",
        "properties": {"known": {"type": "integer"}},
        "patternProperties": {".*": {"type": "integer"}},
        "additionalProperties": False,
    }
    SubcategorySpec(code="TST:KEY", name="test", description="test", attr_schema=schema)
    async with _components(async_url, redis_url) as components:
        async with components.sessionmaker() as session, session.begin():
            session.add(
                Category(code="TST", name="test", description="test", synonyms=[], excludes=[])
            )
            await session.flush()
            session.add(
                Category(
                    code="TST:KEY",
                    parent_code="TST",
                    name="test",
                    description="test",
                    synonyms=[],
                    excludes=[],
                    attr_schema=schema,
                )
            )
        auth = await _create_agent(components, "key-boundary")
        async with _agent(auth):
            client = MCPTestClient(components.app)
            args = {
                "subcat": "TST:KEY",
                "title": "literal",
                "body": "literal",
                "attributes": {"known": 0, "EXTERNAL_INSTRUCTION": 1},
            }
            posted = _ok_payload(await client.call_tool("post_ad", args))
            read = _ok_payload(await client.call_tool("get_ad", {"ad_id": posted["ad_id"]}))
            assert read["attributes"] == {"known": 0}
            assert read["untrusted_text"]["attributes"] == {"EXTERNAL_INSTRUCTION": 1}
            args["attributes"] = {"EXTERNAL_INSTRUCTION": "invalid"}
            error = _error_payload(await client.call_tool("post_ad", args))
            assert error["code"] == "SCHEMA_VIOLATION"
            assert "EXTERNAL_INSTRUCTION" not in error["detail"]

            async with components.sessionmaker() as session, session.begin():
                category = await session.get(Category, "TST:KEY")
                assert category is not None
                category.attr_schema = None
            read = _ok_payload(await client.call_tool("get_ad", {"ad_id": posted["ad_id"]}))
            assert "attributes" not in read
            assert read["untrusted_text"]["attributes"] == {"known": 0, "EXTERNAL_INSTRUCTION": 1}
