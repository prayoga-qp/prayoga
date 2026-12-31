# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""class_members.roll_number: the student's roll number in the class (given when asking to join, editable by the
teacher and TAs; the marks sheet's first column).

Only adds; the downgrade drops the column in place (SQLite too).

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-13
"""
from alembic import op
import sqlalchemy as sa


revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('class_members', sa.Column('roll_number', sa.String(length=40), nullable=False, server_default=''))


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        op.execute("ALTER TABLE class_members DROP COLUMN roll_number")      # in place: see 0011
    else:
        op.drop_column('class_members', 'roll_number')
