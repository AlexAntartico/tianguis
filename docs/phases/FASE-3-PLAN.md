# FASE 3 — PLAN: worker de moderación (Jev + DeepSeek Flash), cola Redis Streams, saneamiento Unicode, visibilidad y secretos

> Fuente de verdad: `docs/ARCHITECTURE.md` (§4 contrato MCP, §5 modelo de datos, §6 flujos, §8 estructura)
> y `AGENTS.md` (reglas §6 y política de pruebas obligatoria §7).
> Rama: `fase-3` (creada desde `main`).

## Objetivo

Implementar el pipeline completo de moderación asíncrona de anuncios sobre Redis Streams
(con consumer group, reintentos con backoff, idempotencia y dead-letter stream),
clientes LLM detrás de protocolos (`JevClient` para filtro antiinyección fragmentado y
`DeepSeekFlashClient` como segundo juez y verificador de subcategoría con salida estructurada),
auditoría completa en `moderation_log`, saneamiento Unicode NFKC en `post_ad` (F-04),
reversión de la decisión temporal D5 con aislamiento de visibilidad a nivel de repositorio (F-03),
validación estricta de secretos por entorno en `Settings` (F-02), calibración sobre
`deepset/prompt-injections` + corpus propio, pruebas de seguridad (`tests/security/`) y
corrección de instrucciones de seguridad en `SECURITY.md` y plantillas.

## Cambios de esquema y contrato aprobados para la Fase 3

El dueño del proyecto aprobó explícitamente únicamente los siguientes tres cambios:

1. **Estado `quarantine` en `ads.status`:**
   - Se añade `"quarantine"` a `AD_STATUSES` (`("pending", "live", "quarantine", "rejected", "closed")`)
     y al `CHECK` `ck_ads_status` de `ads` mediante la migración Alembic `0003_moderation_phase3`
     (con `upgrade()` y `downgrade()` completos).
2. **Evolución de `moderation_log`:**
   - La tabla `moderation_log` creada en `0001` (`id`, `object_type`, `object_id`, `verdict`,
     `confidence`, `model`, `created_at`) se extiende en la migración `0003_moderation_phase3`
     conservando la compatibilidad con objetos futuros de Fase 4 (`messages`) y añadiendo:
     - `ad_id` (`UUID`, nullable, FK `ads.id` sin `ON DELETE CASCADE`): vínculo directo para anuncios.
     - `stage` (`VARCHAR(32)`, NOT NULL, default `'unknown'`): etapa del pipeline (`jev_injection`,
       `flash_second_judge`, `flash_classifier`, `budget_guard`).
     - `latency_ms` (`INTEGER`, NOT NULL, default `0`): latencia observada de la etapa en milisegundos.
     - `event_id` (`VARCHAR(64)`, nullable): identificador del evento de Redis Streams para trazabilidad
       e idempotencia.
     - `suggested_subcat` (`VARCHAR(7)`, nullable): subcategoría destino cuando el clasificador reclasifica.
     - Índices: `ix_moderation_log_ad_id (ad_id)`, `ix_moderation_log_object_created (object_type, object_id, created_at DESC)`
       y el índice único parcial `ix_moderation_log_event_stage (event_id, stage) WHERE event_id IS NOT NULL`
       que refuerza la idempotencia a nivel de PostgreSQL.
3. **Reversión de D5 y visibilidad (hallazgo F-03):**
   - `search_ads` (`AdsRepository.search_visible`) deja de exponer anuncios `pending` y muestra
     exclusivamente anuncios con `status = 'live'`.
   - `get_ad` (`AdsRepository.get_visible(ad_id, viewer_id)`) devuelve un anuncio si y solo si
     `status = 'live'` o `agent_id = viewer_id` (el dueño ve los suyos en cualquier estado:
     `pending`, `live`, `quarantine`, `rejected`, `closed`). Para otro agente, cualquier estado
     distinto de `live` responde `NOT_FOUND` (`{"error":{"code":"NOT_FOUND","detail":"ad not found"}}`),
     byte por byte idéntico a un anuncio inexistente (sin oráculo de existencia).
   - Se actualizan las descripciones de las herramientas MCP (`search_ads`, `get_ad`, `post_ad`)
     y `docs/ARCHITECTURE.md` §4, §5 y §6.

No se realiza ningún otro cambio de contrato ni de esquema.

## Decisiones de diseño (fijadas antes de codear)

- **D3-1 · Payload de Redis Streams sin texto no confiable:** el evento `ad.created` contiene solo
  metadatos (`event`, `ad_id`, `subcat`, `agent_id`, `published_at`). El worker lee el contenido
  del anuncio desde PostgreSQL. Nunca se escribe `untrusted_text` ni secretos en Streams, DLQ ni logs.
- **D3-2 · Idempotencia y recuperación tras caída del worker:**
  1. Fase de lectura: carga el anuncio; si no existe o `status != "pending"`, finaliza sin invocar LLMs
     ni insertar duplicados y hace `XACK`.
  2. Fase de moderación (sin mantener lock en Postgres): ejecuta Jev → opcional Flash segundo juez →
     Flash verificador de categoría.
  3. Fase de escritura atómica: `SELECT ... FROM ads WHERE id = :ad_id FOR UPDATE`; revalida
     `ad.status == "pending"` y ausencia de decisiones previas para `event_id`; actualiza `status`,
     `mod_score` (y `subcat_code` si reclasifica) e inserta todas las filas de `moderation_log` en la
     misma transacción; después hace `XACK`.
  4. Recuperación: cada ciclo ejecuta `XAUTOCLAIM` sobre mensajes inactivos en el PEL antes de
     `XREADGROUP`, de modo que matar un worker a mitad permite que otro worker (o un reinicio) retome
     el evento y complete el proceso sin duplicar decisiones.
  5. Reintentos y DLQ: errores de infraestructura o payloads corruptos reintentan con backoff exponencial
     (`base * 2^(attempt-1)` con función `sleep` inyectable) hasta `moderation_max_retries`; al agotarse
     se registra una entrada saneada en el dead-letter stream (`moderation_dlq_stream`) y se hace `XACK`.
- **D3-3 · Política fail-safe de LLMs:** cualquier timeout (`LLMTimeoutError`), fallo de transporte/HTTP
  (`LLMTransportError`), respuesta vacía/malformada/con texto extra (`LLMResponseError`) o exceso de
  presupuesto (`LLMBudgetExceededError`) termina siempre en `status = "quarantine"` (jamás `live`), con
  registro explícito en `moderation_log`.
- **D3-4 · Umbrales de inyección y segundo juez:**
  - Jev devuelve `{"injection": bool, "confidence": float}` por trozo (500–1000 tokens, solapamiento
    configurable por defecto 50 tokens).
  - Riesgo por trozo: si `is_injection=True`, `risk = confidence` (siempre ≥ `review`); si
    `is_injection=False`, `risk = 1.0 - confidence`.
  - `is_injection=True` y `confidence >= block_threshold` (default `0.85`) → `block` (`rejected`, corto circuito).
  - `is_injection=True` y `confidence < block_threshold`, o `is_injection=False` y `risk >= review_threshold`
    (default `0.35`, calibrado en T10) → `review` (pasa al segundo juez DeepSeek Flash).
  - Todos los trozos con `is_injection=False` y `risk < review_threshold` → `allow` (pasa al clasificador).
  - Segundo juez (DeepSeek Flash): si discrepa en `is_injection` con Jev → `quarantine`; si ambos
    coinciden en `is_injection=True` → `rejected`; si ambos coinciden en `is_injection=False` y Flash
    es confiable (`1 - confidence < review_threshold`) → `allow`, si no → `quarantine`.
- **D3-5 · Verificador de subcategoría (DeepSeek Flash):**
  - Solicita salida estructurada JSON con `enum` compuesto exclusivamente por las subcategorías válidas
    de la categoría padre más `"NONE"`.
  - Si `matches=True` y `chosen_subcat == proposed_subcat` con `confidence >= 0.50` → `live` (si
    `< 0.50` → `quarantine`).
  - Si `matches=False`: si `chosen_subcat != "NONE"` pertenece a la categoría, `confidence >= reclassify_threshold`
    (default `0.85`) y los `attributes` del anuncio cumplen el `attr_schema` de la subcategoría destino →
    reclasifica `subcat_code = chosen_subcat` y pasa a `live`; en caso contrario → `rejected`.
  - Inconsistencias en la respuesta (`matches=True` con otra clave o `"NONE"`, etc.) se rechazan como
    `LLMResponseError` → `quarantine`.
- **D3-6 · Delimitación de texto no confiable hacia LLMs:** los system prompts son constantes estáticas
  sin interpolación de datos del anuncio; el texto externo viaja exclusivamente serializado como JSON
  bajo la clave `"untrusted_data"` en el mensaje de usuario.
- **D3-7 · Saneamiento Unicode NFKC (F-04):**
  - Se aplica a `title`, `body`, `location` y a todas las claves y valores string (recursivos) de
    `attributes` en `post_ad` sin mutar el objeto del llamador.
  - Preserva el error exacto de R2-01 para NUL (`SCHEMA_VIOLATION`, `"text must not contain NUL"`).
  - Rechaza categoría Unicode `Cc` (salvo `\n` y `\t`), categoría `Cf` (incluidos bidi `U+202A–202E`,
    `U+2066–2069` y zero-width `U+200B–200D`, `U+FEFF`, `U+2060`, `U+00AD`) y el bloque Tags completo
    `U+E0000–U+E007F` (tanto antes como después de NFKC), con `SCHEMA_VIOLATION` y detalle fijo sin eco.
  - Rechaza colisiones de claves tras normalización NFKC dentro de un mismo objeto JSON.
  - Las validaciones de longitud y `attr_schema` corren sobre las cadenas ya normalizadas NFKC, y esos
    valores normalizados son los que se persisten en PostgreSQL.
- **D3-8 · Dependencia `httpx`:** `httpx` ya es dependencia transitiva de `mcp>=1.30`; se declara
  explícitamente `"httpx>=0.27"` en `pyproject.toml` (mismo criterio que `uvicorn>=0.32` en Fase 2).
- **D3-9 · Snapshots actualizados con justificación:** se actualizarán los snapshots de esquema
  (`test_snapshot_schema.ambr`), ciclo de migraciones (`test_snapshot_migration_cycle.ambr`),
  configuración (`test_snapshot_config.ambr`), logging (`test_snapshot_logging.ambr`) y herramientas
  afectadas por los cambios aprobados de Fase 3, documentando cada cambio en `FASE-3-REPORT.md`.

## Tareas, archivos, pruebas y criterios de aceptación

| # | Tarea | Archivos a crear / modificar | Pruebas obligatorias (U / I / R / S) | Criterios de aceptación verificables |
|---|---|---|---|---|
| T0 | Rama `fase-3` y plan previo | `docs/phases/FASE-3-PLAN.md` | — | Commit del plan existe antes de tocar código; `make check-leaks` verde. |
| T1 | Seguridad documental (GitLab → GitHub) | `SECURITY.md`, `.gitlab/issue_templates/Bug.md` | Verificación por grep + `make check-leaks` | Línea 4 de `SECURITY.md` apunta a `https://github.com/AlexAntartico/tianguis/security/advisories/new`; conserva `security@tianguis.si`; ninguna instrucción de reporte de vulnerabilidades apunta a GitLab. |
| T2 | Configuración, secretos por entorno (F-02) y logging | `src/tianguis/config.py`, `src/tianguis/logging.py`, `src/tianguis/mcp_server/app.py`, `src/tianguis/mcp_server/serve.py`, `.env.example`, `pyproject.toml` | U: `tests/unit/test_config.py`, `tests/unit/test_logging.py`, `tests/unit/test_app.py`; I: `tests/integration/test_moderation_e2e.py` (subproceso en `production`/`staging`); R: `tests/regression/test_snapshot_config.py`, `tests/regression/test_snapshot_secrets_validation.py`, `tests/regression/test_snapshot_logging.py` | En `staging`/`production`, `Settings` falla si cualquiera de `token_pepper`, `cursor_signing_key`, `jev_api_key`, `deepseek_api_key` está vacía, empieza por `dev-only-` o `cambia-`, o mide `< 32` chars; error jamás contiene el valor; arrancar `serve`/`app` sin secretos sale con código `!= 0` y sin valores en stderr; `.env.example` documenta todas las variables nuevas. |
| T3 | Esquema DB y migración `0003` (`quarantine` + `moderation_log`) | `src/tianguis/domain/models.py`, `migrations/versions/0003_moderation_phase3.py` | U: `tests/unit/test_models.py`, `tests/unit/test_migration_offline_sql.py`; I: `tests/integration/test_migration.py`; R: `tests/regression/test_snapshot_schema.py`, `tests/regression/test_snapshot_migration_cycle.py` | `AD_STATUSES` incluye `quarantine`; Postgres acepta `quarantine` en `ads.status` y rechaza inválidos; `moderation_log` tiene `ad_id`, `stage`, `latency_ms`, `event_id`, `suggested_subcat` e índices; ciclo `upgrade head → downgrade 0002 → downgrade base → upgrade head` pasa limpio en Postgres real. |
| T4 | Saneamiento Unicode NFKC (F-04) | `src/tianguis/domain/sanitize.py`, `src/tianguis/mcp_server/tools.py` | U: `tests/unit/test_sanitize.py`, `tests/unit/test_mcp_argument_boundary.py`; I: `tests/integration/test_moderation_e2e.py`, `tests/integration/test_mcp_argument_boundary.py`; R: `tests/regression/test_moderation_corpus.py`, `tests/regression/test_visibility_and_envelope.py` | NFKC normaliza `title`, `body`, `location`, claves y valores string de `attributes`; rechaza `Cc` (excepto `\n`, `\t`), `Cf` (bidi `U+202A–202E`, `U+2066–2069`, zero-width), Tags `U+E0000–E007F`, NUL (detalle R2-01 conservado) y colisiones de claves tras NFKC; español con acentos y emojis pasan y se almacenan normalizados. |
| T5 | Visibilidad en repositorio y reversión de D5 (F-03) | `src/tianguis/db/repositories.py`, `src/tianguis/mcp_server/tools.py`, `docs/ARCHITECTURE.md` | U: `tests/unit/test_visibility.py`, `tests/unit/test_repositories.py`, `tests/unit/test_tools.py`, `tests/unit/test_tool_wrappers.py`; I: `tests/integration/test_moderation_e2e.py`, `tests/integration/test_repositories.py`, `tests/integration/test_tools.py`, `tests/integration/test_app.py`, `tests/integration/test_mcp_argument_boundary.py`; R: `tests/regression/test_visibility_and_envelope.py`, `tests/regression/test_snapshot_tools.py` | Matriz 5 estados × (dueño \| otro): otro agente solo ve `live` en `get_ad` y `search_ads`; anuncio oculto devuelve `NOT_FOUND` byte-a-byte idéntico a uno inexistente; dueño ve todos los estados en `get_ad` y `my_ads`; `search_ads` muestra solo `live`; descripciones MCP y `ARCHITECTURE.md` §4/§5/§6 actualizadas. |
| T6 | Protocolos LLM, presupuesto, `JevClient` y `DeepSeekFlashClient` | `src/tianguis/llm/protocols.py`, `src/tianguis/llm/jev_client.py`, `src/tianguis/llm/deepseek_client.py`, `src/tianguis/llm/__init__.py` | U: `tests/unit/test_llm_clients.py`; I: `tests/integration/test_moderation_e2e.py` (transporte HTTP mock de `httpx` + pipeline real); R: `tests/regression/test_moderation_corpus.py` | Fragmentación produce trozos de 500–1000 tokens; prompts delimitan texto en JSON `untrusted_data` y jamás lo interpolan en system prompt; parsers rechazan respuestas vacías, malformadas, con texto extra o inconsistentes; timeouts y presupuestos de tokens/costo lanzan errores tipados sin filtrar llaves ni texto completo. |
| T7 | Cola Redis Streams (`ad.created`, consumer group, reintentos, DLQ) | `src/tianguis/workers/queue.py`, `src/tianguis/mcp_server/tools.py`, `src/tianguis/mcp_server/app.py` | U: `tests/unit/test_moderation_worker.py`, `tests/unit/test_tools.py`, `tests/unit/test_app.py`; I: `tests/integration/test_moderation_e2e.py`; R: `tests/regression/test_moderation_corpus.py` | `post_ad` emite `ad.created` en Redis Streams tras commit sin texto no confiable; consumer group con `XREADGROUP`, `XAUTOCLAIM` para retomar tras caída, reintentos con backoff exponencial y envío a DLQ al agotar reintentos. |
| T8 | Clasificador (`classifier.py`), worker (`moderation.py`) y `moderation_log` | `src/tianguis/workers/classifier.py`, `src/tianguis/workers/moderation.py`, `src/tianguis/workers/__init__.py`, `src/tianguis/db/repositories.py`, `src/tianguis/mcp_server/errors.py` | U: `tests/unit/test_classifier.py`, `tests/unit/test_moderation_worker.py`; I: `tests/integration/test_moderation_e2e.py`; R: `tests/regression/test_moderation_corpus.py` | Ningún anuncio llega a `live` sin pasar por el worker; Jev bloquea `≥ 0.85`, escala dudosos a Flash; desacuerdo → `quarantine`; clasificador verifica clave con enum, reclasifica con alta confianza + `attr_schema` válido o rechaza; cada etapa se registra en `moderation_log`; timeout/error/malformado/presupuesto → `quarantine`; idempotencia al procesar dos veces el mismo evento; matar worker a mitad retoma sin duplicar. |
| T9 | Corpus congelado, calibración y pruebas de seguridad | `scripts/calibrate_moderation.py`, `tests/regression/corpus/injections.json`, `tests/regression/corpus/clean_ads.json`, `tests/regression/corpus/calibration_reference.json`, `tests/unit/test_calibrate_moderation.py`, `tests/regression/test_moderation_corpus.py`, `tests/regression/test_visibility_and_envelope.py`, `tests/security/test_prompt_injection_confinement.py` | U: `tests/unit/test_calibrate_moderation.py`; I: `tests/integration/test_moderation_e2e.py`; R: `tests/regression/test_moderation_corpus.py`, `tests/regression/test_visibility_and_envelope.py`; S: `tests/security/test_prompt_injection_confinement.py` | Corpus congelado ≥ 50 inyecciones y ≥ 50 anuncios limpios con veredictos deterministas; calibración corre sobre `deepset/prompt-injections` + corpus propio reportando precisión, recall y FP por umbral con referencia guardada; snapshot del sobre `untrusted_text` con payloads de inyección (instrucciones, JSON que imita sobre, markdown con enlaces, Unicode invisible); `make security` verde verificando confinamiento total. |
| T10 | Gate completo y reporte final | `docs/phases/FASE-3-REPORT.md` | `make lint`, `make test` (`TIANGUIS_REQUIRE_CONTAINERS=1`), `make security`, `make check-leaks` | Todo verde, 0 skips, cobertura ≥ 80%, matriz función × U/I/R completa, métricas de calibración y umbrales justificados en `FASE-3-REPORT.md`. |

## Política de pruebas (no negociable)

- Toda función o método público nuevo o modificado lleva **unit + integration + regression** en el mismo commit.
- Cobertura global y por capa ≥ 80 % (meta ≥ 95 % en `domain/`, `mcp_server/`, `llm/`, `workers/`).
- Pruebas de integración contra PostgreSQL 16 + pgvector y Redis 7 reales mediante testcontainers (`TIANGUIS_REQUIRE_CONTAINERS=1`), con LLMs simulados deterministas (Protocol fakes y transporte HTTP mock).
- Pruebas de seguridad (`tests/security/`, marcador `security`) ejecutables con `make security`.
- Sin rutas absolutas locales, usuarios, hostnames, UUIDs de máquina ni secretos (`make check-leaks` en verde).
