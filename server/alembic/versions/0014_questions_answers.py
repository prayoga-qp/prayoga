# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Questions, answers and Freeze & Attach (classes A7): assignment_questions, answers, answer_revisions,
frozen_attachments; submissions.answers and submissions.runs (kept with the snapshot).

Only adds; the downgrade drops the tables and the two columns (SQLite in place).

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-13
"""
from alembic import op
import sqlalchemy as sa


revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'assignment_questions',
        sa.Column('id', sa.String(length=32), primary_key=True),
        sa.Column('assignment_id', sa.String(length=32), sa.ForeignKey('assignments.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('position', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('text', sa.Text(), nullable=False, server_default=''),
        sa.Column('kinds', sa.JSON(), nullable=False),
        sa.Column('marks', sa.Float(), nullable=True),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False))
    op.create_table(
        'answers',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('assignment_id', sa.String(length=32), sa.ForeignKey('assignments.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('question_id', sa.String(length=32), sa.ForeignKey('assignment_questions.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('student_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False,
                  index=True),
        sa.Column('text', sa.Text(), nullable=False, server_default=''),
        sa.Column('question_version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('question_id', 'student_id', name='uq_answer_question_student'))
    op.create_table(
        'answer_revisions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('answer_id', sa.Integer(), sa.ForeignKey('answers.id', ondelete='CASCADE'), nullable=False,
                  index=True),
        sa.Column('text', sa.Text(), nullable=False, server_default=''),
        sa.Column('saved_at', sa.DateTime(), nullable=False))
    op.create_table(
        'frozen_attachments',
        sa.Column('id', sa.String(length=32), primary_key=True),
        sa.Column('assignment_id', sa.String(length=32), sa.ForeignKey('assignments.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('question_id', sa.String(length=32), nullable=True, index=True),
        sa.Column('student_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False,
                  index=True),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('label', sa.String(length=255), nullable=False, server_default=''),
        sa.Column('name', sa.String(length=255), nullable=False, server_default=''),
        sa.Column('key', sa.String(length=512), nullable=True),
        sa.Column('content_type', sa.String(length=120), nullable=False, server_default=''),
        sa.Column('size', sa.BigInteger(), nullable=False, server_default='0'),
        sa.Column('sha256', sa.String(length=64), nullable=False, server_default=''),
        sa.Column('value', sa.String(length=120), nullable=True),
        sa.Column('provenance', sa.JSON(), nullable=False),
        sa.Column('frozen_at', sa.DateTime(), nullable=False),
        sa.Column('detached_at', sa.DateTime(), nullable=True))
    op.add_column('submissions', sa.Column('answers', sa.JSON(), nullable=True))
    op.add_column('submissions', sa.Column('runs', sa.JSON(), nullable=True))


def downgrade() -> None:
    for column in ('runs', 'answers'):
        if op.get_bind().dialect.name == "sqlite":
            op.execute(f"ALTER TABLE submissions DROP COLUMN {column}")       # in place: see 0011
        else:
            op.drop_column('submissions', column)
    for table in ('frozen_attachments', 'answer_revisions', 'answers', 'assignment_questions'):
        op.drop_table(table)
