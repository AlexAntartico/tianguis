"""Snapshots de regresión de los fixtures de integración (infraestructura de tests).

Congela la identidad y salida observable de los fixtures públicos de
``tests/integration/conftest.py`` y los resultados del guard de contenedores,
para detectar cambios accidentales en la infraestructura de pruebas.
"""

from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from syrupy.assertion import SnapshotAssertion

import tests.integration.conftest as ictx
from tests.support import canonical_json

pytestmark = pytest.mark.regression


class _FakeContainer:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.kwargs = kwargs

    def __enter__(self) -> _FakeContainer:
        return self

    def __exit__(self, *exc: Any) -> bool:
        return False


def test_fixtures__identity_snapshot(snapshot: SnapshotAssertion) -> None:
    """Identidad de los fixtures MCP e imágenes de contenedor (caso dorado)."""
    observable = {
        "test_tool_name": ictx.test_tool_name.__wrapped__(),
        "mcp_client_fixture_type": type(
            ictx.mcp_client.__wrapped__(ictx.mcp_app.__wrapped__())
        ).__name__,
        "postgres_image": ictx.POSTGRES_IMAGE,
        "redis_image": ictx.REDIS_IMAGE,
    }

    assert canonical_json(observable) == snapshot


def test_postgres_dsn_fixture__dsn_snapshot(
    snapshot: SnapshotAssertion, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Salida observable del fixture ``postgres_dsn`` sobre un contenedor fake."""
    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", True)
    monkeypatch.delenv("TIANGUIS_TEST_POSTGRES_URL", raising=False)
    monkeypatch.setattr(ictx, "PostgresContainer", _FakeContainer)

    generator = ictx.postgres_container.__wrapped__()
    container = next(generator)
    fake = SimpleNamespace(get_connection_url=lambda: "postgresql://u:p@h:15432/db")
    dsn_generator = ictx.postgres_dsn.__wrapped__(
        SimpleNamespace(getfixturevalue=lambda name: fake)
    )
    dsn = next(dsn_generator)
    dsn_generator.close()
    generator.close()

    assert (
        canonical_json({"dsn": dsn, "container_driver": container.kwargs.get("driver")}) == snapshot
    )


def test_redis_address_fixture__address_snapshot(
    snapshot: SnapshotAssertion, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Salida observable del fixture ``redis_address`` sobre un contenedor fake."""
    monkeypatch.delenv("TIANGUIS_TEST_REDIS_URL", raising=False)
    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", True)
    fake = SimpleNamespace(
        get_container_host_ip=lambda: "127.0.0.1",
        get_exposed_port=lambda port: "16379",
    )
    generator = ictx.redis_address.__wrapped__(SimpleNamespace(getfixturevalue=lambda name: fake))
    host, port = next(generator)
    generator.close()

    assert canonical_json({"host": host, "port": port}) == snapshot


def test_external_services_resolution__golden_snapshot(
    snapshot: SnapshotAssertion, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tabla dorada de resolución de servicios externos (respaldo D9 del plan).

    Congela: lectura de variables, parseo de URLs y prioridad externo >
    testcontainers en los fixtures ``postgres_dsn`` y ``redis_address``.
    """
    observed: dict[str, object] = {}

    monkeypatch.delenv("TIANGUIS_TEST_POSTGRES_URL", raising=False)
    monkeypatch.delenv("TIANGUIS_TEST_REDIS_URL", raising=False)
    observed["no_env"] = {
        "postgres": ictx.external_postgres_url(),
        "redis": ictx.external_redis_url(),
    }

    monkeypatch.setenv("TIANGUIS_TEST_POSTGRES_URL", "postgresql://u:p@h:55432/db")
    monkeypatch.setenv("TIANGUIS_TEST_REDIS_URL", "redis://127.0.0.1:56379/2")
    observed["with_env"] = {
        "postgres": ictx.external_postgres_url(),
        "redis": ictx.parse_redis_url(ictx.external_redis_url() or ""),
    }

    def _explode(name: str) -> object:
        raise AssertionError(f"no debe resolver {name}")

    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", False)
    pg = ictx.postgres_dsn.__wrapped__(SimpleNamespace(getfixturevalue=_explode))
    observed["postgres_fixture_external"] = next(pg)
    pg.close()
    rd = ictx.redis_address.__wrapped__(SimpleNamespace(getfixturevalue=_explode))
    observed["redis_fixture_external"] = next(rd)
    rd.close()

    assert canonical_json(observed) == snapshot


def test_require_containers__guard_outcomes_snapshot(
    snapshot: SnapshotAssertion, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tabla dorada del guard: disponible / skip local / fail en CI."""
    outcomes: dict[str, str] = {}

    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", True)
    ictx._require_containers()
    outcomes["runtime_available"] = "ok"

    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", False)
    monkeypatch.delenv("TIANGUIS_REQUIRE_CONTAINERS", raising=False)
    try:
        ictx._require_containers()
        outcomes["no_runtime_local"] = "ok"
    except BaseException as exc:
        outcomes["no_runtime_local"] = type(exc).__name__

    monkeypatch.setenv("TIANGUIS_REQUIRE_CONTAINERS", "1")
    try:
        ictx._require_containers()
        outcomes["ci_requires_containers"] = "ok"
    except BaseException as exc:
        outcomes["ci_requires_containers"] = type(exc).__name__

    assert canonical_json(outcomes) == snapshot


def test_redis_container__lifecycle_golden(monkeypatch: pytest.MonkeyPatch) -> None:
    """Caso dorado de redis_container: imagen, entrega y cierre del context manager."""
    manager = MagicMock()
    container = object()
    manager.__enter__.return_value = container
    factory = MagicMock(return_value=manager)
    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", True)
    monkeypatch.setattr(ictx, "RedisContainer", factory)

    generator = ictx.redis_container.__wrapped__()
    try:
        yielded = next(generator)
        before_close = manager.__exit__.call_count
    finally:
        generator.close()

    assert {
        "image": factory.call_args.args,
        "options": factory.call_args.kwargs,
        "factory_calls": factory.call_count,
        "entered": manager.__enter__.call_count,
        "yielded_container": yielded is container,
        "exits_before_close": before_close,
        "exits_after_close": manager.__exit__.call_count,
    } == {
        "image": ("redis:7",),
        "options": {},
        "factory_calls": 1,
        "entered": 1,
        "yielded_container": True,
        "exits_before_close": 0,
        "exits_after_close": 1,
    }


def test_containers_available__outcomes_golden(monkeypatch: pytest.MonkeyPatch) -> None:
    """Caso dorado de _containers_available; nunca consulta un Docker real."""
    observed = {}
    for case in ("available", "false_ping", "ping_error", "factory_error"):
        client = MagicMock()
        client.ping.return_value = case == "available"
        if case == "ping_error":
            client.ping.side_effect = OSError("offline")
        factory = MagicMock(return_value=client)
        if case == "factory_error":
            factory.side_effect = OSError("no runtime")
        monkeypatch.setitem(
            sys.modules, "docker", SimpleNamespace(DockerClient=SimpleNamespace(from_env=factory))
        )
        observed[case] = (
            ictx._containers_available(),
            client.ping.call_count,
            client.close.call_count,
        )

    assert observed == {
        "available": (True, 1, 1),
        "false_ping": (False, 1, 1),
        "ping_error": (False, 1, 1),
        "factory_error": (False, 0, 0),
    }
