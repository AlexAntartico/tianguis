# FASE 1 — REPORTE: modelo de datos y taxonomía inicial

> **Cierre actualizado por Codex:** [reverificación final](FASE-1-REVERIFICACION-CODEX.md) — APROBADO local en `d0b58be`, 328 pruebas, 28 snapshots, cobertura 100%. Se cerraron los remanentes P2a/P2b con subagentes y pruebas de sensibilidad. Las cifras y dictámenes siguientes son históricos de la revisión indicada en este documento. CI remoto sigue pendiente.

- **Rama:** `fase-1`. Commits: `9193ea3` (validador), `5bfcfc3` (taxonomía YAML
  + parser), `d48387d` (modelos, migración y fixtures de DB), `8502250`
  (repositorios), `d3a57de` (seed idempotente), `a111f7e` (pruebas de fixtures y
  CLI), `110e0f8` (errores del CLI) y `bf92169` (hallazgos de la revisión).
- **SHA de código verificado:** `bf92169`. Evidencia:
  `docs/phases/evidence/fase-1-bf92169/`.
- **Fecha:** 2026-10-27 (America/Mexico_City).
- **Estado:** fase completa, verificada en local y **detenida** a la espera de la
  revisión de Codex. No se inició la Fase 2.
- **Fuente de verdad:** `docs/ARCHITECTURE.md` (§4, §5, §8) y `AGENTS.md`.
- **Equipo:** `ask_glm53` implementó T1 y T5 (el subagente falló antes de
  terminar su autoverificación; ver §10), el Lead implementó T2–T4 e integró,
  corrigió lint/mypy y cerró huecos de pruebas; `ask_kimik3` hizo la revisión de
  coherencia final (§11). `ask_mimo26pro` no se usó (no hubo pieza corta que lo
  justificara) y `ask_pro` no se usó por política de la fase.

## 1. Resumen ejecutivo

La Fase 1 entrega el esquema inicial y la taxonomía operativa:

- **Esquema:** 5 tablas (`categories`, `agents`, `ads`, `messages`,
  `moderation_log`), extensión `vector`, `embedding VECTOR` sin dimensión y los
  tres índices de §5 (`(subcat_code, status, created_at DESC)`, GIN en
  `attributes`, `(to_agent, created_at)`), más el `CHECK` de `ads.status` y las
  FK verificadas contra Postgres real. Migración `0001_initial_schema` con
  downgrade limpio.
- **Taxonomía:** `seeds/taxonomy.yaml` con **10 categorías y 42 subcategorías**
  (52 claves), empezando por `CMP` (Cómputo); validador estricto del alfabeto
  `CAT:SUB` (32 símbolos, 3 caracteres por nivel) y parser que exige JSON Schema
  de objeto estricto por subcategoría.
- **Seed idempotente:** `make seed` / `python -m tianguis.db.seed`; segunda
  corrida: `inserted=0 updated=0 unchanged=52`. El CLI reporta errores de
  taxonomía sin traceback (código 1).
- **Repositorios async:** lecturas de taxonomía y creación/lectura/búsqueda de
  anuncios con paginación keyset por cursor opaco.

Verificación final: `make lint` verde y `make test` con **297 passed, 0 skips y
cobertura 100%** (**240 unit, 30 integration, 27 regression**; 23 snapshots).
`alembic upgrade head → downgrade base → upgrade head` y el seed por CLI se
ejecutaron contra Postgres 16 + pgvector real
(`docs/phases/evidence/fase-1-bf92169/alembic-seed-cli.log`).

## 2. Tareas y criterios de aceptación

| # | Tarea | Estado | Evidencia |
|---|---|---|---|
| T1 | Modelos + migración Alembic + índices + `embedding vector` | ✅ | `src/tianguis/domain/models.py`, `alembic.ini`, `migrations/env.py`, `migrations/versions/0001_initial_schema.py`; `tests/integration/test_migration.py` (upgrade real, 5 tablas, extensión, 3 índices con su definición, `udt_name=vector`, downgrade, segundo upgrade y violaciones de CHECK/FK esperadas), `tests/regression/test_snapshot_schema.py` (columnas, índices, extensiones y `pg_constraint`) |
| T2 | Validador de claves `CAT:SUB` (32 símbolos, 3 chars por nivel) | ✅ | `src/tianguis/domain/taxonomy.py`; `tests/unit/test_taxonomy_keys.py` (válidas, inválidas, O/I/0/1, longitudes, `:` de más/falta, minúsculas, códigos estables); `tests/regression/test_snapshot_taxonomy_validation.py` |
| T3 | `seeds/taxonomy.yaml` (8–10 categorías, 4–6 subcat) + parser + `attr_schema` | ✅ | `seeds/taxonomy.yaml` (10 categorías, 42 subcategorías, 52 claves, `CMP` primero en el archivo); `tests/unit/test_taxonomy_loader.py`; `tests/regression/test_snapshot_taxonomy.py` |
| T4 | Seed idempotente (`make seed`) | ✅ | `src/tianguis/db/seed.py`, `Makefile` (`seed`, `migrate`), `seeds/README.md`; `tests/unit/test_seed.py`, `tests/integration/test_taxonomy_seed.py` (dos corridas + CLI real + error de taxonomía), `tests/regression/test_snapshot_seed.py` |
| T5 | Repositorios async de taxonomía y anuncios | ✅ | `src/tianguis/db/session.py`, `src/tianguis/db/repositories.py`; unit con sesión fake, integración contra Postgres real y `tests/regression/test_snapshot_repositories.py` (list_categories, search, create, get) |

Criterios de salida de la fase:

- [x] `make lint` verde (ruff check + ruff format + mypy estricto sobre `src/`).
- [x] `make test` verde, **cero skips**, cobertura **100%** (umbral 80%).
- [x] `alembic downgrade base && alembic upgrade head` funciona (CLI real).
- [x] Un commit por tarea (T1, T2, T3, T4, T5) + commits de cierre de pruebas;
      `session.py` se adelantó a T1 porque lo necesitan las fixtures de DB
      (la tarea 5 del prompt es "repositorios async").
- [x] Sin cambios al contrato MCP §4: no se agregó ninguna herramienta MCP.
- [x] `docs/ARCHITECTURE.md` §5 ampliado con los detalles de implementación
      (sin cambiar columnas ni índices).
- [x] Reporte con matriz función × prueba, comandos, decisiones y pendientes.

## 3. Archivos cambiados

**Añadidos:** `src/tianguis/db/seed.py`, `alembic.ini`, `migrations/env.py`,
`migrations/script.py.mako`, `migrations/versions/0001_initial_schema.py`,
`seeds/taxonomy.yaml`; tests `tests/unit/{test_taxonomy_keys,test_taxonomy_loader,
test_models,test_session,test_repositories,test_seed,test_db_fixtures}.py`,
`tests/integration/{test_migration,test_repositories,test_taxonomy_seed}.py`,
`tests/regression/{test_snapshot_taxonomy,test_snapshot_taxonomy_validation,
test_snapshot_schema,test_snapshot_repositories,test_snapshot_seed}.py` con sus
`*.ambr`; `docs/phases/evidence/fase-1-bf92169/`.

**Modificados:** `src/tianguis/domain/taxonomy.py`, `domain/models.py`,
`db/session.py`, `db/repositories.py` (antes stubs);
`tests/integration/conftest.py` (fixtures de Postgres migrado y sesión con
rollback); `Makefile` (`migrate`, `seed`); `pyproject.toml` (deps `pyyaml`,
`jsonschema` y stubs `types-PyYAML`/`types-jsonschema`); `README.md`,
`seeds/README.md`, `migrations/README.md`, `docs/ARCHITECTURE.md` §5.

## 4. Verificación (comandos y salidas)

Entorno: Python 3.12.15 (`.venv`), Podman como runtime de contenedores.

```bash
export PATH="$PWD/.venv/bin:$PATH"
export DOCKER_HOST=unix://<RUNTIME>/podman/podman.sock
export TESTCONTAINERS_RYUK_DISABLED=true
export TIANGUIS_REQUIRE_CONTAINERS=1
```

```text
$ make lint
ruff check .                     All checks passed!
ruff format --check .            82 files already formatted
mypy src                         Success: no issues found in 22 source files

$ make unit
240 passed, 57 deselected

$ make integration
30 passed, 267 deselected

$ make regression
27 passed, 270 deselected; 23 snapshots passed

$ make test
297 passed in ~23s, cero skips
cobertura TOTAL 100% (430 sentencias, 70 ramas; umbral 80%)
```

Migración y seed por CLI real contra Postgres 16 + pgvector (contenedor
desechable; DSN inyectada por `TIANGUIS_DATABASE_URL`; credenciales saneadas en
el log):

```text
$ python -m alembic upgrade head
Running upgrade  -> 0001, Esquema inicial...
tables after upgrade head: ['ads', 'agents', 'alembic_version', 'categories',
                            'messages', 'moderation_log']
$ python -m alembic downgrade base
Running downgrade 0001 -> ...
tables after downgrade base: ['alembic_version']
$ python -m alembic upgrade head
tables after second upgrade head: [... las 5 tablas + alembic_version]
$ python -m tianguis.db.seed
taxonomy seed: inserted=52 updated=0 unchanged=0
$ python -m tianguis.db.seed
taxonomy seed: inserted=0 updated=0 unchanged=52
$ python -m tianguis.db.seed
taxonomy seed: inserted=0 updated=0 unchanged=52
categories after seed: (52, 10)   # 52 claves, 10 categorías raíz
```

Log completo y logs de la suite: `docs/phases/evidence/fase-1-bf92169/`
(`lint.log`, `unit.log`, `integration.log`, `regression.log`, `test.log`,
`alembic-seed-cli.log`). El flujo de migración + seed está automatizado en
`tests/integration/test_migration.py` y `tests/integration/test_taxonomy_seed.py`.

## 5. Política de pruebas: función por función

| Función o artefacto | Unit | Integration | Regression |
|---|---|---|---|
| `is_valid_segment`, `is_valid_category`, `is_valid_subcat`, `validate_category`, `validate_subcat`, `split_subcat`, `InvalidTaxonomyKey` | `tests/unit/test_taxonomy_keys.py` | `test_taxonomy_seed::test_seed_flow__rejects_an_invalid_key_before_writing` y carga real de las 52 claves por el seed (flujo que usa el validador; §7) | `test_snapshot_taxonomy_validation.py` |
| `load_taxonomy`, `CategorySpec`, `SubcategorySpec`, `_validate_attr_schema`, `Taxonomy.rows/all_keys/subcategory_count` | `tests/unit/test_taxonomy_loader.py` | `test_taxonomy_seed::test_seed_taxonomy__inserts_the_full_taxonomy` (parser → Postgres) | `test_snapshot_taxonomy.py` |
| `Base`, `Category`, `Agent`, `Ad`, `Message`, `ModerationLog` (metadata y DDL) | `tests/unit/test_models.py` | `tests/integration/test_migration.py` | `test_snapshot_schema.py` |
| Migración `0001` (upgrade/downgrade, CHECK y FK) | `test_models.py` (DDL compilado: `VECTOR`, `created_at DESC`, GIN, CHECK) | `test_migration.py` (upgrade → downgrade → upgrade real; violaciones de CHECK y FK esperadas) | `test_snapshot_schema.py` (tablas, índices, extensiones y `pg_constraint`) |
| `build_engine`, `build_sessionmaker` | `tests/unit/test_session.py` | todas las pruebas con `db_engine`/`db_session` (30 de integración) | `test_snapshot_schema.py` (vía `db_engine`) y `test_snapshot_repositories.py` (vía `db_session`); justificación explícita en §6 |
| `TaxonomyRepository.list_categories`, `get` | `tests/unit/test_repositories.py` (sesión fake) | `tests/integration/test_repositories.py` | `test_snapshot_repositories.py` (listado y `get` con entidad/`None`) |
| `AdsRepository.create`, `get` | `tests/unit/test_repositories.py` | `tests/integration/test_repositories.py` | `test_snapshot_repositories.py` (create con provistos y defaults; `get` con entidad/`None`) |
| `AdsRepository.search` (incluye `_validate_limit`) | `tests/unit/test_repositories.py` (límites, filtros, keyset) | `tests/integration/test_repositories.py` (paginación real sin duplicados ni faltantes) | `test_snapshot_repositories.py` (orden, filtro y paginación completa) |
| `_encode_cursor`, `_decode_cursor` (privados, no triviales) | `tests/unit/test_repositories.py` (directo + malformados) | paginación real en `test_repositories.py` | snapshot de paginación completa |
| `seed_taxonomy` | `tests/unit/test_seed.py` (sesión fake) | `test_taxonomy_seed.py` (Postgres real, dos corridas) | `test_snapshot_seed.py` |
| `_diff`, `_matches`, `_new_category`, `_apply_row` (privados) | `tests/unit/test_seed.py` (directo) | `test_taxonomy_seed.py` (vía `seed_taxonomy`) | `test_snapshot_seed.py` |
| `_seed_from_dsn` (privado) | `tests/unit/test_seed.py` (engine/sessionmaker fake: commit, dispose, error) | CLI real (`python -m tianguis.db.seed`) en `test_taxonomy_seed.py` | `test_snapshot_seed.py` |
| `main` (CLI) | `tests/unit/test_seed.py` (argumentos, DSN/env, archivo por defecto, código de salida, error de taxonomía) | CLI real en subproceso sobre base temporal (éxito) y con YAML inválido (error limpio) | `test_snapshot_seed.py` (salida de éxito y de error) |

**Infraestructura de pruebas** (fixtures de DB, añadidas en T1):

| Fixture | Unit | Integration | Regression |
|---|---|---|---|
| `async_database_url` | `tests/unit/test_db_fixtures.py` (esquemas válidos/inesperados) | usada por los tests de DB (30) | usada por `test_snapshot_schema.py` y `test_snapshot_seed.py` |
| `migrated_database` | `test_db_fixtures.py` (config absoluta y `upgrade head`) | ídem | ídem |
| `db_engine` | `test_db_fixtures.py` (yield + dispose) | ídem | ídem |
| `db_session` | `test_db_fixtures.py` (bind, close y rollback) | ídem | ídem |

**Notas de cumplimiento:** las funciones puramente internas (validador y
parser) se cubren con el test de integración del flujo real que las usa
(`load_taxonomy` → `seed_taxonomy` → Postgres), como permite §7 al indicar el
flujo. Los helpers privados de varias líneas (cursor, diff del seed,
`_seed_from_dsn`) tienen además unit tests directos. Los snapshots son casos
nuevos de la Fase 1: ninguno de la Fase 0 se modificó.

## 6. Decisiones tomadas

1. **`categories.embedding` = `VECTOR` sin dimensión.** Los embeddings llegan en
   la Fase 4; la dimensión se fijará entonces.
2. **Sin `updated_at` y sin `ON DELETE CASCADE`**: §5 no define ninguna de las
   dos; no se inventan en la Fase 1.
3. **CHECK de `ads.status`** con los valores de §5
   (`pending|live|rejected|closed`). `agents.status` y `messages.status` quedan
   como texto con default (`active`/`pending`) porque §5 no enumera sus valores;
   se fijarán en las fases 2–3.
4. **`attr_schema` obligatorio en subcategorías y `NULL` en categorías raíz.**
   El nivel contra el que se publica es la subcategoría; el parser admite un
   `attr_schema` opcional a nivel raíz por si una fase futura lo necesita. Exige
   JSON Schema de objeto, estricto (`additionalProperties: false`) y con
   `required` ⊆ `properties`.
5. **Dependencias nuevas declaradas**: `pyyaml` y `jsonschema` pasan de
   transitivas a directas (el seed las usa) y se añaden `types-PyYAML` y
   `types-jsonschema` al extra `dev` para mantener mypy estricto.
6. **`alembic.ini` en la raíz y migraciones en `migrations/`** según §8; el DSN
   **nunca** vive en el `.ini`: `migrations/env.py` lo resuelve de
   `sqlalchemy.url` (inyectado en tests) o de `TIANGUIS_DATABASE_URL`.
7. **Cursor opaco base64url** con JSON `{created_at, id}` en
   `AdsRepository.search`; la Fase 2 puede reutilizarlo detrás de `search_ads`
   sin cambiar el contrato §4. Pendiente de la Fase 2: limitar la longitud del
   cursor antes de decodificarlo (hoy un cursor enorme se procesa igual; es
   interno y no viene de un agente todavía).
8. **El seed hace upsert pero no borra** categorías que no estén en el YAML:
   mantiene la idempotencia y evita eliminar filas con anuncios. Si se necesita
   reconciliación estricta, se decidirá en una fase posterior.
9. **Comparación del seed sensible al orden** de `synonyms`/`excludes`: el YAML
   es la forma canónica y reordenar una lista produce un `update` (no un cambio
   de contenido). Se documenta aquí; si molesta, se puede normalizar a conjuntos
   en una fase futura.
10. **`DEFAULT_TAXONOMY_PATH` se resuelve relativo al layout del repo**
    (`seeds/taxonomy.yaml`); el CLI acepta `--file` para despliegues donde el
    paquete no viva junto al repo.
11. **`version` del YAML** se valida como entero ≥ 1 pero aún no tiene semántica
    de migración de taxonomía; se definirá si se necesita en fases posteriores.
12. **`session.py` se adelantó al commit de T1** porque las fixtures de DB
    construyen el engine; la tarea 5 del prompt ("repositorios async") quedó en
    su commit propio.
13. **Entorno Podman**: `DOCKER_HOST=unix://<RUNTIME>/podman/podman.sock` y
    `TESTCONTAINERS_RYUK_DISABLED=true` para las pruebas locales. En CI (dind)
    no hacen falta; solo `TIANGUIS_REQUIRE_CONTAINERS=1` está en
    `.gitlab-ci.yml`.

## 7. Snapshots nuevos (justificación)

Se añadieron **11 entradas de snapshot nuevas** (la Fase 0 tenía 12; la suite
reporta 23 aserciones de snapshot). Ningún snapshot de la Fase 0 se modificó:

1. `test_snapshot_schema.ambr` (1): esquema estable leído de Postgres tras la
   migración: tablas → columnas/tipos/nullability/defaults, índices, extensiones
   y `pg_constraint` (CHECK, FK y PK), añadido tras la revisión de Kimi para que
   el `CHECK`/FK de la migración manual no puedan perderse en silencio.
2. `test_snapshot_repositories.ambr` (5): listado de taxonomía, `search` (orden,
   filtro y paginación completa) y, tras la revisión, `create` (campos provistos
   y defaults de la DB, con id/timestamp normalizados) y `get` (entidad y
   `None`) de ambos repositorios.
3. `test_snapshot_seed.ambr` (3): catálogo tras dos corridas del seed
   (idempotencia), contrato de salida de éxito del CLI y salida de error.
4. `test_snapshot_taxonomy.ambr` (1): claves ordenadas, conteos, catálogo y hash
   del contenido completo de `seeds/taxonomy.yaml`.
5. `test_snapshot_taxonomy_validation.ambr` (1): veredictos del validador para un
   corpus fijo (se quitó una clave `CMP` duplicada del corpus tras la revisión).

## 8. Problemas abiertos y qué debe verificar Codex

1. **Subagente GLM interrumpido.** `ask_glm53` entregó T1/T5 pero falló antes de
   su autoverificación; el Lead corrigió 7 errores de ruff y 5 de mypy
   (`repositories.py`, tests), añadió `tests/unit/test_session.py`,
   `tests/unit/test_db_fixtures.py` y cobertura de parser/validador. Codex debe
   revisar esos cambios manuales (tipado de `AdsRepository.search` y los
   `# pragma: no cover` justificados en `taxonomy.py`).
2. **Orden de la suite de integración.** Un solo contenedor Postgres por sesión;
   `test_migration.py` hace downgrade/upgrade con fixtures de módulo y deja el
   esquema en `head` para el resto. El test de constraints usa una transacción
   revertida. Codex debería confirmar el orden en CI y, si se quiere robustez
   ante orden aleatorio, valorar un contenedor dedicado para migración.
3. **CI de GitLab no ejecutado** en este entorno (sin Docker/dind; se usó
   Podman). La verificación local equivale al job `test`; el pipeline real sigue
   pendiente del humano (igual que en Fase 0).
4. **Valores de `agents.status` y `messages.status`** pendientes de fijar en las
   fases 2–3.
5. **Dimensión del `embedding`** se fija en la Fase 4.
6. **Reconciliación del seed** (no borra filas ausentes del YAML) y
   **comparación sensible al orden de sinónimos** son decisiones conscientes
   (§6.8 y §6.9).
7. **Endurecer `_decode_cursor`** (límite de longitud) en la Fase 2, cuando el
   cursor venga de agentes externos.
8. **`CODEOWNERS` sigue apuntando a `/alembic/`** mientras §8 define
   `migrations/`; inconsistencia heredada de la Fase 0, sin cambios aquí.
9. **Contrato MCP §4 intacto**: no se agregó ninguna herramienta MCP; la Fase 2
   empieza desde este esquema.

## 9. Entorno de la verificación

- Python 3.12.15 (`.venv`; el `python` del sistema es 3.14.8 y no se usó).
- Postgres 16 + pgvector (`pgvector/pgvector:pg16`) y Redis 7 vía testcontainers
  sobre el socket de Podman; `TESTCONTAINERS_RYUK_DISABLED=true` (el reaper no
  se conecta al socket raíz de Podman en este sandbox).
- Evidencia cruda: `docs/phases/evidence/fase-1-bf92169/`.

## 10. Delegación e incidencias

- **`ask_glm53` (T1 + T5):** produjo `models.py`, `session.py`,
  `repositories.py`, `alembic.ini`, `migrations/` y los tests con snapshots. El
  subagente **falló antes de terminar** ("failed before it finished") tras
  generar los snapshots, sin completar su autoverificación. El Lead ejecutó
  `make lint` y `make test`: 7 errores de ruff, 5 de mypy y huecos de cobertura;
  todos corregidos y cubiertos (no hizo falta un segundo ciclo porque los
  defectos eran mecánicos y acotados).
- **`ask_kimik3`:** auditoría de solo lectura; veredicto **APROBADO CON
  CAMBIOS** y hallazgos incorporados en §11 y en los commits `110e0f8`/`bf92169`.
- **`ask_mimo26pro`:** no se usó; no surgió una pieza corta que justificara su
  intervención (la taxonomía y el seed dependen del validador, que hizo el Lead).
- **`ask_pro`:** no se usó (política de la fase).

## 11. Revisión de coherencia (Kimi K3)

Kimi auditó `HEAD` (`d3a57de`) y el árbol de trabajo, y dio veredicto
**APROBADO CON CAMBIOS**. Sin hallazgos en: YAML ↔ modelos (10 categorías, 42
subcategorías, 52 claves únicas, `CMP` primero en el archivo, todas las claves
válidas, 42 `attr_schema` válidos), esquema §5 (índices exactos, `VECTOR` sin
dimensión, sin `updated_at`/cascadas, downgrade/upgrade), contrato MCP §4
intacto, idempotencia del seed, seguridad (sin secretos, `alembic.ini` sin DSN) y
calidad general. Hallazgos y resolución:

| Hallazgo de Kimi | Acción |
|---|---|
| **Alto:** `AdsRepository.create` sin regression (el dataset usaba `session.add`) | Resuelto: snapshot de `create` en `test_snapshot_repositories.py` (commit `bf92169`) |
| **Alto:** `AdsRepository.get`/`TaxonomyRepository.get` sin regression | Resuelto: snapshot de `get` (entidad y `None`) en el mismo commit |
| **Alto:** `seed.main` y fixtures de DB sin regression/unit en `d3a57de` | Ya resuelto en `a111f7e` (snapshot del CLI y `test_db_fixtures.py`) |
| **Medio:** CHECK/FK de la migración no se verifican contra Postgres real | Resuelto: test de integración con violaciones esperadas + `pg_constraint` en el snapshot del esquema (`bf92169`) |
| **Medio:** `build_engine`/`build_sessionmaker` sin regression directa | Justificado: se cubren vía los snapshots que usan `db_engine`/`db_session` (matriz §5) |
| **Medio:** evidencia de cobertura no guardada | Resuelto: `test.log` con la tabla de cobertura 100% en la evidencia |
| **Medio:** documentar orden de sinónimos y no-borrado del seed | Documentado en §6.8 y §6.9 |
| **Bajo:** README con "Fase 0" desactualizado | Corregido (README "Estado del proyecto") |
| **Bajo:** `CMP` duplicado en el corpus de regresión | Corregido; snapshot actualizado (`bf92169`) |
| **Bajo:** CLI con traceback ante taxonomía inválida | Corregido: `main` devuelve 1 con mensaje estable (commit `110e0f8`, unit + integración + snapshot) |
| **Bajo:** `_decode_cursor` sin límite de longitud | Anotado como pendiente de Fase 2 (§8.7) |
| **Bajo:** `DEFAULT_TAXONOMY_PATH` ligado al layout del repo | Documentado en §6.10 |
| **Bajo:** `version` del YAML sin semántica | Documentado en §6.11 |
| **Bajo:** dependencia del orden de tests en `test_migration.py` | Documentado en §8.2 |
| **Bajo:** log con DSN de credenciales efímeras | Saneado (`***:***`) en la evidencia |

El resto de observaciones menores (25 `type: ignore` inertes en tests, acceso a
`engine.pool._pre_ping` en `test_session.py`, orden real de commits distinto al
plan) no requieren cambios: no afectan a la política §7 ni al runtime.

## 12. Cierre

La Fase 1 queda lista para la verificación de Codex. No se inicia la Fase 2
hasta el visto bueno.

## 13. Saneamiento documental de evidencia (revisión Duo)

- Saneados 35 archivos de evidencia de fases 0 y 1: rutas del checkout,
  temporales, paquetes Python, intérprete y socket del runtime.
- Retiradas rutas personales de los dos documentos de verificación de Fase 0.
- Añadida [política y leyenda de saneamiento](evidence/README.md); los logs
  históricos siguen disponibles, con resultados y tracebacks conservados.
- Verificación: búsqueda en archivos versionados sin coincidencias de usuario
  o directorios personales; evidencia sin rutas temporales absolutas ni UID
  local. Comparación línea a línea contra HEAD: solo cambian rutas y dos
  espacios finales de líneas saneadas. `git diff --check` correcto.
- No se modificaron funciones de aplicación ni pruebas; no se ejecutó
  `make test` ni se generaron conteos/cobertura nuevos para este cambio documental.
- Pendiente para revisión: confirmar el diff de documentación. Los registros
  anteriores permanecen en el historial Git; no se reescribió ni publicó historia.

## 14. Seguimiento individual de Duo (MR !3)

Se completa el saneamiento en los documentos fuera de `evidence/`: rutas
temporales y UID del runtime usan la leyenda de `evidence/README.md`. Los
bloques históricos con marcadores requieren sustitución antes de ejecutarse.
La búsqueda completa confirma que los logs ya estaban saneados en `dde8c4f`;
no se reescribe el historial ni se alteran resultados históricos.

### Resultado de los comentarios restantes

- UUID: confirmado y corregido en `d67291c`. El patrón acepta mayúsculas y
  mezcla de casos; la documentación describe formato hexadecimal sin afirmar v4.
  Los cinco casos nuevos fallaron antes y pasaron después. No se actualizaron snapshots.
- `S603`: no reproducible con Ruff 0.17.2; `make lint` pasó antes de modificar
  código. No se añade una supresión innecesaria. El pipeline del HEAD anterior
  también estaba verde.
- Marcador de make: confirmado y corregido en `8fd1f13`. Se elimina la constante
  sin uso y los skipif; falta de make produce fallo explícito. Dos casos simulan
  ausencia con TIANGUIS_REQUIRE_CONTAINERS tanto 0 como 1.

| Función/flujo afectado | Unit | Integration | Regression |
|---|---|---|---|
| `scan_text` (patrón UUID) | `test_scan_text__detects_uuid_case_variants` | `test_scan_text__uuid_case_variants_through_cli`, CLI real vía make | `test_scan_text__uppercase_uuid_golden` |
| `_run_make_check_leaks` (helper de pruebas) | Simulación de make ausente en `test_run_make_check_leaks__missing_make_fails_without_skip` | Target real en `test_check_leaks__*` | Fallo sin skip congelado para flag 0/1 en el mismo test del helper; no es API de producto |

Validación local sobre `8fd1f13` (2026-10-28):

- `make lint`: Ruff check/format y mypy correctos.
- `make check-leaks`: sin hallazgos.
- `TIANGUIS_REQUIRE_CONTAINERS=1 TESTCONTAINERS_RYUK_DISABLED=true make test`
  con DOCKER_HOST configurado al socket Podman local: **364 passed en 40.00 s**,
  **cero skips**, 281 unit + 46 integration + 37 regression, 29 snapshots.
- Cobertura de aplicación: **100%**, 431 sentencias y 70 ramas. Esta medida
  corresponde a `src/`, no mide la cobertura del script del escáner.
- El primer intento dentro del sandbox no accedió al runtime; la corrida exitosa
  se ejecutó fuera del sandbox con contenedores reales.
- Búsqueda completa en `docs/phases/`: sin rutas de usuario, temporales absolutas
  ni UID en rutas del runtime. `git diff --check` correcto.
- Sin cambios de contrato MCP, esquema, dependencias ni CI. Pendiente comprobar
  el pipeline del nuevo HEAD publicado; estos resultados son locales.
