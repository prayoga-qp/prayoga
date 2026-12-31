# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""classes.closed_at: when a class was last closed (Admin -> Classes: "closed more than N months ago"). Closed classes
get the time of their last closing from the audit log (class.updated with status closed), else their updated_at.

Only adds; the downgrade drops the column in place (SQLite too).

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-13
"""
import json

from alembic import op
import sqlalchemy as sa


revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('classes', sa.Column('closed_at', sa.DateTime(), nullable=True))
    conn = op.get_bind()
    closed = {cid: upd for cid, upd in conn.execute(sa.text("SELECT id, updated_at FROM classes WHERE status = 'closed'"))}
    if not closed:
        return
    last = {}
    for target, at, detail in conn.execute(sa.text(
            "SELECT target, at, detail FROM audit_log WHERE action = 'class.updated' ORDER BY at")):
        d = detail if isinstance(detail, dict) else json.loads(detail or "{}")
        if target in closed and d.get("status") == "closed":
            last[target] = at
    for cid, upd in closed.items():
        conn.execute(sa.text("UPDATE classes SET closed_at = :t WHERE id = :i"), {"t": last.get(cid, upd), "i": cid})


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        op.execute("ALTER TABLE classes DROP COLUMN closed_at")              # in place: see 0011
    else:
        op.drop_column('classes', 'closed_at')
