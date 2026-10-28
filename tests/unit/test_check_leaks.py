"""Pruebas unitarias del escáner de fugas ``scripts/check_leaks.py`` (sin repo real)."""

from __future__ import annotations

from pathlib import Path

import pytest
from scripts.check_leaks import (
    Finding,
    _glob_matches,
    _is_binary,
    find_leaks,
    format_findings,
    is_exempt,
    iter_files,
    load_leakignore,
    main,
    parse_leakignore,
    scan_text,
)

pytestmark = pytest.mark.unit

LEAKY_PATHS = [
    "/home/<user>/proyectos/app",
    "/Users/alice/Library",
    "/mnt/datos",
    "C:\\Users\\bob\\docs",
    "D:\\trabajo\\notas.txt",
]

CLEAN_PATHS = [
    "src/tianguis/config.py",
    "docs/ARCHITECTURE.md",
    "<repo>/seeds/taxonomy.yaml",
    "<user>@example.com",
    "categories:\\n",  # escape en una cadena, no una unidad de Windows
    "version: 1",
]


def test_patterns__detect_absolute_user_paths() -> None:
    for line in LEAKY_PATHS:
        findings = scan_text("f.txt", f"path: {line}", [])
        assert [f.pattern for f in findings] == ["ruta_absoluta"], line


def test_patterns__detect_uuid_identifiers() -> None:
    findings = scan_text("f.txt", "id: 3f2504e0-4f89-41d3-9a0c-0305e82c3301", [])
    assert [f.pattern for f in findings] == ["uuid"]


def test_patterns__accept_relative_paths_and_placeholders() -> None:
    for line in CLEAN_PATHS:
        assert scan_text("f.txt", line, []) == [], line


def test_patterns__ignore_windows_drive_inside_a_word() -> None:
    # ``categories:\n`` contiene ``s:\`` pero la letra va precedida de otra
    # letra: el lookbehind evita el falso positivo de unidad de Windows.
    assert scan_text("f.txt", '"categories:\\n"', []) == []


def test_scan_text__reports_path_line_and_truncated_preview() -> None:
    findings = scan_text("docs/x.md", "limpio\nver /home/<user>/x " + "y" * 300, [])

    assert len(findings) == 1
    finding = findings[0]
    assert (finding.path, finding.line_number, finding.pattern) == (
        "docs/x.md",
        2,
        "ruta_absoluta",
    )
    assert len(finding.line) == 200


def test_parse_leakignore__parses_patterns_globs_and_comments() -> None:
    exemptions = parse_leakignore(
        "# comentario\n\nuuid:tests/**\nall:tests/regression/samples/**\ndocs/archivado/**\n"
    )

    assert exemptions[0].pattern == "uuid"
    assert exemptions[0].glob == "tests/**"
    assert exemptions[1].pattern is None
    assert exemptions[2].pattern is None
    assert exemptions[2].glob == "docs/archivado/**"


def test_parse_leakignore__unknown_pattern_names_are_kept_literal() -> None:
    exemptions = parse_leakignore("otro_patron:docs/**\n")

    assert exemptions[0].pattern == "otro_patron"
    assert is_exempt("docs/x.md", "uuid", exemptions) is False


@pytest.mark.parametrize(
    ("glob", "path", "expected"),
    [
        ("tests/**", "tests/unit/test_x.py", True),
        ("tests/**", "tests", True),
        ("tests/**", "src/tests_x.py", False),
        ("*.md", "README.md", True),
        # fnmatch: `*` también cruza `/` (semántica deliberada y documentada).
        ("*.md", "docs/x.md", True),
    ],
)
def test_glob_matches__prefix_recursive_and_fnmatch(glob: str, path: str, expected: bool) -> None:
    assert _glob_matches(path, glob) is expected


def test_is_exempt__per_pattern_and_global_exemptions() -> None:
    exemptions = parse_leakignore("uuid:tests/**\nall:fixtures/**\n")

    assert is_exempt("tests/unit/x.py", "uuid", exemptions) is True
    assert is_exempt("tests/unit/x.py", "ruta_absoluta", exemptions) is False
    assert is_exempt("fixtures/f.txt", "ruta_absoluta", exemptions) is True
    assert is_exempt("src/x.py", "uuid", exemptions) is False


def test_load_leakignore__missing_file_means_no_exemptions(tmp_path: Path) -> None:
    assert load_leakignore(tmp_path) == []


def test_load_leakignore__reads_the_repo_file(tmp_path: Path) -> None:
    (tmp_path / ".leakignore").write_text("uuid:tests/**\n", encoding="utf-8")

    assert load_leakignore(tmp_path)[0].glob == "tests/**"


def test_is_binary__detects_nul_bytes() -> None:
    assert _is_binary(b"texto\x00binario") is True
    assert _is_binary("sin nulos áéí".encode()) is False


def test_iter_files__skips_caches_locks_and_binary_suffixes(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "paquete.py").write_text("x = 2\n", encoding="utf-8")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "m.pyc").write_bytes(b"\x00\x01")
    (tmp_path / "poetry.lock").write_text("lock\n", encoding="utf-8")
    (tmp_path / ".coverage").write_text("datos\n", encoding="utf-8")

    assert [p.as_posix() for p in iter_files(tmp_path)] == ["src/ok.py"]


def test_find_leaks__reports_leaks_and_respects_exemptions(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guia.md").write_text("ver /home/<user>/app\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "fixture.py").write_text(
        'ID = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"\n', encoding="utf-8"
    )
    (tmp_path / ".leakignore").write_text("uuid:tests/**\n", encoding="utf-8")

    findings = find_leaks(tmp_path)

    assert [(f.path, f.pattern) for f in findings] == [("docs/guia.md", "ruta_absoluta")]


def test_find_leaks__clean_tree_returns_no_findings(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "ok.py").write_text("from tianguis import config\n", encoding="utf-8")

    assert find_leaks(tmp_path) == []


def test_format_findings__stable_output() -> None:
    findings = [Finding(path="a.md", line_number=3, pattern="uuid", line="id: abc")]

    assert format_findings(findings) == "a.md:3: [uuid] id: abc"
    assert format_findings([]) == ""


def test_main__exit_zero_when_clean(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "ok.py").write_text("x = 1\n", encoding="utf-8")

    assert main(["--root", str(tmp_path)]) == 0
    assert "sin fugas" in capsys.readouterr().out


def test_main__exit_one_with_findings_listed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "notas.md").write_text("backup en /mnt/datos\n", encoding="utf-8")

    assert main(["--root", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "notas.md:1: [ruta_absoluta]" in out
    assert "1 posibles fugas" in out


def test_main__defaults_to_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    assert main([]) == 0


@pytest.mark.parametrize(
    "identifier",
    [
        "3F2504E0-4F89-41D3-9A0C-0305E82C3301",
        "3f2504E0-4F89-41d3-9A0c-0305e82C3301",
    ],
)
def test_scan_text__detects_uuid_case_variants(identifier: str) -> None:
    assert [f.pattern for f in scan_text("f.txt", identifier, [])] == ["uuid"]
