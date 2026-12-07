"""Pruebas unitarias de los modelos ORM (``tianguis.domain.models``).

Sin DB: aserciones sobre ``Base.metadata`` (tablas, columnas, tipos,
nullabilidad, defaults, claves, CHECK) y sobre el DDL compilado con el dialecto
``postgresql`` (VECTOR, ``created_at DESC``, ``USING gin``). Cubre las clases
``Base``, ``Category``, ``Agent``, ``Ad``, ``Message`` y ``ModerationLog``.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from pgvector.sqlalchemy import Vector
from sqlalchemy import CheckConstraint, Index, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.schema import CreateIndex, CreateTable
from sqlalchemy.types import ARRAY, DateTime, Float, Integer, Numeric, String, Text

from tianguis.domain.models import (
    AD_STATUSES,
    Ad,
    Agent,
    Base,
    Category,
    Message,
    ModerationLog,
)

pytestmark = pytest.mark.unit

POSTGRES_DIALECT = postgresql.dialect()

EXPECTED_TABLES = {"ads", "agents", "categories", "messages", "moderation_log"}

REQUIRED_INDEXES = {
    "ix_ads_subcat_status_created",
    "ix_ads_attributes",
    "ix_messages_to_agent_created",
    "ix_moderation_log_ad_id",
    "ix_moderation_log_object_created",
    "ix_moderation_log_event_stage",
}


def _assert_uuid4_default(column: Any) -> None:
    """El default Python del id debe generar un UUID v4 (aleatorio).

    SQLAlchemy 2.1 envuelve el callable (``__wrapped__``), así que se comprueba
    por nombre y comportamiento, no por identidad.
    """
    assert column.default is not None
    assert getattr(column.default.arg, "__name__", "") == "uuid4"
    assert isinstance(column.default.arg(None), uuid.UUID)


def _index(table: object, name: str) -> Index:
    indexes = {index.name: index for index in getattr(table, "indexes", {})}
    assert name in indexes, f"falta el índice {name}"
    return indexes[name]


# --- Base.metadata -------------------------------------------------------------


def test_base__defines_exactly_the_five_domain_tables() -> None:
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_base__naming_convention_names_pk_and_fk() -> None:
    categories = Category.__table__
    assert categories.primary_key.name == "pk_categories"

    (parent_fk,) = categories.foreign_keys
    assert parent_fk.constraint.name == "fk_categories_parent_code_categories"

    ads_fks = {fk.parent.name: fk.constraint.name for fk in Ad.__table__.foreign_keys}
    assert ads_fks == {
        "agent_id": "fk_ads_agent_id_agents",
        "subcat_code": "fk_ads_subcat_code_categories",
    }


def test_base__no_foreign_key_declares_on_delete() -> None:
    """Decisión fija de la Fase 1: sin ON DELETE CASCADE (default de PostgreSQL)."""
    all_fks = [fk for table in Base.metadata.tables.values() for fk in table.foreign_keys]
    assert all_fks, "se esperaban claves foráneas"
    assert all(fk.ondelete is None for fk in all_fks)


def test_base__no_model_has_updated_at_column() -> None:
    """Decisión fija de la Fase 1: sin columnas ``updated_at``."""
    for table in Base.metadata.tables.values():
        assert "updated_at" not in table.columns, table.name


# --- Category ------------------------------------------------------------------


def test_category__columns_types_and_defaults() -> None:
    table = Category.__table__

    code = table.columns["code"]
    assert code.primary_key
    assert isinstance(code.type, String) and code.type.length == 7
    assert not code.nullable

    parent_code = table.columns["parent_code"]
    assert parent_code.nullable
    assert isinstance(parent_code.type, String) and parent_code.type.length == 7
    foreign_keys = list(parent_code.foreign_keys)
    assert len(foreign_keys) == 1
    assert foreign_keys[0].target_fullname == "categories.code"

    name = table.columns["name"]
    assert not name.nullable and isinstance(name.type, String) and name.type.length == 80

    description = table.columns["description"]
    assert not description.nullable and isinstance(description.type, Text)

    for array_col in ("synonyms", "excludes"):
        column = table.columns[array_col]
        assert not column.nullable
        assert isinstance(column.type, ARRAY) and isinstance(column.type.item_type, Text)
        assert str(column.server_default.arg) == "'{}'::text[]"

    attr_schema = table.columns["attr_schema"]
    assert attr_schema.nullable and isinstance(attr_schema.type, JSONB)

    embedding = table.columns["embedding"]
    assert embedding.nullable and isinstance(embedding.type, Vector)


def test_category__compiled_ddl_contains_vector_column() -> None:
    ddl = str(CreateTable(Category.__table__).compile(dialect=POSTGRES_DIALECT))
    assert "VECTOR" in ddl
    assert "embedding VECTOR" in ddl


# --- Agent ---------------------------------------------------------------------


def test_agent__columns_types_and_defaults() -> None:
    table = Agent.__table__

    id_col = table.columns["id"]
    assert id_col.primary_key and not id_col.nullable
    assert isinstance(id_col.type, UUID) and id_col.type.as_uuid
    _assert_uuid4_default(id_col)
    assert str(id_col.server_default.arg) == "gen_random_uuid()"

    token_hash = table.columns["token_hash"]
    assert not token_hash.nullable and token_hash.type.length == 128
    assert token_hash.unique is True

    display_name = table.columns["display_name"]
    assert not display_name.nullable and display_name.type.length == 80

    reputation = table.columns["reputation"]
    assert not reputation.nullable and isinstance(reputation.type, Integer)
    assert reputation.default is not None and reputation.default.arg == 0
    assert str(reputation.server_default.arg) == "0"

    status = table.columns["status"]
    assert not status.nullable and isinstance(status.type, String) and status.type.length == 16
    assert status.default is not None and status.default.arg == "active"
    assert str(status.server_default.arg) == "'active'"

    created_at = table.columns["created_at"]
    assert not created_at.nullable and isinstance(created_at.type, DateTime)
    assert created_at.type.timezone
    assert str(created_at.server_default.arg) == "now()"


def test_agent__compiled_ddl_contains_unique_token_hash_constraint() -> None:
    """``Agent.token_hash`` declara ``uq_agents_token_hash`` en constraints y DDL."""
    uniques = [
        constraint
        for constraint in Agent.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    ]
    assert [(c.name, [col.name for col in c.columns]) for c in uniques] == [
        ("uq_agents_token_hash", ["token_hash"])
    ]
    ddl = str(CreateTable(Agent.__table__).compile(dialect=POSTGRES_DIALECT))
    assert "CONSTRAINT uq_agents_token_hash UNIQUE (token_hash)" in ddl


def test_base__every_table_has_primary_key_and_expected_unique_constraints() -> None:
    """Todas las tablas declaran clave primaria y solo ``agents.token_hash`` añade UNIQUE."""
    pk_by_table = {
        name: (table.primary_key.name, [col.name for col in table.primary_key.columns])
        for name, table in Base.metadata.tables.items()
    }
    assert pk_by_table == {
        "categories": ("pk_categories", ["code"]),
        "agents": ("pk_agents", ["id"]),
        "ads": ("pk_ads", ["id"]),
        "messages": ("pk_messages", ["id"]),
        "moderation_log": ("pk_moderation_log", ["id"]),
    }
    for uuid_table in ("agents", "ads", "messages", "moderation_log"):
        id_col = Base.metadata.tables[uuid_table].columns["id"]
        _assert_uuid4_default(id_col)
        assert str(id_col.server_default.arg) == "gen_random_uuid()"

    uniques_by_table = {
        name: sorted(
            (c.name, tuple(col.name for col in c.columns))
            for c in table.constraints
            if isinstance(c, UniqueConstraint)
        )
        for name, table in Base.metadata.tables.items()
    }
    assert uniques_by_table == {
        "categories": [],
        "agents": [("uq_agents_token_hash", ("token_hash",))],
        "ads": [],
        "messages": [],
        "moderation_log": [],
    }


# --- Ad ------------------------------------------------------------------------


def test_ad__columns_types_and_defaults() -> None:
    table = Ad.__table__

    assert [column.name for column in table.columns] == [
        "id",
        "agent_id",
        "subcat_code",
        "title",
        "body",
        "attributes",
        "price",
        "currency",
        "location",
        "status",
        "mod_score",
        "created_at",
    ]

    id_col = table.columns["id"]
    assert id_col.primary_key and isinstance(id_col.type, UUID)
    _assert_uuid4_default(id_col)
    assert str(id_col.server_default.arg) == "gen_random_uuid()"

    agent_id = table.columns["agent_id"]
    assert not agent_id.nullable
    assert {fk.target_fullname for fk in agent_id.foreign_keys} == {"agents.id"}

    subcat_code = table.columns["subcat_code"]
    assert not subcat_code.nullable and subcat_code.type.length == 7
    assert {fk.target_fullname for fk in subcat_code.foreign_keys} == {"categories.code"}

    title = table.columns["title"]
    assert not title.nullable and title.type.length == 200

    attributes = table.columns["attributes"]
    assert not attributes.nullable and isinstance(attributes.type, JSONB)
    assert str(attributes.server_default.arg) == "'{}'::jsonb"

    price = table.columns["price"]
    assert price.nullable and isinstance(price.type, Numeric)
    assert price.type.precision == 12 and price.type.scale == 2

    currency = table.columns["currency"]
    assert currency.nullable and currency.type.length == 3

    location = table.columns["location"]
    assert location.nullable and isinstance(location.type, Text)

    status = table.columns["status"]
    assert not status.nullable and status.type.length == 16
    assert status.default is not None and status.default.arg == "pending"
    assert str(status.server_default.arg) == "'pending'"

    mod_score = table.columns["mod_score"]
    assert mod_score.nullable and isinstance(mod_score.type, Float)

    created_at = table.columns["created_at"]
    assert not created_at.nullable and created_at.type.timezone
    assert str(created_at.server_default.arg) == "now()"


def test_ad__check_constraint_ck_ads_status() -> None:
    checks = [
        constraint
        for constraint in Ad.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    ]
    assert [constraint.name for constraint in checks] == ["ck_ads_status"]
    assert AD_STATUSES == ("pending", "live", "quarantine", "rejected", "closed")

    sqltext = str(checks[0].sqltext.compile(dialect=POSTGRES_DIALECT))
    for status in AD_STATUSES:
        assert f"'{status}'" in sqltext


def test_ad__compiled_ddl_contains_check_constraint() -> None:
    ddl = str(CreateTable(Ad.__table__).compile(dialect=POSTGRES_DIALECT))
    expected_check = (
        "CONSTRAINT ck_ads_status "
        "CHECK (status IN ('pending','live','quarantine','rejected','closed'))"
    )

    assert expected_check in ddl


def test_ad__compiled_index_ix_ads_subcat_status_created_has_desc() -> None:
    ddl = str(
        CreateIndex(_index(Ad.__table__, "ix_ads_subcat_status_created")).compile(
            dialect=POSTGRES_DIALECT
        )
    )
    assert ddl == (
        "CREATE INDEX ix_ads_subcat_status_created ON ads (subcat_code, status, created_at DESC)"
    )


def test_ad__compiled_index_ix_ads_attributes_uses_gin() -> None:
    ddl = str(
        CreateIndex(_index(Ad.__table__, "ix_ads_attributes")).compile(dialect=POSTGRES_DIALECT)
    )
    assert ddl == "CREATE INDEX ix_ads_attributes ON ads USING gin (attributes)"


# --- Message y ModerationLog ----------------------------------------------------


def test_message__columns_types_and_index() -> None:
    table = Message.__table__
    assert [column.name for column in table.columns] == [
        "id",
        "ad_id",
        "from_agent",
        "to_agent",
        "body",
        "status",
        "created_at",
    ]

    for column_name in ("id", "ad_id", "from_agent", "to_agent"):
        assert not table.columns[column_name].nullable, column_name

    assert {fk.parent.name: fk.target_fullname for fk in table.foreign_keys} == {
        "ad_id": "ads.id",
        "from_agent": "agents.id",
        "to_agent": "agents.id",
    }

    status = table.columns["status"]
    assert status.default is not None and status.default.arg == "pending"
    assert str(status.server_default.arg) == "'pending'"

    ddl = str(
        CreateIndex(_index(table, "ix_messages_to_agent_created")).compile(dialect=POSTGRES_DIALECT)
    )
    assert ddl == "CREATE INDEX ix_messages_to_agent_created ON messages (to_agent, created_at)"


def test_moderation_log__columns_types() -> None:
    table = ModerationLog.__table__
    assert [column.name for column in table.columns] == [
        "id",
        "object_type",
        "object_id",
        "verdict",
        "confidence",
        "model",
        "created_at",
        "ad_id",
        "stage",
        "latency_ms",
        "event_id",
        "suggested_subcat",
    ]
    for column_name in (
        "id",
        "object_type",
        "object_id",
        "verdict",
        "confidence",
        "model",
        "created_at",
        "stage",
        "latency_ms",
    ):
        assert not table.columns[column_name].nullable, column_name
    for nullable_col in ("ad_id", "event_id", "suggested_subcat"):
        assert table.columns[nullable_col].nullable, nullable_col
    assert table.columns["object_type"].type.length == 16
    assert table.columns["verdict"].type.length == 32
    assert table.columns["model"].type.length == 64
    assert table.columns["stage"].type.length == 32
    assert table.columns["event_id"].type.length == 64
    assert table.columns["suggested_subcat"].type.length == 7
    assert isinstance(table.columns["confidence"].type, Float)
    assert isinstance(table.columns["latency_ms"].type, Integer)
    assert isinstance(table.columns["object_id"].type, UUID)
    assert isinstance(table.columns["ad_id"].type, UUID)
    assert {fk.parent.name: fk.target_fullname for fk in table.foreign_keys} == {"ad_id": "ads.id"}
    assert _index(table, "ix_moderation_log_event_stage").unique is True


def test_metadata__declares_exactly_the_three_required_indexes() -> None:
    index_names = {index.name for table in Base.metadata.tables.values() for index in table.indexes}
    assert index_names == REQUIRED_INDEXES
