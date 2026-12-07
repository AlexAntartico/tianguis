"""Pruebas unitarias de los fixtures de integración y sus helpers.

Cubre los fixtures públicos de ``tests/integration/conftest.py`` (``mcp_app``,
``mcp_client``, ``test_tool_name``, ``postgres_container``, ``postgres_dsn``,
``redis_container``, ``redis_address``) y los helpers ``_containers_available``
y ``_require_containers``, además del fixture autouse ``_isolate_tianguis_env``
de ``tests/conftest.py``. Los contenedores se sustituyen por fakes (política:
unit tests sin red ni DB, dependencias externas con fakes).
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

import tests.conftest as root_conftest
import tests.integration.conftest as ictx
from tests.integration.mcp_test_client import TEST_TOOL_NAME, MCPTestClient
from tianguis.config import get_settings

pytestmark = pytest.mark.unit


class _FakeContainer:
    """Doble de testcontainers: context manager que registra start/stop."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.args = args
        self.kwargs = kwargs
        self.started = False

    def __enter__(self) -> _FakeContainer:
        self.started = True
        return self

    def __exit__(self, *exc: Any) -> bool:
        self.started = False
        return False


# --- _containers_available ---------------------------------------------------


@pytest.mark.parametrize("ping_result", [True, False, OSError("offline")])
def test_containers_available__closes_client_after_ping(
    monkeypatch: pytest.MonkeyPatch, ping_result: bool | OSError
) -> None:
    client = MagicMock()
    if isinstance(ping_result, OSError):
        client.ping.side_effect = ping_result
    else:
        client.ping.return_value = ping_result
    factory = MagicMock(return_value=client)
    monkeypatch.setitem(
        sys.modules, "docker", SimpleNamespace(DockerClient=SimpleNamespace(from_env=factory))
    )

    assert ictx._containers_available() is (ping_result is True)
    factory.assert_called_once_with()
    client.ping.assert_called_once_with()
    client.close.assert_called_once_with()


def test_containers_available__true_when_docker_ping_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Client:
        @classmethod
        def from_env(cls) -> _Client:
            return cls()

        def ping(self) -> bool:
            return True

        def close(self) -> None:
            return None

    monkeypatch.setitem(sys.modules, "docker", SimpleNamespace(DockerClient=_Client))

    assert ictx._containers_available() is True


def test_containers_available__false_when_docker_unreachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "docker", None)

    assert ictx._containers_available() is False


# --- _require_containers -----------------------------------------------------


def test_require_containers__no_op_when_runtime_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", True)

    ictx._require_containers()  # no debe lanzar skip ni fail


def test_require_containers__skips_without_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", False)
    monkeypatch.delenv("TIANGUIS_REQUIRE_CONTAINERS", raising=False)

    with pytest.raises(pytest.skip.Exception):
        ictx._require_containers()


def test_require_containers__fails_when_ci_requires_containers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", False)
    monkeypatch.setenv("TIANGUIS_REQUIRE_CONTAINERS", "1")

    with pytest.raises(pytest.fail.Exception):
        ictx._require_containers()


# --- Fixtures MCP ------------------------------------------------------------


def test_mcp_app_fixture__returns_fastmcp_with_test_tool() -> None:
    app = ictx.mcp_app.__wrapped__()

    assert type(app).__name__ == "FastMCP"
    assert app.name == "tianguis"


def test_mcp_client_fixture__wraps_the_given_app() -> None:
    app = ictx.mcp_app.__wrapped__()

    client = ictx.mcp_client.__wrapped__(app)

    assert isinstance(client, MCPTestClient)
    assert client.app is app


def test_test_tool_name_fixture__returns_constant() -> None:
    assert ictx.test_tool_name.__wrapped__() == TEST_TOOL_NAME


# --- Fixtures de contenedores (con fakes) ------------------------------------


def test_postgres_container_fixture__requires_runtime_and_yields_container(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", True)
    monkeypatch.setattr(ictx, "PostgresContainer", _FakeContainer)

    generator: Iterator[Any] = ictx.postgres_container.__wrapped__()
    container = next(generator)

    assert container.started is True
    assert container.kwargs.get("driver") is None

    generator.close()
    assert container.started is False


def test_postgres_container_fixture__skips_without_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", False)
    monkeypatch.delenv("TIANGUIS_REQUIRE_CONTAINERS", raising=False)

    generator = ictx.postgres_container.__wrapped__()

    with pytest.raises(pytest.skip.Exception):
        next(generator)


def test_postgres_dsn_fixture__returns_container_connection_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sin URL externa, resuelve el contenedor (histórico) vía ``request``."""
    monkeypatch.delenv("TIANGUIS_TEST_POSTGRES_URL", raising=False)
    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", True)
    fake = SimpleNamespace(get_connection_url=lambda: "postgresql://u:p@h:15432/db")
    request = SimpleNamespace(getfixturevalue=lambda name: fake)

    generator = ictx.postgres_dsn.__wrapped__(request)

    assert next(generator) == "postgresql://u:p@h:15432/db"
    generator.close()


def test_postgres_dsn_fixture__prefers_external_url_without_containers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Con ``TIANGUIS_TEST_POSTGRES_URL`` definida no toca testcontainers."""
    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", False)
    monkeypatch.setenv("TIANGUIS_TEST_POSTGRES_URL", "postgresql://u:p@h:55432/db")

    def _no_containers(name: str) -> Any:
        raise AssertionError("no debe resolver el fixture postgres_container")

    generator = ictx.postgres_dsn.__wrapped__(SimpleNamespace(getfixturevalue=_no_containers))

    assert next(generator) == "postgresql://u:p@h:55432/db"
    generator.close()


def test_postgres_dsn_fixture__skips_without_runtime_or_external_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", False)
    monkeypatch.delenv("TIANGUIS_TEST_POSTGRES_URL", raising=False)
    monkeypatch.delenv("TIANGUIS_REQUIRE_CONTAINERS", raising=False)

    generator = ictx.postgres_dsn.__wrapped__(SimpleNamespace(getfixturevalue=lambda n: None))

    with pytest.raises(pytest.skip.Exception):
        next(generator)


def test_external_postgres_url__reads_env_and_falls_back_to_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TIANGUIS_TEST_POSTGRES_URL", raising=False)
    assert ictx.external_postgres_url() is None

    monkeypatch.setenv("TIANGUIS_TEST_POSTGRES_URL", "postgresql://u:p@h/db")
    assert ictx.external_postgres_url() == "postgresql://u:p@h/db"

    monkeypatch.setenv("TIANGUIS_TEST_POSTGRES_URL", "")
    assert ictx.external_postgres_url() is None


def test_redis_container_fixture__requires_runtime_and_yields_container(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", True)
    monkeypatch.setattr(ictx, "RedisContainer", _FakeContainer)

    generator = ictx.redis_container.__wrapped__()
    container = next(generator)

    assert container.started is True

    generator.close()
    assert container.started is False


def test_redis_address_fixture__returns_host_and_port_tuple(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sin URL externa, resuelve el contenedor (histórico) vía ``request``."""
    monkeypatch.delenv("TIANGUIS_TEST_REDIS_URL", raising=False)
    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", True)
    fake = SimpleNamespace(
        get_container_host_ip=lambda: "127.0.0.1",
        get_exposed_port=lambda port: "16379",
    )
    request = SimpleNamespace(getfixturevalue=lambda name: fake)

    generator = ictx.redis_address.__wrapped__(request)

    assert next(generator) == ("127.0.0.1", 16379)
    generator.close()


def test_redis_address_fixture__prefers_external_url_without_containers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Con ``TIANGUIS_TEST_REDIS_URL`` definida no toca testcontainers."""
    monkeypatch.setattr(ictx, "CONTAINERS_AVAILABLE", False)
    monkeypatch.setenv("TIANGUIS_TEST_REDIS_URL", "redis://127.0.0.1:56379/0")

    def _no_containers(name: str) -> Any:
        raise AssertionError("no debe resolver el fixture redis_container")

    generator = ictx.redis_address.__wrapped__(SimpleNamespace(getfixturevalue=_no_containers))

    assert next(generator) == ("127.0.0.1", 56379)
    generator.close()


def test_parse_redis_url__valid_urls() -> None:
    assert ictx.parse_redis_url("redis://127.0.0.1:6379/0") == ("127.0.0.1", 6379)
    assert ictx.parse_redis_url("redis://redis-host:16379") == ("redis-host", 16379)


@pytest.mark.parametrize(
    "url",
    ["redis://127.0.0.1", "redis://:6379", "postgres://127.0.0.1:6379", "", "redis://host:abc"],
)
def test_parse_redis_url__rejects_invalid_urls(url: str) -> None:
    with pytest.raises(ValueError):
        ictx.parse_redis_url(url)


def test_external_redis_url__reads_env_and_falls_back_to_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TIANGUIS_TEST_REDIS_URL", raising=False)
    assert ictx.external_redis_url() is None

    monkeypatch.setenv("TIANGUIS_TEST_REDIS_URL", "redis://127.0.0.1:56379/0")
    assert ictx.external_redis_url() == "redis://127.0.0.1:56379/0"

    monkeypatch.setenv("TIANGUIS_TEST_REDIS_URL", "")
    assert ictx.external_redis_url() is None


# --- _isolate_tianguis_env (fixture autouse de tests/conftest.py) -------------


def test_isolate_tianguis_env__clears_tianguis_env_and_settings_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TIANGUIS_APP_NAME", "temporal")
    get_settings.cache_clear()
    assert get_settings().app_name == "temporal"

    inner = pytest.MonkeyPatch()
    try:
        generator = root_conftest._isolate_tianguis_env.__wrapped__(inner)
        next(generator)

        assert "TIANGUIS_APP_NAME" not in os.environ
        assert get_settings().app_name == "tianguis"  # caché invalidada y env limpio

        with pytest.raises(StopIteration):
            next(generator)
    finally:
        inner.undo()


def test_isolate_tianguis_env__preserves_test_infra_vars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Las variables TIANGUIS_TEST_* de infraestructura sobreviven al aislamiento."""
    monkeypatch.setenv("TIANGUIS_APP_NAME", "temporal")
    monkeypatch.setenv("TIANGUIS_TEST_POSTGRES_URL", "postgresql://u:p@h/db")
    monkeypatch.setenv("TIANGUIS_TEST_REDIS_URL", "redis://127.0.0.1:6379/0")

    inner = pytest.MonkeyPatch()
    try:
        generator = root_conftest._isolate_tianguis_env.__wrapped__(inner)
        next(generator)

        assert "TIANGUIS_APP_NAME" not in os.environ
        assert os.environ["TIANGUIS_TEST_POSTGRES_URL"] == "postgresql://u:p@h/db"
        assert os.environ["TIANGUIS_TEST_REDIS_URL"] == "redis://127.0.0.1:6379/0"

        generator.close()
    finally:
        inner.undo()
