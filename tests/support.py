"""Utilidades compartidas por la suite de pruebas (no es código de producción)."""

from __future__ import annotations

import json
from typing import Any


def canonical_json(value: Any) -> str:
    """Serializa de forma determinista (snapshots y comparaciones estables)."""
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)
