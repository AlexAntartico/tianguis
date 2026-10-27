"""Configuración global de la suite de pruebas.

Aísla cada test de variables de entorno y de la caché de configuración para que
los resultados no dependan del entorno de quien ejecuta las pruebas.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

from tianguis.config import get_settings


@pytest.fixture(autouse=True)
def _isolate_tianguis_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Borra ``TIANGUIS_*`` del entorno y la caché de settings antes de cada test."""
    for name in list(os.environ):
        if name.upper().startswith("TIANGUIS_"):
            monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
