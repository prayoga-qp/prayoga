# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Student-only members after the groups upgrade (G3; Sundeep, 16 Dec 2026). 0022 made every user a full member of
"IIT Bombay". Per the decision of 16 Dec (answer 2), a student who joined through a class has no other rights in the
group, so the members 0022 added become student-only when they hold no role and either:
- signed up with the student tick box (``users.student_signup``); or
- are students in a class and own no project outside a class (``projects.assignment_id`` empty).

"No role" means: not a site admin, no group role (admin, Teacher, Study coordinator), not the teacher or a TA of any
class, and not a coordinator of a class or a study. Who was changed, and why, is kept in an audit entry per group
(``upgrade.student_only``), which upgrade_check lists; the downgrade makes them full members again from it.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-16
"""
import json

from alembic import op
import sqlalchemy as sa


revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None

ENTRY = "upgrade.student_only"


def upgrade() -> None:
    bind = op.get_bind()
    rows = bind.execute(sa.text(
        "SELECT m.id, m.user_id, m.group_id, u.role, u.student_signup, m.is_group_admin, m.is_teacher, "
        "m.is_study_coordinator FROM group_members m JOIN users u ON u.id = m.user_id "
        "WHERE m.joined_by = 'upgrade' AND m.status = 'active' AND m.student_only = :n"), {"n": False}).fetchall()

    def ids(sql):
        return {r[0] for r in bind.execute(sa.text(sql)).fetchall()}
    staff = ids("SELECT user_id FROM class_members WHERE role IN ('teacher', 'ta')") | \
        ids("SELECT owner_id FROM classes") | ids("SELECT user_id FROM class_coordinators") | \
        ids("SELECT user_id FROM study_coordinators")
    students = ids("SELECT user_id FROM class_members WHERE role = 'student' AND status = 'active'")
    own_work = ids("SELECT owner_id FROM projects WHERE assignment_id IS NULL")
    changed = {}
    for mid, uid, gid, role, signup, gadmin, teacher, coord in rows:
        if role == "admin" or gadmin or teacher or coord or uid in staff:
            continue
        if signup:
            why = "signed up as a student"
        elif uid in students and uid not in own_work:
            why = "a student in a class, with no projects outside classes"
        else:
            continue
        bind.execute(sa.text("UPDATE group_members SET student_only = :y WHERE id = :i"), {"y": True, "i": mid})
        changed[str(uid)] = {"group_id": gid, "why": why}
    for gid in sorted({v["group_id"] for v in changed.values()}):        # one entry per group (its admins see it)
        users = {u: v for u, v in changed.items() if v["group_id"] == gid}
        bind.execute(sa.text("INSERT INTO audit_log (at, actor_id, action, target, detail, group_id) VALUES "
                             "(CURRENT_TIMESTAMP, NULL, :a, 'group_members', :d, :g)"),
                     {"a": ENTRY, "d": json.dumps({"users": users}), "g": gid})


def downgrade() -> None:
    bind = op.get_bind()
    for (detail,) in bind.execute(sa.text("SELECT detail FROM audit_log WHERE action = :a"), {"a": ENTRY}).fetchall():
        d = detail if isinstance(detail, dict) else json.loads(detail)
        for uid, v in (d.get("users") or {}).items():
            bind.execute(sa.text("UPDATE group_members SET student_only = :n WHERE user_id = :u AND group_id = :g"),
                         {"n": False, "u": int(uid), "g": v["group_id"]})
    bind.execute(sa.text("DELETE FROM audit_log WHERE action = :a"), {"a": ENTRY})
