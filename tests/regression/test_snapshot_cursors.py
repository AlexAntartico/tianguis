"""Regresión del formato del cursor firmado (D4): caso dorado congelado.

El snapshot congela el cursor EXACTO para una posición y clave fijas: si el
formato (``<mensaje>.<firma>``, base64url sin padding, JSON compacto con
``created_at`` primero, HMAC-SHA256) cambia, este dorado falla.
"""

from __future__ import annotations

import base64
import json
import uuid
from datetime import UTC, datetime

import pytest
from syrupy.assertion import SnapshotAssertion

from tianguis.mcp_server.cursors import decode_cursor, encode_cursor

pytestmark = pytest.mark.regression

SIGNING_KEY = "regression-cursor-key-0001"
CREATED_AT = datetime(2025, 1, 2, 3, 4, 5, tzinfo=UTC)
AD_ID = uuid.UUID("12345678-1234-5678-1234-567812345678")


def test_encode_cursor__signed_format_golden_snapshot(snapshot: SnapshotAssertion) -> None:
    """Congela el cursor firmado exacto y las invariantes de su formato (D4)."""
    cursor = encode_cursor(CREATED_AT, AD_ID, signing_key=SIGNING_KEY)

    # Invariantes del formato, además del valor congelado:
    message, _signature = cursor.split(".")
    assert "=" not in cursor  # base64url sin padding
    payload = json.loads(base64.urlsafe_b64decode(message + "=" * (-len(message) % 4)))
    assert payload == {"created_at": "2025-01-02T03:04:05+00:00", "id": str(AD_ID)}
    assert decode_cursor(cursor, signing_key=SIGNING_KEY) == (CREATED_AT, AD_ID)

    assert snapshot == cursor
