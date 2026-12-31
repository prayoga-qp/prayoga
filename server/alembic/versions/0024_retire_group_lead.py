# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Retire the site role "group_lead" (Sundeep, 17 Dec 2026). It was a label for reports that gave no rights anywhere,
and it was easily taken for the group admins of 0022. The site role is now "user" or "admin" (Site admin).

Accounts with group_lead become plain users. One that is an active member of exactly one group also becomes that
group's admin (a full member). The changes are kept in the audit log as ``upgrade.group_lead_retired``: one entry per
group for those made group admins, and one without a group for the rest. upgrade_check lists them, and the downgrade
undoes them from there.

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-17
"""
import json

from alembic import op
import sqlalchemy as sa


revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None

ENTRY = "upgrade.group_lead_retired"


def upgrade() -> None:
    bind = op.get_bind()
    leads = [r[0] for r in bind.execute(sa.text("SELECT id FROM users WHERE role = 'group_lead' ORDER BY id")).fetchall()]
    by_group, rest = {}, {}
    for uid in leads:
        rows = bind.execute(sa.text("SELECT id, group_id, is_group_admin, student_only FROM group_members "
                                    "WHERE user_id = :u AND status = 'active'"), {"u": uid}).fetchall()
        bind.execute(sa.text("UPDATE users SET role = 'user' WHERE id = :u"), {"u": uid})
        if len(rows) == 1:
            mid, gid, was_admin, was_student = rows[0]
            bind.execute(sa.text("UPDATE group_members SET is_group_admin = :y, student_only = :n WHERE id = :i"),
                         {"y": True, "n": False, "i": mid})
            by_group.setdefault(gid, {})[str(uid)] = {"made_group_admin": not was_admin,
                                                      "was_student_only": bool(was_student)}
        else:
            rest[str(uid)] = {"made_group_admin": False, "groups": len(rows)}
    for gid, users in sorted(by_group.items()):
        bind.execute(sa.text("INSERT INTO audit_log (at, actor_id, action, target, detail, group_id) VALUES "
                             "(CURRENT_TIMESTAMP, NULL, :a, 'users', :d, :g)"),
                     {"a": ENTRY, "d": json.dumps({"users": users}), "g": gid})
    if rest:
        bind.execute(sa.text("INSERT INTO audit_log (at, actor_id, action, target, detail, group_id) VALUES "
                             "(CURRENT_TIMESTAMP, NULL, :a, 'users', :d, NULL)"),
                     {"a": ENTRY, "d": json.dumps({"users": rest})})


def downgrade() -> None:
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT detail, group_id FROM audit_log WHERE action = :a"), {"a": ENTRY}).fetchall()
    for detail, gid in rows:
        d = detail if isinstance(detail, dict) else json.loads(detail)
        for uid, v in (d.get("users") or {}).items():
            bind.execute(sa.text("UPDATE users SET role = 'group_lead' WHERE id = :u AND role = 'user'"), {"u": int(uid)})
            if gid and v.get("made_group_admin"):
                bind.execute(sa.text("UPDATE group_members SET is_group_admin = :n, student_only = :s "
                                     "WHERE user_id = :u AND group_id = :g"),
                             {"n": False, "s": bool(v.get("was_student_only")), "u": int(uid), "g": gid})
    bind.execute(sa.text("DELETE FROM audit_log WHERE action = :a"), {"a": ENTRY})
