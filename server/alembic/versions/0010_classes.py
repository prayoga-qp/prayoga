# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Classes and assignments (classes A1): classes, class_members, assignments, assignment_copies, submissions,
example_grants; users.is_teacher; projects.assignment_id, projects.frozen_at and projects.example_id.

Only adds: nobody's access changes on the upgrade. projects.example_id is filled for the projects there are - the
illustrative project each copy came from, from the settings' record (example, continued_from, <product>.from_example)
and, for a project without one, from the audit log ("example.opened" names the project); the upgrade check reports
the copies found. The downgrade drops the tables and the columns in place (SQLite too): classes, their members,
assignments, submissions and grants go; the students' copies and the submitted snapshots stay, as ordinary projects of
their students, and the snapshots are no longer read-only.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-12
"""
import json

from alembic import op
import sqlalchemy as sa


revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def _example_of(settings):
    """As prayoga_server.models.example_of (kept here so the migration does not change with the code)."""
    if isinstance(settings, str):
        try:
            settings = json.loads(settings)
        except ValueError:
            return None
    if not isinstance(settings, dict):
        return None
    for key in ("example", "continued_from"):
        v = settings.get(key)
        if isinstance(v, str) and v:
            return v[:80]
    for v in settings.values():
        if isinstance(v, dict) and isinstance(v.get("from_example"), dict):
            ex = v["from_example"].get("id")
            if isinstance(ex, str) and ex:
                return ex[:80]
    return None


def upgrade() -> None:
    op.create_table(
        'classes',
        sa.Column('id', sa.String(length=32), primary_key=True),
        sa.Column('owner_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('term', sa.String(length=80), nullable=False, server_default=''),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='draft'),
        sa.Column('join_code', sa.String(length=16), nullable=True),
        sa.Column('advanced', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('join_code', name='uq_class_join_code'),
    )
    op.create_index('ix_classes_owner_id', 'classes', ['owner_id'])
    op.create_table(
        'class_members',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('class_id', sa.String(length=32), sa.ForeignKey('classes.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('role', sa.String(length=20), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='active'),
        sa.Column('message', sa.Text(), nullable=False, server_default=''),
        sa.Column('requested_at', sa.DateTime(), nullable=False),
        sa.Column('decided_by', sa.Integer(), nullable=True),
        sa.Column('decided_at', sa.DateTime(), nullable=True),
        sa.Column('removed_by', sa.Integer(), nullable=True),
        sa.Column('removed_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('class_id', 'user_id', name='uq_class_member'),
    )
    op.create_index('ix_class_members_class_id', 'class_members', ['class_id'])
    op.create_index('ix_class_members_user_id', 'class_members', ['user_id'])
    op.create_table(
        'assignments',
        sa.Column('id', sa.String(length=32), primary_key=True),
        sa.Column('class_id', sa.String(length=32), sa.ForeignKey('classes.id', ondelete='CASCADE'), nullable=False),
        sa.Column('template_project_id', sa.String(length=32), nullable=True),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('description', sa.Text(), nullable=False, server_default=''),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='draft'),
        sa.Column('due_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_assignments_class_id', 'assignments', ['class_id'])
    op.create_index('ix_assignments_template_project_id', 'assignments', ['template_project_id'])
    op.create_table(
        'assignment_copies',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('assignment_id', sa.String(length=32), sa.ForeignKey('assignments.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('student_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(length=32), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('assignment_id', 'student_id', name='uq_assignment_copy'),
    )
    op.create_index('ix_assignment_copies_assignment_id', 'assignment_copies', ['assignment_id'])
    op.create_index('ix_assignment_copies_student_id', 'assignment_copies', ['student_id'])
    op.create_index('ix_assignment_copies_project_id', 'assignment_copies', ['project_id'])
    op.create_table(
        'submissions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('assignment_id', sa.String(length=32), sa.ForeignKey('assignments.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('student_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(length=32), nullable=True),
        sa.Column('from_project_id', sa.String(length=32), nullable=True),
        sa.Column('submitted_at', sa.DateTime(), nullable=False),
        sa.Column('late', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('note', sa.Text(), nullable=False, server_default=''),
    )
    op.create_index('ix_submissions_assignment_id', 'submissions', ['assignment_id'])
    op.create_index('ix_submissions_student_id', 'submissions', ['student_id'])
    op.create_index('ix_submissions_project_id', 'submissions', ['project_id'])
    op.create_index('ix_submissions_submitted_at', 'submissions', ['submitted_at'])
    op.create_table(
        'example_grants',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('example_id', sa.String(length=80), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False, server_default=''),
        sa.Column('class_id', sa.String(length=32), nullable=True),
        sa.Column('class_title', sa.String(length=200), nullable=False, server_default=''),
        sa.Column('granted_by', sa.Integer(), nullable=True),
        sa.Column('granted_at', sa.DateTime(), nullable=False),
        sa.Column('withdrawn_by', sa.Integer(), nullable=True),
        sa.Column('withdrawn_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_example_grants_user_id', 'example_grants', ['user_id'])
    op.create_index('ix_example_grants_example_id', 'example_grants', ['example_id'])
    op.create_index('ix_example_grants_class_id', 'example_grants', ['class_id'])
    op.add_column('users', sa.Column('is_teacher', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('projects', sa.Column('assignment_id', sa.String(length=32), nullable=True))
    op.add_column('projects', sa.Column('frozen_at', sa.DateTime(), nullable=True))
    op.add_column('projects', sa.Column('example_id', sa.String(length=80), nullable=True))
    op.create_index('ix_projects_assignment_id', 'projects', ['assignment_id'])
    op.create_index('ix_projects_example_id', 'projects', ['example_id'])
    _fill_example_ids()


def _fill_example_ids() -> None:
    """projects.example_id from the settings, then from the audit log for the projects still without one."""
    bind = op.get_bind()
    found = {}
    for pid, settings in bind.execute(sa.text("SELECT id, settings FROM projects")).fetchall():
        ex = _example_of(settings)
        if ex:
            found[pid] = ex
    rows = bind.execute(sa.text("SELECT target, detail FROM audit_log WHERE action = 'example.opened' "
                                "ORDER BY id")).fetchall()
    existing = {pid for (pid,) in bind.execute(sa.text("SELECT id FROM projects")).fetchall()}
    for target, detail in rows:
        if isinstance(detail, str):
            try:
                detail = json.loads(detail)
            except ValueError:
                detail = {}
        ex = (detail or {}).get("example") if isinstance(detail, dict) else None
        if target in existing and target not in found and isinstance(ex, str) and ex:
            found[target] = ex[:80]
    for pid, ex in found.items():
        bind.execute(sa.text("UPDATE projects SET example_id = :ex WHERE id = :pid"), {"ex": ex, "pid": pid})


def downgrade() -> None:
    op.drop_index('ix_projects_example_id', table_name='projects')
    op.drop_index('ix_projects_assignment_id', table_name='projects')
    _drop_column('projects', 'example_id')
    _drop_column('projects', 'frozen_at')
    _drop_column('projects', 'assignment_id')
    _drop_column('users', 'is_teacher')
    op.drop_table('example_grants')
    op.drop_table('submissions')
    op.drop_table('assignment_copies')
    op.drop_table('assignments')
    op.drop_table('class_members')
    op.drop_table('classes')


def _drop_column(table: str, column: str) -> None:
    """Drop a column in place. On SQLite not with batch_alter_table: that copies the table, and with foreign keys on
    the copy's DROP TABLE would cascade to the rows that refer to it (a project's files)."""
    if op.get_bind().dialect.name == "sqlite":
        op.execute(f"ALTER TABLE {table} DROP COLUMN {column}")          # SQLite 3.35+
    else:
        op.drop_column(table, column)
