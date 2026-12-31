# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Course packages (G9b, decided 15-16 Dec 2026; docs/guide/PACKAGES.md):

- ``course_packages``: the libraries. ``scope`` "site", "group:<id>" or "user:<id>" (with ``group_id`` /
  ``owner_id`` for the queries); the package's key, version, title, author, licence, description and manifest; the
  stored file (``file_key``, ``size``, ``sha256``); who uploaded it and when. One per scope, key and version.
- ``assignments.package_id``, ``package_key``, ``package_item`` (the assignment's key in the package) and ``package_version``: where a
  draft made by "Use in my class" came from (a later version changes nothing; the class shows "vN available").
- ``assignment_questions.marking_guide``: the expected answer and how to mark it, for the teacher and TAs only.

Only adds; the downgrade drops them (SQLite in place).

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-18
"""
from alembic import op
import sqlalchemy as sa


revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None

ASSIGNMENT_COLUMNS = ('package_id', 'package_key', 'package_item', 'package_version')


def upgrade() -> None:
    op.create_table(
        'course_packages',
        sa.Column('id', sa.String(length=32), primary_key=True),
        sa.Column('scope', sa.String(length=64), nullable=False),
        sa.Column('library', sa.String(length=10), nullable=False),
        sa.Column('group_id', sa.String(length=32), nullable=True, index=True),
        sa.Column('owner_id', sa.Integer(), nullable=True, index=True),
        sa.Column('key', sa.String(length=64), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('author', sa.String(length=200), nullable=False, server_default=''),
        sa.Column('licence', sa.String(length=200), nullable=False, server_default=''),
        sa.Column('description', sa.Text(), nullable=False, server_default=''),
        sa.Column('manifest', sa.JSON(), nullable=False),
        sa.Column('file_key', sa.String(length=512), nullable=False),
        sa.Column('size', sa.BigInteger(), nullable=False, server_default='0'),
        sa.Column('sha256', sa.String(length=64), nullable=False, server_default=''),
        sa.Column('uploaded_by', sa.Integer(), nullable=True),
        sa.Column('uploaded_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('scope', 'key', 'version', name='uq_course_package'))
    op.create_index('ix_course_packages_key', 'course_packages', ['key'])
    op.add_column('assignments', sa.Column('package_id', sa.String(length=32), nullable=True))
    op.add_column('assignments', sa.Column('package_key', sa.String(length=64), nullable=True))
    op.add_column('assignments', sa.Column('package_item', sa.String(length=64), nullable=True))
    op.add_column('assignments', sa.Column('package_version', sa.Integer(), nullable=True))
    op.add_column('assignment_questions', sa.Column('marking_guide', sa.Text(), nullable=False, server_default=''))


def downgrade() -> None:
    sqlite = op.get_bind().dialect.name == "sqlite"
    for table, column in [('assignment_questions', 'marking_guide')] + [('assignments', c) for c in ASSIGNMENT_COLUMNS]:
        if sqlite:
            op.execute(f"ALTER TABLE {table} DROP COLUMN {column}")         # in place: see 0011
        else:
            op.drop_column(table, column)
    op.drop_index('ix_course_packages_key', table_name='course_packages')
    op.drop_table('course_packages')
