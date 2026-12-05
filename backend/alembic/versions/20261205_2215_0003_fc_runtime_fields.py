"""fc_runtime_fields

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-05 22:15:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('deployments', sa.Column('fc_version', sa.Text(), nullable=True))
    op.add_column('deployments', sa.Column('runtime_host', sa.Text(), nullable=True))
    op.add_column('games', sa.Column('runtime_host', sa.Text(), nullable=True))
    op.execute("UPDATE games SET public_url = NULL WHERE runtime_host IS NULL")


def downgrade() -> None:
    op.drop_column('games', 'runtime_host')
    op.drop_column('deployments', 'runtime_host')
    op.drop_column('deployments', 'fc_version')
