# Verificación de la Fase 0 de tianguis

**CAMBIOS REQUERIDOS.** Verificado el 2026-10-25 sobre la rama `fase-0`, SHA `bf018ea9702e04467b72644461d74237cb092b37`. La ejecución local desde un clon limpio pasa con contenedores reales: 64 pruebas, cero skips y cobertura del 100%. Persisten faltantes de la política de pruebas y una prueba unitaria sin aislamiento del runtime. La ejecución del pipeline GitLab para este SHA no fue observada.

Fuentes normativas revisadas: `AGENTS.md`, `docs/ARCHITECTURE.md` y `docs/phases/FASE-0-REPORT.md`. Alcance de la matriz: funciones de producción y soporte introducidas en `main...fase-0`; se excluyen las propias funciones de test y sus dobles privados de una obligación recursiva de metapruebas.

## Hallazgos priorizados

1. **Alta — Falta regression de `redis_container`.** `tests/integration/conftest.py:97`; caso atribuido: `tests/regression/test_snapshot_fixtures.py:65`. El test crea un `SimpleNamespace` y llama únicamente a `redis_address.__wrapped__`; nunca crea ni avanza el generador `redis_container`. `docs/phases/FASE-0-REPORT.md:141` declara esa cobertura incorrectamente. La traza durante los 14 tests de regresión registra `REDIS_CONTAINER_CALLS 0`. Añadir un caso dorado que ejecute el fixture con un contenedor fake y compruebe su comportamiento observable.
2. **Media — Una prueba unit llama al runtime externo sin fake.** `tests/unit/test_integration_fixtures.py:49` llama directamente a `_containers_available()`, que ejecuta `DockerClient.from_env()` y `ping()` (`tests/integration/conftest.py:40`). El test solo comprueba que devuelve un booleano; puede pasar incluso si el runtime falla, porque el helper captura la excepción. Un espía confirma `EXTERNAL_RUNTIME_FACTORY_CALLS ['DockerClient.from_env']` y el test sigue pasando cuando esa llamada lanza una excepción. Sustituir la dependencia por un fake, o retirar este caso redundante frente a los casos unitarios aislados existentes. Incumple la regla de unit sin red/DB y con dependencias externas simuladas.
3. **Media — El reporte atribuye regression inexistente a `_containers_available`.** `docs/phases/FASE-0-REPORT.md:149`; implementación en `tests/integration/conftest.py:35`; caso atribuido en `tests/regression/test_snapshot_fixtures.py:76`. El snapshot modifica `CONTAINERS_AVAILABLE` y prueba `_require_containers`; no llama a `_containers_available`. La traza durante los tests confirma `CONTAINERS_AVAILABLE_CALLS 0`. La llamada realizada al importar el módulo no tiene una aserción de regresión sobre su resultado. Añadir el caso dorado del helper con Docker simulado y corregir la matriz.
4. **Media — CI pendiente de evidencia de ejecución.** `.gitlab-ci.yml:47` configura el job completo y `.gitlab-ci.yml:68` invoca `make test`; no se observó pipeline GitLab del SHA revisado. Las reglas de `.gitlab-ci.yml:32` habilitan MR, rama principal y tags, no un push aislado a `fase-0`. Obtener el pipeline verde del MR para cerrar la fase. Es una limitación de verificación, no un fallo demostrado de CI.

Los faltantes anteriores de `canonical_json` en integración, `MCPTestClient.initialize` en regresión y los fixtures MCP/Postgres sí fueron corregidos. No se modificaron funciones ni snapshots durante esta revisión.

## Clon limpio y comandos

Clon: `<TMP>/tianguis-verify-bf018ea`. Entorno nuevo con Python 3.12.15. El clon no tenía cambios versionados antes ni después de las pruebas; `.env`, `.venv` y artefactos de cobertura quedan ignorados. Se usó Podman, permitido por el proyecto. Instalación y runtime se ejecutaron fuera del sandbox por sus restricciones de red y acceso al socket.

```bash
# Desde la raíz del checkout local
git clone --no-hardlinks --branch fase-0 . <TMP>/tianguis-verify-bf018ea
./.venv/bin/python -m venv <TMP>/tianguis-verify-bf018ea/.venv
cd <TMP>/tianguis-verify-bf018ea
source .venv/bin/activate
cp .env.example .env
make install
COMPOSE_PROJECT_NAME=tianguis-verify-bf018ea make up
make lint
make unit
make regression
export DOCKER_HOST=unix://<RUNTIME>/podman/podman.sock
export TESTCONTAINERS_RYUK_DISABLED=true
export TIANGUIS_REQUIRE_CONTAINERS=1
make integration
make test
```

| Comando | Resultado observado | Evidencia |
|---|---|---|
| `make install` | Exit 0; paquete editable instalado en el entorno nuevo | [install.log](evidence/fase-0-bf018ea/install.log) |
| `make up` | Exit 0; `podman-compose up -d --wait` | [up.log](evidence/fase-0-bf018ea/up.log) |
| `podman ps --filter label=com.docker.compose.project=tianguis-verify-bf018ea --format '{{.Names}} {{.Status}} {{.Ports}}'` | Postgres, Redis y PgBouncer healthy; PgBouncer 6432→5432 | [health.log](evidence/fase-0-bf018ea/health.log) |
| `make lint` | `All checks passed!`; `60 files already formatted`; `Success: no issues found in 21 source files` | [lint.log](evidence/fase-0-bf018ea/lint.log) |
| `make unit` | `44 passed, 20 deselected` | [unit.log](evidence/fase-0-bf018ea/unit.log) |
| `make integration` con runtime real | `6 passed, 58 deselected` | [integration-real.log](evidence/fase-0-bf018ea/integration-real.log) |
| `make regression` | `14 passed, 50 deselected`; `12 snapshots passed` | [regression.log](evidence/fase-0-bf018ea/regression.log) |
| `make test` con runtime real | `64 passed`; cero skips; `TOTAL 31 ... 100%` | [test-real.log](evidence/fase-0-bf018ea/test-real.log) |

Los dos tests de infraestructura validaron Postgres 16, extensión pgvector, Redis 7 y escritura/lectura real. El 100% cubre solo 31 sentencias productivas; no prueba cumplimiento de la matriz de soporte. `domain/` aún contiene stubs.

## Marcadores y configuración de CI

La inspección de todos los items de pytest comprueba que cada uno tiene exactamente el marcador correspondiente a su directorio:

```text
MARKERS {'integration': 6, 'regression': 14, 'unit': 44} INVALID []
64 tests collected
```

`Makefile:11` define `unit or integration or regression`, usado por `make test`. CI ejecuta `make lint` y `make test` y establece `TIANGUIS_REQUIRE_CONTAINERS=1`, con un ping explícito previo a dind. Configuración parseada: [config.log](evidence/fase-0-bf018ea/config.log). No se ejecutaron los jobs remotos ni sus templates externos.

Se verificó que la ausencia de runtime no produce un falso verde cuando CI exige contenedores:

```bash
DOCKER_HOST=unix://<TMP>/tianguis-runtime-inexistente.sock \
TIANGUIS_REQUIRE_CONTAINERS=1 make integration
```

Resultado: exit 2 de make; `4 passed, 58 deselected, 2 errors`. Los errores son los dos fixtures de infraestructura. [guard.log](evidence/fase-0-bf018ea/guard.log).

La separación por marcadores es correcta; el aislamiento semántico de unit presenta el hallazgo 2.

## mypy, cliente MCP y secretos

- **mypy:** `pyproject.toml:66` tiene `strict = true`, `files = ["src"]`; `make lint` ejecutó `mypy src` sobre 21 archivos. La búsqueda de `type: ignore`, `noqa`, `ignore_errors`, `disable_error` y `follow_imports` en `src/` no devolvió coincidencias. Los overrides `ignore_missing_imports` se limitan a `testcontainers.*` y `syrupy.*`, dependencias de pruebas no importadas por el código productivo actual. No se observaron supresiones injustificadas en `src/`.
- **MCP reutilizable:** `MCPTestClient` expone `initialize`, `list_tools`, `call_tool` y `session`; usa `create_connected_server_and_client_session`. Se ejecutaron las cuatro integraciones MCP con `socket.socket.connect`, `connect_ex`, `bind` y `socket.create_connection` bloqueados: `4 passed`. La prueba mide las operaciones MCP después de la colección; no afirma que la colección de fixtures nunca sondee Docker.
- **Entorno:** comparación de `Settings.model_fields` y de todas las variables interpoladas de Compose contra `.env.example`: `ENV_MISSING []`. Completo para la configuración de la aplicación y Compose de Fase 0. Las variables de infraestructura de CI están declaradas en el pipeline.
- **Secretos:** `SECRET_PATTERN_HITS []`, `TRACKED_ENV []`, `ENV_IGNORE .env`. Se inspeccionaron configuración y coincidencias de password/secret/token/api.key, además de buscar claves privadas y patrones de tokens conocidos en los archivos versionados del SHA. Solo se observaron credenciales de desarrollo y datos ficticios de tests. Esta revisión no certifica ausencia absoluta de secretos ni cubre todo el historial Git. [secret-review.log](evidence/fase-0-bf018ea/secret-review.log).

## Matriz de pruebas por función

✓ indica que el cuerpo de la función se ejercita por ese tipo y hay comprobaciones de su salida o del flujo; puede ser cobertura indirecta. — indica falta. La matriz considera el cambio completo de la fase, siguiendo la política de arquitectura de pruebas «en el mismo cambio», no que cada commit intermedio histórico esté completo.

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
| Fixture `redis_container` | ✓ | ✓ | **—** | Fake unit; Redis real; ningún test regression lo ejecuta |
| Fixture `redis_address` | ✓ | ✓ | ✓ | Fake unit; conexión real; snapshot dirección |
| `_containers_available` | ✓* | ✓** | **—** | Casos fake unit; detección real para integración; sin regresión de salida |
| `_require_containers` | ✓ | ✓ | ✓ | Casos ok/skip/fail; fixtures reales; snapshot tabla guard |
| `_isolate_tianguis_env` | ✓ | ✓ | ✓ | Test dedicado unit; fixture autouse y comportamiento config/MCP/snapshots |
| `MCPTestClient._with_session` | ✓ | ✓ | ✓ | Métodos públicos del cliente en los tres tipos |
| `_settings` en `test_config.py` | ✓ | — | — | Helper privado trivial de construcción de datos para unit; exento por política |
| `_settings` en `test_app.py` | ✓ | — | — | Helper privado trivial de construcción de datos para unit; exento por política |
| `_load_sample` en `test_snapshot_example_ad.py` | — | — | ✓ | Helper privado de lectura del dato de regresión; dos sentencias, no una como dice el reporte |

\* Existen casos unitarios aislados válidos, pero además el caso `returns_bool` incumple aislamiento: hallazgo 2.

\** Se ejecuta al importar con runtime real y su resultado habilita los fixtures reales. Esto no equivale a una regresión con aserción sobre la salida del helper.

Los métodos nuevos de `_FakeContainer` (`__init__`, `__enter__`, `__exit__`, en los módulos unit y regression) y de `_Client` (`from_env`, `ping`, `close`, dentro de un test unit) son dobles privados de prueba. Se ejercitan por los tests que los definen; no se exige otra capa recursiva de tests para esos dobles. Las funciones `test_*` son casos de prueba, no API productiva ni fixtures públicos. `_load_sample` tampoco es una función pública; su descripción como helper de una línea es inexacta, sin constituir un bloqueo adicional de API pública.

## Evidencia adicional reproducible

Desde el clon y con su entorno activado, los siguientes scripts se ejecutaron mediante Python. Se conservan como `.py.txt` en el directorio de evidencia para no incorporarlos a la colección ni al lint del repositorio; Python puede ejecutar directamente esos archivos de texto.

```bash
python <TMP>/tianguis-evidence-bf018ea/probe.py
python <TMP>/tianguis-evidence-bf018ea/trace_regression.py
python <TMP>/tianguis-evidence-bf018ea/unit_network_probe.py
```

- [probe.py.txt](evidence/fase-0-bf018ea/probe.py.txt) → [probe.log](evidence/fase-0-bf018ea/probe.log): marcadores, completitud del entorno, patrones de secretos y MCP con sockets bloqueados.
- [trace_regression.py.txt](evidence/fase-0-bf018ea/trace_regression.py.txt) → [trace.log](evidence/fase-0-bf018ea/trace.log): traza exclusivamente durante los cuerpos de tests de regresión, excluye colección.
- [unit_network_probe.py.txt](evidence/fase-0-bf018ea/unit_network_probe.py.txt) → [unit-network.log](evidence/fase-0-bf018ea/unit-network.log): espía de la fábrica Docker en el caso unitario, tras importar el módulo.

```text
REDIS_CONTAINER_CALLS 0
CONTAINERS_AVAILABLE_CALLS 0
14 passed, 50 deselected
UNIT_RESULT passed
EXTERNAL_RUNTIME_FACTORY_CALLS ['DockerClient.from_env']
```

El stack temporal se apagó con `podman compose -p tianguis-verify-bf018ea down` (exit 0); [down.log](evidence/fase-0-bf018ea/down.log). Se conservaron el clon temporal y los logs. El repositorio original solo recibe este informe y la evidencia; no se realizaron commits ni cambios de implementación.

## Acción de cierre

Completar las regresiones faltantes, aislar el caso unitario y corregir las dos atribuciones de cobertura del reporte. Después ejecutar la suite y obtener evidencia del pipeline verde del MR para el SHA final. No se requiere rediseñar la infraestructura ni ampliar la Fase 0.
