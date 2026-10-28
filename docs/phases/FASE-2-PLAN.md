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
