"""Cliente MCP de prueba reutilizable sobre el transporte en memoria del SDK.

Motivo de diseño: el SDK usa un *task group* de anyio para el transporte en
memoria. Un fixture ``async`` de pytest-asyncio no puede mantener ese context
manager abierto entre setup y teardown (el finalizador corre en otra tarea), así
que :class:`MCPTestClient` abre y cierra una sesión completa dentro de la misma
tarea del test en cada operación. No abre puertos ni usa red externa.

Uso básico::

    tools = await mcp_client.list_tools()
    result = await mcp_client.call_tool("test_echo", {"text": "hola"})

Para operaciones que no están envueltas, usar la sesión explícita::

    async with mcp_client.session() as session:
        ...
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from typing import Any, TypeVar

from mcp.client.session import ClientSession
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import CallToolResult, InitializeResult, ListToolsResult

from tianguis.config import Settings
from tianguis.mcp_server.app import create_app

#: Nombre de la herramienta que registra :func:`build_test_app` (solo pruebas).
TEST_TOOL_NAME = "test_echo"

_T = TypeVar("_T")


def build_test_app(settings: Settings | None = None) -> FastMCP[Any]:
    """Crea el servidor real con una herramienta *solo de pruebas*.

    Así el cliente ejercita el punto de entrada real (``create_app``) sin
    exponer herramientas de negocio antes de tiempo.
    """
    app = create_app(settings if settings is not None else Settings(_env_file=None))

    @app.tool(name=TEST_TOOL_NAME, description="Devuelve el texto recibido (solo pruebas).")
    def echo(text: str) -> str:
        return text

    return app


class MCPTestClient:
    """Cliente de prueba: sesiones en memoria abiertas por operación."""

    def __init__(self, app: FastMCP[Any]) -> None:
        self.app = app

    @asynccontextmanager
    async def session(self) -> AsyncIterator[ClientSession]:
        """Sesión MCP inicializada, ligada a la tarea que la solicita."""
        async with create_connected_server_and_client_session(self.app) as session:
            await session.initialize()
            yield session

    async def _with_session(
        self, operation: Callable[[ClientSession], Coroutine[Any, Any, _T]]
    ) -> _T:
        async with self.session() as session:
            return await operation(session)

    async def initialize(self) -> InitializeResult:
        return await self._with_session(lambda session: session.initialize())

    async def list_tools(self) -> ListToolsResult:
        return await self._with_session(lambda session: session.list_tools())

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> CallToolResult:
        return await self._with_session(
            lambda session: session.call_tool(name, arguments if arguments is not None else {})
        )
