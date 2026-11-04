# Evidencia saneada de F2-A01 — ded22e2

SHA probado: `ded22e29ba9db4fbb474948b8f22cf4cc9dafc77`. Fecha: 2026-11-04.
Resultado: **APROBADO localmente**. [Informe](../../FASE-2-A01-VERIFICACION.md).

`<REPO>`, `<CLEAN-CLONE>`, `<MUTATION-CLONE>`, `<EVIDENCE>`, `<RUNTIME>` y
`<PREVIOUS-CLEAN-CLONE>` sustituyen rutas locales; `<UUID>` sustituye IDs
efímeros. No se almacenan credenciales reales. Los comandos siguientes se
ejecutaron con esas rutas concretas; los placeholders se expanden para repetirlos.

```bash
git clone --no-hardlinks --branch fase-2 <REPO> <CLEAN-CLONE>
cd <CLEAN-CLONE>
git rev-parse HEAD
<PYTHON3.12> -m venv .venv
PATH="$PWD/.venv/bin:$PATH" make install
COMPOSE_PROJECT_NAME=tianguis-f2-a01 POSTGRES_EXPOSED_PORT=35434 REDIS_EXPOSED_PORT=36381 PGBOUNCER_PORT=36434 make up
podman ps --filter label=com.docker.compose.project=tianguis-f2-a01 --format '{{.Names}} {{.Status}}'
PATH="$PWD/.venv/bin:$PATH" make check-leaks
PATH="$PWD/.venv/bin:$PATH" make lint
env -u TIANGUIS_TEST_POSTGRES_URL -u TIANGUIS_TEST_REDIS_URL \
  PATH="$PWD/.venv/bin:$PATH" PYTHONPATH=<EVIDENCE> \
  DOCKER_HOST=unix://<RUNTIME>/podman/podman.sock \
  TESTCONTAINERS_RYUK_DISABLED=true TIANGUIS_REQUIRE_CONTAINERS=1 \
  make test PYTEST='python -m pytest -p audit_plugin --cov-context=test --junitxml=<EVIDENCE>/junit.xml'
.venv/bin/python -m coverage json --show-contexts -o <EVIDENCE>/coverage-contexts.json
```

`audit_plugin` solo captura la colección: nodeid, marcadores y fixtures. No cambia
la ejecución. Coverage se cruza con esa colección usando la primera línea del
cuerpo de cada función inventariada por AST en `a333fb1..HEAD`. Las referencias
y aserciones se revisan también; las exclusiones del instrumento se explican en
la [matriz](../../FASE-2-A01-VERIFICACION-MATRIZ.md). `matrix-validation.json`
contiene los conteos observados de wrappers y la validación de 282 referencias.

```text
make install: exit 0; venv nuevo, dependencias declaradas instaladas
make up: exit 0
tianguis-f2-a01_postgres_1 Up 21 minutes (healthy)
tianguis-f2-a01_redis_1 Up 21 minutes (healthy)
tianguis-f2-a01_pgbouncer_1 Up 21 minutes (healthy)
make check-leaks: exit 0
make lint: exit 0
make test: exit 0; 748 passed; JUnit: failures=0 errors=0 skipped=0
git status --porcelain (clon): sin salida
```

Sondeo independiente (`test_protocol_probe.py.txt` es su fuente; copiar como
`test_protocol_probe.py` en `<EVIDENCE>` antes de usar el comando):

```bash
env -u TIANGUIS_TEST_POSTGRES_URL -u TIANGUIS_TEST_REDIS_URL \
  PYTHONPATH="$PWD:$PWD/src" DOCKER_HOST=unix://<RUNTIME>/podman/podman.sock \
  TESTCONTAINERS_RYUK_DISABLED=true TIANGUIS_REQUIRE_CONTAINERS=1 \
  .venv/bin/python -m pytest -q -o asyncio_mode=auto <EVIDENCE>/test_protocol_probe.py
```

`protocol-probe.log/json`: 1 passed; una sesión alternada entre dos servidores,
seis herramientas, NUL, no eco, paginación y ráfaga concurrente. El JSON guarda
solo los resultados de assertions, sin tokens, contenido externo ni IDs.

Mutaciones: `mutate_wrappers.py.txt` conserva el procedimiento; `mutations.json`
incluye cada comando, salida resumida y exit 1 esperado. Se usó un clon temporal
de `0eed73c` con los dos archivos de pruebas nuevos copiados, byte-idénticos al
commit final. Se reutilizó el Python del clon de la auditoría base **solo para
estas mutaciones**; el gate completo usó venv nuevo. `focused.log`: 33 passed
sin mutaciones. `dependencies.txt` y `environment.json` identifican el entorno
nuevo. `gate.json` concentra resultados JUnit, cobertura y conteos por marcador.

Los hashes de `SHA256SUMS` corresponden a estos archivos ya saneados. Los logs
completos de instalación, contextos y los fallos de las mutaciones permanecen
en el directorio temporal; aquí se preservan las salidas útiles sin rutas personales.

Limpieza: `podman compose -p tianguis-f2-a01 -f docker-compose.yml down --volumes`
terminó con exit 0; retiró exclusivamente los tres contenedores, dos volúmenes y
la red del proyecto temporal. `make check-leaks` y `git diff --check` volvieron
a pasar tras añadir el cierre documental.
