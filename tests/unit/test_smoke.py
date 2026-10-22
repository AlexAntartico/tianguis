import pytest

import tianguis


@pytest.mark.unit
def test_version_definida() -> None:
    assert tianguis.__version__
