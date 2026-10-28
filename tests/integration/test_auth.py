"""Pruebas de integración de autenticación contra Postgres real (fixture migrado).

Cubre de punta a punta: ``AgentsRepository`` (create/get_by_token_hash),
``hash_token`` (pepper), ``AuthService.authenticate`` (Postgres real), el CLI
``issue_token.main`` (crea la fila, imprime el token una vez) y
``BearerAuthMiddleware`` sobre un app ASGI dummy con ``httpx.ASGITransport``.

F2-01 añade ``test_authenticate__sql_failure_never_logs_hash``: servidor
uvicorn EN PROCESO sobre ``build_server`` real, base temporal migrada (patrón
de ``test_tools.py``/``test_cache.py``) y ``DROP TABLE agents`` para inducir
el fallo SQL; stdout/stderr capturados no deben contener hash/DSN/pepper.
"""

from __future__ import annotations

import asyncio
import json
import logging
import socket
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import asyncpg
import httpx
import pytest
import uvicorn
from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import delete, select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from tianguis.config import Settings, get_settings
from tianguis.db.repositories import AgentsRepository
from tianguis.db.session import build_engine
from tianguis.domain.models import Agent
from tianguis.mcp_server import issue_token
from tianguis.mcp_server.app import build_server
from tianguis.mcp_server.auth import (
    UNAUTHORIZED_DETAIL,
    AuthService,
    BearerAuthMiddleware,
    get_current_agent,
    hash_token,
    new_agent_token,
)
from tianguis.mcp_server.errors import INTERNAL, UNAUTHORIZED

pytestmark = pytest.mark.integration

PEPPER = "pepper-integration-test"


# --- Helpers -------------------------------------------------------------------


async def _create_agent_committed(
    engine: AsyncEngine, *, display_name: str, token_hash: str, status: str = "active"
) -> Agent:
    """Crea un agente con transacción propia (commit) sobre el Postgres real."""
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        agent = await AgentsRepository(session).create(
            display_name=display_name, token_hash=token_hash
        )
        if status != "active":
            agent.status = status
    return agent


async def _delete_agents_committed(engine: AsyncEngine, *agent_ids: uuid.UUID) -> None:
    """Borra filas de agentes con transacción propia (limpieza del test)."""
    maker = async_sessionmaker(engine)
    async with maker() as session, session.begin():
        await session.execute(delete(Agent).where(Agent.id.in_(agent_ids)))


def _unique_name() -> str:
    """Nombre único por test (evita choques con datos persistentes)."""
    return f"agente-{uuid.uuid4().hex[:12]}"


# --- AgentsRepository ----------------------------------------------------------


async def test_agents_repository__create_and_get_by_token_hash_real_postgres(
    db_engine: AsyncEngine,
) -> None:
    """AgentsRepository.create guarda el hash y get_by_token_hash lo resuelve."""
    token = new_agent_token()
    token_hash = hash_token(token, pepper=PEPPER)
    name = _unique_name()

    created = await _create_agent_committed(db_engine, display_name=name, token_hash=token_hash)
    try:
        assert created.id is not None
        assert created.status == "active"  # default de la fila
        assert created.token_hash == token_hash

        maker = async_sessionmaker(db_engine, expire_on_commit=False)
        async with maker() as session:
            found = await AgentsRepository(session).get_by_token_hash(token_hash)
        assert found is not None
        assert found.id == created.id
        assert found.display_name == name
    finally:
        await _delete_agents_committed(db_engine, created.id)


async def test_agents_repository__get_by_token_hash_missing_returns_none(
    db_engine: AsyncEngine,
) -> None:
    """AgentsRepository.get_by_token_hash devuelve None si el hash no existe."""
    maker = async_sessionmaker(db_engine)
    async with maker() as session:
        found = await AgentsRepository(session).get_by_token_hash("f" * 64)
    assert found is None


# --- hash_token ----------------------------------------------------------------


def test_hash_token__same_token_changes_with_pepper() -> None:
    """El hash del mismo token cambia con pepper distinto (64 hex cada uno)."""
    token = new_agent_token()
    hash_a = hash_token(token, pepper="pepper-a")
    hash_b = hash_token(token, pepper="pepper-b")
    assert hash_a != hash_b
    assert len(hash_a) == 64
    assert len(hash_b) == 64


# --- AuthService.authenticate --------------------------------------------------


async def test_auth_service_authenticate__resolves_agent_from_real_postgres(
    db_engine: AsyncEngine,
) -> None:
    """AuthService.authenticate resuelve el agente contra Postgres real."""
    token = new_agent_token()
    token_hash = hash_token(token, pepper=PEPPER)
    name = _unique_name()

    created = await _create_agent_committed(db_engine, display_name=name, token_hash=token_hash)
    try:
        service = AuthService(async_sessionmaker(db_engine), pepper=PEPPER)
        auth = await service.authenticate(token)
        assert auth is not None
        assert auth.agent_id == created.id
        assert auth.display_name == name
        assert auth.token_hash == token_hash
    finally:
        await _delete_agents_committed(db_engine, created.id)


async def test_auth_service_authenticate__wrong_pepper_or_token_returns_none(
    db_engine: AsyncEngine,
) -> None:
    """Token inexistente o pepper distinto → None contra Postgres real."""
    token = new_agent_token()
    token_hash = hash_token(token, pepper=PEPPER)
    name = _unique_name()

    created = await _create_agent_committed(db_engine, display_name=name, token_hash=token_hash)
    try:
        service = AuthService(async_sessionmaker(db_engine), pepper="pepper-otro")
        assert await service.authenticate(token) is None

        service_ok = AuthService(async_sessionmaker(db_engine), pepper=PEPPER)
        assert await service_ok.authenticate("token-que-no-existe") is None
    finally:
        await _delete_agents_committed(db_engine, created.id)


async def test_auth_service_authenticate__inactive_agent_returns_none(
    db_engine: AsyncEngine,
) -> None:
    """Un agente con status != 'active' no autentica contra Postgres real."""
    token = new_agent_token()
    token_hash = hash_token(token, pepper=PEPPER)
    name = _unique_name()

    created = await _create_agent_committed(
        db_engine, display_name=name, token_hash=token_hash, status="suspended"
    )
    try:
        service = AuthService(async_sessionmaker(db_engine), pepper=PEPPER)
        assert await service.authenticate(token) is None
    finally:
        await _delete_agents_committed(db_engine, created.id)


# --- CLI issue_token -------------------------------------------------------------


def test_issue_token_main__creates_row_and_prints_token_once(
    capsys: pytest.CaptureFixture[str], migrated_database: str, db_engine: AsyncEngine
) -> None:
    """issue_token.main crea la fila (solo token_hash) e imprime el token una vez."""
    name = _unique_name()
    rc = issue_token.main(["--display-name", name, "--dsn", migrated_database])
    assert rc == 0

    out = capsys.readouterr().out
    lines = out.splitlines()
    keys = [line.split(":", 1)[0] for line in lines]
    assert keys == ["agente_creado", "agent_id", "agent_token"]
    assert lines[0] == f"agente_creado: {name}"
    token = lines[2].split(":", 1)[1].split()[0]

    async def _verify_and_cleanup() -> None:
        engine = build_engine(migrated_database)
        try:
            maker = async_sessionmaker(engine, expire_on_commit=False)
            async with maker() as session:
                result = await session.execute(select(Agent).where(Agent.display_name == name))
                row = result.scalar_one()
                pepper = get_settings().token_pepper.get_secret_value()
                # guarda SOLO el hash; el token crudo nunca llega a la DB
                assert row.token_hash == hash_token(token, pepper=pepper)
                assert row.token_hash != token
                assert row.status == "active"
                await session.execute(delete(Agent).where(Agent.id == row.id))
                await session.commit()
        finally:
            await engine.dispose()

    asyncio.run(_verify_and_cleanup())


def test_issue_token_main__missing_display_name_fails_clean(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Sin --display-name: mensaje corto a stderr y código 1, sin traceback."""
    rc = issue_token.main([])
    assert rc == 1
    captured = capsys.readouterr()
    assert "--display-name" in captured.err
    assert "Traceback" not in captured.err


def test_issue_token_main__unreachable_dsn_fails_clean(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """DSN inalcanzable: mensaje corto a stderr y código 1, sin traceback."""
    rc = issue_token.main(["--display-name", "x", "--dsn", "postgresql+asyncpg://nohost:1/nodb"])
    assert rc == 1
    captured = capsys.readouterr()
    assert captured.err.startswith("error:")
    assert "Traceback" not in captured.err
    # nunca se imprime el token cuando falla
    assert "agent_token" not in captured.out


# --- Middleware sobre HTTP real (httpx.ASGITransport) ---------------------------


async def _dummy_app(scope: dict, receive: object, send: object) -> None:
    """App ASGI dummy: responde 200 con el nombre del agente autenticado."""
    agent = get_current_agent()
    body = json.dumps({"ok": True, "agent": agent.display_name if agent else None}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", b"application/json")],
        }
    )
    await send({"type": "http.response.body", "body": body})


async def test_bearer_auth_middleware__httpx_end_to_end(
    db_engine: AsyncEngine,
) -> None:
    """Sin Authorization → 401 UNAUTHORIZED; Bearer válido → 200; inválido → 401."""
    token = new_agent_token()
    token_hash = hash_token(token, pepper=PEPPER)
    name = _unique_name()

    created = await _create_agent_committed(db_engine, display_name=name, token_hash=token_hash)
    try:
        service = AuthService(async_sessionmaker(db_engine), pepper=PEPPER)
        app = BearerAuthMiddleware(_dummy_app, service)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # GET sin Authorization → 401 con el JSON de error exacto
            response = await client.get("/")
            assert response.status_code == 401
            assert response.json() == {
                "error": {"code": UNAUTHORIZED, "detail": "missing or invalid agent token"}
            }
            assert response.headers["content-type"] == "application/json"

            # Bearer válido → el dummy responde 200 con el agente visible
            response = await client.get("/", headers={"Authorization": f"Bearer {token}"})
            assert response.status_code == 200
            assert response.json() == {"ok": True, "agent": name}

            # Bearer inválido → 401
            response = await client.get("/", headers={"Authorization": "Bearer no-existe"})
            assert response.status_code == 401
            assert response.json()["error"]["code"] == UNAUTHORIZED
    finally:
        await _delete_agents_committed(db_engine, created.id)


# --- F2-01: fallo SQL de authenticate no expone hash/DSN en logs ----------------
#
# Patrón de base temporal migrada de tests/integration/test_tools.py y
# test_cache.py: base efímera con ``alembic upgrade head``, destruida al salir.


REPO_ROOT = Path(__file__).resolve().parents[2]


def _temporary_database_urls(postgres_dsn: str, name: str) -> tuple[str, str]:
    """URLs (asyncpg y plana) de una base temporal a partir del DSN del contenedor."""
    url = make_url(postgres_dsn)
    plain = f"postgresql://{url.username}:{url.password}@{url.host}:{url.port}/{name}"
    async_url = f"postgresql+asyncpg://{url.username}:{url.password}@{url.host}:{url.port}/{name}"
    return async_url, plain


async def _create_database(postgres_dsn: str, name: str) -> None:
    connection = await asyncpg.connect(postgres_dsn)
    try:
        await connection.execute(f'CREATE DATABASE "{name}"')
    finally:
        await connection.close()


async def _drop_database(postgres_dsn: str, name: str) -> None:
    connection = await asyncpg.connect(postgres_dsn)
    try:
        await connection.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = $1 AND pid <> pg_backend_pid()",
            name,
        )
        await connection.execute(f'DROP DATABASE IF EXISTS "{name}"')
    finally:
        await connection.close()


def _upgrade_database(dsn: str) -> None:
    config = AlembicConfig(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", dsn.replace("%", "%%"))
    command.upgrade(config, "head")


@contextmanager
def _temporary_migrated_database(postgres_dsn: str) -> Iterator[str]:
    """Base temporal migrada; se destruye al salir."""
    name = f"tianguis_auth_{uuid.uuid4().hex[:12]}"
    async_url, _plain_url = _temporary_database_urls(postgres_dsn, name)
    asyncio.run(_create_database(postgres_dsn, name))
    try:
        _upgrade_database(async_url)
        yield async_url
    finally:
        asyncio.run(_drop_database(postgres_dsn, name))


@pytest.fixture(scope="module")
def auth_database(postgres_dsn: str) -> Iterator[str]:
    """Base temporal migrada para las pruebas HTTP reales de auth (F2-01)."""
    with _temporary_migrated_database(postgres_dsn) as async_url:
        yield async_url


async def _drop_agents_table(async_url: str) -> None:
    """``DROP TABLE agents CASCADE`` (asyncpg directo) para inducir el fallo F2-01."""
    url = make_url(async_url)
    plain = f"postgresql://{url.username}:{url.password}@{url.host}:{url.port}/{url.database}"
    connection = await asyncpg.connect(plain)
    try:
        await connection.execute("DROP TABLE agents CASCADE")
    finally:
        await connection.close()


def _free_port() -> int:
    """Puerto TCP libre en 127.0.0.1: bind efímero y close."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def test_authenticate__sql_failure_never_logs_hash(
    auth_database: str,
    redis_address: tuple[str, int],
    capfd: pytest.CaptureFixture[str],
) -> None:
    """F2-01: ``DROP TABLE agents`` + Bearer válido → 503 INTERNAL y log saneado.

    Servicios reales: base temporal migrada, agente creado con
    ``AgentsRepository.create`` y servidor uvicorn EN PROCESO construido sobre
    ``build_server`` real (importar app.py no es modificarlo). Tras el DROP, un
    fallo SQL en ``authenticate`` responde 503 con el JSON exacto de INTERNAL y
    el stdout/stderr capturados NO contienen el ``token_hash`` (ni su prefijo
    de 16 chars), el token crudo, la palabra ``pepper`` ni ``postgresql://``.
    Borde intacto: token inválido contra la base sana sigue en 401.
    """
    redis_host, redis_port = redis_address
    settings = Settings(
        _env_file=None,
        database_url=auth_database,
        redis_url=f"redis://{redis_host}:{redis_port}/0",
        cursor_signing_key="integration-cursor-key",
        token_pepper=PEPPER,
    )
    components = build_server(settings)
    try:
        # agente real en la base temporal (solo se guarda su token_hash)
        token = new_agent_token()
        token_hash = hash_token(token, pepper=PEPPER)
        created = await _create_agent_committed(
            components.engine, display_name=_unique_name(), token_hash=token_hash
        )
        assert created.token_hash == token_hash

        # middleware real alrededor del app Streamable HTTP real de la fábrica
        asgi_app = BearerAuthMiddleware(
            components.app.streamable_http_app(), components.auth_service
        )
        # ``alembic upgrade`` (fixture) corre ``fileConfig`` con
        # ``disable_existing_loggers=True``, lo que deja DESHABILITADO el
        # logger ``uvicorn.error`` creado al importar uvicorn. Un servidor de
        # producción no lo tiene deshabilitado (ahí sí se ve el traceback del
        # bug; ver FASE-2-VERIFICACION-CODEX §F2-01): se reactiva para que el
        # grep del PASO 3 observe el log real del servidor.
        uvicorn_error = logging.getLogger("uvicorn.error")
        disabled_before = uvicorn_error.disabled
        uvicorn_error.disabled = False
        port = _free_port()
        server = uvicorn.Server(
            uvicorn.Config(asgi_app, host="127.0.0.1", port=port, log_config=None)
        )
        serve_task = asyncio.create_task(server.serve())
        try:
            for _ in range(200):  # hasta 10 s esperando el arranque
                if server.started:
                    break
                await asyncio.sleep(0.05)
            assert server.started, "el servidor uvicorn de prueba no arrancó"

            base_url = f"http://127.0.0.1:{port}"
            async with httpx.AsyncClient(base_url=base_url) as client:
                # PASO 1 — borde 401 intacto: token INVÁLIDO contra base sana.
                response = await client.post(
                    "/mcp/", headers={"Authorization": "Bearer token-invalido"}
                )
                assert response.status_code == 401
                assert response.json() == {
                    "error": {"code": UNAUTHORIZED, "detail": UNAUTHORIZED_DETAIL}
                }

                # PASO 2 — bug F2-01: sin tabla agents, Bearer VÁLIDO → 503.
                await _drop_agents_table(auth_database)
                response = await client.post("/mcp/", headers={"Authorization": f"Bearer {token}"})
                assert response.status_code == 503
                assert response.json() == {"error": {"code": INTERNAL, "detail": "internal error"}}
                assert response.headers["content-type"] == "application/json"

                # PASO 3 — grep del stdout+stderr capturado del proceso.
                captured = capfd.readouterr()
                combined = captured.out + captured.err
                assert token_hash not in combined
                assert token_hash[:16] not in combined
                assert token not in combined
                assert "pepper" not in combined
                assert "postgresql://" not in combined
                # la línea saneada SÍ existe (evento + error_type)
                assert "auth_failure" in combined
                assert "error_type" in combined
        finally:
            server.should_exit = True
            await asyncio.wait_for(serve_task, timeout=10)
            uvicorn_error.disabled = disabled_before
    finally:
        await components.engine.dispose()
        await components.redis.aclose()
