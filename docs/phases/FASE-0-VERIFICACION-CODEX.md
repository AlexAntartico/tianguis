# Verificación de la Fase 0 de tianguis

**CAMBIOS REQUERIDOS únicamente por evidencia pendiente de CI remoto.**
Las correcciones de pruebas están implementadas en `fb6856b` de `fase-0` y
verificadas desde un clon limpio: **68 passed, cero skips, cobertura 100%**.
Fecha: 2026-10-25. SHA completo en [sha.txt](evidence/fase-0-fb6856b/sha.txt).
La documentación posterior a ese SHA solo registra resultados y no altera código.

Se leyeron `AGENTS.md`, `docs/ARCHITECTURE.md` y `FASE-0-REPORT.md`. Se conservaron
el [dictamen anterior](FASE-0-VERIFICACION-bf018ea.md) y sus evidencias para trazabilidad.

## Problema priorizado pendiente

1. **Media — No se obtuvo pipeline GitLab del cambio final.**
   `.gitlab-ci.yml:47` configura dind y `make test` (`:68`), pero no hay ejecución
   remota observada. La API consultada sin autenticación devolvió HTTP 404;
   no hay token API configurado, CLI glab ni conector GitLab disponible.
   El 404 no demuestra que el proyecto o sus pipelines no existan.
   [Evidencia de acceso](evidence/fase-0-fb6856b/gitlab-access.log).
   Se necesita acceso a un pipeline del MR para el SHA final y sus jobs verdes.
   Las reglas `:32` no ejecutan CI por un push aislado a `fase-0`.
   No se publicó la rama ni se crearon mensajes/MR ni se modificó el pipeline.

No quedan faltantes detectados de unit/integration/regression en las funciones
públicas de la fase. La ausencia de CI observado bloquea la aprobación integral;
no representa un fallo demostrado del pipeline.

## Correcciones realizadas

- `tests/regression/test_snapshot_fixtures.py`: nuevo caso dorado que avanza y
  cierra `redis_container`, comprobando imagen, instancia entregada y ciclo de
  vida; nuevo caso dorado de `_containers_available` con ping true/false/error,
  fallo de fábrica y conteos de cierre. Los 12 snapshots anteriores no cambian.
- `tests/unit/test_integration_fixtures.py`: se reemplaza el test que consultaba
  Docker real por tres casos con fakes, comprobando ping y cierre.
- `FASE-0-PLAN.md`: criterios registrados antes de modificar tests.
- `FASE-0-REPORT.md`: matriz corregida, justificación de casos dorados y resultados.

## Comandos del clon limpio

```bash
# Desde el repositorio original
git clone --no-hardlinks --branch fase-0 . /tmp/tianguis-verify-fb6856b
./.venv/bin/python -m venv /tmp/tianguis-verify-fb6856b/.venv
cd /tmp/tianguis-verify-fb6856b
source .venv/bin/activate
cp .env.example .env
make install
COMPOSE_PROJECT_NAME=tianguis-verify-fb6856b make up
make lint
make unit
make regression
export DOCKER_HOST=unix:///run/user/1000/podman/podman.sock
export TESTCONTAINERS_RYUK_DISABLED=true
export TIANGUIS_REQUIRE_CONTAINERS=1
make integration
make test
```

Python 3.12.15; entorno nuevo. Instalación y contenedores fuera del sandbox,
con aprobación del entorno. Podman está permitido por el proyecto.

| Comando | Salida observada | Log |
|---|---|---|
| `make install` | Exit 0; instalación editable nueva | [install](evidence/fase-0-fb6856b/install.log) |
| `make up` | Exit 0; `podman-compose up -d --wait` | [up](evidence/fase-0-fb6856b/up.log) |
| `podman ps --filter label=com.docker.compose.project=tianguis-verify-fb6856b --format '{{.Names}} {{.Status}} {{.Ports}}'` | Tres servicios healthy; PgBouncer 6432→5432 | [health](evidence/fase-0-fb6856b/health.log) |
| `make lint` | `All checks passed!`; `60 files already formatted`; `Success: no issues found in 21 source files` | [lint](evidence/fase-0-fb6856b/lint.log) |
| `make unit` | `46 passed, 22 deselected` | [unit](evidence/fase-0-fb6856b/unit.log) |
| `make integration` | `6 passed, 62 deselected`; Postgres 16/pgvector y Redis 7 reales | [integration](evidence/fase-0-fb6856b/integration-real.log) |
| `make regression` | `16 passed, 52 deselected`; 12 snapshots y dos casos dorados nuevos | [regression](evidence/fase-0-fb6856b/regression.log) |
| `make test` | `68 passed`; `TOTAL 31 ... 100%`; cero skips | [test](evidence/fase-0-fb6856b/test-real.log) |

El clon queda sin cambios versionados ([status](evidence/fase-0-fb6856b/clone-status.txt));
`.env`, entorno y cobertura están ignorados. El 100% corresponde a 31 sentencias
productivas; `domain/` aún es un esqueleto y la cobertura no sustituye la matriz.

## Comprobaciones adicionales

- **Marcadores:** `MARKERS {'integration': 6, 'regression': 16, 'unit': 46} INVALID []`.
  Cada item tiene exclusivamente el marcador de su directorio. `make test`
  selecciona los tres. CI está configurado con `make lint`, `make test`, dind y
  `TIANGUIS_REQUIRE_CONTAINERS=1`; [config](evidence/fase-0-fb6856b/config.log).
- **Guard de CI:** `DOCKER_HOST=unix:///tmp/tianguis-runtime-inexistente.sock
  TIANGUIS_REQUIRE_CONTAINERS=1 make integration` produjo exit 2 de make:
  `4 passed, 62 deselected, 2 errors`, no skips. [guard](evidence/fase-0-fb6856b/guard.log).
- **mypy:** `strict=true`, `files=["src"]`, ejecución efectiva `mypy src`.
  `rg -n 'type: ignore|noqa|ignore_errors|disable_error|follow_imports' src`
  no encontró coincidencias. Los overrides de imports solo afectan
  `testcontainers.*`/`syrupy.*`, no importados por src. No se detectaron
  supresiones injustificadas en src.
- **Cliente MCP:** reutilizable mediante initialize/list_tools/call_tool/session;
  transporte oficial en memoria. Las cuatro integraciones MCP pasan bloqueando
  connect/connect_ex/bind/create_connection después de la colección.
- **Secretos y entorno:** `ENV_MISSING []`, `SECRET_PATTERN_HITS []`,
  `TRACKED_ENV []`, `ENV_IGNORE .env`. `.env.example` cubre Settings y variables
  de Compose. Búsqueda de patrones conocidos en archivos versionados y revisión
  de configuración: sin secretos reales detectados; solo valores dev/ficticios.
  No certifica ausencia absoluta ni audita el historial Git completo.

[probe.log](evidence/fase-0-fb6856b/probe.log) y
[script](evidence/fase-0-fb6856b/probe.py.txt) sustentan marcadores, MCP, entorno y secretos.

La traza durante los cuerpos de regresión confirma ejecución de ambos faltantes:

```text
REDIS_CONTAINER_CALLS 2
CONTAINERS_AVAILABLE_CALLS 4
16 passed, 52 deselected
```

El generador Redis se registra al avanzar y al cerrar; no son dos fixtures distintos.
[Traza](evidence/fase-0-fb6856b/trace.log), [script](evidence/fase-0-fb6856b/trace_regression.py.txt).
Las unitarias con conexiones bloqueadas durante sus cuerpos dieron:
`UNIT_NETWORK_ATTEMPTS []`, `46 passed, 22 deselected`.
[Log](evidence/fase-0-fb6856b/unit-isolation.log),
[script](evidence/fase-0-fb6856b/unit_isolation.py.txt).
Esto no afirma que la colección global de fixtures nunca sondee Docker.
Los scripts se ejecutan con Python desde el clon; la extensión `.txt` permite
conservarlos como evidencia sin incorporarlos al lint ni a la colección.

## Matriz por función

✓: ejercida directamente o a través de su flujo con aserciones del resultado.
Se consideran las funciones nuevas/modificadas en `main...fase-0`. Las funciones
`test_*` y los dobles privados que definen no requieren metapruebas recursivas.

| Función o método | Unit | Integration | Regression | Tests o flujo verificado |
|---|:---:|:---:|:---:|---|
| `Settings` (clase, validación/env) | ✓ | ✓ | ✓ | `test_config`, `test_get_settings__create_app_uses_environment`, `test_snapshot_config` |
| `get_settings` | ✓ | ✓ | ✓ | Caché/env unit; entorno→MCP; snapshot de caché/env |
| `create_app` | ✓ | ✓ | ✓ | `test_app`; cliente MCP real; `test_create_app__server_metadata_snapshot` |
| `canonical_json` | ✓ | ✓ | ✓ | `test_support`; `test_canonical_json__serializes_real_mcp_tool_listing`; snapshots |
| `build_test_app` | ✓ | ✓ | ✓ | `test_mcp_test_client`; integración MCP; snapshot identidad |
| `build_test_app.echo` | ✓ | ✓ | ✓ | `test_echo__returns_received_text`; roundtrip; snapshot call_tool |
| `MCPTestClient.__init__` | ✓ | ✓ | ✓ | Referencia a app; construcción y uso del cliente en los tres tipos |
| `MCPTestClient.session` | ✓ | ✓ | ✓ | Sesión explícita unit; métodos públicos en integración/regresión |
| `MCPTestClient.initialize` | ✓ | ✓ | ✓ | ServerInfo unit; entorno→MCP; nuevo `test_mcp_test_client__initialize_snapshot` |
| `MCPTestClient.list_tools` | ✓ | ✓ | ✓ | Listado unit/integration y snapshot |
| `MCPTestClient.call_tool` | ✓ | ✓ | ✓ | Roundtrip y argumentos vacíos unit; roundtrip integration; snapshot |
| Fixture `mcp_app` | ✓ | ✓ | ✓ | `test_integration_fixtures`; fixtures reales MCP; `test_fixtures__identity_snapshot` |
| Fixture `mcp_client` | ✓ | ✓ | ✓ | Referencia app unit; fixtures reales MCP; snapshot identidad |
| Fixture `test_tool_name` | ✓ | ✓ | ✓ | Constante unit; fixture real MCP; snapshot identidad |
| Fixture `postgres_container` | ✓ | ✓ | ✓ | Fake con ciclo de vida unit; Postgres real; generador con fake en snapshot DSN |
| Fixture `postgres_dsn` | ✓ | ✓ | ✓ | Fake unit; conexión real; snapshot DSN |
| Fixture `redis_container` | ✓ | ✓ | ✓ | Fake unit; Redis real; `test_redis_container__lifecycle_golden` |
| Fixture `redis_address` | ✓ | ✓ | ✓ | Fake unit; conexión real; snapshot dirección |
| `_containers_available` | ✓ | ✓ | ✓ | Ping/cierre unit con fakes; detección para integración real; `test_containers_available__outcomes_golden` |
| `_require_containers` | ✓ | ✓ | ✓ | Casos ok/skip/fail; fixtures reales; snapshot tabla guard |
| `_isolate_tianguis_env` | ✓ | ✓ | ✓ | Test dedicado unit; fixture autouse y comportamiento config/MCP/snapshots |
| `MCPTestClient._with_session` | ✓ | ✓ | ✓ | Métodos públicos del cliente en los tres tipos |
| `_settings` en `test_config.py` | ✓ | — | — | Helper privado trivial de construcción de datos para unit; exento por política |
| `_settings` en `test_app.py` | ✓ | — | — | Helper privado trivial de construcción de datos para unit; exento por política |
| `_load_sample` en `test_snapshot_example_ad.py` | — | — | ✓ | Helper privado de lectura del dato de regresión; dos sentencias; descripción corregida en el reporte |


Los helpers privados de construcción `_settings` y lectura `_load_sample` son
infraestructura interna de los tests indicados, no API pública. `_load_sample`
tiene dos sentencias; se corrigió su descripción anterior como helper de una línea.
Los métodos de `_FakeContainer` y `_Client` son dobles privados; los nuevos
`MagicMock` sustituyen dependencias externas sin añadir API productiva.

La matriz verifica el cambio de fase conforme a la arquitectura («en el mismo
cambio»), no asegura que cada commit intermedio histórico tuviera toda la suite.
No se modificaron funciones productivas en esta corrección.

## Cierre y siguiente acción

Se apagó únicamente el stack temporal con
`podman compose -p tianguis-verify-fb6856b down` (exit 0):
[down.log](evidence/fase-0-fb6856b/down.log).
El único paso pendiente para APROBADO es obtener el pipeline verde del MR del
cambio final en GitLab. No hace falta ampliar el alcance ni rediseñar la fase.
