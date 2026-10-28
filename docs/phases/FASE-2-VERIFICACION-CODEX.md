# Fase 2 — CAMBIOS REQUERIDOS

Rama `fase-2`, SHA auditado `e5d468ab5ce8aa96d95ba38c45accae65135a702`.
Base de comparación `fase-1` en `a333fb1dd31f25f38fa6f9984fde4f4a350608bc`.
Árbol limpio al comenzar. No se cambió implementación, contrato, pruebas ni snapshots.
Esta auditoría agrega únicamente documentos y evidencia saneada; no publica ni hace merge.

Fuentes: `docs/ARCHITECTURE.md` §4, §6 y política de pruebas;
`AGENTS.md` §6–7; `docs/phases/FASE-2-PLAN.md`; `docs/phases/FASE-2-REPORT.md`.
El reporte de fase no puede modificar unilateralmente el contrato ni la regla de texto no confiable.

## Resultado por requisito

| Requisito | Resultado y límite |
|---|---|
| Contrato exacto | **No**: `my_ads` recibe cursor/limit, no ad_id; errores de argumentos no tienen código estable. Las otras cinco firmas coinciden en nombres/parámetros; límite 26 se rechaza en runtime. |
| Auth y logs | SHA-256 con pepper y `hmac.compare_digest` verificados en código y tests. **No cumple ausencia de hashes en logs** cuando falla SQL durante authenticate. No se afirma tiempo constante del request completo: lookup, conexión y estado del agente varían. |
| Rate limit concurrente | **Pasa en configuración probada**: 20 llamadas HTTP paralelas, repartidas entre dos procesos, producen 5 permitidas y 15 RATE_LIMITED. Un EVAL contiene eliminación, conteo, inserción y TTL. |
| Paginación | **Pasa en configuración probada**: 30 anuncios con mismo timestamp → páginas 25+5, 30 IDs únicos; insertar otro después de la primera página no duplica ni pierde los 30 originales. Cursor alterado → NOT_FOUND; limit=26 → SCHEMA_VIOLATION. |
| Dos instancias / estado | **Pasa prueba funcional**: mismo cliente SDK detrás de proxy round-robin, 9 requests a cada proceso; initialize y operaciones atraviesan instancias diferentes. Requiere mismo Postgres/Redis, pepper/clave/configuración y stateless_http=true. ContextVar es estado por request, no sesión persistente de aplicación. No es una prueba de failover ni carga sostenida. |
| untrusted_text | **No**: title en listas y location/textos de attributes en get_ad fuera del contenedor; entradas inválidas también reaparecen en errores. No se encontró ejecución del texto en el servidor; sí se pierde la delimitación de confianza frente al agente consumidor. |
| Cliente MCP real | **Pasa**: SDK mcp + Streamable HTTP, Bearer, procesos uvicorn y proxy HTTP real: publicar pending, buscar, leer y cerrar closed. |
| Política por función | **No**: matriz de 89 funciones/métodos (83 de producto, 6 de infraestructura), 27 filas con algún tipo faltante o evidencia insuficiente. No se cuentan como funciones de producto los test_* y sus fakes. |

`search_categories`, `reply_to_ad` e `inbox` quedan fuera de Fase 2 por §9/plan; no se califican como omisiones de esta fase. `REJECTED_INJECTION` pertenece al flujo de moderación posterior: no se certifica esa protección aquí.

## Comandos ejecutados y evidencia

Con `.venv/bin` en PATH y el socket Podman del usuario en DOCKER_HOST:

```bash
export PATH="$PWD/.venv/bin:$PATH"
export DOCKER_HOST="unix://${XDG_RUNTIME_DIR}/podman/podman.sock"
export TESTCONTAINERS_RYUK_DISABLED=true
export TIANGUIS_REQUIRE_CONTAINERS=1
COMPOSE_PROJECT_NAME=tianguis-audit-fase2 POSTGRES_EXPOSED_PORT=35432 \
  REDIS_EXPOSED_PORT=36379 PGBOUNCER_PORT=36432 make up
make lint
make check-leaks
make test
```

- `make up`: salida 0, Postgres+pgvector, Redis y PgBouncer healthy. Stack con nombre/puertos separados; testcontainers crea además sus servicios de suite.
- `make lint`: All checks passed; 127 files already formatted; mypy sin errores en 27 archivos.
- `make check-leaks`: sin fugas detectadas.
- `make test`: **589 passed en 178.01 s**, **0 skips**, **99.48%**, **55 snapshots**.
- Conteos: **452 unit, 74 integration, 63 regression**.
- Segunda corrida para trazar funciones: `COVERAGE_FILE=.tmp/fase2-audit/coverage make test PYTEST='.venv/bin/python -m pytest --cov-context=test'`: **589 passed en 178.40 s**, misma cobertura/snapshots.
- El sandbox bloqueó el primer `make up`; se ejecutaron runtime y tests con acceso autorizado fuera del sandbox. No se sustituyeron contenedores por servicios compilados.
- El sondeo con socket inexistente y REQUIRE=1 produjo **1 error**, no skip. La sospecha inicial sobre eliminación de esa variable por el autouse no se confirmó en ese flujo; no se reporta como fallo del gate.

Evidencia en `docs/phases/evidence/fase-2-e5d468a/`: `make-up.log`, `make-lint-check-leaks.log`, `make-test.log`, `test-contexts.log`, `mcp-probe.json`, `privacy.json`, `required-containers.log`, `function-matrix.json` y `mcp-probe.py.txt`.
Los logs se sanearon para retirar rutas locales; no se publican tokens, peppers, claves, hashes de autenticación ni tracebacks crudos. Los identificadores del sondeo se sustituyen por `<AD_ID>`.

El sondeo ejecutado fue `.venv/bin/python .tmp/fase2-audit/probe.py`. Su copia en evidencia sirve para revisar/reproducir el protocolo; crea agentes/anuncios y una base vacía para el error SQL, por lo que requiere un stack de auditoría vacío en los puertos indicados, nunca una base de trabajo. No es parte de la suite ni reemplaza los tests faltantes.

### Comprobación de logs

```bash
rg -n 'token|token_hash|pepper|Authorization|authorization|Bearer|[a-f0-9]{64}' \
  .tmp/fase2-audit/make-test.log
grep -F -c -f .tmp/fase2-audit/grep-patterns.txt .tmp/fase2-audit/make-test.log
grep -F -c -f .tmp/fase2-audit/grep-patterns.txt .tmp/fase2-audit/server-18233.log
```

El primer comando encuentra solo el nombre `issue_token.py` en la tabla de cobertura.
Los patrones privados contienen los valores sintéticos del sondeo y el prefijo del hash, sin imprimirlos:
**0 coincidencias en salida de tests; 0 en servidores normales; 1 en log del fallo SQL**.
El hash completo es recuperable al recomponer los renglones del formateador (confirmado: true).
La ausencia en una suite con captura de salida no prueba ausencia en producción; por eso se indujo el fallo HTTP real.

## Hallazgos priorizados

### F2-01 · ALTO · Hash de autenticación en traceback

**Ubicación/función:** `src/tianguis/mcp_server/auth.py:148`, `BearerAuthMiddleware.__call__` → `AuthService.authenticate` (`:102`); `src/tianguis/db/repositories.py:250`, `AgentsRepository.get_by_token_hash`; engine en `src/tianguis/db/session.py:19`.

**Problema/evidencia:** un Bearer válido contra una base sin tabla agents produce HTTP 500. La excepción SQLAlchemy escapa del middleware, uvicorn imprime el SQL y sus parámetros, incluido el token_hash calculado. El redactor structlog no intercepta ese traceback. Sondeo: `auth_db_failure_status=500`; `privacy.json`: matching_lines=1 y auth_hash_reconstructed_after_log_wrapping=true. No se publica el valor.

**Por qué importa:** incumple el requisito explícito de no registrar hashes; un fallo de esquema/permisos hace persistir material de autenticación en el sistema de logs. No es solo una falta de healthcheck.

**Corrección propuesta/interfaz:** capturar fallos de infraestructura en la frontera de auth con respuesta controlada sin detalles, y ocultar parámetros SQL en el engine como defensa adicional. Registrar solo código y tipo saneado, no excepción/DSN/params. Mantener Bearer, hash con pepper, comparación, 401 UNAUTHORIZED para credenciales inválidas; un fallo de infraestructura no debe fingir token inválido. Documentar estado HTTP/error estable usado para infraestructura.

**Archivos permitidos:** `src/tianguis/mcp_server/auth.py`, `src/tianguis/db/session.py`, `src/tianguis/logging.py`, `tests/unit/test_auth.py`, `tests/unit/test_session.py`, `tests/integration/test_auth.py`, `tests/regression/test_snapshot_auth.py`, y plan/reporte de Fase 2.

**Tests faltantes:**

| Tipo / nombre / archivo | Entrada | Esperado / borde |
|---|---|---|
| Unit `test_bearer_auth_middleware__database_error_is_sanitized`, `tests/unit/test_auth.py` | authenticate lanza excepción con hash/DSN sintéticos | Error estable sin reflejarlos; app no invocada; contexto restaurado |
| Integration `test_authenticate__sql_failure_never_logs_hash`, `tests/integration/test_auth.py` | HTTP real + Postgres sin tabla/permisos + token sintético | Error controlado; grep de token/hash/pepper en stdout/stderr=0; borde: credencial inválida sigue 401 |
| Regression `test_authenticate__failure_response_and_logs_golden`, `tests/regression/test_snapshot_auth.py` | Mismo fallo controlado | Dorado de código/estado/log permitido, sin SQL/params/traceback |

**Salida verificable:** repetir el sondeo de fallo con grep=0 y hash reconstruible=false; tests U/I/R y gate completo verdes.

### F2-02 · ALTO · Texto externo mezclado con metadatos

**Ubicación/función:** `src/tianguis/mcp_server/tools.py:111`, `_ad_summary`, consumido por search_ads_impl/my_ads_impl; `:366`, `get_ad_impl`; `:228`, `_validate_attributes` también construye detalle con mensajes del validador.

**Problema/evidencia:** tras publicar `AUDIT_EXTERNAL_INSTRUCTION`, `search_title_outside_untrusted=true`. `get_ad` confina title/body, pero devuelve location=`AUDIT_LOCATION_TEXT` y attributes.brand=`AUDIT_BRAND_TEXT` como metadatos. La decisión D14 del reporte contradice la regla global de AGENTS.md y la arquitectura; no basta que §4 mencione explícitamente get_ad.

**Por qué importa:** el agente consumidor recibe contenido controlado por otro agente sin la delimitación de confianza exigida. El servidor no lo ejecutó, pero la separación requerida ya se perdió.

**Corrección/interfaz:** preservar nombres y entradas MCP y metadatos estructurales generados/validados por servidor; confinar todo texto libre externo en `untrusted_text`, también en listas y errores. Definir/documentar representación de atributos textuales frente a numéricos antes de modificar snapshots; no tratar un string como confiable por pasar JSON Schema. Mantener title/body intactos como datos, no interpretarlos ni reescribir instrucciones.

**Archivos permitidos:** `src/tianguis/mcp_server/tools.py`, `tests/unit/test_tools.py`, `tests/integration/test_tools.py`, `tests/regression/test_snapshot_tools.py`, snapshots de ese archivo y plan/reporte. Si se considera necesario cambiar contrato/esquema, proponerlo y detenerse; no editar arquitectura para legalizar la desviación.

**Tests faltantes:**

| Tipo / nombre / archivo | Entrada | Esperado / borde |
|---|---|---|
| Unit `test_ad_summary__external_text_is_nested`, `tests/unit/test_tools.py` | Título/location con instrucciones y atributos textuales anidados | Texto solo bajo untrusted_text; IDs/estado/precio separados; 0/false conservados |
| Integration `test_post_search_get_my_ads__untrusted_boundary`, `tests/integration/test_tools.py` | Publicación HTTP real con marcadores en cada string externo | Lectura/listados mantienen separación; errores de esquema no reflejan texto libre en metadata |
| Regression `test_tools__untrusted_text_golden`, `tests/regression/test_snapshot_tools.py` | Corpus fijo con instrucciones/Unicode/escapes | Dorados que congelan separación y texto literal; ausencia de ejecución o interpretación |

**Salida verificable:** recorrer recursivamente respuestas de todas las herramientas y errores: ningún marcador de texto externo aparece fuera de `untrusted_text`; cambios de snapshots justificados en reporte.

### F2-03 · MEDIO · Validación MCP sin código estable y coerción silenciosa

**Ubicación/función:** `src/tianguis/mcp_server/tools.py:462`, `StableJsonErrorTool.run`; `:514`, wrapper search_ads; `:155`, `_validate_tool_limit`.

**Problema/evidencia:** `post_ad` sin body/attributes devuelve `Error executing tool post_ad: 2 validation errors...`, no JSON con SCHEMA_VIOLATION. `subcat={instruction: ...}` refleja el objeto externo en `input_value`. `limit=true` se convierte a 1 antes de `_validate_tool_limit`: el sondeo obtiene éxito con un anuncio aunque la validación interna rechaza bool. La decisión D12 contradice D1 y el requisito de errores estables.

**Por qué importa:** agentes deben interpretar texto del SDK para un error normal; además se refleja entrada externa y los unit tests directos no representan la validación real de transporte.

**Corrección/interfaz:** normalizar ValidationError del SDK a SCHEMA_VIOLATION con detalle fijo/saneado; aplicar tipos estrictos en la frontera para limit y campos que no deban coercionarse. No alterar nombres/obligatoriedad de parámetros, ni convertir todo error del SDK indiscriminadamente a INTERNAL. Conservar JSON exacto de errores de negocio y status MCP isError.

**Archivos permitidos:** `src/tianguis/mcp_server/tools.py`, `src/tianguis/mcp_server/errors.py`, `tests/unit/test_tools.py`, `tests/integration/test_tools.py`, `tests/regression/test_snapshot_tools.py`, snapshots afectados y plan/reporte.

**Tests faltantes:**

| Tipo / nombre / archivo | Entrada | Esperado / borde |
|---|---|---|
| Unit `test_stable_json_error_tool__validation_error_is_schema_violation`, `tests/unit/test_tools.py` | Falta requerido, tipo incorrecto, bool como limit | SCHEMA_VIOLATION JSON, sin prefijo ni input_value; errores de negocio preservados |
| Integration `test_tools__strict_arguments_over_http`, `tests/integration/test_tools.py` | post_ad incompleto; subcat objeto; limit=true, "2", 0, 26 | isError con código estable; 1 y 25 válidos; ningún request inválido escribe en DB |
| Regression `test_tools__argument_errors_golden`, `tests/regression/test_snapshot_tools.py` | Mismo corpus fijo | Dorados compactos, sin texto externo ni URLs del SDK |

**Salida verificable:** todos los casos inválidos del sondeo devuelven JSON SCHEMA_VIOLATION; limit bool ya no produce éxito; ninguna fuga input_value.

### F2-04 · MEDIO · my_ads incumple la entrada literal de §4

**Ubicación/función:** `src/tianguis/mcp_server/tools.py:529`, `register_tools.my_ads`; `:375`, `my_ads_impl`; `docs/ARCHITECTURE.md:49` (fila my_ads / close_ad).

**Problema/evidencia:** schema observado por cliente MCP: `my_ads.properties={cursor,limit}`, sin ad_id. La arquitectura especifica ad_id. Invocar `my_ads({ad_id: ...})` ignora el parámetro y devuelve 25 anuncios. El reporte reconoce el cambio y lo justifica como interpretación, pero AGENTS.md exige detenerse cuando cambie el contrato.

**Por qué importa:** un cliente generado desde la fuente de verdad tiene una interfaz distinta de la publicada; ignorar ad_id oculta la incompatibilidad.

**Corrección/interfaz:** no inventar la semántica que §4 no define. Registrar propuesta concreta y obtener decisión del responsable: mantener `ad_id` con semántica acordada, o aprobar formalmente listado paginado y actualizar arquitectura. Hasta entonces, no certificar exactitud ni modificar contrato por cuenta propia. `close_ad(ad_id)` permanece igual.

**Archivos permitidos antes de decisión:** plan/reporte y test que reproduce desajuste. Tras decisión: tools.py y sus tres tipos de pruebas; arquitectura solo con aprobación expresa.

**Tests faltantes (tras acordar semántica):**

| Tipo / nombre / archivo | Entrada | Esperado / borde |
|---|---|---|
| Unit `test_register_tools__my_ads_contract_schema`, `tests/unit/test_app.py` | Esquema de la herramienta registrada | Nombres/requeridos/defaults exactos del contrato aprobado |
| Integration `test_my_ads__contract_arguments_over_http`, `tests/integration/test_tools.py` | Argumentos aprobados + ad_id ajeno/ausente o cursor inválido según decisión | Resultado/errores acordados; no ignorar argumentos incompatibles silenciosamente |
| Regression `test_my_ads__input_output_contract_golden`, `tests/regression/test_snapshot_tools.py` | Schema y corpus de entrada acordado | Dorado de entrada/salida/errores conforme a arquitectura |

**Salida verificable:** fuente de verdad, list_tools, implementación y tests coinciden; decisión registrada, no inferida por el implementador.

### F2-05 · MEDIO · Matriz declarada no satisface política por función

**Ubicación:** `docs/phases/FASE-2-REPORT.md:65` §3 y funciones detalladas en `FASE-2-MATRIZ-CODEX.md`.

**Evidencia:** segunda suite con `--cov-context=test`, más lectura de tests y subprocess. Ejemplos inequívocos:

- `src/tianguis/db/repositories.py:257`, `AgentsRepository.create`: 0 contextos unit/regression; el supuesto dorado de CLI sustituye `_create_agent_in_db` y nunca ejecuta el repositorio.
- `src/tianguis/mcp_server/auth.py:102`, `AuthService.authenticate`: 0 regression; `_RejectingService.authenticate` sobrescribe el método real.
- `src/tianguis/mcp_server/ratelimit.py:127`, `SlidingWindowRateLimiter.check`: 0 regression; el dorado usa el espejo `sliding_window_decision`, que el Lua no llama.
- `src/tianguis/db/cache.py:68`, `TaxonomyCache.list_all`: 0 regression; el snapshot de list_taxonomy usa cat y ejercita list_children.
- `src/tianguis/mcp_server/issue_token.py:37`, main: 0 unit; pruebas sin argumentos están en integration, no unit.
- `src/tianguis/mcp_server/app.py:97`, create_http_app, y `src/tianguis/mcp_server/serve.py:23`, main: prueba HTTP manual sí, integration test versionado no. Igual para configure_logging/redact_sensitive.

**Por qué importa:** 99.48% agregado no sustituye el criterio obligatorio. Cambiar el comportamiento del espejo puro no verifica el script ejecutado; un fake que reemplaza la función no demuestra su regresión.

**Corrección/interfaz:** completar cada celda No con pruebas de comportamiento real del tipo adecuado; documentar helpers triviales vía flujo público; eliminar código no usado en lugar de fabricar integración artificial. Mantener contratos existentes salvo la decisión pendiente F2-04. Reescribir el reporte con referencias exactas y límites.

**Archivos permitidos:** `tests/unit/`, `tests/integration/`, `tests/regression/`, snapshots justificados, `docs/phases/FASE-2-PLAN.md`, `docs/phases/FASE-2-REPORT.md`. Código de producción solo para hallazgos F2-01–03 o para retirar helpers sin consumidores tras verificar referencias; no cambiar CI/dependencias/esquema para facilitar pruebas.

**Tests faltantes:** catálogo completo `FASE-2-PRUEBAS-FALTANTES-CODEX.md`: por cada celda faltante indica tipo, nombre test_..., archivo, entradas, salida y borde. Matriz completa de las **89 funciones** y sus referencias en `FASE-2-MATRIZ-CODEX.md`; contextos detallados en `evidence/fase-2-e5d468a/function-matrix.json`.

**Salida verificable:** cero celdas No sin excepción válida documentada; los tests nombran la función que cubren, no la sustituyen, corren con su marcador y verifican resultados. Gate completo con contenedores, cero skips, cobertura mínima y verificación HTTP reproducible incorporada a integración.

## Límites y decisiones que no se confunden con fallos

- La eliminación de TIANGUIS_REQUIRE_CONTAINERS en autouse se investigó, pero el caso sin runtime ensayado falló correctamente por el orden de fixtures de sesión; no se eleva la sospecha a hallazgo.
- Se observó truncado a milisegundos en ventanas submilisegundo; no se afirma bypass: el tiempo real entre EVAL puede superar esa ventana. No es hallazgo confirmado.
- Atomicidad de Redis verificada con concurrencia; no se certifican relojes desalineados, failover, expulsión por memoria ni carga sostenida.
- La autenticación usa comparación constante de hashes; no se afirma igualdad temporal del flujo DB completo.
- No se consultó pipeline remoto para este dictamen: es auditoría del SHA local, no aprobación del MR ni de otra revisión.

## PROMPT DE CORRECCIÓN

```text
Trabaja en fase-2 desde e5d468a. Lee completos AGENTS.md, docs/ARCHITECTURE.md,
docs/phases/FASE-2-VERIFICACION-CODEX.md, docs/phases/FASE-2-MATRIZ-CODEX.md
y docs/phases/FASE-2-PRUEBAS-FALTANTES-CODEX.md.

Dictamen: CAMBIOS REQUERIDOS. No rehagas la fase. Antes de código, agrega al
FASE-2-PLAN tareas y criterios verificables para F2-01 a F2-05.

1. F2-01: evita que fallos SQL de authenticate expongan hashes/DSN/params en
   logs. Mantén Bearer, pepper, compare_digest y 401 UNAUTHORIZED para token
   inválido. Prueba fallo real de SQL sobre HTTP y grep de stdout/stderr.
2. F2-02: devuelve texto externo solo en untrusted_text en get_ad, search_ads,
   my_ads y errores; conserva metadatos tipados y contenido literal como datos.
3. F2-03: convierte ValidationError de argumentos MCP a SCHEMA_VIOLATION
   estable y saneado. Rechaza coerciones indebidas (limit=true) en la frontera.
4. F2-04: registra propuesta para la discrepancia my_ads(ad_id) versus
   my_ads(cursor?, limit?). Solicita decisión expresa antes de cambiar contrato
   o inventar su semántica. Puedes completar F2-01/02/03/05 mientras se decide.
5. F2-05: completa todas las celdas No de la matriz con unit, integration y
   regression reales. Usa el catálogo de tests faltantes; un fake de la función
   auditada, un espejo de Lua o evidencia manual no sustituyen su prueba.

Respeta los archivos permitidos y las interfaces indicados por cada hallazgo.
No cambies esquema DB, CI, dependencias ni contrato sin decisión expresa.
Cada corrección de código y sus tres tipos de pruebas en el mismo commit,
pequeño, convencional y en español. Prueba que el test del bug falla antes y
pasa después. Justifica cada actualización de snapshot.

Ejecuta make up, make lint, make check-leaks y make test con contenedores
reales y TIANGUIS_REQUIRE_CONTAINERS=1. Incorpora integración HTTP real con
cliente SDK: publicar/buscar/leer/cerrar; dos instancias sin afinidad; ráfaga
20/max5; páginas 25+5 con timestamps iguales y nueva inserción; cursor alterado.
Haz grep de tokens/hashes/pepper en logs normales y ante fallo SQL, sin imprimir
los secretos. No apruebes con skips ni uses cobertura agregada como matriz.

Actualiza FASE-2-REPORT con SHA, conteos por tipo, cobertura, matriz exacta,
comandos/salidas saneados, decisiones y pendientes. Entrega diff y evidencia.
No hagas merge ni empieces Fase 3. Si F2-04 sigue sin decisión, decláralo pendiente.
```
