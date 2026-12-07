# Auditoría completa de Fase 2 — 0eed73c

**CAMBIOS REQUERIDOS.** El gate limpio pasa, pero faltan pruebas unit/regression que ejecuten cinco wrappers registrados como herramientas MCP públicas. La política de `AGENTS.md` §7 exige los tres tipos por función y solo exceptúa helpers **privados** triviales. La ejecución de las funciones `*_impl` no comprueba el reenvío de argumentos de sus wrappers.

Verificado el 2026-11-04 sobre la rama `fase-2`, HEAD `0eed73c37e4af8a92cfc219c2fb29d8b574b9ab3`, rango desde `fase-1` = `a333fb1dd31f25f38fa6f9984fde4f4a350608bc`. El repositorio original estaba limpio. Se revisaron completos `AGENTS.md`, `ARCHITECTURE.md`, los planes/reportes de Fase 2 y de unicidad, el diff, las pruebas y sus aserciones.

## 1. Problema prioritario

### F2-A01 · P2 — ocho celdas de prueba faltantes en cinco entradas MCP públicas

**Ubicación principal:** `src/tianguis/mcp_server/tools.py:685` (`register_tools.get_ad`). También `:649`, `:653`, `:689` y `:695`.

| Wrapper público | Unit | Integration real | Regression |
|---|---|---|---|
| `list_taxonomy`, línea 649 | **FALTA** | Sí | **FALTA** |
| `post_ad`, línea 653 | **FALTA** | Sí | Sí |
| `get_ad`, línea 685 | **FALTA** | Sí | **FALTA** |
| `my_ads`, línea 689 | Sí | Sí | **FALTA** |
| `close_ad`, línea 695 | **FALTA** | Sí | **FALTA** |

La cobertura con contextos por test no registra ejecución del cuerpo de estos wrappers en los marcadores señalados. Sus `*_impl` sí se prueban. Registrar el nombre/schema de una herramienta tampoco ejecuta el cuerpo que pasa los argumentos.

La excepción afirmada en `FASE-2-REPORT.md:71` y `FASE-2-MATRIZ-CODEX.md:5` no coincide con `AGENTS.md:103–111`: allí se exceptúan funciones **privadas** triviales, no las entradas públicas registradas en MCP.

**Reproducción independiente en un segundo clon temporal:** se alteró exclusivamente el wrapper `get_ad` y se restauró al terminar:

```diff
 async def get_ad(ad_id: str) -> str:
-    return await get_ad_impl(services, ad_id=ad_id)
+    return await get_ad_impl(services, ad_id="invalid-audit-id")
```

```text
$ python -m pytest -q -m 'unit or regression'
617 passed, 98 deselected in 30.02s

$ python -m pytest -q tests/integration/test_app.py::test_create_http_app__real_entrypoint
AssertionError: {'error': {'code': 'NOT_FOUND', 'detail': 'ad not found'}}
1 failed, 3 warnings in 4.37s
```

Esto confirma que unit y regression no detectan que la entrada pública ignore el ID suministrado. La integración sí detecta la alteración. **No se afirma que el HEAD original tenga ese error funcional**: la mutación demuestra el faltante de pruebas exigidas.

**Corrección necesaria:** añadir pruebas de los wrappers reales en las ocho celdas, conservando las integraciones existentes. Pueden obtenerse mediante el registro de herramientas construido por `register_tools`, invocar `Tool.run` y usar fakes de dependencias para unit/regression; deben comprobar el reenvío de argumentos y la salida observable. Actualizar la matriz y retirar su excepción incorrecta. Terminado cuando las pruebas nuevas fallen con el reenvío alterado y el gate completo vuelva a pasar en un clon limpio del nuevo SHA.

Evidencia: [mutación unit/regression](evidence/fase-2-0eed73c-auditoria/wrapper-mutated-unit-regression.log), [fallo HTTP](evidence/fase-2-0eed73c-auditoria/wrapper-mutated-integration.log), [matriz completa](FASE-2-AUDITORIA-0eed73c-MATRIZ.md).

## 2. Gate en entorno limpio

Se creó un clon local con `git clone --no-hardlinks --branch fase-2`, un **venv nuevo** con Python **3.12.15**, y se ejecutó `make install`. Se descargaron/instalaron las dependencias declaradas, sin reutilizar el venv del proyecto. El intérprete base 3.12.15 ya estaba instalado. La primera instalación dentro del sandbox falló por resolución DNS; la repetición autorizada con acceso de red terminó con exit 0.

Se verificó que `tianguis.mcp_server.tools.__file__` pertenecía al `src/` del clon. Las variables de servicios externos se eliminaron; testcontainers creó **PostgreSQL 16 + pgvector y Redis 7**. Sus versiones y conectividad se comprobaron en `tests/integration/test_infra.py`. El clon principal terminó sin modificaciones.

Comandos ejecutados con el venv nuevo en PATH; `<EVIDENCE>` representa el directorio externo de evidencia:

```bash
make install
make check-leaks
make lint
env -u TIANGUIS_TEST_POSTGRES_URL -u TIANGUIS_TEST_REDIS_URL \
  DOCKER_HOST="unix://${XDG_RUNTIME_DIR}/podman/podman.sock" \
  TESTCONTAINERS_RYUK_DISABLED=true TIANGUIS_REQUIRE_CONTAINERS=1 \
  make test PYTEST='python -m pytest -p audit_plugin --cov-context=test --junitxml=<EVIDENCE>/junit.xml'
```

El plugin externo `audit_plugin` únicamente registra el inventario de tests y marcadores; no cambia la selección, resultados ni fixtures. La opción `--cov-context=test` añade trazabilidad de ejecución. `PYTHONPATH` para esa ejecución apuntó al directorio del plugin, y el paquete del clon se instaló editable mediante `make install`.

| Control | Resultado observado |
|---|---|
| `make check-leaks` | exit 0; `check-leaks: sin fugas detectadas` |
| `make lint` | exit 0; `All checks passed!`; `162 files already formatted`; `Success: no issues found in 27 source files` |
| `TIANGUIS_REQUIRE_CONTAINERS=1 make test` | exit 0; **715 passed, 0 skips, 116 warnings in 211.44s** |
| Marcadores | **518 unit / 98 integration / 99 regression**; ninguno sin marcador o con más de un tipo |
| Snapshots | **75 passed**; no se actualizaron |
| Cobertura global | **99.18%** |
| Cobertura `domain/` | **100.00%**, 283/283 líneas y ramas |
| Cobertura `mcp_server/` | **98.56%**, 819/831 líneas y ramas |
| `git diff --check fase-1..fase-2` | exit 0, sin salida |

Los 116 warnings corresponden al alias deprecado `streamablehttp_client`. No se contaron como errores ni como skips. Versiones resueltas: SDK MCP 1.30.0, Pydantic 2.14.2, SQLAlchemy 2.1.8, Alembic 1.20.1, cliente Redis 8.1.0 y pytest 9.2.0. El servidor Redis probado es 7; el número del paquete cliente es independiente.

Logs: [check-leaks](evidence/fase-2-0eed73c-auditoria/check-leaks.log), [lint](evidence/fase-2-0eed73c-auditoria/lint.log), [suite completa](evidence/fase-2-0eed73c-auditoria/test.log), [entorno](evidence/fase-2-0eed73c-auditoria/environment.json), [dependencias](evidence/fase-2-0eed73c-auditoria/dependencies.txt), [cobertura por capa](evidence/fase-2-0eed73c-auditoria/coverage-summary.json).

## 3. Resultado de los seis puntos solicitados

| Punto | Resultado y evidencia |
|---|---|
| **1. Contrato MCP** | Los nombres y argumentos de las seis herramientas coinciden con §4 y la decisión aprobada de `my_ads`. Pruebas de descubrimiento y flujos en `test_app.py`, `test_tools.py`, `test_my_ads_contract.py` y `test_mcp_argument_boundary.py`. Errores compactos `isError=true`, sin prefijo/traceback del SDK, para `INVALID_SUBCAT`, `SCHEMA_VIOLATION`, `RATE_LIMITED`, `UNAUTHORIZED`, `NOT_FOUND` e `INTERNAL`. También existen `INVALID_CAT` y `FORBIDDEN`, documentados en el plan; la enumeración de §4 no es cerrada. |
| **2. Texto no confiable/NUL** | `title`, `body`, `location`, objetos/listas y claves arbitrarias permanecen en `untrusted_text`; únicamente claves declaradas de valores numéricos/bool se promueven a metadata. Errores no reflejan valores ni claves externas arbitrarias. NUL se rechaza recursivamente en claves, valores y listas antes de INSERT/búsqueda. Pruebas U/I/R de `test_untrusted_boundary.py` y `test_mcp_argument_boundary.py`; integración HTTP observa ausencia de escrituras inválidas y controles válidos. |
| **3. Auth/unicidad/fugas** | `auth.py:53` usa SHA-256 de `pepper + ':' + token`; `:72` usa `hmac.compare_digest`. `models.py` declara UNIQUE y `0002` lo crea/elimina. `test_migration.py` comprueba `pg_constraint`, índice único, rechazo de duplicados SQL/repositorio y reversibilidad. Auth ausente/inválida: 401 `UNAUTHORIZED`; fallo SQL: 503 `INTERNAL` fijo. Capturas de servidor reales en `test_auth.py`, `test_app.py` y `test_logging.py` comprueban ausencia de token/hash/pepper/DSN en respuestas y logs de aplicación. |
| **4. Redis/cursores/stateless** | Lua atómico admite exactamente 5 de 20 llamadas concurrentes, incluidas peticiones alternadas entre dos instancias y reloj idéntico. Expiración deslizante, TTL y claves independientes comprobados. La clave usa `agent_id`: cada credencial única identifica un agente y comparte su cuota entre instancias, sin guardar el token en Redis. Cursor HMAC-SHA256, comparación constante de firma, keyset `(created_at DESC,id DESC)`, límites estrictos 1..25; 30 filas con fecha idéntica producen páginas 25+5 sin duplicados/huecos y la inserción posterior no desplaza la segunda página. Cursor alterado: `NOT_FOUND`. Estado de anuncios/caché/cuota externo en Postgres/Redis; contexto auth por request. |
| **5. Gate limpio** | **CUMPLE**, con resultados de §2. No se usó el fallback a servicios externos. |
| **6. Política por función/snapshots** | **NO CUMPLE** por F2-A01. Inventario y matriz: 94 funciones activas; ocho celdas faltantes en cinco wrappers públicos. Las demás celdas tienen ejecución/casos identificados. Los snapshots tienen justificación trazable, detallada abajo. |

Salidas esperadas comprobadas:

| Herramienta | Entrada | Salida de éxito |
|---|---|---|
| `list_taxonomy` | `cat?` | Lista de claves, descripción, sinónimos/exclusiones no vacíos y esquema de atributos cuando existe |
| `post_ad` | `subcat,title,body,attributes,price?,currency?,location?` | `ad_id,status=pending` |
| `search_ads` | `subcat,filters?,cursor?,limit=25` | `ads?`, `next_cursor?`; resumen con texto confinado |
| `get_ad` | `ad_id` | Metadata tipada y `untrusted_text` separado |
| `my_ads` | `cursor?,limit=25` | Solo anuncios propios, todos los estados, `ads?`, `next_cursor?` |
| `close_ad` | `ad_id` | `ad_id,status=closed`; valida propiedad, idempotente si ya está cerrado |

Precisiones de alcance: “sin campos vacíos” se aplica al **sobre del servidor**; D6 preserva literalmente los vacíos del agente bajo `untrusted_text.attributes`, sin alterar sus datos. La única emisión intencional del token es el CLI administrativo `issue-token`, una vez al crearlo. “Sin estado” se verificó con `mcp_stateless_http=True`; pools, configuración y contexto temporal de request no son persistencia de negocio. No se afirma que desactivar esa opción conserve el modo stateless.

## 4. Política de regresión y justificaciones de snapshots

Se contrastaron las 479 referencias de la matriz anterior con los tests recolectados: existen, pero esa comprobación por sí sola no acredita la ejecución de cada cuerpo. La [matriz nueva](FASE-2-AUDITORIA-0eed73c-MATRIZ.md) diferencia ejecución observada, pruebas por subprocess y faltantes. Las migraciones no entran en `source=["tianguis"]`; se revisaron expresamente sus tests offline/online y dorados.

Además de F2-A01, se retiraron siete protecciones en el clon temporal, una por vez, sin modificar el repositorio original. Cada regresión focal pasó con el HEAD original dentro del gate y falló al quitar su corrección:

| Mutación temporal | Resultado de su regresión |
|---|---|
| Desactivar `_validate_no_nul` | 1 failed |
| Promover una clave numérica no declarada fuera de `untrusted_text` | 1 failed |
| Podar vacíos dentro de los atributos externos | 1 failed |
| Habilitar coerción en `StableJsonErrorTool.run` | 1 failed |
| Dejar escapar la excepción de infraestructura en auth | 1 failed |
| Eliminar el cuerpo de `0002.upgrade` | 1 failed |
| Eliminar el cuerpo de `0002.downgrade` | 1 failed |

[Comandos, conteos y salidas de las mutaciones](evidence/fase-2-0eed73c-auditoria/mutations.json). Ambos clones quedaron limpios tras las comprobaciones.

Snapshots: el diff final modifica ocho archivos `.ambr` preexistentes. En `test_snapshot_fixtures`, `test_snapshot_repositories` y `test_snapshot_seed` solo se añaden casos nuevos; sus casos anteriores no se reescriben. Los cambios a casos existentes de config, servidor y cliente MCP se justificaron en el reporte de Fase 2 versionado en `4322929`, líneas 149–151 (D10: nueva configuración y seis herramientas), además del plan actual D10. Se conserva el [extracto histórico](evidence/fase-2-0eed73c-auditoria/snapshot-justification-history.txt), porque la reescritura del reporte actual no repite esa sección. Los cambios de esquema y ciclo de migración están justificados expresamente en `SCHEMA-UNIQUENESS-REPORT.md` §4. Los cambios posteriores de frontera de texto/argumentos corresponden a las correcciones descritas en `FASE-2-REPORT.md` §1–§3; R2-01 no regeneró snapshots.

## 5. Entrega y límites

Solo se añadieron este informe, su matriz y evidencia saneada. No se corrigió producción, no se actualizaron snapshots y no se hicieron commits, push, merge ni trabajo de Fase 3. El gate es una verificación local del SHA solicitado; no acredita CI remoto. No se encontró otro problema funcional confirmado en los escenarios auditados.

El siguiente paso es cerrar **F2-A01**, no repetir investigación general: añadir las pruebas faltantes, demostrar que detectan el reenvío alterado y ejecutar el gate del nuevo SHA.
