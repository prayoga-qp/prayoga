# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""users.email_notices: class notices (a new assignment, due-date reminders and changes) also by e-mail, when the
server sends mail (on unless the user turns it off in My plan & usage).

Only adds; the downgrade drops the column in place (SQLite too).

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-13
"""
from alembic import op
import sqlalchemy as sa


revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('email_notices', sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        op.execute("ALTER TABLE users DROP COLUMN email_notices")            # in place: see 0011
    else:
        op.drop_column('users', 'email_notices')
