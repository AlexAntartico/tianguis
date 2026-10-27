"""Pruebas de integración de la infraestructura de datos: Postgres 16 + pgvector y Redis 7."""

from __future__ import annotations

import asyncpg
import pytest
import redis.asyncio as redis_async

pytestmark = pytest.mark.integration


async def test_postgres_container__serves_postgres16_with_pgvector(postgres_dsn: str) -> None:
    connection = await asyncpg.connect(postgres_dsn)
    try:
        assert await connection.fetchval("SELECT 1") == 1

        server_version_num = int(await connection.fetchval("SHOW server_version_num"))
        assert server_version_num // 10000 == 16

        await connection.execute("CREATE EXTENSION IF NOT EXISTS vector")
        extversion = await connection.fetchval(
            "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
        )
        assert extversion
    finally:
        await connection.close()


async def test_redis_container__serves_redis7(redis_address: tuple[str, int]) -> None:
    host, port = redis_address
    client = redis_async.Redis(host=host, port=port, decode_responses=True)
    try:
        assert await client.ping() is True

        info = await client.info("server")
        assert info["redis_version"].split(".")[0] == "7"

        await client.set("tianguis:ping", "pong", ex=30)
        assert await client.get("tianguis:ping") == "pong"
    finally:
        await client.aclose()
