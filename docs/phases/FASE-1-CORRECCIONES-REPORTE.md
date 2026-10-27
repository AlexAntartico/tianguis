# FASE 1 — Informe de correcciones tras la verificación Codex (`ec75932`)

> **Cierre actualizado por Codex:** [reverificación final](FASE-1-REVERIFICACION-CODEX.md) — APROBADO local en `d0b58be`, 328 pruebas, 28 snapshots, cobertura 100%. Se cerraron los remanentes P2a/P2b con subagentes y pruebas de sensibilidad. Las cifras y dictámenes siguientes son históricos de la revisión indicada en este documento. CI remoto sigue pendiente.

- **Rama:** `fase-1`. Commits de corrección: `0053197` (P2b), `8acb63d` (P2c),
  `6023cc0` (P2a), `fa3ea15` (P1), más `b0f648e` (informe Codex + plan) y este
  reporte. **SHA final verificado:** `fa3ea15`.
- **Fecha:** 2026-10-27 (America/Mexico_City).
- **Origen:** `docs/phases/FASE-1-VERIFICACION-CODEX.md` (CAMBIOS REQUERIDOS,
  4 hallazgos priorizados). Plan de corrección con los 4 prompts individuales:
  `docs/phases/FASE-1-CORRECCIONES-PLAN.md`.
- **Verificación final independiente (`ask_pro`):** **APROBADO** (§5).
- **Delegación:** P1 → `ask_kimik3` (implementación de la matriz de pruebas),
  P2a → `ask_mimo26pro` (bug acotado), P2b y P2c → Lead. Verificación final →
  `ask_pro` (autorizado por el humano para esta verificación).

## 1. Resumen ejecutivo

Los 4 hallazgos de Codex fueron verificados y reproducidos antes de corregir,
corregidos con su política de pruebas (unit + integration + regression por
cambio), y re-verificados de forma independiente. Estado final:

```text
make lint   → ruff check OK · 93 archivos con formato · mypy OK (22 files)
make test   → 323 passed, 0 skipped, 28 snapshots, cobertura 100%
              (unit 253 · integration 38 · regression 32)
```

## 2. Hallazgos: verificación, corrección y evidencia

| Hallazgo | Verificación previa (reproducido) | Corrección (commit) | Verificación posterior |
|---|---|---|---|
| **P1** — matriz función×(unit/integration/regression) con celdas NO (11 filas) | Cotejo del código: `build_sessionmaker` nunca llamada por fixtures; `_apply_row` 0/6 líneas en regression; `env.py` y migración sin unit; etc. | `fa3ea15` (`ask_kimi`): 21 tests nuevos en 7 archivos + 5 snapshots | `ask_pro`: las 11 filas cerradas por tests que ejercen la función **real** (los mocks están sobre dependencias, nunca sobre la función bajo prueba) |
| **P2a** — `attr_schema` de raíces como JSON `'null'`, no SQL `NULL` | SQL contra Postgres real: `(total=10, sql_null=0, json_null=10)` | `6023cc0` (`ask_mimo`): `JSONB(none_as_null=True)` + normalización legacy en `seed_taxonomy` | Reproducción del Lead tras el fix: `(10, 0)`; `test_seed_null_semantics.py` (2 passed) incl. reparación legacy `SeedResult(0,0,52)` |
| **P2b** — tests de migración dependen del orden | Par downgrade→upgrade: `1 failed, 1 passed` | `0053197` (Lead): `_ensure_head` por prueba + ciclo autocontenido con restauración en `finally`; helpers en hilo aparte (`asyncio.to_thread`) porque `env.py` usa `asyncio.run` | Archivo completo 5 passed; cada test aislado 1 passed; par en ambos órdenes 2 passed (evidencia `p2b-order-check.log`) |
| **P2c** — `SRV:CLA` promete «todos los niveles» pero el enum excluye `preparatoria`/`preescolar` | `Draft202012Validator` rechaza `level=preparatoria` | `8acb63d` (Lead): descripción alineada al enum (sin cambiar vocabulario) + 4 tests de ejemplos válidos/inválidos; snapshots actualizados solo en la descripción | `ask_pro`: `attr_schema_sha256` intacto (enum no tocado); `.ambr` cambian solo descripción/spec_sha256 |

## 3. Matriz P1: celda "NO" → test que la cierra

| Función (informe Codex) | Test que cierra la celda |
|---|---|
| `Taxonomy.all_keys` (integration) | `test_taxonomy_coverage_p1.py::test_all_keys__seed_persists_every_key_returned_by_the_method` |
| `Taxonomy.subcategory_count` (integration) | `…::test_subcategory_count__matches_the_persisted_child_rows` |
| `SeedResult.total` (integration, regression) | `…::test_seed_result__total_equals_the_persisted_row_count`; dorados en `test_snapshot_seed_update.py` y `test_snapshot_seed_from_dsn.py` |
| `build_sessionmaker` (regression) | `test_snapshot_seed_from_dsn.py::test_build_sessionmaker__observable_config_matches_the_golden` |
| `_seed_from_dsn` (regression) | `…::test_seed_from_dsn__two_real_runs_match_golden_and_engines_are_disposed` (sin mocks) |
| `_apply_row` (regression) | `test_snapshot_seed_update.py::test_apply_row__reseed_after_mutation_restores_the_golden_catalog` |
| `CategorySpec._check_attr_schema` (integration, regression) | `test_taxonomy_coverage_p1.py` (raíz con `attr_schema` explícito, válido e inválido) + raíz congelada en `test_apply_row__…` |
| `upgrade()` (unit) | `test_migration_offline_sql.py::test_upgrade__offline_sql_creates_extension_tables_indexes_and_check` |
| `downgrade()` (unit, regression) | unit: `…::test_downgrade__offline_sql_drops_the_five_tables_and_indexes`; regression: `test_snapshot_migration_cycle.py::test_downgrade__base_leaves_only_alembic_version_and_upgrade_restores_it` |
| `run_migrations_offline` (unit, integration, regression) | unit: `test_migrations_env.py`; integration: `test_migration_offline_entrypoint.py` (punto de entrada real); regression: `test_run_migrations_offline__emitted_sql_matches_the_golden` |
| `_database_url`, `_run_migrations_on_connection`, `_run_async_migrations`, `run_migrations_online` (unit) | `tests/unit/test_migrations_env.py` (tests homónimos, con stub de `alembic.context`) |

## 4. Delegación e incidencias

- **`ask_kimik3` (P1):** 21 tests + 5 snapshots; pidió autorización para un 7.º
  archivo (`test_migration_offline_entrypoint.py`, necesario para la celda
  integration de `run_migrations_offline`) y lo aplicó con la opción (b) que el
  Lead ya había aprobado (el canal de mensaje no aceptó la respuesta porque el
  subagente estaba en ejecución; la decisión coincidió). Notas documentadas por
  Kimi: `downgrade --sql` offline requiere rango `0001:base`; el dorado del SQL
  offline pinea versiones de alembic/sqlalchemy (actualizar solo con
  justificación).
- **`ask_mimo26pro` (P2a):** tarea corta con archivos exactos, interfaz y
  criterio de salida; cumplió en el primer intento, sin tocar nada fuera de su
  lista y sin cambios de snapshots.
- **Lead:** P2b y P2c, verificación previa de los 4 hallazgos, revisión de los
  resultados delegados (regla 3), commits por corrección y evidencia.
- **`ask_pro`:** verificación final independiente (autorizada por el humano en
  esta sesión): **APROBADO**.

## 5. Veredicto de la verificación final (`ask_pro`)

- P1, P2a, P2b, P2c: **CORREGIDO** cada uno contra su criterio de aceptación,
  con evidencia concreta (tests reales ejecutados, SQL crudo, órdenes de
  ejecución, diffs de snapshots acotados).
- `make lint` verde; `make test` **323 passed, 0 skipped, 28 snapshots,
  cobertura 100%**.
- Hallazgos nuevos: ninguno bloqueante. Tres observaciones **bajas/opcionales**
  para fases futuras: (1) `test_migration_offline_entrypoint.py` marcado
  `integration` corre en modo offline sin contenedor (única vía razonable para
  una migración offline, cuyo punto de entrada real no conecta); (2) solape
  menor entre el unit de SQL offline y el entrypoint de integración; (3) la
  cobertura no incluye `migrations/` (pre-existente; el gate ≥80% se cumple).
- **Veredicto final: APROBADO.** Fase 1 lista para cerrarse.

## 6. Snapshots actualizados/nuevos (justificación)

- **Nuevos (P1, `fa3ea15`):** `test_snapshot_migration_cycle.ambr` (ciclo
  downgrade→upgrade y dorado del SQL offline), `test_snapshot_seed_update.ambr`
  (catálogo restaurado tras mutación, `updated=1`) y
  `test_snapshot_seed_from_dsn.py` (dos corridas reales de `_seed_from_dsn`,
  engines dispuestos y configuración observable de `build_sessionmaker`).
- **Actualizados (P2c, `8acb63d`):** `test_snapshot_taxonomy.ambr` y
  `test_snapshot_seed.ambr` cambian **únicamente** por la nueva descripción de
  `SRV:CLA` (el `attr_schema_sha256` queda intacto: el enum no se tocó).
  Justificación: hallazgo P2c de Codex.

## 7. Pendientes para Codex / Fase 2

- Las tres observaciones bajas de `ask_pro` (§5) quedan anotadas; ninguna
  bloquea.
- El dorado del SQL offline depende de las versiones de alembic/sqlalchemy: un
  bump de dependencias exigirá actualizarlo con justificación escrita.
- Pipeline de GitLab sigue sin ejecutarse desde este entorno (sin dind;
  verificación local equivalente con Podman).
- No se inicia la Fase 2 sin el visto bueno de Codex.

## 8. Evidencia

`docs/phases/evidence/fase-1-fa3ea15/`: `lint.log`, `unit.log`,
`integration.log`, `regression.log`, `test.log` y `p2b-order-check.log`
(el par que reproducía P2b, ahora verde). Entorno de las corridas:

```bash
export PATH="$PWD/.venv/bin:$PATH"
export DOCKER_HOST=unix:///run/user/1000/podman/podman.sock
export TESTCONTAINERS_RYUK_DISABLED=true
export TIANGUIS_REQUIRE_CONTAINERS=1
```
