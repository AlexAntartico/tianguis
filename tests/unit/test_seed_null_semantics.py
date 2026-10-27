"""Semántica de bind de Category.attr_schema usada por seed_taxonomy (P2a).

Complementa tests/integration/test_seed_null_semantics.py sin red ni DB.
"""

import json
from typing import Any

import pytest
from sqlalchemy.dialects.postgresql.asyncpg import dialect

from tianguis.domain.models import Category

pytestmark = pytest.mark.unit


def test_category_attr_schema__bind_none_as_sql_null() -> None:
    """Category.attr_schema en seed_taxonomy: None debe producir SQL NULL.

    Integration: test_seed_taxonomy__persists_root_attr_schema_as_sql_null
    en tests/integration/test_seed_null_semantics.py.
    """
    processor = Category.__table__.c.attr_schema.type.bind_processor(dialect())

    assert processor is not None
    assert processor(None) is None


@pytest.mark.parametrize(
    "schema",
    [
        {},
        {
            "type": "object",
            "properties": {"marca": {"type": "string", "default": None}},
            "required": ["marca"],
            "additionalProperties": False,
        },
    ],
    ids=["empty-object", "nested-schema"],
)
def test_category_attr_schema__bind_preserves_json_object(schema: dict[str, Any]) -> None:
    """Category.attr_schema en seed_taxonomy preserva objetos, incluso vacíos.

    Integration: test_seed_taxonomy__persists_root_attr_schema_as_sql_null
    en tests/integration/test_seed_null_semantics.py.
    """
    processor = Category.__table__.c.attr_schema.type.bind_processor(dialect())

    assert processor is not None
    bound = processor(schema)
    assert isinstance(bound, str)
    assert json.loads(bound) == schema
