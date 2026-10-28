# Matriz de pruebas — Fase 2, e5d468a

Comparación AST contra `fase-1`: 83 funciones/métodos de producto y 6 de infraestructura modificados o nuevos. Se excluyen funciones test y sus fakes; no se exige probar los propios tests. Los cambios de campos de Settings se verifican en test_config (tres tipos), sin métodos propios nuevos.

Sí = test que ejercita la función o un flujo observable que la usa. No = falta ese tipo o la ejecución es incidental sin caso observable pertinente. Los wrappers de una llamada heredan U/R de su implementación, excepción que debe documentarse en el MR. La evidencia HTTP manual no reemplaza un integration test versionado.

Método: suite instrumentada con `--cov-context=test`, revisión de nombres/docstrings/asserts y comprobación manual de subprocess CLI. La cobertura de líneas sola no certifica la política. Referencias completas en `evidence/fase-2-e5d468a/function-matrix.json` (desde docs/phases).

| Archivo:línea · función | Unit | Integration | Regression | Nota |
|---|---|---|---|---|
| `src/tianguis/db/cache.py:25` · `taxonomy_entry` | Sí | Sí | Sí |  |
| `src/tianguis/db/cache.py:47` · `invalidate_taxonomy_cache` | Sí | Sí | **No** | R ejecuta intento fallido hacia Redis por CLI; no congela invalidación exitosa: falta R específico. |
| `src/tianguis/db/cache.py:55` · `TaxonomyCache.__init__` | Sí | Sí | Sí |  |
| `src/tianguis/db/cache.py:68` · `TaxonomyCache.list_all` | Sí | Sí | **No** |  |
| `src/tianguis/db/cache.py:72` · `TaxonomyCache.list_children` | Sí | Sí | Sí |  |
| `src/tianguis/db/cache.py:76` · `TaxonomyCache._load` | Sí | Sí | Sí |  |
| `src/tianguis/db/cache.py:92` · `_load_categories` | Sí | Sí | Sí |  |
| `src/tianguis/db/repositories.py:153` · `AdsRepository.search_visible` | Sí | Sí | Sí |  |
| `src/tianguis/db/repositories.py:192` · `AdsRepository.list_by_agent` | Sí | Sí | Sí |  |
| `src/tianguis/db/repositories.py:220` · `AdsRepository._page_with_position` | Sí | Sí | Sí |  |
| `src/tianguis/db/repositories.py:247` · `AgentsRepository.__init__` | Sí | Sí | **No** |  |
| `src/tianguis/db/repositories.py:250` · `AgentsRepository.get_by_token_hash` | Sí | Sí | **No** |  |
| `src/tianguis/db/repositories.py:257` · `AgentsRepository.create` | **No** | Sí | **No** |  |
| `src/tianguis/db/seed.py:168` · `_invalidate_cache` | Sí | Sí | **No** | R incidental por CLI hacia Redis por defecto; falta caso dorado de invalidación y cierre. |
| `src/tianguis/db/seed.py:177` · `_build_parser` | Sí | Sí | Sí |  |
| `src/tianguis/db/seed.py:204` · `main` | Sí | Sí | Sí |  |
| `src/tianguis/logging.py:33` · `redact_sensitive` | Sí | **No** | Sí | I manual HTTP; solo protege eventos structlog con claves sensibles en primer nivel. |
| `src/tianguis/logging.py:43` · `configure_logging` | Sí | **No** | Sí | I manual HTTP; falta test integration del arranque y logging real. |
| `src/tianguis/mcp_server/app.py:44` · `build_server` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/app.py:86` · `create_app` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/app.py:97` · `create_http_app` | Sí | **No** | Sí | I manual HTTP en audit probe; no existe integration test versionado que ejercite esta fábrica. |
| `src/tianguis/mcp_server/app.py:107` · `main` | Sí | **No** | **No** |  |
| `src/tianguis/mcp_server/auth.py:41` · `new_agent_token` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/auth.py:46` · `hash_token` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/auth.py:51` · `parse_bearer` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/auth.py:65` · `verify_token_hash` | Sí | Sí | **No** |  |
| `src/tianguis/mcp_server/auth.py:75` · `get_current_agent` | Sí | Sí | **No** |  |
| `src/tianguis/mcp_server/auth.py:80` · `set_current_agent` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/auth.py:87` · `require_agent` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/auth.py:98` · `AuthService.__init__` | Sí | Sí | **No** |  |
| `src/tianguis/mcp_server/auth.py:102` · `AuthService.authenticate` | Sí | Sí | **No** |  |
| `src/tianguis/mcp_server/auth.py:120` · `_authorization_header` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/auth.py:137` · `BearerAuthMiddleware.__init__` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/auth.py:141` · `BearerAuthMiddleware.__call__` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/cursors.py:30` · `encode_cursor` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/cursors.py:49` · `decode_cursor` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/cursors.py:74` · `_decode_cursor` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/cursors.py:103` · `_b64url_encode` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/cursors.py:108` · `_b64url_decode` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/cursors.py:114` · `_sign` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/errors.py:25` · `_is_empty` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/errors.py:36` · `error_payload` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/errors.py:54` · `TianguisError.__init__` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/errors.py:60` · `TianguisError.payload` | Sí | **No** | Sí |  |
| `src/tianguis/mcp_server/errors.py:65` · `TianguisError.code` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/issue_token.py:24` · `_create_agent_in_db` | **No** | Sí | **No** |  |
| `src/tianguis/mcp_server/issue_token.py:37` · `main` | **No** | Sí | Sí |  |
| `src/tianguis/mcp_server/ratelimit.py:25` · `RateLimitExceededError.__init__` | Sí | **No** | **No** |  |
| `src/tianguis/mcp_server/ratelimit.py:30` · `RateLimitExceededError.retry_after` | Sí | **No** | **No** |  |
| `src/tianguis/mcp_server/ratelimit.py:69` · `sliding_window_decision` | Sí | **No** | Sí | Espejo puro que check/Lua no invoca: falta validación integrada de paridad o eliminar duplicación. |
| `src/tianguis/mcp_server/ratelimit.py:91` · `_build_member` | Sí | Sí | **No** |  |
| `src/tianguis/mcp_server/ratelimit.py:106` · `SlidingWindowRateLimiter.__init__` | Sí | Sí | **No** |  |
| `src/tianguis/mcp_server/ratelimit.py:127` · `SlidingWindowRateLimiter.check` | Sí | Sí | **No** |  |
| `src/tianguis/mcp_server/serve.py:23` · `main` | Sí | **No** | Sí | I manual HTTP en audit probe; el snapshot reemplaza uvicorn.run, no sustituye integración versionada. |
| `src/tianguis/mcp_server/tools.py:77` · `_is_empty` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:86` · `_prune` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:96` · `_compact` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:101` · `_price_json` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:106` · `_ad_summary` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:124` · `_log_ok` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:131` · `_log_error` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:142` · `_require_agent_and_rate` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:155` · `_validate_tool_limit` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:163` · `_validate_subcat_or_raise` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:171` · `_decode_cursor_or_raise` | Sí | Sí | **No** |  |
| `src/tianguis/mcp_server/tools.py:181` · `_parse_ad_id` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:189` · `_validate_post_input` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:215` · `_validate_attributes` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:234` · `list_taxonomy_impl` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:256` · `post_ad_impl` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:307` · `search_ads_impl` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:345` · `get_ad_impl` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:375` · `my_ads_impl` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:405` · `close_ad_impl` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:449` · `StableJsonErrorTool.run` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:475` · `_add_tool` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:486` · `register_tools` | Sí | Sí | Sí |  |
| `src/tianguis/mcp_server/tools.py:489` · `register_tools.list_taxonomy` | Sí | Sí | Sí | Wrapper de una llamada; U/R vía list_taxonomy_impl; documentar excepción de helper trivial en MR. |
| `src/tianguis/mcp_server/tools.py:493` · `register_tools.post_ad` | Sí | Sí | Sí | Wrapper de una llamada; U/R vía post_ad_impl; documentar excepción de helper trivial en MR. |
| `src/tianguis/mcp_server/tools.py:514` · `register_tools.search_ads` | Sí | Sí | Sí | Wrapper de una llamada; U/R vía search_ads_impl; documentar excepción de helper trivial en MR. |
| `src/tianguis/mcp_server/tools.py:525` · `register_tools.get_ad` | Sí | Sí | Sí | Wrapper de una llamada; U/R vía get_ad_impl; documentar excepción de helper trivial en MR. |
| `src/tianguis/mcp_server/tools.py:529` · `register_tools.my_ads` | Sí | Sí | Sí | Wrapper de una llamada; U/R vía my_ads_impl; documentar excepción de helper trivial en MR. |
| `src/tianguis/mcp_server/tools.py:533` · `register_tools.close_ad` | Sí | Sí | Sí | Wrapper de una llamada; U/R vía close_ad_impl; documentar excepción de helper trivial en MR. |
| `tests/conftest.py:33` · `_isolate_tianguis_env` | Sí | Sí | **No** | Revisión manual: coverage source=tianguis no instrumenta infraestructura de tests. |
| `tests/integration/conftest.py:89` · `external_postgres_url` | Sí | Sí | Sí | Revisión manual: coverage source=tianguis no instrumenta infraestructura de tests. |
| `tests/integration/conftest.py:94` · `external_redis_url` | Sí | Sí | Sí | Revisión manual: coverage source=tianguis no instrumenta infraestructura de tests. |
| `tests/integration/conftest.py:99` · `parse_redis_url` | Sí | **No** | Sí | Revisión manual: coverage source=tianguis no instrumenta infraestructura de tests. |
| `tests/integration/conftest.py:138` · `postgres_dsn` | Sí | Sí | Sí | Revisión manual: coverage source=tianguis no instrumenta infraestructura de tests. |
| `tests/integration/conftest.py:162` · `redis_address` | Sí | Sí | Sí | Revisión manual: coverage source=tianguis no instrumenta infraestructura de tests. |

## Referencias de pruebas por función

### `src/tianguis/db/cache.py:25` · `taxonomy_entry`

- unit: `tests/unit/test_cache.py::test_taxonomy_entry__includes_non_empty_synonyms_and_excludes`; `tests/unit/test_cache.py::test_taxonomy_entry__omits_empty_lists_and_none_schema`.
- integration: `tests/integration/test_cache.py::test_seed_cli__invalidates_taxonomy_cache_and_cache_reads_through`; `tests/integration/test_cache.py::test_taxonomy_cache__list_children_against_real_services`.
- regression: `tests/regression/test_snapshot_cache.py::test_taxonomy_entry__golden_snapshot`.

### `src/tianguis/db/cache.py:47` · `invalidate_taxonomy_cache`

- unit: `tests/unit/test_cache.py::test_invalidate_taxonomy_cache__returns_one_when_key_exists`; `tests/unit/test_cache.py::test_invalidate_taxonomy_cache__returns_zero_when_key_missing`.
- integration: `tests/integration/test_cache.py::test_seed_cli__invalidates_taxonomy_cache_and_cache_reads_through`.
- regression: `tests/regression/test_snapshot_seed.py::test_snapshot_seed__cli_output_matches_golden`.

### `src/tianguis/db/cache.py:55` · `TaxonomyCache.__init__`

- unit: `tests/unit/test_mcp_test_client.py::test_mcp_test_client__init__keeps_reference_to_app`; `tests/unit/test_mcp_test_client.py::test_mcp_test_client__initialize_returns_server_info`.
- integration: `tests/integration/test_cache.py::test_seed_cli__invalidates_taxonomy_cache_and_cache_reads_through`; `tests/integration/test_cache.py::test_taxonomy_cache__list_children_against_real_services`.
- regression: `tests/regression/test_snapshot_mcp_test_client.py::test_mcp_test_client__initialize_snapshot`.

### `src/tianguis/db/cache.py:68` · `TaxonomyCache.list_all`

- unit: `tests/unit/test_cache.py::test_taxonomy_cache__list_all__misses_then_hits_postgres_once`; `tests/unit/test_cache.py::test_taxonomy_cache__list_all__reads_from_redis_without_postgres`.
- integration: `tests/integration/test_cache.py::test_seed_cli__invalidates_taxonomy_cache_and_cache_reads_through`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: **Falta**.

### `src/tianguis/db/cache.py:72` · `TaxonomyCache.list_children`

- unit: `tests/unit/test_cache.py::test_taxonomy_cache__list_children__filters_by_parent`; `tests/unit/test_cache.py::test_taxonomy_cache__list_children__unknown_parent_is_empty`.
- integration: `tests/integration/test_cache.py::test_taxonomy_cache__list_children_against_real_services`.
- regression: `tests/regression/test_snapshot_tools.py::test_list_taxonomy_impl__happy_path_snapshot`.

### `src/tianguis/db/cache.py:76` · `TaxonomyCache._load`

- unit: `tests/unit/test_cache.py::test_taxonomy_cache__list_all__misses_then_hits_postgres_once`; `tests/unit/test_cache.py::test_taxonomy_cache__list_all__reads_from_redis_without_postgres`.
- integration: `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_tools.py::test_list_taxonomy_impl__happy_path_snapshot`.

### `src/tianguis/db/cache.py:92` · `_load_categories`

- unit: `tests/unit/test_cache.py::test_taxonomy_cache__list_all__misses_then_hits_postgres_once`; `tests/unit/test_cache.py::test_taxonomy_cache__list_children__filters_by_parent`.
- integration: `tests/integration/test_cache.py::test_seed_cli__invalidates_taxonomy_cache_and_cache_reads_through`; `tests/integration/test_cache.py::test_taxonomy_cache__list_children_against_real_services`.
- regression: `tests/regression/test_snapshot_tools.py::test_list_taxonomy_impl__happy_path_snapshot`.

### `src/tianguis/db/repositories.py:153` · `AdsRepository.search_visible`

- unit: `tests/unit/test_tools.py::test_search_visible__applies_jsonb_containment_only_with_filters`; `tests/unit/test_tools.py::test_search_visible__applies_keyset_position_cursor`.
- integration: `tests/integration/test_tools.py::test_search_ads__pagination_filters_and_visibility`.
- regression: `tests/regression/test_snapshot_tools.py::test_ads_repository__search_visible_paging_golden_snapshot`.

### `src/tianguis/db/repositories.py:192` · `AdsRepository.list_by_agent`

- unit: `tests/unit/test_tools.py::test_list_by_agent__filters_by_agent_all_statuses_with_keyset`; `tests/unit/test_tools.py::test_list_by_agent__returns_position_of_last_when_more_pages`.
- integration: `tests/integration/test_tools.py::test_my_ads__lists_only_own_ads_with_cursor`; `tests/integration/test_tools.py::test_search_ads__pagination_filters_and_visibility`.
- regression: `tests/regression/test_snapshot_tools.py::test_my_ads_impl__happy_path_snapshot`.

### `src/tianguis/db/repositories.py:220` · `AdsRepository._page_with_position`

- unit: `tests/unit/test_tools.py::test_list_by_agent__filters_by_agent_all_statuses_with_keyset`; `tests/unit/test_tools.py::test_list_by_agent__returns_position_of_last_when_more_pages`.
- integration: `tests/integration/test_tools.py::test_my_ads__lists_only_own_ads_with_cursor`; `tests/integration/test_tools.py::test_search_ads__pagination_filters_and_visibility`.
- regression: `tests/regression/test_snapshot_tools.py::test_ads_repository__search_visible_paging_golden_snapshot`; `tests/regression/test_snapshot_tools.py::test_my_ads_impl__happy_path_snapshot`.

### `src/tianguis/db/repositories.py:247` · `AgentsRepository.__init__`

- unit: `tests/unit/test_auth.py::test_auth_service_authenticate__inactive_agent_returns_none`; `tests/unit/test_auth.py::test_auth_service_authenticate__unknown_token_returns_none`.
- integration: `tests/integration/test_auth.py::test_agents_repository__create_and_get_by_token_hash_real_postgres`; `tests/integration/test_auth.py::test_agents_repository__get_by_token_hash_missing_returns_none`.
- regression: **Falta**.

### `src/tianguis/db/repositories.py:250` · `AgentsRepository.get_by_token_hash`

- unit: `tests/unit/test_auth.py::test_auth_service_authenticate__inactive_agent_returns_none`; `tests/unit/test_auth.py::test_auth_service_authenticate__unknown_token_returns_none`.
- integration: `tests/integration/test_auth.py::test_agents_repository__create_and_get_by_token_hash_real_postgres`; `tests/integration/test_auth.py::test_agents_repository__get_by_token_hash_missing_returns_none`.
- regression: **Falta**.

### `src/tianguis/db/repositories.py:257` · `AgentsRepository.create`

- unit: **Falta**.
- integration: `tests/integration/test_auth.py::test_agents_repository__create_and_get_by_token_hash_real_postgres`; `tests/integration/test_auth.py::test_issue_token_main__creates_row_and_prints_token_once`.
- regression: **Falta**.

### `src/tianguis/db/seed.py:168` · `_invalidate_cache`

- unit: `tests/unit/test_seed.py::test_invalidate_cache__deletes_key_and_closes_client`.
- integration: `tests/integration/test_cache.py::test_seed_cli__invalidates_taxonomy_cache_and_cache_reads_through`.
- regression: `tests/regression/test_snapshot_seed.py::test_snapshot_seed__cli_output_matches_golden`.

### `src/tianguis/db/seed.py:177` · `_build_parser`

- unit: `tests/unit/test_seed.py::test_main__defaults_redis_url_from_settings`; `tests/unit/test_seed.py::test_main__defaults_to_settings_dsn_and_repository_seed`.
- integration: `tests/integration/test_cache.py::test_seed_cli__invalidates_taxonomy_cache_and_cache_reads_through`.
- regression: `tests/regression/test_snapshot_seed.py::test_snapshot_seed__cli_error_output_matches_golden`; `tests/regression/test_snapshot_seed.py::test_snapshot_seed__cli_output_matches_golden`.

### `src/tianguis/db/seed.py:204` · `main`

- unit: `tests/unit/test_seed.py::test_main__defaults_redis_url_from_settings`; `tests/unit/test_seed.py::test_main__defaults_to_settings_dsn_and_repository_seed`.
- integration: `tests/integration/test_cache.py::test_seed_cli__invalidates_taxonomy_cache_and_cache_reads_through`.
- regression: `tests/regression/test_snapshot_seed.py::test_snapshot_seed__cli_error_output_matches_golden`; `tests/regression/test_snapshot_seed.py::test_snapshot_seed__cli_output_matches_golden`.

### `src/tianguis/logging.py:33` · `redact_sensitive`

- unit: `tests/unit/test_logging.py::test_redact_sensitive__handles_missing_keys`; `tests/unit/test_logging.py::test_redact_sensitive__keeps_non_sensitive_keys`.
- integration: **Falta**.
- regression: `tests/regression/test_snapshot_logging.py::test_configure_logging__redacted_event_line_golden_snapshot`; `tests/regression/test_snapshot_tools.py::test_close_ad_impl__forbidden_error_snapshot`.

### `src/tianguis/logging.py:43` · `configure_logging`

- unit: `tests/unit/test_logging.py::test_configure_logging__chain_renders_json_without_sensitive_keys`; `tests/unit/test_logging.py::test_configure_logging__first_processor_is_redact_sensitive`.
- integration: **Falta**.
- regression: `tests/regression/test_snapshot_logging.py::test_configure_logging__redacted_event_line_golden_snapshot`.

### `src/tianguis/mcp_server/app.py:44` · `build_server`

- unit: `tests/unit/test_app.py::test_build_server__components_are_the_services_of_tools`; `tests/unit/test_app.py::test_build_server__wires_cache_ttl_and_pepper_from_settings`.
- integration: `tests/integration/test_mcp_client.py::test_get_settings__create_app_uses_environment`; `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`.
- regression: `tests/regression/test_snapshot_fixtures.py::test_fixtures__identity_snapshot`; `tests/regression/test_snapshot_mcp_server.py::test_create_app__server_metadata_snapshot`.

### `src/tianguis/mcp_server/app.py:86` · `create_app`

- unit: `tests/unit/test_app.py::test_create_app__falls_back_to_get_settings`; `tests/unit/test_app.py::test_create_app__registers_fase2_tools`.
- integration: `tests/integration/test_mcp_client.py::test_get_settings__create_app_uses_environment`.
- regression: `tests/regression/test_snapshot_mcp_server.py::test_create_app__server_metadata_snapshot`.

### `src/tianguis/mcp_server/app.py:97` · `create_http_app`

- unit: `tests/unit/test_app.py::test_create_http_app__returns_pure_asgi_callable`.
- integration: **Falta**.
- regression: `tests/regression/test_snapshot_tools.py::test_serve_main__uvicorn_invocation_golden_snapshot`.

### `src/tianguis/mcp_server/app.py:107` · `main`

- unit: `tests/unit/test_app.py::test_main__configures_logging_and_serves_with_uvicorn`.
- integration: **Falta**.
- regression: **Falta**.

### `src/tianguis/mcp_server/auth.py:41` · `new_agent_token`

- unit: `tests/unit/test_auth.py::test_new_agent_token__length_alphabet_and_uniqueness`.
- integration: `tests/integration/test_auth.py::test_agents_repository__create_and_get_by_token_hash_real_postgres`; `tests/integration/test_auth.py::test_auth_service_authenticate__inactive_agent_returns_none`.
- regression: `tests/regression/test_snapshot_auth.py::test_issue_token_main__stdout_shape_snapshot`.

### `src/tianguis/mcp_server/auth.py:46` · `hash_token`

- unit: `tests/unit/test_auth.py::test_hash_token__deterministic_and_hex64`; `tests/unit/test_auth.py::test_hash_token__format_is_pepper_colon_token`.
- integration: `tests/integration/test_auth.py::test_hash_token__same_token_changes_with_pepper`.
- regression: `tests/regression/test_snapshot_auth.py::test_issue_token_main__stdout_shape_snapshot`.

### `src/tianguis/mcp_server/auth.py:51` · `parse_bearer`

- unit: `tests/unit/test_auth.py::test_parse_bearer__invalid_inputs_return_none`; `tests/unit/test_auth.py::test_parse_bearer__valid_and_case_insensitive`.
- integration: `tests/integration/test_auth.py::test_bearer_auth_middleware__httpx_end_to_end`.
- regression: `tests/regression/test_snapshot_auth.py::test_bearer_auth_middleware__missing_header_same_401_snapshot`; `tests/regression/test_snapshot_auth.py::test_bearer_auth_middleware__unauthorized_401_json_snapshot`.

### `src/tianguis/mcp_server/auth.py:65` · `verify_token_hash`

- unit: `tests/unit/test_auth.py::test_verify_token_hash__equal_true_distinct_false`.
- integration: `tests/integration/test_auth.py::test_auth_service_authenticate__resolves_agent_from_real_postgres`; `tests/integration/test_auth.py::test_bearer_auth_middleware__httpx_end_to_end`.
- regression: **Falta**.

### `src/tianguis/mcp_server/auth.py:75` · `get_current_agent`

- unit: `tests/unit/test_auth.py::test_bearer_auth_middleware__non_http_scope_passthrough`; `tests/unit/test_auth.py::test_bearer_auth_middleware__valid_token_calls_app_and_sets_contextvar`.
- integration: `tests/integration/test_auth.py::test_bearer_auth_middleware__httpx_end_to_end`.
- regression: **Falta**.

### `src/tianguis/mcp_server/auth.py:80` · `set_current_agent`

- unit: `tests/unit/test_auth.py::test_set_current_agent__sets_and_restores_contextvar`.
- integration: `tests/integration/test_auth.py::test_bearer_auth_middleware__httpx_end_to_end`; `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`.
- regression: `tests/regression/test_snapshot_tools.py::test_close_ad_impl__forbidden_error_snapshot`; `tests/regression/test_snapshot_tools.py::test_close_ad_impl__happy_path_snapshot`.

### `src/tianguis/mcp_server/auth.py:87` · `require_agent`

- unit: `tests/unit/test_auth.py::test_require_agent__raises_unauthorized_when_missing`; `tests/unit/test_auth.py::test_require_agent__returns_current_agent_when_set`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_tools.py::test_close_ad_impl__forbidden_error_snapshot`; `tests/regression/test_snapshot_tools.py::test_close_ad_impl__happy_path_snapshot`.

### `src/tianguis/mcp_server/auth.py:98` · `AuthService.__init__`

- unit: `tests/unit/test_mcp_test_client.py::test_mcp_test_client__init__keeps_reference_to_app`; `tests/unit/test_mcp_test_client.py::test_mcp_test_client__initialize_returns_server_info`.
- integration: `tests/integration/test_auth.py::test_auth_service_authenticate__inactive_agent_returns_none`; `tests/integration/test_auth.py::test_auth_service_authenticate__resolves_agent_from_real_postgres`.
- regression: `tests/regression/test_snapshot_mcp_test_client.py::test_mcp_test_client__initialize_snapshot`.

### `src/tianguis/mcp_server/auth.py:102` · `AuthService.authenticate`

- unit: `tests/unit/test_auth.py::test_auth_service_authenticate__inactive_agent_returns_none`; `tests/unit/test_auth.py::test_auth_service_authenticate__unknown_token_returns_none`.
- integration: `tests/integration/test_auth.py::test_auth_service_authenticate__inactive_agent_returns_none`; `tests/integration/test_auth.py::test_auth_service_authenticate__resolves_agent_from_real_postgres`.
- regression: **Falta**.

### `src/tianguis/mcp_server/auth.py:120` · `_authorization_header`

- unit: `tests/unit/test_auth.py::test_bearer_auth_middleware__invalid_scheme_or_token_401`; `tests/unit/test_auth.py::test_bearer_auth_middleware__missing_header_401_and_app_not_called`.
- integration: `tests/integration/test_auth.py::test_bearer_auth_middleware__httpx_end_to_end`.
- regression: `tests/regression/test_snapshot_auth.py::test_bearer_auth_middleware__missing_header_same_401_snapshot`; `tests/regression/test_snapshot_auth.py::test_bearer_auth_middleware__unauthorized_401_json_snapshot`.

### `src/tianguis/mcp_server/auth.py:137` · `BearerAuthMiddleware.__init__`

- unit: `tests/unit/test_app.py::test_create_http_app__returns_pure_asgi_callable`; `tests/unit/test_app.py::test_main__configures_logging_and_serves_with_uvicorn`.
- integration: `tests/integration/test_auth.py::test_bearer_auth_middleware__httpx_end_to_end`.
- regression: `tests/regression/test_snapshot_auth.py::test_bearer_auth_middleware__missing_header_same_401_snapshot`; `tests/regression/test_snapshot_auth.py::test_bearer_auth_middleware__unauthorized_401_json_snapshot`.

### `src/tianguis/mcp_server/auth.py:141` · `BearerAuthMiddleware.__call__`

- unit: `tests/unit/test_auth.py::test_bearer_auth_middleware__missing_header_401_and_app_not_called`; `tests/unit/test_auth.py::test_bearer_auth_middleware__valid_token_calls_app_and_sets_contextvar`.
- integration: `tests/integration/test_auth.py::test_bearer_auth_middleware__httpx_end_to_end`.
- regression: `tests/regression/test_snapshot_auth.py::test_bearer_auth_middleware__missing_header_same_401_snapshot`; `tests/regression/test_snapshot_auth.py::test_bearer_auth_middleware__unauthorized_401_json_snapshot`.

### `src/tianguis/mcp_server/cursors.py:30` · `encode_cursor`

- unit: `tests/unit/test_cursors.py::test_decode_cursor__reverses_encode_cursor_exactly_for_multiple_pairs`; `tests/unit/test_cursors.py::test_encode_cursor__differs_for_other_ad_id`.
- integration: `tests/integration/test_tools.py::test_my_ads__lists_only_own_ads_with_cursor`; `tests/integration/test_tools.py::test_search_ads__pagination_filters_and_visibility`.
- regression: `tests/regression/test_snapshot_cursors.py::test_encode_cursor__signed_format_golden_snapshot`.

### `src/tianguis/mcp_server/cursors.py:49` · `decode_cursor`

- unit: `tests/unit/test_cursors.py::test_decode_cursor__always_raises_cursor_error_never_any_other_exception`; `tests/unit/test_cursors.py::test_decode_cursor__distinct_cursors_decode_to_distinct_positions`.
- integration: `tests/integration/test_tools.py::test_my_ads__lists_only_own_ads_with_cursor`; `tests/integration/test_tools.py::test_search_ads__pagination_filters_and_visibility`.
- regression: `tests/regression/test_snapshot_cursors.py::test_encode_cursor__signed_format_golden_snapshot`.

### `src/tianguis/mcp_server/cursors.py:74` · `_decode_cursor`

- unit: `tests/unit/test_cursors.py::test_decode_cursor__always_raises_cursor_error_never_any_other_exception`; `tests/unit/test_cursors.py::test_decode_cursor__distinct_cursors_decode_to_distinct_positions`.
- integration: `tests/integration/test_tools.py::test_my_ads__lists_only_own_ads_with_cursor`; `tests/integration/test_tools.py::test_search_ads__pagination_filters_and_visibility`.
- regression: `tests/regression/test_snapshot_cursors.py::test_encode_cursor__signed_format_golden_snapshot`.

### `src/tianguis/mcp_server/cursors.py:103` · `_b64url_encode`

- unit: `tests/unit/test_cursors.py::test_decode_cursor__always_raises_cursor_error_never_any_other_exception`; `tests/unit/test_cursors.py::test_decode_cursor__distinct_cursors_decode_to_distinct_positions`.
- integration: `tests/integration/test_tools.py::test_my_ads__lists_only_own_ads_with_cursor`; `tests/integration/test_tools.py::test_search_ads__pagination_filters_and_visibility`.
- regression: `tests/regression/test_snapshot_cursors.py::test_encode_cursor__signed_format_golden_snapshot`; `tests/regression/test_snapshot_tools.py::test_my_ads_impl__happy_path_snapshot`.

### `src/tianguis/mcp_server/cursors.py:108` · `_b64url_decode`

- unit: `tests/unit/test_cursors.py::test_decode_cursor__always_raises_cursor_error_never_any_other_exception`; `tests/unit/test_cursors.py::test_decode_cursor__distinct_cursors_decode_to_distinct_positions`.
- integration: `tests/integration/test_tools.py::test_my_ads__lists_only_own_ads_with_cursor`; `tests/integration/test_tools.py::test_search_ads__pagination_filters_and_visibility`.
- regression: `tests/regression/test_snapshot_cursors.py::test_encode_cursor__signed_format_golden_snapshot`.

### `src/tianguis/mcp_server/cursors.py:114` · `_sign`

- unit: `tests/unit/test_cursors.py::test_decode_cursor__rejects_signed_json_that_is_not_a_cursor_payload`; `tests/unit/test_cursors.py::test_decode_cursor__rejects_signed_payload_with_invalid_uuid`.
- integration: `tests/integration/test_tools.py::test_my_ads__lists_only_own_ads_with_cursor`; `tests/integration/test_tools.py::test_search_ads__pagination_filters_and_visibility`.
- regression: `tests/regression/test_snapshot_cursors.py::test_encode_cursor__signed_format_golden_snapshot`.

### `src/tianguis/mcp_server/errors.py:25` · `_is_empty`

- unit: `tests/unit/test_auth.py::test_bearer_auth_middleware__invalid_scheme_or_token_401`; `tests/unit/test_auth.py::test_bearer_auth_middleware__missing_header_401_and_app_not_called`.
- integration: `tests/integration/test_auth.py::test_bearer_auth_middleware__httpx_end_to_end`; `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`.
- regression: `tests/regression/test_snapshot_auth.py::test_bearer_auth_middleware__missing_header_same_401_snapshot`; `tests/regression/test_snapshot_auth.py::test_bearer_auth_middleware__unauthorized_401_json_snapshot`.

### `src/tianguis/mcp_server/errors.py:36` · `error_payload`

- unit: `tests/unit/test_errors.py::test_error_payload__code_only_is_minimal`; `tests/unit/test_errors.py::test_error_payload__keeps_code_detail_and_extras`.
- integration: `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_auth.py::test_bearer_auth_middleware__missing_header_same_401_snapshot`; `tests/regression/test_snapshot_auth.py::test_bearer_auth_middleware__unauthorized_401_json_snapshot`.

### `src/tianguis/mcp_server/errors.py:54` · `TianguisError.__init__`

- unit: `tests/unit/test_auth.py::test_require_agent__raises_unauthorized_when_missing`; `tests/unit/test_errors.py::test_tianguis_error__is_a_tool_error_subclass`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_auth.py::test_tianguis_error_unauthorized__payload_snapshot`; `tests/regression/test_snapshot_tools.py::test_close_ad_impl__forbidden_error_snapshot`.

### `src/tianguis/mcp_server/errors.py:60` · `TianguisError.payload`

- unit: `tests/unit/test_errors.py::test_tianguis_error__message_is_compact_json_of_payload`; `tests/unit/test_errors.py::test_tianguis_error__payload_and_code_properties`.
- integration: **Falta**.
- regression: `tests/regression/test_snapshot_auth.py::test_tianguis_error_unauthorized__payload_snapshot`.

### `src/tianguis/mcp_server/errors.py:65` · `TianguisError.code`

- unit: `tests/unit/test_errors.py::test_tianguis_error__payload_and_code_properties`; `tests/unit/test_tools.py::test_post_ad_impl__root_code_as_subcat_raises_invalid_subcat`.
- integration: `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_auth.py::test_tianguis_error_unauthorized__payload_snapshot`; `tests/regression/test_snapshot_tools.py::test_close_ad_impl__forbidden_error_snapshot`.

### `src/tianguis/mcp_server/issue_token.py:24` · `_create_agent_in_db`

- unit: **Falta**.
- integration: `tests/integration/test_auth.py::test_issue_token_main__creates_row_and_prints_token_once`; `tests/integration/test_auth.py::test_issue_token_main__unreachable_dsn_fails_clean`.
- regression: **Falta**.

### `src/tianguis/mcp_server/issue_token.py:37` · `main`

- unit: **Falta**.
- integration: `tests/integration/test_auth.py::test_issue_token_main__creates_row_and_prints_token_once`; `tests/integration/test_auth.py::test_issue_token_main__missing_display_name_fails_clean`.
- regression: `tests/regression/test_snapshot_auth.py::test_issue_token_main__stdout_shape_snapshot`.

### `src/tianguis/mcp_server/ratelimit.py:25` · `RateLimitExceededError.__init__`

- unit: `tests/unit/test_ratelimit.py::test_rate_limit_exceeded_error__fields_and_value`.
- integration: **Falta**.
- regression: **Falta**.

### `src/tianguis/mcp_server/ratelimit.py:30` · `RateLimitExceededError.retry_after`

- unit: `tests/unit/test_ratelimit.py::test_rate_limit_exceeded_error__fields_and_value`.
- integration: **Falta**.
- regression: **Falta**.

### `src/tianguis/mcp_server/ratelimit.py:69` · `sliding_window_decision`

- unit: `tests/unit/test_ratelimit.py::test_sliding_window_decision__allows_below_max`; `tests/unit/test_ratelimit.py::test_sliding_window_decision__denies_when_count_exceeds_max`.
- integration: **Falta**.
- regression: `tests/regression/test_snapshot_ratelimit.py::test_sliding_window_decision__golden_table_snapshot`.

### `src/tianguis/mcp_server/ratelimit.py:91` · `_build_member`

- unit: `tests/unit/test_ratelimit.py::test_build_member__unique_even_with_same_clock`.
- integration: `tests/integration/test_ratelimit.py::test_sliding_window_rate_limiter_check__allows_max_then_denies_with_retry`; `tests/integration/test_ratelimit.py::test_sliding_window_rate_limiter_check__atomic_under_concurrency`.
- regression: **Falta**.

### `src/tianguis/mcp_server/ratelimit.py:106` · `SlidingWindowRateLimiter.__init__`

- unit: `tests/unit/test_mcp_test_client.py::test_mcp_test_client__init__keeps_reference_to_app`; `tests/unit/test_mcp_test_client.py::test_mcp_test_client__initialize_returns_server_info`.
- integration: `tests/integration/test_mcp_client.py::test_get_settings__create_app_uses_environment`; `tests/integration/test_ratelimit.py::test_sliding_window_rate_limiter_check__allows_max_then_denies_with_retry`.
- regression: `tests/regression/test_snapshot_mcp_test_client.py::test_mcp_test_client__initialize_snapshot`.

### `src/tianguis/mcp_server/ratelimit.py:127` · `SlidingWindowRateLimiter.check`

- unit: `tests/unit/test_ratelimit.py::test_sliding_window_rate_limiter_check__builds_single_atomic_eval`; `tests/unit/test_ratelimit.py::test_sliding_window_rate_limiter_check__maps_denied_response_to_seconds`.
- integration: `tests/integration/test_ratelimit.py::test_sliding_window_rate_limiter_check__allows_max_then_denies_with_retry`; `tests/integration/test_ratelimit.py::test_sliding_window_rate_limiter_check__atomic_under_concurrency`.
- regression: **Falta**.

### `src/tianguis/mcp_server/serve.py:23` · `main`

- unit: `tests/unit/test_app.py::test_serve_main__host_port_flags_override_settings`; `tests/unit/test_app.py::test_serve_main__uses_settings_host_and_port`.
- integration: **Falta**.
- regression: `tests/regression/test_snapshot_tools.py::test_serve_main__uvicorn_invocation_golden_snapshot`.

### `src/tianguis/mcp_server/tools.py:77` · `_is_empty`

- unit: `tests/unit/test_tools.py::test_close_ad_impl__already_closed_is_idempotent`; `tests/unit/test_tools.py::test_close_ad_impl__owner_closes_ad`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_tools.py::test_close_ad_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_get_ad_impl__happy_path_snapshot`.

### `src/tianguis/mcp_server/tools.py:86` · `_prune`

- unit: `tests/unit/test_tools.py::test_get_ad_impl__prunes_empty_optional_fields`; `tests/unit/test_tools.py::test_prune__keeps_zero_and_false`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_tools.py::test_close_ad_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_get_ad_impl__happy_path_snapshot`.

### `src/tianguis/mcp_server/tools.py:96` · `_compact`

- unit: `tests/unit/test_tools.py::test_compact__json_without_spaces`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_tools.py::test_close_ad_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_get_ad_impl__happy_path_snapshot`.

### `src/tianguis/mcp_server/tools.py:101` · `_price_json`

- unit: `tests/unit/test_tools.py::test_get_ad_impl__prunes_empty_optional_fields`; `tests/unit/test_tools.py::test_get_ad_impl__returns_metadata_and_separated_untrusted_text`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_tools.py::test_get_ad_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_my_ads_impl__happy_path_snapshot`.

### `src/tianguis/mcp_server/tools.py:106` · `_ad_summary`

- unit: `tests/unit/test_tools.py::test_my_ads_impl__returns_agent_ads_with_signed_cursor`; `tests/unit/test_tools.py::test_search_ads_impl__happy_path_prunes_empty_fields`.
- integration: `tests/integration/test_tools.py::test_my_ads__lists_only_own_ads_with_cursor`; `tests/integration/test_tools.py::test_search_ads__pagination_filters_and_visibility`.
- regression: `tests/regression/test_snapshot_tools.py::test_my_ads_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_search_ads_impl__happy_path_snapshot`.

### `src/tianguis/mcp_server/tools.py:124` · `_log_ok`

- unit: `tests/unit/test_tools.py::test_close_ad_impl__already_closed_is_idempotent`; `tests/unit/test_tools.py::test_close_ad_impl__owner_closes_ad`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_tools.py::test_close_ad_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_get_ad_impl__happy_path_snapshot`.

### `src/tianguis/mcp_server/tools.py:131` · `_log_error`

- unit: `tests/unit/test_tools.py::test_all_tools__unauthorized_without_agent[close_ad]`; `tests/unit/test_tools.py::test_all_tools__unauthorized_without_agent[get_ad]`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_tools.py::test_close_ad_impl__forbidden_error_snapshot`; `tests/regression/test_snapshot_tools.py::test_get_ad_impl__not_found_error_snapshot`.

### `src/tianguis/mcp_server/tools.py:142` · `_require_agent_and_rate`

- unit: `tests/unit/test_tools.py::test_require_agent_and_rate__passes_when_allowed`; `tests/unit/test_tools.py::test_require_agent_and_rate__rate_limited_with_int_retry_after`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_tools.py::test_close_ad_impl__forbidden_error_snapshot`; `tests/regression/test_snapshot_tools.py::test_close_ad_impl__happy_path_snapshot`.

### `src/tianguis/mcp_server/tools.py:155` · `_validate_tool_limit`

- unit: `tests/unit/test_tools.py::test_my_ads_impl__limit_and_cursor_validations`; `tests/unit/test_tools.py::test_my_ads_impl__returns_agent_ads_with_signed_cursor`.
- integration: `tests/integration/test_tools.py::test_my_ads__lists_only_own_ads_with_cursor`; `tests/integration/test_tools.py::test_search_ads__pagination_filters_and_visibility`.
- regression: `tests/regression/test_snapshot_tools.py::test_my_ads_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_search_ads_impl__happy_path_snapshot`.

### `src/tianguis/mcp_server/tools.py:163` · `_validate_subcat_or_raise`

- unit: `tests/unit/test_tools.py::test_post_ad_impl__attributes_outside_schema_detail_has_path`; `tests/unit/test_tools.py::test_post_ad_impl__happy_path_creates_pending_ad`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_tools.py::test_post_ad_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_post_ad_impl__invalid_subcat_error_snapshot`.

### `src/tianguis/mcp_server/tools.py:171` · `_decode_cursor_or_raise`

- unit: `tests/unit/test_tools.py::test_my_ads_impl__limit_and_cursor_validations`; `tests/unit/test_tools.py::test_search_ads_impl__tampered_cursor_raises_not_found`.
- integration: `tests/integration/test_tools.py::test_my_ads__lists_only_own_ads_with_cursor`; `tests/integration/test_tools.py::test_search_ads__pagination_filters_and_visibility`.
- regression: **Falta**.

### `src/tianguis/mcp_server/tools.py:181` · `_parse_ad_id`

- unit: `tests/unit/test_tools.py::test_close_ad_impl__already_closed_is_idempotent`; `tests/unit/test_tools.py::test_close_ad_impl__missing_ad_not_found`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_tools.py::test_close_ad_impl__forbidden_error_snapshot`; `tests/regression/test_snapshot_tools.py::test_close_ad_impl__happy_path_snapshot`.

### `src/tianguis/mcp_server/tools.py:189` · `_validate_post_input`

- unit: `tests/unit/test_tools.py::test_post_ad_impl__attributes_outside_schema_detail_has_path`; `tests/unit/test_tools.py::test_post_ad_impl__happy_path_creates_pending_ad`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_tools.py::test_post_ad_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_post_ad_impl__schema_violation_error_snapshot`.

### `src/tianguis/mcp_server/tools.py:215` · `_validate_attributes`

- unit: `tests/unit/test_tools.py::test_post_ad_impl__attributes_outside_schema_detail_has_path`; `tests/unit/test_tools.py::test_post_ad_impl__happy_path_creates_pending_ad`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_tools.py::test_post_ad_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_post_ad_impl__schema_violation_error_snapshot`.

### `src/tianguis/mcp_server/tools.py:234` · `list_taxonomy_impl`

- unit: `tests/unit/test_tools.py::test_list_taxonomy_impl__invalid_cat_raises_invalid_cat`; `tests/unit/test_tools.py::test_list_taxonomy_impl__valid_cat_without_children_not_found`.
- integration: `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`; `tests/integration/test_tools.py::test_list_taxonomy__fills_redis_cache_key`.
- regression: `tests/regression/test_snapshot_tools.py::test_list_taxonomy_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_list_taxonomy_impl__invalid_cat_error_snapshot`.

### `src/tianguis/mcp_server/tools.py:256` · `post_ad_impl`

- unit: `tests/unit/test_tools.py::test_post_ad_impl__attributes_outside_schema_detail_has_path`; `tests/unit/test_tools.py::test_post_ad_impl__happy_path_creates_pending_ad`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_tools.py::test_post_ad_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_post_ad_impl__invalid_subcat_error_snapshot`.

### `src/tianguis/mcp_server/tools.py:307` · `search_ads_impl`

- unit: `tests/unit/test_tools.py::test_search_ads_impl__filters_not_dict_raises_schema_violation`; `tests/unit/test_tools.py::test_search_ads_impl__happy_path_prunes_empty_fields`.
- integration: `tests/integration/test_tools.py::test_search_ads__pagination_filters_and_visibility`.
- regression: `tests/regression/test_snapshot_tools.py::test_search_ads_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_search_ads_impl__rate_limited_error_snapshot`.

### `src/tianguis/mcp_server/tools.py:345` · `get_ad_impl`

- unit: `tests/unit/test_tools.py::test_get_ad_impl__malformed_uuid_raises_not_found`; `tests/unit/test_tools.py::test_get_ad_impl__missing_ad_raises_not_found`.
- integration: `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`; `tests/integration/test_tools.py::test_malformed_uuid__not_found_for_get_my_and_close`.
- regression: `tests/regression/test_snapshot_tools.py::test_get_ad_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_get_ad_impl__not_found_error_snapshot`.

### `src/tianguis/mcp_server/tools.py:375` · `my_ads_impl`

- unit: `tests/unit/test_tools.py::test_my_ads_impl__limit_and_cursor_validations`; `tests/unit/test_tools.py::test_my_ads_impl__returns_agent_ads_with_signed_cursor`.
- integration: `tests/integration/test_tools.py::test_my_ads__lists_only_own_ads_with_cursor`; `tests/integration/test_tools.py::test_search_ads__pagination_filters_and_visibility`.
- regression: `tests/regression/test_snapshot_tools.py::test_my_ads_impl__happy_path_snapshot`.

### `src/tianguis/mcp_server/tools.py:405` · `close_ad_impl`

- unit: `tests/unit/test_tools.py::test_close_ad_impl__already_closed_is_idempotent`; `tests/unit/test_tools.py::test_close_ad_impl__missing_ad_not_found`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_tools.py::test_close_ad_impl__forbidden_error_snapshot`; `tests/regression/test_snapshot_tools.py::test_close_ad_impl__happy_path_snapshot`.

### `src/tianguis/mcp_server/tools.py:449` · `StableJsonErrorTool.run`

- unit: `tests/unit/test_tools.py::test_stable_json_error_tool__keeps_sdk_tool_error_untouched`; `tests/unit/test_tools.py::test_stable_json_error_tool__keeps_tool_error_raised_by_fn_untouched`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`; `tests/integration/test_tools.py::test_error_payloads__all_codes_without_stack_trace`.
- regression: `tests/regression/test_snapshot_tools.py::test_stable_json_error_tool__internal_error_snapshot`.

### `src/tianguis/mcp_server/tools.py:475` · `_add_tool`

- unit: `tests/unit/test_app.py::test_build_server__components_are_the_services_of_tools`; `tests/unit/test_app.py::test_build_server__wires_cache_ttl_and_pepper_from_settings`.
- integration: `tests/integration/test_mcp_client.py::test_get_settings__create_app_uses_environment`; `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`.
- regression: `tests/regression/test_snapshot_fixtures.py::test_fixtures__identity_snapshot`; `tests/regression/test_snapshot_mcp_server.py::test_create_app__server_metadata_snapshot`.

### `src/tianguis/mcp_server/tools.py:486` · `register_tools`

- unit: `tests/unit/test_app.py::test_build_server__components_are_the_services_of_tools`; `tests/unit/test_app.py::test_build_server__wires_cache_ttl_and_pepper_from_settings`.
- integration: `tests/integration/test_mcp_client.py::test_get_settings__create_app_uses_environment`; `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`.
- regression: `tests/regression/test_snapshot_fixtures.py::test_fixtures__identity_snapshot`; `tests/regression/test_snapshot_mcp_server.py::test_create_app__server_metadata_snapshot`.

### `src/tianguis/mcp_server/tools.py:489` · `register_tools.list_taxonomy`

- unit: `tests/unit/test_tools.py::test_all_tools__unauthorized_without_agent[list_taxonomy]`; `tests/unit/test_tools.py::test_list_taxonomy_impl__invalid_cat_raises_invalid_cat`.
- integration: `tests/integration/test_tools.py::test_list_taxonomy__fills_redis_cache_key`; `tests/integration/test_tools.py::test_list_taxonomy__full_children_and_unknown`.
- regression: `tests/regression/test_snapshot_tools.py::test_list_taxonomy_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_list_taxonomy_impl__invalid_cat_error_snapshot`.

### `src/tianguis/mcp_server/tools.py:493` · `register_tools.post_ad`

- unit: `tests/unit/test_tools.py::test_all_tools__unauthorized_without_agent[post_ad]`; `tests/unit/test_tools.py::test_post_ad_impl__attributes_outside_schema_detail_has_path`.
- integration: `tests/integration/test_tools.py::test_post_ad_then_get_ad__pending_and_untrusted_text`.
- regression: `tests/regression/test_snapshot_tools.py::test_post_ad_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_post_ad_impl__invalid_subcat_error_snapshot`.

### `src/tianguis/mcp_server/tools.py:514` · `register_tools.search_ads`

- unit: `tests/unit/test_tools.py::test_all_tools__unauthorized_without_agent[search_ads]`; `tests/unit/test_tools.py::test_search_ads_impl__filters_not_dict_raises_schema_violation`.
- integration: `tests/integration/test_tools.py::test_search_ads__pagination_filters_and_visibility`.
- regression: `tests/regression/test_snapshot_tools.py::test_search_ads_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_search_ads_impl__rate_limited_error_snapshot`.

### `src/tianguis/mcp_server/tools.py:525` · `register_tools.get_ad`

- unit: `tests/unit/test_tools.py::test_all_tools__unauthorized_without_agent[get_ad]`; `tests/unit/test_tools.py::test_get_ad_impl__malformed_uuid_raises_not_found`.
- integration: `tests/integration/test_tools.py::test_post_ad_then_get_ad__pending_and_untrusted_text`.
- regression: `tests/regression/test_snapshot_tools.py::test_get_ad_impl__happy_path_snapshot`; `tests/regression/test_snapshot_tools.py::test_get_ad_impl__not_found_error_snapshot`.

### `src/tianguis/mcp_server/tools.py:529` · `register_tools.my_ads`

- unit: `tests/unit/test_tools.py::test_all_tools__unauthorized_without_agent[my_ads]`; `tests/unit/test_tools.py::test_my_ads_impl__limit_and_cursor_validations`.
- integration: `tests/integration/test_tools.py::test_my_ads__lists_only_own_ads_with_cursor`.
- regression: `tests/regression/test_snapshot_tools.py::test_my_ads_impl__happy_path_snapshot`.

### `src/tianguis/mcp_server/tools.py:533` · `register_tools.close_ad`

- unit: `tests/unit/test_tools.py::test_all_tools__unauthorized_without_agent[close_ad]`; `tests/unit/test_tools.py::test_close_ad_impl__already_closed_is_idempotent`.
- integration: `tests/integration/test_tools.py::test_close_ad__other_agent_forbidden`.
- regression: `tests/regression/test_snapshot_tools.py::test_close_ad_impl__forbidden_error_snapshot`; `tests/regression/test_snapshot_tools.py::test_close_ad_impl__happy_path_snapshot`.

### `tests/conftest.py:33` · `_isolate_tianguis_env`

- unit: `tests/unit/test_integration_fixtures.py`.
- integration: `tests/integration/conftest.py (flujo de fixtures reales)`.
- regression: **Falta**.

### `tests/integration/conftest.py:89` · `external_postgres_url`

- unit: `tests/unit/test_integration_fixtures.py`.
- integration: `tests/integration/conftest.py (flujo de fixtures reales)`.
- regression: `tests/regression/test_snapshot_fixtures.py`.

### `tests/integration/conftest.py:94` · `external_redis_url`

- unit: `tests/unit/test_integration_fixtures.py`.
- integration: `tests/integration/conftest.py (flujo de fixtures reales)`.
- regression: `tests/regression/test_snapshot_fixtures.py`.

### `tests/integration/conftest.py:99` · `parse_redis_url`

- unit: `tests/unit/test_integration_fixtures.py`.
- integration: **Falta**.
- regression: `tests/regression/test_snapshot_fixtures.py`.

### `tests/integration/conftest.py:138` · `postgres_dsn`

- unit: `tests/unit/test_integration_fixtures.py`.
- integration: `tests/integration/conftest.py (flujo de fixtures reales)`.
- regression: `tests/regression/test_snapshot_fixtures.py`.

### `tests/integration/conftest.py:162` · `redis_address`

- unit: `tests/unit/test_integration_fixtures.py`.
- integration: `tests/integration/conftest.py (flujo de fixtures reales)`.
- regression: `tests/regression/test_snapshot_fixtures.py`.

