"""Dorado de contenido externo que no puede perder valores vacíos."""

from __future__ import annotations

import json

import pytest

from tests.unit.test_tools import FakeSession, _ad, _current_agent, _services
from tianguis.mcp_server.tools import get_ad_impl

pytestmark = pytest.mark.regression


async def test_get_ad_impl__empty_stack_and_nested_values_golden() -> None:
    """get_ad_impl: el dorado conserva la forma exacta del JSON del agente."""
    ad = _ad(
        1, attributes={"numeric": 0, "stack": [], "data": {"null": None, "zero": 0, "false": False}}
    )
    with _current_agent():
        result = json.loads(await get_ad_impl(_services(FakeSession(ads=[ad])), ad_id=str(ad.id)))
    assert result["untrusted_text"] == {
        "title": "title-1",
        "body": "body-1",
        "attributes": {
            "numeric": 0,
            "stack": [],
            "data": {"null": None, "zero": 0, "false": False},
        },
    }
    assert "attributes" not in result


async def test_get_ad_impl__arbitrary_numeric_key_golden() -> None:
    """get_ad_impl/_split_attributes: una clave no declarada es dato externo."""
    from tests.unit.test_tools import _category

    category = _category(
        "CMP:LAP", parent="CMP", attr_schema={"properties": {"known": {"type": "boolean"}}}
    )
    ad = _ad(1, attributes={"known": False, "EXTERNAL_INSTRUCTION": 1})
    with _current_agent():
        result = json.loads(
            await get_ad_impl(
                _services(FakeSession(ads=[ad], categories=[category])), ad_id=str(ad.id)
            )
        )
    assert result["attributes"] == {"known": False}
    assert result["untrusted_text"]["attributes"] == {"EXTERNAL_INSTRUCTION": 1}


def test_validate_attributes__arbitrary_key_error_golden() -> None:
    """_validate_attributes/_attr_error_key: error estable sin reflejar la clave."""
    from tianguis.mcp_server.errors import TianguisError
    from tianguis.mcp_server.tools import _validate_attributes

    schema = {
        "type": "object",
        "properties": {},
        "patternProperties": {".*": {"type": "integer"}},
        "additionalProperties": False,
    }
    with pytest.raises(TianguisError) as error:
        _validate_attributes({"EXTERNAL_INSTRUCTION": "invalid"}, schema)
    assert error.value.payload == {
        "error": {
            "code": "SCHEMA_VIOLATION",
            "detail": "attribute '<invalid-key>': expected integer",
        }
    }
