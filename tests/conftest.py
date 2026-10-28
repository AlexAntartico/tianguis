"""Configuración global de la suite de pruebas.

Aísla cada test de variables de entorno y de la caché de configuración para que
los resultados no dependan del entorno de quien ejecuta las pruebas.

Excepción: las variables ``TIANGUIS_TEST_*`` de infraestructura (URLs de
servicios reales de respaldo para los fixtures de integración, ver
``tests/integration/conftest.py``) se conservan porque no son ajustes de la
aplicación: solo las leen los fixtures de tests.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

from tianguis.config import get_settings

#: Variables de infraestructura de pruebas que NO se borran: apuntan a
#: servicios reales externos usados por los fixtures de integración cuando
#: no hay runtime de contenedores.
PRESERVED_TEST_ENV_VARS = frozenset(
    {
        "TIANGUIS_TEST_POSTGRES_URL",
        "TIANGUIS_TEST_REDIS_URL",
    }
)


@pytest.fixture(autouse=True)
def _isolate_tianguis_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Borra ``TIANGUIS_*`` del entorno y la caché de settings antes de cada test.

    Conserva las variables listadas en ``PRESERVED_TEST_ENV_VARS``.
    """
    for name in list(os.environ):
        if name.upper().startswith("TIANGUIS_") and name not in PRESERVED_TEST_ENV_VARS:
            monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
