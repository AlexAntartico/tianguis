"""Entorno de Alembic asíncrono (asyncpg) para tianguis.

Resuelve la URL así: si ``sqlalchemy.url`` tiene valor (inyectado por tests o
CLI), la usa; si no, usa ``Settings().database_url`` (variable de entorno
``TIANGUIS_DATABASE_URL``). Los comandos se ejecutan con ``asyncio.run`` desde
contextos síncronos (los fixtures de prueba son síncronos, sin loop activo).
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from tianguis.config import Settings
from tianguis.domain.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    """URL inyectada vía ``sqlalchemy.url`` o ``TIANGUIS_DATABASE_URL``."""
    injected = config.get_main_option("sqlalchemy.url")
    if injected:
        return injected
    return Settings().database_url.get_secret_value()


def run_migrations_offline() -> None:
    """Modo offline: emite SQL a stdout sin conectar a la base."""
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _run_migrations_on_connection(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_async_migrations() -> None:
    """Crea un engine async (asyncpg) y corre las migraciones sobre él."""
    configuration = config.get_section(config.config_ini_section) or {}
    configuration["sqlalchemy.url"] = _database_url()
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(_run_migrations_on_connection)
    await connectable.dispose()


def run_migrations_online() -> None:
    """Modo online: ``asyncio.run`` para servir a llamadas síncronas."""
    asyncio.run(_run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
