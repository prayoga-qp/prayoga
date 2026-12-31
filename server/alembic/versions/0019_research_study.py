# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The research study as a per-class switch (decided 14 Dec 2026): studies (title, the approved consent wording),
study_documents (the ethics approval and its renewals with committee, approval number, validity, PI and institution;
the participant information sheet), and on classes the study they belong to, their arm, the switch and the teacher's
request.

Only adds; nothing is switched on. The downgrade drops the tables and columns (SQLite in place).

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-14
"""
from alembic import op
import sqlalchemy as sa


revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None

def _class_columns():
    return (
    sa.Column('study_id', sa.String(length=32), nullable=True),          # no foreign key: SQLite drops it in place
    sa.Column('study_arm', sa.String(length=64), nullable=False, server_default=''),
    sa.Column('study_on', sa.Boolean(), nullable=False, server_default=sa.false()),
    sa.Column('study_requested_at', sa.DateTime(), nullable=True),
    sa.Column('study_requested_by', sa.Integer(), nullable=True),
    )


def upgrade() -> None:
    op.create_table(
        'studies',
        sa.Column('id', sa.String(length=32), primary_key=True),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('consent_text', sa.Text(), nullable=False, server_default=''),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False))
    op.create_table(
        'study_documents',
        sa.Column('id', sa.String(length=32), primary_key=True),
        sa.Column('study_id', sa.String(length=32), sa.ForeignKey('studies.id', ondelete='CASCADE'), nullable=False,
                  index=True),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('key', sa.String(length=512), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('committee', sa.String(length=255), nullable=False, server_default=''),
        sa.Column('approval_number', sa.String(length=100), nullable=False, server_default=''),
        sa.Column('valid_from', sa.Date(), nullable=True),
        sa.Column('valid_until', sa.Date(), nullable=True),
        sa.Column('pi', sa.String(length=200), nullable=False, server_default=''),
        sa.Column('institution', sa.String(length=255), nullable=False, server_default=''),
        sa.Column('uploaded_by', sa.Integer(), nullable=True),
        sa.Column('uploaded_at', sa.DateTime(), nullable=False))
    for c in _class_columns():
        op.add_column('classes', c)


def downgrade() -> None:
    for c in reversed(_class_columns()):
        if op.get_bind().dialect.name == "sqlite":
            op.execute(f"ALTER TABLE classes DROP COLUMN {c.name}")          # in place: see 0011
        else:
            op.drop_column('classes', c.name)
    op.drop_table('study_documents')
    op.drop_table('studies')
