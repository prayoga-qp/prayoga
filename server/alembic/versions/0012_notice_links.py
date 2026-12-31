# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""notifications.link and notifications.ref: where a notice leads (an app path) and what it is about (an invitation's
project id, for Accept / Decline in the notice).

Only adds; the downgrade drops the two columns in place (SQLite too).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-13
"""
from alembic import op
import sqlalchemy as sa


revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('notifications', sa.Column('link', sa.String(length=255), nullable=True))
    op.add_column('notifications', sa.Column('ref', sa.String(length=64), nullable=True))


def downgrade() -> None:
    for column in ('ref', 'link'):
        if op.get_bind().dialect.name == "sqlite":
            op.execute(f"ALTER TABLE notifications DROP COLUMN {column}")      # in place: see 0011
        else:
            op.drop_column('notifications', column)
