#!/usr/bin/env python3
"""Escáner de fugas de privacidad del repositorio (target ``make check-leaks``).

Detecta identificadores locales que no deben versionarse:

- ``ruta_absoluta``: rutas de usuario (``/home/``, ``/Users/``, ``/mnt/``) y de
  Windows (``C:\\...``). El patrón de Windows exige que la letra de unidad no
  esté precedida de otro carácter alfanumérico, para no confundirla con
  secuencias de escape dentro de cadenas (p. ej. ``"categories:\\n"``).
- ``uuid``: identificadores con formato UUID (8-4-4-4-12 hex). Los UUIDs
  sintéticos de los fixtures de prueba se eximen vía ``.leakignore``.

Las excepciones explícitas viven en ``.leakignore`` (una por línea):

- ``patron:glob`` — exime ``glob`` solo para ese patrón (p. ej.
  ``uuid:tests/**``).
- ``glob`` o ``all:glob`` — exime ``glob`` para todos los patrones.

Salida: 0 si no hay hallazgos, 1 si los hay (listados como
``ruta:línea: [patrón] texto``). Solo usa la biblioteca estándar.
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

#: Patrones de fuga, por nombre estable (se usan en ``.leakignore``).
PATTERNS: dict[str, re.Pattern[str]] = {
    "ruta_absoluta": re.compile(r"/home/|/Users/|/mnt/|(?<![A-Za-z0-9])[A-Za-z]:\\"),
    "uuid": re.compile(
        r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE
    ),
}

#: Directorios que nunca se escanean (cachés, entornos y artefactos locales).
EXCLUDED_DIRS = frozenset(
    {
        ".git",
        ".venv",
        ".cache",
        ".tmp",
        ".bootstrap",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "__pycache__",
        "node_modules",
        "htmlcov",
        "dist",
        "build",
        ".eggs",
        "pgdata",
        "redisdata",
    }
)

#: Archivos que nunca se escanean: artefactos locales, el propio ``.leakignore``
#: y este escáner, cuyo código contiene los patrones como literales.
EXCLUDED_FILES = frozenset({".leakignore", ".coverage", "coverage.xml", "check_leaks.py"})

#: Sufijos de archivos que nunca se escanean (binarios o bloqueos).
EXCLUDED_SUFFIXES = (".lock", ".pyc", ".pyo", ".whl", ".gz", ".zip", ".png", ".jpg")

#: Máximo de bytes leídos para decidir si un archivo es binario.
BINARY_SNIFF_BYTES = 8192

#: Longitud máxima de la línea reportada en un hallazgo.
MAX_LINE_PREVIEW = 200


@dataclass(frozen=True, slots=True)
class Exemption:
    """Excepción de ``.leakignore``: ``pattern`` ``None`` aplica a todos."""

    pattern: str | None
    glob: str


@dataclass(frozen=True, slots=True)
class Finding:
    """Hallazgo de una posible fuga de privacidad."""

    path: str
    line_number: int
    pattern: str
    line: str


def parse_leakignore(text: str) -> list[Exemption]:
    """Parsea el contenido de ``.leakignore`` en una lista de excepciones.

    Ignora líneas vacías y comentarios (``#``). Cada línea válida tiene la
    forma ``patron:glob`` o ``glob`` (equivale a ``all:glob``).
    """
    exemptions: list[Exemption] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" in line:
            pattern, _, glob = line.partition(":")
            pattern = pattern.strip()
            pattern_name = None if pattern == "all" else pattern
            exemptions.append(Exemption(pattern=pattern_name, glob=glob.strip()))
        else:
            exemptions.append(Exemption(pattern=None, glob=line))
    return exemptions


def load_leakignore(root: Path) -> list[Exemption]:
    """Lee ``<root>/.leakignore``; si no existe, no hay excepciones."""
    ignore_file = root / ".leakignore"
    if not ignore_file.is_file():
        return []
    return parse_leakignore(ignore_file.read_text(encoding="utf-8"))


def _glob_matches(path: str, glob: str) -> bool:
    """Coincidencia de globs estilo repo: ``dir/**`` es prefijo recursivo."""
    if glob.endswith("/**"):
        base = glob[:-3]
        return path == base or path.startswith(base + "/")
    return fnmatch.fnmatchcase(path, glob)


def is_exempt(path: str, pattern: str, exemptions: list[Exemption]) -> bool:
    """Indica si ``path`` está exento del patrón ``pattern``."""
    return any(
        (exemption.pattern is None or exemption.pattern == pattern)
        and _glob_matches(path, exemption.glob)
        for exemption in exemptions
    )


def _is_binary(content: bytes) -> bool:
    """Heurística simple: NUL en los primeros bytes → archivo binario."""
    return b"\x00" in content[:BINARY_SNIFF_BYTES]


def iter_files(root: Path) -> Iterator[Path]:
    """Itera los archivos escaneables de ``root`` (rutas relativas ordenadas)."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDED_DIRS)
        for filename in sorted(filenames):
            if filename in EXCLUDED_FILES or filename.endswith(EXCLUDED_SUFFIXES):
                continue
            path = Path(dirpath) / filename
            try:
                yield path.relative_to(root)
            except ValueError:  # pragma: no cover - walk siempre está bajo root
                continue


def scan_text(path: str, text: str, exemptions: list[Exemption]) -> list[Finding]:
    """Escanea el contenido de un archivo y devuelve sus hallazgos."""
    findings: list[Finding] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        for pattern_name, pattern in PATTERNS.items():
            if not pattern.search(line):
                continue
            if is_exempt(path, pattern_name, exemptions):
                continue
            findings.append(
                Finding(
                    path=path,
                    line_number=line_number,
                    pattern=pattern_name,
                    line=line.strip()[:MAX_LINE_PREVIEW],
                )
            )
    return findings


def find_leaks(root: Path, exemptions: list[Exemption] | None = None) -> list[Finding]:
    """Escanea todos los archivos de ``root`` y devuelve los hallazgos."""
    if exemptions is None:
        exemptions = load_leakignore(root)
    findings: list[Finding] = []
    for path in iter_files(root):
        full_path = root / path
        try:
            content = full_path.read_bytes()
        except OSError:
            continue
        if _is_binary(content):
            continue
        text = content.decode("utf-8", errors="replace")
        findings.extend(scan_text(path.as_posix(), text, exemptions))
    return findings


def format_findings(findings: list[Finding]) -> str:
    """Formato estable de salida: ``ruta:línea: [patrón] texto``."""
    return "\n".join(
        f"{finding.path}:{finding.line_number}: [{finding.pattern}] {finding.line}"
        for finding in findings
    )


def main(argv: list[str] | None = None) -> int:
    """Punto de entrada del CLI ``python scripts/check_leaks.py [--root DIR]``."""
    parser = argparse.ArgumentParser(
        description="Detecta rutas absolutas, usuarios, UUID e identificadores locales."
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Raíz del repositorio a escanear (por defecto: el directorio actual).",
    )
    args = parser.parse_args(argv)
    root = Path(args.root).resolve() if args.root else Path.cwd()

    findings = find_leaks(root)
    if findings:
        print(format_findings(findings))
        print(f"\ncheck-leaks: {len(findings)} posibles fugas (excepciones en .leakignore)")
        return 1
    print("check-leaks: sin fugas detectadas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
