# Verificación Codex — Fase 1

**CAMBIOS REQUERIDOS** · 2026-10-27 · rama `fase-1` · SHA `ec75932f0464ddbd7a39515285a68e825d74fb27`.

Comparación de la fase contra `d185b68`. Árbol inicialmente limpio. Se leyeron AGENTS.md, ARCHITECTURE.md completo, FASE-1-PLAN.md, FASE-1-REPORT.md, implementación y pruebas. No se modificó implementación ni se actualizaron snapshots. Este informe y sus evidencias son los únicos archivos añadidos.

## Hallazgos priorizados

### P1 — La política de tres tipos de prueba no se cumple

El 100% global no demuestra cumplimiento por función. Medí unit, integration y regression por separado y revisé los puntos de entrada, mocks y aserciones. Faltantes comprobados:

| Función | Faltante |
|---|---|
| `Taxonomy.all_keys` (taxonomy.py:263) | integration |
| `Taxonomy.subcategory_count` (taxonomy.py:267) | integration |
| `SeedResult.total` (seed.py:56) | integration y regression |
| `build_sessionmaker` (session.py:22) | regression |
| `_seed_from_dsn` (seed.py:146) | regression |
| `_apply_row` (seed.py:111) | regression |
| `CategorySpec._check_attr_schema` (taxonomy.py:184) | integration y regression |
| `upgrade` (0001_initial_schema.py:27) | unit |
| `downgrade` (0001_initial_schema.py:202) | unit y regression |
| `run_migrations_offline` (env.py:38) | unit, integration y regression |
| `_database_url`, `_run_migrations_on_connection`, `_run_async_migrations`, `run_migrations_online` (env.py:30,51,61,75) | unit |

Evidencia de los falsos positivos del reporte original:

- `tests/integration/conftest.py:162` instancia `AsyncSession` directamente; nunca llama a `build_sessionmaker`. Por tanto los snapshots con `db_session` no cubren esa fábrica.
- `tests/regression/test_snapshot_seed.py:87,107` reemplaza `_seed_from_dsn` por un fake. Los snapshots del CLI cubren `main`, pero no `_seed_from_dsn` ni su fábrica de sesiones.
- El snapshot del seed solo inserta y repite sin cambios: `_apply_row` tiene **0/6 líneas ejecutadas** en regression.
- El YAML omite `attr_schema` en raíces; Pydantic no ejecuta ese validador de campo para el valor por defecto. `CategorySpec._check_attr_schema`: **0/3 líneas** en integration y regression.
- `tests/unit/test_models.py` compila metadata ORM; no ejecuta las funciones de la migración manual. Probar un artefacto parecido no prueba `upgrade` ni `downgrade`.
- `migrations/` queda fuera del `source = ["tianguis"]` de cobertura habitual. El entorno Alembic ni siquiera aparece en el 100% anunciado.

Corrección: añadir los casos que ejerzan las implementaciones reales y sus resultados observables; actualizar la matriz del reporte. Los privados no triviales se incluyen porque el reporte declara explícitamente su cobertura y la política solo exceptúa helpers privados triviales.

### P2 — `attr_schema` de raíces se guarda como JSON null, no NULL SQL

Origen: `src/tianguis/domain/models.py:72` (`JSONB()`), combinado con `src/tianguis/db/seed.py:107` (`attr_schema=row.attr_schema`). Contradice ARCHITECTURE.md §5: `NULL` en categorías raíz.

Reproducción en Postgres real después del seed y commit:

```sql
SELECT count(*),
       count(*) FILTER (WHERE attr_schema IS NULL),
       count(*) FILTER (WHERE attr_schema = 'null'::jsonb)
FROM categories WHERE parent_code IS NULL;
-- resultado: (10, 0, 10)
```

Una consulta `IS NULL` no encuentra ninguna raíz. Las aserciones ORM lo ocultan: ambas representaciones vuelven a Python como `None`. Usar semántica SQL NULL explícita (por ejemplo `JSONB(none_as_null=True)`), comprobarla con SQL y considerar las filas ya sembradas: repetir el seed actual las compara como `None` y las considera sin cambios.

### P2 — Pruebas de migración dependen del orden

`tests/integration/test_migration.py:49-66` conserva fixtures de módulo que representan estados mutables de la misma base. Tras `after_downgrade`, el valor cacheado de `after_first_upgrade` no restaura las tablas.

Reproducción:

```bash
python -m pytest \
  tests/integration/test_migration.py::test_downgrade_base__drops_the_five_tables_and_indexes \
  tests/integration/test_migration.py::test_upgrade_head__creates_five_tables_and_vector_extension -q
# 1 failed, 1 passed
# test_migration.py:84: expected five tables, actual {'alembic_version'}
```

Agrupar el ciclo completo en una prueba autocontenida o aislar la base y preparar cada estado por prueba. No basta con documentar la dependencia del orden.

### P2 — Descripción de clases y enum no coinciden

`seeds/taxonomy.yaml:553` anuncia clases «para todos los niveles»; línea 561 restringe `level` a `primaria, secundaria, universidad, adultos`, y el campo es obligatorio.

El esquema rechaza `{"subject":"Matemáticas","level":"preparatoria","mode":"en_linea"}`; también falta preescolar. La validez formal de JSON Schema no detecta esta exclusión semántica. Alinear el alcance de la descripción con el enum y agregar ejemplos representativos válidos e inválidos. No modificar el vocabulario sin justificar el snapshot.

## Resultado de los cinco puntos solicitados

### 1. Esquema

Las cinco tablas y sus columnas coinciden con §5 y los tipos concretados en el plan. No encontré divergencias DDL entre migración y ORM: `compare_metadata`, con `compare_type=True` y `compare_server_default=True`, devolvió `[]` contra Postgres real. Se revisaron además CHECK, FKs e índices manualmente y mediante las pruebas/snapshot de catálogo.

| Tabla | Verificación |
|---|---|
| categories | PK code VARCHAR(7); parent_code FK autorreferente; name VARCHAR(80), description TEXT; synonyms/excludes TEXT[]; attr_schema JSONB nullable; embedding VECTOR sin dimensión |
| agents | UUID PK, token_hash VARCHAR(128), display_name VARCHAR(80), reputation INTEGER, status VARCHAR(16), created_at TIMESTAMPTZ |
| ads | UUID PK; agent_id → agents.id, subcat_code → categories.code; attributes JSONB; price NUMERIC(12,2), currency VARCHAR(3); title VARCHAR(200), body/location TEXT; CHECK de los cuatro estados; mod_score DOUBLE PRECISION; created_at TIMESTAMPTZ |
| messages | UUID PK; ad_id → ads.id; from_agent y to_agent → agents.id; body TEXT, status VARCHAR(16), created_at TIMESTAMPTZ |
| moderation_log | UUID PK y object_id UUID sin FK polimórfica; object_type/verdict/model VARCHAR; confidence DOUBLE PRECISION; created_at TIMESTAMPTZ |

Índices exigidos presentes: ads `(subcat_code, status, created_at DESC)`, GIN de `attributes`, messages `(to_agent, created_at)`; además los índices de PK. Sin cascadas ni columna updated_at.

La diferencia comprobada es de **representación de datos nulos del seed**, no del DDL. La obligación de attr_schema en subcategorías se aplica en el parser; la base por sí sola no la impone. Tampoco la FK de ads distingue raíz de subcategoría. §5/plan no exigen esos CHECK adicionales: no los califico como una diferencia del DDL acordado.

### 2. Migraciones e idempotencia

Comprobado en un contenedor adicional: `upgrade head` dos veces; seed con commit dos veces; `downgrade base` dos veces; nuevo `upgrade head`. Todos completaron. Seed: primero `inserted=52 updated=0 unchanged=0`; segundo `inserted=0 updated=0 unchanged=52`.

La reversibilidad elimina las cinco tablas y sus índices. La extensión `vector` se conserva deliberadamente (`downgrade` lo documenta); no es una reversión absoluta de todos los objetos creados. La idempotencia corresponde al comando Alembic con control de revisión; llamar directamente dos veces a la función DDL `upgrade()` no es el contrato.

No se probó concurrencia de dos seeds; el seed hace select + insert/update, no un upsert SQL atómico. La ausencia de duplicados secuenciales está comprobada; no implica que dos procesos simultáneos terminen ambos con éxito.

### 3. Validador

Correcto para el contrato de entrada `str`. Enumeré los **32.768 segmentos válidos** y comprobé aceptación; probé O/0/I/1 en cada una de las seis posiciones de `CAT:SUB`, salto de línea final, NUL, caracteres de ancho completo y carácter de ancho cero: **29 rechazos correctos**. Los tests existentes cubren longitudes, mayúsculas, separador ausente/repetido, vacíos y códigos estables de excepción.

Casos a incorporar al corpus persistente: Unicode visualmente parecido, controles y prohibidos en ambas mitades. Los tipos ajenos a `str` no tienen contrato de error estable en estas funciones; el parser los controla antes de llamarlas. No considero eso por sí solo un defecto del validador tipado.

### 4. YAML / attr_schema

10 categorías, 42 subcategorías, 52 claves únicas. Los **42 schemas pasan Draft202012Validator.check_schema**, tienen type object, additionalProperties false y required contenido en properties. Se revisaron descripciones y propiedades de las 42 subcategorías. Encontrada la incoherencia concreta de SRV:CLA descrita arriba.

Otros límites para decisiones posteriores: VST:CAL fija talla 15–35 sin indicar sistema/unidad; EMP:TEC/EMP:VEN permiten salary_min > salary_max (JSON Schema actual no relaciona ambos campos). Son ambigüedades de dominio a definir, no errores de sintaxis de JSON Schema. Los strings requeridos admiten vacíos cuando no hay minLength. Un snapshot de hash congela estos datos pero no demuestra coherencia semántica.

### 5. Tests y cobertura

```text
make lint: ruff OK; 82 archivos con formato; mypy OK (22 archivos)
unit:        240 passed, 57 deselected
integration:  30 passed, 267 deselected
regression:   27 passed, 270 deselected; 23 snapshots passed
make test:   297 passed in 23.15s; cero skips
cobertura:   430 sentencias, 70 ramas, 100% (source tianguis)
```

Buenas pruebas: repositorios con DB real, desempate por UUID, paginación sin huecos/duplicados, CLI real contra base temporal, comparación del catálogo tras seed repetido, CHECK/FK contra Postgres, snapshots de catálogo y esquema. Las pruebas unitarias de repositorio usan sesiones fake.

Faltantes de calidad además de la matriz: SQL NULL frente a JSON null; regresión de actualización del seed; ejemplos por subcategoría que ejerciten su significado; errores de FK en create y propagación de fallos de sesión; reversibilidad autocontenida y repetición directa de comandos en la suite; preservación de filas ajenas y embeddings al actualizar; pruebas de limpieza de recursos de migración cuando falla una conexión. No confundir estas recomendaciones de casos con la afirmación de que todas las ramas requieran los tres marcadores.

## Matriz completa función por función

**Sí** significa cuerpo real ejercido con resultado comprobado directamente o mediante el flujo documentado; no significa todas sus ramas cubiertas en ese marcador. **NO** bloquea la política. Se incluyen todas las funciones escritas en los módulos de producto/migraciones de la fase (también privados) y las cuatro fixtures compartidas añadidas. Los métodos generados por dataclasses/Pydantic/SQLAlchemy y funciones auxiliares de los propios tests no son funciones nuevas de producto.

La cobertura del proceso padre no registra el subproceso CLI de integración. Esas celdas se marcaron **Sí (CLI)** por inspección del subproceso real y sus aserciones, no como faltantes. Los ceros de regresión, por el contrario, se confirmaron revisando mocks y llamadas.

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
| `src/tianguis/domain/taxonomy.py:184` — `CategorySpec._check_attr_schema` | Sí | **NO** | **NO** |
| `src/tianguis/domain/taxonomy.py:190` — `CategorySpec._check_subcategories` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:225` — `Taxonomy._check_unique_keys` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:234` — `Taxonomy.rows` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:263` — `Taxonomy.all_keys` | Sí | **NO** | Sí |
| `src/tianguis/domain/taxonomy.py:267` — `Taxonomy.subcategory_count` | Sí | **NO** | Sí |
| `src/tianguis/domain/taxonomy.py:272` — `_prevalidate_keys` | Sí | Sí | Sí |
| `src/tianguis/domain/taxonomy.py:298` — `load_taxonomy` | Sí | Sí | Sí |
| `src/tianguis/db/session.py:17` — `build_engine` | Sí | Sí | Sí |
| `src/tianguis/db/session.py:22` — `build_sessionmaker` | Sí | Sí (CLI) | **NO** |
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
| `src/tianguis/db/seed.py:56` — `SeedResult.total` | Sí | **NO** | **NO** |
| `src/tianguis/db/seed.py:70` — `_matches` | Sí | Sí | Sí |
| `src/tianguis/db/seed.py:82` — `_diff` | Sí | Sí | Sí |
| `src/tianguis/db/seed.py:98` — `_new_category` | Sí | Sí | Sí |
| `src/tianguis/db/seed.py:111` — `_apply_row` | Sí | Sí | **NO** |
| `src/tianguis/db/seed.py:121` — `seed_taxonomy` | Sí | Sí | Sí |
| `src/tianguis/db/seed.py:146` — `_seed_from_dsn` | Sí | Sí (CLI) | **NO** |
| `src/tianguis/db/seed.py:160` — `_build_parser` | Sí | Sí (CLI) | Sí |
| `src/tianguis/db/seed.py:179` — `main` | Sí | Sí (CLI) | Sí |
| `migrations/env.py:30` — `_database_url` | **NO** | Sí | Sí |
| `migrations/env.py:38` — `run_migrations_offline` | **NO** | **NO** | **NO** |
| `migrations/env.py:51` — `_run_migrations_on_connection` | **NO** | Sí | Sí |
| `migrations/env.py:61` — `_run_async_migrations` | **NO** | Sí | Sí |
| `migrations/env.py:75` — `run_migrations_online` | **NO** | Sí | Sí |
| `migrations/versions/0001_initial_schema.py:27` — `upgrade` | **NO** | Sí | Sí |
| `migrations/versions/0001_initial_schema.py:202` — `downgrade` | **NO** | Sí | **NO** |
| `tests/integration/conftest.py` — `async_database_url` | Sí | Sí | Sí |
| `tests/integration/conftest.py` — `migrated_database` | Sí | Sí | Sí |
| `tests/integration/conftest.py` — `db_engine` | Sí | Sí | Sí |
| `tests/integration/conftest.py` — `db_session` | Sí | Sí | Sí |

Los modelos Base/Category/Agent/Ad/Message/ModerationLog no añaden métodos escritos a mano: sus artefactos se verifican en test_models (unit), test_migration (integration) y test_snapshot_schema (regression).

Trazabilidad por familia (rutas dentro de `tests/`):

| Familia | Unit | Integration | Regression |
|---|---|---|---|
| Claves / excepción | unit/test_taxonomy_keys.py | integration/test_taxonomy_seed.py, flujo load→seed | regression/test_snapshot_taxonomy_validation.py y carga del catálogo |
| Parser / modelos Pydantic | unit/test_taxonomy_loader.py | integration/test_taxonomy_seed.py | regression/test_snapshot_taxonomy.py y test_snapshot_seed.py |
| Repositorios / cursores | unit/test_repositories.py | integration/test_repositories.py | regression/test_snapshot_repositories.py |
| Seed / CLI | unit/test_seed.py | integration/test_taxonomy_seed.py | regression/test_snapshot_seed.py |
| Fábricas de sesión | unit/test_session.py | fixtures y CLI real | fixtures de snapshots; NO build_sessionmaker |
| Migración / entorno | no hay unit de funciones Alembic | integration/test_migration.py y CLI | regression/test_snapshot_schema.py; solo upgrade/online |
| Fixtures compartidas nuevas | unit/test_db_fixtures.py | flujos reales con DB | snapshots con DB |

## Evidencia y límites

Logs y script independiente en [evidence/fase-1-codex-ec75932](evidence/fase-1-codex-ec75932/). Los JSON detallados de cobertura por función permanecen en `/tmp/tianguis-fase1-{unit,int,reg}.json`. El script independiente está pensado para ejecutarse desde la raíz del checkout auditado y usa el Python de `.venv`.

Entorno reproducible:

```bash
export PATH="$PWD/.venv/bin:$PATH"
export DOCKER_HOST=unix:///run/user/1000/podman/podman.sock
export TESTCONTAINERS_RYUK_DISABLED=true
export TIANGUIS_REQUIRE_CONTAINERS=1
make lint
make test
# Medición separada (repetir con unit / integration / regression):
python -m pytest -m regression --cov=tianguis --cov=migrations \
  --cov-report=json:/tmp/tianguis-fase1-reg.json --cov-fail-under=0
python docs/phases/evidence/fase-1-codex-ec75932/probe.py.txt
```

El umbral 0 de las mediciones parciales evita exigir 80% a un único marcador: no se cambió el umbral obligatorio de `make test`. La primera suite dentro del sandbox produjo 32 errores por no poder acceder al runtime; la repetición con acceso autorizado a Podman pasó íntegramente. Las mediciones separadas también pasaron sin skips.

Esta revisión usa el checkout limpio inicial y su `.venv` existente, no un clon/entorno nuevo. No se verificó pipeline remoto; no se afirma aprobación de CI. La aprobación de Fase 1 queda bloqueada por los hallazgos locales anteriores, independientemente de CI.

Siguiente paso: corregir los cuatro hallazgos, incorporar sus pruebas y repetir el gate sobre el SHA final; no iniciar Fase 2 todavía.
