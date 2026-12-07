"""Pruebas unitarias del CLI ``tianguis.mcp_server.issue_token`` (sin red ni DB).

Cubre ``_create_agent_in_db`` y ``main`` con el engine y el sessionmaker
sustituidos por FAKES (dependencias externas; la función auditada es la REAL,
política §7): registran ``add``/``flush``/``refresh``/``commit``/``dispose`` y
pueden fallar en el ``flush``.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest

from tianguis.config import get_settings
from tianguis.mcp_server import issue_token
from tianguis.mcp_server.auth import hash_token

pytestmark = pytest.mark.unit

#: Formato del token opaco: ``secrets.token_urlsafe(32)`` → 43 chars base64url.
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")

#: Defaults de DB que el fake asigna en el ``refresh`` (deterministas).
FIXED_AGENT_ID = uuid.uuid5(uuid.NAMESPACE_DNS, "tianguis-unit-issue-token")
FIXED_CREATED_AT = datetime(2026, 1, 6, 9, 0, tzinfo=UTC)

DSN = "postgresql+asyncpg://usuario:clave@host-de-unit/db-unit"


class _FakeEngine:
    """Engine fake: solo registra cuántas veces se desecha."""

    def __init__(self) -> None:
        self.disposed = 0

    async def dispose(self) -> None:
        self.disposed += 1


class _FakeBegin:
    """Transacción fake de ``session.begin()``: commit al salir bien, rollback si no."""

    def __init__(self, session: _FakeAgentSession) -> None:
        self._session = session

    async def __aenter__(self) -> _FakeBegin:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._session.committed = exc_type is None
        self._session.rolled_back = exc_type is not None


class _FakeAgentSession:
    """Sesión fake: ``begin()`` + ``add``/``flush``/``refresh`` registrados.

    El ``refresh`` asigna los defaults de la DB (``id``/``created_at``/
    ``status``). El ``flush`` puede fallar para probar el camino de error.
    """

    def __init__(self, *, flush_error: Exception | None = None) -> None:
        self.added: list[Any] = []
        self.flush_calls = 0
        self.refreshed: list[Any] = []
        self.committed = False
        self.rolled_back = False
        self._flush_error = flush_error

    def add(self, instance: Any) -> None:
        self.added.append(instance)

    async def flush(self) -> None:
        self.flush_calls += 1
        if self._flush_error is not None:
            raise self._flush_error

    async def refresh(self, instance: Any) -> None:
        self.refreshed.append(instance)
        instance.id = FIXED_AGENT_ID
        instance.created_at = FIXED_CREATED_AT
        instance.status = "active"

    def begin(self) -> _FakeBegin:
        return _FakeBegin(self)


class _FakeSessionMaker:
    """Sessionmaker fake: ``maker()`` → contexto async con la sesión dada."""

    def __init__(self, session: _FakeAgentSession) -> None:
        self._session = session

    def __call__(self) -> Any:
        session = self._session

        class _Ctx:
            async def __aenter__(self) -> _FakeAgentSession:
                return session

            async def __aexit__(self, *_exc: Any) -> None:
                return None

        return _Ctx()


def _wire(monkeypatch: pytest.MonkeyPatch, session: _FakeAgentSession, engine: _FakeEngine) -> None:
    """Sustituye las dependencias externas (engine/sessionmaker) por los fakes."""
    monkeypatch.setattr(issue_token, "build_engine", lambda _dsn: engine)
    monkeypatch.setattr(
        issue_token, "async_sessionmaker", lambda *args, **kwargs: _FakeSessionMaker(session)
    )


async def test_create_agent_in_db__happy_edges_and_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cubre ``issue_token._create_agent_in_db``: fila solo con hash; dispose siempre.

    - Happy: crea el agente en una transacción propia (``begin``) y devuelve la
      entidad; la fila añadida lleva SOLO ``token_hash`` (nunca el token crudo);
      el engine se desecha al salir (``finally``).
    - Error: el fallo del ``flush`` se propaga (quien llama decide el manejo) y
      ``dispose`` se llama igualmente, con rollback de la transacción.
    """
    session = _FakeAgentSession()
    engine = _FakeEngine()
    _wire(monkeypatch, session, engine)

    agent = await issue_token._create_agent_in_db(DSN, "agente-unit", "a" * 64)

    assert agent.display_name == "agente-unit"
    assert agent.token_hash == "a" * 64
    assert agent.status == "active"
    assert session.added == [agent]
    assert session.flush_calls == 1
    assert session.refreshed == [agent]
    assert session.committed is True
    assert engine.disposed == 1
    assert not hasattr(agent, "token")  # nunca un token crudo en la fila

    # Error: flush falla → la excepción se propaga y dispose se llama igual.
    failing_session = _FakeAgentSession(flush_error=RuntimeError("flush falló"))
    failing_engine = _FakeEngine()
    _wire(monkeypatch, failing_session, failing_engine)

    with pytest.raises(RuntimeError, match="flush falló"):
        await issue_token._create_agent_in_db(DSN, "agente-roto", "b" * 64)

    assert failing_engine.disposed == 1
    assert failing_session.committed is False
    assert failing_session.rolled_back is True
    assert failing_session.refreshed == []


def test_main__happy_edges_and_errors(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Cubre ``issue_token.main``: exit 0 con token UNA vez; fallos limpios.

    - Happy: argv válido con engine/sesión fakes → exit 0 y stdout imprime
      ``agent_token`` UNA sola vez con formato ``^[A-Za-z0-9_-]{43}$``; la fila
      de la sesión lleva SOLO el hash del token impreso (con el pepper de
      Settings), nunca el token crudo.
    - Sin ``--display-name``: exit 1, stderr corto, sin traceback/token/hash.
    - Fallo del flush: exit 1 sin token/hash/traceback y ``dispose`` llamado
      incluso en error.
    """
    session = _FakeAgentSession()
    engine = _FakeEngine()
    _wire(monkeypatch, session, engine)

    rc = issue_token.main(["--display-name", "agente-main", "--dsn", DSN])

    assert rc == 0
    captured = capsys.readouterr()
    token_lines = [line for line in captured.out.splitlines() if line.startswith("agent_token:")]
    assert len(token_lines) == 1  # el token se imprime UNA sola vez
    token = token_lines[0].split(":", 1)[1].split()[0]
    assert TOKEN_PATTERN.fullmatch(token)

    (row,) = session.added
    pepper = get_settings().token_pepper.get_secret_value()
    assert row.token_hash == hash_token(token, pepper=pepper)
    assert row.token_hash != token  # en la sesión solo llega el hash
    assert not hasattr(row, "token")
    assert engine.disposed == 1

    # Sin --display-name: exit 1, stderr corto, sin traceback/token/hash.
    rc_missing = issue_token.main([])
    assert rc_missing == 1
    missing = capsys.readouterr()
    assert "--display-name" in missing.err
    for forbidden in ("Traceback", "agent_token", "token_hash"):
        assert forbidden not in missing.out
        assert forbidden not in missing.err

    # Fallo del flush: exit 1 sin token/hash/traceback y dispose llamado.
    failing_session = _FakeAgentSession(flush_error=RuntimeError("flush falló"))
    failing_engine = _FakeEngine()
    _wire(monkeypatch, failing_session, failing_engine)

    rc_error = issue_token.main(["--display-name", "agente-roto", "--dsn", DSN])

    assert rc_error == 1
    error = capsys.readouterr()
    assert error.err.startswith("error:")
    for forbidden in ("Traceback", "agent_token", "token_hash"):
        assert forbidden not in error.out
        assert forbidden not in error.err
    assert row.token_hash not in error.out + error.err  # el hash nunca se imprime
    assert failing_engine.disposed == 1  # dispose incluso en error
