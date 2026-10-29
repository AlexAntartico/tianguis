# FASE 2 — PLAN: servidor MCP funcional con herramientas núcleo

> Fuente de verdad: `docs/ARCHITECTURE.md` (§4 contrato, §5 datos, §8 estructura)
> y `AGENTS.md` (reglas y política de pruebas §7). Rama: `fase-2`.

## Objetivo

Servidor MCP (FastMCP, Streamable HTTP, sin estado en memoria) con las
herramientas núcleo de §4 para la Fase 2 (`list_taxonomy`, `post_ad`,
`search_ads`, `get_ad`, `my_ads`, `close_ad`), autenticación por token de
agente, rate limit por token en Redis y errores con códigos estables.
No se modifica el contrato §4 ni el esquema de datos de la Fase 1.

## Decisiones de diseño (fijadas antes de codear)

- **D1 · Errores:** toda herramienta devuelve errores como
  `isError=true` con contenido JSON compacto y estable
  `{"error":{"code":"<CÓDIGO>","detail":"<mensaje corto>"}}` vía
  `ToolError` del SDK. Nunca stack traces ni texto libre de excepciones.
  Códigos de la fase: `INVALID_CAT`, `INVALID_SUBCAT`, `SCHEMA_VIOLATION`,
  `RATE_LIMITED`, `UNAUTHORIZED`, `FORBIDDEN`, `NOT_FOUND`.
- **D2 · Auth:** token opaco `secrets.token_urlsafe(32)`; se guarda solo
  `token_hash = sha256(pepper + ":" + token)` (hex) en `agents.token_hash`
  (columna existente; sin cambios de esquema). Comparación con
  `hmac.compare_digest`. Pepper desde `TIANGUIS_TOKEN_PEPPER`. El middleware
  ASGI (no `BaseHTTPMiddleware`, para que las contextvars propaguen) valida
  `Authorization: Bearer <token>` y responde 401 con el JSON de error
  `UNAUTHORIZED` si falta o no coincide. El agente autenticado viaja en una
  `ContextVar`; las herramientas lo leen con `require_agent()`.
- **D3 · Rate limit:** ventana deslizante por `agent_id` sobre ZSET de Redis
  con script Lua atómico (ZREMRANGEBYSCORE + ZCARD + ZADD + PEXPIRE).
  Configurable: `TIANGUIS_RATE_LIMIT_MAX` (default 60) y
  `TIANGUIS_RATE_LIMIT_WINDOW_SECONDS` (default 60). Al exceder,
  `RATE_LIMITED` con `retry_after`. La verificación ocurre en la capa de
  herramientas (antes de la lógica de negocio), reloj inyectable para pruebas.
- **D4 · Cursores:** opacos y firmados (HMAC-SHA256 con
  `TIANGUIS_CURSOR_SECRET`); envoltorio firmado del cursor keyset interno de
  `db/repositories.py` (que no se cambia). Cursor alterado o malformado se
  responde `NOT_FOUND` (no existe código dedicado en la lista de la fase).
- **D5 · `search_ads`:** filtros `filters` solo de igualdad exacta sobre claves
  de primer nivel de `attributes` (contención JSONB). Visible: anuncios con
  estado `pending` o `live` (en la Fase 2 no hay worker; el estado se revisa
  en la Fase 3). `limit` por defecto 25, máximo 25.
- **D6 · Respuestas compactas:** serializador propio que omite claves con
  valor `None`, cadenas vacías, listas vacías y diccionarios vacíos
  (recursivo). Ninguna respuesta incluye campos vacíos.
- **D7 · Caché de taxonomía:** un documento JSON por versión
  (`tianguis:taxonomy:v1`, TTL `TIANGUIS_TAXONOMY_CACHE_TTL_SECONDS`,
  default 300) leído por `list_taxonomy` con *read-through* desde Postgres.
  `make seed` invalida la llave tras el commit.
- **D8 · Logs:** `structlog` configurado en la fábrica del servidor; eventos
  JSON con `agent_id`, herramienta y resultado, sin tokens, hashes ni
  `untrusted_text` (prueba de regresión que lo verifica).
- **D9 · Infra de pruebas:** en entornos sin runtime de contenedores, los
  fixtures de integración aceptan `TIANGUIS_TEST_POSTGRES_URL` /
  `TIANGUIS_TEST_REDIS_URL` (servicios reales) como respaldo; sin esas
  variables se conserva el comportamiento actual (skip fuera de CI).
  CI no cambia (testcontainers con `TIANGUIS_REQUIRE_CONTAINERS=1`).
- **D10 · Snapshots existentes:** se actualizan con justificación los
  afectados por novedades de la fase (metadatos del servidor con las
  herramientas nuevas, configuración con campos nuevos).

## Tareas, delegación y commits

| # | Tarea | Responsable | Commit |
|---|---|---|---|
| T0 | Rama + este plan | Lead | `docs: plan de la Fase 2` |
| T1 | Servicios reales locales (Postgres 16 + pgvector, Redis 7) y respaldo de fixtures (D9) | Lead | `test: respaldo de servicios reales sin runtime de contenedores` |
| T2 | Config de la fase (pepper, rate limit, cursores, caché, logs) + `.env.example` + dependencia `structlog` | Lead | `feat: configuración de entorno de la Fase 2` |
| T3 | Codificador/decodificador de cursores firmados (D4) | `ask_mimo26pro` (tarea acotada) | incluido en T7 |
| T4 | `auth.py` (hash, middleware, contexto), repositorio de agentes, CLI `issue-token`, `make issue-token` | `ask_glm53` | `feat: autenticación de agentes por token Bearer` |
| T5 | `ratelimit.py` (Lua deslizante, reloj inyectable) | `ask_glm53` | `feat: rate limit por token con ventana deslizante en Redis` |
| T6 | `caching.py` (caché de taxonomía) + invalidación en el seed (D7) | Lead | `feat: caché de taxonomía en Redis con invalidación al sembrar` |
| T7 | `errors.py`, `tools.py` (6 herramientas), `app.py` (fábrica con middleware, registro y logging), `logging.py`, integración con T3–T6, snapshots actualizados | `ask_glm53` (implementación) + Lead (integración) | `feat: herramientas MCP núcleo de la Fase 2` |
| T8 | Auditoría de coherencia §4 ↔ código ↔ snapshots | `ask_kimik3` | hallazgos al reporte; fixes en `fix:` propios |
| T9 | Verificación externa (cliente MCP sobre HTTP real con token: publicar, buscar, leer) + `FASE-2-REPORT.md` | Lead | `docs: reporte de la Fase 2` |

## Criterios de aceptación verificables (por tarea)

- **T1:** con los servicios locales levantados,
  `pytest -m integration` corre sin skips contra Postgres real (migración
  `0001` aplicada, extensión `vector` instalable) y Redis real (`PING` ok).
- **T2:** `make lint` verde; unit test cubre defaults y lectura de cada
  variable nueva; snapshot de configuración actualizado y sin secretos.
- **T3 (cursores):** ida y vuelta exacta; cursor alterado (firma inválida,
  base64 corrupto, JSON inválido, UUID inválido) lanza error; nunca dos
  cursores distintos decodifican a la misma posición.
- **T4 (auth):** token correcto autentica; ausente/incorrecto → `UNAUTHORIZED`
  (401 en HTTP, payload D1); `issue-token` imprime el token una sola vez y
  guarda solo `token_hash`; comparación en tiempo constante; el hash del
  mismo token cambia si cambia el pepper.
- **T5 (rate limit):** con `max=N`, la llamada N es permitida y la N+1
  responde `RATE_LIMITED` con `retry_after` ≤ ventana; la ventana desliza
  (una llamada vieja expira); ráfagas concurrentes no exceden N (atomicidad
  Lua); reloj simulado en unit tests.
- **T6 (caché):** primera lectura consulta Postgres y llena Redis; la segunda
  no toca Postgres (observado con contador de sesiones); `make seed` borra la
  llave; TTL configurable.
- **T7 (herramientas):**
  - `list_taxonomy` sin `cat` devuelve las 52 claves de la Fase 1; con `cat`
    solo sus hijas; `INVALID_CAT` si no existe.
  - `post_ad` valida `CAT:SUB` (`INVALID_SUBCAT`), existencia
    (`NOT_FOUND`), `attr_schema` (`SCHEMA_VIOLATION`), guarda `pending`
    y devuelve `ad_id`.
  - `search_ads` pagina completo sin duplicados ni huecos con límite 2,
    `limit>25` → `SCHEMA_VIOLATION`, cursor firmado en `next_cursor`,
    filtros exactos sobre `attributes`.
  - `get_ad` devuelve metadatos y `untrusted_text` separado.
  - `my_ads` lista solo los propios.
  - `close_ad` de otro agente → `FORBIDDEN`; del dueño → `status=closed`.
  - Ninguna respuesta tiene campos vacíos (D6); ningún stack trace sale al
    cliente; logs sin tokens/hashes/`untrusted_text`.
- **T8:** auditoría sin discrepancias contrato ↔ código ↔ snapshots.
- **T9:** cliente MCP externo sobre HTTP real conecta, publica, busca y lee
  con un token emitido; pasos reproducibles en el reporte.

## Política de pruebas (obligatoria, por función)

Toda función nueva o modificada llega con **unit + integration + regression**
en el mismo commit (matriz función × prueba en el reporte). Cobertura ≥ 80%
en `domain/` y `mcp_server/` (hoy 100%; se conserva como meta). Cero skips
en `make test`. Snapshots congelados: solo se actualizan con justificación
escrita (D10 cubre los de esta fase).

## Límites explícitos de la fase

- No se toca: contrato §4 (`search_categories`, `reply_to_ad`, `inbox`
  quedan para fases 3–4), esquema de datos/migraciones, `.gitlab-ci.yml`,
  `CODEOWNERS`, `tests/integration/mcp_test_client.py` (solo se usa).
- Sin secretos en código; `.env.example` documenta cada variable nueva.
- Si una decisión de diseño requiriera cambiar §4 o el esquema: escribir la
  propuesta y detenerse (regla 5).

## Correcciones de la verificación Codex (F2-01 a F2-05)

Dictamen: CAMBIOS REQUERIDOS (`docs/phases/FASE-2-VERIFICACION-CODEX.md`,
SHA auditado `e5d468a`). No se rehace la fase; se corrige por hallazgo con
tests rojos primero (el test del bug falla antes y pasa después). Archivos
permitidos e interfaces: los indicados por cada hallazgo en el documento de
verificación. Sin cambios de esquema DB, CI, dependencias ni contrato salvo
decisión expresa (F2-04).

### F2-01 · Sanitización de fallos SQL en authenticate (ALTO)

- **Cambio:** `BearerAuthMiddleware` captura fallos de infraestructura de
  `AuthService.authenticate` y responde **503** con el sobre estable
  `{"error":{"code":"INTERNAL","detail":"internal error"}}` (decisión D15:
  503 señala infraestructura transitoria; no finge token inválido con 401).
  Log: solo `error_type` saneado; nunca excepción, DSN, params ni hash.
  Defensa adicional: `build_engine` con `hide_parameters=True` (aunque el
  middleware ya no deja escapar el traceback).
- **Se conserva:** Bearer, `hash_token` (SHA-256 + pepper),
  `hmac.compare_digest`, 401 UNAUTHORIZED para credenciales inválidas.
- **Criterios verificables:**
  1. Unit: authenticate que lanza excepción con hash/DSN sintéticos →
     respuesta estable sin reflejarlos; app no invocada; contexto restaurado.
  2. Integration: HTTP real (uvicorn, puerto efímero) + Postgres real sin
     tabla `agents` + token sintético → 503 controlado; grep de
     token/hash/pepper en stdout/stderr del servidor = 0; borde: credencial
     inválida sigue dando 401.
  3. Regression: dorado de respuesta (503 + JSON) y de la línea de log
     permitida (code/error_type, sin SQL/params/traceback).
  4. Evidencia de bug: el test 2 falla en `e5d468a` (500 + traceback con
     el hash en el log) y pasa tras el fix.

### F2-02 · Texto externo confinado a untrusted_text (ALTO)

- **Cambio (decisión D16):** TODO texto libre proveniente del agente viaja
  SOLO dentro de `untrusted_text`, en `get_ad`, `search_ads`, `my_ads` y
  errores:
  - Listas (`_ad_summary`): `{ad_id,status,price?,currency?}` +
    `untrusted_text:{title,location?}` (sin campos vacíos, D6).
  - `get_ad`: metadatos con escalares tipados generados/validados por el
    servidor (`ad_id,subcat,status,price,currency,created_at` y atributos
    NO textuales: números/booleanos); `untrusted_text` lleva
    `{title,body,location?,attributes?}` donde `attributes` contiene los
    atributos con valor texto/lista/dict — literales como datos, sin
    interpretar ni reescribir.
  - `currency` queda como metadato: no es texto libre (validado
    `^[A-Z]{3}$`); `price` es numérico; `subcat` es clave validada.
  - Errores (D17): el detail de `_validate_attributes` nunca ecoa valores;
    la clave solo se muestra si cumple `^[A-Za-z0-9_]{1,64}$`, si no,
    `<invalid-key>`; mensajes fijos por tipo de validador (required/type/
    minimum/…) con salto seguro "invalid value".
- **Criterios verificables:**
  1. Unit: `_ad_summary` con título/location-instrucciones y atributos
     anidados → texto solo bajo `untrusted_text`; 0/false conservados.
  2. Integration: publicación real con marcadores únicos en cada string
     externo (title, body, location, brand, condition, clave de atributo);
     recorrido recursivo de respuestas de las 6 herramientas y errores:
     ningún marcador fuera de `untrusted_text`.
  3. Regression: dorados con corpus fijo (instrucciones/Unicode/escapes)
     que congelan la separación y el texto literal.
  4. Snapshots actualizados con justificación (cambia la forma de salida;
     D16/D17 en reporte).

### F2-03 · Validación de argumentos MCP estable y estricta (MEDIO)

- **Cambio (decisión D18, sustituye a D12):** `StableJsonErrorTool` mapea
  la `ValidationError` de pydantic (frontera del SDK) a
  `TianguisError(SCHEMA_VIOLATION, "invalid arguments")` — detalle fijo,
  sin eco de `input_value` ni prefijo del SDK. `limit` se declara
  estricto (`Annotated[int, Field(strict=True)]`) en `search_ads`/`my_ads`:
  `true` y `"2"` se rechazan en la frontera (antes se coercionaban a 1/2).
  Los errores de negocio conservan su JSON exacto; nada se convierte
  indiscriminadamente a INTERNAL.
- **Criterios verificables:**
  1. Unit: falta requerido / tipo incorrecto / bool como limit → JSON
     SCHEMA_VIOLATION sin prefijo ni `input_value`; errores de negocio
     preservados.
  2. Integration sobre HTTP/MCP real: post_ad incompleto; subcat objeto;
     limit=true, "2", 0, 26 → isError con código estable; limit 1 y 25
     válidos; ningún request inválido escribe en DB.
  3. Regression: dorados compactos del corpus de argumentos inválidos,
     sin texto externo ni URLs del SDK.
  4. Evidencia de bug: en `e5d468a`, limit=true devuelve éxito (coerción
     a 1) y post_ad incompleto devuelve el prefijo del SDK.

### F2-04 · Propuesta my_ads: ad_id (§4) vs cursor/limit (implementado) (MEDIO)

- **No se cambia contrato ni se inventa semántica.** Propuesta registrada
  (ver sección "Propuesta pendiente de decisión" abajo y reporte):
  - Opción A (ajustarse al literal): `my_ads(ad_id)` devuelve/muta el
    anuncio propio identificado (detalle a acordar: ¿un solo anuncio?
    ¿transiciones?). Costo: sin listado paginado en §4 hasta nueva
    decisión; requiere actualizar tests/snapshots y arquitectura de
    comportamiento observable.
  - Opción B (aprobar lo implementado): formalizar
    `my_ads(cursor?, limit=25)` como listado propio paginado y actualizar
    §4 con decisión escrita del responsable.
  - Recomendación del implementador: **Opción B** (coherente con
    `search_ads`; `close_ad(ad_id)` ya cubre la gestión unitaria), pero
    REQUIERE decisión expresa; hasta entonces el reporte declara la
    discrepancia como PENDIENTE y `close_ad` permanece exacto.
- **Test que reproduce el desajuste (permitido antes de decisión):** el
  schema publicado de `my_ads` expone `{cursor,limit}` y no `ad_id`
  (congelado en los snapshots del servidor); se registra sin convertirlo
  en contrato.

### F2-05 · Matriz de pruebas completa (MEDIO)

- **Cambio:** completar TODAS las celdas No de
  `docs/phases/FASE-2-MATRIZ-CODEX.md` con pruebas reales del tipo
  adecuado, según el catálogo `FASE-2-PRUEBAS-FALTANTES-CODEX.md`. Un fake
  de la función auditada, un espejo del Lua o evidencia manual no
  sustituyen su prueba; los fakes de dependencias sí se permiten donde el
  catálogo lo indica. Incluye la **integración HTTP real versionada** con
  cliente SDK (`create_http_app`/`serve.main`/`configure_logging`):
  publicar/buscar/leer/cerrar; dos instancias uvicorn sin afinidad; ráfaga
  20/max5; páginas 25+5 con timestamps iguales y nueva inserción entre
  páginas (sin duplicados ni huecos); cursor alterado → NOT_FOUND.
- **Criterios verificables:**
  1. Cada fila No de la matriz tiene referencia a un test ejecutado del
     tipo correcto, con afirmaciones de comportamiento.
  2. `sliding_window_decision`: integración de paridad espejo↔Lua real con
     reloj inyectado.
  3. `make test` verde, 0 skips, cobertura ≥ 80%; conteos por tipo en el
     reporte; greps de secretos en logs (normal y fallo SQL) sin imprimir
     los valores.
  4. Reporte reescrito con matriz exacta y límites documentados.

### Orden y commits

F2-01 → F2-02 → F2-03 (secuencia; F2-02/F2-03 comparten archivos), luego
F2-05 en dos frentes de archivos disjuntos. Un commit pequeño por hallazgo
con sus tres tipos de prueba. F2-04 es documento + reporte (pendiente de
decisión expresa). El gate final corre `make lint`, `make check-leaks` y
`make test`; en este sandbox sin runtime de contenedores se ejecuta con los
servicios reales compilados (D11) y se documenta; con runtime disponible
(CI) debe correrse `make up` + `TIANGUIS_REQUIRE_CONTAINERS=1`.

## Propuesta pendiente de decisión (F2-04)

**Discrepancia:** `docs/ARCHITECTURE.md` §4 fija `my_ads / close_ad | ad_id`;
la implementación de la Fase 2 publica `my_ads(cursor?, limit=25)` (listado
propio paginado, snapshots `test_snapshot_mcp_server`). El reporte de fase
lo justificó como interpretación (D14); el veredicto requiere decisión
expresa del responsable antes de cambiar contrato o semántica.

**Opciones:**

- **A. Ajuste al literal §4:** `my_ads(ad_id)` — devolver el detalle/estado
  del anuncio propio identificado. Debe acordarse qué significa "gestión"
  para un solo `ad_id` (¿lectura? ¿transición?) y cómo lista el agente sus
  anuncios (¿solo paginando search_ads con filtro propio? hoy no existe).
- **B. Aprobar el listado paginado:** formalizar `my_ads(cursor?, limit≤25)`
  como "listado de los propios anuncios para gestionarlos (get/close)" y
  actualizar §4 con esa decisión escrita. `close_ad(ad_id)` no cambia.

**Recomendación del implementador:** Opción B — es la única que conserva un
listado gestionable sin herramientas nuevas y es consistente con
`search_ads`; `close_ad` ya cubre la operación sobre un anuncio concreto.

**Estado:** PENDIENTE de decisión expresa. Mientras tanto no se modifica
`docs/ARCHITECTURE.md`, ni el contrato publicado, ni se inventa semántica
para `ad_id` en `my_ads`. Tras la decisión: tests unit/integration/regression
del contrato aprobado (catálogo en el documento de verificación).

## Revisión e implementación con subagentes sobre 4322929

- Contrastar las correcciones existentes F2-01..F2-05 con la auditoría, sin
  rehacer cambios correctos ni contar los resultados antiguos como evidencia nueva.
- F2-01: investigación independiente del límite de auth/logging, prueba del fallo
  SQL y control válido; corregir solo huecos confirmados con unit/integration/regression.
- F2-02: revisar separación recursiva del texto externo; completar casos borde
  y preservar representación/valores autorizados, con los tres tipos de prueba.
- F2-03: revisar frontera MCP, argumentos estrictos y errores estables; completar
  huecos confirmados después de F2-02 para evitar ediciones simultáneas de tools.py.
- F2-04: documentar y aplicar solo la decisión expresa del usuario sobre my_ads;
  mientras llega, mantener la discrepancia como pendiente, sin alterar arquitectura.
- F2-05: revisar cada celda de la matriz y completar pruebas en archivos propios;
  actualizar matriz con evidencia real y excepciones justificadas, no solo cobertura.
- Revisión final del responsable: diff, make up, make lint, make check-leaks y
  make test con contenedores reales, cero skips, flujo HTTP y concurrencia.
- Aceptación: cada hallazgo corregido tiene reproducción/controles verificables;
  reporte final sin afirmaciones históricas contradictorias y resultados del HEAD
  realmente revisado. No merge ni Fase 3.
