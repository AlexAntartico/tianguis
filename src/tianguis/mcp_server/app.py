"""Fábrica del servidor MCP de tianguis (FastMCP sobre Streamable HTTP).

La Fase 0 entrega solo el esqueleto: el servidor arranca sin exponer ninguna
herramienta de negocio. El contrato MCP (docs/ARCHITECTURE.md §4) se implementa
en fases posteriores y no debe modificarse sin propuesta explícita.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from tianguis.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastMCP[Any]:
    """Crea el servidor FastMCP según la configuración resuelta.

    Args:
        settings: configuración explícita; si es ``None`` se usa
            :func:`tianguis.config.get_settings`.

    Returns:
        Servidor FastMCP sin herramientas registradas (Fase 0).
    """
    resolved = settings if settings is not None else get_settings()
    return FastMCP(
        name=resolved.app_name,
        host=resolved.mcp_host,
        port=resolved.mcp_port,
        stateless_http=resolved.mcp_stateless_http,
        json_response=resolved.mcp_json_response,
    )
