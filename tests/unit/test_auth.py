"""Pruebas unitarias de ``tianguis.mcp_server.auth`` (sin red ni DB).

Cubre: ``hash_token``, ``parse_bearer``, ``verify_token_hash``,
``new_agent_token``, ``get/set_current_agent``, ``require_agent``,
``AuthService.authenticate`` (sesión fake) y ``BearerAuthMiddleware`` (scope,
receive y send falsos). Ningún test usa red ni base de datos.
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from typing import Any

import pytest

from tianguis.domain.models import Agent
from tianguis.mcp_server.auth import (
    UNAUTHORIZED_DETAIL,
    AgentAuth,
    AuthService,
    BearerAuthMiddleware,
    get_current_agent,
    hash_token,
    new_agent_token,
    parse_bearer,
    require_agent,
    set_current_agent,
    verify_token_hash,
)
from tianguis.mcp_server.errors import UNAUTHORIZED, TianguisError

pytestmark = pytest.mark.unit

PEPPER = "pepper-unit-test"


# --- Fakes de sesión (AuthService sin DB) --------------------------------------


class _FakeResult:
    """Resultado falso de ``session.execute``: ``scalars().first()``."""

    def __init__(self, agent: Agent | None) -> None:
        self._agent = agent

    def scalars(self) -> _FakeResult:
        return self

    def first(self) -> Agent | None:
        return self._agent


class _FakeSession:
    """Sesión falsa que responde según un mapa ``token_hash`` → ``Agent``.

    Extrae el valor del bind ``token_hash`` del ``SELECT`` real que construye
    ``AgentsRepository.get_by_token_hash`` para elegir la fila.
    """

    def __init__(self, agents_by_hash: dict[str, Agent]) -> None:
        self._agents = agents_by_hash

    async def execute(self, stmt: Any) -> _FakeResult:
        where = stmt.whereclause
        token_hash = where.right.value
        return _FakeResult(self._agents.get(token_hash))


class _FakeSessionContext:
    """Context manager asíncrono que devuelve una sesión fija."""

    def __init__(self, session: _FakeSession) -> None:
        self._session = session

    async def __aenter__(self) -> _FakeSession:
        return self._session

    async def __aexit__(self, *exc: object) -> None:
        return None


class _FakeSessionMaker:
    """Sessionmaker falso: ``maker()`` → contexto con la sesión dada."""

    def __init__(self, session: _FakeSession) -> None:
        self._ctx = _FakeSessionContext(session)

    def __call__(self) -> _FakeSessionContext:
        return self._ctx


def _agent(token_hash: str, *, status: str = "active", display_name: str = "agente") -> Agent:
    """Construye un ``Agent`` detached con id fijo (sin DB)."""
    agent = Agent(id=uuid.uuid4(), display_name=display_name, token_hash=token_hash)
    agent.status = status
    return agent


def _service(agents_by_hash: dict[str, Agent], *, pepper: str = PEPPER) -> AuthService:
    """AuthService real sobre una sesión falsa (sin DB ni red)."""
    session = _FakeSession(agents_by_hash)
    return AuthService(_FakeSessionMaker(session), pepper=pepper)  # type: ignore[arg-type]


# --- Fakes ASGI (middleware sin red) -------------------------------------------


class _RecordingApp:
    """App ASGI falsa que registra llamadas y el agente visible en su momento."""

    def __init__(self) -> None:
        self.calls = 0
        self.seen_agent: AgentAuth | None = None

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        self.calls += 1
        self.seen_agent = get_current_agent()
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})


def _http_scope(headers: dict[str, str] | None = None) -> dict[str, Any]:
    """Scope ASGI http con headers bytes (latin-1) como en un servidor real."""
    raw = [
        (key.lower().encode("ascii"), value.encode("latin-1"))
        for key, value in (headers or {}).items()
    ]
    return {"type": "http", "method": "GET", "path": "/", "headers": raw}


def _run_asgi(app: Any, scope: dict[str, Any]) -> tuple[list[dict[str, Any]], bool]:
    """Invoca un app ASGI con receive/send falsos; devuelve (mensajes, app llamada)."""
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    recording = isinstance(app, _RecordingApp)
    asyncio.run(app(scope, receive, send))
    called = app.calls > 0 if recording else False
    return sent, called


def _unauthorized_body() -> str:
    """Body exacto del 401 (JSON compacto del payload UNAUTHORIZED)."""
    return json.dumps(
        {"error": {"code": UNAUTHORIZED, "detail": UNAUTHORIZED_DETAIL}}, separators=(",", ":")
    )


# --- hash_token ---------------------------------------------------------------


def test_hash_token__deterministic_and_hex64() -> None:
    """hash_token es determinista y produce 64 caracteres hex (sha256)."""
    first = hash_token("token-1", pepper=PEPPER)
    assert first == hash_token("token-1", pepper=PEPPER)
    assert len(first) == 64
    assert re.fullmatch(r"[0-9a-f]{64}", first)


def test_hash_token__sensitive_to_pepper_and_token() -> None:
    """El hash cambia si cambia el pepper o el token."""
    assert hash_token("t", pepper="a") != hash_token("t", pepper="b")
    assert hash_token("t1", pepper=PEPPER) != hash_token("t2", pepper=PEPPER)


def test_hash_token__format_is_pepper_colon_token() -> None:
    """El hash es exactamente sha256(f\"{pepper}:{token}\").hexdigest()."""
    import hashlib

    assert hash_token("abc", pepper="p") == hashlib.sha256(b"p:abc").hexdigest()


# --- parse_bearer -------------------------------------------------------------


def test_parse_bearer__valid_and_case_insensitive() -> None:
    """parse_bearer acepta 'Bearer x' y esquema en cualquier casing."""
    assert parse_bearer("Bearer abc123") == "abc123"
    assert parse_bearer("bearer abc123") == "abc123"
    assert parse_bearer("BEARER abc123") == "abc123"


def test_parse_bearer__invalid_inputs_return_none() -> None:
    """parse_bearer devuelve None para None, vacío, esquema ajeno y doble espacio."""
    assert parse_bearer(None) is None
    assert parse_bearer("") is None
    assert parse_bearer("Bearer") is None
    assert parse_bearer("Bearer ") is None
    assert parse_bearer("Basic x") is None
    assert parse_bearer("Bearer  x") is None
    assert parse_bearer("Bearer a b") is None
    assert parse_bearer(" Bearer x") is None


# --- verify_token_hash --------------------------------------------------------


def test_verify_token_hash__equal_true_distinct_false() -> None:
    """verify_token_hash compara en tiempo constante: iguales → True, distintos → False."""
    a = "a" * 64
    b = "b" * 64
    assert verify_token_hash(a, a) is True
    assert verify_token_hash(a, b) is False
    assert verify_token_hash(a, a[:-1] + "c") is False


# --- new_agent_token ----------------------------------------------------------


def test_new_agent_token__length_alphabet_and_uniqueness() -> None:
    """new_agent_token: 43 chars base64url (token_urlsafe(32)) y único por llamada."""
    tokens = {new_agent_token() for _ in range(32)}
    assert len(tokens) == 32
    for token in tokens:
        assert len(token) == 43
        assert re.fullmatch(r"[A-Za-z0-9_-]{43}", token)


# --- ContextVar y require_agent ----------------------------------------------


def test_set_current_agent__sets_and_restores_contextvar() -> None:
    """set_current_agent fija el agente y el Token restaura el valor previo."""
    assert get_current_agent() is None
    auth = AgentAuth(agent_id=uuid.uuid4(), display_name="agente", token_hash="h" * 64)
    ctx = set_current_agent(auth)
    assert get_current_agent() is auth
    from tianguis.mcp_server.auth import _current_agent

    _current_agent.reset(ctx)
    assert get_current_agent() is None


def test_require_agent__raises_unauthorized_when_missing() -> None:
    """require_agent lanza TianguisError con code UNAUTHORIZED sin agente."""
    with pytest.raises(TianguisError) as exc_info:
        require_agent()
    assert exc_info.value.code == UNAUTHORIZED
    assert exc_info.value.payload == {
        "error": {"code": UNAUTHORIZED, "detail": "missing or invalid agent token"}
    }


def test_require_agent__returns_current_agent_when_set() -> None:
    """require_agent devuelve el agente fijado en la ContextVar."""
    auth = AgentAuth(agent_id=uuid.uuid4(), display_name="agente", token_hash="h" * 64)
    from tianguis.mcp_server.auth import _current_agent

    ctx = set_current_agent(auth)
    try:
        assert require_agent() is auth
    finally:
        _current_agent.reset(ctx)


# --- AuthService.authenticate -------------------------------------------------


def test_auth_service_authenticate__valid_token_returns_agent_auth() -> None:
    """AuthService.authenticate resuelve un agente activo con token correcto."""
    token = new_agent_token()
    token_hash = hash_token(token, pepper=PEPPER)
    agent = _agent(token_hash)
    service = _service({token_hash: agent})

    auth = asyncio.run(service.authenticate(token))
    assert auth is not None
    assert auth.agent_id == agent.id
    assert auth.display_name == agent.display_name
    assert auth.token_hash == token_hash


def test_auth_service_authenticate__unknown_token_returns_none() -> None:
    """AuthService.authenticate devuelve None si el hash no existe."""
    token = new_agent_token()
    other_hash = hash_token("otro-token", pepper=PEPPER)
    service = _service({other_hash: _agent(other_hash)})

    assert asyncio.run(service.authenticate(token)) is None


def test_auth_service_authenticate__inactive_agent_returns_none() -> None:
    """AuthService.authenticate rechaza agentes con status != 'active'."""
    token = new_agent_token()
    token_hash = hash_token(token, pepper=PEPPER)
    service = _service({token_hash: _agent(token_hash, status="suspended")})

    assert asyncio.run(service.authenticate(token)) is None


def test_auth_service_authenticate__wrong_pepper_returns_none() -> None:
    """AuthService.authenticate con pepper distinto no encuentra la fila."""
    token = new_agent_token()
    stored = hash_token(token, pepper="pepper-otro")
    service = _service({stored: _agent(stored)})

    assert asyncio.run(service.authenticate(token)) is None


# --- BearerAuthMiddleware -----------------------------------------------------


def test_bearer_auth_middleware__non_http_scope_passthrough() -> None:
    """BearerAuthMiddleware pasa intacto cualquier scope que no es 'http'."""
    app = _RecordingApp()
    middleware = BearerAuthMiddleware(app, service=_service({}))
    scope = {"type": "lifespan", "headers": []}

    sent, _called = _run_asgi(middleware, scope)
    assert app.calls == 1
    # passthrough: los mensajes que llegan son los del propio app, sin 401
    assert sent[0]["status"] == 200
    assert len(sent) == 2


def test_bearer_auth_middleware__missing_header_401_and_app_not_called() -> None:
    """Sin header Authorization: 401 con el JSON exacto y el app NO se llama."""
    app = _RecordingApp()
    middleware = BearerAuthMiddleware(app, service=_service({}))

    sent, called = _run_asgi(middleware, _http_scope())
    assert called is False
    assert app.calls == 0
    start = sent[0]
    assert start["type"] == "http.response.start"
    assert start["status"] == 401
    assert (b"content-type", b"application/json") in start["headers"]
    body = sent[1]
    assert body["type"] == "http.response.body"
    assert body["body"].decode("utf-8") == _unauthorized_body()


def test_bearer_auth_middleware__invalid_scheme_or_token_401() -> None:
    """'Basic x' y un token que nadie tiene responden 401 sin llamar al app."""
    app = _RecordingApp()
    middleware = BearerAuthMiddleware(app, service=_service({}))

    for headers in ({"Authorization": "Basic xyz"}, {"Authorization": "Bearer desconocido"}):
        sent, _called = _run_asgi(middleware, _http_scope(headers))
        assert sent[0]["status"] == 401
        assert sent[1]["body"].decode("utf-8") == _unauthorized_body()
    assert app.calls == 0


def test_bearer_auth_middleware__valid_token_calls_app_and_sets_contextvar() -> None:
    """Token válido: el app se llama con el agente visible y la ContextVar se restaura."""
    token = new_agent_token()
    token_hash = hash_token(token, pepper=PEPPER)
    agent = _agent(token_hash, display_name="agente-ok")
    app = _RecordingApp()
    middleware = BearerAuthMiddleware(app, service=_service({token_hash: agent}))

    sent, _called = _run_asgi(middleware, _http_scope({"Authorization": f"Bearer {token}"}))
    assert app.calls == 1
    assert app.seen_agent is not None
    assert app.seen_agent.agent_id == agent.id
    assert app.seen_agent.display_name == "agente-ok"
    assert sent[0]["status"] == 200
    # restaurada después de la llamada
    assert get_current_agent() is None


# --- BearerAuthMiddleware: fallo de infraestructura (F2-01) ----------------------


#: Hash falso de 64 hex: NUNCA debe reflejarse en respuesta ni logs (F2-01).
FAKE_HASH = "deadbeef" * 8
#: DSN falso: NUNCA debe reflejarse en respuesta ni logs (F2-01).
FAKE_DSN = "postgresql://u:p@h/db"
#: Body exacto esperado del 503 INTERNAL del middleware (F2-01).
INTERNAL_BODY = '{"error":{"code":"INTERNAL","detail":"internal error"}}'


class _ExplodingService(AuthService):
    """AuthService falso: ``authenticate`` lanza la excepción dada (F2-01).

    La excepción sintética contiene un hash falso, un DSN falso y la palabra
    ``agents`` para verificar que nada de eso escapa en la respuesta o el log.
    """

    def __init__(self, exc: Exception) -> None:
        self._exc = exc
        super().__init__(_FakeSessionMaker(_FakeSession({})), pepper=PEPPER)  # type: ignore[arg-type]

    async def authenticate(self, token: str) -> AgentAuth | None:
        raise self._exc


def test_bearer_auth_middleware__database_error_is_sanitized(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F2-01: excepción en ``authenticate`` → 503 INTERNAL sin hash/DSN ni app.

    El servicio fake lanza ``RuntimeError`` con hash/DSN sintéticos: la
    respuesta es 503 con el JSON exacto ``{"error":{"code":"INTERNAL",
    "detail":"internal error"}}``, el app downstream NO se invoca, la
    ContextVar queda sin agente y la única línea de log (``auth_failure``)
    no refleja hash, DSN, pepper ni la excepción.
    """
    exc = RuntimeError(
        f"select * from agents where token_hash={FAKE_HASH} dsn={FAKE_DSN}"  # noqa: S608 (sintético, no se ejecuta)
    )
    app = _RecordingApp()
    middleware = BearerAuthMiddleware(app, service=_ExplodingService(exc))

    sent, called = _run_asgi(
        middleware, _http_scope({"Authorization": f"Bearer {new_agent_token()}"})
    )
    # el app downstream NO fue invocado
    assert called is False
    assert app.calls == 0
    # respuesta 503 con el JSON exacto de INTERNAL
    start = sent[0]
    assert start["type"] == "http.response.start"
    assert start["status"] == 503
    assert (b"content-type", b"application/json") in start["headers"]
    body = sent[1]
    assert body["type"] == "http.response.body"
    body_text = body["body"].decode("utf-8")
    assert body_text == INTERNAL_BODY
    # el body NO contiene el hash falso ni el DSN falso
    assert "deadbeef" not in body_text
    assert "postgresql://" not in body_text
    # la ContextVar queda sin agente
    assert get_current_agent() is None
    # UNA línea de log saneada con evento, result y error_type
    out = capsys.readouterr().out
    assert out.count("auth_failure") == 1
    assert "RuntimeError" in out
    # el log NO contiene hash, DSN ni pepper
    assert "deadbeef" not in out
    assert "postgresql://" not in out
    assert "pepper" not in out
