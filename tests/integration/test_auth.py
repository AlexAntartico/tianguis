"""Pruebas de integración de autenticación contra Postgres real (fixture migrado).

Cubre de punta a punta: ``AgentsRepository`` (create/get_by_token_hash),
``hash_token`` (pepper), ``AuthService.authenticate`` (Postgres real), el CLI
``issue_token.main`` (crea la fila, imprime el token una vez) y
``BearerAuthMiddleware`` sobre un app ASGI dummy con ``httpx.ASGITransport``.
"""

from __future__ import annotations

import asyncio
import json
import uuid

import httpx
import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from tianguis.config import get_settings
from tianguis.db.repositories import AgentsRepository
from tianguis.db.session import build_engine
from tianguis.domain.models import Agent
from tianguis.mcp_server import issue_token
from tianguis.mcp_server.auth import (
    AuthService,
    BearerAuthMiddleware,
    get_current_agent,
    hash_token,
    new_agent_token,
)
from tianguis.mcp_server.errors import UNAUTHORIZED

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
