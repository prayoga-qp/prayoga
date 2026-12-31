# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""jobs: heartbeat_at and worker - a running job whose worker stopped is closed within minutes

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-11
"""
from alembic import op
import sqlalchemy as sa


revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('jobs', sa.Column('heartbeat_at', sa.DateTime(), nullable=True))
    op.add_column('jobs', sa.Column('worker', sa.String(length=120), nullable=False, server_default=''))


def downgrade() -> None:
    op.drop_column('jobs', 'worker')
    op.drop_column('jobs', 'heartbeat_at')
