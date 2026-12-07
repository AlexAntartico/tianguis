"""Errores MCP con códigos estables (docs/phases/FASE-2-PLAN.md D1).

Toda herramienta reporta fallos como ``isError=true`` con contenido JSON
compacto y estable ``{"error":{"code":"<CÓDIGO>","detail":"<mensaje corto>"}}``
vía ``ToolError`` del SDK: nunca stack traces ni texto libre de excepciones.
"""

from __future__ import annotations

import json
from typing import Any

from mcp.server.fastmcp.exceptions import ToolError

INVALID_CAT = "INVALID_CAT"
INVALID_SUBCAT = "INVALID_SUBCAT"
SCHEMA_VIOLATION = "SCHEMA_VIOLATION"
RATE_LIMITED = "RATE_LIMITED"
UNAUTHORIZED = "UNAUTHORIZED"
FORBIDDEN = "FORBIDDEN"
NOT_FOUND = "NOT_FOUND"
INTERNAL = "INTERNAL"
REJECTED_INJECTION = "REJECTED_INJECTION"


def _is_empty(value: Any) -> bool:
    """``True`` para valores vacíos que se omiten del payload (``None``/``""``/``[]``/``{}``)."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value
    if isinstance(value, (list, dict)):
        return not value
    return False


def error_payload(code: str, detail: str | None = None, **extra: Any) -> dict[str, Any]:
    """Construye ``{"error": {"code": code, "detail": detail?, **extra?}}``.

    Omite ``detail`` y las claves de ``extra`` con valores vacíos
    (``None``, ``""``, ``[]``, ``{}``); el resto se conserva tal cual.
    """
    error: dict[str, Any] = {"code": code}
    if not _is_empty(detail):
        error["detail"] = detail
    for key, value in extra.items():
        if not _is_empty(value):
            error[key] = value
    return {"error": error}


class TianguisError(ToolError):
    """Error de negocio con código estable. El mensaje es el JSON compacto del payload."""

    def __init__(self, code: str, detail: str | None = None, **extra: Any) -> None:
        self._code = code
        self._payload = error_payload(code, detail, **extra)
        super().__init__(json.dumps(self._payload, separators=(",", ":")))

    @property
    def payload(self) -> dict[str, Any]:
        """Payload completo del error (estructura ``{"error": {...}}``)."""
        return self._payload

    @property
    def code(self) -> str:
        """Código estable del error (p. ej. ``UNAUTHORIZED``)."""
        return self._code
