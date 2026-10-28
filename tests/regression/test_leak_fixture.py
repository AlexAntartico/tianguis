"""Regresión del escáner de fugas: dorado de hallazgos sobre un fixture conocido.

``tests/regression/samples/leaky_fixture.txt`` contiene fugas sintéticas a
propósito (rutas ``/home``, ``/Users``, ``/mnt``, unidad de Windows y un UUID de
ejemplo de RFC 4122) mezcladas con líneas limpias (rutas relativas,
placeholders ``<repo>``/``<user>``, escapes como ``categories:\\n``). El dorado
congela exactamente qué líneas se detectan, con qué patrón y en qué orden, de
modo que un debilitamiento accidental de los patrones rompa el test.

El fixture está exento del escaneo del repo vía ``.leakignore``
(``all:tests/regression/samples/**``); este test también verifica que la
exención real del repo sigue cubriendo el fixture.
"""

from __future__ import annotations

import pytest
from scripts.check_leaks import is_exempt, load_leakignore, scan_text
from syrupy.assertion import SnapshotAssertion

from tests.support import canonical_json

pytestmark = pytest.mark.regression

FIXTURE_PATH = "tests/regression/samples/leaky_fixture.txt"


def _load_fixture() -> str:
    with open(FIXTURE_PATH, encoding="utf-8") as fixture_file:
        return fixture_file.read()


def test_scan_text__fixture_findings_match_golden(snapshot: SnapshotAssertion) -> None:
    findings = scan_text(FIXTURE_PATH, _load_fixture(), exemptions=[])

    rendered = [
        {
            "path": finding.path,
            "line_number": finding.line_number,
            "pattern": finding.pattern,
            "line": finding.line,
        }
        for finding in findings
    ]

    assert canonical_json(rendered) == snapshot


def test_leakignore__exempts_the_regression_fixture_in_the_real_repo() -> None:
    from pathlib import Path

    exemptions = load_leakignore(Path(__file__).resolve().parents[2])

    for pattern in ("ruta_absoluta", "uuid"):
        assert is_exempt(FIXTURE_PATH, pattern, exemptions), pattern


def test_scan_text__uppercase_uuid_golden() -> None:
    identifier = "3F2504E0-4F89-41D3-9A0C-0305E82C3301"
    findings = scan_text("id.txt", identifier, [])
    assert [(f.path, f.line_number, f.pattern, f.line) for f in findings] == [
        ("id.txt", 1, "uuid", identifier)
    ]
