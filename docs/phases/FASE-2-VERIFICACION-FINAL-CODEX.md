# Verificación final de Fase 2 — APROBADO

Fecha: 2026-10-29. Rama: `fase-2`. SHA auditado:
`92caabc40ae35b7c798188f177487447bb77a02f`. Corrección de producción R2-01:
`37fdccc`. Se leyeron AGENTS.md, `docs/ARCHITECTURE.md` §4 y el reporte de fase.

**APROBADO localmente.** Los ocho criterios se cumplen en los escenarios
verificados. Sin hallazgos nuevos ALTO/MEDIO/BAJO ni pruebas obligatorias
faltantes. R2-01 está cerrado: el sondeo que falló en `bb8c900` ahora pasa.
No se modificaron producción, contrato, esquema ni pruebas permanentes.

## Gate del SHA exacto

Los cuatro targets se ejecutaron desde un clon limpio de `92caabc`, antes de
añadir los dos sondeos de auditoría. Python 3.12.15; dependencias ya instaladas
reutilizadas mediante PATH, con PYTHONPATH dirigido a `src` y la raíz del clon.
Se comprobó el origen importado. No fue una reinstalación de dependencias.
Integración utilizó Postgres/Redis de testcontainers, sin fallback externo.

```bash
COMPOSE_PROJECT_NAME=tianguis-r201-clean POSTGRES_EXPOSED_PORT=35433 REDIS_EXPOSED_PORT=36380 PGBOUNCER_PORT=36433 make up
make lint
make check-leaks
DOCKER_HOST="unix://${XDG_RUNTIME_DIR}/podman/podman.sock" TESTCONTAINERS_RYUK_DISABLED=true TIANGUIS_REQUIRE_CONTAINERS=1 make test
```

| Comando/comprobación | Resultado observado |
|---|---|
| `make up` | Exit 0; Postgres, Redis y PgBouncer healthy |
| `make lint` | `All checks passed!`; 156 archivos formateados; mypy: 27 archivos sin errores |
| `make check-leaks` | `check-leaks: sin fugas detectadas` |
| `make test` | **708 passed, 116 warnings in 191.10s**; cero skips |
| Marcadores | **514 unit / 96 integration / 98 regression** |
| Cobertura | **99.18%** global; domain 100%; módulos MCP entre 95% y 100% |
| Snapshots | **74 snapshots passed** |
| Sondeos independientes, después del gate | **2 passed, 6 warnings in 5.62s** |

Los warnings son deprecaciones del alias SDK `streamablehttp_client`; no son
errores ni pruebas omitidas. El sondeo nuevo usa `streamable_http_client`.
Los dos sondeos se reportan por separado y no inflan las 708 pruebas versionadas.

Evidencia: [logs y reproducción](evidence/fase-2-92caabc-verificacion-final/README.md).

## Los ocho criterios

| Criterio | Evidencia y resultado |
|---|---|
| 1. Contrato exacto | Las seis herramientas de Fase 2 son `list_taxonomy`, `post_ad`, `search_ads`, `get_ad`, `my_ads`, `close_ad`. Argumentos estrictos, resultados compactos y códigos estables comprobados por SDK HTTP y regresiones. `my_ads(cursor?, limit≤25)` mantiene la decisión aprobada. `search_categories`, `reply_to_ad` e `inbox` corresponden a Fase 4 según §9. |
| 2. Auth y logs | `hash_token` incorpora pepper; solo el hash llega a PostgreSQL. `verify_token_hash` usa `hmac.compare_digest`. El fallo SQL real produce HTTP 503 `INTERNAL` sin parámetros, token, hash, pepper o DSN. `build_engine` oculta parámetros SQL. Grep de salida completa: tres coincidencias de nombres de archivo, ningún valor de credencial. |
| 3. Rate limit | 20 llamadas MCP concurrentes, distribuidas entre dos servidores, máximo 5: **5 éxitos y 15 RATE_LIMITED**. Redis realiza expulsión, conteo, inserción y TTL en un único `EVAL`. La regresión con reloj idéntico exige cinco miembros distintos. |
| 4. Paginación | 30 anuncios con timestamp idéntico: **25+5**, 30 IDs únicos. La inserción entre páginas no desplaza resultados; límite 26 se rechaza. Cursor alterado → `NOT_FOUND`, detalle fijo `invalid cursor`. `my_ads` comprueba propiedad, estados y paginación. |
| 5. Dos instancias | Además de la prueba versionada, una única `ClientSession` oficial envió todas sus peticiones por un transporte que las alterna entre dos servidores TCP reales. Publicar/leer/listar propios en B; buscar/cerrar/buscar cerrados en A. Contadores: **5 y 4 peticiones**; ID de sesión ausente. Comparten Postgres, Redis, pepper y clave de firma, con configuración stateless. |
| 6. `untrusted_text` | Texto, claves arbitrarias y estructuras externas permanecen dentro de `untrusted_text`; solo claves declaradas con valores numéricos/booleanos se promueven a metadata. Se conservan vacíos anidados, Unicode, texto literal `null` y la secuencia literal `\u0000`. El sondeo también conserva una instrucción hostil como dato literal, sin reflejarla en los logs. |
| 7. Cliente MCP real | SDK oficial + Streamable HTTP contra uvicorn: publicar → buscar → leer → cerrar, y comprobación posterior en `my_ads`/`search_ads`. Se ejecuta tanto el entrypoint real versionado como el sondeo con una sesión distribuida entre dos servidores. |
| 8. Política por función | Inventario AST frente a `fase-1`: **86 funciones de producción nuevas/modificadas**. Las 86 están en la matriz; se agregan seis funciones de infraestructura y dos retiradas. **92 activas con U/I/R**, 479 referencias existentes, cero omisiones. Casos ejecutados y flujos revisados; la cobertura agregada no sustituye la matriz. |

La comparación de hashes usa una primitiva de tiempo constante; no se afirma
que toda la petición HTTP o la búsqueda SQL tenga duración constante. El reparto
alternado prueba ausencia de afinidad a nivel de sesión MCP, pero no certifica
la configuración de un producto de balanceo ni un despliegue de producción.

Pruebas principales ejecutadas dentro de `make test`:

- `tests/integration/test_app.py`: entrypoint HTTP real, dos instancias, ráfaga 20/5, paginación 25+5 y fallo SQL de auth con logs limpios.
- `tests/integration/test_auth.py`: persistencia del hash, pepper, agente activo/inactivo, fallo SQL y middleware real.
- `tests/integration/test_mcp_argument_boundary.py`: contrato sin coerciones, valores de precio/moneda y corpus NUL.
- `tests/integration/test_my_ads_contract.py`: contrato aprobado y rechazos de argumentos sobre HTTP.
- `tests/integration/test_untrusted_boundary.py`: preservación literal y separación de atributos.
- `tests/regression/test_snapshot_ratelimit.py` y `tests/regression/test_phase2_policy_completion.py`: concurrencia con reloj idéntico, cursor consumido por SQL y fallo SQL saneado.

## Logs

```bash
rg -n 'token|token_hash|pepper|Authorization|Bearer' docs/phases/evidence/fase-2-92caabc-verificacion-final/make-test.log
```

Salida: líneas 46, 70 y 131, únicamente nombres de archivos `issue_token.py`.
El mismo grep sobre `probes.log` no tiene coincidencias. La búsqueda adicional
de hexadecimales de 64 caracteres, valores Bearer y DSN tampoco tuvo coincidencias.
Los tests de fallo SQL inspeccionan además stdout/stderr reales y buscan los
valores sintéticos exactos (token, hash completo/prefijo y pepper); el sondeo
de sesión distribuida vuelve a comprobar token/hash/pepper/texto externo.

## R2-01: cierre comprobado

El sondeo original guardado en
`docs/phases/evidence/fase-2-bb8c900-reverificacion/probe_postgres_text.py.txt`
se ejecutó sin modificarlo sobre el SHA actual. Resultado:

```text
nul_title, nul_body, nul_location, nul_attribute, nul_filter: SCHEMA_VIOLATION
normal_control: pending
persisted: 1
```

El corpus permanente ampliado comprueba 11 entradas inválidas por HTTP,
incluidas claves/valores anidados y listas. Ninguna llama a
`AdsRepository.create/search_visible`; no aumenta el conteo de anuncios.
La taxonomía sí puede consultarse. El error NUL es fijo, sin eco:
`{"error":{"code":"SCHEMA_VIOLATION","detail":"text must not contain NUL"}}`.
Una consulta contra una relación SQL inexistente conserva `INTERNAL`.

| Función de la corrección reciente | Unit | Integration | Regression |
|---|---|---|---|
| `src/tianguis/mcp_server/tools.py:235` · `_validate_no_nul` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:250` · `_validate_post_input` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:336` · `_validate_attributes` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:432` · `search_ads_impl` | Sí | Sí | Sí |

Las tres capas están en `test_mcp_argument_boundary.py`, bajo
`tests/unit/`, `tests/integration/` y `tests/regression/`. Incluyen NUL al
inicio/medio/final, claves/valores/listas, ausencia de eco y mutación, controles
válidos y avería real. No faltan casos de R2-01.

[Lista completa función × unit/integration/regression](FASE-2-VERIFICACION-FINAL-MATRIZ.md).
Los nombres concretos de los tests por celda están en la
[matriz detallada](FASE-2-MATRIZ-CODEX.md).

## Hallazgos y alcance del dictamen

Sin hallazgos abiertos ALTO, MEDIO o BAJO. No se propone otra corrección ni
ampliación de archivos autorizados. El informe de `bb8c900` conserva su
dictamen histórico; este informe verifica el estado posterior a R2-01.
El criterio de salida está satisfecho: gate completo del SHA exacto en clon
limpio, sondeo original verde, sesión distribuida funcional, matriz completa
y logs sin secretos observados. No es evidencia de CI remoto ni despliegue.
No se hizo merge ni se inició Fase 3.

## PROMPT DE CORRECCIÓN

```text
Fase 2 está APROBADA localmente en 92caabc40ae35b7c798188f177487447bb77a02f.
Lee docs/phases/FASE-2-VERIFICACION-FINAL-CODEX.md y
docs/phases/FASE-2-VERIFICACION-FINAL-MATRIZ.md.
No hay hallazgos abiertos ni correcciones pendientes de esta revisión.
No modifiques producción, contrato MCP, esquema ni snapshots para esta tarea.
Conserva la evidencia en docs/phases/evidence/fase-2-92caabc-verificacion-final/.
No hagas merge ni inicies Fase 3.
```
