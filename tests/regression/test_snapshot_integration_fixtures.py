"""Regresión/snapshot del aislamiento de entorno de la suite (F2-05).

Cubre ``tests/conftest.py::_isolate_tianguis_env`` (fixture autouse): dorado
de las variables conservadas/borradas por el aislamiento y del reinicio de la
caché de ``get_settings``, usando el fixture REAL (sin fakes de la función).
"""

from __future__ import annotations

import os

import pytest
from syrupy.assertion import SnapshotAssertion

import tests.conftest as root_conftest
from tests.support import canonical_json
from tianguis.config import get_settings

pytestmark = pytest.mark.regression

#: Variables TIANGUIS_* fijadas antes de entrar al fixture (ajustes de app).
APP_VARS = {
    "TIANGUIS_APP_NAME": "app-golden",
    "TIANGUIS_TOKEN_PEPPER": "pepper-golden",
}

#: Variables TIANGUIS_TEST_* de infraestructura que el fixture conserva.
TEST_VARS = {
    "TIANGUIS_TEST_POSTGRES_URL": "postgresql://usuario:clave@host-golden/golden",
    "TIANGUIS_TEST_REDIS_URL": "redis://127.0.0.1:6379/0",
}


def test_isolate_tianguis_env__observable_golden(
    snapshot: SnapshotAssertion,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cubre ``_isolate_tianguis_env``: congela conservadas/borradas y restauración.

    Usa el fixture REAL: fija ``TIANGUIS_APP_NAME`` (ajuste de app) y
    ``TIANGUIS_TEST_POSTGRES_URL`` (infraestructura), llena la caché de
    ``get_settings``, ENTRA al fixture, verifica el estado interno (ajustes de
    app borrados, ``TIANGUIS_TEST_*`` conservadas, caché reiniciada) y al SALIR
    verifica que el entorno se restaura. El conjunto conservado/borrado se
    congela con ``canonical_json``.
    """
    for name, value in {**APP_VARS, **TEST_VARS}.items():
        monkeypatch.setenv(name, value)
    get_settings()  # llena la caché ANTES de entrar al fixture
    assert get_settings.cache_info().currsize == 1

    inner = pytest.MonkeyPatch()
    try:
        generator = root_conftest._isolate_tianguis_env.__wrapped__(inner)
        next(generator)  # --- dentro del fixture ---

        inside_tianguis = sorted(
            name for name in os.environ if name.upper().startswith("TIANGUIS_")
        )
        observable = {
            "inside": {
                "tianguis_vars": inside_tianguis,
                "app_name_env": os.environ.get("TIANGUIS_APP_NAME"),
                "settings_cache_cleared": get_settings.cache_info().currsize == 0,
                "settings_default_app_name": get_settings().app_name,
            }
        }

        with pytest.raises(StopIteration):
            next(generator)  # --- sale del fixture ---
        inner.undo()  # pytest restauraría el entorno al finalizar el fixture

        observable["after_exit"] = {
            name: os.environ.get(name) for name in {**APP_VARS, **TEST_VARS}
        }
    finally:
        inner.undo()

    # El dorado congela el conjunto conservado/borrado y la restauración.
    assert observable["inside"]["tianguis_vars"] == sorted(TEST_VARS)
    assert observable["inside"]["app_name_env"] is None
    assert observable["inside"]["settings_cache_cleared"] is True
    assert observable["inside"]["settings_default_app_name"] == "tianguis"
    assert observable["after_exit"] == {**APP_VARS, **TEST_VARS}

    assert canonical_json(observable) == snapshot
