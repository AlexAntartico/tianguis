# Verificación completa de Fase 2 tras cerrar F2-A01

**APROBADO localmente.** Verificado el 2026-11-04 sobre `fase-2`, código y pruebas
en `ded22e29ba9db4fbb474948b8f22cf4cc9dafc77`, rango `a333fb1..ded22e2`.
Las ocho celdas faltantes de la auditoría de `0eed73c` están cerradas. No se
identificaron problemas pendientes que requieran cambios en el alcance pedido.

Se mantienen como fuentes de verdad `ARCHITECTURE.md` (§4, §5, §7), `AGENTS.md`,
el plan/reporte de Fase 2 y el plan/reporte de unicidad de esquema. La revisión
original se conserva en [la auditoría de 0eed73c](FASE-2-AUDITORIA-0eed73c.md).

## Corrección y evidencia de los cinco wrappers

Se añadieron 28 casos unitarios y 5 de regresión en
`tests/unit/test_tool_wrappers.py` y `tests/regression/test_tool_wrappers.py`.
Construyen el registro real, llaman a `Tool.run` y ejecutan las implementaciones
reales; solo I/O usa fakes. Comprueban argumentos, defaults, errores y resultados
observables. Las integraciones existentes siguen pasando contra servicios reales.

| Problema anterior / ubicación | Cierre | Tests observados U / I / R |
|---|---|---|
| F2-A01 P2 · `tools.py:649`, `list_taxonomy` | Unit y dorado: filtro/default/error | 6 / 10 / 1 |
| F2-A01 P2 · `tools.py:653`, `post_ad` | Unit y dorado: argumentos persistidos, opcionales/defaults | 6 / 14 / 2 |
| F2-A01 P2 · `tools.py:685`, `get_ad` | Unit y dorado: ID correcto, texto confinado, error | 4 / 12 / 1 |
| F2-A01 P2 · `tools.py:689`, `my_ads` | Unit y dorado: cursor/límite en consulta y página | 7 / 7 / 1 |
| F2-A01 P2 · `tools.py:695`, `close_ad` | Unit y dorado: ID, propiedad, estado e idempotencia | 6 / 6 / 1 |

Ruta común: `src/tianguis/mcp_server/`. Los conteos se obtuvieron del cuerpo
ejecutado mediante contextos de coverage, no de coincidencias de nombres.
La [matriz completa de 94 funciones](FASE-2-A01-VERIFICACION-MATRIZ.md) identifica
cada test y distingue subprocess, migraciones y fixtures excluidos del instrumento.
Incluye 86 funciones de producción, 2 de migración y 6 de infraestructura de pruebas:
**282 celdas verificadas, cero faltantes y cero referencias inexistentes**.

Las seis mutaciones de reenvío (cat, location, dos IDs, cursor y límite)
provocaron fallo en unit y regression: **12/12 detectadas**. Con el código
original, los 33 casos nuevos pasan. Se restauraron las mutaciones del clon
temporal; no se modificó producción. [Comandos y resultados](evidence/fase-2-f2-a01-ded22e2/mutations.json).

## Gate desde entorno limpio

Clon nuevo `git clone --no-hardlinks --branch fase-2`, venv nuevo de Python
3.12.15 y `make install` desde las dependencias declaradas. PostgreSQL 16 con
pgvector y Redis 7 se levantaron mediante testcontainers, con
`TIANGUIS_REQUIRE_CONTAINERS=1`, sin variables de fallback a servicios externos.
El stack Compose adicional usó proyecto/puertos aislados; sus tres servicios
estaban saludables. El clon quedó limpio después de las pruebas.

```text
$ git rev-parse HEAD
ded22e29ba9db4fbb474948b8f22cf4cc9dafc77
$ make check-leaks
check-leaks: sin fugas detectadas
$ make lint
All checks passed!
167 files already formatted
Success: no issues found in 27 source files
$ TIANGUIS_REQUIRE_CONTAINERS=1 make test
748 passed, 116 warnings in 202.16s (0:03:22)
75 snapshots passed.
Required test coverage of 80.0% reached. Total coverage: 99.18%
```

JUnit confirma **0 fallos, 0 errores, 0 skips**. Marcadores: **546 unit,
98 integration, 104 regression**, todos ejecutados en `make test`. Cobertura
de líneas y ramas: **domain 100%; mcp_server 98.56%**. Los 116 warnings son
deprecaciones del alias del cliente SDK; no se ocultaron ni omitieron pruebas.
[Comandos completos y archivos de evidencia](evidence/fase-2-f2-a01-ded22e2/README.md).

## Los seis criterios solicitados

| Criterio | Evidencia y resultado |
|---|---|
| 1. Contrato MCP | **CUMPLE.** Seis nombres y argumentos comprobados por descubrimiento/schema y flujo real. `list_taxonomy(cat?)`; `post_ad(subcat,title,body,attributes,price?,currency?,location?)`; `search_ads(subcat,filters?,cursor?,limit=25)`; `get_ad(ad_id)`; `my_ads(cursor?,limit=25)`; `close_ad(ad_id)`. JSON compacto, sobre sin vacíos, códigos estables `INVALID_SUBCAT`, `SCHEMA_VIOLATION`, `RATE_LIMITED`, `UNAUTHORIZED`, `NOT_FOUND`, `INTERNAL`. Pruebas en `test_tools`, `test_my_ads_contract`, `test_mcp_argument_boundary` y `test_app`. |
| 2. Texto no confiable y NUL | **CUMPLE.** Corpus U/I/R de `test_untrusted_boundary` y `test_mcp_argument_boundary`: claves libres, texto y estructuras con cadenas confinados a `untrusted_text`; errores sin eco; rechazo NUL recursivo antes de escribir/buscar. Sondeo independiente HTTP confirma NUL → `SCHEMA_VIOLATION`, texto literal separado y cero marcadores externos en logs. |
| 3. Auth y unicidad | **CUMPLE.** `auth.py:53` calcula SHA-256 de `pepper + ':' + token`; `:72` usa `hmac.compare_digest`. Migración `0002` e índice/constraint `uq_agents_token_hash` comprobados en PostgreSQL real, incluyendo rechazo de duplicados y downgrade/upgrade. Tests de auth/logging y fallo SQL producen errores sanitizados; el sondeo independiente no observa token/hash/pepper en respuestas ni logs. |
| 4. Redis, cursor y stateless | **CUMPLE.** Ráfaga real de 20 llamadas sobre dos servidores con máximo 5: **5 admitidas, 15 RATE_LIMITED**. Ventana, TTL y reloj idéntico cubiertos en la suite. Sondeo independiente con una sola sesión SDK: **48 solicitudes alternadas, 24 por servidor**, sin ID de sesión; los seis tools funcionan. Páginas **25+5**, 30 IDs únicos con timestamp igual, inserción entre páginas excluida, cursor alterado → `NOT_FOUND`; límites inválidos rechazados. HMAC-SHA256/keyset revisados, estado de negocio externo en PostgreSQL/Redis. |
| 5. Gate limpio | **CUMPLE.** `make up`, `make check-leaks`, `make lint`, `make test` exit 0; venv/clon nuevos, servicios reales, 748 passed, cero skips y cobertura superior al 80% por ambos paquetes. |
| 6. Política por función y snapshots | **CUMPLE.** 94 funciones activas y 282 celdas con evidencia. Las pruebas nuevas nombran cada wrapper. No se modifica ningún `.ambr` al cerrar F2-A01; cinco dorados nuevos se expresan como assertions explícitas. Las actualizaciones históricas mantienen sus justificaciones escritas, descritas abajo. |

El sondeo HTTP adicional pasó **1 test en 6.23s**. Es un instrumento temporal
fuera de la suite y no se suma a las 748 pruebas. Sus cuatro warnings son de
registro de marcador al ejecutarse fuera del árbol/configuración pytest;
no son fallos del servidor. Se conserva el código del sondeo y sus resultados.

## Snapshots y límites de la conclusión

`git diff 0eed73c..ded22e2 -- src migrations pyproject.toml docker-compose.yml
.gitlab-ci.yml` no produce salida. Tampoco hay cambios a snapshots existentes.
Las ocho modificaciones históricas de `.ambr` del rango completo se contrastaron
con la auditoría base: los casos nuevos no sustituyen salidas anteriores;
config/servidor/cliente tienen justificación en el reporte de `4322929`
([extracto conservado](evidence/fase-2-0eed73c-auditoria/snapshot-justification-history.txt));
esquema/ciclo de `0002` en `SCHEMA-UNIQUENESS-REPORT.md` §4; frontera de texto y
argumentos en `FASE-2-REPORT.md` §1–§3. Las siete mutaciones de protecciones
históricas siguen respaldadas por aquella auditoría sobre producción idéntica;
en esta ejecución se repitió su suite y se añadieron las doce mutaciones de wrappers.

Se conservan las precisiones del contrato aprobado: los vacíos del agente bajo
`untrusted_text.attributes` se preservan literalmente; los vacíos del sobre se
omiten. `INVALID_CAT`/`FORBIDDEN` son códigos adicionales documentados, pues §4
no fija una lista cerrada. El CLI administrativo emite el token una vez al
crearlo; las respuestas MCP no lo exponen. La cuota se identifica por `agent_id`,
asociado a su credencial única. Stateless se verifica con `mcp_stateless_http=True`;
configuración, pools y contexto temporal de request no son estado de negocio.

Dictamen local del SHA indicado. El cierre documental posterior no altera el
código ni las pruebas ejecutadas. No acredita un pipeline remoto; no hubo push,
merge ni inicio de Fase 3.
