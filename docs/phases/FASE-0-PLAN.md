# FASE 0 — Plan: esqueleto, calidad y pruebas

> Rama: `fase-0`. Fuente de verdad: `docs/ARCHITECTURE.md` y `AGENTS.md`.
> Objetivo: repositorio listo para que cualquier modelo trabaje con calidad garantizada.
> **Sin lógica de negocio todavía** (no se crean tablas, herramientas MCP del contrato ni workers).

## Alcance

Entregar:

1. Estructura de repo conforme a `docs/ARCHITECTURE.md` §8.
2. `pyproject.toml` con stack, ruff, mypy estricto sobre `src/`, pytest con marcadores y cobertura.
3. `Makefile` con `install/lint/unit/integration/regression/test/up/down`.
4. `docker-compose.yml` (Postgres 16 + pgvector, Redis 7, PgBouncer) y `.env.example`.
5. `.gitlab-ci.yml` que corre `make lint` y `make test` (con dind para testcontainers).
6. `.pre-commit-config.yaml` con ruff y mypy.
7. `AGENTS.md` con reglas del prompt maestro, comandos, estrategia de pruebas y la Política de pruebas obligatoria copiada textual.
8. Tests semilla que validen la infraestructura de pruebas (unit de config, integration Postgres+Redis por testcontainers, regression de snapshot JSON).
9. Fixture reutilizable de cliente MCP en `tests/integration/conftest.py` (servidor en memoria).
10. `README.md` con cómo correr todo.
11. `docs/ARCHITECTURE.md` (copia canónica del documento de arquitectura) y `docs/phases/FASE-0-REPORT.md`.

Fuera de alcance: esquema SQL, migraciones, Alembic, seed de taxonomía, herramientas MCP del contrato, auth, rate limit, moderación, embeddings, CI de publicación (se conserva el existente).

## Entorno de ejecución (hallazgos)

- El sandbox de desarrollo solo tiene Python 3.14 y **no puede ejecutar contenedores** (sin socket Docker; podman falla al crear user namespaces: `newuidmap: write to uid_map failed`). Se instala **Python 3.12 gestionado con `uv`** dentro del workspace para validar con la versión del stack (`.venv`, ignorado por git).
- Por eso: `make unit` y `make regression` corren al 100% en local; `make integration` se ejecuta en CI con `docker:dind`. Los fixtures de testcontainers hacen `pytest.skip` con motivo explícito cuando no hay runtime de contenedores, y el CI **falla** si dind no está disponible (guard explícito), de modo que el skip no puede enmascarar un CI roto.
- El fixture de cliente MCP en memoria **no** requiere contenedores y sí se valida en local.

## Tareas y criterios de aceptación verificables

| # | Tarea | Archivos | Criterio de aceptación |
|---|---|---|---|
| T1 | Estructura de paquetes y tests | `src/tianguis/{mcp_server,domain,db,workers,llm}/__init__.py`, `tests/{unit,integration,regression,security,load}/`, `migrations/`, `seeds/` | `find` muestra la estructura de §8; `python -c "import tianguis.mcp_server.app"` funciona |
| T2 | `pyproject.toml` | `pyproject.toml` | `pip install -e ".[dev]"` instala sin error; ruff/mypy/pytest leen su configuración; mypy `strict` sobre `src` |
| T3 | `Makefile` | `Makefile` | `make lint`, `make unit`, `make integration`, `make regression`, `make test`, `make up`, `make down` existen y son ejecutables |
| T4 | Compose y entorno | `docker-compose.yml`, `.env.example`, `.gitignore` | `docker compose config` (o `podman-compose config`) valida el YAML; servicios `postgres`, `redis`, `pgbouncer` con healthchecks; `.env.example` sin secretos reales |
| T5 | CI | `.gitlab-ci.yml` | jobs `lint` (`make lint`) y `test` (`make test`, con dind y guard de runtime); el YAML parsea con `yaml.safe_load` |
| T6 | pre-commit | `.pre-commit-config.yaml` | `pre-commit run --all-files` ejecuta ruff check, ruff-format y mypy sin fallar |
| T7 | `AGENTS.md` | `AGENTS.md` | contiene las reglas 1–10 del prompt maestro, la tabla de estrategia de pruebas, comandos estándar y la Política de pruebas obligatoria **copiada textual** de `docs/ARCHITECTURE.md` |
| T8 | Tests semilla | `tests/unit/test_config.py`, `tests/integration/test_infra.py`, `tests/regression/test_snapshot_example_ad.py` | `pytest -m unit`/`-m integration`/`-m regression` colecciona y ejecuta cada tipo; integration cubre ping a Postgres (pgvector) y Redis |
| T9 | Fixture cliente MCP | `tests/integration/conftest.py`, `src/tianguis/mcp_server/app.py` | fixture de sesión MCP en memoria devuelve cliente usable (`initialize` + `list_tools`) sin red externa; test de integración lo ejercita |
| T10 | Código base mínimo de config/app | `src/tianguis/config.py`, `src/tianguis/mcp_server/app.py` | `Settings` lee variables de entorno con prefijo `TIANGUIS_` y `get_settings()` es cacheado; `create_app()` devuelve FastMCP sin herramientas de negocio |
| T11 | README y docs | `README.md`, `docs/ARCHITECTURE.md`, `docs/phases/FASE-0-PLAN.md` | README explica requisitos, `make install`, `make up`, `make test`, comandos y estructura |
| T12 | Verificación y reporte | `docs/phases/FASE-0-REPORT.md` | `make lint` y `make test` verdes en limpio; reporte con conteos por tipo, cobertura, decisiones y pendientes para Codex |

## Trazabilidad de la Política de pruebas (unit + integration + regression por función)

Funciones/código nuevo en Fase 0 (lo demás son configs/docs):

| Función | Unit | Integration | Regression |
|---|---|---|---|
| `tianguis.config.Settings` (validación/env) | `tests/unit/test_config.py` | `tests/integration/test_mcp_client.py` (la config alimenta `create_app`) | `tests/regression/test_snapshot_config.py` |
| `tianguis.config.get_settings` | `tests/unit/test_config.py` | idem anterior | `tests/regression/test_snapshot_config.py` |
| `tianguis.mcp_server.app.create_app` | `tests/unit/test_app.py` | `tests/integration/test_mcp_client.py` | `tests/regression/test_snapshot_mcp_server.py` |
| Infra de tests (fixtures de contenedores y cliente MCP) | — (es la propia infraestructura) | `tests/integration/test_infra.py`, `tests/integration/test_mcp_client.py` | snapshots de JSON de ejemplo (infra de snapshots) |

Los snapshots se actualizan solo con justificación escrita en `docs/phases/FASE-0-REPORT.md`.

## Decisiones a registrar en el reporte

1. `mcp` se fija con cota de versión compatible con FastMCP/Streamable HTTP documentado; verificar API de cliente en memoria al instalar.
2. `pydantic-settings` para configuración por entorno (12-factor); sin secretos por defecto.
3. Compose con **PgBouncer** opcional como servicio del stack dev; la app usa pool async directo salvo que se configure `TIANGUIS_DATABASE_URL` al puerto de PgBouncer.
4. `migrations/` (no `alembic/`) según §8; CODEOWNERS referencia `/alembic/` — se reporta la inconsistencia, no se toca CODEOWNERS.
5. La integración local está limitada por el sandbox; CI es la verificación autoritativa de testcontainers.
6. `make test` ejecuta los tres marcadores en una sola invocación para medir cobertura agregada con umbral 80%.

## Riesgos

- API de `mcp` 2.x puede diferir de la documentada; si rompe el fixture en memoria, se fija `mcp>=1.30,<2` y se anota la decisión.
- `docker-compose.yml` no se puede arrancar en este sandbox; se valida sintaxis con el parser disponible y healthchecks por revisión.
- pre-commit con hooks locales (`language: system`) requiere haber instalado `.[dev]`; se documenta en README.

## Definición de terminado (Fase 0)

- [ ] `make lint` verde (ruff check, ruff format --check, mypy estricto en src).
- [ ] `make test` verde (unit + integration + regression; en local con skip justificado de contenedores, en CI completo).
- [ ] `make unit`, `make integration`, `make regression` individuales funcionan.
- [ ] CI configurado con `make lint` y `make test`.
- [ ] README con instrucciones completas.
- [ ] `docs/phases/FASE-0-REPORT.md` escrito con conteos, cobertura, decisiones y pendientes para Codex.
- [ ] Commits pequeños en `fase-0`.

## Correcciones de la tercera verificación Codex

Antes de implementar, se fijan estos criterios:

1. Añadir regresión que ejecute `redis_container` con fake y compruebe imagen,
   entrega y cierre del contenedor; conservar los snapshots anteriores.
2. Eliminar el caso unitario redundante que llama al Docker real; conservar
   casos aislados de `_containers_available` y verificar cierre ante error.
3. Añadir caso dorado de `_containers_available` con ping verdadero/falso/error
   y fábrica fallida, comprobando el cierre del cliente.
4. Corregir la matriz y documentar justificación de nuevos casos dorados.
5. Commitear cambios en `fase-0`, clonar ese SHA con entorno nuevo, ejecutar
   up/lint/unit/integration/regression/test y guardar logs y matriz completa.
6. Consultar acceso a GitLab y evidencia de CI; no afirmar pipeline verde sin
   ejecución observada. No modificar publicación ni secretos para obtenerlo.
