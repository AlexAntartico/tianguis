"""Pruebas unitarias de metadatos del paquete (no de lógica de negocio)."""

from __future__ import annotations

import importlib.metadata

import pytest

import tianguis

pytestmark = pytest.mark.unit


def test_version__matches_installed_package_metadata() -> None:
    """``tianguis.__version__`` debe coincidir con la metadata de la distribución."""
    assert tianguis.__version__ == importlib.metadata.version("tianguis")
