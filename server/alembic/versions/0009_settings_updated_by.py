# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""projects.settings_updated_by: who saved the set-up last (the 409 of a stale save names them; collaboration C3)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-12
"""
from alembic import op
import sqlalchemy as sa


revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('projects', sa.Column('settings_updated_by', sa.Integer(), nullable=True))


def downgrade() -> None:
    _drop_column('projects', 'settings_updated_by')


def _drop_column(table: str, column: str) -> None:
    """Drop a column in place. On SQLite not with batch_alter_table: that copies the table, and with foreign keys on
    the copy's DROP TABLE would cascade to the rows that refer to it (a project's files)."""
    if op.get_bind().dialect.name == "sqlite":
        op.execute(f"ALTER TABLE {table} DROP COLUMN {column}")          # SQLite 3.35+
    else:
        op.drop_column(table, column)
