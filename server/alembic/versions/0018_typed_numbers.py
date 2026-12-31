# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Typed numbers and "must be frozen" (classes, the A7 stack-test findings): assignment_questions.require_frozen;
answers.value and answers.unit (a number answer's value and unit, next to the explanation in answers.text).

Only adds; the downgrade drops the columns in place (SQLite too).

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-13
"""
from alembic import op
import sqlalchemy as sa


revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('assignment_questions', sa.Column('require_frozen', sa.Boolean(), nullable=False,
                                                    server_default=sa.false()))
    op.add_column('answers', sa.Column('value', sa.String(length=60), nullable=False, server_default=''))
    op.add_column('answers', sa.Column('unit', sa.String(length=40), nullable=False, server_default=''))


def downgrade() -> None:
    for table, column in (('answers', 'unit'), ('answers', 'value'), ('assignment_questions', 'require_frozen')):
        if op.get_bind().dialect.name == "sqlite":
            op.execute(f"ALTER TABLE {table} DROP COLUMN {column}")          # in place: see 0011
        else:
            op.drop_column(table, column)
