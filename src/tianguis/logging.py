"""Configuración structlog (D8): eventos JSON, sin datos sensibles.

Los logs de tianguis son eventos JSON (una línea por evento) con nivel, marca
de tiempo ISO-8601 UTC y campos estructurados. El procesador
:func:`redact_sensitive` ELIMINA del evento toda clave sensible
(:data:`SENSITIVE_KEYS`): tokens, hashes, pepper, cabeceras de autorización y
``untrusted_text`` nunca llegan al log.
"""

from __future__ import annotations

from collections.abc import MutableMapping
from typing import Any, Final

import structlog

from tianguis.config import Settings

#: Claves que NUNCA aparecen en un evento de log (se eliminan, no se enmascaran).
SENSITIVE_KEYS: Final[frozenset[str]] = frozenset(
    {
        "token",
        "agent_token",
        "token_hash",
        "pepper",
        "authorization",
        "password",
        "untrusted_text",
        "api_key",
        "jev_api_key",
        "deepseek_api_key",
        "cursor_signing_key",
    }
)


def redact_sensitive(
    logger: Any, method_name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """Procesador structlog: ELIMINA toda clave de SENSITIVE_KEYS del evento."""
    _ = logger, method_name  # firma estándar de procesador structlog
    for key in SENSITIVE_KEYS:
        event_dict.pop(key, None)
    return event_dict


def configure_logging(settings: Settings) -> None:
    """Configura structlog con la cadena fija de procesadores (plan D8).

    ``settings`` se recibe para futuras opciones (p. ej. nivel mínimo por
    entorno); la cadena de procesadores es:
    ``[redact_sensitive, add_log_level, TimeStamper(fmt="iso", utc=True),
    JSONRenderer()]``.
    """
    _ = settings
    structlog.configure(
        processors=[
            redact_sensitive,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.JSONRenderer(),
        ],
    )
