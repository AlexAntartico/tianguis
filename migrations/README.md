# Migraciones

Directorio reservado para Alembic, según `docs/ARCHITECTURE.md` §8.

- **Fase 0**: solo existe el directorio (sin lógica de negocio).
- **Fase 1**: se agrega `alembic.ini`, `migrations/env.py` y las revisiones del
  esquema (`categories`, `agents`, `ads`, `messages`, `moderation_log`).

Nota para Codex: `CODEOWNERS` referencia `/alembic/` mientras que §8 define
`migrations/`; se deja `migrations/` como fuente de verdad y la inconsistencia
se reporta en `docs/phases/FASE-0-REPORT.md`.
