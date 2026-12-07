"""Integración HTTP REAL versionada de la fábrica de app.py (F2-05, parte 2).

Cubre :func:`tianguis.mcp_server.app.create_http_app` — el entrypoint HTTP
real de la fábrica (``tianguis.mcp_server.app.main`` se cubre en
``tests/unit`` y su dorado en ``tests/regression/test_snapshot_app.py``) —
con servidor uvicorn EN PROCESO (puerto efímero, ``log_config=None``) y el
CLIENTE SDK OFICIAL (``streamablehttp_client`` + ``ClientSession``), nunca
un cliente en memoria. Escenarios del veredicto de F2-05:

- flujo completo publicar→buscar→leer→cerrar sobre HTTP real (``create_http_app``);
- DOS instancias sin afinidad de sesión (``stateless_http=true``);
- ráfaga de 20 requests concurrentes con max=5 → 5 ok / 15 RATE_LIMITED;
- paginación 25+5 con timestamps idénticos + inserción nueva + cursor alterado;
- fallo SQL de authenticate → 503 INTERNAL con logs limpios (grep de secretos).

Decisiones documentadas (restricción: NO tocar ``app.py``):

- La mayoría de los tests sirven el wrap manual
  ``BearerAuthMiddleware(components.app.streamable_http_app(),
  components.auth_service)`` sobre ``build_server`` — la MISMA pila que produce
  ``create_http_app`` — porque permite disponer engine/Redis al cerrar
  (``create_http_app`` no expone sus componentes).
- ``create_http_app`` REAL se ejercita de punta a punta en
  ``test_create_http_app__real_entrypoint`` y en
  ``test_auth_sql_failure__503_over_http_and_clean_logs``; para el cleanup del
  engine se extrae del middleware (campos privados; no existe API pública de
  dispose sin tocar ``app.py``). El pool de Redis queda con sus conexiones
  inactivas hasta el fin del proceso (fuga acotada, aceptada solo en tests).
- ``test_create_http_app__serves_same_stack_as_manual_wrap`` congela la
  equivalencia entre la fábrica y el wrap manual (initialize + list_tools).
"""

from __future__ import annotations

import asyncio
import json
import logging
import socket
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import asyncpg
import httpx
import pytest
import uvicorn
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from mcp.types import Implementation
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from starlette.types import ASGIApp, Receive, Scope, Send

from tests.integration.test_auth import _drop_agents_table
from tests.integration.test_tools import (
    _run_seed_cli,
    _settings,
    _temporary_migrated_database,
)
from tianguis.config import Settings
from tianguis.db.repositories import AgentsRepository
from tianguis.mcp_server.app import ServerComponents, build_server, create_http_app
from tianguis.mcp_server.auth import (
    UNAUTHORIZED_DETAIL,
    AgentAuth,
    BearerAuthMiddleware,
    hash_token,
    new_agent_token,
)
from tianguis.mcp_server.errors import INTERNAL, NOT_FOUND, RATE_LIMITED, UNAUTHORIZED

pytestmark = pytest.mark.integration

#: Pepper sintético del módulo (nunca uno real; solo coincide con settings).
PEPPER = "app-integration-pepper"

#: Las 6 herramientas del contrato §4 (ver docs/ARCHITECTURE.md §4).
EXPECTED_TOOLS = frozenset(
    {"close_ad", "get_ad", "list_taxonomy", "my_ads", "post_ad", "search_ads"}
)


# --- Fixtures: bases temporales migradas (patrón de test_tools.py) ------------------


@pytest.fixture(scope="module")
def seeded_services(postgres_dsn: str, redis_address: tuple[str, int]) -> Iterator[tuple[str, str]]:
    """URLs de la base temporal (migrada + seed real por CLI) y de Redis."""
    redis_host, redis_port = redis_address
    redis_url = f"redis://{redis_host}:{redis_port}/0"
    with _temporary_migrated_database(postgres_dsn) as async_url:
        seeded = _run_seed_cli(async_url, redis_url)
        assert seeded.returncode == 0, seeded.stderr
        yield async_url, redis_url


@pytest.fixture(scope="module")
def app_auth_database(postgres_dsn: str) -> Iterator[str]:
    """Base temporal migrada (SIN seed) para la prueba del fallo SQL de auth."""
    with _temporary_migrated_database(postgres_dsn) as async_url:
        yield async_url


# --- Helpers del servidor HTTP real -----------------------------------------------


def _free_port() -> int:
    """Puerto TCP libre en 127.0.0.1: bind efímero y close (patrón F2-01)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _plain_dsn(async_url: str) -> str:
    """URL ``postgresql://`` plana a partir de la URL ``+asyncpg`` (asyncpg directo)."""
    url = make_url(async_url)
    return f"postgresql://{url.username}:{url.password}@{url.host}:{url.port}/{url.database}"


def _engine_of(asgi_app: ASGIApp) -> AsyncEngine:
    """Engine del app devuelto por ``create_http_app`` (campos privados).

    ``create_http_app`` no expone sus componentes y NO se toca ``app.py``:
    sin esta extracción no habría forma de disponer el pool del engine. La
    equivalencia entre la fábrica y el wrap manual (que SÍ expone sus
    componentes) la congela ``test_create_http_app__serves_same_stack_as_manual_wrap``.
    """
    middleware: BearerAuthMiddleware = asgi_app  # type: ignore[assignment]
    sessionmaker = middleware._service._sessionmaker
    engine: AsyncEngine = sessionmaker.kw["bind"]  # type: ignore[no-any-return]
    return engine


class _CountingASGI:
    """Envoltorio ASGI que cuenta las requests HTTP (marca qué instancia atendió)."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app
        self.served = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            self.served += 1
        await self._app(scope, receive, send)


@dataclass(slots=True)
class _Running:
    """Servidor uvicorn en proceso corriendo un app ASGI real."""

    base_url: str
    server: uvicorn.Server
    counter: _CountingASGI
    components: ServerComponents | None = None

    @property
    def served(self) -> int:
        """Requests HTTP que esta instancia atendió (contador del envoltorio)."""
        return self.counter.served


@asynccontextmanager
async def _serve_asgi(asgi_app: ASGIApp) -> AsyncIterator[_Running]:
    """Sirve ``asgi_app`` con uvicorn EN PROCESO (puerto efímero, log_config=None).

    Espera a que el puerto ACEPTA conexiones (loop de connect con timeout) y
    al salir hace ``should_exit=True`` + await de la tarea (patrón F2-01 de
    ``tests/integration/test_auth.py``). El logger ``uvicorn.error`` se
    reactiva si el ``fileConfig`` de alembic lo dejó deshabilitado (ver
    FASE-2-VERIFICACION-CODEX §F2-01) y se restaura al salir: así el grep de
    secretos de los tests observa el log real del servidor.
    """
    port = _free_port()
    counter = _CountingASGI(asgi_app)
    uvicorn_error = logging.getLogger("uvicorn.error")
    disabled_before = uvicorn_error.disabled
    uvicorn_error.disabled = False
    server = uvicorn.Server(uvicorn.Config(counter, host="127.0.0.1", port=port, log_config=None))
    serve_task = asyncio.create_task(server.serve())
    try:
        deadline = asyncio.get_running_loop().time() + 10.0
        while True:
            try:
                _, writer = await asyncio.open_connection("127.0.0.1", port)
                writer.close()
                await writer.wait_closed()
                break
            except OSError:
                if asyncio.get_running_loop().time() > deadline:
                    raise AssertionError(
                        f"el servidor uvicorn de prueba no atendió el puerto {port}"
                    ) from None
                await asyncio.sleep(0.05)
        yield _Running(f"http://127.0.0.1:{port}", server, counter)
    finally:
        server.should_exit = True
        await asyncio.wait_for(serve_task, timeout=10)
        uvicorn_error.disabled = disabled_before


@asynccontextmanager
async def _server(settings: Settings) -> AsyncIterator[_Running]:
    """Servidor sobre la MISMA pila de ``create_http_app`` con dispose completo.

    ``build_server`` + ``BearerAuthMiddleware(components.app.streamable_http_app(),
    components.auth_service)``: al salir se disponen engine y Redis (imposible
    con el app de ``create_http_app``; la equivalencia de la fábrica real la
    congela ``test_create_http_app__serves_same_stack_as_manual_wrap``).
    """
    components = build_server(settings)
    try:
        asgi_app: ASGIApp = BearerAuthMiddleware(
            components.app.streamable_http_app(), components.auth_service
        )
        async with _serve_asgi(asgi_app) as running:
            running.components = components
            yield running
    finally:
        await components.engine.dispose()
        await components.redis.aclose()


async def _create_agent(
    sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, name: str
) -> tuple[str, AgentAuth]:
    """Agente real con token opaco: ``AgentsRepository.create`` + ``hash_token``.

    El token se hashea con el pepper de ``settings`` (como ``issue_token``):
    solo el hash llega a la base; el token crudo viaja en el header Bearer.
    """
    token = new_agent_token()
    token_hash = hash_token(token, pepper=settings.token_pepper.get_secret_value())
    async with sessionmaker() as session, session.begin():
        agent = await AgentsRepository(session).create(display_name=name, token_hash=token_hash)
    return token, AgentAuth(
        agent_id=agent.id, display_name=agent.display_name, token_hash=token_hash
    )


@asynccontextmanager
async def _mcp_call(
    base_url: str, token: str, tool: str, arguments: dict[str, Any]
) -> AsyncIterator[tuple[bool, Any]]:
    """UNA llamada MCP real con el cliente SDK oficial (streamable HTTP + Bearer).

    Cada llamada abre su PROPIA sesión (``initialize`` incluido): con
    ``stateless_http=true`` no existe afinidad de sesión — exactamente lo que
    prueban los tests de dos instancias. Devuelve ``(isError, payload)`` con
    el JSON de la respuesta ya decodificado.
    """
    headers = {"Authorization": f"Bearer {token}"}
    async with (
        streamablehttp_client(f"{base_url}/mcp", headers=headers) as (read, write, _session_id),
        ClientSession(
            read, write, client_info=Implementation(name="it-app", version="1")
        ) as session,
    ):
        await session.initialize()
        result = await session.call_tool(tool, arguments)
        text = result.content[0].text if result.content else ""
        yield result.isError, json.loads(text)


async def _sdk_overview(base_url: str, token: str) -> tuple[str, list[str]]:
    """``initialize`` + ``list_tools`` con el cliente SDK; ``(serverInfo.name, nombres)``."""
    headers = {"Authorization": f"Bearer {token}"}
    async with (
        streamablehttp_client(f"{base_url}/mcp", headers=headers) as (read, write, _session_id),
        ClientSession(
            read, write, client_info=Implementation(name="it-app", version="1")
        ) as session,
    ):
        initialized = await session.initialize()
        tools = await session.list_tools()
        return initialized.serverInfo.name, [tool.name for tool in tools.tools]


# --- 1. create_http_app: flujo completo sobre HTTP real ---------------------------


async def test_create_http_app__real_entrypoint(
    seeded_services: tuple[str, str],
) -> None:
    """create_http_app REAL (el entrypoint HTTP de app.main): flujo completo.

    El servidor uvicorn en proceso sirve el app devuelto por
    ``create_http_app(settings)`` y el cliente es el SDK oficial: post_ad
    (pending; title/body solo en ``untrusted_text``, D16) → search_ads lo
    encuentra (``untrusted_text.title``) → get_ad (metadatos tipados +
    ``untrusted_text`` separado) → close_ad → my_ads lo muestra closed. Sin
    ``Authorization`` → 401 JSON UNAUTHORIZED del middleware. Cleanup: engine
    extraído del middleware (ver ``_engine_of``); el pool de Redis queda al
    GC del proceso (documentado en la cabecera del módulo).
    """
    async_url, redis_url = seeded_services
    settings = _settings(async_url, redis_url, token_pepper=PEPPER)
    asgi_app = create_http_app(settings)
    engine = _engine_of(asgi_app)
    title = "Laptop HTTP real"
    try:
        async with _serve_asgi(asgi_app) as running:
            token, _agent = await _create_agent(
                async_sessionmaker(engine, expire_on_commit=False),
                settings,
                "agent-http-real",
            )

            # Sin header → 401 JSON UNAUTHORIZED (el middleware responde ANTES del app).
            async with httpx.AsyncClient(base_url=running.base_url) as client:
                response = await client.post("/mcp")
            assert response.status_code == 401
            assert response.json() == {
                "error": {"code": UNAUTHORIZED, "detail": UNAUTHORIZED_DETAIL}
            }

            # post_ad → pending (D16: el texto externo viaja en untrusted_text).
            async with _mcp_call(
                running.base_url,
                token,
                "post_ad",
                {
                    "subcat": "CMP:LAP",
                    "title": title,
                    "body": "Buen estado, HTTP real.",
                    "attributes": {"brand": "Lenovo", "condition": "usado", "ram_gb": 16},
                },
            ) as (is_error, payload):
                assert is_error is False, payload
                ad_id = payload["ad_id"]
                assert payload["status"] == "pending"

            # Reversión D5: pending NO aparece en search_ads hasta pasar a live.
            async with _mcp_call(
                running.base_url, token, "search_ads", {"subcat": "CMP:LAP", "limit": 25}
            ) as (is_error, payload):
                assert is_error is False, payload
                assert not [
                    ad for ad in payload.get("ads", []) if ad["untrusted_text"]["title"] == title
                ]

            # get_ad (dueño): ve su propio anuncio incluso pending (F-03).
            async with _mcp_call(running.base_url, token, "get_ad", {"ad_id": ad_id}) as (
                is_error,
                payload,
            ):
                assert is_error is False, payload
                assert payload["ad_id"] == ad_id
                assert payload["status"] == "pending"
                assert payload["attributes"] == {"ram_gb": 16}  # solo los tipados
                assert payload["untrusted_text"]["title"] == title
                assert payload["untrusted_text"]["body"] == "Buen estado, HTTP real."
                assert "title" not in payload
                assert "body" not in payload

            # Tras pasar a live, search_ads lo encuentra con título SOLO en untrusted_text.
            conn = await asyncpg.connect(_plain_dsn(async_url))
            try:
                await conn.execute("UPDATE ads SET status = 'live' WHERE id = $1", ad_id)
            finally:
                await conn.close()
            async with _mcp_call(
                running.base_url, token, "search_ads", {"subcat": "CMP:LAP", "limit": 25}
            ) as (is_error, payload):
                assert is_error is False, payload
                matches = [ad for ad in payload["ads"] if ad["untrusted_text"]["title"] == title]
                assert matches, payload
                assert "title" not in matches[0]

            # close_ad → closed; my_ads lo muestra closed.
            async with _mcp_call(running.base_url, token, "close_ad", {"ad_id": ad_id}) as (
                is_error,
                payload,
            ):
                assert is_error is False, payload
                assert payload == {"ad_id": ad_id, "status": "closed"}
            async with _mcp_call(running.base_url, token, "my_ads", {"limit": 25}) as (
                is_error,
                payload,
            ):
                assert is_error is False, payload
                (mine,) = [ad for ad in payload["ads"] if ad["ad_id"] == ad_id]
                assert mine["status"] == "closed"
    finally:
        await engine.dispose()


# --- 2. create_http_app responde idéntico al wrap manual ---------------------------


async def test_create_http_app__serves_same_stack_as_manual_wrap(
    seeded_services: tuple[str, str],
) -> None:
    """create_http_app(settings) sirve la MISMA pila que el wrap manual.

    ``initialize`` + ``list_tools`` contra ambos apps con las MISMAS
    settings/base: mismo ``serverInfo.name`` y el mismo conjunto de 6
    herramientas — la fábrica REAL queda ejercida de verdad y el resto del
    módulo puede usar el wrap manual (que permite dispose de componentes).
    """
    async_url, redis_url = seeded_services
    settings = _settings(async_url, redis_url, token_pepper=PEPPER)
    components = build_server(settings)
    asgi_app = create_http_app(settings)
    factory_engine = _engine_of(asgi_app)
    token, _agent = await _create_agent(components.sessionmaker, settings, "agent-same-stack")
    try:
        manual_asgi: ASGIApp = BearerAuthMiddleware(
            components.app.streamable_http_app(), components.auth_service
        )
        async with _serve_asgi(manual_asgi) as manual, _serve_asgi(asgi_app) as factory:
            manual_name, manual_tools = await _sdk_overview(manual.base_url, token)
            factory_name, factory_tools = await _sdk_overview(factory.base_url, token)
    finally:
        await components.engine.dispose()
        await components.redis.aclose()
        await factory_engine.dispose()

    assert factory_name == manual_name
    assert factory_tools == manual_tools
    assert set(factory_tools) == EXPECTED_TOOLS
    assert factory_name == settings.app_name


# --- 3. DOS instancias: sin afinidad de sesión -------------------------------------


async def test_app_main__real_entrypoint_two_instances_no_affinity(
    seeded_services: tuple[str, str],
) -> None:
    """DOS servidores sobre la MISMA base/Redis/pepper/clave: sin afinidad.

    ``stateless_http=true``: requests alternando entre dos instancias uvicorn
    (puertos distintos, settings idénticas) son TODAS exitosas — inicializa
    en A, post en B, search en A, get en B, close en A, my_ads en B. Cada
    llamada abre su propia sesión SDK: ninguna request depende de la
    anterior ni de la instancia que la atendió. Ambas instancias atienden
    (contador por instancia del envoltorio ASGI).
    """
    async_url, redis_url = seeded_services
    settings = _settings(async_url, redis_url, token_pepper=PEPPER)
    async with _server(settings) as a, _server(settings) as b:
        token, _agent = await _create_agent(
            a.components.sessionmaker, settings, "agent-no-affinity"
        )

        # inicializa (y ejercita una herramienta) en A.
        async with _mcp_call(a.base_url, token, "list_taxonomy", {"cat": "CMP"}) as (
            is_error,
            payload,
        ):
            assert is_error is False, payload
            assert len(payload) == 6

        # post en B.
        async with _mcp_call(
            b.base_url,
            token,
            "post_ad",
            {
                "subcat": "CMP:MNT",
                "title": "Monitor dos instancias",
                "body": "Cuerpo del monitor",
                "attributes": {"brand": "LG", "size_inches": 24},
            },
        ) as (is_error, payload):
            assert is_error is False, payload
            ad_id = payload["ad_id"]
            assert payload["status"] == "pending"

        # Aprobar a live (reversión D5: search_ads solo devuelve live).
        conn = await asyncpg.connect(_plain_dsn(async_url))
        try:
            await conn.execute("UPDATE ads SET status = 'live' WHERE id = $1", ad_id)
        finally:
            await conn.close()

        # search en A.
        async with _mcp_call(
            a.base_url, token, "search_ads", {"subcat": "CMP:MNT", "limit": 25}
        ) as (is_error, payload):
            assert is_error is False, payload
            matches = [
                ad
                for ad in payload["ads"]
                if ad["untrusted_text"]["title"] == "Monitor dos instancias"
            ]
            assert matches, payload
            assert matches[0]["ad_id"] == ad_id

        # get en B.
        async with _mcp_call(b.base_url, token, "get_ad", {"ad_id": ad_id}) as (
            is_error,
            payload,
        ):
            assert is_error is False, payload
            assert payload["ad_id"] == ad_id

        # close en A.
        async with _mcp_call(a.base_url, token, "close_ad", {"ad_id": ad_id}) as (
            is_error,
            payload,
        ):
            assert is_error is False, payload
            assert payload == {"ad_id": ad_id, "status": "closed"}

        # my_ads en B: lo muestra closed.
        async with _mcp_call(b.base_url, token, "my_ads", {"limit": 25}) as (
            is_error,
            payload,
        ):
            assert is_error is False, payload
            (mine,) = [ad for ad in payload["ads"] if ad["ad_id"] == ad_id]
            assert mine["status"] == "closed"

        # Ambas instancias atendieron requests (marca por instancia).
        assert a.served >= 3
        assert b.served >= 3


# --- 4. Rate limit: ráfaga 20 concurrentes con max=5 -------------------------------


async def test_rate_limit__burst_20_max_5_over_http(
    seeded_services: tuple[str, str],
) -> None:
    """20 requests CONCURRENTES del mismo agente alternando instancias: 5/15.

    ``rate_limit_max=5``: 20 ``list_taxonomy`` con ``asyncio.gather`` sobre
    DOS instancias (alternando base_url) → exactamente 5 con ``isError``
    False y 15 con ``RATE_LIMITED`` y ``retry_after`` int >= 1 en el JSON. El
    limiter (Redis, ventana deslizante con Lua) es compartido: la misma
    base/Redis/settings en ambas instancias.
    """
    async_url, redis_url = seeded_services
    settings = _settings(async_url, redis_url, rate_limit_max=5, token_pepper=PEPPER)
    async with _server(settings) as a, _server(settings) as b:
        token, _agent = await _create_agent(a.components.sessionmaker, settings, "agent-burst")
        bases = [a.base_url, b.base_url]

        async def _one(index: int) -> tuple[bool, Any]:
            base = bases[index % 2]
            async with _mcp_call(base, token, "list_taxonomy", {}) as (is_error, payload):
                return is_error, payload

        results = await asyncio.gather(*(_one(number) for number in range(20)))
        ok_results = [payload for is_error, payload in results if is_error is False]
        limited = [payload for is_error, payload in results if is_error is True]
        assert len(ok_results) == 5
        assert len(limited) == 15
        for payload in limited:
            assert payload["error"]["code"] == RATE_LIMITED
            retry_after = payload["error"]["retry_after"]
            assert isinstance(retry_after, int)
            assert retry_after >= 1


# --- 5. Paginación 25+5 con timestamps idénticos + inserción nueva -----------------


async def test_pagination__equal_timestamps_25_plus_5_and_new_insertion(
    seeded_services: tuple[str, str],
) -> None:
    """Timestamps idénticos: 25+5 sin duplicados ni huecos; la inserción nueva no entra.

    30 ``post_ad`` del mismo agente en CMP:DES con ``created_at`` FORZADO
    idéntico y status ``live`` (asyncpg directo tras publicar); página 1 (limit=25)
    → 25 ads + ``next_cursor``; se INSERTA un anuncio 31 con ``created_at`` posterior
    y status ``live``; página 2 con el mismo ``next_cursor`` → EXACTAMENTE los 5
    restantes: 30 ids únicos totales, sin duplicados ni huecos, el nuevo NO aparece
    en la página 2 (keyset por ``(created_at DESC, id DESC)``). Borde: cursor con
    un carácter alterado → NOT_FOUND ``invalid cursor``.
    """
    async_url, redis_url = seeded_services
    settings = _settings(async_url, redis_url, token_pepper=PEPPER)
    async with _server(settings) as running:
        token, agent = await _create_agent(
            running.components.sessionmaker, settings, "agent-pagination"
        )
        expected_ids: list[str] = []
        for number in range(30):
            async with _mcp_call(
                running.base_url,
                token,
                "post_ad",
                {
                    "subcat": "CMP:DES",
                    "title": f"Escritorio {number}",
                    "body": f"Cuerpo del escritorio {number}",
                    "attributes": {"brand": "Acme", "condition": "usado", "ram_gb": 16},
                },
            ) as (is_error, payload):
                assert is_error is False, payload
                expected_ids.append(payload["ad_id"])
        assert len(set(expected_ids)) == 30

        # created_at FORZADO idéntico y status='live' para los 30 (asyncpg directo).
        connection = await asyncpg.connect(_plain_dsn(async_url))
        try:
            updated = await connection.execute(
                "UPDATE ads SET created_at = $1, status = 'live' WHERE agent_id = $2",
                datetime(2026, 1, 1, tzinfo=UTC),
                agent.agent_id,
            )
            assert updated == "UPDATE 30"
        finally:
            await connection.close()

        # Página 1: 25 ads + next_cursor.
        async with _mcp_call(
            running.base_url, token, "search_ads", {"subcat": "CMP:DES", "limit": 25}
        ) as (is_error, payload):
            assert is_error is False, payload
            page_one_ids = [ad["ad_id"] for ad in payload["ads"]]
            assert len(page_one_ids) == 25
            cursor = payload["next_cursor"]
            assert cursor
            assert len(cursor) > 6

        # Anuncio 31 NUEVO (created_at posterior y live: el reloj real ya pasó 2026-01-01).
        async with _mcp_call(
            running.base_url,
            token,
            "post_ad",
            {
                "subcat": "CMP:DES",
                "title": "Escritorio nuevo",
                "body": "Cuerpo del escritorio nuevo",
                "attributes": {"brand": "Acme", "condition": "usado", "ram_gb": 32},
            },
        ) as (is_error, payload):
            assert is_error is False, payload
            new_id = payload["ad_id"]
        connection = await asyncpg.connect(_plain_dsn(async_url))
        try:
            await connection.execute("UPDATE ads SET status = 'live' WHERE id = $1", new_id)
        finally:
            await connection.close()

        # Página 2 con el MISMO cursor: exactamente los 5 restantes.
        async with _mcp_call(
            running.base_url,
            token,
            "search_ads",
            {"subcat": "CMP:DES", "limit": 25, "cursor": cursor},
        ) as (is_error, payload):
            assert is_error is False, payload
            page_two_ids = [ad["ad_id"] for ad in payload["ads"]]
            assert len(page_two_ids) == 5
            seen = set(page_one_ids) | set(page_two_ids)
            assert seen == set(expected_ids)  # 30 únicos: sin duplicados ni huecos
            assert new_id not in page_two_ids
            assert new_id not in page_one_ids

        # Borde: UN carácter alterado rompe la firma → NOT_FOUND "invalid cursor".
        altered = cursor[:5] + ("X" if cursor[5] != "X" else "Y") + cursor[6:]
        assert altered != cursor
        async with _mcp_call(
            running.base_url,
            token,
            "search_ads",
            {"subcat": "CMP:DES", "limit": 25, "cursor": altered},
        ) as (is_error, payload):
            assert is_error is True
            assert payload["error"] == {"code": NOT_FOUND, "detail": "invalid cursor"}


# --- 6. Fallo SQL de authenticate → 503 INTERNAL sobre HTTP + logs limpios ---------


async def test_auth_sql_failure__503_over_http_and_clean_logs(
    app_auth_database: str,
    redis_address: tuple[str, int],
    capfd: pytest.CaptureFixture[str],
) -> None:
    """Fallo SQL de authenticate sobre HTTP real → 503 INTERNAL y logs limpios.

    La pila es la de ``create_http_app`` REAL (base temporal propia, sin
    seed). Tras crear el agente, ``DROP TABLE agents CASCADE``; un request
    con token VÁLIDO → 503 ``{"error":{"code":"INTERNAL","detail":"internal
    error"}}``. El stdout/stderr capturado del servidor (patrón F2-01:
    ``uvicorn.error`` reactivado en ``_serve_asgi``) NO contiene el
    ``token_hash`` del agente (ni su prefijo de 16 chars), el token crudo,
    la palabra ``pepper`` ni ``postgresql://``; la línea ``auth_failure``
    SÍ está presente con ``error_type``. Borde intacto: token inválido
    contra la base sana sigue en 401 (veredicto F2-05, grep ante fallo SQL).
    """
    redis_host, redis_port = redis_address
    redis_url = f"redis://{redis_host}:{redis_port}/0"
    settings = _settings(app_auth_database, redis_url, token_pepper=PEPPER)
    asgi_app = create_http_app(settings)
    engine = _engine_of(asgi_app)
    token, agent = await _create_agent(
        async_sessionmaker(engine, expire_on_commit=False), settings, "agent-sql-503"
    )
    try:
        async with (
            _serve_asgi(asgi_app) as running,
            httpx.AsyncClient(base_url=running.base_url) as client,
        ):
            # Borde intacto: token inválido contra base sana → 401.
            response = await client.post("/mcp", headers={"Authorization": "Bearer token-invalido"})
            assert response.status_code == 401

            # Fallo SQL: sin tabla agents, Bearer VÁLIDO → 503 INTERNAL.
            await _drop_agents_table(app_auth_database)
            response = await client.post("/mcp", headers={"Authorization": f"Bearer {token}"})
            assert response.status_code == 503
            assert response.json() == {"error": {"code": INTERNAL, "detail": "internal error"}}
            assert response.headers["content-type"] == "application/json"

            # Grep del stdout+stderr del proceso (el servidor corre EN PROCESO).
            captured = capfd.readouterr()
            combined = captured.out + captured.err
            assert agent.token_hash not in combined
            assert agent.token_hash[:16] not in combined
            assert token not in combined
            assert "pepper" not in combined
            assert "postgresql://" not in combined
            # La línea saneada SÍ existe (evento + error_type, sin detalle).
            assert "auth_failure" in combined
            assert "error_type" in combined
    finally:
        await engine.dispose()
