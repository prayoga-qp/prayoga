# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""users.examples_closed and users.student_signup (illustrative projects closed for an account: the registration tick
box "I'm joining PRAYOGA as a student in a course", or an admin); submissions.due_at (the due date when submitted).

Only adds. Existing submissions get their assignment's current due date (the best record there is; the history of
changes starts with this version). The downgrade drops the three columns in place (SQLite too).

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-13
"""
from alembic import op
import sqlalchemy as sa


revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('examples_closed', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('users', sa.Column('student_signup', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('submissions', sa.Column('due_at', sa.DateTime(), nullable=True))
    op.execute("UPDATE submissions SET due_at = (SELECT a.due_at FROM assignments a WHERE a.id = submissions.assignment_id)")


def downgrade() -> None:
    _drop_column('submissions', 'due_at')
    _drop_column('users', 'student_signup')
    _drop_column('users', 'examples_closed')


def _drop_column(table: str, column: str) -> None:
    """Drop a column in place. On SQLite not with batch_alter_table: that copies the table, and with foreign keys on
    the copy's DROP TABLE would cascade to the rows that refer to it."""
    if op.get_bind().dialect.name == "sqlite":
        op.execute(f"ALTER TABLE {table} DROP COLUMN {column}")          # SQLite 3.35+
    else:
        op.drop_column(table, column)
