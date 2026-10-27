# Fase 1 — Reverificación y cierre Codex

**APROBADO (verificación local de Fase 1).** Fecha: 2026-10-27. Rama `fase-1`.
Código/pruebas auditados: `d0b58bed420c45777410769aaac8f9f95aa055f4`. Base recibida: `ef11920`.
Este reporte sustituye el veredicto de `FASE-1-VERIFICACION-CODEX.md` sobre
`ec75932`; aquel documento queda como evidencia histórica.

## Resultado y lista priorizada

**No quedan hallazgos bloqueantes abiertos dentro de Fase 1.**

| Prioridad / hallazgo | Estado final y evidencia |
|---|---|
| P1 — política unit/integration/regression | Cerrado: 47 funciones de producto/migraciones + 4 fixtures compartidas, todas con tres tipos; matriz abajo. Cobertura separada e inspección de cuerpos/mocks. |
| P2a — SQL NULL frente a JSON null | Corrección funcional confirmada: 10 raíces SQL NULL, 0 JSON null. Se añadió el remanente faltante: unit de bind real y regresiones SQL fresca/legacy; ambas mutaciones detectadas. |
| P2b — ciclo/orden de migración | Corrección de orden confirmada. Se corrigió además el falso positivo del ciclo aislado: ahora prepara head y verifica las cinco tablas antes de downgrade. Caso aislado, ambos órdenes y mutación pasan su criterio. |
| P2c — descripción SRV:CLA | Cerrado: descripción enumera primaria, secundaria, universidad y adultos, coherente con enum; ejemplos válidos/inválidos y snapshots justificados. |

Se ejecutó lo solicitado: un subagente por remanente a modificar (**Mill: P2a**,
**Confucius: P2b**), revisión independiente previa (**Hegel**) y otro subagente
para la verificación final (**Sartre: APROBADO estático**). Codex revisó los
diffs, ejecutó pruebas reales, mutaciones y cerró el gate. No se sustituyen
pruebas ejecutadas por el dictamen de un modelo.

## Cambios completados en esta revisión

- `436887f`: plan previo y dos archivos nuevos de pruebas de semántica NULL
  (`tests/unit/test_seed_null_semantics.py`, `tests/regression/test_seed_null_semantics.py`).
- `d0b58be`: `tests/integration/test_migration.py` prepara/verifica head al inicio.
- No se modificó código de producto, contrato MCP, DDL, dependencias ni snapshots.
- Los nuevos tests de regresión usan valores dorados explícitos; no requieren actualizar snapshots.

## Verificación de los cinco puntos

### 1. Esquema frente a ARCHITECTURE.md §5

Coinciden tablas, columnas, tipos concretados en el plan, claves foráneas e
índices. `compare_metadata` contra Postgres real con comparación de tipos y
defaults devolvió `[]`; los CHECK/FK se revisaron además en DDL y catálogo.

| Tabla | Resultado |
|---|---|
| categories | code VARCHAR(7) PK; parent_code FK autorreferente; name VARCHAR(80), description TEXT; synonyms/excludes TEXT[]; attr_schema JSONB; embedding VECTOR sin dimensión |
| agents | UUID PK; token_hash VARCHAR(128), display_name VARCHAR(80), reputation INTEGER, status VARCHAR(16), created_at TIMESTAMPTZ |
| ads | UUID PK; FK agent_id→agents, subcat_code→categories; title VARCHAR(200), body/location TEXT; attributes JSONB; price NUMERIC(12,2), currency VARCHAR(3); mod_score DOUBLE PRECISION; status con CHECK pending/live/rejected/closed; created_at TIMESTAMPTZ |
| messages | UUID PK; FK ad_id→ads, from_agent/to_agent→agents; body TEXT, status VARCHAR(16), created_at TIMESTAMPTZ |
| moderation_log | UUID PK; object_id UUID sin FK polimórfica, object_type/verdict/model VARCHAR, confidence DOUBLE PRECISION, created_at TIMESTAMPTZ |

Tres índices obligatorios correctos: ads `(subcat_code,status,created_at DESC)`,
GIN `attributes`, messages `(to_agent,created_at)`, además de PK. Sin cascadas
ni updated_at. No quedan diferencias con el DDL acordado.

### 2. Migración y seed

Comprobados `upgrade head` dos veces, `downgrade base` dos veces y nuevo upgrade.
La revisión controla la idempotencia del comando Alembic. Downgrade elimina
las cinco tablas/índices y conserva `vector`, decisión explícita ya documentada.

Seed con commit: primera corrida `SeedResult(52,0,0)`; segunda
`SeedResult(0,0,52)`. Raíces: `(total, SQL NULL, JSON null)=(10,10,0)`.
Las pruebas nuevas verifican además reparación de raíces legacy, repetición
idempotente y las 42 subcategorías como objetos JSON.

### 3. Validador

Se repitió la sonda de **32.768 segmentos válidos** y **29 rechazos**: O/0/I/1 en
las seis posiciones, newline final, NUL, letras/separador de ancho completo y
carácter de ancho cero. La suite cubre longitudes incorrectas, separadores,
minúsculas, vacíos, error estable y split. Correcto para su contrato `str`.

### 4. YAML / JSON Schema

10 raíces, 42 subcategorías, 52 claves únicas; los 42 attr_schema pasan
`Draft202012Validator.check_schema`, type object, additionalProperties false
y required contenido en properties. Las descripciones/properties revisadas
mantienen coherencia y SRV:CLA ahora delimita su alcance real.

No se ampliaron vocabularios ni reglas de negocio: talla sin sistema explícito,
relación salary_min/salary_max y límites de cadenas siguen como decisiones de
dominio futuras, no requisitos implementados de esta fase. Validez formal y
snapshot de hash no sustituyen ejemplos semánticos; el caso detectado tiene
ya ejemplos específicos.

### 5. Calidad y cobertura

```text
make lint: ruff OK; 96 archivos formateados; mypy OK, 22 archivos
make test: 328 passed, cero skips; 28 snapshots; 100% (431 sentencias, 70 ramas)
colección por marcador: 256 unit / 38 integration / 34 regression
```

Las mediciones por marcador sobre ef11920 dieron 253/38/32 y cerraron todas
las celdas antiguas; el cierre añade 3 unit + 2 regression, sin cambiar funciones
productivas. El 100% estándar mide `tianguis`; medí también migrations aparte:
`0001_initial_schema.py` 100% en cada marcador, `env.py` 95,45% unit y 93,18%
integration/regression. Esto no se presenta como 100% del repositorio completo.

La integración offline es el comando Alembic real emitiendo SQL: no conecta a
Postgres por diseño. Las otras integraciones de persistencia usan Postgres real.
Las llamadas CLI en subproceso fueron inspeccionadas y sus resultados
verificados; no aparecen en la cobertura del proceso padre.

## Pruebas de sensibilidad a los fallos

Todas las mutaciones se hicieron exclusivamente en una copia temporal; el
checkout del usuario nunca se alteró con esas versiones rotas.

| Cambio temporal | Resultado esperado y observado |
|---|---|
| Quitar none_as_null=True | 2 fallos: unit de None y regresión SQL de primera siembra; 3 pasan |
| Quitar UPDATE de normalización legacy | 1 fallo: regresión de reparación; caso fresco pasa |
| Sustituir downgrade por pass | 1 fallo: ciclo aislado, quedan las cinco tablas |
| Código correcto, ciclo aislado | 1 passed |
| Código correcto, ciclo→verificación head | 2 passed |
| Código correcto, orden inverso | 2 passed |

Los fallos se verificaron en las aserciones esperadas, no solo por exit code.

## Política: matriz completa por función

Sí = función real ejercida y resultado comprobado directamente o mediante
flujo documentado; no significa cobertura exhaustiva de todas las ramas por
cada marcador. Incluye privados no triviales. No se consideran funciones
productivas los helpers de los propios tests ni métodos generados por ORM/
Pydantic/dataclasses. Los cuatro fixtures compartidos nuevos se auditan también.

| Archivo y función | Unit | Integration | Regression |
|---|---|---|---|
| `src/tianguis/domain/taxonomy.py:56` — `InvalidTaxonomyKey.__init__` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:61` — `is_valid_segment` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:66` — `is_valid_category` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:71` — `is_valid_subcat` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:77` — `validate_category` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:88` — `validate_subcat` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:99` — `split_subcat` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:114` — `_validate_attr_schema` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:155` — `SubcategorySpec._check_code` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:160` — `SubcategorySpec._check_attr_schema` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:179` — `CategorySpec._check_code` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:184` — `CategorySpec._check_attr_schema` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:190` — `CategorySpec._check_subcategories` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:225` — `Taxonomy._check_unique_keys` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:234` — `Taxonomy.rows` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:263` — `Taxonomy.all_keys` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:267` — `Taxonomy.subcategory_count` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:272` — `_prevalidate_keys` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:298` — `load_taxonomy` | Sí | Sí | Sí |
| `src/tianguis/db/session.py:17` — `build_engine` | Sí | Sí | Sí |
| `src/tianguis/db/session.py:22` — `build_sessionmaker` | Sí | Sí (CLI) | Sí |
| `src/tianguis/db/repositories.py:25` — `_encode_cursor` | Sí | Sí | Sí |
| `src/tianguis/db/repositories.py:39` — `_decode_cursor` | Sí | Sí | Sí |
| `src/tianguis/db/repositories.py:55` — `TaxonomyRepository.__init__` | Sí | Sí | Sí |
| `src/tianguis/db/repositories.py:58` — `TaxonomyRepository.list_categories` | Sí | Sí | Sí |
| `src/tianguis/db/repositories.py:68` — `TaxonomyRepository.get` | Sí | Sí | Sí |
| `src/tianguis/db/repositories.py:76` — `AdsRepository.__init__` | Sí | Sí | Sí |
| `src/tianguis/db/repositories.py:79` — `AdsRepository.create` | Sí | Sí | Sí |
| `src/tianguis/db/repositories.py:112` — `AdsRepository.get` | Sí | Sí | Sí |
| `src/tianguis/db/repositories.py:116` — `AdsRepository.search` | Sí | Sí | Sí |
| `src/tianguis/db/repositories.py:154` — `_validate_limit` | Sí | Sí | Sí |
| `src/tianguis/db/seed.py:56` — `SeedResult.total` | Sí | Sí | Sí |
| `src/tianguis/db/seed.py:70` — `_matches` | Sí | Sí | Sí |
| `src/tianguis/db/seed.py:82` — `_diff` | Sí | Sí | Sí |
| `src/tianguis/db/seed.py:98` — `_new_category` | Sí | Sí | Sí |
| `src/tianguis/db/seed.py:111` — `_apply_row` | Sí | Sí | Sí |
| `src/tianguis/db/seed.py:121` — `seed_taxonomy` | Sí | Sí | Sí |
| `src/tianguis/db/seed.py:152` — `_seed_from_dsn` | Sí | Sí (CLI) | Sí |
| `src/tianguis/db/seed.py:166` — `_build_parser` | Sí | Sí (CLI) | Sí |
| `src/tianguis/db/seed.py:185` — `main` | Sí | Sí (CLI) | Sí |
| `migrations/env.py:30` — `_database_url` | Sí | Sí | Sí |
| `migrations/env.py:38` — `run_migrations_offline` | Sí | Sí | Sí |
| `migrations/env.py:51` — `_run_migrations_on_connection` | Sí | Sí | Sí |
| `migrations/env.py:61` — `_run_async_migrations` | Sí | Sí | Sí |
| `migrations/env.py:75` — `run_migrations_online` | Sí | Sí | Sí |
| `migrations/versions/0001_initial_schema.py:27` — `upgrade` | Sí | Sí | Sí |
| `migrations/versions/0001_initial_schema.py:202` — `downgrade` | Sí | Sí | Sí |
| `tests/integration/conftest.py` — `async_database_url` | Sí | Sí | Sí |
| `tests/integration/conftest.py` — `migrated_database` | Sí | Sí | Sí |
| `tests/integration/conftest.py` — `db_engine` | Sí | Sí | Sí |
| `tests/integration/conftest.py` — `db_session` | Sí | Sí | Sí |

Los modelos Base, Category, Agent, Ad, Message y ModerationLog no tienen métodos
nuevos escritos a mano: metadata/DDL se comprueba con test_models (unit),
test_migration (integration) y test_snapshot_schema (regression). La semántica
Category.attr_schema tiene además unit/integration/regression dedicados.

Trazabilidad de las celdas antes faltantes:

| Función | Pruebas que completan el cierre |
|---|---|
| all_keys, subcategory_count, SeedResult.total | integration/test_taxonomy_coverage_p1.py; total en regression/test_snapshot_seed_update.py y test_snapshot_seed_from_dsn.py |
| CategorySpec._check_attr_schema | integration/test_taxonomy_coverage_p1.py; regression/test_snapshot_seed_update.py con schema raíz explícito |
| _apply_row | regression/test_snapshot_seed_update.py, mutación real y catálogo restaurado |
| _seed_from_dsn, build_sessionmaker | regression/test_snapshot_seed_from_dsn.py, dos corridas reales y sesión con SELECT 1 |
| upgrade/downgrade | unit/test_migration_offline_sql.py, cuerpos reales; integration/test_migration.py; regression/test_snapshot_migration_cycle.py |
| run_migrations_offline | unit/test_migrations_env.py; integration/test_migration_offline_entrypoint.py; regression/test_snapshot_migration_cycle.py |
| restantes funciones env.py | unit/test_migrations_env.py con dependencias fake; flujos reales de migración integration/regression |
| fixtures compartidas | unit/test_db_fixtures.py y flujos DB de integration/regression |

El resto conserva test_taxonomy_keys/loader, test_repositories, test_seed y
test_session, con sus flujos integration y snapshots citados en el reporte de
fase original. Se revisaron mocks para distinguir función real de sustitutos.

## Evidencia, entorno y límites

[Evidencia de cierre](evidence/fase-1-codex-d0b58be/): lint/test, órdenes,
mutaciones, sonda de esquema/seed, matriz JSON y tree-proof.json con SHA-256.

La suite final corrió en un clon local aislado con los cambios de pruebas
aplicados antes de comitearlos. Después se cotejaron **todos los archivos
versionados** contra d0b58be: cero diferencias de bytes. Las mutaciones fueron
restauradas antes del cotejo. Se comprobó que Python importaba src del clon.
Se reutilizó la .venv existente (Python 3.12.15): no se afirma reinstalación
independiente de dependencias ni entorno nuevo.

Reproducción del gate normal desde la raíz:

```bash
export PATH="$PWD/.venv/bin:$PATH"
export DOCKER_HOST=unix:///run/user/1000/podman/podman.sock
export TESTCONTAINERS_RYUK_DISABLED=true
export TIANGUIS_REQUIRE_CONTAINERS=1
make lint
make test
```

El harness usado se conserva como `gate.py.txt`; las mediciones de funciones por
marcador están resumidas en function-matrix.json. Los logs baseline corresponden
a ef11920; test.log/lint.log y mutaciones corresponden al árbol final d0b58be.

**No se ejecutó ni verificó CI remoto.** APROBADO corresponde al alcance local
de la fase solicitado; merge a main sigue sujeto al pipeline verde y MR exigidos
por AGENTS.md. No se inició Fase 2 ni se hizo push/merge.
