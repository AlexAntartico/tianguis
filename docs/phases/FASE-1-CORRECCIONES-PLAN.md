# FASE 1 — Plan de correcciones tras la verificación Codex (`ec75932`)

Fuente: `docs/phases/FASE-1-VERIFICACION-CODEX.md` (veredicto: CAMBIOS REQUERIDOS).
Los 4 hallazgos priorizados fueron verificados y reproducidos por el Lead antes
de delegar (ver §0). Un prompt individual por hallazgo; asignación:

| Hallazgo | Ejecutor | Prompt |
|---|---|---|
| P1 — política de 3 pruebas por función | `ask_kimi` (lee mucho código, matriz amplia) | §P1 |
| P2a — `attr_schema` de raíces como JSON `'null'` | `ask_mimo` (tarea corta y acotada) | §P2a |
| P2b — tests de migración dependen del orden | Lead (reestructuración mecánica de un test) | §P2b |
| P2c — `SRV:CLA` descripción/enum incoherentes | Lead (cambio de texto + ejemplos + snapshot) | §P2c |

Después de integrar: `make lint` + `make test` (0 skips), un commit por corrección
y verificación final con `ask_pro` (autorizado por el humano en esta sesión).

## 0. Verificación de los hallazgos (Lead, 2026-10-27)

- **P2a** reproducido contra Postgres 16 real tras `upgrade head` + seed:
  `SELECT count(*), count(*) FILTER (WHERE attr_schema IS NULL), count(*) FILTER
  (WHERE attr_schema = 'null'::jsonb) FROM categories WHERE parent_code IS NULL`
  → `(10, 0, 10)`. Confirmado.
- **P2b** reproducido:
  `pytest tests/integration/test_migration.py::test_downgrade_base__drops_the_five_tables_and_indexes
  tests/integration/test_migration.py::test_upgrade_head__creates_five_tables_and_vector_extension -q`
  → `1 failed, 1 passed`. Confirmado.
- **P2c** reproducido: `Draft202012Validator` rechaza
  `{"subject":"Matemáticas","level":"preparatoria","mode":"en_linea"}`; la
  descripción dice «para todos los niveles». Confirmado.
- **P1** cotejado contra el código: `tests/integration/conftest.py` instancia
  `AsyncSession` directamente (nunca `build_sessionmaker`); los snapshots del CLI
  fakedean `_seed_from_dsn`; el snapshot del seed nunca pasa por `_apply_row`;
  el YAML raíz no trae `attr_schema` (el field validator no corre para el
  default); no hay unit de `migrations/env.py` ni de `upgrade`/`downgrade`; la
  cobertura no incluye `migrations/`. Confirmado.

## Prompt P1 — `ask_kimi`: cerrar la matriz función × (unit/integration/regression)

Objetivo, archivos exactos, interfaz, tests que deben pasar y criterio de salida
se pasan en la delegación. Resumen: añadir las pruebas que faltan en la matriz de
Codex (líneas 137–188 del informe), sin tocar `src/` ni los archivos en curso del
Lead y de MiMo (`tests/integration/test_migration.py`, `src/tianguis/db/seed.py`,
`src/tianguis/domain/models.py`, `seeds/taxonomy.yaml`,
`tests/integration/test_seed_null_semantics.py`).

## Prompt P2a — `ask_mimo`: `attr_schema` de raíces como SQL `NULL`

Objetivo, archivos exactos, interfaz, tests que deben pasar y criterio de salida
("termina cuando X pase; si no, detente y reporta") se pasan en la delegación.
Resumen: `JSONB(none_as_null=True)` en `models.Category.attr_schema`,
normalización de filas legacy (`'null'::jsonb` → `NULL`) en el seed, y test que
compruebe con SQL crudo `attr_schema IS NULL` para las 10 raíces.

## Prompt P2b — Lead: prueba de migración autocontenida

Reescribir `tests/integration/test_migration.py` para que cada prueba prepare su
propio estado (upgrade/downgrade explícitos) o agrupar el ciclo completo
upgrade → downgrade → upgrade en una única prueba autocontenida; mantener las
verificaciones de tablas/índices/extensión/CHECK/FK. Criterio de salida: el par
que hoy falla (`downgrade...` seguido de `upgrade...`) pasa en cualquier orden, y
`make integration` verde con 0 skips.

## Prompt P2c — Lead: coherencia semántica de `SRV:CLA`

Alinear la descripción de `SRV:CLA` con el enum real (primaria, secundaria,
universidad, adultos) — sin cambiar el vocabulario del enum — y añadir ejemplos
representativos válidos e inválidos como unit test
(`{"subject":"Matemáticas","level":"universidad","mode":"en_linea"}` válido;
`"preparatoria"` inválido). El cambio de descripción actualiza
`test_snapshot_taxonomy.ambr` (hash del spec): se justifica en el reporte.

## Criterios de salida globales

- `make lint` verde; `make test` verde con `TIANGUIS_REQUIRE_CONTAINERS=1`,
  0 skips, cobertura ≥ 80% (sin bajar el 100% actual sin justificar).
- Matriz función × (unit/integration/regression) del reporte actualizada y sin
  celdas NO para funciones de producto/migraciones de la fase.
- Un commit por corrección + verificación final con `ask_pro` e informe en
  `docs/phases/`.

## Reverificación Codex de ef11920 — cierre residual P2a (2026-10-27)

Antes de modificar pruebas: la corrección funcional de SQL NULL tiene pruebas
integration, pero no un caso regression que reproduzca la representación SQL
incorrecta ni un unit que verifique la serialización de None del tipo JSONB.
Se delega este único remanente P2a a un subagente con alcance exclusivo en
`tests/unit/test_seed_null_semantics.py` y
`tests/regression/test_seed_null_semantics.py` (archivos nuevos).

Criterios: comprobar el bind processor real (None → SQL NULL); congelar con
aserciones doradas SQL los conteos de raíces tras seed fresco y tras reparar
JSON null legacy, incluyendo segunda corrida idempotente. Los tests deben
fallar al revertir independientemente none_as_null y la normalización legacy.
Conservar las pruebas integration existentes. Sin cambios de contrato, esquema,
runtime ni snapshots existentes. El Lead verificará diff, lint y suite completa;
un subagente independiente revisará el resultado final. Se actualizará la
matriz completa y el reporte de cierre con evidencia nueva.

### Remanente P2b confirmado por revisión independiente

El ciclo integration empieza en downgrade sin preparar head. Aislado sobre DB
nueva puede pasar sin ejecutar downgrade de la revisión. Se delega un segundo
subagente exclusivamente a `tests/integration/test_migration.py`: preparar y
comprobar tablas en head antes de bajar a base, conservar verificación posterior
y restauración finally. Criterio: prueba aislada y orden invertido pasan; retirar
el cuerpo real de downgrade debe hacerla fallar. No cambiar runtime ni helpers
compartidos. La migración real mantiene unit e integration/regression existentes.
