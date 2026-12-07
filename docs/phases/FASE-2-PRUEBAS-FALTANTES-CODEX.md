# Seguimiento de pruebas faltantes — F2-05

La lista original identificaba huecos en `e5d468a`. Esta revisión verifica implementaciones y referencias actuales; no considera suficiente que la suite tenga más tests. La matriz individual completa está en `docs/phases/FASE-2-MATRIZ-CODEX.md`.

| Función | Tipo antes faltante | Test que cierra el hueco |
|---|---|---|
| `src/tianguis/db/cache.py` · `invalidate_taxonomy_cache` | regression | `tests/regression/test_snapshot_cache.py::test_invalidate_taxonomy_cache__observable_golden` |
| `src/tianguis/db/cache.py` · `TaxonomyCache.list_all` | regression | `tests/regression/test_snapshot_cache.py::test_taxonomycache_list_all__observable_golden` |
| `src/tianguis/db/repositories.py` · `AgentsRepository.__init__` | regression | `tests/regression/test_snapshot_repositories.py::test_agentsrepository_init__observable_golden` |
| `src/tianguis/db/repositories.py` · `AgentsRepository.get_by_token_hash` | regression | `tests/regression/test_snapshot_repositories.py::test_agentsrepository_get_by_token_hash__observable_golden` |
| `src/tianguis/db/repositories.py` · `AgentsRepository.create` | unit | `tests/unit/test_repositories.py::test_agentsrepository_create__happy_edges_and_errors` |
| `src/tianguis/db/repositories.py` · `AgentsRepository.create` | regression | `tests/regression/test_snapshot_repositories.py::test_agentsrepository_create__observable_golden` |
| `src/tianguis/db/seed.py` · `_invalidate_cache` | regression | `tests/regression/test_snapshot_seed.py::test_invalidate_cache__observable_golden` |
| `src/tianguis/logging.py` · `redact_sensitive` | integration | `tests/integration/test_logging.py::test_redact_sensitive__real_entrypoint` |
| `src/tianguis/logging.py` · `configure_logging` | integration | `tests/integration/test_logging.py::test_configure_logging__real_entrypoint` |
| `src/tianguis/mcp_server/app.py` · `create_http_app` | integration | `tests/integration/test_app.py::test_create_http_app__real_entrypoint` |
| `src/tianguis/mcp_server/app.py` · `main` | integration | `tests/integration/test_phase2_policy_completion.py::test_app_main__subprocess_real_sdk` |
| `src/tianguis/mcp_server/app.py` · `main` | regression | `tests/regression/test_snapshot_app.py::test_main__observable_golden` |
| `src/tianguis/mcp_server/auth.py` · `verify_token_hash` | regression | `tests/regression/test_snapshot_auth.py::test_verify_token_hash__observable_golden` |
| `src/tianguis/mcp_server/auth.py` · `get_current_agent` | regression | `tests/regression/test_snapshot_auth.py::test_get_current_agent__observable_golden` |
| `src/tianguis/mcp_server/auth.py` · `AuthService.__init__` | regression | `tests/regression/test_snapshot_auth.py::test_authservice_init__observable_golden` |
| `src/tianguis/mcp_server/auth.py` · `AuthService.authenticate` | regression | `tests/regression/test_snapshot_auth.py::test_authservice_authenticate__observable_golden` |
| `src/tianguis/mcp_server/errors.py` · `TianguisError.payload` | integration | `tests/integration/test_errors.py::test_tianguiserror_payload__real_entrypoint` |
| `src/tianguis/mcp_server/issue_token.py` · `_create_agent_in_db` | unit | `tests/unit/test_issue_token.py::test_create_agent_in_db__happy_edges_and_errors` |
| `src/tianguis/mcp_server/issue_token.py` · `_create_agent_in_db` | regression | `tests/regression/test_snapshot_issue_token.py::test_create_agent_in_db__observable_golden` |
| `src/tianguis/mcp_server/issue_token.py` · `main` | unit | `tests/unit/test_issue_token.py::test_main__happy_edges_and_errors` |
| `src/tianguis/mcp_server/ratelimit.py` · `sliding_window_decision` | integration | `tests/integration/test_ratelimit.py::test_sliding_window_decision__real_entrypoint` |
| `src/tianguis/mcp_server/ratelimit.py` · `SlidingWindowRateLimiter.__init__` | regression | `tests/regression/test_snapshot_ratelimit.py::test_slidingwindowratelimiter_init__observable_golden` |
| `src/tianguis/mcp_server/ratelimit.py` · `SlidingWindowRateLimiter.check` | regression | `tests/regression/test_snapshot_ratelimit.py::test_slidingwindowratelimiter_check__observable_golden` |
| `src/tianguis/mcp_server/serve.py` · `main` | integration | `tests/integration/test_serve.py::test_serve_main__real_entrypoint` |
| `src/tianguis/mcp_server/tools.py` · `_decode_cursor_or_raise` | regression | `tests/regression/test_phase2_policy_completion.py::test_decode_cursor_or_raise__search_page_and_tampering_golden` |
| `tests/conftest.py` · `_isolate_tianguis_env` | regression | `tests/regression/test_snapshot_integration_fixtures.py::test_isolate_tianguis_env__observable_golden` |
| `tests/integration/conftest.py` · `parse_redis_url` | integration | `tests/integration/test_integration_fixtures.py::test_parse_redis_url__real_entrypoint` |

Además se agregó regresión de `src/tianguis/db/session.py::build_engine` en `tests/regression/test_phase2_policy_completion.py::test_build_engine__sql_error_parameters_redacted_golden`: PostgreSQL real devuelve error de relación inexistente con parámetro sintético; se exige la indicación de parámetros ocultos y ausencia del valor.

`RateLimitExceededError.__init__` y `retry_after` fueron eliminadas (D19) por carecer de consumidores productivos; sus cuatro huecos originales dejan de aplicar.

Verificación específica de los cuatro tests nuevos: **4 passed, 1 warning**, sin skips. La advertencia corresponde al nombre obsoleto del cliente SDK que reutiliza el helper existente. Comando: `DOCKER_HOST="unix://${XDG_RUNTIME_DIR}/podman/podman.sock" TESTCONTAINERS_RYUK_DISABLED=true TIANGUIS_REQUIRE_CONTAINERS=1 .venv/bin/pytest -q tests/integration/test_phase2_policy_completion.py tests/regression/test_phase2_policy_completion.py`.

Criterio de salida global: ejecutar `make lint`, `make check-leaks` y `make test` con servicios reales, revisar cada nueva función de las correcciones concurrentes y registrar el resultado final. Este documento no sustituye ese gate ni declara APROBADO el gate global.

Hueco adicional cerrado: `_build_member` → regression `tests/regression/test_phase2_policy_completion.py::test_build_member__equal_clock_real_redis_golden`, con reloj idéntico y 20 solicitudes paralelas a Redis real; salida dorada 5 permitidas/15 denegadas/5 miembros distintos. El test propuesto `test_build_member__observable_golden` no existía.

F2-04: decisión de interfaz cerrada; `my_ads(cursor?, limit)` fue aprobada y actualizada en `docs/ARCHITECTURE.md` §4. Evidencia U/I/R en `tests/unit/test_my_ads_contract.py`, `tests/integration/test_my_ads_contract.py` y `tests/regression/test_my_ads_contract.py`, referenciada por función en la matriz.

Corrección de infraestructura detectada en el gate final: los dos dorados reales de rate limit fallaban con `fixture redis_container not found` cuando se exigían contenedores. Se agregó la importación explícita en `tests/regression/test_snapshot_ratelimit.py`. Repetición con `TIANGUIS_REQUIRE_CONTAINERS=1`: **4 passed, 4 snapshots passed en 1.29 s**; ruff check y format check verdes.

Gate global completado sobre `c20e2b9` en clon limpio: **687 passed, 0 skips, cobertura 99.17%** con contenedores reales. `make up`, `make lint` y `make check-leaks` verdes. Dictamen y evidencia en `docs/phases/FASE-2-REPORT.md`.
