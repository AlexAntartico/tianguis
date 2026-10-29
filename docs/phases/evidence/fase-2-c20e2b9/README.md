# Evidencia del gate local de Fase 2

Código: `c20e2b9`. Clon limpio; dependencias del entorno instalado reutilizadas,
con `PYTHONPATH` apuntando al clon y origen del módulo comprobado. Python 3.12.15.

- `make-test.log`: 687 passed, cero skips, 74 snapshots, 99.17% de cobertura.
- `lint-check-leaks.log`: Ruff, formato, mypy y escaneo de secretos.
- `make-up.log`: Compose exit 0; comprobación adicional de salud:
  Postgres, Redis y PgBouncer `healthy`.
- `marker-counts.json`: conteos de colección por marcador.
- `log-scan.txt`: grep de credenciales, solo nombres de archivo.

`make up` se ejecutó en el checkout de trabajo, cuyo Compose no cambió;
`make lint`, `make check-leaks` y `make test` se ejecutaron en el clon.
Postgres y Redis de las pruebas se aprovisionaron con testcontainers y
`TIANGUIS_REQUIRE_CONTAINERS=1`; no se usaron servicios externos D11.

Se sustituyeron rutas locales por `<REPO>`, `<PYTHON>` y `<SITE_PACKAGES>`.
No se modificaron resultados, conteos ni diagnósticos. El reporte de la fase
contiene los comandos reproducibles. No es evidencia de CI remoto.
