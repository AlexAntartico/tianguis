"""Restricción UNIQUE sobre agents.token_hash (uq_agents_token_hash).

Garantiza unicidad de credenciales hasheadas en PostgreSQL y crea el índice
B-tree único de respaldo para ``AgentsRepository.get_by_token_hash`` (docs/ARCHITECTURE.md §5).

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-01
"""

from __future__ import annotations

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Añade la restricción UNIQUE uq_agents_token_hash sobre agents.token_hash."""
    op.create_unique_constraint(op.f("uq_agents_token_hash"), "agents", ["token_hash"])


def downgrade() -> None:
    """Elimina la restricción UNIQUE uq_agents_token_hash de agents."""
    op.drop_constraint(op.f("uq_agents_token_hash"), "agents", type_="unique")
