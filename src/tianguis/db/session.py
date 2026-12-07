"""Fábricas de engine y sessionmaker asíncronos para PostgreSQL.

Módulo deliberadamente pequeño y sin estado global: cada componente pide sus
dependencias (DSN, engine) y construye lo que necesita.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def build_engine(dsn: str) -> AsyncEngine:
    """Crea el ``AsyncEngine`` con ``pool_pre_ping`` y ``hide_parameters``.

    ``hide_parameters=True`` (F2-01) es defensa adicional: aunque el
    middleware de auth ya no deja escapar el traceback, el engine tampoco
    debe formatear los parámetros SQL en los mensajes de error, de modo que
    un fallo de infraestructura no pueda persistir el ``token_hash`` ni
    otros valores en los logs.
    """
    return create_async_engine(dsn, pool_pre_ping=True, hide_parameters=True)


def build_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Crea un ``async_sessionmaker`` que no expira objetos al hacer ``commit``."""
    return async_sessionmaker(engine, expire_on_commit=False)
