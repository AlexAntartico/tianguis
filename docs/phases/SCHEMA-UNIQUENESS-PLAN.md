# Plan: Unicidad de `agents.token_hash` y auditoría de claves primarias (`0002`)

- **Rama:** `fix/schema-uniqueness` (creada desde `fase-2` en `d9cf7ab`).
- **Fuentes de verdad:** `docs/ARCHITECTURE.md` §5 y `AGENTS.md` (§6, §7, §8, §9).
- **Autorización explícita del usuario:**
  1. Mantener las claves primarias UUID/código existentes como identificadores únicos de registros y eventos (`categories.code`, `agents.id`, `ads.id`, `messages.id`, `moderation_log.id`), sin añadir tabla ni columna de transacciones (fuera del alcance del MVP según `docs/ARCHITECTURE.md` §12).
  2. Añadir restricción `UNIQUE` sobre `agents.token_hash` (`uq_agents_token_hash`) mediante la migración Alembic `0002_unique_agents_token_hash`, actualizando `docs/ARCHITECTURE.md` §5 y los snapshots de esquema con justificación escrita.

## 1. Auditoría de claves primarias y unicidad por tabla

| Tabla | Clave primaria (`PRIMARY KEY`) | Generación / Tipo | Restricciones `UNIQUE` adicionales | Estado |
|---|---|---|---|---|
| `categories` | `pk_categories` (`code`) | `VARCHAR(7) NOT NULL` (`CAT` o `CAT:SUB`) | N/A (`code` ya es PK única) | Cumple (`0001`) |
| `agents` | `pk_agents` (`id`) | `UUID NOT NULL DEFAULT gen_random_uuid()` | **`uq_agents_token_hash` (`token_hash`)** | PK cumple (`0001`); **`UNIQUE (token_hash)` se añade en `0002`** |
| `ads` | `pk_ads` (`id`) | `UUID NOT NULL DEFAULT gen_random_uuid()` | N/A (`id` ya es PK única) | Cumple (`0001`) |
| `messages` | `pk_messages` (`id`) | `UUID NOT NULL DEFAULT gen_random_uuid()` | N/A (`id` ya es PK única) | Cumple (`0001`) |
| `moderation_log` | `pk_moderation_log` (`id`) | `UUID NOT NULL DEFAULT gen_random_uuid()` | N/A (`object_id` admite múltiples veredictos por objeto, p. ej. Jev + Flash) | Cumple (`0001`) |
| `alembic_version` | `alembic_version_pkc` (`version_num`) | `VARCHAR(32) NOT NULL` | N/A | Cumple (Alembic) |

## 2. Tareas y criterios de aceptación

### T1 — Documentar `UNIQUE` de `agents.token_hash` en `docs/ARCHITECTURE.md` §5 y `migrations/README.md`
- **Archivos:** `docs/ARCHITECTURE.md`, `migrations/README.md`.
- **Criterio de aceptación:** `docs/ARCHITECTURE.md` §5 refleja `token_hash UNIQUE` (`uq_agents_token_hash`) en `agents` y la invariante de claves primarias en todas las tablas; `migrations/README.md` documenta la revisión `0002_unique_agents_token_hash`.

### T2 — Modelo ORM y migración Alembic `0002_unique_agents_token_hash`
- **Archivos:**
  - `src/tianguis/domain/models.py`: `Agent.token_hash` pasa a `mapped_column(String(128), unique=True)`, generando `UniqueConstraint` `uq_agents_token_hash` mediante `NAMING_CONVENTION`.
  - `migrations/versions/0002_unique_agents_token_hash.py`: `revision = "0002"`, `down_revision = "0001"`, con `upgrade()` (`op.create_unique_constraint("uq_agents_token_hash", "agents", ["token_hash"])`) y `downgrade()` (`op.drop_constraint("uq_agents_token_hash", "agents", type_="unique")`).
- **Criterios de aceptación:**
  1. `CreateTable(Agent.__table__)` en dialecto PostgreSQL incluye `CONSTRAINT uq_agents_token_hash UNIQUE (token_hash)`.
  2. `alembic upgrade head` sobre PostgreSQL 16 crea `uq_agents_token_hash` (`contype = 'u'`) y su índice único de respaldo en `pg_indexes`.
  3. `alembic downgrade 0001` elimina `uq_agents_token_hash` conservando las 5 tablas, y `alembic upgrade head` la restaura.
  4. PostgreSQL rechaza con `UniqueViolationError` cualquier duplicado en `categories.code`, `agents.id`, `agents.token_hash`, `ads.id`, `messages.id` y `moderation_log.id`; `AgentsRepository.create` lanza `IntegrityError` ante un `token_hash` duplicado.

### T3 — Cumplimiento de la Política de pruebas obligatoria (`AGENTS.md` §7)
Funciones públicas nuevas/modificadas:
- `migrations/versions/0002_unique_agents_token_hash.py`: `upgrade()`, `downgrade()`.
- `src/tianguis/domain/models.py`: definición declarativa de `Agent` (`Base.metadata`).

Cobertura en las tres capas en el mismo cambio:
1. **Unit (`tests/unit/`):**
   - `tests/unit/test_models.py`: verifica que las 5 tablas de `Base.metadata` declaran clave primaria (`pk_categories`, `pk_agents`, `pk_ads`, `pk_messages`, `pk_moderation_log`), que `Agent.token_hash` es `unique=True` y genera `UniqueConstraint` `uq_agents_token_hash` en el DDL compilado.
   - `tests/unit/test_migration_offline_sql.py`: ejercita `0002` `upgrade()` (`0001:0002` y `head`) y `downgrade()` (`0002:0001` y `0002:base`) vía SQL offline sin red ni DB.
2. **Integration (`tests/integration/`):**
   - `tests/integration/test_migration.py`: contra PostgreSQL 16 real (testcontainers), comprueba claves primarias (`contype = 'p'`) en todas las tablas del esquema `public`, existencia y aplicación real (`UniqueViolationError` e `IntegrityError` vía `AgentsRepository.create`) de `uq_agents_token_hash` y de todas las PKs, y el ciclo reversible `head (0002) → 0001 → head (0002)` restaurando `head` en `finally`.
3. **Regression (`tests/regression/`):**
   - `tests/regression/test_snapshot_schema.py` y `tests/regression/__snapshots__/test_snapshot_schema.ambr`: actualizados para reflejar `uq_agents_token_hash` en `constraints` e `indexes`.
   - `tests/regression/test_snapshot_migration_cycle.py` y `tests/regression/__snapshots__/test_snapshot_migration_cycle.ambr`: actualizado el dorado de `upgrade head` offline e incorporado el caso dorado específico de `0002` (`upgrade` `0001:0002`, `downgrade` `0002:0001` y estado de `uq_agents_token_hash` en Postgres real).

## 3. Justificación escrita de actualización de snapshots (`AGENTS.md` §7 y §8)

Se autoriza actualizar **únicamente**:
1. `tests/regression/__snapshots__/test_snapshot_schema.ambr`: incorpora la nueva restricción `uq_agents_token_hash` (`UNIQUE (token_hash)`) en `agents` y su índice único asociado en PostgreSQL tras `alembic upgrade head`.
2. `tests/regression/__snapshots__/test_snapshot_migration_cycle.ambr`: incorpora el paso `0001 -> 0002` en el script SQL offline de `upgrade head` y añade el snapshot dorado del ciclo `0002` (`upgrade` / `downgrade`).

Ningún snapshot de herramientas MCP, repositorios, taxonomía, auth, caché ni logging debe cambiar.

## 4. Criterios globales de cierre

- `make check-leaks` verde.
- `make lint` verde (`ruff check` + `ruff format --check` + `mypy src`).
- `make test` verde con `TIANGUIS_REQUIRE_CONTAINERS=1` (0 skips) y cobertura ≥ 80%.
- Reporte final en `docs/phases/SCHEMA-UNIQUENESS-REPORT.md`.
