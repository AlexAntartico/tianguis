"""Pruebas unitarias del seed idempotente de taxonomía (sin DB ni red).

Usan una sesión fake para ``seed_taxonomy`` y mocks para el motor/sesiones del
CLI. Las pruebas contra Postgres real viven en
``tests/integration/test_taxonomy_seed.py`` y el snapshot dorado en
``tests/regression/test_snapshot_seed.py``.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tianguis.db import cache as cache_module
from tianguis.db import seed as seed_module
from tianguis.db.seed import (
    SeedChanges,
    SeedResult,
    _apply_row,
    _diff,
    _matches,
    _new_category,
    _seed_from_dsn,
    main,
    seed_taxonomy,
)
from tianguis.domain.models import Category
from tianguis.domain.taxonomy import (
    DEFAULT_TAXONOMY_PATH,
    InvalidTaxonomyKey,
    TaxonomyError,
    TaxonomyRow,
    load_taxonomy,
)

pytestmark = pytest.mark.unit


async def _fake_invalidate_ok(_redis_url: str) -> int:
    """Invalidación de caché de éxito para los tests de ``main``."""
    return 0


class _FakeResult:
    """Resultado mínimo de ``AsyncSession.execute`` con ``scalars()``."""

    def __init__(self, items: list[Category]) -> None:
        self._items = items

    def scalars(self) -> Iterator[Category]:
        return iter(self._items)


class FakeSession:
    """Sesión falsa que registra altas, flush y commit."""

    def __init__(self, existing: list[Category] | None = None) -> None:
        self.existing = list(existing or [])
        self.added: list[Category] = []
        self.flushed = False
        self.committed = False
        self.statements: list[Any] = []

    async def execute(self, statement: Any) -> _FakeResult:
        self.statements.append(statement)
        return _FakeResult(self.existing)

    def add(self, obj: Category) -> None:
        self.added.append(obj)

    async def flush(self) -> None:
        self.flushed = True

    async def commit(self) -> None:
        self.committed = True


class _FakeEngine:
    """Motor falso con ``dispose`` observable."""

    def __init__(self) -> None:
        self.disposed = False

    async def dispose(self) -> None:
        self.disposed = True


class _FakeSessionContext:
    def __init__(self, session: FakeSession) -> None:
        self._session = session

    async def __aenter__(self) -> FakeSession:
        return self._session

    async def __aexit__(self, *exc_info: object) -> bool:
        return False


class _FakeSessionMaker:
    def __init__(self, session: FakeSession) -> None:
        self._session = session

    def __call__(self) -> _FakeSessionContext:
        return _FakeSessionContext(self._session)


def _row(**overrides: Any) -> TaxonomyRow:
    """Fila de taxonomía para pruebas de diff (no requiere YAML)."""
    values: dict[str, Any] = {
        "code": "CMP",
        "parent_code": None,
        "name": "Cómputo",
        "description": "Equipo de cómputo.",
        "synonyms": ["pc"],
        "excludes": ["audio"],
        "attr_schema": {
            "type": "object",
            "properties": {"brand": {"type": "string"}},
            "required": ["brand"],
            "additionalProperties": False,
        },
    }
    values.update(overrides)
    return TaxonomyRow(**values)


@pytest.fixture
def taxonomy_rows() -> list[TaxonomyRow]:
    """Filas reales del seed (52 filas) para pruebas con fake session."""
    return load_taxonomy().rows()


def test_diff__classifies_insert_update_and_unchanged() -> None:
    unchanged_row = _row(code="CMP")
    changed_row = _row(code="AUD", name="Audio y video")
    new_row = _row(code="TEL")

    existing = {"CMP": _new_category(unchanged_row), "AUD": _new_category(changed_row)}
    existing["AUD"].name = "Otro nombre"

    changes = _diff([unchanged_row, changed_row, new_row], existing)

    assert changes.unchanged == ["CMP"]
    assert [row.code for row in changes.updates] == ["AUD"]
    assert [row.code for row in changes.inserts] == ["TEL"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("parent_code", "CMP"),
        ("name", "Otro"),
        ("description", "Otra descripción."),
        ("synonyms", ["otra"]),
        ("excludes", ["otra"]),
        ("attr_schema", {"type": "object", "properties": {}, "additionalProperties": False}),
    ],
)
def test_matches__detects_changes_in_every_synced_field(field: str, value: object) -> None:
    row = _row()
    category = _new_category(row)

    assert _matches(category, row) is True

    setattr(category, field, value)

    assert _matches(category, row) is False


def test_matches__ignores_unmanaged_fields() -> None:
    row = _row()
    category = _new_category(row)
    category.embedding = [0.1, 0.2]  # no lo gestiona el seed

    assert _matches(category, row) is True


def test_new_category__copies_every_seed_field() -> None:
    row = _row(code="CMP:LAP", parent_code="CMP")

    category = _new_category(row)

    assert (category.code, category.parent_code) == ("CMP:LAP", "CMP")
    assert category.name == row.name
    assert category.description == row.description
    assert category.synonyms == row.synonyms
    assert category.excludes == row.excludes
    assert category.attr_schema == row.attr_schema


def test_apply_row__overwrites_synced_fields() -> None:
    category = _new_category(_row(code="CMP:LAP", parent_code="CMP"))
    replacement = _row(
        code="CMP:LAP",
        parent_code="CMP",
        name="Laptops",
        description="Portátiles.",
        synonyms=["notebook"],
        excludes=["desktop"],
    )

    _apply_row(category, replacement)

    assert _matches(category, replacement) is True


async def test_seed_taxonomy__inserts_every_row_on_empty_database(
    taxonomy_rows: list[TaxonomyRow],
) -> None:
    session = FakeSession()
    taxonomy = load_taxonomy()

    result = await seed_taxonomy(session, taxonomy)  # type: ignore[arg-type]

    assert result == SeedResult(inserted=52, updated=0, unchanged=0)
    assert len(session.added) == 52
    assert session.flushed is True
    assert session.committed is False  # el commit lo controla el llamador
    assert [category.code for category in session.added] == [row.code for row in taxonomy_rows]


async def test_seed_taxonomy__updates_only_the_changed_rows(
    taxonomy_rows: list[TaxonomyRow],
) -> None:
    existing = [_new_category(row) for row in taxonomy_rows]
    existing[0].name = "Nombre viejo"
    session = FakeSession(existing=existing)

    result = await seed_taxonomy(session, load_taxonomy())  # type: ignore[arg-type]

    assert result == SeedResult(inserted=0, updated=1, unchanged=51)
    assert session.added == []
    assert existing[0].name == taxonomy_rows[0].name


async def test_seed_taxonomy__is_idempotent_when_database_matches(
    taxonomy_rows: list[TaxonomyRow],
) -> None:
    existing = [_new_category(row) for row in taxonomy_rows]
    session = FakeSession(existing=existing)

    result = await seed_taxonomy(session, load_taxonomy())  # type: ignore[arg-type]

    assert result == SeedResult(inserted=0, updated=0, unchanged=52)
    assert session.added == []


def test_seed_result__total_sums_every_bucket() -> None:
    assert SeedResult(inserted=2, updated=3, unchanged=4).total == 9


def test_seed_changes__keeps_row_objects() -> None:
    row = _row()
    changes = SeedChanges(inserts=[row], updates=[], unchanged=["CMP"])

    assert changes.inserts[0] is row


async def test_seed_from_dsn__commits_and_disposes_the_engine(
    monkeypatch: pytest.MonkeyPatch,
    taxonomy_rows: list[TaxonomyRow],
) -> None:
    engine = _FakeEngine()
    session = FakeSession(existing=[_new_category(row) for row in taxonomy_rows])
    monkeypatch.setattr(seed_module, "build_engine", lambda _dsn: engine)
    monkeypatch.setattr(
        seed_module, "build_sessionmaker", lambda _engine: _FakeSessionMaker(session)
    )

    result = await _seed_from_dsn("postgresql+asyncpg://u:p@h/db", DEFAULT_TAXONOMY_PATH)

    assert result == SeedResult(inserted=0, updated=0, unchanged=52)
    assert session.committed is True
    assert engine.disposed is True


async def test_seed_from_dsn__disposes_the_engine_on_load_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = _FakeEngine()
    monkeypatch.setattr(seed_module, "build_engine", lambda _dsn: engine)

    with pytest.raises(TaxonomyError):
        await _seed_from_dsn("postgresql+asyncpg://u:p@h/db", Path("/no/existe.yaml"))

    assert engine.disposed is False  # ni siquiera se creó el motor


def test_main__prints_counts_and_returns_zero(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    async def fake_seed(_dsn: str, _path: Path) -> SeedResult:
        return SeedResult(inserted=52, updated=0, unchanged=0)

    async def fake_invalidate(_redis_url: str) -> int:
        return 1

    monkeypatch.setattr(seed_module, "_seed_from_dsn", fake_seed)
    monkeypatch.setattr(seed_module, "_invalidate_cache", fake_invalidate)

    exit_code = main(["--dsn", "postgresql+asyncpg://u:p@h/db"])

    assert exit_code == 0
    assert capsys.readouterr().out == (
        "taxonomy seed: inserted=52 updated=0 unchanged=0\ntaxonomy cache: deleted_keys=1\n"
    )


def test_main__uses_explicit_dsn_and_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    captured: dict[str, object] = {}

    async def fake_seed(dsn: str, path: Path) -> SeedResult:
        captured["dsn"] = dsn
        captured["path"] = path
        return SeedResult(inserted=1, updated=0, unchanged=0)

    monkeypatch.setattr(seed_module, "_seed_from_dsn", fake_seed)
    monkeypatch.setattr(seed_module, "_invalidate_cache", _fake_invalidate_ok)
    taxonomy_file = tmp_path / "taxonomy.yaml"

    main(["--dsn", "postgresql+asyncpg://u:p@h/db", "--file", str(taxonomy_file)])

    assert captured == {"dsn": "postgresql+asyncpg://u:p@h/db", "path": taxonomy_file}


def test_main__defaults_to_settings_dsn_and_repository_seed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    async def fake_seed(dsn: str, path: Path) -> SeedResult:
        captured["dsn"] = dsn
        captured["path"] = path
        return SeedResult(inserted=0, updated=0, unchanged=52)

    monkeypatch.setattr(seed_module, "_seed_from_dsn", fake_seed)
    monkeypatch.setattr(seed_module, "_invalidate_cache", _fake_invalidate_ok)
    monkeypatch.setenv("TIANGUIS_DATABASE_URL", "postgresql+asyncpg://u:p@h/db")

    main([])

    assert captured["dsn"] == "postgresql+asyncpg://u:p@h/db"
    assert captured["path"] == DEFAULT_TAXONOMY_PATH


def test_main__passes_explicit_redis_url_to_invalidation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La opción ``--redis-url`` llega a la invalidación de la caché (D7)."""
    captured: dict[str, object] = {}

    async def fake_seed(_dsn: str, _path: Path) -> SeedResult:
        return SeedResult(inserted=0, updated=0, unchanged=52)

    async def fake_invalidate(redis_url: str) -> int:
        captured["redis_url"] = redis_url
        return 0

    monkeypatch.setattr(seed_module, "_seed_from_dsn", fake_seed)
    monkeypatch.setattr(seed_module, "_invalidate_cache", fake_invalidate)

    main(["--dsn", "postgresql+asyncpg://u:p@h/db", "--redis-url", "redis://h:6379/2"])

    assert captured == {"redis_url": "redis://h:6379/2"}


def test_main__defaults_redis_url_from_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    async def fake_seed(_dsn: str, _path: Path) -> SeedResult:
        return SeedResult(inserted=0, updated=0, unchanged=52)

    async def fake_invalidate(redis_url: str) -> int:
        captured["redis_url"] = redis_url
        return 0

    monkeypatch.setattr(seed_module, "_seed_from_dsn", fake_seed)
    monkeypatch.setattr(seed_module, "_invalidate_cache", fake_invalidate)
    monkeypatch.setenv("TIANGUIS_REDIS_URL", "redis://settings-host:6379/0")

    main(["--dsn", "postgresql+asyncpg://u:p@h/db"])

    assert captured == {"redis_url": "redis://settings-host:6379/0"}


def test_main__warns_and_succeeds_when_cache_invalidation_fails(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Redis caído tras un seed exitoso: warning en stderr, salida 0 (D7)."""

    async def fake_seed(_dsn: str, _path: Path) -> SeedResult:
        return SeedResult(inserted=1, updated=0, unchanged=51)

    async def failing_invalidate(_redis_url: str) -> int:
        raise OSError("redis caído")

    monkeypatch.setattr(seed_module, "_seed_from_dsn", fake_seed)
    monkeypatch.setattr(seed_module, "_invalidate_cache", failing_invalidate)

    exit_code = main(["--dsn", "postgresql+asyncpg://u:p@h/db"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "taxonomy seed: inserted=1" in captured.out
    assert "taxonomy cache: no invalidada" in captured.err


async def test_invalidate_cache__deletes_key_and_closes_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``_invalidate_cache`` borra la llave de taxonomía y cierra el cliente."""
    calls: dict[str, object] = {}

    class _FakeRedis:
        async def delete(self, key: str) -> int:
            calls["key"] = key
            return 1

        async def aclose(self) -> None:
            calls["closed"] = True

    class _FakeRedisCls:
        @classmethod
        def from_url(cls, url: str, **_kwargs: object) -> _FakeRedis:
            calls["url"] = url
            return _FakeRedis()

    monkeypatch.setattr(seed_module.redis_asyncio, "Redis", _FakeRedisCls)

    deleted = await seed_module._invalidate_cache("redis://h:6379/0")

    assert deleted == 1
    assert calls == {
        "url": "redis://h:6379/0",
        "key": cache_module.CACHE_KEY,
        "closed": True,
    }


def test_main__rejects_unknown_arguments() -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--no-existe"])

    assert exc_info.value.code == 2


@pytest.mark.parametrize(
    "error",
    [
        TaxonomyError("archivo inválido"),
        InvalidTaxonomyKey("clave inválida", code="INVALID_SUBCAT"),
    ],
)
def test_main__reports_taxonomy_errors_without_traceback(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    error: Exception,
) -> None:
    async def failing_seed(_dsn: str, _path: Path) -> SeedResult:
        raise error

    monkeypatch.setattr(seed_module, "_seed_from_dsn", failing_seed)

    exit_code = main(["--dsn", "postgresql+asyncpg://u:p@h/db"])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert captured.out == ""
    assert captured.err == f"taxonomy seed: error={error}\n"
