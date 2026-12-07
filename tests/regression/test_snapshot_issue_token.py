"""Regresión/snapshot del CLI ``issue_token`` ejecutando ``_create_agent_in_db`` REAL.

F2-05: el dorado existente ``test_issue_token_main__stdout_shape_snapshot``
(test_snapshot_auth.py) sustituye ``_create_agent_in_db`` por un fake; este
snapshot ejecuta la función REAL con las dependencias externas (engine/
sessionmaker) sustituidas por fakes deterministas, e inyecta un token y un
``token_hash`` sintéticos FIJOS. Sin red ni DB.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from syrupy.assertion import SnapshotAssertion

from tests.support import canonical_json
from tianguis.mcp_server import issue_token

pytestmark = pytest.mark.regression

#: Formato del token opaco: ``secrets.token_urlsafe(32)`` → 43 chars base64url.
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")

#: Token sintético FIJO inyectado (43 chars base64url, jamás emitido de verdad).
FIXED_TOKEN = "T" * 43

#: Hash sintético FIJO inyectado (nunca el hash de un token real).
FIXED_TOKEN_HASH = "e" * 64

#: Defaults de DB que el fake asigna en el ``refresh`` (deterministas).
FIXED_AGENT_ID = uuid.uuid5(uuid.NAMESPACE_DNS, "tianguis-regression-issue-token")
FIXED_CREATED_AT = datetime(2026, 1, 6, 9, 0, tzinfo=UTC)


class _FakeEngine:
    """Engine fake: solo registra cuántas veces se desecha."""

    def __init__(self) -> None:
        self.disposed = 0

    async def dispose(self) -> None:
        self.disposed += 1


class _FakeBegin:
    """Transacción fake de ``session.begin()``."""

    def __init__(self, session: _GoldenSession) -> None:
        self._session = session

    async def __aenter__(self) -> _FakeBegin:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._session.committed = exc_type is None


class _GoldenSession:
    """Sesión fake determinista: registra add/flush/refresh y asigna defaults."""

    def __init__(self) -> None:
        self.added: list[Any] = []
        self.flush_calls = 0
        self.refreshed: list[Any] = []
        self.committed = False

    def add(self, instance: Any) -> None:
        self.added.append(instance)

    async def flush(self) -> None:
        self.flush_calls += 1

    async def refresh(self, instance: Any) -> None:
        self.refreshed.append(instance)
        instance.id = FIXED_AGENT_ID
        instance.created_at = FIXED_CREATED_AT
        instance.status = "active"

    def begin(self) -> _FakeBegin:
        return _FakeBegin(self)


def _normalized_stdout(out: str) -> list[str]:
    """Líneas de stdout con token→``<token>`` y agent_id→``<uuid>`` (validados antes)."""
    normalized: list[str] = []
    for line in out.splitlines():
        key, _, value = line.partition(":")
        value = value.strip()
        if key == "agent_token":
            value = value.split()[0]  # descarta la anotación "(se muestra UNA sola vez...)"
            assert TOKEN_PATTERN.fullmatch(value), value
            value = "<token>"
        elif key == "agent_id":
            uuid.UUID(value)  # valida el formato
            value = "<uuid>"
        normalized.append(f"{key}: {value}")
    return normalized


class _GoldenMaker:
    """Sessionmaker fake: ``maker()`` → contexto async con la sesión dorada."""

    def __init__(self, session: _GoldenSession) -> None:
        self._session = session

    def __call__(self) -> Any:
        session = self._session

        class _Ctx:
            async def __aenter__(self) -> _GoldenSession:
                return session

            async def __aexit__(self, *_exc: Any) -> None:
                return None

        return _Ctx()


def test_create_agent_in_db__observable_golden(
    snapshot: SnapshotAssertion,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Cubre ``issue_token._create_agent_in_db``: dorado de fila y stdout normalizado.

    La función auditada es la REAL; engine/sessionmaker son fakes (dependencias)
    y se inyectan un token y un ``token_hash`` sintéticos FIJOS para que la fila
    sea determinista. El dorado congela la fila creada (``display_name``,
    ``token_hash`` sintético, ``status``, uuid/created_at normalizados), los
    efectos de sesión (add/flush/refresh/commit/dispose) y el stdout
    normalizado (token→``<token>``, agent_id→``<uuid>``).
    """
    session = _GoldenSession()
    engine = _FakeEngine()
    monkeypatch.setattr(issue_token, "build_engine", lambda _dsn: engine)
    monkeypatch.setattr(
        issue_token, "async_sessionmaker", lambda *args, **kwargs: _GoldenMaker(session)
    )
    # Inyección sintética determinista: token fijo y hash fijo (jamás reales).
    monkeypatch.setattr(issue_token, "new_agent_token", lambda: FIXED_TOKEN)
    monkeypatch.setattr(issue_token, "hash_token", lambda token, *, pepper: FIXED_TOKEN_HASH)

    rc = issue_token.main(["--display-name", "agente-regresion"])

    assert rc == 0
    (row,) = session.added
    assert row.token_hash == FIXED_TOKEN_HASH
    assert not hasattr(row, "token")  # la fila nunca lleva el token crudo

    observable = {
        "row": {
            "display_name": row.display_name,
            "token_hash": row.token_hash,
            "status": row.status,
            "id": "<uuid>",
            "created_at": "<iso>",
        },
        "session": {
            "added": len(session.added),
            "flush_calls": session.flush_calls,
            "refreshed": len(session.refreshed),
            "committed": session.committed,
            "engine_disposed": engine.disposed,
        },
        "stdout": _normalized_stdout(capsys.readouterr().out),
    }
    assert canonical_json(observable) == snapshot
