# Cierre R2-01 — APROBADO localmente

Código probado: `37fdccc`. Plan previo: `33a7560`. Python 3.12.15.

- Sondeo original sin corrección: `probe-red.log`, 1 failed (cinco INTERNAL).
- Sondeo original con corrección: `probe-green.log`, 1 passed (cinco
  SCHEMA_VIOLATION; control pending, una sola fila persistida).
- Corpus U/R: `focused-red-summary.txt`, 16 failed/28 passed;
  `focused-unit-regression.log`, 44 passed tras corregir.
- HTTP ampliado: `focused-integration.log`, 3 passed; controles NUL anidado,
  texto literal, conteo SQL y fallo SQL real conservado como INTERNAL.
- Gate local: `local-make-test.log`, 708 passed, 189.52 s, 99.18%.
- Clon limpio: `clean-make-test.log`, 708 passed, 201.84 s, 99.18%.
- Ambos: cero skips, 116 warnings de deprecación SDK, 74 snapshots.
- Conteos: `markers.json`, 514 unit / 96 integration / 98 regression.
- Lint/check-leaks: logs local y clean, verdes. 155 archivos formateados;
  mypy estricto, 27 archivos correctos.
- Compose del clon: `clean-make-up.log`, exit 0; tres servicios healthy
  (`compose-health.txt`). El stack local también estaba healthy.
- `grep-logs.txt`: tres nombres de archivo, ningún valor de credencial.

Comandos con entorno Python disponible, ejecutados en checkout y clon:

```bash
COMPOSE_PROJECT_NAME=tianguis-r201-clean POSTGRES_EXPOSED_PORT=35433 REDIS_EXPOSED_PORT=36380 PGBOUNCER_PORT=36433 make up
make lint
make check-leaks
DOCKER_HOST="unix://${XDG_RUNTIME_DIR}/podman/podman.sock" TESTCONTAINERS_RYUK_DISABLED=true TIANGUIS_REQUIRE_CONTAINERS=1 make test
```

El checkout usó el proyecto `tianguis-audit-fase2` y puertos 35432/36379/36432;
el clon usó proyecto/puertos aislados arriba. Las pruebas aprovisionaron
Postgres/Redis por testcontainers, sin fallback a servicios externos.
El clon reutilizó dependencias instaladas con PATH y `PYTHONPATH` dirigido
al clon; se confirmó el origen importado y la igualdad de `tools.py` entre
checkout, sondeo verde y clon. No se reinstalaron dependencias.

Se sanearon rutas personales y UUID sintéticos, sin alterar resultados.
El sondeo original está en la evidencia de `bb8c900`; los nuevos tests
permanentes están en los tres archivos `test_mcp_argument_boundary.py`.
No es evidencia de CI remoto, merge ni publicación.
