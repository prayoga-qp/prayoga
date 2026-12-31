# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Marking guides to students (decided 19 Dec 2026): ``assignments.guides_to_students`` - "never" (the default), "released"
(after the assignment's marks are released) or "always": whether a student sees the marking guides under the questions
on their own submission page (and its print). Set by the teacher; logged.

Only adds; the downgrade drops the column (SQLite in place).

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-19
"""
from alembic import op
import sqlalchemy as sa


revision = '0027'
down_revision = '0026'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('assignments', sa.Column('guides_to_students', sa.String(length=10), nullable=False,
                                           server_default='never'))


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        op.execute("ALTER TABLE assignments DROP COLUMN guides_to_students")      # in place: see 0011
    else:
        op.drop_column('assignments', 'guides_to_students')
