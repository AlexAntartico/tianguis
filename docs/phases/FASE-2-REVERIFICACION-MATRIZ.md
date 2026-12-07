# Matriz de reverificación de Fase 2 — bb8c900

Inventario: 85 funciones de producción nuevas/modificadas frente a `fase-1`, seis funciones de infraestructura de pruebas y dos métodos retirados. Las 467 referencias individuales de `docs/phases/FASE-2-MATRIZ-CODEX.md` existen (AST). Las pruebas de la suite se ejecutaron sobre bb8c900 con contenedores reales.

**Sí** significa que existen pruebas del tipo indicado, directas o mediante el flujo documentado en la matriz detallada. No significa cobertura de todos los bordes: R2-01 requiere casos nuevos de NUL en los tres tipos. Los wrappers triviales se cubren por su implementación y la entrada MCP. No se aplica la matriz a los propios casos de prueba/fakes.

| Archivo:línea · función | Unit | Integration | Regression |
|---|---|---|---|
| `src/tianguis/db/cache.py:25` · `taxonomy_entry` | Sí | Sí | Sí |
| `src/tianguis/db/cache.py:47` · `invalidate_taxonomy_cache` | Sí | Sí | Sí |
| `src/tianguis/db/cache.py:55` · `TaxonomyCache.__init__` | Sí | Sí | Sí |
| `src/tianguis/db/cache.py:68` · `TaxonomyCache.list_all` | Sí | Sí | Sí |
| `src/tianguis/db/cache.py:72` · `TaxonomyCache.list_children` | Sí | Sí | Sí |
| `src/tianguis/db/cache.py:76` · `TaxonomyCache._load` | Sí | Sí | Sí |
| `src/tianguis/db/cache.py:92` · `_load_categories` | Sí | Sí | Sí |
| `src/tianguis/db/repositories.py:153` · `AdsRepository.search_visible` | Sí | Sí | Sí |
| `src/tianguis/db/repositories.py:192` · `AdsRepository.list_by_agent` | Sí | Sí | Sí |
| `src/tianguis/db/repositories.py:220` · `AdsRepository._page_with_position` | Sí | Sí | Sí |
| `src/tianguis/db/repositories.py:247` · `AgentsRepository.__init__` | Sí | Sí | Sí |
| `src/tianguis/db/repositories.py:250` · `AgentsRepository.get_by_token_hash` | Sí | Sí | Sí |
| `src/tianguis/db/repositories.py:257` · `AgentsRepository.create` | Sí | Sí | Sí |
| `src/tianguis/db/seed.py:168` · `_invalidate_cache` | Sí | Sí | Sí |
| `src/tianguis/db/seed.py:177` · `_build_parser` | Sí | Sí | Sí |
| `src/tianguis/db/seed.py:204` · `main` | Sí | Sí | Sí |
| `src/tianguis/logging.py:33` · `redact_sensitive` | Sí | Sí | Sí |
| `src/tianguis/logging.py:43` · `configure_logging` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/app.py:44` · `build_server` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/app.py:86` · `create_app` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/app.py:97` · `create_http_app` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/app.py:107` · `main` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/auth.py:48` · `new_agent_token` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/auth.py:53` · `hash_token` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/auth.py:58` · `parse_bearer` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/auth.py:72` · `verify_token_hash` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/auth.py:82` · `get_current_agent` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/auth.py:87` · `set_current_agent` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/auth.py:94` · `require_agent` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/auth.py:105` · `AuthService.__init__` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/auth.py:109` · `AuthService.authenticate` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/auth.py:127` · `_authorization_header` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/auth.py:147` · `BearerAuthMiddleware.__init__` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/auth.py:151` · `BearerAuthMiddleware.__call__` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/cursors.py:30` · `encode_cursor` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/cursors.py:49` · `decode_cursor` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/cursors.py:74` · `_decode_cursor` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/cursors.py:103` · `_b64url_encode` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/cursors.py:108` · `_b64url_decode` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/cursors.py:114` · `_sign` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/errors.py:25` · `_is_empty` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/errors.py:36` · `error_payload` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/errors.py:54` · `TianguisError.__init__` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/errors.py:60` · `TianguisError.payload` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/errors.py:65` · `TianguisError.code` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/issue_token.py:24` · `_create_agent_in_db` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/issue_token.py:37` · `main` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/ratelimit.py:25` · `RateLimitExceededError.__init__` | Retirada | Retirada | Retirada |
| `src/tianguis/mcp_server/ratelimit.py:30` · `RateLimitExceededError.retry_after` | Retirada | Retirada | Retirada |
| `src/tianguis/mcp_server/ratelimit.py:56` · `sliding_window_decision` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/ratelimit.py:78` · `_build_member` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/ratelimit.py:93` · `SlidingWindowRateLimiter.__init__` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/ratelimit.py:114` · `SlidingWindowRateLimiter.check` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/serve.py:23` · `main` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:95` · `_is_empty` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:104` · `_prune` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:114` · `_compact` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:119` · `_price_json` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:124` · `_ad_summary` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:170` · `_log_ok` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:177` · `_log_error` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:188` · `_require_agent_and_rate` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:201` · `_validate_tool_limit` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:209` · `_validate_subcat_or_raise` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:217` · `_decode_cursor_or_raise` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:227` · `_parse_ad_id` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:235` · `_validate_post_input` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:320` · `_validate_attributes` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:342` · `list_taxonomy_impl` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:364` · `post_ad_impl` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:415` · `search_ads_impl` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:453` · `get_ad_impl` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:507` · `my_ads_impl` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:537` · `close_ad_impl` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:577` · `StableJsonErrorTool.run` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:617` · `_add_tool` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:628` · `register_tools` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:631` · `register_tools.list_taxonomy` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:635` · `register_tools.post_ad` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:656` · `register_tools.search_ads` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:667` · `register_tools.get_ad` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:671` · `register_tools.my_ads` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:677` · `register_tools.close_ad` | Sí | Sí | Sí |
| `tests/conftest.py:33` · `_isolate_tianguis_env` | Sí | Sí | Sí |
| `tests/integration/conftest.py:89` · `external_postgres_url` | Sí | Sí | Sí |
| `tests/integration/conftest.py:94` · `external_redis_url` | Sí | Sí | Sí |
| `tests/integration/conftest.py:99` · `parse_redis_url` | Sí | Sí | Sí |
| `tests/integration/conftest.py:138` · `postgres_dsn` | Sí | Sí | Sí |
| `tests/integration/conftest.py:162` · `redis_address` | Sí | Sí | Sí |
| `src/tianguis/db/session.py:17` · `build_engine` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:145` · `_split_attributes` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:270` · `_attr_error_key` | Sí | Sí | Sí |
| `src/tianguis/mcp_server/tools.py:297` · `_attr_error_message` | Sí | Sí | Sí |

## Casos de bug faltantes

R2-01: `_validate_post_input`, `_validate_attributes`/validación de JSON y `search_ads_impl` tienen U/I/R existentes, pero no prueban NUL en datos de publicación ni filtros. La matriz detallada y los casos requeridos están en `docs/phases/FASE-2-REVERIFICACION-CODEX.md`. **CAMBIOS REQUERIDOS** hasta cerrar esos casos y repetir el gate.


## Seguimiento de R2-01

La matriz anterior documenta el dictamen histórico de `bb8c900`. El commit
`37fdccc` añade `_validate_no_nul` y modifica `_validate_post_input`,
`_validate_attributes`, `search_ads_impl`, cada una con U/I/R en
`test_mcp_argument_boundary.py` del directorio correspondiente.
La matriz vigente y referencias individuales se encuentran en
`docs/phases/FASE-2-MATRIZ-CODEX.md`; resultado del gate posterior en
`docs/phases/FASE-2-REPORT.md` §8. La reproducción original pasa con la
corrección (SCHEMA_VIOLATION en cinco casos), y los nuevos casos comprueban
claves/valores anidados, rechazo antes del repositorio y preservación literal.

Cierre confirmado en clon limpio de `37fdccc`: 708 passed, cero skips, 99.18%. R2-01 resuelto; dictamen actual APROBADO localmente (reporte §8).
