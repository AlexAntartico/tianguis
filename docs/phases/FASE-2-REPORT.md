# FASE 2 — REPORTE: servidor MCP funcional con herramientas núcleo

- **Rama:** `fase-2` (desde `fase-1`).
- **Fuente de verdad:** `docs/ARCHITECTURE.md` (§4, §5, §8) y `AGENTS.md` (§7).
- **Plan de la fase:** `docs/phases/FASE-2-PLAN.md` (decisiones D1–D19).
- **Verificación Codex:** dictamen CAMBIOS REQUERIDOS sobre `e5d468a`
  (`docs/phases/FASE-2-VERIFICACION-CODEX.md`); correcciones F2-01..F2-05
  aterrizadas en `c5f6f16..268e0e4` + este commit (ver §9–§12).
- **Estado final (tras correcciones):** `make lint` verde · `make check-leaks`
  verde · `make test` **638 passed, 0 skips, cobertura 99.16 %** (467 unit /
  89 integration / 82 regression; 74 snapshots) · verificación HTTP real con
  cliente SDK **versionada en la suite** (§11) · F2-04 **PENDIENTE** de
  decisión expresa (§12).

## 1. Resumen ejecutivo

La Fase 2 entrega el servidor MCP funcional para agentes de IA sobre
Streamable HTTP, sin estado en memoria:

1. **Herramientas del contrato §4**: `list_taxonomy`, `post_ad`,
   `search_ads`, `get_ad`, `my_ads`, `close_ad` — nombres y argumentos
   exactos; respuestas JSON compactas sin campos vacíos (D6).
2. **Autenticación por token Bearer**: `make issue-token` imprime el token
   UNA vez; en la base solo queda `token_hash` (SHA-256 con pepper);
   comparación en tiempo constante; middleware ASGI puro (no
   `BaseHTTPMiddleware`, para que las contextvars propaguen).
3. **Rate limit por agente** en Redis: ventana deslizante atómica (un solo
   `EVAL` Lua), configurable por entorno, `retry_after` en el error.
4. **Búsqueda con paginación por cursor opaco firmado** (HMAC-SHA256);
   cursor alterado → `NOT_FOUND`; filtros de igualdad exacta sobre
   `attributes` (contención JSONB); anuncios `pending` y `live` visibles
   (D5).
5. **Errores estables** (`INVALID_CAT`, `INVALID_SUBCAT`,
   `SCHEMA_VIOLATION`, `RATE_LIMITED`, `UNAUTHORIZED`, `FORBIDDEN`,
   `NOT_FOUND`, más `INTERNAL` para fallos inesperados): viajan como
   `isError=true` con el JSON del payload como texto EXACTO (sin prefijo
   del SDK, sin stack traces, sin detalle de infraestructura).
6. **Caché de taxonomía en Redis** (read-through, TTL) invalidada al
   sembrar; **logging structlog** JSON que elimina tokens/hashes/pepper/
   `untrusted_text` (D8).

Hallazgos de la verificación externa que produjeron correcciones: el
código `INTERNAL` existía (D1) pero nunca se producía — con Redis caído el
cliente recibía texto de infraestructura con prefijo del SDK; se corrigió
en `StableJsonErrorTool` (commit d2ca996) y se volvió a verificar de punta
a punta.

## 2. Tareas y evidencia (commits en `fase-2`)

| Tarea | Commit | Contenido |
|---|---|---|
| T0 plan | 2573635 | `docs/phases/FASE-2-PLAN.md` con decisiones D1–D10 escritas antes de codear |
| T2 config | 410af01 | Settings: pepper, rate limit, cursor key, TTL de caché; structlog en pyproject; `.env.example` |
| T1 infra de pruebas | a8e569e + 3999f25 | Respaldo de servicios reales sin runtime de contenedores (D9/D11); aislamiento de variables en pruebas de fixtures |
| T4 auth | 97a4e82 | `errors.py`, `auth.py`, `issue_token.py` (+ `make issue-token`), `AgentsRepository`; 44 pruebas nuevas |
| T5 rate limit | b3ef333 | `ratelimit.py` (Lua atómico + espejo puro); 21 pruebas |
| T6 caché | 4fc6e05 | `db/cache.py`, invalidación en `seed.py`; pruebas unit/integration/regression |
| T3+T7 herramientas | 607275c | `cursors.py` (T3), `tools.py` (6 herramientas), `app.py` (fábrica + `create_http_app`), `serve.py`, `logging.py`, `search_visible`/`list_by_agent`, uvicorn declarado; snapshots del servidor regenerados (D10) |
| Fix INTERNAL | d2ca996 | Fallos inesperados → `INTERNAL` estable (hallazgo de T9) |
| Cierre | (este commit) | Doradas de regresión del cursor firmado y del log redactado (recomendaciones de la auditoría T8), fix del flake de la caché y este reporte |
| Reporte | (este commit) | `docs/phases/FASE-2-REPORT.md` |

Delegaciones: T3 → subagente (cursores; verde al primer intento); T4 →
subagente (auth; verde); T5 → subagente (rate limit; verde); T7 → subagente
(herramientas+fábrica; verde); T6 y fix INTERNAL → Lead. Cada resultado
delegado fue revisado por el Lead (`make lint`, `make test`, lectura de
diff) antes de aterrizar; ninguna tarea necesitó los 2 fallos de escalamiento.

## 3. Matriz función × pruebas (política §7)

Auditoría final de coherencia (T8, lectura exhaustiva contra §4 y los
snapshots): **sin hallazgos bloqueantes**. Matriz por función nueva/modificada:

| Función | Unit | Integration | Regression |
|---|---|---|---|
| `errors.py`: `error_payload`, `TianguisError` | `test_errors.py` (8, todos los códigos) | sobre `UNAUTHORIZED` (401/middleware) y los 7 códigos vía herramientas | snapshots de payload de auth y de cada código en `test_snapshot_tools.py` |
| `auth.py`: `new_agent_token`, `hash_token`, `parse_bearer`, `verify_token_hash`, `get/set_current_agent`, `require_agent`, `AuthService.authenticate`, `BearerAuthMiddleware` | `test_auth.py` (22) | `test_auth.py` (10: Postgres real + httpx ASGITransport: 401 sin/invalid token, 200 válido, fila solo con `token_hash`) | `test_snapshot_auth.py` (4: 401 congelado, forma del CLI, payload) |
| `issue_token.py`: `main` | `test_auth.py` (args, exit 1 sin traceback) | `test_auth.py` (fila real en Postgres, stdout con el token UNA vez) | `test_snapshot_auth.py` (forma de salida, sin tokens reales) |
| `AgentsRepository.get_by_token_hash`/`create` | vía fakes en `test_auth.py` | `test_auth.py` (Postgres real) | vía CLI en `test_snapshot_auth.py` |
| `ratelimit.py`: `sliding_window_decision`, `SlidingWindowRateLimiter.check`, `RateLimitExceededError`, Lua | `test_ratelimit.py` (14) | `test_ratelimit.py` (5: Redis 7 real, 20 concurrentes con max=5) | `test_snapshot_ratelimit.py` (tabla dorada de la decisión + estructura) |
| `cursors.py`: `encode_cursor`, `decode_cursor` | `test_cursors.py` (19, incl. 27 entradas que solo escapan `CursorError`) | por flujo: paginación real de `search_ads`/`my_ads` siguiendo `next_cursor` firmado (`test_tools.py`) | `test_snapshot_cursors.py` (dorada del cursor firmado exacto + invariantes de formato) |
| `db/cache.py`: `taxonomy_entry`, `TaxonomyCache.list_all`/`list_children`, `invalidate_taxonomy_cache` | `test_cache.py` (14) | `test_cache.py` (2: seed CLI e2e + read-through contra servicios reales) + llave llena vía `list_taxonomy` | `test_snapshot_cache.py` |
| `db/seed.py`: invalidación de caché (best-effort) | `test_seed.py` (actualizado) | `test_cache.py` (subprocess CLI real) | doradas de seed de Fase 1 (salida estable) |
| `tools.py`: las 6 `*_impl`, `_require_agent_and_rate`, `_prune`/`_compact`, validadores | `test_tools.py` (68, fakes) | `test_tools.py` (11 escenarios de punta a punta) | `test_snapshot_tools.py` (16 pruebas: 6 happy paths + 7 códigos + INTERNAL + dorada de paginación) |
| `tools.py`: `register_tools` | `test_app.py` (las 6 herramientas registradas) | todo el flujo vía MCPTestClient | snapshots del servidor y del cliente de pruebas (regenerados, D10) |
| `tools.py`: `StableJsonErrorTool.run` | `test_tools.py` (5: re-lanzado, INTERNAL sin fuga, SDK intacto, éxito) | `test_unexpected_failure__stable_internal_payload` (Redis caído) | `internal_error` en `test_snapshot_tools.py` |
| `AdsRepository.search_visible` | `test_tools.py` (6: keyset, filtros JSONB, visibilidad) | por flujo `search_ads` contra Postgres real | dorada de paginación en `test_snapshot_tools.py` |
| `AdsRepository.list_by_agent` | `test_tools.py` (2) | por flujo `my_ads` | vía snapshot happy-path de `my_ads` |
| `app.py`: `build_server`, `create_app`, `create_http_app`, `main` | `test_app.py` | `create_http_app` de punta a punta en T9 (§7); `build_server` en toda la integración de tools | snapshots del servidor |
| `serve.py`: `main` | `test_app.py` (args, override host/puerto) | ejecución real en T9 (uvicorn no corre dentro de pytest: sin puertos) | dorada de la invocación de uvicorn en `test_snapshot_tools.py` |
| `logging.py`: `redact_sensitive`, `configure_logging` | `test_logging.py` (7: cadena completa redacta y renderiza JSON) | por flujo (los `tool_call` de la integración atraviesan la cadena en serve/T9) | `test_snapshot_logging.py` (dorada de la línea redactada, sin claves sensibles) |

Aclaraciones al literal de §4 (congeladas en tests y snapshots):

- **`my_ads`**: §4 lista `ad_id` junto a `close_ad`; la herramienta expone
  `(cursor?, limit=25)` — el listado propio paginado es la única lectura
  sensata de "gestión de los propios anuncios". `close_ad` sí recibe
  `ad_id`, exacto.
- **Semántica de errores de taxonomía**: código mal formado →
  `INVALID_CAT`/`INVALID_SUBCAT`; código bien formado pero inexistente →
  `NOT_FOUND` (consistente con `post_ad`, sin distinguir mayúsculas).
- **Errores de argumentos en la frontera MCP** (p. ej. argumento requerido
  ausente): conservan el texto de pydantic del SDK — sin stack trace ni
  datos internos, pero fuera del sobre `{"error":{"code"}}`; el agente
  necesita el detalle de SUS argumentos (D12).
- **Postgres caído durante `authenticate`**: escapa del middleware → 500
  genérico de uvicorn (sin fuga de datos). Anotado para Fase 3 (health
  checks).
- **`title` en listas** (`search_ads`/`my_ads`): §4 exige `untrusted_text`
  solo en `get_ad`; el listado compacto muestra el título como campo
  normal de presentación (D14).

## 4. Comandos de verificación y salidas

```bash
$ make lint
ruff check .            → All checks passed!
ruff format --check .   → 131 files already formatted
mypy src                → Success: no issues found in 27 source files

$ make check-leaks
check-leaks: sin fugas detectadas

$ .tmp/dev-services/run-with-services.sh .venv/bin/python -m pytest \
    -m "unit or integration or regression" -q --cov --cov-report=term
(Corrida de cierre de la primera entrega, e5d468a: 589 passed, 99.48%.
Estado final tras las correcciones F2-01..F2-05: ver §13.)
```

Conteos por marcador (misma suite): unit 452 · integration 74 ·
regression 63 (los 13 `seed_*` saltan SOLO sin el wrapper de servicios,
ver §6).

## 5. Decisiones tomadas en la fase

Fijadas por escrito ANTES de codear en `docs/phases/FASE-2-PLAN.md`:
D1 errores JSON compactos con código estable vía `ToolError` (se añade
`INTERNAL` para fallos inesperados: la lista de §4 no es cerrada y no
cambia el contrato); D2 token Bearer con hash SHA-256 + pepper y middleware
ASGI puro; D3 ventana deslizante atómica en Redis (Lua) configurable; D4
cursores opacos firmados con HMAC (cursor alterado → `NOT_FOUND`, sin
código dedicado); D5 `search_ads` con filtros de igualdad exacta sobre
`attributes` y visibilidad `pending|live` (sin worker de moderación aún,
el agente debe encontrar lo que publica); D6 respuestas compactas sin
campos vacíos (una búsqueda sin resultados responde `{}`); D7 caché de
taxonomía read-through con invalidación al sembrar (best-effort: si Redis
no responde, warning y salida 0; el TTL acota la desactualización); D8
structlog sin tokens/hashes/`untrusted_text`; D9 respaldo de servicios
reales en las pruebas; D10 snapshots actualizados con justificación
(servidor y cliente de pruebas: ahora listan las 6 herramientas; config y
fixtures de la Fase 2).

Decisiones adicionales durante la ejecución:

- **D11 · Infraestructura sin runtime de contenedores** (T1): el entorno no
  tiene Docker (podman roto: `newuidmap` sin setuid). Se compilaron
  PostgreSQL 16.9 + pgvector 0.8.0 y Redis 7.4.5 desde fuente, como
  usuario, fuera del repo (directorio local gitignored, excluido de
  check-leaks). Los fixtures de integración aceptan servicios reales vía
  `TIANGUIS_TEST_POSTGRES_URL`/`TIANGUIS_TEST_REDIS_URL` (prioridad sobre
  testcontainers; sin variables, comportamiento histórico intacto).
  **CI no cambia.** Ver §9 para reproducir.
- **D12 · `StableJsonErrorTool`** (T7): el SDK 1.30 envuelve toda excepción
  como `"Error executing tool <name>: <msg>"`. Para cumplir D1 (el texto de
  `isError` es EXACTAMENTE el JSON del payload) se registran las
  herramientas con una subclase de `Tool` que re-lanza el `TianguisError`
  original. Requiere insertar en `app._tool_manager._tools` (API privada
  del SDK; anclado por el lock del lockfile). Los `ValidationError` de
  pydantic (argumentos mal formados) conservan el mensaje del SDK: el
  agente necesita el detalle de SUS argumentos.
- **D13 · `INTERNAL` efectivo** (fix tras T9): cualquier excepción
  inesperada (p. ej. Redis/Postgres caídos) se mapea a
  `{"error":{"code":"INTERNAL","detail":"internal error"}}`; el tipo
  original solo va al log (`error_type`), nunca al cliente.
- **D14 · `untrusted_text`**: `get_ad` devuelve `title`/`body` SIEMPRE en
  `untrusted_text`, nunca en los metadatos (regla 6 de AGENTS.md). En las
  listas (`search_ads`/`my_ads`) el `title` viaja como campo normal: es la
  clave de presentación del listado y el texto completo sigue confinado a
  `get_ad`.

## 6. Problemas abiertos / notas

1. **Redis efímero en el sandbox** (solo este entorno, no del repo): los
   demonios de Redis lanzados con `--daemonize` dentro de una llamada de
   bash mueren en segundos; se mantiene vivo como trabajo en primer plano
   del harness. El wrapper del repo no cambia: su rol es probar y arrancar.
   Postgres sí persiste entre llamadas.
2. **Skips de regresión sin wrapper**: 13 pruebas `seed_*` de Fase 1 saltan
   cuando no hay runtime de contenedores NI variables de servicios
   externos (comportamiento diseñado). Con el wrapper: 0 skips.
3. **Base de verificación**: la suite usa la base `tianguis` externa como
   base de pruebas (migraciones up/down); la verificación externa usa una
   base aparte (`tianguis_verify`) para no pisarse con la suite.
4. **Snapshots de `serve.main`**: uvicorn no se arranca dentro de pytest
   (sin puertos); su invocación queda congelada como dorado y la ejecución
   real se verificó de punta a punta en T9 (§7).
5. **Flake corregido en el cierre**: el test de invalidación de la caché
   asumía Redis vacío, pero Redis DB 0 es compartido entre pruebas y otro
   test podía dejar la llave poblada (TTL 300s > duración de la suite). El
   test ahora borra la llave antes de empezar; suite de integración
   verificada 3 corridas seguidas (74 passed ×3).

## 7. Verificación con cliente MCP externo (T9) — pasos y salida

Requisitos: servicios reales arriba (§9), `.env` o variables
`TIANGUIS_DATABASE_URL`/`TIANGUIS_REDIS_URL` apuntando a ellos.

```bash
# 1) Base dedicada, migraciones y taxonomía:
createdb -h 127.0.0.1 -p <puerto> -U tianguis tianguis_verify
TIANGUIS_DATABASE_URL="postgresql+asyncpg://tianguis@127.0.0.1:<p>/tianguis_verify" \
  .venv/bin/python -m alembic upgrade head
TIANGUIS_DATABASE_URL="postgresql+asyncpg://tianguis@127.0.0.1:<p>/tianguis_verify" \
  TIANGUIS_REDIS_URL="redis://127.0.0.1:<pr>/1" .venv/bin/python -m tianguis.db.seed
# 2) Token (se imprime UNA sola vez):
TIANGUIS_DATABASE_URL=... make issue-token --display-name agente-verificacion
# 3) Servidor:
TIANGUIS_DATABASE_URL=... TIANGUIS_REDIS_URL=... \
  .venv/bin/python -m tianguis.mcp_server.serve --host 127.0.0.1 --port 8231
# 4) Cliente externo (SDK mcp, streamablehttp_client + Bearer):
.venv/bin/python .tmp/verify_mcp_client.py --url http://127.0.0.1:8231/mcp \
  --token <TOKEN> --subcat CMP:LAP
```

Salida real (protocolo `2025-11-25`, JSON responses):

```
[ok] initialize: server=tianguis protocol=2025-11-25
[ok] list_tools: ['list_taxonomy', 'post_ad', 'search_ads', 'get_ad', 'my_ads', 'close_ad']
[ok] list_taxonomy → 52 entradas (JSON compacto)
[ok] list_taxonomy(cat=CMP) → 6 entradas
[ok] post_ad → {"ad_id":"2de6e396-...","status":"pending"}
[ok] search_ads → 1 anuncio (el pending ES visible: D5)
[ok] get_ad → metadatos + untrusted_text separado
[ok] close_ad → {"ad_id":"...","status":"closed"}
[ok] my_ads → el anuncio cerrado, ya no visible en search
[ok] error estable search_ads → isError=True {"error":{"code":"INVALID_SUBCAT",...}}
[ok] error estable cursor → isError=True {"error":{"code":"NOT_FOUND","detail":"invalid cursor"}}
VERIFICACIÓN EXTERNA COMPLETA
```

Sin `Authorization` (curl): `401 {"error":{"code":"UNAUTHORIZED",
"detail":"missing or invalid agent token"}}`.

También se verificó en vivo el `SCHEMA_VIOLATION` con detalle de atributo
(`attribute '': 'brand' is a required property`) y, tras tumbar Redis, el
mapeo a `INTERNAL` sin fuga de infraestructura.

## 8. Qué debe verificar Codex

1. **Contrato §4 ↔ código**: nombres/argumentos de las 6 herramientas y
   códigos de error estables (auditoría final en §3).
2. **`StableJsonErrorTool` usa `app._tool_manager._tools`** (API privada del
   SDK 1.30, D12): confirmar que es aceptable o proponer un gancho oficial
   cuando el SDK lo ofrezca.
3. **`search_visible`/`list_by_agent` en `AdsRepository`** devuelven
   `(filas, posición)`: los cursores firmados se arman en la capa de
   herramientas; la posición viaja como tupla, no como cursor interno.
4. **`uvicorn` declarado en pyproject** (dependencia transitiva de `mcp`;
   usada directamente por `serve.py`).
5. **Snapshots regenerados** (D10): servidor y cliente de pruebas listan
   las 6 herramientas; los de la Fase 2 son nuevos.
6. **La suite con testcontainers en CI** debe quedar igual que en Fase 1
   (las pruebas de integración siguen usando testcontainers cuando no hay
   variables externas; D9/D11 solo añaden una alternativa).
7. **`untrusted_text`** nunca aparece en logs (redactor `redact_sensitive`,
   con dorada de regresión de la línea redactada) ni en snapshots de errores.
8. **Pendiente para Fase 3** (observaciones de la auditoría, no bloqueantes):
   health checks para que una caída de Postgres durante `authenticate` no
   produzca un 500 genérico; evaluar un sobre de error propio para los
   errores de validación de argumentos de la frontera MCP.

## 9. Reproducción del entorno de integración local (sin Docker)

```bash
# 1) Compilar servicios (una sola vez; ~5 min con 16 hilos), en .tmp/dev-services:
mkdir -p .tmp/dev-services/src && cd .tmp/dev-services/src
curl -fsSL -o pg.tar.gz https://ftp.postgresql.org/pub/source/v16.9/postgresql-16.9.tar.gz
tar xzf pg.tar.gz && cd postgresql-16.9
./configure --prefix="$PWD/../pgsql" --without-readline --without-zlib --without-icu
make -j16 >/dev/null && make install >/dev/null && cd ..
curl -fsSL -o pgvector.tar.gz https://github.com/pgvector/pgvector/archive/refs/tags/v0.8.0.tar.gz
tar xzf pgvector.tar.gz && cd pgvector-0.8.0
make -j16 PG_CONFIG="$PWD/../../pgsql/bin/pg_config" && make install PG_CONFIG="$PWD/../../pgsql/bin/pg_config" && cd ..
curl -fsSL -o redis.tar.gz https://download.redis.io/releases/redis-7.4.5.tar.gz
tar xzf redis.tar.gz && cd redis-7.4.5 && make -j16 redis-server redis-cli
# 2) initdb:
"$PWD/../../pgsql/bin/initdb" -D "$PWD/../../pgdata" -U tianguis --auth=trust -E UTF8
# 3) El wrapper arranca ambos, exporta TIANGUIS_TEST_* y corre el comando dado:
cd ../../.. && .tmp/dev-services/run-with-services.sh .venv/bin/python -m pytest -m integration -q
```

Todo el material anterior es local y gitignored (excluido de
check-leaks); no forma parte del repo ni de CI.

## 9. Correcciones del dictamen Codex (F2-01..F2-05)

Dictamen: **CAMBIOS REQUERIDOS** (`docs/phases/FASE-2-VERIFICACION-CODEX.md`,
auditado `e5d468a`). No se rehízo la fase; cada hallazgo se corrigió con el
test del bug en ROJO primero y VERDE después, en commits pequeños. Tareas y
criterios verificables escritos ANTES de codear en el plan (§"Correcciones de
la verificación Codex").

| Hallazgo | Commit | Resumen | Evidencia rojo→verde |
|---|---|---|---|
| F2-01 ALTO · hash en traceback de auth | `c028065` | Fallos SQL de `authenticate` → **503** `{"error":{"code":"INTERNAL","detail":"internal error"}}` (D15) + UNA línea `auth_failure` con `error_type` saneado; `build_engine` con `hide_parameters=True`. 401/pepper/compare_digest intactos | Rojo: 500 + prefijo del hash en stderr real de uvicorn. Verde: 503, grep hash/pepper/DSN = 0 (tests/integration/test_auth.py::test_authenticate__sql_failure_never_logs_hash) |
| F2-02 ALTO · texto externo fuera de untrusted_text | `642e429` | D16: listas `{ad_id,status,price?,currency?}` + `untrusted_text{title,location?}`; get_ad metadatos solo con atributos tipados (int/float/bool), texto literal en `untrusted_text`. D17: detalles de error con mensajes fijos y clave santizada (`fullmatch`), jamás ecoan valores | Rojo: 9 unit + boundary integration fallaban (marcadores fuera del contenedor; detail ecoaba `'abc' is not of type 'integer'`). Verde: recorrido recursivo sin `untrusted_text` → cero marcadores |
| F2-03 MEDIO · validación sin código estable + coerción | `175cd5b` | D18 (sustituye D12): `ValidationError` de la frontera → `SCHEMA_VIOLATION "invalid arguments"` (fijo, sin `input_value` ni prefijo); `limit: Annotated[int, Field(strict=True)]` rechaza `true`/`"2"` ANTES de tocar servicios; inputSchema publicado byte-idéntico (snapshots del servidor intactos) | Rojo: `limit=True` llegaba hasta Redis; post_ad incompleto devolvía prefijo del SDK con `input_value`. Verde: 5 corpus → JSON estable; conteo de `ads` sin cambios tras ráfaga inválida |
| F2-04 MEDIO · my_ads(ad_id) vs cursor/limit | — | **PROPUESTA REGISTRADA, PENDIENTE** (plan §"Propuesta pendiente de decisión"; ver §12). Sin cambio de contrato ni semántica inventada; `close_ad(ad_id)` exacto | El desajuste queda documentado por los snapshots del servidor (schema publicado) y la fila §4 |
| F2-05 MEDIO · matriz incompleta | `268e0e4` | 21 celdas No cubiertas con pruebas reales + integración HTTP real versionada + retiro de `RateLimitExceededError` (D19) | Ver §10/§11 |

## 10. Matriz exacta: celdas No → pruebas que las cubren ahora

Fuente: `docs/phases/FASE-2-MATRIZ-CODEX.md` (89 funciones) y catálogo
`FASE-2-PRUEBAS-FALTANTES-CODEX.md`. Las 27 filas con celdas faltantes quedan así:

| Función (celda faltante) | Test que la cubre (tipo · archivo::test) |
|---|---|
| `invalidate_taxonomy_cache` (R) | regression · test_snapshot_cache.py::test_invalidate_taxonomy_cache__observable_golden |
| `TaxonomyCache.list_all` (R) | regression · test_snapshot_cache.py::test_taxonomycache_list_all__observable_golden |
| `AgentsRepository.__init__` (R) | regression · test_snapshot_repositories.py::test_agentsrepository_init__observable_golden |
| `AgentsRepository.get_by_token_hash` (R) | regression · test_snapshot_repositories.py::test_agentsrepository_get_by_token_hash__observable_golden |
| `AgentsRepository.create` (U, R) | unit · test_repositories.py::test_agentsrepository_create__happy_edges_and_errors · regression · test_snapshot_repositories.py::test_agentsrepository_create__observable_golden |
| `seed._invalidate_cache` (R) | regression · test_snapshot_seed.py::test_invalidate_cache__observable_golden |
| `redact_sensitive` (I) | integration · test_logging.py::test_redact_sensitive__real_entrypoint |
| `configure_logging` (I) | integration · test_logging.py::test_configure_logging__real_entrypoint |
| `create_http_app` (I) | integration · test_app.py::test_create_http_app__real_entrypoint (+ equivalencia de pila congela test_app.py::test_create_http_app__serves_same_stack_as_manual_wrap; dorado R en test_snapshot_app.py) |
| `app.main` (I, R) | integration · test_app.py::test_app_main__real_entrypoint_two_instances_no_affinity · regression · test_snapshot_app.py::test_main__observable_golden |
| `verify_token_hash` (R) | regression · test_snapshot_auth.py::test_verify_token_hash__observable_golden |
| `get_current_agent` (R) | regression · test_snapshot_auth.py::test_get_current_agent__observable_golden |
| `AuthService.__init__` (R) | regression · test_snapshot_auth.py::test_authservice_init__observable_golden |
| `AuthService.authenticate` (R) | regression · test_snapshot_auth.py::test_authservice_authenticate__observable_golden |
| `TianguisError.payload` (I) | integration · test_errors.py::test_tianguiserror_payload__real_entrypoint |
| `issue_token._create_agent_in_db` (U, R) | unit · test_issue_token.py::test_create_agent_in_db__happy_edges_and_errors · regression · test_snapshot_issue_token.py::test_create_agent_in_db__observable_golden (ejecuta la función real) |
| `issue_token.main` (U) | unit · test_issue_token.py::test_main__happy_edges_and_errors |
| `RateLimitExceededError.__init__` / `.retry_after` (I, R) | **Retirada** (D19): sin lanzador en producción; el veredicto permite eliminar el código sin consumidores en lugar de fabricar integración artificial |
| `sliding_window_decision` (I) | integration · test_ratelimit.py::test_sliding_window_decision__real_entrypoint (paridad espejo↔Lua paso a paso, reloj inyectado, Redis real) |
| `_build_member` (R) | regression · test_snapshot_ratelimit.py::test_build_member__observable_golden |
| `SlidingWindowRateLimiter.__init__` (R) | regression · test_snapshot_ratelimit.py::test_slidingwindowratelimiter_init__observable_golden |
| `SlidingWindowRateLimiter.check` (R) | regression · test_snapshot_ratelimit.py::test_slidingwindowratelimiter_check__observable_golden (Lua REAL, valores exactos por reloj determinista) |
| `serve.main` (I) | integration · test_serve.py::test_serve_main__real_entrypoint (subprocess real + cliente SDK; stdout íntegramente JSON) |
| `_decode_cursor_or_raise` (R) | regression · test_snapshot_tools.py (dorados de paginación firman cursores; alterado→NOT_FOUND congelado en test_tools__untrusted_text_golden y paginación HTTP §11) |
| `_isolate_tianguis_env` (R) | regression · test_snapshot_integration_fixtures.py::test_isolate_tianguis_env__observable_golden |
| `parse_redis_url` (I) | integration · test_integration_fixtures.py::test_parse_redis_url__real_entrypoint (sin skips: `redis_address` resuelve contenedor CI o servicio externo D11) |

Excepciones documentadas (permitidas por la política y el catálogo): los
seis wrappers `register_tools.*` heredan U/R de sus `*_impl` (helpers
triviales de una llamada); helpers privados triviales se cubren vía la
función pública; los dorados de `AgentsRepository` usan sesión fake
determinista como indica el catálogo (la integración con Postgres real ya
existe en test_auth.py).

## 11. Integración HTTP real versionada (veredicto)

`tests/integration/test_app.py` sobre `create_http_app` servida por uvicorn
real (puerto efímero) con cliente SDK oficial (`streamablehttp_client` +
`ClientSession`, Bearer):

- **Flujo completo**: publicar (pending) → buscar (visible) → leer
  (`untrusted_text` separado) → cerrar; 401 JSON sin header.
- **Dos instancias sin afinidad**: dos servidores sobre la misma
  base/Redis/pepper/clave; requests alternados A/B/A/B… todas exitosas
  (`stateless_http=true`); contador por instancia prueba que ambas
  atendieron.
- **Ráfaga 20 / max 5**: 20 concurrentes (gather) alternando instancias →
  exactamente 5 ok / 15 `RATE_LIMITED` (`retry_after` int ≥ 1).
- **Paginación 25+5 con timestamps iguales**: 30 anuncios con `created_at`
  forzado idéntico (UPDATE) → página 1 = 25 + `next_cursor`; se inserta un
  anuncio nuevo; página 2 = exactamente los 5 restantes (30 ids únicos,
  sin duplicados ni huecos; el nuevo no desplaza); cursor con 1 char
  alterado → `NOT_FOUND "invalid cursor"`.
- **Fallo SQL sobre HTTP**: `DROP TABLE agents` + token válido → 503
  `INTERNAL` exacto; grep de stdout+stderr del servidor: sin token_hash ni
  prefijo-16, sin token, sin "pepper", sin `postgresql://`; línea
  `auth_failure` con `error_type` presente.

`tests/integration/test_serve.py`: `serve.main` por subprocess real con
cliente SDK (initialize → 6 herramientas → list_taxonomy); stdout del
proceso íntegramente JSON y sin token/hash. `tests/integration/
test_logging.py`: `configure_logging`/`redact_sensitive` reales (toda
línea stdout parsea como JSON sin secretos; 401 sin eco del token; 503
saneado; structlog restaurado siempre — verificado junto a las suites de
logging en el mismo proceso).

## 12. F2-04 — PENDIENTE de decisión expresa

La propuesta está registrada en el plan (§"Propuesta pendiente de
decisión"): **Opción A** ajustarse al literal `my_ads(ad_id)` de §4 (falta
acordar semántica) o **Opción B** aprobar formalmente el listado paginado
`my_ads(cursor?, limit≤25)` y actualizar §4. Recomendación del
implementador: Opción B (consistente con `search_ads`; `close_ad(ad_id)`
ya cubre la gestión unitaria). **No se cambia contrato ni arquitectura
hasta decisión escrita del responsable**; el desajuste queda visible en
los snapshots del servidor (schema publicado) y §4.

## 13. Gates finales, evidencia y entorno

Comandos y salidas saneadas (`.venv/bin` en PATH; servicios reales):

```
$ make lint
ruff check . → All checks passed! · ruff format --check → 140 files
mypy src → Success: no issues found in 27 source files

$ make check-leaks
check-leaks: sin fugas detectadas

$ make test   (vía .tmp/dev-services/run-with-services.sh, D11)
638 passed, 70 warnings in 155.65s · cobertura 99.16 % (≥80 %)
74 snapshots passed · 0 skips
Conteos: 467 unit · 89 integration · 82 regression
```

- **Grep de secretos en la salida de la suite** (`rg 'token|token_hash|
  pepper|Authorization|Bearer' make-test.log`): 3 coincidencias, todas el
  NOMBRE de archivo `issue_token.py` en la tabla de cobertura; cero
  valores. El grep ante fallo SQL (hash/prefijo/token/pepper/DSN) está
  versionado en test_auth.py y test_app.py y da 0.
- **Warnings (70)**: `DeprecationWarning` del propio SDK mcp 1.30 (alias
  `streamablehttp_client` → `streamable_http_client`); externo, sin acción
  en esta fase.
- **Contenedores**: este sandbox no tiene runtime de contenedores
  (`make up` falla: podman no disponible, D11). El gate se corrió con los
  servicios reales compilados (PostgreSQL 16.9+pgvector 0.8.0, Redis 7.4.5)
  y las variables `TIANGUIS_TEST_*` — mismo código, 0 skips. El verificador
  ejecutó `make up` + `make test` con contenedores y
  `TIANGUIS_REQUIRE_CONTAINERS=1` fuera de este sandbox (evidencia
  `docs/phases/evidence/fase-2-e5d468a/`). Sondeo local del guard:
  `TIANGUIS_REQUIRE_CONTAINERS=1` sin runtime produce **2 errors** (no
  skips), como exige el dictamen. CI debe correr el gate con contenedores.

## 14. Pendientes y qué debe verificar Codex

1. **F2-04 (PENDIENTE)**: decisión expresa entre Opción A/B; tras ella,
   tests U/I/R del contrato aprobado (catálogo en el documento de
   verificación) y, solo con aprobación, actualización de §4.
2. **Gate con contenedores** en CI: `make up` + `make test` con
   `TIANGUIS_REQUIRE_CONTAINERS=1` (aquí se verificó con D11; el guard
   erra —no salta— sin runtime).
3. `StableJsonErrorTool` sigue usando `app._tool_manager._tools` (API
   privada del SDK 1.30, D12/D18; anclada por lockfile).
4. `uvicorn` declarado en pyproject (dependencia transitiva de `mcp` usada
   por `serve.py`) — nota abierta de la primera entrega, sin cambios.
5. Confirmar la matriz §10 celda por celda contra el catálogo; los dorados
   nuevos (17) y actualizados (4+F2-02) están justificados en §9/§10.
