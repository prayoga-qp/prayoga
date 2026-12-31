# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""project_members (owner / editor / viewer) with an owner row for every project; projects.settings_version

Collaboration C1: access.py decides from the members. projects.owner_id stays (the owner), so a downgrade drops the
table and loses nothing.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-11
"""
from alembic import op
import sqlalchemy as sa


revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'project_members',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('project_id', sa.String(length=32), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('role', sa.String(length=20), nullable=False),
        sa.Column('added_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('project_id', 'user_id', name='uq_project_member'),
    )
    op.create_index('ix_project_members_project_id', 'project_members', ['project_id'])
    op.create_index('ix_project_members_user_id', 'project_members', ['user_id'])
    op.execute("INSERT INTO project_members (project_id, user_id, role, added_by, created_at) "
               "SELECT id, owner_id, 'owner', owner_id, COALESCE(created_at, CURRENT_TIMESTAMP) FROM projects")
    op.add_column('projects', sa.Column('settings_version', sa.Integer(), nullable=False, server_default='1'))


def downgrade() -> None:
    _drop_column('projects', 'settings_version')
    op.drop_index('ix_project_members_user_id', table_name='project_members')
    op.drop_index('ix_project_members_project_id', table_name='project_members')
    op.drop_table('project_members')


def _drop_column(table: str, column: str) -> None:
    """Drop a column in place. On SQLite not with batch_alter_table: that copies the table, and with foreign keys on
    the copy's DROP TABLE would cascade to the rows that refer to it (a project's files)."""
    if op.get_bind().dialect.name == "sqlite":
        op.execute(f"ALTER TABLE {table} DROP COLUMN {column}")          # SQLite 3.35+
    else:
        op.drop_column(table, column)
