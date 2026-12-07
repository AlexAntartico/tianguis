"""Fábrica del servidor MCP de tianguis (FastMCP sobre Streamable HTTP).

La Fase 2 registra las 6 herramientas del contrato §4 (ver
:mod:`tianguis.mcp_server.tools`), monta el middleware de autenticación Bearer
(ASGI puro para que las contextvars propaguen) y configura el logging
estructurado (plan D8). Todo es persistente: la fábrica solo construye
componentes con estado externo (Postgres, Redis); el servidor no guarda nada
en memoria entre requests.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Any

import uvicorn
from mcp.server.fastmcp import FastMCP
from pydantic import ValidationError
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from starlette.types import ASGIApp

from tianguis.config import Settings, format_settings_error, get_settings
from tianguis.db.cache import TaxonomyCache
from tianguis.db.session import build_engine, build_sessionmaker
from tianguis.logging import configure_logging
from tianguis.mcp_server.auth import AuthService, BearerAuthMiddleware
from tianguis.mcp_server.ratelimit import SlidingWindowRateLimiter
from tianguis.mcp_server.tools import ToolServices, register_tools
from tianguis.workers.queue import RedisAdEventQueue


@dataclass(frozen=True, slots=True)
class ServerComponents:
    """Todo lo que construye la fábrica (sin estado en memoria del servidor)."""

    settings: Settings
    engine: AsyncEngine
    sessionmaker: async_sessionmaker[AsyncSession]
    redis: Redis
    auth_service: AuthService
    tools_services: ToolServices
    app: FastMCP[Any]


def build_server(settings: Settings) -> ServerComponents:
    """Construye engine + sessionmaker + Redis + servicios + FastMCP con tools.

    Ninguna conexión es real hasta usarse: el engine de SQLAlchemy, el pool de
    Redis y las sesiones son lazy.
    """
    engine = build_engine(settings.database_url.get_secret_value())
    sessionmaker = build_sessionmaker(engine)
    redis = Redis.from_url(settings.redis_url.get_secret_value(), decode_responses=True)
    auth_service = AuthService(sessionmaker, pepper=settings.token_pepper.get_secret_value())
    cache = TaxonomyCache(redis, sessionmaker, ttl_seconds=settings.taxonomy_cache_ttl_seconds)
    rate_limiter = SlidingWindowRateLimiter(
        redis,
        max_calls=settings.rate_limit_max,
        window_seconds=settings.rate_limit_window_seconds,
    )
    event_publisher = RedisAdEventQueue(
        redis,
        stream=settings.moderation_stream,
        group=settings.moderation_consumer_group,
        dlq_stream=settings.moderation_dlq_stream,
    )
    tools_services = ToolServices(
        settings=settings,
        sessionmaker=sessionmaker,
        redis=redis,
        cache=cache,
        rate_limiter=rate_limiter,
        event_publisher=event_publisher,
    )
    app = FastMCP(
        name=settings.app_name,
        host=settings.mcp_host,
        port=settings.mcp_port,
        stateless_http=settings.mcp_stateless_http,
        json_response=settings.mcp_json_response,
    )
    register_tools(app, tools_services)
    return ServerComponents(
        settings=settings,
        engine=engine,
        sessionmaker=sessionmaker,
        redis=redis,
        auth_service=auth_service,
        tools_services=tools_services,
        app=app,
    )


def create_app(settings: Settings | None = None) -> FastMCP[Any]:
    """Crea el servidor FastMCP según la configuración resuelta.

    API existente (tests de Fase 0/1): ``settings`` explícita o
    :func:`tianguis.config.get_settings`. Desde la Fase 2 el servidor registra
    las herramientas del contrato §4.
    """
    resolved = settings if settings is not None else get_settings()
    return build_server(resolved).app


def create_http_app(settings: Settings | None = None) -> ASGIApp:
    """App ASGI pura: Streamable HTTP del FastMCP tras ``BearerAuthMiddleware``.

    No conecta nada: las conexiones (Postgres/Redis) son lazy.
    """
    resolved = settings if settings is not None else get_settings()
    components = build_server(resolved)
    return BearerAuthMiddleware(components.app.streamable_http_app(), components.auth_service)


def main() -> None:
    """Arranca el servidor: configura el logging y sirve con uvicorn."""
    try:
        settings = get_settings()
    except ValidationError as exc:
        print(format_settings_error(exc), file=sys.stderr)
        raise SystemExit(2) from None
    configure_logging(settings)
    uvicorn.run(
        create_http_app(settings),
        host=settings.mcp_host,
        port=settings.mcp_port,
        log_config=None,
    )
