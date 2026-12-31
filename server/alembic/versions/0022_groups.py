# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Groups (G2, decided 15-16 Dec 2026): an institute, lab or department with its group admins.

- ``groups``: name, kind (institute / lab / department), e-mail domains (automatic joining, still approved),
  approval_required, the default plan, and on an edu site the illustrative projects the group may use.
- ``group_members``: a user in a group: status (pending / active), student_only (a student who joined through a class:
  no other rights in the group), is_group_admin, and the per-group roles is_teacher and is_study_coordinator, with who
  approved them and when.
- ``classes.group_id``, ``studies.group_id``, ``access_requests.group_id``, ``audit_log.group_id`` (indexed).

Data: when the site has users, the group "IIT Bombay" (an institute) holds every user as an active member, the site
admins as its group admins, and each user's Teacher and Study coordinator flags; every class, study, access request and
old audit entry belongs to it. ``users.is_teacher`` and ``users.is_study_coordinator`` stay (G3 stops using them).

``users.group`` (a free-text field that was never used) is dropped; its non-empty values are kept in one audit entry,
``upgrade.users_group_dropped`` (upgrade_check lists them too), and the downgrade puts them back from there.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-16
"""
import json
import uuid

from alembic import op
import sqlalchemy as sa


revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None

FIRST_GROUP = "IIT Bombay"
DROPPED = "upgrade.users_group_dropped"
TAGGED = ("classes", "studies", "access_requests", "audit_log")


def upgrade() -> None:
    op.create_table(
        'groups',
        sa.Column('id', sa.String(length=32), primary_key=True),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False, server_default='institute'),
        sa.Column('email_domains', sa.JSON(), nullable=False),
        sa.Column('approval_required', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('default_plan', sa.String(length=40), nullable=True),
        sa.Column('allowed_examples', sa.JSON(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('name', name='uq_group_name'))
    op.create_table(
        'group_members',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('group_id', sa.String(length=32), sa.ForeignKey('groups.id', ondelete='CASCADE'), nullable=False,
                  index=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='active'),
        sa.Column('student_only', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('is_group_admin', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('is_teacher', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('is_study_coordinator', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('joined_by', sa.String(length=20), nullable=False, server_default=''),
        sa.Column('approved_by', sa.Integer(), nullable=True),
        sa.Column('approved_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('group_id', 'user_id', name='uq_group_member'))
    for table in TAGGED:
        op.add_column(table, sa.Column('group_id', sa.String(length=32), nullable=True))
        op.create_index(f'ix_{table}_group_id', table, ['group_id'])

    bind = op.get_bind()
    users = bind.execute(sa.text("SELECT id, role, is_teacher, is_study_coordinator, \"group\" FROM users "
                                 "ORDER BY id")).fetchall()
    kept = {str(uid): g for uid, _r, _t, _c, g in users if (g or "").strip()}
    if kept:                                          # the dropped field's values, for the record and the way back
        bind.execute(sa.text("INSERT INTO audit_log (at, actor_id, action, target, detail) VALUES "
                             "(CURRENT_TIMESTAMP, NULL, :a, 'users', :d)"),
                     {"a": DROPPED, "d": json.dumps({"values": kept})})
    if users:
        gid = uuid.uuid4().hex
        bind.execute(sa.text("INSERT INTO groups (id, name, kind, email_domains, approval_required, default_plan, "
                             "allowed_examples, created_by, created_at, updated_at) VALUES (:i, :n, 'institute', "
                             "'[]', :y, NULL, '[]', NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"),
                     {"i": gid, "n": FIRST_GROUP, "y": True})
        for uid, role, teacher, coordinator, _g in users:
            bind.execute(sa.text(
                "INSERT INTO group_members (group_id, user_id, status, student_only, is_group_admin, is_teacher, "
                "is_study_coordinator, joined_by, approved_by, approved_at, created_at) VALUES (:g, :u, 'active', :f, "
                ":a, :t, :c, 'upgrade', NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"),
                {"g": gid, "u": uid, "f": False, "a": role == "admin", "t": bool(teacher), "c": bool(coordinator)})
        for table in TAGGED:
            bind.execute(sa.text(f"UPDATE {table} SET group_id = :g"), {"g": gid})
    if bind.dialect.name == "sqlite":
        op.execute('ALTER TABLE users DROP COLUMN "group"')                 # in place: see 0011
    else:
        op.drop_column('users', 'group')


def downgrade() -> None:
    bind = op.get_bind()
    op.add_column('users', sa.Column('group', sa.String(length=80), nullable=False, server_default=''))
    row = bind.execute(sa.text("SELECT detail FROM audit_log WHERE action = :a ORDER BY id DESC"),
                       {"a": DROPPED}).first()
    if row is not None:
        detail = row[0] if isinstance(row[0], dict) else json.loads(row[0])
        for uid, value in (detail.get("values") or {}).items():
            bind.execute(sa.text('UPDATE users SET "group" = :v WHERE id = :u'), {"v": value, "u": int(uid)})
    # the per-group roles back on the users (a role in any group)
    for flag in ("is_teacher", "is_study_coordinator"):
        bind.execute(sa.text(f"UPDATE users SET {flag} = :y WHERE id IN (SELECT user_id FROM group_members "
                             f"WHERE {flag} = :y)"), {"y": True})
    for table in reversed(TAGGED):
        op.drop_index(f'ix_{table}_group_id', table_name=table)
        if bind.dialect.name == "sqlite":
            op.execute(f"ALTER TABLE {table} DROP COLUMN group_id")
        else:
            op.drop_column(table, 'group_id')
    op.drop_table('group_members')
    op.drop_table('groups')
