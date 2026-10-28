"""Autenticación por token Bearer y contexto del agente (plan D2).

Token opaco ``secrets.token_urlsafe(32)``; en la base solo se guarda
``token_hash = sha256(pepper + ":" + token)`` en hex. La comparación usa
``hmac.compare_digest`` (tiempo constante). El middleware ASGI (puro, no
``BaseHTTPMiddleware`` para que las contextvars propaguen) valida el header
``Authorization: Bearer <token>`` y responde 401 con JSON compacto si falla.
Un fallo de INFRAESTRUCTURA al autenticar (p. ej. SQL) responde 503 con el
código estable ``INTERNAL`` y una única línea de log saneada: NUNCA la
excepción, su str, DSN, parámetros SQL ni hash (F2-01).
El agente autenticado viaja en una ``ContextVar`` que las herramientas leen
con ``require_agent()``. Nunca se loguean tokens, hashes ni texto externo.
"""

from __future__ import annotations

import contextvars
import hashlib
import hmac
import json
import secrets
import uuid
from dataclasses import dataclass

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.types import ASGIApp, Receive, Scope, Send

from tianguis.db.repositories import AgentsRepository
from tianguis.mcp_server.errors import INTERNAL, UNAUTHORIZED, TianguisError, error_payload

#: Mensaje corto (sin datos sensibles) del 401 del middleware.
UNAUTHORIZED_DETAIL = "missing or invalid agent token"

#: Mensaje corto (sin datos sensibles) del 503 del middleware (F2-01).
INTERNAL_DETAIL = "internal error"


@dataclass(frozen=True, slots=True)
class AgentAuth:
    """Identidad del agente autenticado disponible durante una request."""

    agent_id: uuid.UUID
    display_name: str
    token_hash: str


def new_agent_token() -> str:
    """Genera un token opaco (``secrets.token_urlsafe(32)``: 43 chars base64url)."""
    return secrets.token_urlsafe(32)


def hash_token(token: str, *, pepper: str) -> str:
    """Hash del token con pepper: ``sha256(f"{pepper}:{token}").hexdigest()`` (64 hex)."""
    return hashlib.sha256(f"{pepper}:{token}".encode()).hexdigest()


def parse_bearer(header: str | None) -> str | None:
    """Extrae el token de ``Authorization: Bearer <token>``.

    Esquema case-insensitive y exactamente un espacio: cualquier otra forma
    (``None``, vacío, ``Basic x``, ``Bearer`` a secas, doble espacio) → ``None``.
    """
    if header is None:
        return None
    parts = header.split(" ")
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1]:
        return None
    return parts[1]


def verify_token_hash(stored: str, computed: str) -> bool:
    """Compara dos hashes de token en tiempo constante (``hmac.compare_digest``)."""
    return hmac.compare_digest(stored, computed)


_current_agent: contextvars.ContextVar[AgentAuth | None] = contextvars.ContextVar(
    "tianguis_current_agent", default=None
)


def get_current_agent() -> AgentAuth | None:
    """Agente autenticado de la request actual o ``None`` si no hay uno."""
    return _current_agent.get()


def set_current_agent(
    auth: AgentAuth | None,
) -> contextvars.Token[AgentAuth | None]:
    """Fija el agente actual; devuelve el ``Token`` para restaurar con ``.reset()``."""
    return _current_agent.set(auth)


def require_agent() -> AgentAuth:
    """Agente actual o ``TianguisError(UNAUTHORIZED)`` si no lo hay."""
    agent = _current_agent.get()
    if agent is None:
        raise TianguisError(UNAUTHORIZED, UNAUTHORIZED_DETAIL)
    return agent


class AuthService:
    """Autenticación contra Postgres: busca por ``token_hash`` y verifica en tiempo constante."""

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], *, pepper: str) -> None:
        self._sessionmaker = sessionmaker
        self._pepper = pepper

    async def authenticate(self, token: str) -> AgentAuth | None:
        """Agente activo cuyo ``token_hash`` coincide, o ``None``.

        Abre una sesión por llamada (``async with self._sessionmaker()``) y solo
        acepta ``agents.status == 'active'``.
        """
        computed = hash_token(token, pepper=self._pepper)
        async with self._sessionmaker() as session:
            agent = await AgentsRepository(session).get_by_token_hash(computed)
        if agent is None or agent.status != "active":
            return None
        if not verify_token_hash(agent.token_hash, computed):
            return None
        return AgentAuth(
            agent_id=agent.id, display_name=agent.display_name, token_hash=agent.token_hash
        )


def _authorization_header(scope: Scope) -> str | None:
    """Valor del header ``Authorization`` del scope ASGI (bytes → latin-1), o ``None``."""
    raw_headers: list[tuple[bytes, bytes]] = scope.get("headers", [])
    for key, value in raw_headers:
        if key.lower() == b"authorization":
            return value.decode("latin-1")
    return None


class BearerAuthMiddleware:
    """Middleware ASGI puro (NO ``BaseHTTPMiddleware``) para ``Authorization: Bearer``.

    Token ausente/inválido o agente inactivo → 401 con JSON compacto de
    ``UNAUTHORIZED`` y el app NO se llama. Fallo de INFRAESTRUCTURA en
    ``authenticate`` (p. ej. SQL) → 503 con JSON compacto de ``INTERNAL``,
    UNA línea de log ``auth_failure`` saneada (solo ``result`` y
    ``error_type``) y el app NO se llama (F2-01). Con agente válido fija la
    ``ContextVar`` y la restaura (``.reset()``) en un ``finally``.
    """

    def __init__(self, app: ASGIApp, service: AuthService) -> None:
        self._app = app
        self._service = service

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        token = parse_bearer(_authorization_header(scope))
        agent: AgentAuth | None = None
        if token is not None:
            try:
                agent = await self._service.authenticate(token)
            except Exception as exc:
                # F2-01: fallo de infraestructura (p. ej. SQL). Log y respuesta
                # SANEADOS: nunca la excepción, su str, el DSN, los parámetros
                # SQL ni el hash calculado.
                structlog.get_logger("tianguis.auth").error(
                    "auth_failure", result="INTERNAL", error_type=type(exc).__name__
                )
                body = json.dumps(
                    error_payload(INTERNAL, INTERNAL_DETAIL), separators=(",", ":")
                ).encode("utf-8")
                await send(
                    {
                        "type": "http.response.start",
                        "status": 503,
                        "headers": [(b"content-type", b"application/json")],
                    }
                )
                await send({"type": "http.response.body", "body": body})
                return
        if agent is None:
            body = json.dumps(
                error_payload(UNAUTHORIZED, UNAUTHORIZED_DETAIL), separators=(",", ":")
            ).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [(b"content-type", b"application/json")],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return
        ctx_token = set_current_agent(agent)
        try:
            await self._app(scope, receive, send)
        finally:
            # ``Token.reset()`` llega en 3.14; en 3.12 se restaura con la propia var.
            _current_agent.reset(ctx_token)
