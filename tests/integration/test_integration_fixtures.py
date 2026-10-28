"""Integración de los helpers de fixtures contra servicios REALES (F2-05).

Cubre ``tests/integration/conftest.py::parse_redis_url`` desde su punto de
entrada real: la URL de Redis del entorno de pruebas (resuelta por el fixture
de sesión ``redis_address``, que usa el servicio externo o el contenedor según
el entorno), con un Redis real que responde PING y el borde de URL inválida
sin conectar. Sin skips: funciona igual con contenedores (CI) o con el
respaldo de servicios reales (D11).
"""

from __future__ import annotations

import pytest
import redis.asyncio as redis_async

from tests.integration.conftest import (
    TEST_REDIS_URL_VAR,
    external_redis_url,
    parse_redis_url,
)

pytestmark = pytest.mark.integration


async def test_parse_redis_url__real_entrypoint(
    redis_address: tuple[str, int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cubre ``parse_redis_url`` + ``external_redis_url``: URL real y PING.

    Construye la URL del Redis REAL que esta sesión ya resolvió (fixture
    ``redis_address``), la publica en la variable de entorno y ejercita la
    cadena real ``external_redis_url()`` → ``parse_redis_url()``: host/puerto
    coinciden con el servicio y un cliente construido DESDE ESA URL responde
    PING. Borde: URL con puerto inválido o sin puerto → ``ValueError`` SIN
    conectar a ningún servicio.
    """
    host, port = redis_address
    url = f"redis://{host}:{port}/0"
    monkeypatch.setenv(TEST_REDIS_URL_VAR, url)

    assert external_redis_url() == url
    assert parse_redis_url(url) == (host, port)
    assert parse_redis_url(external_redis_url() or "") == (host, port)

    client = redis_async.Redis.from_url(url, decode_responses=True)
    try:
        assert await client.ping() is True  # el Redis real de esa URL responde
    finally:
        await client.aclose()

    # Borde: puerto inválido → ValueError sin conectar (nunca llega a abrir socket).
    with pytest.raises(ValueError):
        parse_redis_url("redis://127.0.0.1:puerto-no-numerico/0")

    # Borde: sin puerto → ValueError propio del fixture, sin conectar.
    with pytest.raises(ValueError, match="URL de Redis inválida"):
        parse_redis_url("redis://127.0.0.1")
