"""Regresión/snapshots de autenticación (FASE-2-PLAN D1/D2).

Congela: (1) el JSON del 401 del ``BearerAuthMiddleware`` (estructura y
código), (2) la FORMA de la salida del CLI ``issue_token`` (solo claves de las
líneas y formato del token; NUNCA un token real), (3) el payload de
``TianguisError(UNAUTHORIZED)``. Sin red ni DB.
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
from tianguis.domain.models import Agent
from tianguis.mcp_server import issue_token
from tianguis.mcp_server.auth import AgentAuth, AuthService, BearerAuthMiddleware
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
