# FASE 0 — REPORTE: esqueleto, calidad y pruebas

- **Rama:** `fase-0`; commit de corrección verificado `fb6856b`; ver historial con `git log`.
- **Fecha:** 2026-10-25 (America/Mexico_City)
- **Estado:** correcciones locales verificadas; cierre pendiente de pipeline GitLab. Ver `FASE-0-VERIFICACION-CODEX.md`.
- **Fuente de verdad:** `docs/ARCHITECTURE.md` (versión corregida) y `AGENTS.md`
- **Auditorías externas:** auditoría de solo lectura (§10) y dos verificaciones Codex con veredicto CAMBIOS REQUERIDOS (§10.1 sobre `b332fe5`, §10.2 sobre `28d3bf8`); todos los hallazgos corregidos salvo CI real, pendiente del humano
- **Cierre:** MEDIO-1/2/3 corregidos; Codex 1 (política en tests/), Codex 2 (`make up`) y Codex v2-1 (fixtures, `initialize`, `canonical_json`) corregidos; ALTO-1 (CI real en GitLab) abierto, pendiente del humano

## 1. Resumen ejecutivo

Repo listo para que cualquier modelo trabaje con calidad garantizada, **sin lógica
de negocio**: paquetes según §8, configuración por entorno, fábrica FastMCP vacía,
stack Docker Compose (Postgres 16 + pgvector, Redis 7, PgBouncer), CI que corre
`make lint` + `make test`, pre-commit con ruff/mypy, AGENTS.md con la política de
pruebas copiada textual y base de pruebas unit/integration/regression con
testcontainers y cliente MCP reutilizable.

Verificación actual en clon limpio de `fb6856b`: **68 passed, cero skips**,
cobertura **100% (31 sentencias, umbral 80%)**, 12 snapshots y dos casos dorados
nuevos. Unit 46, integration 6 con contenedores reales, regression 16.
La ejecución de GitLab sigue pendiente; las secciones de auditorías anteriores
conservan los resultados históricos.

## 2. Tareas y criterios de aceptación

| # | Tarea | Estado | Evidencia |
|---|---|---|---|
| T1 | Estructura §8 | ✅ | `src/tianguis/{config.py,mcp_server,domain,db,workers,llm}`, `tests/{unit,integration,regression,security,load}`, `migrations/`, `seeds/`; `import tianguis.mcp_server.app` OK |
| T2 | `pyproject.toml` | ✅ | stack + extras dev; ruff; `mypy strict` con `files = ["src"]`; pytest con marcadores; coverage `fail_under = 80` |
| T3 | Makefile | ✅ | `install/format/lint/typecheck/unit/integration/regression/security/load/test/coverage/up/down/logs/ps/compose-config/clean` |
| T4 | Compose + `.env.example` | ✅ (sintaxis; runtime no disponible) | servicios `postgres` (pgvector/pgvector:pg16), `redis` (redis:7-alpine), `pgbouncer` (edoburu v1.26.1-p0); **healthchecks en los 3** (Postgres/Redis/PgBouncer con `pg_isready`); puerto interno de PgBouncer corregido a 5432; `.env.example` sin secretos reales |
| T5 | CI | ✅ estático (no ejecutado en GitLab) | `.gitlab-ci.yml` con job `lint` (`make lint`) y job `test` (`make test`, dind, `TIANGUIS_REQUIRE_CONTAINERS=1`, artifact `coverage.xml`) |
| T6 | pre-commit | ✅ | `pre-commit run --all-files`: ruff check, ruff format y mypy Passed |
| T7 | AGENTS.md | ✅ | reglas 1–10 del prompt maestro + política textual + comandos + estrategia de pruebas |
| T8 | Tests semilla | ✅ | `tests/unit/test_config.py`, `tests/integration/test_infra.py`, `tests/regression/test_snapshot_example_ad.py` |
| T9 | Cliente MCP de prueba | ✅ | `tests/integration/conftest.py` + `tests/integration/mcp_test_client.py`; verificado en local sin contenedores |
| T10 | Config/app mínimos | ✅ | `Settings`/`get_settings` y `create_app()` (sin herramientas de negocio) |
| T11 | README y docs | ✅ | README con requisitos, inicio rápido, comandos, estructura, pruebas y CI; `docs/ARCHITECTURE.md` canónico |
| T12 | Reporte | ✅ | este archivo |

## 3. Archivos cambiados

**Añadidos (raíz):** `AGENTS.md`, `README.md`, `.env.example`, `.gitignore`,
`docker-compose.yml`, `.pre-commit-config.yaml`.

**Añadidos `src/tianguis/`:** `config.py`; `mcp_server/app.py`; paquetes
`mcp_server/`, `domain/`, `db/`, `workers/`, `llm/` con sus `__init__.py` y los
módulos previstos en §8 (`tools.py`, `auth.py`, `ratelimit.py`, `errors.py`,
`models.py`, `schemas.py`, `taxonomy.py`, `session.py`, `repositories.py`,
`moderation.py`, `classifier.py`, `jev_client.py`, `deepseek_client.py`), vacíos a
propósito hasta su fase.

**Añadidos `tests/`:** `conftest.py`, `support.py`; `unit/{test_config,test_app,test_smoke}.py`;
`integration/{conftest,mcp_test_client,test_infra,test_mcp_client}.py`;
`regression/{test_snapshot_config,test_snapshot_example_ad,test_snapshot_mcp_server}.py`,
`regression/samples/example_ad.json` y `regression/__snapshots__/*.ambr`;
`security/README.md`, `load/README.md`.

**Añadidos:** `migrations/README.md`, `seeds/README.md`, `docs/ARCHITECTURE.md`,
`docs/phases/FASE-0-PLAN.md` (y la fuente histórica
`docs/tianguis-prompts-dsh.md`; `docs/tianguis-arquitectura.md` se retiró al
consolidarse la arquitectura en `docs/ARCHITECTURE.md`).

**Modificados:** `pyproject.toml` (stack, ruff, mypy, pytest, coverage), `Makefile`
(reescrito), `.gitlab-ci.yml` (jobs lint+test), `README.md` (reescrito).

**Eliminados:** `tests/integration/test_postgres.py` y
`tests/regression/test_placeholder.py` (reemplazados por tests reales).

## 4. Verificación actual

Clon limpio `fb6856b`, Python 3.12.15, Podman real:

```text
make up          exit 0; postgres, redis, pgbouncer healthy
make lint        All checks passed; 60 files formatted; mypy 21 files OK
make unit        46 passed, 22 deselected
make integration 6 passed, 62 deselected
make regression  16 passed, 52 deselected; 12 snapshots passed
make test        68 passed, cero skips; cobertura 100%
```

Comandos completos, logs, sondas de aislamiento, matriz función por función y
límite de CI: [Verificación Codex](FASE-0-VERIFICACION-CODEX.md).
No se observó pipeline GitLab del cambio final (API sin autenticación: HTTP 404).

## 5. Política de pruebas: función por función

Funciones públicas nuevas en `src/` (el resto son stubs sin código):

| Función | Unit | Integration | Regression |
|---|---|---|---|
| `tianguis.config.Settings` (validación/env/secrets) | `test_settings__defaults_are_dev_safe`, `test_settings__reads_environment_variables`, `test_settings__rejects_invalid_environment`, `test_settings__rejects_out_of_range_port`, `test_settings__secrets_are_masked_in_repr` | `test_get_settings__create_app_uses_environment` (la config alimenta el servidor por su punto de entrada real) | `test_settings__default_public_json_snapshot` |
| `tianguis.config.get_settings` | `test_get_settings__caches_the_result`, `test_get_settings__uses_environment` | `test_get_settings__create_app_uses_environment` | `test_get_settings__cached_environment_snapshot` (caché + entorno, creado tras auditoría BAJO-1) |
| `tianguis.mcp_server.app.create_app` | `test_create_app__returns_fastmcp_with_configured_name`, `test_create_app__wires_transport_settings`, `test_create_app__registers_no_business_tools`, `test_create_app__falls_back_to_get_settings` | `test_mcp_client__lists_registered_tools`, `test_mcp_client__calls_tool_roundtrip`, `test_get_settings__create_app_uses_environment` | `test_create_app__server_metadata_snapshot` |

Además, `test_version__matches_installed_package_metadata` (unit) valida que
`tianguis.__version__` coincide con la metadata instalada.

**Funciones públicas de soporte en `tests/`** (añadidas tras el hallazgo 1 de la
verificación Codex, §10.1; en memoria, sin red ni DB):

| Función | Unit | Integration | Regression |
|---|---|---|---|
| `tests.support.canonical_json` | `tests/unit/test_support.py` (determinismo, orden, unicode, indentación, roundtrip) | `test_canonical_json__serializes_real_mcp_tool_listing` (la invoca sobre la salida real de una llamada MCP) | Todos los snapshots la usan como serializador; salida congelada en los 12 snapshots |
| `mcp_test_client.build_test_app` | `test_build_test_app__wraps_real_create_app_with_single_test_tool`, `test_build_test_app__registers_only_the_echo_tool` | `test_mcp_client__lists_registered_tools`, `test_mcp_client__calls_tool_roundtrip` | `test_build_test_app__app_identity_snapshot` |
| herramienta `echo` (de `build_test_app`) | `test_echo__returns_received_text` | roundtrip de `test_mcp_client__calls_tool_roundtrip` | `test_mcp_test_client__call_tool_snapshot` |
| `MCPTestClient.__init__` / `initialize` / `list_tools` / `call_tool` / `session` | `tests/unit/test_mcp_test_client.py` (referencia a app, serverInfo, herramientas, roundtrip, argumentos vacíos, sesión explícita) | Los cuatro tests de `tests/integration/test_mcp_client.py` usan los fixtures que envuelven al cliente | `test_mcp_test_client__initialize_snapshot` (serverInfo, protocolo, capabilities), `test_mcp_test_client__list_tools_snapshot`, `test_mcp_test_client__call_tool_snapshot` |

**Fixtures de `tests/integration/conftest.py`** (añadidos tras el hallazgo 1 de
la segunda verificación Codex, §10.2; probar la función envuelta no prueba el
fixture):

| Fixture | Unit | Integration | Regression |
|---|---|---|---|
| `mcp_app` | `test_mcp_app_fixture__returns_fastmcp_with_test_tool` | consumido por los tests de `test_mcp_client.py` | `test_fixtures__identity_snapshot` |
| `mcp_client` | `test_mcp_client_fixture__wraps_the_given_app` | ídem | `test_fixtures__identity_snapshot` |
| `test_tool_name` | `test_test_tool_name_fixture__returns_constant` | ídem | `test_fixtures__identity_snapshot` |
| `postgres_container` | `test_postgres_container_fixture__requires_runtime_and_yields_container`, `test_postgres_container_fixture__skips_without_runtime` (contenedor fake) | `test_infra.py::test_postgres_container__serves_postgres16_with_pgvector` (real) | `test_postgres_dsn_fixture__dsn_snapshot` (ejercita el fixture sobre fake) |
| `postgres_dsn` | `test_postgres_dsn_fixture__returns_container_connection_url` | ídem (DSN real contra Postgres) | `test_postgres_dsn_fixture__dsn_snapshot` |
| `redis_container` | `test_redis_container_fixture__requires_runtime_and_yields_container` (fake) | `test_infra.py::test_redis_container__serves_redis7` (real) | `test_redis_container__lifecycle_golden` |
| `redis_address` | `test_redis_address_fixture__returns_host_and_port_tuple` | ídem (dirección real contra Redis) | `test_redis_address_fixture__address_snapshot` |

**Helpers con lógica de varias líneas** (corrección de la redacción anterior,
que los describía como “helpers triviales de una línea”; hallazgo de §10.2):

| Helper | Unit | Integration | Regression |
|---|---|---|---|
| `_containers_available` | `test_containers_available__*` (ping verdadero/falso/error y cierre, sin módulo docker) | rama disponible ejercida por `test_infra.py` con runtime real | `test_containers_available__outcomes_golden` (ping verdadero/falso/error, fábrica fallida y cierre) |
| `_require_containers` | `test_require_containers__no_op_when_runtime_available`, `test_require_containers__skips_without_runtime`, `test_require_containers__fails_when_ci_requires_containers` | skip/fail observados en la verificación Codex con y sin socket | `test_require_containers__guard_outcomes_snapshot` (tabla dorada ok/Skipped/Failed) |
| `_isolate_tianguis_env` | `test_isolate_tianguis_env__clears_tianguis_env_and_settings_cache` | autouse en toda la suite (uso en cada test) | comportamiento congelado indirectamente por los snapshots de config |
| `_with_session` | vía los métodos públicos de `MCPTestClient` que lo usan | ídem | snapshots de `initialize`/`list_tools`/`call_tool` lo atraviesan |

Los helpers privados de una línea `_settings` se cubren vía sus tests unitarios.
`_load_sample` es un helper privado de lectura de datos de regresión de dos
sentencias, cubierto por los tests que consumen el ejemplo.

**Snapshots creados en esta fase (justificación):** 12 snapshots como casos
dorados: metadatos del servidor, configuración pública de `Settings`,
configuración observable de `get_settings` y JSON de anuncio de ejemplo (los 4
iniciales); `list_tools`/`call_tool`/identidad de la app de prueba (3, primera
verificación Codex §10.1); e identidad de fixtures, DSN/dirección de fixtures,
tabla del guard e `initialize` del cliente (5, segunda verificación Codex
§10.2). No se modificó ningún snapshot preexistente salvo regeneración aditiva
(nuevos casos, sin alterar los anteriores).

## 6. Decisiones tomadas

1. **`mcp>=1.30,<2`** (instalado 1.30.0): FastMCP y el transporte en memoria
   (`mcp.shared.memory`) tienen API estable y documentada; se evita el salto a
   2.x hasta que el contrato MCP de la Fase 2 esté implementado y probado. A
   revisar en Fase 2.
2. **`pydantic-settings`** para config por entorno (`TIANGUIS_*`, `.env`), con
   `SecretStr` para DSNs (no se filtran en logs/repr).
3. **`config.py` y `mcp_server/app.py`** no figuran explícitamente en §8; se
   añaden como infraestructura mínima (configuración 12-factor y fábrica FastMCP).
   No agregan herramientas ni tocan el contrato MCP §4.
4. **Fixture de cliente MCP = `MCPTestClient`** (sesión nueva por operación) en
   lugar de un fixture `async` que mantenga abierta una `ClientSession`: el
   transporte en memoria usa un *task group* de anyio y pytest-asyncio finaliza
   los fixtures async en otra tarea (`RuntimeError: Attempted to exit cancel
   scope in a different task...`). El wrapper mantiene el requisito de
   “servidor en memoria + cliente reutilizable”, no usa red externa y expone
   `async with mcp_client.session()` para casos avanzados.
5. **Compose**: la app usa por defecto el DSN de **PgBouncer en el puerto 6432
   del host**; Postgres publicado en 5432 para psql/administración. PgBouncer
   escucha en **5432 dentro del contenedor** (comportamiento del entrypoint de
   `edoburu/pgbouncer`, no en 6432 como asumía el primer borrador) y publica
   6432:5432. Los 3 servicios tienen healthcheck y PgBouncer espera a Postgres
   saludable.
6. **Skip de testcontainers**: los fixtures detectan el runtime; sin runtime
   hacen `skip` con motivo explícito, salvo `TIANGUIS_REQUIRE_CONTAINERS=1`
   (CI), donde **fallan**. Así el skip local no puede enmascarar un CI roto.
7. **CI**: un job `test` que corre `make test` completo (en una sola invocación
   para medir cobertura agregada) con dind y guard explícito de la API de Docker;
   se conservan SAST, Secret-Detection y publicación.
8. **pre-commit con hooks locales** (`language: system`): usa las herramientas
   del entorno instalado con `.[dev]`, sin descargar entornos ni fijar versiones
   distintas a las del proyecto. `ruff --fix`/`format` pueden mutar archivos:
   es el comportamiento estándar de ruff, no un fallo de verificación.
9. **`migrations/`** (no `alembic/`) según §8; ver inconsistencias en §9.

## 7. Limitaciones históricas del sandbox de desarrollo

La entrega inicial registró estas limitaciones. La verificación actual de Codex
sí ejecutó contenedores fuera del sandbox con aprobación (ver §4).

El sandbox de desarrollo original **no podía ejecutar contenedores**:

- No hay socket Docker ni CLI (`docker: command not found`).
- `podman` existe, pero falla al crear user namespaces
  (`newuidmap: write to uid_map failed: Operation not permitted`), por lo que
  `podman-compose`/`make up` tampoco funcionan aquí.
- Sólo hay Python 3.14 del sistema; se instaló **Python 3.12.15** con `uv` dentro
  del workspace (`.venv`, ignorado por git) para validar con la versión del stack.

Consecuencia: en local los 2 tests de testcontainers **se saltan con motivo
explícito**; `make up`, `docker compose config` y el pipeline real de GitLab no
se ejecutaron. Todo lo demás (lint, unit, integration con cliente MCP en memoria,
regression, cobertura, pre-commit, clon limpio) sí se validó localmente con Python
3.12. **CI es la verificación autoritativa de testcontainers/dind.**

## 8. Commits en `fase-0`

```
<reporte>  docs: disposición de la 2ª verificación Codex (28d3bf8) en el reporte
ec7619c    test: completa la matriz de la política para fixtures y soporte
28d3bf8    docs: disposición de la verificación Codex (b332fe5) en el reporte
6b7ebe5    test: cubre la política de pruebas para la infraestructura de tests
51fd904    fix(make): 'up' ya no enmascara fallos de salud del stack
b332fe5    docs: cierra MEDIO-1/2/3 en el reporte de Fase 0 (ALTO-1 pendiente del humano)
28fae26    chore: corrige rutas muertas de CODEOWNERS
a99ff4e    docs: incorpora la arquitectura corregida por el humano
4e9b518    docs: disposición de la auditoría externa en el reporte de Fase 0
aef4b5a    test: refuerza regresiones de get_settings y metadatos del paquete
cca04a9    fix(infra): PgBouncer escucha en 5432 interno y añade healthcheck
de90579    docs: reporte de Fase 0 con verificación, decisiones y pendientes para Codex
87b4af1    docs: AGENTS.md, README, arquitectura canónica y plan de Fase 0
8af23d0    chore(infra): compose con Postgres 16+pgvector, Redis 7 y PgBouncer
3a9f3c3    ci: Makefile estándar, pipeline lint+test con dind y pre-commit
645f68e    build: pyproject con stack completo, mypy estricto, marcadores y cobertura 80%
6453bd0    feat: configuración por entorno y fábrica FastMCP con sus tres tipos de prueba
b9d71f0    chore: esqueleto de paquetes, directorios de pruebas e infraestructura base
```

## 9. Problemas abiertos / notas para Codex

> MEDIO-1/2/3 y los hallazgos Codex 1–2 quedaron **corregidos** (§10 y §10.1).
> Lo que sigue abierto es solo esto:

1. **CI nunca ejecutado en GitLab (ALTO-1 = Codex-3) — pendiente del humano:**
   `.gitlab-ci.yml` es correcto estáticamente, pero falta el pipeline verde real.
   Requiere abrir el MR de `fase-0` y un runner con dind. No accionable desde el
   sandbox.
2. **Licencia pendiente** (`pyproject.toml` con `license` comentado y sin
   `LICENSE`); decisión registrada en `GUIA.md`, fuera de alcance de Fase 0.
3. **Cobertura 100% es poco significativa todavía** (31 sentencias; la mayoría de
   paquetes son stubs sin código). El umbral del 80% empieza a exigir de verdad en
   Fase 1; no bajar el umbral.
4. **Ejecución local del stack en este sandbox:** `make up` y el CI no se pueden
   ejecutar aquí (ver §7), pero la verificación Codex ya los corrió con éxito en
   un clon limpio con Podman (stack saludable, 6432→5432, integración completa,
   27 passed / 0 skips); el registro está en §10.1. El `make up` además ya no
   enmascara fallos de salud (`51fd904`).

## 10. Auditoría externa y disposición

Se solicitó una auditoría de solo lectura. `ask_kimik3` no estaba disponible
(error de configuración del proveedor: `pi-ai provider "moonshotai" has no
configured model "kimi-k3.1-pro"`); la auditoría la realizó `ask_glm53` contra
HEAD `de90579`, sin hallazgos CRÍTICOS y confirmando empíricamente lint, suite,
cobertura y el backstop skip→fail. Disposición de cada hallazgo:

| Hallazgo | Nivel | Disposición |
|---|---|---|
| CI nunca ejecutado en GitLab | ALTO-1 | **Abierto**: pendiente del humano (abrir MR y exigir pipeline verde; ver §9.1) |
| PgBouncer sin healthcheck vs T4 | ALTO-2 | **Corregido** en `cca04a9`: healthcheck `pg_isready`; además se corrigió el mapeo de puerto (la imagen escucha en 5432 interno) |
| §8 omite `tests/regression/`, `config.py`, `app.py` | MEDIO-1 | **Corregido** en `a99ff4e`: el humano actualizó `docs/ARCHITECTURE.md` §8 (incluye `config.py`, `mcp_server/app.py` y `tests/regression/`); AGENTS.md y README ya eran consistentes |
| Ejemplo de subcat `ITC:LAP` inválido | MEDIO-2 | **Corregido** en `a99ff4e`: §5 usa `CMP:LAP` y explicita el alfabeto (A–Z y 2–9 sin O, I, 0, 1); el sample de regresión ya usaba `CMP:LAP` |
| `CODEOWNERS` con rutas muertas | MEDIO-3 | **Corregido** en `28fae26`: `/alembic/` → `/migrations/` y `/src/tianguis/security/` → `/src/tianguis/mcp_server/auth.py`; verificado que todas las rutas existen |
| Regresión de `get_settings` débil | BAJO-1 | **Corregido** en `aef4b5a`: nuevo snapshot de caché+entorno |
| `test_smoke` casi tautológico | BAJO-2 | **Corregido** en `aef4b5a`: compara `__version__` con metadata instalada |
| Snapshot de JSON estático circular | BAJO-3 | **Aceptado**: la tarea 8 pide snapshot de JSON de ejemplo; el valor real está en las otras aserciones del test |
| pre-commit muta archivos | BAJO-4 | **Aceptado**: comportamiento estándar de ruff, documentado |
| Credenciales dev por defecto | BAJO-5 | **Aceptado**: solo desarrollo, sin secretos reales, `.env` ignorado |

### 10.1 Verificación Codex (CAMBIOS REQUERIDOS sobre `b332fe5`) y disposición

Codex verificó la fase en un clon limpio con Podman local y todo en verde:
`make up` saludable (postgres, redis, pgbouncer con 6432→5432), `make lint`,
unit/integration/regression y `make test` con **27 passed, 0 skips, cobertura
100%**; además validó marcadores por directorio, mypy sin supresiones, el cliente
MCP bloqueando sockets, `.env.example` completo y escaneo de secretos limpio.
Veredicto: **CAMBIOS REQUERIDOS** por tres hallazgos:

| # | Hallazgo | Disposición |
|---|---|---|
| 1 | Política de pruebas incompleta para funciones públicas de soporte en `tests/` (`MCPTestClient`, `build_test_app`, `echo`, `canonical_json`, fixtures) | **Corregido** en `6b7ebe5`: unit + regression versionados para cliente, fábrica, herramienta y `canonical_json`; fixtures de contenedores cubiertos por su único punto de entrada posible (`tests/integration/test_infra.py`), excepción documentada en §5 |
| 2 | `make up` enmascaraba fallos de salud (`up -d --wait \|\| up -d` terminaba 0 con healthcheck roto) | **Corregido** en `51fd904`: sondeo de soporte `--wait` (`COMPOSE_SUPPORTS_WAIT`) e invocación única; verificado con Compose simulado (soporta+falla ⇒ make exit 2; errores siempre propagados) |
| 3 | CI pendiente de evidencia externa (sin pipeline GitLab observado para el SHA) | **Abierto**: coincide con ALTO-1 (§9.1), pendiente del humano; no es un fallo demostrado de CI |

La evidencia de la propia verificación (contenedores saludables, integración
completa con runtime real) queda registrada arriba; el pipeline de GitLab sigue
siendo el requisito de cierre.

### 10.2 Segunda verificación Codex (CAMBIOS REQUERIDOS sobre `28d3bf8`) y disposición

Codex re-verificó en clon limpio con Podman: `make up` saludable (PgBouncer
6432→5432), `make lint`, unit 29 / integration 5 / regression 9 con runtime
real, `make test` 43 passed / 0 skips / cobertura 100%; marcadores por
directorio correctos, guard skip→fail confirmado (exit 2 sin socket), cliente
MCP con sockets bloqueados, `.env.example` completo y sin secretos. Veredicto:
**CAMBIOS REQUERIDOS** por dos hallazgos:

| # | Hallazgo | Disposición |
|---|---|---|
| 1 | Faltantes en la matriz: `canonical_json` sin integración que la invoque; `MCPTestClient.initialize` sin regression; los 7 fixtures públicos sin unit/regression propios; reporte inexacto al afirmar que `canonical_json` se ejercitaba en integración y al describir `_containers_available`, `_require_containers` y `_isolate_tianguis_env` como “helpers triviales de una línea” | **Corregido** en `ec7619c`: 15 unit de fixtures/helpers con fakes (ramas skip/fail/ok del guard incluidas), integración real de `canonical_json` sobre salida MCP, snapshots de `initialize`, identidad de fixtures, DSN/dirección y tabla dorada del guard; matriz y redacción del reporte corregidas en §5 |
| 2 | Falta evidencia del pipeline del SHA revisado (las reglas de CI habilitan MR, `main` y tags; un push aislado a `fase-0` no basta) | **Abierto**: coincide con ALTO-1/Codex-3 (§9.1), pendiente del humano (abrir MR); no es un fallo demostrado del pipeline |

## 11. Qué debe verificar Codex (checklist)

1. Clon limpio: `make up`, `make lint`, `make unit`, `make integration`,
   `make regression` (con Docker real; el job `test` de GitLab es la ruta CI).
2. `make test` corre los 3 marcadores; `make unit`/`integration`/`regression`
   se ejecutan por separado; `pytest -m security`/`-m load` no rompen la
   colección (hoy no hay tests de esos tipos, sólo README).
3. `mypy` está en `strict` sobre `src/` y sin supresiones injustificadas
   (`files = ["src"]`; no hay `# type: ignore` en `src/`).
4. Fixture de cliente MCP reutilizable y sin red externa (ver §6.4): probar
   `tests/integration/test_mcp_client.py` sin contenedores.
5. Sin secretos, `.env` ignorado y `.env.example` completo; el `.env` se probó
   en un directorio temporal.
6. Política de pruebas función por función (§5): marcar cualquier faltante como
   CAMBIOS REQUERIDOS.
7. Comportamiento del skip de contenedores: `make integration` local sin Docker
   termina verde con skip; con `TIANGUIS_REQUIRE_CONTAINERS=1` debe fallar.
8. Compose: healthcheck de PgBouncer, mapeo `6432:5432` y DSN de la app al
   puerto 6432 del host.
9. Los 12 snapshots están justificados (§5); cualquier cambio futuro requiere
   justificación escrita.
10. Documentos normativos ya corregidos: `docs/ARCHITECTURE.md` §5/§8 (clave
    `CMP:LAP`, `config.py`, `mcp_server/app.py`, `tests/regression/`) y
    `CODEOWNERS` (todas las rutas existen: `.gitlab-ci.yml`, `.gitlab/`,
    `pyproject.toml`, `src/tianguis/mcp_server/auth.py`, `migrations/`).
11. Único punto de cierre pendiente del humano: pipeline real de GitLab en el MR
    (ALTO-1 / Codex-3, §9.1 y §10.1).
12. `make up`: con Compose simulado, un healthcheck roto debe hacer fallar el
    target (ver `51fd904`); con Podman/Docker real debe quedar saludable, como
    ya verificó Codex dos veces.
13. Matriz §5 completa tras la segunda verificación: los fixtures tienen unit
    (fakes) y regression (snapshots) propios, y los helpers multi-línea tests
    dedicados; re-correr la matriz función por función sobre el HEAD final.


## 12. Correcciones implementadas por Codex tras bf018ea

- `redis_container`: caso dorado que ejecuta el generador real sobre un fake y
  verifica imagen, entrega y cierre. Unit e integración real ya existentes.
- `_containers_available`: nuevo caso dorado de las cuatro salidas y cierre;
  reemplazo del unit sin aislamiento por tres casos con factory/ping simulados.
- No se cambian funciones productivas ni el contrato MCP ni dependencias.
- Justificación de regresiones: dos casos dorados con expectativas literales
  en Python, para cerrar la cobertura inexistente atribuida por la matriz.
  Los 12 snapshots anteriores se conservan sin modificación.
- Verificación final y evidencia: `FASE-0-VERIFICACION-CODEX.md`.
- CI remoto sigue pendiente hasta observar un pipeline para el SHA final.


### Resultado de cierre local

Commit de pruebas `fb6856b`: hallazgos locales corregidos y suite completa real
verde en clon limpio. Consulta GitLab sin token: HTTP 404; no es evidencia de
pipeline inexistente ni fallido. Dictamen integral CAMBIOS REQUERIDOS solo por
pipeline remoto pendiente. El último commit de documentación registra evidencia
sin alterar el código verificado. Evidencias en `evidence/fase-0-fb6856b/`.
