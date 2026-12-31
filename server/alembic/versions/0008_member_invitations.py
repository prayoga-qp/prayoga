# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""project_members.status (invited / active) and accepted_at: invitations to a project (collaboration C2)

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-12
"""
from alembic import op
import sqlalchemy as sa


revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('project_members', sa.Column('status', sa.String(length=20), nullable=False, server_default='active'))
    op.add_column('project_members', sa.Column('accepted_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.execute("DELETE FROM project_members WHERE status <> 'active'")      # pending invitations go
    _drop_column('project_members', 'accepted_at')
    _drop_column('project_members', 'status')


def _drop_column(table: str, column: str) -> None:
    """Drop a column in place. On SQLite not with batch_alter_table: that copies the table, and with foreign keys on
    the copy's DROP TABLE would cascade to the rows that refer to it (a project's files)."""
    if op.get_bind().dialect.name == "sqlite":
        op.execute(f"ALTER TABLE {table} DROP COLUMN {column}")          # SQLite 3.35+
    else:
        op.drop_column(table, column)
