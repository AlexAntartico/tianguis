"""Pruebas unitarias de :mod:`tianguis.mcp_server.cursors` (cursores firmados)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime, timedelta, timezone

import pytest

from tianguis.mcp_server.cursors import CursorError, decode_cursor, encode_cursor

pytestmark = pytest.mark.unit

SIGNING_KEY = "clave-de-prueba-de-cursos-0001"
WRONG_KEY = "clave-equivocada-de-prueba-9999"

AD_ID = uuid.UUID("12345678-1234-5678-1234-567812345678")
OTHER_AD_ID = uuid.UUID("ffffffff-eeee-dddd-cccc-bbbbbbbbbbbb")

#: Pares de prueba: datetime con distintas zonas horarias y UUIDs distintos.
PAIRS: list[tuple[datetime, uuid.UUID]] = [
    (datetime(2025, 1, 2, 3, 4, 5, tzinfo=UTC), AD_ID),
    (
        datetime(2024, 2, 29, 23, 59, 59, 999999, tzinfo=timezone(timedelta(hours=-6))),
        OTHER_AD_ID,
    ),
    (
        datetime(2023, 12, 31, 12, 0, 0, tzinfo=timezone(timedelta(hours=5, minutes=30))),
        uuid.UUID("00000000-0000-0000-0000-000000000001"),
    ),
    (
        datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone(timedelta(hours=14))),
        uuid.UUID("aaaabbbb-cccc-dddd-eeee-ffff00001111"),
    ),
]


def _sign(message: str, key: str) -> str:
    """Firma según el contrato: HMAC-SHA256 en base64url sin padding."""
    digest = hmac.new(key.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _encode_raw(text: str) -> str:
    """Codifica texto en base64url sin padding."""
    return base64.urlsafe_b64encode(text.encode("utf-8")).rstrip(b"=").decode("ascii")


def _encode_json(payload: object) -> str:
    """Serializa un payload a JSON compacto y lo codifica en base64url sin padding."""
    return _encode_raw(json.dumps(payload, separators=(",", ":")))


def _decode_raw(message: str) -> str:
    """Decodifica un mensaje base64url sin padding a texto."""
    padded = message + "=" * (-len(message) % 4)
    return base64.b64decode(padded, altchars=b"-_", validate=True).decode("utf-8")


def _signed(payload: object, key: str) -> str:
    """Cursor completo armado a mano: mensaje JSON firmado con ``key``."""
    message = _encode_json(payload)
    return f"{message}.{_sign(message, key)}"


# --- encode_cursor ------------------------------------------------------------


def test_encode_cursor__is_deterministic_for_same_position() -> None:
    created_at, ad_id = PAIRS[0]

    first = encode_cursor(created_at, ad_id, signing_key=SIGNING_KEY)
    second = encode_cursor(created_at, ad_id, signing_key=SIGNING_KEY)

    assert first == second


def test_encode_cursor__differs_for_other_ad_id() -> None:
    created_at, ad_id = PAIRS[0]

    first = encode_cursor(created_at, ad_id, signing_key=SIGNING_KEY)
    second = encode_cursor(created_at, OTHER_AD_ID, signing_key=SIGNING_KEY)

    assert first != second


def test_encode_cursor__writes_compact_json_with_created_at_first() -> None:
    created_at = datetime(2025, 1, 2, 3, 4, 5, tzinfo=timezone(timedelta(hours=-6)))

    cursor = encode_cursor(created_at, AD_ID, signing_key=SIGNING_KEY)
    message, signature = cursor.split(".")

    assert _decode_raw(message) == (
        '{"created_at":"2025-01-02T03:04:05-06:00","id":"12345678-1234-5678-1234-567812345678"}'
    )
    assert "=" not in message
    assert "=" not in signature
    assert signature == _sign(message, SIGNING_KEY)


def test_encode_cursor__rejects_naive_datetime() -> None:
    naive = datetime(2025, 1, 2, 3, 4, 5)

    with pytest.raises(CursorError):
        encode_cursor(naive, AD_ID, signing_key=SIGNING_KEY)


# --- decode_cursor: ida y vuelta ----------------------------------------------


def test_decode_cursor__reverses_encode_cursor_exactly_for_multiple_pairs() -> None:
    for created_at, ad_id in PAIRS:
        cursor = encode_cursor(created_at, ad_id, signing_key=SIGNING_KEY)

        decoded = decode_cursor(cursor, signing_key=SIGNING_KEY)

        assert decoded == (created_at, ad_id)
        assert decoded[0].isoformat() == created_at.isoformat()
        assert decoded[1] == ad_id


def test_decode_cursor__distinct_cursors_decode_to_distinct_positions() -> None:
    created_at, ad_id = PAIRS[0]
    first = encode_cursor(created_at, ad_id, signing_key=SIGNING_KEY)
    second = encode_cursor(created_at, OTHER_AD_ID, signing_key=SIGNING_KEY)
    third = encode_cursor(PAIRS[1][0], ad_id, signing_key=SIGNING_KEY)

    positions = {
        decode_cursor(first, signing_key=SIGNING_KEY),
        decode_cursor(second, signing_key=SIGNING_KEY),
        decode_cursor(third, signing_key=SIGNING_KEY),
    }

    assert len(positions) == 3


# --- decode_cursor: rechazos --------------------------------------------------


def test_decode_cursor__rejects_tampered_signature() -> None:
    created_at, ad_id = PAIRS[0]
    cursor = encode_cursor(created_at, ad_id, signing_key=SIGNING_KEY)
    message, signature = cursor.split(".")
    flipped = ("A" if signature[0] != "A" else "B") + signature[1:]

    with pytest.raises(CursorError):
        decode_cursor(f"{message}.{flipped}", signing_key=SIGNING_KEY)


def test_decode_cursor__rejects_tampered_payload_forged_with_wrong_key() -> None:
    created_at, ad_id = PAIRS[0]
    cursor = encode_cursor(created_at, ad_id, signing_key=SIGNING_KEY)
    message, _signature = cursor.split(".")
    payload = _decode_raw(message)
    index = payload.index("2025")
    tampered = payload[:index] + "3" + payload[index + 1 :]
    assert tampered != payload

    forged_message = _encode_raw(tampered)
    forged = f"{forged_message}.{_sign(forged_message, WRONG_KEY)}"

    with pytest.raises(CursorError):
        decode_cursor(forged, signing_key=SIGNING_KEY)


def test_decode_cursor__rejects_tampered_payload_without_resigning() -> None:
    created_at, ad_id = PAIRS[0]
    cursor = encode_cursor(created_at, ad_id, signing_key=SIGNING_KEY)
    message, signature = cursor.split(".")
    payload = _decode_raw(message)
    index = payload.index("2025")
    tampered = payload[:index] + "7" + payload[index + 1 :]
    forged_message = _encode_raw(tampered)

    with pytest.raises(CursorError):
        decode_cursor(f"{forged_message}.{signature}", signing_key=SIGNING_KEY)


def test_decode_cursor__rejects_wrong_signing_key() -> None:
    created_at, ad_id = PAIRS[0]
    cursor = encode_cursor(created_at, ad_id, signing_key=SIGNING_KEY)

    with pytest.raises(CursorError):
        decode_cursor(cursor, signing_key=WRONG_KEY)


def test_decode_cursor__rejects_corrupt_base64() -> None:
    created_at, ad_id = PAIRS[0]
    cursor = encode_cursor(created_at, ad_id, signing_key=SIGNING_KEY)
    message, signature = cursor.split(".")

    with pytest.raises(CursorError):
        decode_cursor(f"!!!corrupto!!!.{signature}", signing_key=SIGNING_KEY)
    with pytest.raises(CursorError):
        decode_cursor(f"{message}.??corrupta??", signing_key=SIGNING_KEY)
    with pytest.raises(CursorError):
        decode_cursor(f"a.{signature}", signing_key=SIGNING_KEY)


def test_decode_cursor__rejects_signed_json_that_is_not_a_cursor_payload() -> None:
    with pytest.raises(CursorError):
        decode_cursor(_signed({"foo": 1}, SIGNING_KEY), signing_key=SIGNING_KEY)


def test_decode_cursor__rejects_signed_payload_with_naive_datetime() -> None:
    payload = {"created_at": "2025-01-02T03:04:05", "id": str(AD_ID)}

    with pytest.raises(CursorError):
        decode_cursor(_signed(payload, SIGNING_KEY), signing_key=SIGNING_KEY)


def test_decode_cursor__rejects_signed_payload_with_invalid_uuid() -> None:
    created_at, _ad_id = PAIRS[0]
    payload = {"created_at": created_at.isoformat(), "id": "no-es-un-uuid"}

    with pytest.raises(CursorError):
        decode_cursor(_signed(payload, SIGNING_KEY), signing_key=SIGNING_KEY)


def test_decode_cursor__rejects_cursor_without_dot() -> None:
    with pytest.raises(CursorError):
        decode_cursor("mensajefirmadosinpunto", signing_key=SIGNING_KEY)


def test_decode_cursor__rejects_empty_cursor() -> None:
    with pytest.raises(CursorError):
        decode_cursor("", signing_key=SIGNING_KEY)


def test_decode_cursor__rejects_bare_dot() -> None:
    with pytest.raises(CursorError):
        decode_cursor(".", signing_key=SIGNING_KEY)


def test_decode_cursor__rejects_empty_message_or_empty_signature() -> None:
    with pytest.raises(CursorError):
        decode_cursor(".ZmlybWE=", signing_key=SIGNING_KEY)
    with pytest.raises(CursorError):
        decode_cursor("bWVuc2FqZQ==.", signing_key=SIGNING_KEY)


# --- decode_cursor: nunca escapa una excepción que no sea CursorError ----------


def test_decode_cursor__always_raises_cursor_error_never_any_other_exception() -> None:
    created_at, ad_id = PAIRS[0]
    valid = encode_cursor(created_at, ad_id, signing_key=SIGNING_KEY)
    message, signature = valid.split(".")

    malformed: list[object] = [
        # Formato roto.
        "",
        ".",
        "abc",
        ".abc",
        "abc.",
        "a.b.c",
        "....",
        # Base64 corrupto.
        "!!!.???",
        f"{message}.??",
        f"@@@.{signature}",
        # Firma alterada o clave equivocada.
        f"{message}.{'A' * len(signature)}",
        # Payloads firmados con la clave correcta pero que no son cursores válidos.
        _signed({"foo": 1}, SIGNING_KEY),
        _signed([1, 2], SIGNING_KEY),
        _signed("hola", SIGNING_KEY),
        _signed({"created_at": "2025-01-02T03:04:05", "id": str(AD_ID)}, SIGNING_KEY),
        _signed({"created_at": created_at.isoformat()}, SIGNING_KEY),
        _signed({"id": str(AD_ID)}, SIGNING_KEY),
        _signed({"created_at": created_at.isoformat(), "id": 123}, SIGNING_KEY),
        _signed({"created_at": created_at.isoformat(), "id": 123.4}, SIGNING_KEY),
        _signed({"created_at": created_at.isoformat(), "id": {"x": 1}}, SIGNING_KEY),
        _signed({"created_at": created_at.isoformat(), "id": None}, SIGNING_KEY),
        _signed({"created_at": "ayer", "id": str(AD_ID)}, SIGNING_KEY),
        # No es texto (la interfaz pide str, pero nunca escapa otra excepción).
        None,
        123,
        b"abc.def",
        ["abc.def"],
    ]

    for candidate in malformed:
        with pytest.raises(CursorError) as excinfo:
            decode_cursor(candidate, signing_key=SIGNING_KEY)  # type: ignore[arg-type]
        assert type(excinfo.value) is CursorError

    with pytest.raises(CursorError) as excinfo:
        decode_cursor(valid, signing_key=WRONG_KEY)
    assert type(excinfo.value) is CursorError
