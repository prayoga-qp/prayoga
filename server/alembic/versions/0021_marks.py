# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""In-app marking (decided 15 Dec 2026): marks (per submission and question - marks out of the question's maximum and
a comment; the row with question_id "" holds the overall comment - with who marked it and when); and on assignments
marks_released_at / marks_released_by (students see their marks only after the teacher or a TA releases them).

Only adds; the downgrade drops the table and the columns (SQLite in place).

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-15
"""
from alembic import op
import sqlalchemy as sa


revision = '0021'
down_revision = '0020'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'marks',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('submission_id', sa.Integer(), sa.ForeignKey('submissions.id', ondelete='CASCADE'), nullable=False,
                  index=True),
        sa.Column('question_id', sa.String(length=32), nullable=False, server_default=''),
        sa.Column('marks', sa.Float(), nullable=True),
        sa.Column('comment', sa.Text(), nullable=False, server_default=''),
        sa.Column('marked_by', sa.Integer(), nullable=True),
        sa.Column('marked_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('submission_id', 'question_id', name='uq_mark'))
    op.add_column('assignments', sa.Column('marks_released_at', sa.DateTime(), nullable=True))
    op.add_column('assignments', sa.Column('marks_released_by', sa.Integer(), nullable=True))


def downgrade() -> None:
    for column in ('marks_released_by', 'marks_released_at'):
        if op.get_bind().dialect.name == "sqlite":
            op.execute(f"ALTER TABLE assignments DROP COLUMN {column}")          # in place: see 0011
        else:
            op.drop_column('assignments', column)
    op.drop_table('marks')
