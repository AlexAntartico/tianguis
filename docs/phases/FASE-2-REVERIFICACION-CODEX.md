# Reverificación de Fase 2 — CAMBIOS REQUERIDOS

Fecha: 2026-10-29. Rama: `fase-2`. SHA auditado: `bb8c900`.
Checkout inicial limpio. Esta revisión vuelve a contrastar las correcciones
recientes contra `docs/ARCHITECTURE.md` §4 y `docs/phases/FASE-2-REPORT.md`;
no usa el APROBADO anterior como evidencia de corrección.

**Dictamen: CAMBIOS REQUERIDOS por R2-01 (MEDIO).** La suite existente pasa,
pero una reproducción adicional por MCP HTTP real demuestra que cinco entradas
con NUL llegan a PostgreSQL y se clasifican como `INTERNAL`. No se detectó una
fuga de secretos en los escenarios ejecutados. No se modificó producción.

## Comandos y evidencia nueva

`make up` se ejecutó en el checkout de trabajo con puertos aislados. Lint,
check-leaks y la suite se ejecutaron sobre un clon limpio de `bb8c900`, antes
de añadir el sondeo. Se reutilizó el entorno Python 3.12.15 instalado mediante
PATH y `PYTHONPATH` dirigido al código del clon; no se reinstalaron dependencias.
No se usó el fallback de servicios externos: integración con testcontainers.

```bash
COMPOSE_PROJECT_NAME=tianguis-audit-fase2 POSTGRES_EXPOSED_PORT=35432 REDIS_EXPOSED_PORT=36379 PGBOUNCER_PORT=36432 make up
make lint
make check-leaks
DOCKER_HOST="unix://${XDG_RUNTIME_DIR}/podman/podman.sock" TESTCONTAINERS_RYUK_DISABLED=true TIANGUIS_REQUIRE_CONTAINERS=1 make test
```

| Comprobación | Salida observada |
|---|---|
| `make up` | exit 0; Postgres, Redis y PgBouncer `healthy` |
| `make lint` | `All checks passed!`; 152 archivos formateados; mypy: 27 archivos sin errores |
| `make check-leaks` | `check-leaks: sin fugas detectadas` |
| `make test` | **687 passed, 99 warnings in 200.39s**; cero skips |
| Marcadores de la suite | 496 unit, 95 integration, 96 regression |
| Cobertura | **99.17%** global; domain 100%, módulos MCP ≥95% |
| Snapshots | **74 snapshots passed** |
| Sondeo adicional de R2-01 | **1 failed, 6 warnings in 4.31s**, fallo esperado de la exigencia `SCHEMA_VIOLATION` |

Los warnings son deprecaciones del alias SDK `streamablehttp_client`.
Evidencia completa saneada: `docs/phases/evidence/fase-2-bb8c900-reverificacion/`.
La cantidad de pruebas del sondeo no se suma a las 687 del gate base.

Grep ejecutado sobre la salida completa de `make test`:

```bash
rg -n 'token|token_hash|pepper|Authorization|Bearer' make-test.log
```

Resultado: tres coincidencias, únicamente nombres de archivo `issue_token.py`
en colección/cobertura; ningún valor de token/hash. Además, los tests de fallo
SQL examinan stdout/stderr reales del servidor y buscan token, hash completo,
prefijo, pepper y DSN. No basta con el grep de pytest para concluir esto.

## Los ocho criterios

| Criterio | Resultado de esta ejecución |
|---|---|
| 1. Contrato | Las seis herramientas de Fase 2 conservan nombres/argumentos/resultados y el contrato aprobado de `my_ads`. **Falla R2-01:** datos no almacenables producen `INTERNAL` en vez de error de entrada. `search_categories`, mensajería e inbox son Fase 4 según §9, no faltantes de esta fase. |
| 2. Auth y logs | Hash SHA-256 con pepper; `verify_token_hash` usa `hmac.compare_digest`. Auth válida/inválida y fallo SQL probados; fallo SQL → 503 `INTERNAL` saneado. `hide_parameters=True`. Sin secretos observados en los logs. La comparación de hashes usa la primitiva constante; no se afirma que toda la consulta HTTP tenga duración constante. |
| 3. Rate limit | `asyncio.gather` de 20 llamadas MCP distribuidas entre dos servidores, máximo 5: **5 éxitos / 15 RATE_LIMITED**. Lua realiza limpieza, conteo, inserción y TTL en un único `EVAL`. Regresión adicional prueba cinco miembros distintos con reloj idéntico. |
| 4. Paginación | 30 anuncios con timestamp igual: **25+5**, 30 IDs únicos; inserción intermedia no desplaza la segunda página. Límite 26 rechazado; cursor alterado → `NOT_FOUND`. `my_ads` excluye anuncios ajenos y prueba todos los estados. |
| 5. Dos instancias | Flujo alternado entre dos servidores uvicorn que comparten Postgres/Redis/pepper/clave de cursor; ambas instancias atienden. `stateless_http=True`, sin estado de negocio local ni afinidad requerida con esa configuración. No se desplegó un producto de balanceo: se verificó el reparto alternado de llamadas. |
| 6. Texto no confiable | Título, cuerpo, ubicación y atributos externos confinados en `untrusted_text`; claves arbitrarias numéricas no se promueven. Vacíos anidados y texto literal `"null"` se conservan; errores no reflejan claves arbitrarias. Sin interpretación de instrucciones observada en los flujos probados. |
| 7. Cliente MCP real | SDK oficial `ClientSession` + Streamable HTTP contra uvicorn: **publicar → buscar → leer → cerrar** correcto, también alternando instancias. El sondeo adicional usa el mismo transporte real. |
| 8. Pruebas por función | Inventario AST: **85 funciones de producción nuevas/modificadas** respecto de `fase-1`, todas presentes en la matriz; seis funciones de infraestructura y dos métodos retirados también documentados. U/I/R existentes; **faltan los casos de R2-01 en los tres tipos**. |

Pruebas de comportamiento principales ejecutadas:

- `tests/integration/test_app.py::test_create_http_app__real_entrypoint`
- `tests/integration/test_app.py::test_app_main__real_entrypoint_two_instances_no_affinity`
- `tests/integration/test_app.py::test_rate_limit__burst_20_max_5_over_http`
- `tests/integration/test_app.py::test_pagination__equal_timestamps_25_plus_5_and_new_insertion`
- `tests/integration/test_auth.py::test_authenticate__sql_failure_never_logs_hash`
- `tests/integration/test_my_ads_contract.py::test_my_ads__contract_arguments_over_http`
- `tests/integration/test_mcp_argument_boundary.py`
- `tests/integration/test_untrusted_boundary.py`

La tabla completa función × U/I/R está en
`docs/phases/FASE-2-REVERIFICACION-MATRIZ.md` (93 filas, incluidas dos retiradas).
Los nombres de los tests por celda se conservan en
`docs/phases/FASE-2-MATRIZ-CODEX.md`: 467 referencias verificadas por AST.
Los wrappers triviales se cubren mediante sus implementaciones y entradas MCP,
según la excepción documentada de AGENTS.md §7.

## Hallazgo priorizado

### R2-01 · MEDIO — Datos con NUL se confunden con una avería de infraestructura

**Ubicación y funciones:**

- `src/tianguis/mcp_server/tools.py:235`, `_validate_post_input`: valida
  tipos/longitudes/precio, pero no detecta NUL en título, cuerpo o ubicación.
- `src/tianguis/mcp_server/tools.py:320`, `_validate_attributes`: el JSON Schema
  puede admitir texto que PostgreSQL JSONB no puede almacenar.
- `src/tianguis/mcp_server/tools.py:415`, `search_ads_impl`: valida que
  `filters` sea objeto, pero sus cadenas llegan directamente al filtro JSONB.
- `src/tianguis/mcp_server/tools.py:577`, `StableJsonErrorTool.run`: sanea el
  `DBAPIError` resultante como `INTERNAL`. El wrapper protege el detalle;
  el fallo a corregir está antes de la escritura/consulta.

**Problema y por qué importa:** un cliente puede enviar JSON válido con
`"a\u0000b"`. La validación acepta el dato, PostgreSQL lo rechaza y el cliente
recibe un código que sugiere avería del servidor. Reintentar la misma entrada
nunca resolverá el problema; también falla una búsqueda con ese filtro.
La reproducción no mostró escrituras parciales ni revelación del dato en el error.
Es un borde que quedó sin cubrir, no una regresión demostrada introducida por
los últimos commits.

**Evidencia:** el script conservado en
`docs/phases/evidence/fase-2-bb8c900-reverificacion/probe_postgres_text.py.txt`
se copió, solo en el clon de auditoría, a
`tests/integration/test_reaudit_probe.py`. Se ejecutó:

```bash
DOCKER_HOST="unix://${XDG_RUNTIME_DIR}/podman/podman.sock" TESTCONTAINERS_RYUK_DISABLED=true TIANGUIS_REQUIRE_CONTAINERS=1 python -m pytest -q -s tests/integration/test_reaudit_probe.py
```

Salida resumida de `probe-red.log`:

```text
nul_title     -> isError=true, INTERNAL
nul_body      -> isError=true, INTERNAL
nul_location  -> isError=true, INTERNAL
nul_attribute -> isError=true, INTERNAL
nul_filter    -> isError=true, INTERNAL
normal_control -> isError=false, pending
persisted = 1
AssertionError: se esperaba SCHEMA_VIOLATION en los cinco casos nul_*
1 failed, 6 warnings in 4.31s
```

Los cinco errores generan `error_type=DBAPIError`; el control válido publica
correctamente. La prueba falla por el código de respuesta, no por ausencia de
Postgres/Redis ni un fallo al iniciar el cliente.

**Corrección propuesta e interfaz a respetar:** validar las cadenas destinadas
a TEXT/JSONB antes de enviarlas al repositorio, incluyendo claves/valores
anidados de `attributes` y `filters`. Rechazar NUL con `SCHEMA_VIOLATION` y
un detalle fijo, sin eco de entrada. No eliminar/reemplazar caracteres
silenciosamente. Conservar nombres, argumentos y respuestas de §4, así como
`INTERNAL` para averías reales. No convertir indiscriminadamente todo
`DBAPIError` en error de entrada. No se requiere cambiar columnas ni dependencias.

**Archivos autorizados para la corrección propuesta:**

- `src/tianguis/mcp_server/tools.py`.
- `tests/unit/test_mcp_argument_boundary.py`.
- `tests/integration/test_mcp_argument_boundary.py`.
- `tests/regression/test_mcp_argument_boundary.py`.
- `docs/phases/FASE-2-PLAN.md`, `docs/phases/FASE-2-REPORT.md` y las matrices
  para registrar decisión, funciones tocadas y evidencia final.

**Tests faltantes:**

| Tipo / nombre propuesto | Archivo | Entradas y salida esperada | Caso borde/control |
|---|---|---|---|
| Unit: `test_validate_post_input__rejects_nul_without_echo` | `tests/unit/test_mcp_argument_boundary.py` | NUL en título/cuerpo/ubicación → `TianguisError(SCHEMA_VIOLATION)`, sin valor externo en detalle | NUL al inicio/medio/final; texto Unicode, tab y newline válidos |
| Unit: `test_search_ads_impl__rejects_nul_filters_before_repository` | mismo archivo unit | Claves/valores NUL en filtros, incluidos objetos/listas anidados → `SCHEMA_VIOLATION`, sin ejecutar `search_visible` | `None`, `{}`, cero y `False` conservan semántica |
| Unit: `test_validate_attributes__rejects_nested_nul` | mismo archivo unit | Esquema permisivo con NUL en claves/valores anidados → `SCHEMA_VIOLATION` | Null JSON, listas vacías y cadena literal de seis caracteres `\u0000` se preservan |
| Integration: `test_post_ad_search_ads__nul_inputs_over_http` | `tests/integration/test_mcp_argument_boundary.py` | Cliente MCP HTTP + Postgres/Redis reales, cinco casos reproducidos y extensiones anidadas → `isError=true`, `SCHEMA_VIOLATION`; conteo de anuncios sin cambios | Publicación válida posterior → pending, lectura literal y búsqueda normales |
| Regression: `test_post_ad_search_ads__nul_errors_golden` | `tests/regression/test_mcp_argument_boundary.py` | Corpus fijo anterior → error JSON exacto y saneado; debe fallar sobre bb8c900 | Texto literal `\u0000` no se interpreta; fallo real de DB sigue siendo `INTERNAL` |

**Criterio de salida verificable:** reproducción anterior verde exigiendo
`SCHEMA_VIOLATION` en los cinco casos; extensiones anidadas cubiertas; ningún
INSERT inválido ni filtro JSONB con NUL llega al repositorio; control válido
intacto. Toda función nueva/modificada tiene U/I/R en el mismo cambio.
Después: `make up`, `make lint`, `make check-leaks`, `make test` con
contenedores reales, cero skips, grep limpio y reporte con SHA exacto.

## PROMPT DE CORRECCIÓN

```text
Trabaja en fase-2. Lee AGENTS.md, docs/ARCHITECTURE.md §4,
docs/phases/FASE-2-REPORT.md y docs/phases/FASE-2-REVERIFICACION-CODEX.md.
Corrige únicamente R2-01 (MEDIO): NUL en datos de post_ad y filtros de
search_ads llega a PostgreSQL y responde INTERNAL. Usa el reproducer de
docs/phases/evidence/fase-2-bb8c900-reverificacion/probe_postgres_text.py.txt.
Escribe primero tareas y criterios en docs/phases/FASE-2-PLAN.md.
Valida antes del repositorio texto y JSON recursivo (incluidas claves),
rechaza NUL con SCHEMA_VIOLATION fijo sin eco; no elimines caracteres ni
interpretes texto. Conserva literal la secuencia de seis caracteres \u0000.
Mantén INTERNAL para fallos reales y respeta el contrato my_ads aprobado.
Solo toca src/tianguis/mcp_server/tools.py, los tres archivos existentes
 tests/unit/test_mcp_argument_boundary.py,
 tests/integration/test_mcp_argument_boundary.py,
 tests/regression/test_mcp_argument_boundary.py,
y plan/reporte/matrices de Fase 2. No cambies esquema, dependencias ni CI.
Añade las pruebas U/I/R indicadas por R2-01; cada función tocada debe tener
los tres tipos. Demuestra rojo antes y verde después con cliente MCP HTTP,
Postgres/Redis reales y conteo de anuncios sin cambios tras entradas inválidas.
Corre make up, make lint, make check-leaks y TIANGUIS_REQUIRE_CONTAINERS=1
make test. Haz grep de tokens/hashes en los logs y sanea rutas de evidencia.
Repite el gate en clon limpio, registra SHA/conteos/cobertura y emite
APROBADO o CAMBIOS REQUERIDOS. No hagas merge ni inicies Fase 3.
```
