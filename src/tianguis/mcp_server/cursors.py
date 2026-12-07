"""Cursores opacos firmados (HMAC-SHA256) para la paginación de search_ads.

Un cursor tiene la forma ``<mensaje>.<firma>``:

- ``mensaje``: base64url (sin padding) del JSON compacto
  ``{"created_at": <ISO-8601>, "id": <uuid str>}``, serializado con
  ``separators=(",", ":")`` y las claves en ese orden.
- ``firma``: base64url (sin padding) del HMAC-SHA256 de ``mensaje`` con la
  ``signing_key``.

Cualquier cursor alterado o malformado se rechaza con :class:`CursorError`.
Módulo puro: sin I/O, sin settings y sin estado global (decisión D4 de
``docs/phases/FASE-2-PLAN.md``).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import uuid
from datetime import datetime


class CursorError(ValueError):
    """Cursor inválido, alterado o malformado."""


def encode_cursor(created_at: datetime, ad_id: uuid.UUID, *, signing_key: str) -> str:
    """Codifica la posición ``(created_at, ad_id)`` como cursor firmado.

    ``created_at`` debe tener zona horaria; si es ``naive`` se lanza
    :class:`CursorError`. La codificación es determinista: la misma posición
    con la misma clave produce siempre el mismo cursor.
    """
    if not isinstance(signing_key, str):
        raise CursorError("signing_key debe ser texto")
    if created_at.tzinfo is None or created_at.utcoffset() is None:
        raise CursorError("created_at debe tener zona horaria")
    payload = json.dumps(
        {"created_at": created_at.isoformat(), "id": str(ad_id)},
        separators=(",", ":"),
    )
    message = _b64url_encode(payload.encode("utf-8"))
    return f"{message}.{_sign(message, signing_key)}"


def decode_cursor(cursor: str, *, signing_key: str) -> tuple[datetime, uuid.UUID]:
    """Decodifica y verifica un cursor firmado.

    Devuelve la posición ``(created_at, ad_id)`` que el cursor representa. El
    formato ``<mensaje>.<firma>`` se valida, ambos campos se decodifican de
    base64url, la firma se verifica en tiempo constante con
    :func:`hmac.compare_digest` y el JSON se reconstruye en
    ``(datetime, uuid.UUID)``.

    Cualquier problema (formato, base64 corrupto, firma inválida, JSON
    inválido, claves faltantes, ``datetime`` naive o UUID inválido) se
    traduce a :class:`CursorError`; no escapa ninguna otra excepción.
    """
    if not isinstance(cursor, str):
        raise CursorError("el cursor debe ser texto")
    if not isinstance(signing_key, str):
        raise CursorError("signing_key debe ser texto")
    try:
        return _decode_cursor(cursor, signing_key)
    except CursorError:
        raise
    except (TypeError, KeyError, ValueError) as exc:
        raise CursorError("cursor inválido, alterado o malformado") from exc


def _decode_cursor(cursor: str, signing_key: str) -> tuple[datetime, uuid.UUID]:
    """Cuerpo de :func:`decode_cursor`; sus errores los traduce el envoltorio."""
    parts = cursor.split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise CursorError("el cursor debe tener la forma <mensaje>.<firma>")
    message, signature = parts

    message_bytes = _b64url_decode(message)
    _b64url_decode(signature)  # valida que la firma también sea base64url

    if not hmac.compare_digest(_sign(message, signing_key), signature):
        raise CursorError("firma del cursor inválida")

    payload = json.loads(message_bytes)
    if not isinstance(payload, dict):
        raise CursorError("el payload del cursor no es un objeto JSON")
    if "created_at" not in payload or "id" not in payload:
        raise CursorError("faltan claves en el payload del cursor")
    raw_created_at = payload["created_at"]
    raw_id = payload["id"]
    if not isinstance(raw_created_at, str) or not isinstance(raw_id, str):
        raise CursorError("tipos inválidos en el payload del cursor")

    created_at = datetime.fromisoformat(raw_created_at)
    if created_at.tzinfo is None or created_at.utcoffset() is None:
        raise CursorError("created_at del cursor sin zona horaria")
    return created_at, uuid.UUID(raw_id)


def _b64url_encode(raw: bytes) -> str:
    """Codifica en base64url sin padding."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    """Decodifica base64url sin padding; lo inválido lanza ValueError."""
    padded = data + "=" * (-len(data) % 4)
    return base64.b64decode(padded, altchars=b"-_", validate=True)


def _sign(message: str, signing_key: str) -> str:
    """Firma ``mensaje`` con HMAC-SHA256 y devuelve la firma en base64url."""
    digest = hmac.new(signing_key.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).digest()
    return _b64url_encode(digest)
