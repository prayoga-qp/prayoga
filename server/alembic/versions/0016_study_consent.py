# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The education study (classes A7d): users.is_study_coordinator; class_coordinators; study_consents (a student's
choice per class, with their pseudonym); classes.consent_text and classes.consent_released_at.

Only adds; the downgrade drops the tables and columns (SQLite in place).

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-13
"""
from alembic import op
import sqlalchemy as sa


revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('is_study_coordinator', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('classes', sa.Column('consent_text', sa.Text(), nullable=False, server_default=''))
    op.add_column('classes', sa.Column('consent_released_at', sa.DateTime(), nullable=True))
    op.create_table(
        'class_coordinators',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('class_id', sa.String(length=32), sa.ForeignKey('classes.id', ondelete='CASCADE'), nullable=False,
                  index=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('added_by', sa.Integer(), nullable=True),
        sa.Column('added_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('class_id', 'user_id', name='uq_class_coordinator'))
    op.create_table(
        'study_consents',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('class_id', sa.String(length=32), sa.ForeignKey('classes.id', ondelete='CASCADE'), nullable=False,
                  index=True),
        sa.Column('student_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False,
                  index=True),
        sa.Column('consented', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('pseudonym', sa.String(length=16), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('class_id', 'student_id', name='uq_study_consent'),
        sa.UniqueConstraint('class_id', 'pseudonym', name='uq_study_pseudonym'))


def downgrade() -> None:
    op.drop_table('study_consents')
    op.drop_table('class_coordinators')
    for table, column in (('classes', 'consent_released_at'), ('classes', 'consent_text'),
                          ('users', 'is_study_coordinator')):
        if op.get_bind().dialect.name == "sqlite":
            op.execute(f"ALTER TABLE {table} DROP COLUMN {column}")          # in place: see 0011
        else:
            op.drop_column(table, column)
