# FASE 2 — Reporte de implementación y revisión

Rama: `fase-2`. Revisión: 2026-10-29. Base original: `4322929`; corrección R2-01 sobre `bb8c900`.
Fuente de verdad: `docs/ARCHITECTURE.md` §4 y `AGENTS.md` §7.
Plan previo: `docs/phases/FASE-2-PLAN.md`, `d91a92e`; plan de R2-01: `33a7560`.

**Estado actual: APROBADO localmente; F2-A01 cerrado y gate limpio de `ded22e2` (§9).**
R2-01 quedó cerrado sobre `37fdccc`. Este reporte sustituye las afirmaciones
contradictorias de la entrega anterior; la auditoría original de `e5d468a`
se conserva en `docs/phases/FASE-2-VERIFICACION-CODEX.md` como evidencia histórica.
No acredita CI remoto, publicación ni integración a `main`.

## 1. Correcciones revisadas

| ID / prioridad | Resultado y evidencia |
|---|---|
| F2-01 / ALTO | La corrección ya existía en `c028065`: auth fallida por SQL devuelve 503 `INTERNAL`, sin parámetros ni traceback; `build_engine` oculta parámetros. Investigación independiente sin bypass confirmado y nueva ejecución focal: **43 passed, 9 snapshots**. No se rehízo el código correcto. |
| F2-02 / ALTO | Completada separación de texto: solo claves declaradas por la taxonomía con valores numéricos/bool se promueven a metadatos. Claves arbitrarias, listas, objetos, texto y nulos quedan en `untrusted_text`. Se preservan vacíos anidados sin interpretar contenido. Los errores solo nombran claves declaradas y saneadas. Reproducciones U/I/R en `test_untrusted_boundary.py`. |
| F2-03 / MEDIO | El wrapper valida los argumentos originales estrictamente: rechaza claves extra, coerciones y objetos serializados como texto; conserva `"null"` literal. Argumentos inválidos producen `SCHEMA_VIOLATION`, sin eco de entrada. Mantiene contexto, funciones sync/async y conversión de resultados del SDK. Validación adicional de moneda completa y precio finito/representable. Reproducciones U/I/R en `test_mcp_argument_boundary.py`. |
| F2-04 / MEDIO | **APROBADO por el usuario** el listado paginado el 2026-10-29. §4 ahora establece `my_ads(cursor?, limit≤25)`; solo propios, todos los estados, límite entero 1..25 y default 25. `close_ad(ad_id)` se conserva. Pruebas U/I/R en `test_my_ads_contract.py`. |
| F2-05 / MEDIO | Matriz revisada función por función; pruebas nuevas ejecutan realmente `app.main`, decodificación del cursor, ocultación de parámetros SQL y miembros Redis bajo reloj idéntico. El gate detectó dos errores de setup por `redis_container` no importado en regresiones: se corrige la importación, sin usar el fallback de servicios externos. |

La primera ejecución completa de esta revisión produjo **671 passed y 2 errors**:
ambos `fixture 'redis_container' not found` en
`tests/regression/test_snapshot_ratelimit.py`. Este fallo estaba oculto cuando
`redis_address` tomaba servicios externos; no se considera un gate aprobado.

## 2. Contrato y decisiones vigentes

La fase implementa seis herramientas núcleo: `list_taxonomy`, `post_ad`,
`search_ads`, `get_ad`, `my_ads` y `close_ad`. Las herramientas de mensajería
reservadas por la arquitectura corresponden a fases posteriores.

- Tokens Bearer: hash con pepper y comparación mediante `compare_digest`;
  ninguna credencial se devuelve en errores. Auth inválida: 401 `UNAUTHORIZED`;
  fallo de infraestructura durante auth: 503 `INTERNAL` con detalle fijo.
- Argumentos inválidos: `SCHEMA_VIOLATION`. Excepciones inesperadas:
  `INTERNAL`. Se retira la justificación anterior de permitir texto Pydantic.
- Cursores HMAC y orden keyset con desempate por UUID; alterados se rechazan
  con `NOT_FOUND`. El máximo de página es 25.
- Rate limit compartido en Redis mediante un solo script Lua atómico.
  Dos instancias comparten Postgres, Redis, pepper y clave de cursor;
  no requieren afinidad de sesión HTTP.
- El título y la ubicación de listas también quedan en `untrusted_text`.
  Ninguna salida de un agente se ejecuta ni se vuelve a parsear como instrucción.
- La compactación D6 se aplica al sobre del servidor; no elimina valores del
  JSON literal del agente. Un atributo válido `stack: []` debe sobrevivir.
- Si desaparece el esquema de una categoría, `get_ad` sigue leyendo y confina
  todos sus atributos bajo `untrusted_text`; no inventa claves confiables.
- Se conserva la subclase de `Tool` y el registro privado del SDK existente.
  Su compatibilidad queda probada; un cambio de SDK exige repetir esos tests.
  No se añaden dependencias ni cambios de CI o esquema de datos.

## 3. Política función × unit/integration/regression

La matriz completa está en `docs/phases/FASE-2-MATRIZ-CODEX.md`; el catálogo
actualizado, en `docs/phases/FASE-2-PRUEBAS-FALTANTES-CODEX.md`.
Tras R2-01 incluye 94 filas: 92 funciones activas y 2 métodos eliminados anteriormente
(D19), identificados como retirados, sin fabricar pruebas para código muerto.

Funciones de producción modificadas en esta revisión:

| Función en `src/tianguis/mcp_server/tools.py` | Unit | Integration | Regression |
|---|---|---|---|
| `_split_attributes` | `tests/unit/test_untrusted_boundary.py` | `tests/integration/test_untrusted_boundary.py` vía `get_ad` | `tests/regression/test_untrusted_boundary.py` |
| `_attr_error_key` | mismo corpus U, claves declaradas/arbitrarias | mismo flujo I, error sin eco | mismo corpus R |
| `_validate_attributes` | mismo corpus U | mismo flujo I vía `post_ad` | mismo corpus R |
| `get_ad_impl` | mismo corpus U, conservación literal | mismo flujo I y esquema ausente | mismo corpus R |
| `StableJsonErrorTool.run` | `tests/unit/test_mcp_argument_boundary.py` | `tests/integration/test_mcp_argument_boundary.py`, HTTP real | `tests/regression/test_mcp_argument_boundary.py` |
| `_validate_post_input` | mismo corpus U, moneda/precio | mismo flujo I, rechazo sin escritura | mismo corpus R |

Los wrappers registrados como herramientas MCP públicas requieren pruebas que
ejecuten sus cuerpos en los tres tipos. Las pruebas de `*_impl` no sustituyen
ese requisito: la excepción de §7 solo aplica a helpers privados triviales.
El cierre F2-A01 (§9) añade sus pruebas directas mediante `Tool.run`, sin
regenerar snapshots existentes; los dorados nuevos usan valores esperados explícitos.

## 4. Comprobaciones de comportamiento

La suite versionada ejecuta el SDK oficial como cliente MCP Streamable HTTP,
con Bearer y Postgres/Redis de testcontainers:

- Publicar → buscar → leer → cerrar, con respuestas del contrato y separación
  de texto no confiable. `tests/integration/test_app.py`.
- Dos servidores con solicitudes alternadas, sin afinidad: ambos atienden el
  mismo flujo; ráfaga de 20 peticiones con límite 5 da 5 éxitos y 15 rechazos.
- 30 anuncios con timestamp idéntico: páginas 25+5, sin IDs duplicados;
  una inserción entre páginas no desplaza los resultados pendientes.
  Cursor alterado rechazado. `test_app.py` y `test_my_ads_contract.py`.
- `my_ads` no devuelve anuncios ajenos y cubre los cuatro estados.
- Fallo SQL durante autenticación real: error fijo; capturas de stdout/stderr
  verifican ausencia del token, hash completo/prefijo, pepper y DSN.
  `tests/integration/test_auth.py` y `test_app.py`.
- `app.main` y `serve.main` arrancan en subprocess y reciben solicitudes SDK;
  no se atribuye cobertura de entrada al mero uso de su fábrica.
- Lua real conserva cinco miembros distintos incluso con reloj idéntico.
  `tests/regression/test_phase2_policy_completion.py`.

## 5. Gate anterior y evidencia (c20e2b9)

Código probado: **`c20e2b9`**, clon limpio, Python 3.12.15. Se reutilizaron
las dependencias instaladas mediante PATH; `PYTHONPATH` apuntó al `src/` y
raíz del clon. Se confirmó que el módulo importado era
`src/tianguis/mcp_server/tools.py` del clon. No fue una reinstalación de dependencias.

| Comando | Resultado |
|---|---|
| `make up` | exit 0, Podman Compose; Postgres, Redis y PgBouncer saludables. |
| `make lint` | Ruff limpio; 151 archivos formateados; mypy limpio, 27 archivos. |
| `make check-leaks` | `check-leaks: sin fugas detectadas`. |
| `TIANGUIS_REQUIRE_CONTAINERS=1 make test` | **687 passed, 0 skips**, 99 warnings, 197.67 s; **74 snapshots passed**. |
| Conteos por marcador | **496 unit · 95 integration · 96 regression**. |
| Cobertura | **99.17%** global; domain 100%, módulos MCP ≥95%. |
| `git diff --check` | Sin errores. |

Comandos de reproducción con entorno Python activado y socket Podman disponible:

```bash
COMPOSE_PROJECT_NAME=tianguis-audit-fase2 POSTGRES_EXPOSED_PORT=35432 REDIS_EXPOSED_PORT=36379 PGBOUNCER_PORT=36432 make up
make lint
make check-leaks
DOCKER_HOST="unix://${XDG_RUNTIME_DIR}/podman/podman.sock" TESTCONTAINERS_RYUK_DISABLED=true TIANGUIS_REQUIRE_CONTAINERS=1 make test
```

Evidencia saneada: `docs/phases/evidence/fase-2-c20e2b9/`.
El grep de la salida completa (`token|token_hash|pepper|Authorization|Bearer`)
solo encuentra tres nombres de archivo `issue_token.py`, ningún valor de
credenciales. Las pruebas SQL verifican también las capturas reales del
servidor, no solo el log agregado de pytest. Los 99 warnings son deprecaciones
del alias `streamablehttp_client` del SDK; no hay tests omitidos.

La matriz de aquel gate contenía 467 referencias a tests existentes, comprobadas por
AST; no quedan celdas faltantes entre las funciones activas. El gate local no
certifica un pipeline remoto ni autoriza por sí solo el merge.

## 6. Commits de corrección

| Commit | Contenido |
|---|---|
| `d91a92e` | Plan previo y delegaciones. |
| `e545a56` | F2-02: datos literales y claves externas, con U/I/R. |
| `ce5fe96` | F2-04: contrato aprobado y U/I/R. |
| `adfb091` | F2-05: entradas reales, regresiones y fixture Redis. |
| `c20e2b9` | F2-03: argumentos originales, moneda/precio y U/I/R. |

El código y las pruebas del gate anterior corresponden a `c20e2b9`; su cierre
`bb8c900` solo modificó documentación y evidencia. R2-01 se verifica aparte en §8. No se atribuyen estas
correcciones nuevas a los commits históricos de la primera entrega.

## 7. Alcance de archivos y revisión

- Producción: `src/tianguis/mcp_server/tools.py`.
- Contrato y documentación: `docs/ARCHITECTURE.md`, plan, reporte, matriz y
  catálogo en `docs/phases/`.
- Pruebas: nuevas familias `test_untrusted_boundary.py`,
  `test_mcp_argument_boundary.py`, `test_my_ads_contract.py` en los tres tipos;
  `test_phase2_policy_completion.py` en integration/regression; ajustes de
  fakes en `tests/unit/test_tools.py` y `tests/regression/test_snapshot_tools.py`,
  e importación del fixture en `tests/regression/test_snapshot_ratelimit.py`.

Hubo subagentes separados para F2-01..F2-05 y una revisión independiente final
de los límites de auth, texto y argumentos. El responsable revisó los diffs y
centraliza el gate completo. La revisión final identificó la moneda con salto
final y precios no finitos; se añadieron al alcance con pruebas antes de cerrar.

## PROMPT DE CORRECCIÓN

No quedan correcciones bloqueantes identificadas. Para una verificación posterior:

```text
En fase-2, lee AGENTS.md, docs/ARCHITECTURE.md §4 y
 docs/phases/FASE-2-REPORT.md. Conserva el contrato my_ads paginado aprobado.
Repite make up, make lint, make check-leaks y make test con
TIANGUIS_REQUIRE_CONTAINERS=1. Contrasta cada función de la matriz con sus
pruebas unit/integration/regression. Si falla, reproduce el bug, corrige
solo los archivos afectados y añade los tres tipos de prueba antes del gate.
No cambies el contrato ni el esquema de datos sin decisión expresa.
Registra comandos, salidas saneadas y SHA probado. No integres a main ni
inicies Fase 3 como parte de esta tarea.
```


## 8. Corrección R2-01 — NUL en texto y JSON

El dictamen de `bb8c900` encontró R2-01; el APROBADO anterior no cubría ese
borde. Plan previo registrado en `33a7560`. Solo se modifica `tools.py` y
los tres archivos `test_mcp_argument_boundary.py` autorizados.

Se añade `_validate_no_nul`, recorrido de JSON sin mutaciones que verifica
cadenas, claves y valores de objetos/listas. `_validate_post_input` lo aplica
a título/cuerpo/ubicación; `_validate_attributes` a los atributos;
`search_ads_impl` a filtros antes de `search_visible`. NUL devuelve
`SCHEMA_VIOLATION`, detalle fijo `text must not contain NUL`. Se preservan
Unicode, tab/newline, nulos JSON, vacíos, cero/false y la secuencia literal
`\u0000`; no se interpreta ni limpia el contenido. El wrapper, contrato,
esquema, dependencias y CI no cambian.

| Función tocada | Unit | Integration | Regression |
|---|---|---|---|
| `_validate_no_nul` | `test_validate_attributes__rejects_nested_nul` + controles válidos | `test_post_ad_search_ads__nul_inputs_over_http` | `test_post_ad_search_ads__nul_errors_golden` |
| `_validate_post_input` | `test_validate_post_input__rejects_nul_without_echo` | mismo flujo HTTP | mismo dorado |
| `_validate_attributes` | `test_validate_attributes__rejects_nested_nul` | mismo flujo HTTP | mismo dorado |
| `search_ads_impl` | `test_search_ads_impl__rejects_nul_filters_before_repository` | mismo flujo HTTP + fallo SQL real | mismo dorado + `test_search_ads_impl__database_failure_remains_internal_golden` |

Todas las referencias anteriores pertenecen a `test_mcp_argument_boundary.py`
en `tests/unit/`, `tests/integration/` y `tests/regression/` respectivamente.
Se verifica rechazo sin invocar create/search_visible y conteo persistido
intacto; el control válido publica, lee y busca; una consulta SQL real a una
relación ausente se mantiene como INTERNAL. No se regeneran snapshots.

Evidencia rojo→verde: sondeo original **1 failed → 1 passed**;
corpus U/R **16 failed, 28 passed → 44 passed**; integración **3 passed**.
Código de corrección: `37fdccc` (18 líneas de producción, cuatro funciones
nuevas/modificadas, U/I/R en el mismo commit). Primer gate completo:
**708 passed, 0 skips, 116 warnings, 189.52 s, 99.18% de cobertura**, 74 snapshots.
Conteos: **514 unit / 96 integration / 98 regression**.
Repetición completa en clon limpio de **`37fdccc`**:

| Comando | Resultado |
|---|---|
| `make up` | exit 0; Postgres/Redis/PgBouncer saludables, proyecto y puertos aislados |
| `make lint` | Ruff y formato verdes (155 archivos); mypy, 27 archivos sin errores |
| `make check-leaks` | sin fugas detectadas |
| `TIANGUIS_REQUIRE_CONTAINERS=1 make test` | **708 passed, 0 skips, 116 warnings in 201.84s**, 74 snapshots |
| Cobertura | **99.18%**, domain 100%, módulos MCP ≥95% |
| Grep de logs | Tres nombres de archivo `issue_token.py`; ningún valor de token/hash |

**Dictamen: APROBADO localmente.** Los warnings son deprecaciones del alias
SDK. El validador nuevo tiene U/I/R por los flujos indicados; matriz vigente:
94 filas (92 activas, dos retiradas), 479 referencias comprobadas por AST.
La evidencia está en `docs/phases/evidence/fase-2-r2-01-37fdccc/`, con comandos,
resultados y detalles de reutilización de dependencias. Las pruebas usan
contenedores reales y no tienen skips; se verificó el origen del código del
clon. La documentación posterior no modifica el código probado.

No quedan cambios pendientes identificados para R2-01. La reverificación de
`bb8c900` permanece como registro histórico del fallo. No se hizo merge,
publicación ni Fase 3; CI remoto queda fuera de esta verificación local.

## 9. Cierre F2-A01 — wrappers públicos (2026-11-04)

La auditoría de `0eed73c` encontró ocho celdas U/R faltantes entre cinco
wrappers públicos, aunque el gate original pasara. Se añaden **28 unit y
5 regression** en `tests/unit/test_tool_wrappers.py` y
`tests/regression/test_tool_wrappers.py`. Todos construyen el registro real
con `register_tools`, invocan `Tool.run` y ejecutan la implementación real;
solo se sustituyen dependencias de I/O por fakes. No cambia producción.

| Wrapper | Unit nuevo | Integration conservada | Regression nuevo |
|---|---|---|---|
| `list_taxonomy` | cat explícito/default, filtrado y errores | `test_tools.py::test_list_taxonomy__full_children_and_unknown` | lista completa/filtrada y NOT_FOUND exactos |
| `post_ad` | todos los argumentos, defaults, cero y validación sin escritura | `test_app.py::test_create_http_app__real_entrypoint` | JSON y campos persistidos, opcionales/defaults |
| `get_ad` | selección del ID entre dos anuncios, separación de texto y NOT_FOUND | mismo flujo HTTP | JSON completo del ID pedido y error sin eco |
| `my_ads` | cursor/límite/defaults en SQL y página, argumentos inválidos | `test_tools.py::test_my_ads__lists_only_own_ads_with_cursor` | página, cursor, consulta, vacío y error de firma |
| `close_ad` | ID seleccionado, propietario, estados e idempotencia | `test_tools.py::test_close_ad__other_agent_forbidden` | JSON, anuncio correcto, una sola escritura y error |

Pruebas focales: **33 passed**. Mutaciones en un clon temporal alteran cat,
location de post_ad, ID de get_ad/close_ad y cursor/límite de my_ads. Las
**12 ejecuciones** (seis mutaciones × unit/regression) fallan como se exige;
la versión original pasa. Todas las mutaciones se restauraron.

Gate repetido sobre **`ded22e29ba9db4fbb474948b8f22cf4cc9dafc77`**, en clon
limpio y venv nuevo: `make up`, `make check-leaks`, `make lint` y `make test`
exit 0. Contenedores obligatorios reales, sin fallback; **748 passed, 0 skips,
75 snapshots, 116 warnings, 202.16s**, cobertura **99.18%** (domain 100%;
mcp_server 98.56%). Conteos: **546 unit / 98 integration / 104 regression**.

Inventario del rango completo: 94 funciones activas, **282 celdas U/I/R
verificadas sin faltantes**. Los cinco wrappers muestran ejecución del cuerpo
en cada marcador. No se actualizó ningún snapshot existente; los cinco dorados
nuevos fijan sus salidas con assertions explícitas. Las justificaciones de los
cambios históricos siguen trazadas en el informe de verificación.

Sondeo adicional del SDK oficial: una sola sesión alterna **48 solicitudes
entre dos servidores (24/24)**, sin ID de sesión. Publicar/buscar/leer/listar/
cerrar, NUL, errores sin eco y logs sin credenciales pasan. Paginación **25+5**
con 30 IDs únicos, timestamp igual e inserción intermedia; firma alterada
rechazada. Ráfaga concurrente sobre ambos: **5 admitidas / 15 RATE_LIMITED**.

**Dictamen: APROBADO localmente.** [Informe con comandos y resultados](FASE-2-A01-VERIFICACION.md),
[matriz por función](FASE-2-A01-VERIFICACION-MATRIZ.md) y
[evidencia saneada](evidence/fase-2-f2-a01-ded22e2/README.md).
Producción, esquema, contrato, dependencias y CI no cambian respecto a `0eed73c`.
El cierre documental posterior no altera el código probado. Sin problemas
pendientes identificados, push, merge ni Fase 3; CI remoto no verificado.
