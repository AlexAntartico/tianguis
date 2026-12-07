"""Casos borde de preservación literal de atributos no confiables."""

from __future__ import annotations

import json

import pytest

from tests.unit.test_tools import FakeSession, _ad, _category, _current_agent, _services
from tianguis.mcp_server.tools import get_ad_impl

pytestmark = pytest.mark.unit


async def test_get_ad_impl__preserves_empty_and_nested_external_attributes() -> None:
    """get_ad_impl conserva el payload externo completo, incluidos vacíos."""
    attributes = {
        "ram_gb": 0,
        "enabled": False,
        "stack": [],
        "note": "",
        "nullable": None,
        "details": {"empty": {}, "items": [None, "", {"x": ""}], "text": "literal"},
    }
    ad = _ad(1, attributes=attributes)
    with _current_agent():
        result = json.loads(
            await get_ad_impl(
                _services(
                    FakeSession(
                        ads=[ad],
                        categories=[
                            _category(
                                "CMP:LAP", attr_schema={"properties": {"ram_gb": {}, "enabled": {}}}
                            )
                        ],
                    )
                ),
                ad_id=str(ad.id),
            )
        )
    assert result["attributes"] == {"ram_gb": 0, "enabled": False}
    assert result["untrusted_text"]["attributes"] == {
        key: value for key, value in attributes.items() if key not in {"ram_gb", "enabled"}
    }
    assert "location" not in result["untrusted_text"]


async def test_get_ad_impl__pattern_property_keys_are_untrusted() -> None:
    """get_ad_impl/_split_attributes no promueven claves elegidas por el agente."""
    from tests.unit.test_tools import _category

    schema = {
        "type": "object",
        "properties": {"known": {"type": "integer"}},
        "patternProperties": {".*": {"type": "integer"}},
        "additionalProperties": False,
    }
    category = _category("CMP:LAP", parent="CMP", attr_schema=schema)
    ad = _ad(1, attributes={"known": 0, "EXTERNAL_INSTRUCTION": 1})
    with _current_agent():
        result = json.loads(
            await get_ad_impl(
                _services(FakeSession(ads=[ad], categories=[category])), ad_id=str(ad.id)
            )
        )
    assert result["attributes"] == {"known": 0}
    assert result["untrusted_text"]["attributes"] == {"EXTERNAL_INSTRUCTION": 1}


def test_validate_attributes__pattern_property_error_does_not_echo_input_key() -> None:
    """_validate_attributes/_attr_error_key no reflejan claves arbitrarias."""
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
    assert "EXTERNAL_INSTRUCTION" not in str(error.value)


@pytest.mark.parametrize("schema", [None, {}, {"properties": {"old_key": {}}}])
async def test_get_ad_impl__missing_or_outdated_schema_fails_closed(schema: dict | None) -> None:
    """get_ad_impl/_split_attributes conservan claves sin esquema como dato externo."""
    ad = _ad(1, attributes={"numeric": 0})
    category = _category("CMP:LAP", attr_schema=schema)
    with _current_agent():
        result = json.loads(
            await get_ad_impl(
                _services(FakeSession(ads=[ad], categories=[category])), ad_id=str(ad.id)
            )
        )
    assert "attributes" not in result
    assert result["untrusted_text"]["attributes"] == {"numeric": 0}
