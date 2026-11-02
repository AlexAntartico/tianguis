# Migraciones

Migraciones de Alembic, según `docs/ARCHITECTURE.md` §8.

- **Fase 0**: solo existía el directorio.
- **Fase 1**: `alembic.ini` (raíz), `migrations/env.py` (async, lee
  `TIANGUIS_DATABASE_URL` o inyecta `sqlalchemy.url`) y la revisión inicial
  `0001_initial_schema` con las tablas `categories`, `agents`, `ads`, `messages`
  y `moderation_log`, sus índices y la extensión `vector`.
- **Revisión `0002_unique_agents_token_hash`**: añade la restricción de unicidad
  `uq_agents_token_hash` (`UNIQUE (token_hash)`) sobre `agents`, garantizando
  unicidad e índice B-tree único para la autenticación por hash de token.

## Uso

```bash
make migrate                      # alembic upgrade head
.venv/bin/alembic downgrade base  # baja todo el esquema
.venv/bin/alembic upgrade head    # vuelve a subir
```

El DSN sale de `TIANGUIS_DATABASE_URL` (ver `.env.example`). En pruebas, la
migración se ejercita con `testcontainers` en
`tests/integration/test_migration.py` y su esquema dorado queda en
`tests/regression/test_snapshot_schema.py`.

Nota para Codex: `CODEOWNERS` referencia `/alembic/` mientras que §8 define
`migrations/`; se deja `migrations/` como fuente de verdad y la inconsistencia
se reporta en `docs/phases/FASE-0-REPORT.md` (sigue abierta).
