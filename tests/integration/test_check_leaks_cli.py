"""Integración de ``make check-leaks`` sobre repositorios temporales.

Ejecuta el target real (copia del ``Makefile`` y de ``scripts/check_leaks.py``
en un directorio temporal) y también sobre el propio repositorio, que debe
estar limpio salvo las excepciones explícitas de ``.leakignore``.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]

REQUIRES_MAKE = pytest.mark.skipif(
    shutil.which("make") is None, reason="make no está instalado en este entorno"
)


def _prepare_repo(tmp_path: Path, files: dict[str, str]) -> None:
    """Crea un repo mínimo con Makefile y el escáner reales."""
    shutil.copy(REPO_ROOT / "Makefile", tmp_path / "Makefile")
    (tmp_path / "scripts").mkdir()
    shutil.copy(REPO_ROOT / "scripts" / "check_leaks.py", tmp_path / "scripts" / "check_leaks.py")
    for relative, content in files.items():
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _run_make_check_leaks(repo: Path) -> subprocess.CompletedProcess[str]:
    make = shutil.which("make")
    assert make is not None  # los tests que lo usan hacen skip si no hay make
    return subprocess.run(  # noqa: S603 (binario y argumentos fijos del test)
        [make, "check-leaks"],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


@pytest.mark.skipif(shutil.which("make") is None, reason="make no está instalado")
def test_check_leaks__passes_on_a_clean_temporary_repo(tmp_path: Path) -> None:
    _prepare_repo(tmp_path, {"src/app.py": "VALUE = 1\n"})

    result = _run_make_check_leaks(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "sin fugas detectadas" in result.stdout


@pytest.mark.skipif(shutil.which("make") is None, reason="make no está instalado")
def test_check_leaks__fails_on_a_leaky_temporary_repo(tmp_path: Path) -> None:
    _prepare_repo(
        tmp_path,
        {
            "docs/notas.md": "backup en /home/<user>/app y /mnt/datos\n",
            "src/ids.py": 'REQ = "3f2504e0-4f89-41d3-9a0c-0305e82c3301"\n',
        },
    )

    result = _run_make_check_leaks(tmp_path)

    # GNU make sale con 2 cuando la receta falla; el criterio es "no cero".
    assert result.returncode != 0
    assert "docs/notas.md:1: [ruta_absoluta]" in result.stdout
    assert "src/ids.py:1: [uuid]" in result.stdout
    assert "2 posibles fugas" in result.stdout


@pytest.mark.skipif(shutil.which("make") is None, reason="make no está instalado")
def test_check_leaks__leakignore_exempts_known_exceptions(tmp_path: Path) -> None:
    _prepare_repo(
        tmp_path,
        {
            ".leakignore": "uuid:tests/**\n",
            "tests/fixture.py": 'ID = "3f2504e0-4f89-41d3-9a0c-0305e82c3301"\n',
            "src/app.py": "VALUE = 1\n",
        },
    )

    result = _run_make_check_leaks(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr


def test_check_leaks__the_real_repository_is_clean() -> None:
    """El repo real pasa el escáner con las excepciones explícitas de .leakignore."""
    result = subprocess.run(
        [sys.executable, "scripts/check_leaks.py"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "sin fugas detectadas" in result.stdout


@pytest.mark.parametrize(
    "identifier",
    [
        "3F2504E0-4F89-41D3-9A0C-0305E82C3301",
        "3f2504E0-4F89-41d3-9A0c-0305e82C3301",
    ],
)
def test_scan_text__uuid_case_variants_through_cli(tmp_path: Path, identifier: str) -> None:
    _prepare_repo(tmp_path, {"id.txt": identifier})
    result = _run_make_check_leaks(tmp_path)
    assert result.returncode != 0
    assert f"id.txt:1: [uuid] {identifier}" in result.stdout
