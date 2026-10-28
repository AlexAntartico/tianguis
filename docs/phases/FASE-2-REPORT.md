# FASE 2 — REPORTE: servidor MCP funcional con herramientas núcleo

> **ESTADO: BORRADOR EN CURSO.** Se completa al cerrar T7–T9.

- **Rama:** `fase-2` (desde `fase-1`).
- **Fuente de verdad:** `docs/ARCHITECTURE.md` (§4, §5, §8) y `AGENTS.md` (§7).
- **Plan de la fase:** `docs/phases/FASE-2-PLAN.md` (decisiones D1–D10).

## 1. Resumen ejecutivo

(Se completa al final.)

## 2. Tareas y evidencia

(Se completa al final.)

## 3. Matriz función × pruebas (política §7)

(Se completa al final.)

## 4. Decisiones tomadas

### D11 · Infraestructura de pruebas sin runtime de contenedores (T1)

El entorno de desarrollo de esta sesión **no tiene runtime de contenedores
utilizables** (sin Docker; podman roto porque `newuidmap` no tiene setuid en
este host). En lugar de renunciar a las pruebas de integración reales:

- Se compilaron **PostgreSQL 16.9 + pgvector 0.8.0 y Redis 7.4.5 desde su
  código fuente**, como usuario, fuera del repo (directorio local ignorado;
  ver §7 para reproducirlo).
- Los fixtures de integración (`tests/integration/conftest.py`) aceptan
  servicios reales externos vía `TIANGUIS_TEST_POSTGRES_URL` /
  `TIANGUIS_TEST_REDIS_URL` (prioridad sobre testcontainers; sin variable se
  conserva el comportamiento histórico de skip/fail). **CI no cambia.**
- El aislamiento global de pruebas conserva las variables `TIANGUIS_TEST_*`
  porque son infraestructura de tests, no ajustes de la app.

### Resto de decisiones (D1–D10)

Fijadas por escrito ANTES de codear en `docs/phases/FASE-2-PLAN.md`:
D1 errores JSON compactos con código estable vía `ToolError` (se añade
`INTERNAL` para fallos inesperados: la lista de §4 no es cerrada y no cambia
el contrato); D2 token Bearer con hash SHA-256 + pepper y middleware ASGI
puro; D3 ventana deslizante atómica en Redis (Lua) configurable; D4 cursores
opacos firmados con HMAC (cursor alterado → `NOT_FOUND`); D5 `search_ads`
con filtros de igualdad exacta sobre `attributes` y visibilidad
`pending|live`; D6 respuestas compactas sin campos vacíos; D7 caché de
taxonomía read-through con invalidación al sembrar; D8 structlog sin
tokens/hashes/`untrusted_text`; D9 respaldo de servicios reales (D11); D10
snapshots afectados se actualizan con justificación.

## 5. Problemas abiertos

(Se completa al final.)

## 6. Qué debe verificar Codex

(Se completa al final.)

## 7. Reproducción del entorno de integración local (sin Docker)

```bash
# 1) Compilar servicios (una sola vez; ~5 min con 16 hilos):
mkdir -p .tmp/dev-services/src && cd .tmp/dev-services/src
curl -fsSL -o pg.tar.gz https://ftp.postgresql.org/pub/source/v16.9/postgresql-16.9.tar.gz
tar xzf pg.tar.gz && cd postgresql-16.9
./configure --prefix="$PWD/../pgsql" --without-readline --without-zlib --without-icu
make -j16 >/dev/null && make install >/dev/null && cd ..
curl -fsSL -o pgvector.tar.gz https://github.com/pgvector/pgvector/archive/refs/tags/v0.8.0.tar.gz
tar xzf pgvector.tar.gz && cd pgvector-0.8.0
make -j16 PG_CONFIG="$PWD/../../pgsql/bin/pg_config" && make install PG_CONFIG="$PWD/../../pgsql/bin/pg_config" && cd ..
curl -fsSL -o redis.tar.gz https://download.redis.io/releases/redis-7.4.5.tar.gz
tar xzf redis.tar.gz && cd redis-7.4.5 && make -j16 redis-server redis-cli
# 2) initdb + bases:
"$PWD/../../pgsql/bin/initdb" -D "$PWD/../../pgdata" -U tianguis --auth=trust -E UTF8
# 3) El wrapper .tmp/dev-services/run-with-services.sh arranca ambos, exporta
#    TIANGUIS_TEST_POSTGRES_URL / TIANGUIS_TEST_REDIS_URL y corre el comando dado:
cd ../../.. && .tmp/dev-services/run-with-services.sh .venv/bin/python -m pytest -m integration -q
```

## 8. Contenido pendiente de este borrador

- T7 (herramientas + fábrica + logging), T8 (auditoría Kimi), T9 (cliente
  MCP externo por HTTP real).
- Conteos finales de `make test` por marcador y cobertura.
- Matriz función × (unit/integration/regression).
- Commits de la fase.
