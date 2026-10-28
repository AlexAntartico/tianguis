"""Regresión/snapshots de autenticación (FASE-2-PLAN D1/D2).

Congela: (1) el JSON del 401 del ``BearerAuthMiddleware`` (estructura y
código), (2) la FORMA de la salida del CLI ``issue_token`` (solo claves de las
líneas y formato del token; NUNCA un token real), (3) el payload de
``TianguisError(UNAUTHORIZED)``. Sin red ni DB.

F2-01 añade ``test_authenticate__failure_response_and_logs_golden``: dorado
del 503 INTERNAL del middleware y de su línea de log saneada.
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from typing import Any

import pytest
from syrupy.assertion import SnapshotAssertion

from tests.support import canonical_json
from tianguis.config import Settings
from tianguis.domain.models import Agent
from tianguis.logging import configure_logging
from tianguis.mcp_server import issue_token
from tianguis.mcp_server.auth import (
    AgentAuth,
    AuthService,
    BearerAuthMiddleware,
    _current_agent,
    get_current_agent,
    hash_token,
    set_current_agent,
    verify_token_hash,
)
from tianguis.mcp_server.errors import UNAUTHORIZED, TianguisError

pytestmark = pytest.mark.regression

#: Formato del token opaco: ``secrets.token_urlsafe(32)`` → 43 chars base64url.
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")


class _RejectingService(AuthService):
    """AuthService falso que rechaza todo (congela el 401 sin DB)."""

    def __init__(self) -> None:
        # El sessionmaker jamás se usa: authenticate está sobrescrito.
        from sqlalchemy.ext.asyncio import async_sessionmaker

        super().__init__(async_sessionmaker(), pepper="sin-uso")

    async def authenticate(self, token: str) -> AgentAuth | None:
        return None


def _invoke_middleware(headers: list[tuple[bytes, bytes]]) -> list[dict[str, Any]]:
    """Llama al middleware (con servicio que rechaza) y devuelve los send()."""

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def app(scope: Any, receive: Any, send: Any) -> None:  # pragma: no cover
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    middleware = BearerAuthMiddleware(app, service=_RejectingService())
    scope: dict[str, Any] = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": headers,
    }
    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    asyncio.run(middleware(scope, receive, send))
    return sent


def test_bearer_auth_middleware__unauthorized_401_json_snapshot(
    snapshot: SnapshotAssertion,
) -> None:
    """Congela el JSON exacto del 401 del middleware (estructura y código)."""
    sent = _invoke_middleware([(b"authorization", b"Bearer invalido")])
    headers = dict(sent[0]["headers"])
    observable = {
        "status": sent[0]["status"],
        "content_type": headers[b"content-type"].decode("ascii"),
        "body": json.loads(sent[1]["body"]),
    }
    assert observable["status"] == 401
    assert observable["body"]["error"]["code"] == UNAUTHORIZED
    assert canonical_json(observable) == snapshot


def test_bearer_auth_middleware__missing_header_same_401_snapshot(
    snapshot: SnapshotAssertion,
) -> None:
    """Sin header Authorization el 401 es idéntico (mismo snapshot)."""
    sent = _invoke_middleware([])
    headers = dict(sent[0]["headers"])
    observable = {
        "status": sent[0]["status"],
        "content_type": headers[b"content-type"].decode("ascii"),
        "body": json.loads(sent[1]["body"]),
    }
    assert canonical_json(observable) == snapshot


def test_issue_token_main__stdout_shape_snapshot(
    snapshot: SnapshotAssertion,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Congela la FORMA de la salida del CLI (claves de líneas y token válido).

    El token real NO se congela: solo se verifica que matchea
    ``^[A-Za-z0-9_-]{43}$``. El UUID de agente es determinista (uuid5).
    """
    fixed_id = uuid.uuid5(uuid.NAMESPACE_DNS, "tianguis-regression-issue-token")

    async def fake_create(dsn: str, display_name: str, token_hash: str) -> Agent:
        return Agent(id=fixed_id, display_name=display_name, token_hash=token_hash)

    monkeypatch.setattr(issue_token, "_create_agent_in_db", fake_create)

    rc = issue_token.main(["--display-name", "snap-agent"])
    assert rc == 0

    out = capsys.readouterr().out
    lines = out.splitlines()
    assert len(lines) == 3
    keys = [line.split(":", 1)[0] for line in lines]
    token_value = lines[2].split(":", 1)[1].split()[0]

    observable = {
        "line_keys": keys,
        "agente_creado_value": lines[0].split(":", 1)[1].strip(),
        "agent_id_value": lines[1].split(":", 1)[1].strip(),
        "token_matches_urlsafe43": bool(TOKEN_PATTERN.fullmatch(token_value)),
        "token_never_stored": "token_hash" not in out,
    }
    assert observable["line_keys"] == ["agente_creado", "agent_id", "agent_token"]
    assert observable["token_matches_urlsafe43"] is True
    assert canonical_json(observable) == snapshot


def test_tianguis_error_unauthorized__payload_snapshot(
    snapshot: SnapshotAssertion,
) -> None:
    """Congela el payload de ``TianguisError(UNAUTHORIZED)`` (con y sin detail)."""
    with_detail = TianguisError(UNAUTHORIZED, "missing or invalid agent token")
    without_detail = TianguisError(UNAUTHORIZED)
    observable = {
        "with_detail": with_detail.payload,
        "without_detail": without_detail.payload,
        "code": with_detail.code,
    }
    assert canonical_json(observable) == snapshot


# --- F2-01: dorado del 503 INTERNAL y la línea de log saneada --------------------


class _ExplodingService(AuthService):
    """AuthService falso determinista: ``authenticate`` siempre lanza (F2-01).

    La excepción sintética contiene SQL con un ``token_hash`` falso y un DSN
    falso: nada de eso puede escapar a la respuesta ni a la línea de log.
    """

    def __init__(self, exc: Exception) -> None:
        self._exc = exc
        # El sessionmaker jamás se usa: authenticate está sobrescrito.
        from sqlalchemy.ext.asyncio import async_sessionmaker

        super().__init__(async_sessionmaker(), pepper="sin-uso")

    async def authenticate(self, token: str) -> AgentAuth | None:
        raise self._exc


def _invoke_middleware_with_service(
    service: AuthService, headers: list[tuple[bytes, bytes]]
) -> list[dict[str, Any]]:
    """Llama al middleware con el servicio dado y devuelve los send()."""

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def app(scope: Any, receive: Any, send: Any) -> None:  # pragma: no cover
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    middleware = BearerAuthMiddleware(app, service=service)
    scope: dict[str, Any] = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": headers,
    }
    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    asyncio.run(middleware(scope, receive, send))
    return sent


def test_authenticate__failure_response_and_logs_golden(
    snapshot: SnapshotAssertion,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F2-01: congela el 503 INTERNAL y la línea de log saneada del middleware.

    Con el MISMO fallo controlado del unit (``RuntimeError`` determinista con
    SQL y hash sintéticos), congela (a) el JSON exacto de la respuesta 503 y
    (b) la línea de log saneada parseada como JSON con ``timestamp``
    normalizado a ``"<ts>"``. El dorado NO contiene ``deadbeef``, ``select``,
    ``token_hash`` como valor ni traceback.
    """
    configure_logging(Settings(_env_file=None))
    fake_hash = "deadbeef" * 8
    exc = RuntimeError(
        f"select * from agents where token_hash = {fake_hash} (dsn=postgresql://u:p@h/db)"  # noqa: S608 (sintético, no se ejecuta)
    )
    sent = _invoke_middleware_with_service(
        _ExplodingService(exc), [(b"authorization", b"Bearer token-f2-01")]
    )

    headers = dict(sent[0]["headers"])
    response_observable = {
        "status": sent[0]["status"],
        "content_type": headers[b"content-type"].decode("ascii"),
        "body": json.loads(sent[1]["body"]),
    }
    # la línea de log del middleware: UNA línea JSON con timestamp volátil
    log_line = capsys.readouterr().out.strip()
    log_observable = json.loads(log_line)
    log_observable["timestamp"] = "<ts>"  # único campo volátil de la línea

    observable = {"response": response_observable, "log_line": log_observable}
    golden = canonical_json(observable)
    for forbidden in ("deadbeef", "select", "token_hash", "Traceback", "postgresql://"):
        assert forbidden not in golden

    assert golden == snapshot


# --- F2-05: dorados de verify_token_hash, get_current_agent, AuthService ----------


class _LookupResult:
    """Resultado fake de ``execute`` para ``get_by_token_hash`` (``scalars().first()``)."""

    def __init__(self, agent: Agent | None) -> None:
        self._agent = agent

    def scalars(self) -> _LookupResult:
        return self

    def first(self) -> Agent | None:
        return self._agent


class _LookupSession:
    """Sesión fake determinista: resuelve ``Agent`` por el ``token_hash`` del SELECT real."""

    def __init__(self, agents_by_hash: dict[str, Agent]) -> None:
        self._agents = agents_by_hash

    async def execute(self, stmt: Any) -> _LookupResult:
        return _LookupResult(self._agents.get(stmt.whereclause.right.value))


class _LookupSessionMaker:
    """Sessionmaker fake: ``maker()`` → contexto async con la sesión dada."""

    def __init__(self, session: _LookupSession) -> None:
        self._ctx = _LookupSessionContext(session)

    def __call__(self) -> _LookupSessionContext:
        return self._ctx


class _LookupSessionContext:
    """Context manager async que devuelve una sesión fija."""

    def __init__(self, session: _LookupSession) -> None:
        self._session = session

    async def __aenter__(self) -> _LookupSession:
        return self._session

    async def __aexit__(self, *exc: object) -> None:
        return None


def _golden_agent(token_hash: str, *, status: str, display_name: str) -> Agent:
    """Agente fijo determinista (id literal, sin DB)."""
    return Agent(
        id=uuid.UUID("44444444-4444-4444-8444-444444444444"),
        token_hash=token_hash,
        display_name=display_name,
        status=status,
        created_at=None,
    )


def test_verify_token_hash__observable_golden(snapshot: SnapshotAssertion) -> None:
    """Cubre ``verify_token_hash``: tabla dorada de pares iguales/distintos y pepper.

    Con token, pepper y sus variantes sintéticas: el hash calculado con el
    MISMO pepper/token da ``True``; token distinto o pepper distinto dan
    ``False`` (el hash computado ya no coincide con el almacenado).
    """
    token, other_token = "token-regresion", "token-otro"
    pepper, other_pepper = "pepper-regresion", "pepper-otro"
    stored = hash_token(token, pepper=pepper)

    table = {
        "same_token_same_pepper": verify_token_hash(stored, hash_token(token, pepper=pepper)),
        "other_token": verify_token_hash(stored, hash_token(other_token, pepper=pepper)),
        "other_pepper": verify_token_hash(stored, hash_token(token, pepper=other_pepper)),
    }

    assert table == {
        "same_token_same_pepper": True,
        "other_token": False,
        "other_pepper": False,
    }
    assert canonical_json(table) == snapshot


def test_get_current_agent__observable_golden(snapshot: SnapshotAssertion) -> None:
    """Cubre ``get_current_agent``: sin agente → None; con set_current_agent → dorado.

    Contexto anidado: dentro del ``set_current_agent`` interior se ve el agente
    interior y, al salir, se restaura el exterior; tras salir del exterior la
    identidad vuelve a ``None``. El ``AgentAuth`` se dora con uuid→``<uuid>`` y
    token_hash→``<hash>`` (NUNCA valores reales).
    """
    assert get_current_agent() is None  # sin agente en el contexto

    outer_auth = AgentAuth(
        agent_id=uuid.UUID("44444444-4444-4444-8444-444444444444"),
        display_name="agente-regresion",
        token_hash="a" * 64,
    )
    inner_auth = AgentAuth(
        agent_id=uuid.UUID("55555555-5555-4555-8555-555555555555"),
        display_name="agente-interior",
        token_hash="b" * 64,
    )

    def _observable(auth: AgentAuth | None) -> dict[str, Any] | None:
        if auth is None:
            return None
        assert isinstance(auth.agent_id, uuid.UUID)
        assert re.fullmatch(r"[0-9a-f]{64}", auth.token_hash)
        return {
            "agent_id": "<uuid>",
            "display_name": auth.display_name,
            "token_hash": "<hash>",
        }

    outer_ctx = set_current_agent(outer_auth)
    try:
        seen_outer = _observable(get_current_agent())
        inner_ctx = set_current_agent(inner_auth)
        try:
            seen_inner = _observable(get_current_agent())
        finally:
            _current_agent.reset(inner_ctx)
        restored_after_nested = get_current_agent().display_name if get_current_agent() else None
    finally:
        _current_agent.reset(outer_ctx)

    observable = {
        "without_agent": None,
        "with_agent": seen_outer,
        "nested_shows_inner": seen_inner,
        "after_nested_exit": restored_after_nested,
        "after_exit": _observable(get_current_agent()),
    }
    assert observable["after_exit"] is None
    assert canonical_json(observable) == snapshot


def test_authservice_init__observable_golden(snapshot: SnapshotAssertion) -> None:
    """Cubre ``AuthService.__init__``: atributos sessionmaker/pepper dorados.

    El pepper se dora como ``<pepper>``: NUNCA se congela su valor.
    """
    maker = _LookupSessionMaker(_LookupSession({}))
    service = AuthService(maker, pepper="pepper-regresion")  # type: ignore[arg-type]

    observable = {
        "sessionmaker_is_passed": service._sessionmaker is maker,
        "pepper": "<pepper>",
        "pepper_type": type(service._pepper).__name__,
    }
    golden = canonical_json(observable)
    assert "pepper-regresion" not in golden  # el valor del pepper JAMÁS en el dorado
    assert observable["sessionmaker_is_passed"] is True
    assert golden == snapshot


async def test_authservice_authenticate__observable_golden(
    snapshot: SnapshotAssertion,
) -> None:
    """Cubre ``AuthService.authenticate``: tabla dorada del flujo REAL contra sesión fake.

    La sesión fake (dependencia) devuelve agente activo/inactivo/desconocido;
    ``authenticate`` REAL ejecuta ``AgentsRepository.get_by_token_hash`` y
    ``verify_token_hash``: activo+hash correcto → ``AgentAuth`` dorado
    (token_hash→``<hash>``); inactivo/desconocido/pepper distinto → ``None``.
    """
    pepper = "pepper-regresion"
    token = "token-regresion"
    correct_hash = hash_token(token, pepper=pepper)
    active = _golden_agent(correct_hash, status="active", display_name="agente-activo")

    def _service(session: _LookupSession, *, service_pepper: str = pepper) -> AuthService:
        return AuthService(_LookupSessionMaker(session), pepper=service_pepper)  # type: ignore[arg-type]

    def _auth_observable(auth: AgentAuth | None) -> dict[str, Any] | None:
        if auth is None:
            return None
        assert auth.token_hash == correct_hash
        assert isinstance(auth.agent_id, uuid.UUID)
        return {
            "agent_id": "<uuid>",
            "display_name": auth.display_name,
            "token_hash": "<hash>",
        }

    active_auth = await _service(_LookupSession({correct_hash: active})).authenticate(token)
    inactive = _golden_agent(correct_hash, status="suspended", display_name="agente-inactivo")
    inactive_auth = await _service(_LookupSession({correct_hash: inactive})).authenticate(token)
    unknown_auth = await _service(_LookupSession({})).authenticate(token)
    wrong_pepper_auth = await _service(
        _LookupSession({correct_hash: active}), service_pepper="pepper-otro"
    ).authenticate(token)

    observable = {
        "active_correct_hash": _auth_observable(active_auth),
        "inactive_agent": _auth_observable(inactive_auth),
        "unknown_hash": _auth_observable(unknown_auth),
        "wrong_pepper": _auth_observable(wrong_pepper_auth),
    }
    assert observable["active_correct_hash"] == {
        "agent_id": "<uuid>",
        "display_name": "agente-activo",
        "token_hash": "<hash>",
    }
    assert observable["inactive_agent"] is None
    assert observable["unknown_hash"] is None
    assert observable["wrong_pepper"] is None
    assert canonical_json(observable) == snapshot
