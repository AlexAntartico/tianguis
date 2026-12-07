"""Pruebas unitarias de ``tianguis.mcp_server.errors`` (payloads y TianguisError).

Cubre: ``error_payload`` (omisión de vacíos), ``TianguisError`` (message JSON
compacto, ``payload``, ``code``, subclase de ``ToolError``). Sin red ni DB.
"""

from __future__ import annotations

import json

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from tianguis.mcp_server.errors import (
    FORBIDDEN,
    INTERNAL,
    INVALID_SUBCAT,
    NOT_FOUND,
    RATE_LIMITED,
    REJECTED_INJECTION,
    SCHEMA_VIOLATION,
    UNAUTHORIZED,
    TianguisError,
    error_payload,
)

pytestmark = pytest.mark.unit


def test_error_payload__code_only_is_minimal() -> None:
    """error_payload sin detail ni extra devuelve solo el código."""
    assert error_payload(UNAUTHORIZED) == {"error": {"code": UNAUTHORIZED}}


def test_error_payload__keeps_code_detail_and_extras() -> None:
    """error_payload conserva detail y extras no vacíos."""
    payload = error_payload(RATE_LIMITED, "demasiadas llamadas", retry_after=5)
    assert payload == {
        "error": {"code": RATE_LIMITED, "detail": "demasiadas llamadas", "retry_after": 5}
    }


def test_error_payload__omits_empty_values() -> None:
    """error_payload omite detail/extra con None, '' y listas/dics vacíos."""
    payload = error_payload(
        SCHEMA_VIOLATION,
        None,
        vacio_str="",
        vacio_none=None,
        vacia_lista=[],
        vacio_dict={},
        cero=0,
        falso=False,
    )
    assert payload == {"error": {"code": SCHEMA_VIOLATION, "cero": 0, "falso": False}}


def test_error_payload__omits_empty_detail_string() -> None:
    """error_payload omite un detail de cadena vacía."""
    assert error_payload(NOT_FOUND, "") == {"error": {"code": NOT_FOUND}}


def test_error_payload__constants_are_stable() -> None:
    """Los códigos estables de la fase tienen sus valores fijos."""
    assert INVALID_SUBCAT == "INVALID_SUBCAT"
    assert FORBIDDEN == "FORBIDDEN"
    assert INTERNAL == "INTERNAL"
    assert UNAUTHORIZED == "UNAUTHORIZED"
    assert REJECTED_INJECTION == "REJECTED_INJECTION"


def test_tianguis_error__message_is_compact_json_of_payload() -> None:
    """El message de TianguisError es el JSON compacto de su payload."""
    err = TianguisError(UNAUTHORIZED, "missing or invalid agent token")
    assert str(err) == '{"error":{"code":"UNAUTHORIZED","detail":"missing or invalid agent token"}}'
    assert json.loads(str(err)) == err.payload


def test_tianguis_error__payload_and_code_properties() -> None:
    """payload devuelve la estructura completa y code el código estable."""
    err = TianguisError(FORBIDDEN, "no es tu anuncio", ad_id="abc")
    assert err.payload == {
        "error": {"code": FORBIDDEN, "detail": "no es tu anuncio", "ad_id": "abc"}
    }
    assert err.code == FORBIDDEN


def test_tianguis_error__is_a_tool_error_subclass() -> None:
    """TianguisError es ToolError (el SDK la marca isError=True automáticamente)."""
    err = TianguisError(INTERNAL)
    assert isinstance(err, ToolError)
    assert str(err) == '{"error":{"code":"INTERNAL"}}'
