# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""example_access: who may open each illustrative project, and whether it runs with Advanced resources

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-01
"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('example_access',
    sa.Column('example_id', sa.String(length=80), nullable=False),
    sa.Column('all_users', sa.Boolean(), nullable=False, server_default=sa.true()),
    sa.Column('user_ids', sa.JSON(), nullable=False),
    sa.Column('advanced', sa.Boolean(), nullable=False, server_default=sa.false()),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.Column('updated_by', sa.Integer(), nullable=True),
    sa.PrimaryKeyConstraint('example_id')
    )


def downgrade() -> None:
    op.drop_table('example_access')
