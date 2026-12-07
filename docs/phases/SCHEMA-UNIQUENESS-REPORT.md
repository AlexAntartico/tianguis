# Reporte: Unicidad de `agents.token_hash` y auditoría de claves primarias (`0002`)

- **Rama:** `fix/schema-uniqueness` (creada desde `fase-2` en `d9cf7ab`).
- **Plan de referencia:** `docs/phases/SCHEMA-UNIQUENESS-PLAN.md`.
- **Fuentes de verdad:** `docs/ARCHITECTURE.md` §5 y `AGENTS.md` (§6, §7, §8, §9, §10).

## 1. Resumen ejecutivo y tareas realizadas

1. **T1 — Documentación del esquema (`5e84cf0`):**
   - `docs/ARCHITECTURE.md` §5 actualizado con `UNIQUE` sobre `agents.token_hash` (`uq_agents_token_hash`, revisión `0002_unique_agents_token_hash`) y la especificación explícita de las claves primarias únicas de todas las tablas (`pk_categories`, `pk_agents`, `pk_ads`, `pk_messages`, `pk_moderation_log`).
   - `migrations/README.md` actualizado con la revisión `0002_unique_agents_token_hash`.
2. **T2 — Modelo ORM y migración Alembic `0002` (`e66ea01`):**
   - `src/tianguis/domain/models.py`: `Agent.token_hash` declara `unique=True`, generando la restricción `UniqueConstraint` `uq_agents_token_hash` mediante `NAMING_CONVENTION`.
   - `migrations/versions/0002_unique_agents_token_hash.py`: migración reversible `0001 -> 0002` con `upgrade()` (`op.create_unique_constraint(op.f("uq_agents_token_hash"), "agents", ["token_hash"])`) y `downgrade()` (`op.drop_constraint(op.f("uq_agents_token_hash"), "agents", type_="unique")`).
3. **T3 — Pruebas unit, integration y regression en el mismo commit (`e66ea01`):**
   - Verificación en las 3 capas de las funciones `upgrade()` y `downgrade()` de `0002_unique_agents_token_hash.py`, de `Agent.token_hash` (`Base.metadata`) y de las claves primarias de todas las tablas en PostgreSQL 16 real.

## 2. Archivos cambiados

| Archivo | Cambio |
|---|---|
| `docs/phases/SCHEMA-UNIQUENESS-PLAN.md` | Plan previo con auditoría por tabla, tareas y criterios de aceptación verificables |
| `docs/ARCHITECTURE.md` | Documenta `token_hash UNIQUE` (`uq_agents_token_hash`) e invariantes de claves primarias en §5 |
| `migrations/README.md` | Documenta la revisión `0002_unique_agents_token_hash` |
| `src/tianguis/domain/models.py` | `Agent.token_hash` con `unique=True` (`uq_agents_token_hash`) |
| `migrations/versions/0002_unique_agents_token_hash.py` | Revisión Alembic `0002` (`upgrade` y `downgrade` de `uq_agents_token_hash`) |
| `tests/unit/test_models.py` | Unit tests de `uq_agents_token_hash` en ORM/DDL y de claves primarias/uniques en las 5 tablas |
| `tests/unit/test_migration_offline_sql.py` | Unit tests de `upgrade()` (`0001:0002` y `head`) y `downgrade()` (`0002:0001`) vía SQL offline |
| `tests/integration/test_migration.py` | Integration tests contra Postgres 16 real: PKs en las 6 tablas públicas, `uq_agents_token_hash`, rechazo `UniqueViolationError`/`IntegrityError` y ciclo `head -> 0001 -> head` |
| `tests/regression/test_snapshot_migration_cycle.py` | Regression test dorado del ciclo `0002` (SQL offline `0001:0002` / `0002:0001` y estado en Postgres real) |
| `tests/regression/__snapshots__/test_snapshot_migration_cycle.ambr` | Snapshot actualizado del SQL offline a `head` + nuevo snapshot de `0002` |
| `tests/regression/__snapshots__/test_snapshot_schema.ambr` | Snapshot de esquema actualizado con la constraint e índice `uq_agents_token_hash` |
| `docs/phases/SCHEMA-UNIQUENESS-REPORT.md` | Este reporte de cierre |

## 3. Matriz de cumplimiento de la Política de pruebas obligatoria (`AGENTS.md` §7)

| Símbolo / Función nueva o modificada | Unit (`tests/unit/`) | Integration (`tests/integration/`) | Regression (`tests/regression/`) |
|---|---|---|---|
| `Agent` / `Base.metadata` (`src/tianguis/domain/models.py`) | `test_models.py::test_agent__columns_defaults_and_types`, `test_models.py::test_agent__compiled_ddl_contains_unique_token_hash_constraint`, `test_models.py::test_base__every_table_has_primary_key_and_expected_unique_constraints` | `test_migration.py::test_upgrade_0002__enforces_primary_keys_on_all_tables_and_unique_agents_token_hash` | `test_snapshot_schema.py::test_snapshot_schema__initial_migration_matches_golden` |
| `upgrade()` (`migrations/versions/0002_unique_agents_token_hash.py`) | `test_migration_offline_sql.py::test_upgrade_0002__offline_sql_adds_unique_constraint_on_agents_token_hash`, `test_migration_offline_sql.py::test_upgrade__offline_sql_creates_extension_tables_indexes_and_check` | `test_migration.py::test_upgrade_0002__enforces_primary_keys_on_all_tables_and_unique_agents_token_hash`, `test_migration.py::test_downgrade_0002__drops_and_upgrade_restores_uq_agents_token_hash` | `test_snapshot_migration_cycle.py::test_migration_0002__offline_sql_and_postgres_cycle_match_golden`, `test_snapshot_migration_cycle.py::test_run_migrations_offline__emitted_sql_matches_the_golden` |
| `downgrade()` (`migrations/versions/0002_unique_agents_token_hash.py`) | `test_migration_offline_sql.py::test_downgrade_0002__offline_sql_drops_unique_constraint_on_agents_token_hash` | `test_migration.py::test_downgrade_0002__drops_and_upgrade_restores_uq_agents_token_hash`, `test_migration.py::test_migration_cycle__upgrade_downgrade_upgrade_is_self_contained` | `test_snapshot_migration_cycle.py::test_migration_0002__offline_sql_and_postgres_cycle_match_golden`, `test_snapshot_migration_cycle.py::test_run_migrations_offline__emitted_sql_matches_the_golden` |

## 4. Justificación escrita de actualización de snapshots (`AGENTS.md` §7 y §8)

1. `tests/regression/__snapshots__/test_snapshot_schema.ambr`:
   - Se añade la restricción `uq_agents_token_hash` (`UNIQUE (token_hash)`, `type = "u"`) en `constraints` y su índice B-tree único de respaldo (`CREATE UNIQUE INDEX uq_agents_token_hash ON public.agents USING btree (token_hash)`) en `indexes`, resultado directo de `alembic upgrade head` con la revisión `0002`.
2. `tests/regression/__snapshots__/test_snapshot_migration_cycle.ambr`:
   - En `test_run_migrations_offline__emitted_sql_matches_the_golden`, el script SQL offline `upgrade head` y `downgrade 0002:base` incluye ahora el paso de la revisión `0002` (`ALTER TABLE agents ADD/DROP CONSTRAINT uq_agents_token_hash` y `UPDATE alembic_version SET version_num='0002'/'0001'`).
   - Se añade el snapshot nuevo `test_migration_0002__offline_sql_and_postgres_cycle_match_golden` que congela el DDL offline `0001:0002` y `0002:0001` junto con el estado de `pg_constraint` en `0001` (`[]`) y en `head` (`[{"definition": "UNIQUE (token_hash)", "name": "uq_agents_token_hash"}]`).

Ningún otro archivo `.ambr` fue modificado.

## 5. Salida resumida de calidad y pruebas (`make check-leaks`, `make lint`, `make test`)

```text
$ make check-leaks
check-leaks: sin fugas detectadas

$ make lint
ruff check .                -> All checks passed!
ruff format --check .       -> 161 files already formatted
mypy src                    -> Success: no issues found in 27 source files

$ TIANGUIS_REQUIRE_CONTAINERS=1 make test
715 passed, 0 skipped, 75 snapshots passed in 201.12s
  - unit:        518 passed
  - integration:  98 passed
  - regression:   99 passed
Total coverage: 99.18% (required >= 80.0%; domain/models.py 100%, domain/ 100%, mcp_server/ ~99%)
```

## 6. Decisiones tomadas

1. **Identificadores únicos de registros y eventos:** se mantienen las claves primarias existentes (`categories.code`, `agents.id`, `ads.id`, `messages.id`, `moderation_log.id`) sin introducir tabla ni columna de transacciones monetarias, ya que pagos/transacciones entre agentes están fuera del alcance del MVP (`docs/ARCHITECTURE.md` §12).
2. **Migración incremental `0002`:** en lugar de reescribir `0001_initial_schema.py` (cerrada en Fase 1), la restricción `uq_agents_token_hash` se añade mediante una nueva revisión `0002_unique_agents_token_hash.py` (`down_revision = "0001"`), preservando la trazabilidad histórica entre fases.
3. **Cobertura de `downgrade --sql` hasta `base`:** en `tests/regression/test_snapshot_migration_cycle.py`, el rango offline de bajada completa se actualizó a `0002:base` (el `head` actual) para ejercitar la cadena completa `0002 -> 0001 -> base`.

## 7. Problemas abiertos

- Ninguno bloqueante.
- Se mantiene la nota histórica de `migrations/README.md` y `FASE-0-REPORT.md` sobre `CODEOWNERS` (`/alembic/` vs `migrations/`), pues `AGENTS.md` §9 prohíbe tocar `CODEOWNERS` sin autorización explícita en el MR.

## 8. Qué debe verificar Codex

1. `git log main..fix/schema-uniqueness --oneline`: commits atómicos en español con prefijo convencional (`docs:`, `feat:`).
2. `make check-leaks` y `make lint` en verde.
3. `TIANGUIS_REQUIRE_CONTAINERS=1 make test` en verde (`715 passed, 0 skipped`, `75 snapshots passed`, cobertura `99.18%` ≥ `80%`).
4. Cumplimiento de la Política de pruebas obligatoria (`AGENTS.md` §7) en la tabla §3 para `Agent` (`models.py`), `upgrade()` y `downgrade()` (`0002_unique_agents_token_hash.py`).
5. Que los únicos snapshots modificados son `test_snapshot_schema.ambr` y `test_snapshot_migration_cycle.ambr`, conforme a la justificación escrita en §4.
