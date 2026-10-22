import pytest

import tianguis


@pytest.mark.regression
def test_paquete_importable() -> None:
    # Reemplazar por regresiones reales; cada bug corregido agrega un test aqui.
    assert tianguis.__name__ == "tianguis"
