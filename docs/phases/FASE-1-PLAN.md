# FASE 1 — Plan: modelo de datos y taxonomía inicial

- **Rama:** `fase-1`. **Fuente de verdad:** `docs/ARCHITECTURE.md` (§5 modelo de datos, §8 estructura) y `AGENTS.md`.
- **Escrita antes de codear** (regla 1 del prompt maestro y §6.1 de `AGENTS.md`).
- **Alcance:** solo Fase 1. No se implementan herramientas MCP (§4) ni se empieza la Fase 2.

## 0. Entorno de ejecución de la fase

Los contenedores de `testcontainers` se ejecutan con Podman (no hay Docker). Variables
necesarias en cada corrida local (así se generó la evidencia de la Fase 0):

```bash
export PATH="$PWD/.venv/bin:$PATH"
export DOCKER_HOST=unix://<RUNTIME>/podman/podman.sock
export TESTCONTAINERS_RYUK_DISABLED=true
export TIANGUIS_REQUIRE_CONTAINERS=1
```

`python` del sistema es 3.14.8; **la fase se valida con el Python 3.12.15 de `.venv`**
(`PATH` con `.venv/bin` primero). Sin `TIANGUIS_REQUIRE_CONTAINERS=1` los tests de
contenedores hacen skip y no se cumple el criterio de cero skips.

## 1. Tareas, archivos e interfaces

### T1. Modelos SQLAlchemy + migración Alembic (`ask_glm53`)

Archivos exactos:

- `src/tianguis/domain/models.py` — `Base` (`DeclarativeBase`) + `Category`, `Agent`, `Ad`, `Message`, `ModerationLog` según §5.
- `alembic.ini` (raíz, `script_location = migrations`) y `migrations/env.py` (async, DSN desde `TIANGUIS_DATABASE_URL` o `sqlalchemy.url` inyectado), `migrations/script.py.mako`.
- `migrations/versions/0001_initial_schema.py` — `CREATE EXTENSION IF NOT EXISTS vector` + las 5 tablas, índices y CHECKs.
- `tests/unit/test_models.py`, `tests/integration/test_migration.py`, `tests/regression/test_snapshot_schema.py`, fixtures DB en `tests/integration/conftest.py`.

Decisión de tipos (fija para no cambiar el esquema a mitad de fase):

| tabla | columnas |
|---|---|
| `categories` | `code VARCHAR(7) PK`; `parent_code VARCHAR(7) NULL FK categories.code`; `name VARCHAR(80) NOT NULL`; `description TEXT NOT NULL`; `synonyms TEXT[] NOT NULL DEFAULT '{}'`; `excludes TEXT[] NOT NULL DEFAULT '{}'`; `attr_schema JSONB NULL`; `embedding VECTOR NULL` (sin dimensión: los embeddings llegan en Fase 4) |
| `agents` | `id UUID PK DEFAULT gen_random_uuid()`; `token_hash VARCHAR(128) NOT NULL`; `display_name VARCHAR(80) NOT NULL`; `reputation INTEGER NOT NULL DEFAULT 0`; `status VARCHAR(16) NOT NULL DEFAULT 'active'`; `created_at TIMESTAMPTZ NOT NULL DEFAULT now()` |
| `ads` | `id UUID PK`; `agent_id UUID NOT NULL FK agents.id`; `subcat_code VARCHAR(7) NOT NULL FK categories.code`; `title VARCHAR(200) NOT NULL`; `body TEXT NOT NULL`; `attributes JSONB NOT NULL DEFAULT '{}'`; `price NUMERIC(12,2) NULL`; `currency VARCHAR(3) NULL`; `location TEXT NULL`; `status VARCHAR(16) NOT NULL DEFAULT 'pending' CHECK IN ('pending','live','rejected','closed')`; `mod_score DOUBLE PRECISION NULL`; `created_at TIMESTAMPTZ NOT NULL DEFAULT now()` |
| `messages` | `id UUID PK`; `ad_id UUID NOT NULL FK ads.id`; `from_agent UUID NOT NULL FK agents.id`; `to_agent UUID NOT NULL FK agents.id`; `body TEXT NOT NULL`; `status VARCHAR(16) NOT NULL DEFAULT 'pending'`; `created_at TIMESTAMPTZ NOT NULL DEFAULT now()` |
| `moderation_log` | `id UUID PK`; `object_type VARCHAR(16) NOT NULL`; `object_id UUID NOT NULL`; `verdict VARCHAR(32) NOT NULL`; `confidence DOUBLE PRECISION NOT NULL`; `model VARCHAR(64) NOT NULL`; `created_at TIMESTAMPTZ NOT NULL DEFAULT now()` |

Índices obligatorios (§5), con nombre exacto:

- `ix_ads_subcat_status_created` = `(subcat_code, status, created_at DESC)`
- `ix_ads_attributes` = GIN sobre `attributes`
- `ix_messages_to_agent_created` = `(to_agent, created_at)`

**CA-T1:** `alembic upgrade head` crea las 5 tablas, la extensión `vector` y los 3
índices con su definición exacta (DESC/GIN comprobados por `pg_indexes`); `alembic
downgrade base` las elimina; segundo `upgrade head` funciona. Unit: `Base.metadata`
(tablas, columnas, nullabilidad, índices, CHECK) y DDL compilado con dialecto
postgresql (incluye `VECTOR` y `created_at DESC`). Integration: migración real en
Postgres 16 + pgvector. Regression: snapshot dorado del esquema (tablas → columnas,
índices, extensión) leído de Postgres migrado.

### T2. Validador de claves (`Lead`)

Archivo: `src/tianguis/domain/taxonomy.py`.

- Alfabeto de 32 símbolos `ABCDEFGHJKLMNPQRSTUVWXYZ23456789` (sin `O`, `I`, `0`, `1`), 3 caracteres por nivel, separador `:`.
- API pública: `ALPHABET`, `SEGMENT_LEN`, `is_valid_segment`, `is_valid_category`, `is_valid_subcat`, `validate_category`, `validate_subcat`, `split_subcat`; error `InvalidTaxonomyKey(ValueError)` con atributo `code` estable (`INVALID_CAT`, `INVALID_SUBCAT`).
- Estricto: exige mayúsculas (no normaliza), rechaza `AA`/`AAAA`/`AA:BB`/`:`, `A:B` y cualquier carácter fuera del alfabeto.

**CA-T2:** unit con válidas, inválidas, alfabeto prohibido (O/I/0/1), longitud ≠3,
sin `:`/con `:` de más, minúsculas; errores con `code` estable. Integration: el
validador se ejerce a través del flujo real de carga del seed (`load_taxonomy` +
`make seed`) contra Postgres (política §7: función puramente interna, se indica el
flujo que la usa). Regression: corpus de claves del YAML validado → snapshot.

### T3. `seeds/taxonomy.yaml` + parser (`Lead`)

Archivos: `seeds/taxonomy.yaml`, `src/tianguis/domain/taxonomy.py` (parser y modelos
Pydantic `Taxonomy`, `CategorySpec`, `SubcategorySpec`, `load_taxonomy(path)`),
`pyproject.toml` (declarar `pyyaml` y `jsonschema`: hoy llegan de forma transitiva y
el seed las usa de forma directa; se justifica en el reporte).

- 10 categorías, 4–6 subcategorías cada una, la primera `CMP` (Cómputo).
- Cada nodo: `name`, `description`, `synonyms`, `excludes`; cada subcategoría además `attr_schema` (JSON Schema `type: object`, `additionalProperties: false`, `required` ⊆ `properties`). Las categorías raíz llevan `attr_schema: null`.
- Todas las claves pasan el validador; sin duplicados; subcategoría con prefijo de su categoría.

**CA-T3:** parser unit-tested (YAML válido, claves inválidas, attr_schema no-JSON-Schema,
duplicados, prefijo incorrecto); todas las claves del archivo real válidas; recuento
8–10 categorías y 4–6 subcat/categoría asertado en tests.

### T4. Seed idempotente (`Lead`)

Archivos: `src/tianguis/db/seed.py`, `Makefile` (targets `migrate` y `seed`), tests.

- `seed_taxonomy(session, taxonomy) -> SeedResult(inserted, updated, unchanged)`; upsert por `code`, padres antes que hijos; `main(argv)` = CLI `python -m tianguis.db.seed [--dsn] [--file]`.
- `make seed` ejecuta el CLI con `TIANGUIS_DATABASE_URL`; `make migrate` ejecuta `alembic upgrade head`.

**CA-T4:** dos corridas consecutivas dejan exactamente el mismo contenido (segunda:
`inserted=0, updated=0, unchanged=N`), comparado por snapshot ordenado; integration
corre el CLI real (`python -m tianguis.db.seed`) dos veces contra Postgres 16;
unit cubre el plan de cambios (diff spec→estado) sin DB.

### T5. Repositorios async (`ask_glm53`)

Archivos: `src/tianguis/db/session.py`, `src/tianguis/db/repositories.py`, tests.

- `session.py`: `build_engine(dsn) -> AsyncEngine` (pool_pre_ping), `build_sessionmaker(engine) -> async_sessionmaker[AsyncSession]`.
- `TaxonomyRepository(session)`: `async list_categories(parent=None) -> list[Category]` (sin padre = raíces; orden por `code`), `async get(code) -> Category | None`.
- `AdsRepository(session)`: `async create(*, agent_id, subcat_code, title, body, attributes=None, price=None, currency=None, location=None) -> Ad`, `async get(ad_id) -> Ad | None`, `async search(subcat_code, *, status=None, limit=25, cursor=None) -> tuple[list[Ad], str | None]` (keyset por `created_at DESC, id DESC`, `limit` validado 1..25, cursor opaco base64 con `created_at|id`; cursor inválido → `ValueError`).
- Fixtures DB reutilizables (las usa T4 también): `async_database_url`, `migrated_database` (sync, `upgrade head` una vez por sesión; evita `asyncio.run` dentro de loop), `db_engine`, `db_session` (transacción con rollback por test).

**CA-T5:** unit con sesión fake para `list_categories`/`get`/`create`/`search` (límites,
cursor, invalidación) y roundtrip de cursor; integration contra Postgres real con
paginación real; regression: snapshot de `search` con ids/fechas fijos (orden estable)
y, si aplica, snapshot de `list_categories`.

## 2. Delegación

| Tarea | Quién | Archivos (dueño único) |
|---|---|---|
| T1 modelos/migración/fixtures DB | `ask_glm53` | `domain/models.py`, `alembic.ini`, `migrations/**`, `tests/integration/conftest.py` |
| T5 session/repositorios | `ask_glm53` | `db/session.py`, `db/repositories.py`, tests unit/integration/regression propios |
| T2 validador | Lead | `domain/taxonomy.py` (parte validador) + tests |
| T3 YAML/parser | Lead | `seeds/taxonomy.yaml`, `domain/taxonomy.py` (parser), `pyproject.toml`, tests |
| T4 seed/Makefile | Lead | `db/seed.py`, `Makefile`, tests |
| Revisión final coherencia YAML↔modelos↔docs | `ask_kimik3` | solo lectura |

Reglas de la delegación: el subagente **no** toca archivos fuera de su lista, **no**
hace `git add/commit`, y devuelve diff + comandos ejecutados + salidas. Cada función
pública nueva lleva unit, integration y regression; si el tipo de prueba no aplica a
una función puramente interna, se indica el flujo real que la cubre (política §7).
`ask_mimo26pro` solo si aparece una pieza corta y acotada; hoy no está prevista.
`ask_pro` no se usa.

## 3. Orden de commits (rama `fase-1`)

1. `docs: plan de la fase 1`
2. `feat(db): modelos, migración inicial y fixtures de base de datos` (T1)
3. `feat(domain): validador de claves de taxonomía` (T2)
4. `feat(seed): taxonomía inicial y parser del seed` (T3)
5. `feat(db): comando de seed idempotente` (T4)
6. `feat(db): repositorios async de taxonomía y anuncios` (T5)
7. `docs: actualización de §5 y reporte de la fase 1` (si el esquema se detalla)

## 4. Criterios de salida de la fase

- [ ] `make lint` verde (ruff check + ruff format --check + mypy estricto).
- [ ] `make test` verde con `TIANGUIS_REQUIRE_CONTAINERS=1`: **cero skips**, cobertura ≥ 80% (no bajar del 100% actual sin justificar).
- [ ] `alembic downgrade base && alembic upgrade head` verificado por CLI contra Postgres 16 + pgvector (salida guardada en el reporte).
- [ ] Un commit por tarea; sin cambios al contrato MCP §4.
- [ ] `docs/phases/FASE-1-REPORT.md` con matriz función × (unit/integration/regression), comandos y salidas resumidas, decisiones, pendientes y qué verifica Codex.
- [ ] `docs/ARCHITECTURE.md` §5 actualizado solo si se detalló el esquema (tipos/constraints), sin cambiar columnas ni índices.
- [ ] Nada de Fase 2.

## 5. Saneamiento de evidencia solicitado en revisión Duo

- Sustituir rutas personales, temporales y del runtime local en la evidencia
  histórica por marcadores documentados, conservando resultados y errores.
- Retirar rutas personales de los documentos de verificación relacionados.
- Documentar el tratamiento de logs futuros y el carácter editado de la evidencia.
- Aceptación: ninguna ruta personal ni temporal absoluta en la evidencia; diff
  limitado a documentación, sin cambios de resultados, conteos o cobertura.

## 6. Respuesta a Duo en MR !3

- Verificar cada comentario contra el HEAD publicado; no aplicar supresiones
  de lint si el comando real no reproduce el hallazgo.
- Completar saneamiento documental con `<TMP>` y `<RUNTIME>`; aceptación:
  búsqueda sin rutas locales en `docs/phases/`, conservando resultados históricos.
- Detectar UUID hexadecimales en mayúsculas y mezcla de casos; unit, CLI real
  y regresión deben fallar antes de corregir el patrón y pasar después.
- Retirar marcador sin uso y exigir `make` en los tests de su target, sin skips;
  comprobar el fallo explícito simulando su ausencia.
- Ejecutar lint, check-leaks y suite completa con contenedores obligatorios;
  documentar resultados y responder individualmente en GitLab.
- Actualizar título y descripción del MR para reflejar el alcance real de Fase 1.
