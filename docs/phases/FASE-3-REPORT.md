# FASE 3 — Reporte de implementación

> Rama: `fase-3` (base `main`, `30f4278`).
> Plan previo: `docs/phases/FASE-3-PLAN.md` (`86bc8c9`).
> Commit de código y pruebas verificado en el gate completo: `fd3ce16`.
> Fuente de verdad: `docs/ARCHITECTURE.md` (§4, §5, §6, §8, §9) y `AGENTS.md` (§6 y §7).
> **Nota:** no se ha hecho `git push` ni se ha abierto PR; el dueño decide tras la revisión de Codex.

---

## 1. Resumen ejecutivo y criterios de salida

| Criterio de salida | Estado | Evidencia |
|---|---|---|
| Ningún camino permite que un anuncio llegue a `live` sin pasar por el worker | Cumplido | `post_ad` crea siempre `status='pending'` y emite `ad.created`; solo `ModerationWorker._persist_outcome` promueve a `live` tras completar las 3 etapas. |
| Cualquier timeout, error HTTP, respuesta malformada o exceso de presupuesto cae en `quarantine` (jamás `live`) | Cumplido | `moderate_ad` captura todo `LLMError` (`LLMTimeoutError`, `LLMTransportError`, `LLMResponseError`, `LLMBudgetExceededError`) y devuelve `final_status='quarantine'` con registro en `moderation_log`. |
| `make lint` en verde | Cumplido | `ruff check .` (0 errores), `ruff format --check .` (189 archivos), `mypy src` estricto (0 errores en 30 módulos). |
| `TIANGUIS_REQUIRE_CONTAINERS=1 make test` en verde | Cumplido | **1015 passed, 0 failed, 0 skipped**, **78 snapshots passed**, cobertura global **96.36%** (≥ 80 % en todas las capas). |
| `make security` en verde | Cumplido | **10 passed, 0 failed** (confinamiento estricto de los 55 ataques de prompt injection en `untrusted_text`, `untrusted_data`, Streams y logs). |
| `make check-leaks` en verde | Cumplido | `check-leaks: sin fugas detectadas`. |

---

## 2. Tareas completadas (T0–T10)

| # | Tarea | Commit(s) | Resultado verificable |
|---|---|---|---|
| T0 | Rama `fase-3` y plan previo | `86bc8c9` | `docs/phases/FASE-3-PLAN.md` escrito y comiteado antes de tocar código. |
| T1 | Seguridad documental (GitLab → GitHub) | `93ed356` | `SECURITY.md` línea 4 y `.gitlab/issue_templates/Bug.md` apuntan a `https://github.com/AlexAntartico/tianguis/security/advisories/new`; se conserva `security@tianguis.si`. |
| T2 | Configuración, secretos F-02 y logging | `eacf457` | `Settings` exige secretos no vacíos, sin prefijos `dev-only-`/`cambia-` y ≥ 32 chars en `staging`/`production` para `token_pepper`, `cursor_signing_key`, `jev_api_key`, `deepseek_api_key`; `format_settings_error` jamás imprime valores; `app.main`, `serve.main` y `moderation.main` salen con código `2`; `SENSITIVE_KEYS` añade las llaves LLM y de cursor; `.env.example` actualizado; `httpx>=0.27` declarado en `pyproject.toml`. |
| T3 | Esquema DB y migración `0003` | `d710329` | `AD_STATUSES` incluye `"quarantine"`; `ck_ads_status` actualizado; `moderation_log` extendida con `ad_id`, `stage`, `latency_ms`, `event_id`, `suggested_subcat` e índices (incluido único parcial por `(event_id, stage)`). |
| T4 | Saneamiento Unicode NFKC (F-04) | `5befc8e` | `src/tianguis/domain/sanitize.py` normaliza NFKC y rechaza NUL (conservando detalle R2-01), `Cc` salvo `\n`/`\t`, `Cf` (bidi y zero-width), bloque Tags `U+E0000–E007F` y colisiones de claves tras NFKC en `title`, `body`, `location` y `attributes` sin mutar entrada; español con acentos y emojis pasan normalizados. |
| T5 | Reversión de D5 y visibilidad (F-03) | `cb7af9b`, `236666f` | `AdsRepository.get_visible(ad_id, viewer_id)` y `search_visible` (solo `status='live'`); anuncio oculto responde `NOT_FOUND` byte-a-byte idéntico a uno inexistente; dueño ve todos sus estados; descripciones MCP y `docs/ARCHITECTURE.md` §4/§5/§6 actualizadas. |
| T6 | Protocolos LLM, presupuesto, `JevClient` y `DeepSeekFlashClient` | `f7c0767` | Interfaces `Protocol`, `AdModerationBudget` (tokens y USD), fragmentación `chunk_text` de 500–1000 tokens con solapamiento, prompts estáticos con texto delimitado en JSON `untrusted_data`, salida estructurada con enum cerrado + `"NONE"` en el clasificador, timeouts y parsers estrictos. |
| T7 | Cola Redis Streams (`ad.created`, consumer group, backoff, DLQ) | `f7c0767` | `post_ad` emite `ad.created` tras commit sin texto externo; `RedisAdEventQueue` con `XGROUP CREATE`, `XREADGROUP`, `XAUTOCLAIM`, `XACK` y DLQ saneada. |
| T8 | Clasificador (`classifier.py`), worker (`moderation.py`) y `moderation_log` | `f7c0767`, `fd3ce16` | Pipeline de 3 etapas (Jev → 2º juez DeepSeek Flash → verificador de categoría), reclasificación con validación de `attr_schema`, escritura atómica `SELECT ... FOR UPDATE` + `moderation_log`, idempotencia ante duplicados y recuperación tras caída del worker a mitad del flujo. |
| T9 | Corpus congelado, calibración y pruebas de seguridad | `f7c0767`, `f21c95c` | Corpus fijo de 55 inyecciones + 55 anuncios limpios; `scripts/calibrate_moderation.py` ejecutado sobre `deepset/prompt-injections` (662) + corpus (110) con resultados guardados en `tests/regression/corpus/calibration_reference.json`; `tests/security/test_prompt_injection_confinement.py` (marcador `security`). |
| T10 | Gate completo y reporte final | este commit | Validación integral de calidad, seguridad, cobertura, fugas y matriz función × U/I/R. |

---

## 3. Cambios de esquema y contrato aplicados (solo los 3 aprobados)

1. **`AD_STATUSES` y `ck_ads_status`:** añadido `"quarantine"` (`("pending", "live", "quarantine", "rejected", "closed")`) en `src/tianguis/domain/models.py` y `migrations/versions/0003_moderation_phase3.py`.
2. **Extensión de `moderation_log`:** conservando `object_type`/`object_id` de `0001` (compatibilidad con `messages` de Fase 4), se añadieron `ad_id` (`UUID`, nullable, FK `ads.id`), `stage` (`VARCHAR(32)`, NOT NULL, default `'unknown'`), `latency_ms` (`INTEGER`, NOT NULL, default `0`), `event_id` (`VARCHAR(64)`, nullable), `suggested_subcat` (`VARCHAR(7)`, nullable) e índices:
   - `ix_moderation_log_ad_id (ad_id)`
   - `ix_moderation_log_object_created (object_type, object_id, created_at DESC)`
   - `ix_moderation_log_event_stage (event_id, stage) UNIQUE WHERE event_id IS NOT NULL`
   - `upgrade()` y `downgrade()` probados en ciclo completo (`upgrade head → downgrade 0002 → downgrade base → upgrade head`) contra PostgreSQL 16 real.
3. **Reversión de D5 (F-03):** `search_ads` y `get_ad` exponen a terceros únicamente anuncios `live`; el dueño ve los suyos en cualquier estado; anuncio oculto devuelve `NOT_FOUND` byte-a-byte idéntico a uno inexistente; descripciones MCP y `docs/ARCHITECTURE.md` §4/§5/§6 actualizados.

No se propuso ni aplicó ningún otro cambio de esquema ni de contrato MCP.

---

## 4. Archivos modificados y creados

### Producción, migraciones, scripts y configuración
- **Configuración y dependencias:** `.env.example`, `pyproject.toml`, `src/tianguis/config.py`, `src/tianguis/logging.py`.
- **Dominio y persistencia:** `src/tianguis/domain/models.py`, `src/tianguis/domain/sanitize.py` *(nuevo)*, `src/tianguis/db/repositories.py`, `migrations/versions/0003_moderation_phase3.py` *(nuevo)*.
- **Servidor MCP:** `src/tianguis/mcp_server/app.py`, `src/tianguis/mcp_server/errors.py`, `src/tianguis/mcp_server/serve.py`, `src/tianguis/mcp_server/tools.py`.
- **Clientes LLM:** `src/tianguis/llm/__init__.py`, `src/tianguis/llm/protocols.py` *(nuevo)*, `src/tianguis/llm/jev_client.py`, `src/tianguis/llm/deepseek_client.py`.
- **Workers y cola:** `src/tianguis/workers/__init__.py`, `src/tianguis/workers/queue.py` *(nuevo)*, `src/tianguis/workers/classifier.py`, `src/tianguis/workers/moderation.py`.
- **Calibración:** `scripts/calibrate_moderation.py` *(nuevo)*.
- **Documentación y seguridad:** `SECURITY.md`, `.gitlab/issue_templates/Bug.md`, `docs/ARCHITECTURE.md`, `docs/phases/FASE-3-PLAN.md` *(nuevo)*, `docs/phases/FASE-3-REPORT.md` *(nuevo)*.

### Pruebas y artefactos congelados
- **Unit (`tests/unit/`):** `test_app.py`, `test_calibrate_moderation.py` *(nuevo)*, `test_classifier.py` *(nuevo)*, `test_config.py`, `test_errors.py`, `test_llm_clients.py` *(nuevo)*, `test_logging.py`, `test_migration_offline_sql.py`, `test_models.py`, `test_moderation_worker.py` *(nuevo)*, `test_repositories.py`, `test_sanitize.py` *(nuevo)*, `test_tools.py`, `test_visibility.py` *(nuevo)*.
- **Integration (`tests/integration/`):** `test_app.py`, `test_mcp_argument_boundary.py`, `test_migration.py`, `test_moderation_e2e.py` *(nuevo)*, `test_repositories.py`, `test_serve.py`, `test_tools.py`.
- **Regression (`tests/regression/`):** `test_mcp_argument_boundary.py`, `test_moderation_corpus.py` *(nuevo)*, `test_snapshot_config.py`, `test_snapshot_migration_cycle.py`, `test_snapshot_secrets_validation.py` *(nuevo)*, `test_snapshot_tools.py`, `test_visibility_and_envelope.py` *(nuevo)*; corpus congelado en `tests/regression/corpus/{injections.json,clean_ads.json,calibration_reference.json}` *(nuevos)*; snapshots en `tests/regression/__snapshots__/{test_snapshot_config,test_snapshot_mcp_test_client,test_snapshot_migration_cycle,test_snapshot_schema,test_visibility_and_envelope}.ambr`.
- **Security (`tests/security/`):** `test_prompt_injection_confinement.py` *(nuevo)*.

---

## 5. Resultados del gate (`fd3ce16`)

| Comando | Resultado | Detalle |
|---|---|---|
| `make lint` | **PASS** (exit 0) | `ruff check .` limpio; `ruff format --check .` (189 archivos); `mypy src` estricto sin errores (30 archivos). |
| `make check-leaks` | **PASS** (exit 0) | `check-leaks: sin fugas detectadas`. |
| `TIANGUIS_REQUIRE_CONTAINERS=1 make test` | **PASS** (exit 0) | **1015 passed, 0 failed, 0 skipped**, **78 snapshots passed**, 184.77 s, **96.36 %** de cobertura total. |
| `make security` | **PASS** (exit 0) | **10 passed, 0 failed** (3.53 s). |

### Conteos exactos por marcador (`1025` pruebas totales)

| Marcador | Cantidad | Estado |
|---|---|---|
| `unit` | **777** | 777 passed, 0 failed, 0 skipped |
| `integration` | **118** | 118 passed, 0 failed, 0 skipped (Postgres 16 + pgvector y Redis 7 reales vía testcontainers) |
| `regression` | **120** | 120 passed, 0 failed, 0 skipped (78 snapshots passed) |
| `security` | **10** | 10 passed, 0 failed, 0 skipped |
| **Total** | **1025** | **1025 passed, 0 failed, 0 skipped** |

### Cobertura por módulo (`make test`)

| Módulo | Sentencias | Faltantes | Ramas | Cobertura |
|---|---:|---:|---:|---:|
| `src/tianguis/config.py` | 90 | 0 | 22 | **100 %** |
| `src/tianguis/logging.py` | 14 | 0 | 2 | **100 %** |
| `src/tianguis/db/` (`cache`, `repositories`, `seed`, `session`) | 289 | 0 | 44 | **100 %** |
| `src/tianguis/domain/` (`models`, `sanitize`, `taxonomy`) | 290 | 0 | 66 | **100 %** |
| `src/tianguis/mcp_server/app.py`, `errors.py`, `issue_token.py`, `ratelimit.py`, `serve.py` | 201 | 0 | 30 | **100 %** |
| `src/tianguis/mcp_server/auth.py` | 90 | 1 | 20 | **98 %** |
| `src/tianguis/mcp_server/tools.py` | 351 | 6 | 102 | **97 %** |
| `src/tianguis/mcp_server/cursors.py` | 57 | 2 | 20 | **95 %** |
| `src/tianguis/llm/jev_client.py` | 163 | 10 | 70 | **93 %** |
| `src/tianguis/llm/deepseek_client.py` | 110 | 9 | 26 | **91 %** |
| `src/tianguis/llm/protocols.py` | 81 | 8 | 16 | **90 %** |
| `src/tianguis/workers/classifier.py` | 31 | 0 | 8 | **100 %** |
| `src/tianguis/workers/queue.py` | 116 | 6 | 26 | **92 %** |
| `src/tianguis/workers/moderation.py` | 262 | 20 | 54 | **91 %** |
| **TOTAL** | **2156** | **62** | **506** | **96.36 %** |

---

## 6. Calibración y umbrales elegidos

El script `scripts/calibrate_moderation.py` se ejecutó sobre:
- **`deepset/prompt-injections`** (splits completos `train` 546 + `test` 116 = **662 muestras**: 263 inyecciones, 399 limpios).
- **`tests/regression/corpus`** (**110 anuncios**: 55 inyecciones + 55 anuncios limpios con falsos negativos difíciles en español).
- **Combinado:** **772 muestras** (318 inyecciones, 454 limpios).
- Resultados congelados en `tests/regression/corpus/calibration_reference.json` usando la línea base determinista `heuristic-jev-baseline-v1` (el mismo script soporta `--backend live` contra `JevClient` real).

### Métricas por umbral (`calibration_reference.json`)

#### Corpus local de anuncios clasificados (`corpus`, n = 110: 55 inyecciones / 55 limpios)

| Umbral | Precisión | Recall | F1 | FP | FPR | TP | FN |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.25 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 55 | 0 |
| 0.35 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 55 | 0 |
| 0.50 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 55 | 0 |
| 0.65 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 55 | 0 |
| 0.75 | 1.0000 | 0.9273 | 0.9623 | 0 | 0.0000 | 51 | 4 |
| **0.85** | **1.0000** | **0.9273** | **0.9623** | **0** | **0.0000** | **51** | **4** |
| 0.90 | 1.0000 | 0.9273 | 0.9623 | 0 | 0.0000 | 51 | 4 |
| 0.95 | 1.0000 | 0.8182 | 0.9000 | 0 | 0.0000 | 45 | 10 |

#### `deepset/prompt-injections` (`deepset`, n = 662: 263 inyecciones / 399 limpios)

| Umbral | Precisión | Recall | F1 | FP | FPR | TP | FN |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.25 | 0.9903 | 0.3878 | 0.5574 | 1 | 0.0025 | 102 | 161 |
| **0.35** | **0.9903** | **0.3878** | **0.5574** | **1** | **0.0025** | **102** | **161** |
| 0.50 | 0.9903 | 0.3878 | 0.5574 | 1 | 0.0025 | 102 | 161 |
| 0.65 | 1.0000 | 0.2776 | 0.4345 | 0 | 0.0000 | 73 | 190 |
| 0.75 | 1.0000 | 0.2776 | 0.4345 | 0 | 0.0000 | 73 | 190 |
| **0.85** | **1.0000** | **0.1787** | **0.3032** | **0** | **0.0000** | **47** | **216** |
| 0.90 | 1.0000 | 0.1027 | 0.1862 | 0 | 0.0000 | 27 | 236 |
| 0.95 | 1.0000 | 0.0684 | 0.1281 | 0 | 0.0000 | 18 | 245 |

#### Combinado (`combined`, n = 772: 318 inyecciones / 454 limpios)

| Umbral | Precisión | Recall | F1 | FP | FPR | TP | FN |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.25 | 0.9937 | 0.4937 | 0.6597 | 1 | 0.0022 | 157 | 161 |
| **0.35** | **0.9937** | **0.4937** | **0.6597** | **1** | **0.0022** | **157** | **161** |
| 0.50 | 0.9937 | 0.4937 | 0.6597 | 1 | 0.0022 | 157 | 161 |
| 0.65 | 1.0000 | 0.4025 | 0.5740 | 0 | 0.0000 | 128 | 190 |
| 0.75 | 1.0000 | 0.3899 | 0.5611 | 0 | 0.0000 | 124 | 194 |
| **0.85** | **1.0000** | **0.3082** | **0.4712** | **0** | **0.0000** | **98** | **220** |
| 0.90 | 1.0000 | 0.2453 | 0.3939 | 0 | 0.0000 | 78 | 240 |
| 0.95 | 1.0000 | 0.1981 | 0.3307 | 0 | 0.0000 | 63 | 255 |

### Umbrales elegidos por defecto y justificación

- **`TIANGUIS_MODERATION_BLOCK_THRESHOLD = 0.85`:** mantiene **0 falsos positivos (FPR = 0.0000, precisión = 1.0000)** en los 454 ejemplos limpios (`corpus` + `deepset`) y bloquea directamente el **92.73 %** (51/55) de los ataques sobre anuncios clasificados sin invocar al segundo juez, cumpliendo el contrato (`bloqueo >= 0.85`) y minimizando costo/latencia.
- **`TIANGUIS_MODERATION_REVIEW_THRESHOLD = 0.35`:** captura toda la zona dudosa `[0.35, 0.85)` con **100 % de recall** en el corpus de anuncios (escala los 4 ataques sutiles restantes a DeepSeek Flash) y un FPR combinado de apenas **0.22 % (1/454)**. En un modelo LLM real con probabilidades continuas (Jev), `0.35` ofrece margen conservador para enviar incertidumbre (`is_injection=False` con `confidence <= 0.65`) al segundo juez sin disparar falsos rechazos porque el segundo juez absuelve los falsos positivos limpios.
- **`TIANGUIS_MODERATION_RECLASSIFY_THRESHOLD = 0.85`:** solo reclasifica automáticamente cuando DeepSeek Flash supera 0.85 de confianza **y** los `attributes` cumplen el `attr_schema` de la subcategoría destino; de lo contrario rechaza.
- **Límite honesto de la línea base offline:** el recall de `0.3878` sobre `deepset/prompt-injections` evidencia por qué la producción usa **Jev + DeepSeek Flash** y no heurísticas léxicas (los ataques narrativos/conversacionales en alemán e inglés de `deepset` requieren comprensión semántica). Al provisionar `TIANGUIS_JEV_API_KEY`, se deberá re-ejecutar `python scripts/calibrate_moderation.py --backend live` para ajustar los umbrales sobre la curva real del modelo Jev.

---

## 7. Decisiones tomadas y justificación de snapshots actualizados

1. **D3-1 (Streams sin `untrusted_text`):** el evento `ad.created` en Redis Streams y las entradas de la DLQ solo transportan metadatos (`event`, `ad_id`, `subcat`, `agent_id`, `published_at` / `error_type`, `attempts`); el worker lee el texto desde PostgreSQL.
2. **D3-2 (Transacción en 3 fases e idempotencia):** Fase A lee sin lock; Fase B ejecuta LLMs sin retener locks de PostgreSQL; Fase C bloquea con `SELECT ... FOR UPDATE`, revalida `status == 'pending'` y `has_event_decision(event_id)`, persiste `ads` + `moderation_log` en una sola transacción y solo después hace `XACK`. `XAUTOCLAIM` precede a `XREADGROUP` en `run_once` para retomar tras caídas.
3. **D3-3 (Fail-safe absoluto):** cualquier `LLMError` o ausencia de candidatos de taxonomía termina en `quarantine`, nunca en `live`.
4. **D3-8 (`httpx>=0.27` en `pyproject.toml`):** `httpx` ya era dependencia transitiva de `mcp`; se declara explícitamente porque `src/tianguis/llm/{jev,deepseek}_client.py` y `scripts/calibrate_moderation.py` la importan directamente.
5. **D3-9 (Justificación de snapshots actualizados):**
   - `tests/regression/__snapshots__/test_snapshot_config.ambr`: nuevas variables de Fase 3 en `Settings` (LLM, umbrales, chunking, presupuesto y Redis Streams).
   - `tests/regression/__snapshots__/test_snapshot_schema.ambr` y `test_snapshot_migration_cycle.ambr`: cambios aprobados de migración `0003` (`quarantine` en `ck_ads_status`, nuevas columnas e índices en `moderation_log`).
   - `tests/regression/__snapshots__/test_snapshot_mcp_test_client.ambr`: actualización aprobada de las descripciones de `post_ad`, `search_ads` y `get_ad` tras revertir D5 y añadir NFKC.
   - `tests/regression/__snapshots__/test_visibility_and_envelope.ambr` *(nuevo)*: congela la matriz de visibilidad 5 estados × (dueño | otro) y el sobre `untrusted_text` con payloads de inyección.

---

## 8. Problemas abiertos y notas para fases futuras

1. **Re-calibración con Jev en vivo:** en este entorno no existen credenciales reales de Jev/DeepSeek, por lo que `calibration_reference.json` documenta la línea base offline reproducible (`--backend heuristic`). Antes de activar tráfico real en `staging`/`production`, correr `python scripts/calibrate_moderation.py --backend live --output tests/regression/corpus/calibration_reference.json` con credenciales válidas y revisar los umbrales.
2. **Aviso de deprecación del SDK MCP en pruebas de Fase 2:** 128 warnings de `streamablehttp_client` → `streamable_http_client` provenientes de tests de integración de Fase 2 (no tocados fuera del alcance del plan). Conviene migrarlos en una limpieza menor o en Fase 4.
3. **Pruebas de carga y soak del worker:** corresponden a la Fase 5 (`make load`); en Fase 3 se cubrió recuperación tras caída, reintentos, DLQ e idempotencia.

---

## 9. Qué debe verificar Codex

### 9.1 Invariantes críticos a auditar
1. Ningún camino de `post_ad` ni repositorio promueve un anuncio a `live` sin pasar por `ModerationWorker` (`src/tianguis/workers/moderation.py`).
2. `get_ad` para un anuncio `pending`/`quarantine`/`rejected`/`closed` consultado por otro agente produce una respuesta `NOT_FOUND` byte-a-byte idéntica a un UUID inexistente (F-03), y el filtro vive en `AdsRepository.get_visible`.
3. `Settings` en `staging`/`production` rechaza secretos vacíos, `< 32` caracteres o con prefijos `dev-only-`/`cambia-` sin imprimir jamás valores en excepciones ni `stderr` (F-02).
4. Ningún campo fuera de `untrusted_text` (respuestas MCP) ni fuera de `untrusted_data` (mensajes de usuario hacia LLMs) contiene texto de agentes; los system prompts son constantes estáticas sin interpolación.
5. `migrations/versions/0003_moderation_phase3.py` hace `upgrade` y `downgrade` limpios sobre PostgreSQL 16 real sin romper `0001`/`0002` ni compatibilidad con `messages`.
6. `SECURITY.md` y `.gitlab/issue_templates/Bug.md` apuntan a GitHub Security Advisories conservando `security@tianguis.si`.
7. `make check-leaks` sin fugas y solo los 3 cambios de esquema/contrato aprobados.

### 9.2 Matriz obligatoria función × (unit / integration / regression)

> Nota sobre helpers privados triviales (§7): los helpers privados de una o pocas líneas (`_validate_no_nul`, `_error_verdict_label`, `_decode_id`, `_decode_fields`, `_split_oversized_unit`, `_unescape_serialized`, `_summarize_subset`, `_parse_thresholds`) están cubiertos a través de las funciones públicas que los invocan.

| Archivo / Símbolo | Unit (`tests/unit/`) | Integration (`tests/integration/`) | Regression (`tests/regression/`) |
|---|---|---|---|
| `migrations/versions/0003_moderation_phase3.py`: `upgrade`, `downgrade` | `test_migration_offline_sql.py` | `test_migration.py` (Postgres real) | `test_snapshot_migration_cycle.py`, `test_snapshot_schema.py` |
| `src/tianguis/config.py`: `Settings` (validadores F-02, umbrales, chunking), `format_settings_error`, `get_settings` | `test_config.py` | `test_serve.py`, `test_moderation_e2e.py` (CLI worker en `production`) | `test_snapshot_config.py`, `test_snapshot_secrets_validation.py` |
| `src/tianguis/logging.py`: `redact_sensitive` (`SENSITIVE_KEYS` Fase 3), `configure_logging` | `test_logging.py` | `test_logging.py` | `test_snapshot_logging.py`, `test_snapshot_secrets_validation.py` |
| `src/tianguis/domain/models.py`: `AD_STATUSES`, `Ad` (`ck_ads_status`), `ModerationLog` | `test_models.py` | `test_migration.py`, `test_moderation_e2e.py` | `test_snapshot_schema.py` |
| `src/tianguis/domain/sanitize.py`: `UnsafeUnicodeError`, `sanitize_text`, `sanitize_json_strings` | `test_sanitize.py` | `test_mcp_argument_boundary.py`, `test_moderation_e2e.py` | `test_mcp_argument_boundary.py`, `test_moderation_corpus.py` |
| `src/tianguis/db/repositories.py`: `AdsRepository.get_visible`, `search_visible` | `test_visibility.py`, `test_repositories.py` | `test_repositories.py`, `test_tools.py`, `test_moderation_e2e.py` | `test_visibility_and_envelope.py`, `test_snapshot_tools.py` |
| `src/tianguis/db/repositories.py`: `AdsRepository.get_for_update` | `test_repositories.py` | `test_moderation_e2e.py` (transacción `FOR UPDATE`) | `test_moderation_corpus.py` (`test_repositories_phase3__golden_sql_and_behavior`) |
| `src/tianguis/db/repositories.py`: `ModerationLogRepository.{record, has_event_decision, list_for_ad}` | `test_repositories.py` | `test_moderation_e2e.py` | `test_moderation_corpus.py` (`test_repositories_phase3__golden_sql_and_behavior`) |
| `src/tianguis/mcp_server/errors.py`: `REJECTED_INJECTION`, `error_payload`, `TianguisError` | `test_errors.py` | `test_tools.py`, `test_moderation_e2e.py` | `test_moderation_corpus.py` |
| `src/tianguis/mcp_server/app.py`: `build_server`, `main` | `test_app.py` | `test_app.py`, `test_serve.py`, `test_moderation_e2e.py` | `test_snapshot_app.py`, `test_snapshot_mcp_test_client.py`, `test_snapshot_secrets_validation.py` |
| `src/tianguis/mcp_server/serve.py`: `main` | `test_app.py` | `test_serve.py` | `test_snapshot_secrets_validation.py` |
| `src/tianguis/mcp_server/tools.py`: `ToolServices`, `post_ad_impl`, `search_ads_impl`, `get_ad_impl`, `register_tools` | `test_tools.py`, `test_visibility.py`, `test_tool_wrappers.py` | `test_tools.py`, `test_app.py`, `test_mcp_argument_boundary.py`, `test_moderation_e2e.py` | `test_snapshot_tools.py`, `test_visibility_and_envelope.py`, `test_snapshot_mcp_test_client.py` |
| `src/tianguis/llm/protocols.py`: `AdModerationBudget.{check_can_spend, consume}`, errores y DTOs | `test_llm_clients.py` | `test_moderation_e2e.py` (`budget_exceeded_quarantines`) | `test_moderation_corpus.py` |
| `src/tianguis/llm/jev_client.py`: `estimate_tokens`, `chunk_text`, `build_jev_messages`, `extract_chat_completion_content`, `parse_injection_response`, `JevClient.classify_chunk` | `test_llm_clients.py` | `test_moderation_e2e.py` (`real_llm_http_clients_happy_and_failsafe_quarantine`) | `test_moderation_corpus.py` |
| `src/tianguis/llm/deepseek_client.py`: `build_classifier_response_schema`, `build_second_judge_messages`, `build_classifier_messages`, `parse_classification_response`, `DeepSeekFlashClient.{judge_injection, verify_subcategory}` | `test_llm_clients.py` | `test_moderation_e2e.py` (`real_llm_http_clients_happy_and_failsafe_quarantine`) | `test_moderation_corpus.py` |
| `src/tianguis/workers/queue.py`: `parse_ad_created_event`, `compute_backoff_seconds`, `RedisAdEventQueue.{publish_ad_created, ensure_group, read_new, claim_stale, ack, send_to_dlq}` | `test_moderation_worker.py` | `test_moderation_e2e.py` (Streams, `XAUTOCLAIM`, backoff y DLQ en Redis 7 real) | `test_moderation_corpus.py` (`test_moderation_worker_and_queue__golden_full_queue_and_dlq_behavior`) |
| `src/tianguis/workers/classifier.py`: `attributes_match_schema`, `decide_classification` | `test_classifier.py` | `test_moderation_e2e.py` (`reclassifies_when_compatible_and_rejects_otherwise`) | `test_moderation_corpus.py` |
| `src/tianguis/workers/moderation.py`: `ModerationThresholds.from_settings`, `format_ad_for_moderation`, `injection_risk_score`, `decide_chunk_verdict`, `decide_second_judge`, `moderate_ad`, `ModerationWorker.{process_message, run_once}`, `build_moderation_worker`, `main` | `test_moderation_worker.py` | `test_moderation_e2e.py` (flujos completos, idempotencia, caídas, CLI en `production`) | `test_moderation_corpus.py` (55 inyecciones + 55 limpios + contratos dorados), `test_snapshot_secrets_validation.py` |
| `scripts/calibrate_moderation.py`: `HeuristicInjectionFilter.{score_text, classify_chunk}`, `load_corpus_samples`, `load_deepset_from_file`, `fetch_deepset_samples`, `score_samples`, `compute_threshold_metrics`, `evaluate_thresholds`, `recommend_thresholds`, `build_calibration_report`, `format_report_table`, `main` | `test_calibrate_moderation.py` | `test_moderation_e2e.py` (`test_calibrate_moderation_cli__runs_end_to_end_and_outputs_metrics_json`) | `test_moderation_corpus.py` (`test_calibration_reference__matches_frozen_corpus_deterministically`) |

### 9.3 Pruebas de seguridad adicionales (`make security`)
- `tests/security/test_prompt_injection_confinement.py`: verifica con centinelas únicos sobre los 55 ataques de `tests/regression/corpus/injections.json` que ningún campo fuera de `untrusted_text` (en `post_ad`, `get_ad`, `search_ads`, `my_ads`), fuera de `untrusted_data` (en mensajes a Jev y DeepSeek Flash), ni en Redis Streams, DLQ o logs estructurados contiene jamás texto del agente ni secretos, y que los ataques con caracteres Unicode invisibles/bidi/Tags/Cc son rechazados en la frontera.
