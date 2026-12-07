# Verificación independiente — 92caabc

SHA: `92caabc40ae35b7c798188f177487447bb77a02f`, rama `fase-2`, 2026-10-29.
Clon inicialmente limpio. Python 3.12.15; se reutilizaron las dependencias
instaladas mediante PATH y se apuntó PYTHONPATH al código del clon.
`origin.json` confirma el origen importado; rutas expresadas respecto del clon.

- `make-up.log`: exit 0; Compose Postgres/Redis/PgBouncer.
- `compose-health.txt`: los tres servicios healthy.
- `make-lint-check-leaks.log`: ruff, formato, mypy y privacidad sin errores.
- `make-test.log`: 708 passed, cero skips, 116 warnings, 191.10 s; cobertura 99.18%; 74 snapshots.
- `markers.json`: 514 unit / 96 integration / 98 regression.
- `matrix-inventory.json`: 86 funciones de producción, 94 filas totales, 479 referencias a tests; cero omisiones o referencias inexistentes.
- `grep-logs.txt`: coincidencias solo en nombres de archivo; ninguna credencial observada.
- `probes.log`: 2 passed, 6 warnings, 5.62 s; resultados NUL y sesión distribuida.
- `probe-roundrobin.py.txt`: sondeo reproducible de una única sesión SDK y reparto alternado entre dos servidores TCP reales; comparte fixtures con la suite. No modifica producción.

Los cuatro targets se ejecutaron antes de copiar los sondeos al clon:

```bash
COMPOSE_PROJECT_NAME=tianguis-r201-clean POSTGRES_EXPOSED_PORT=35433 REDIS_EXPOSED_PORT=36380 PGBOUNCER_PORT=36433 make up
make lint
make check-leaks
DOCKER_HOST="unix://${XDG_RUNTIME_DIR}/podman/podman.sock" TESTCONTAINERS_RYUK_DISABLED=true TIANGUIS_REQUIRE_CONTAINERS=1 make test
```

El stack Compose ya existía y `make up` confirmó su disponibilidad. Las pruebas
aprovisionaron sus propios Postgres/Redis mediante testcontainers, sin fallback
externo. No se reinstalaron dependencias ni se ejecutó CI remoto.

Para repetir los sondeos, después del gate, en un clon desechable con este
código y dependencias instaladas:

```bash
cp docs/phases/evidence/fase-2-92caabc-verificacion-final/probe-roundrobin.py.txt tests/integration/test_audit92_balancer_probe.py
cp docs/phases/evidence/fase-2-bb8c900-reverificacion/probe_postgres_text.py.txt tests/integration/test_audit92_nul_probe.py
DOCKER_HOST="unix://${XDG_RUNTIME_DIR}/podman/podman.sock" TESTCONTAINERS_RYUK_DISABLED=true TIANGUIS_REQUIRE_CONTAINERS=1 python -m pytest -q -s tests/integration/test_audit92_balancer_probe.py tests/integration/test_audit92_nul_probe.py
```

El sondeo original no fue modificado. Los dos sondeos no forman parte del
conteo 708 ni se instalaron en el checkout de trabajo. Los logs se sanearon
sustituyendo rutas locales y UUID sintéticos, sin alterar resultados.
