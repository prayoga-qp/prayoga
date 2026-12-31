# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Plans per group (G8, decided 15-16 Dec 2026): ``groups.plan_limits`` (the group admins' values of the Base and
Advanced plans for the group's members: {plan key: {limit key: value}}) and ``groups.plan_ceiling`` (set by a site
admin: the most a group may give per member, {"limits": {key: value}}; the group's pool, {"pool": {"cpu_hours_month",
"storage_mb", "jobs_per_day"}}; and whether its admins may give a class Advanced resources, {"advanced_classes":
bool}). Both start empty: nothing changes until they are set.

Only adds; the downgrade drops the columns (SQLite in place).

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-18
"""
from alembic import op
import sqlalchemy as sa


revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('groups', sa.Column('plan_limits', sa.JSON(), nullable=False, server_default='{}'))
    op.add_column('groups', sa.Column('plan_ceiling', sa.JSON(), nullable=False, server_default='{}'))


def downgrade() -> None:
    for column in ('plan_ceiling', 'plan_limits'):
        if op.get_bind().dialect.name == "sqlite":
            op.execute(f"ALTER TABLE groups DROP COLUMN {column}")          # in place: see 0011
        else:
            op.drop_column('groups', column)
