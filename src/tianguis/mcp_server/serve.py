"""Entrada CLI del servidor MCP de tianguis: uvicorn sobre Streamable HTTP.

Uso::

    python -m tianguis.mcp_server.serve [--host HOST] [--port PUERTO]

``--host``/``--port`` pisan ``TIANGUIS_MCP_HOST``/``TIANGUIS_MCP_PORT`` (el
resto de la configuración viene del entorno). Configura el logging estructurado
(plan D8) y sirve el app ASGI (Streamable HTTP + middleware Bearer).
"""

from __future__ import annotations

import argparse
import sys

import uvicorn
from pydantic import ValidationError

from tianguis.config import format_settings_error, get_settings
from tianguis.logging import configure_logging
from tianguis.mcp_server.app import create_http_app


def main(argv: list[str] | None = None) -> None:
    """Parsea ``--host``/``--port``, configura logging y sirve con uvicorn."""
    parser = argparse.ArgumentParser(
        prog="tianguis.mcp_server.serve",
        description="Sirve el servidor MCP de tianguis (Streamable HTTP).",
    )
    parser.add_argument("--host", default=None, help="Host HTTP (pisa TIANGUIS_MCP_HOST).")
    parser.add_argument(
        "--port", type=int, default=None, help="Puerto HTTP (pisa TIANGUIS_MCP_PORT)."
    )
    args = parser.parse_args(argv)

    try:
        settings = get_settings()
    except ValidationError as exc:
        print(format_settings_error(exc), file=sys.stderr)
        raise SystemExit(2) from None
    overrides: dict[str, str | int] = {}
    if args.host is not None:
        overrides["mcp_host"] = args.host
    if args.port is not None:
        overrides["mcp_port"] = args.port
    if overrides:
        settings = settings.model_copy(update=overrides)

    configure_logging(settings)
    uvicorn.run(
        create_http_app(settings),
        host=settings.mcp_host,
        port=settings.mcp_port,
        log_config=None,
    )


if __name__ == "__main__":
    main()
