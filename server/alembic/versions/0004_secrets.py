# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""secrets: encrypted keys the server uses on someone's behalf (Materials Project API keys)

The site's key (set by an admin) has no project; a user's own key belongs to one DFT project.

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-04
"""
from alembic import op
import sqlalchemy as sa


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('secrets',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('project_id', sa.String(length=32), nullable=True),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('value', sa.Text(), nullable=False),
    sa.Column('hint', sa.String(length=16), nullable=False, server_default=''),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.Column('updated_by', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_secrets_project_id'), 'secrets', ['project_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_secrets_project_id'), table_name='secrets')
    op.drop_table('secrets')
