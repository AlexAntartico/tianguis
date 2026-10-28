"""CLI de emisión de tokens de agente: ``python -m tianguis.mcp_server.issue_token``.

Crea la fila del agente guardando SOLO ``token_hash`` (nunca el token) e
imprime el token UNA sola vez por stdout. El pepper SIEMPRE viene de
``Settings.token_pepper`` (variable de entorno); nunca se escribe en código.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence

from sqlalchemy.ext.asyncio import async_sessionmaker

from tianguis.config import get_settings
from tianguis.db.repositories import AgentsRepository
from tianguis.db.session import build_engine
from tianguis.domain.models import Agent
from tianguis.mcp_server.auth import hash_token, new_agent_token


async def _create_agent_in_db(dsn: str, display_name: str, token_hash: str) -> Agent:
    """Crea el agente en Postgres en una transacción propia y devuelve la entidad."""
    engine = build_engine(dsn)
    try:
        sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
        async with sessionmaker() as session, session.begin():
            return await AgentsRepository(session).create(
                display_name=display_name, token_hash=token_hash
            )
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    """Crea el agente, imprime el token UNA sola vez y sale 0.

    Errores (dsn inalcanzable, ``--display-name`` ausente): mensaje corto a
    stderr, código 1, sin traceback.
    """
    parser = argparse.ArgumentParser(
        prog="python -m tianguis.mcp_server.issue_token",
        description="Emite un token de agente nuevo (se muestra una sola vez).",
    )
    parser.add_argument("--display-name", help="Nombre visible del agente.")
    parser.add_argument("--dsn", help="DSN de Postgres (default: TIANGUIS_DATABASE_URL).")
    args = parser.parse_args(argv)

    if not args.display_name:
        print("error: falta --display-name", file=sys.stderr)
        return 1

    settings = get_settings()
    pepper = settings.token_pepper.get_secret_value()
    dsn = args.dsn if args.dsn else settings.database_url.get_secret_value()
    token = new_agent_token()
    token_hash = hash_token(token, pepper=pepper)
    try:
        agent = asyncio.run(_create_agent_in_db(dsn, args.display_name, token_hash))
    except Exception:
        # Sin detalles del error: el mensaje de la excepción podría incluir el
        # DSN (con credenciales). Nunca se imprime el token ni el hash.
        print("error: no se pudo crear el agente en la base de datos", file=sys.stderr)
        return 1

    print(f"agente_creado: {agent.display_name}")
    print(f"agent_id: {agent.id}")
    print(f"agent_token: {token}   (se muestra UNA sola vez; cópialo ya)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
