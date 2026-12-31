# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The research study, after the stack test of 0019 (14 Dec 2026): study_coordinators (coordinators of a whole study,
added by an admin from the study); studies.paused_at / paused_by (an admin or coordinator pauses a study by hand);
study_documents.withdrawn_at / withdrawn_by / withdrawn_reason (a wrong document withdrawn or replaced: kept for the
record, no longer shown to students or counted). Data: a class whose students chose under the per-class consent of
0016-0018 (before studies existed) gets a study of its own, "<class> study (from before 0019)", with the class's
wording, off - so that the class's study is named and listed; nothing is switched on.

Only adds; the downgrade drops the table and the columns and those made-up studies (SQLite in place).

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-14
"""
import uuid

from alembic import op
import sqlalchemy as sa


revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None

LEGACY = " study (from before 0019)"


def upgrade() -> None:
    op.create_table(
        'study_coordinators',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('study_id', sa.String(length=32), sa.ForeignKey('studies.id', ondelete='CASCADE'), nullable=False,
                  index=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('added_by', sa.Integer(), nullable=True),
        sa.Column('added_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('study_id', 'user_id', name='uq_study_coordinator'))
    op.add_column('studies', sa.Column('paused_at', sa.DateTime(), nullable=True))
    op.add_column('studies', sa.Column('paused_by', sa.Integer(), nullable=True))
    op.add_column('study_documents', sa.Column('withdrawn_at', sa.DateTime(), nullable=True))
    op.add_column('study_documents', sa.Column('withdrawn_by', sa.Integer(), nullable=True))
    op.add_column('study_documents', sa.Column('withdrawn_reason', sa.String(length=500), nullable=False,
                                               server_default=''))
    bind = op.get_bind()
    rows = bind.execute(sa.text(
        "SELECT c.id, c.title, c.consent_text FROM classes c WHERE c.study_id IS NULL AND EXISTS "
        "(SELECT 1 FROM study_consents s WHERE s.class_id = c.id)")).fetchall()
    for class_id, title, text in rows:
        sid = uuid.uuid4().hex
        bind.execute(sa.text("INSERT INTO studies (id, title, consent_text, created_by, created_at, updated_at) VALUES "
                             "(:i, :t, :x, NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"),
                     {"i": sid, "t": (title + LEGACY)[:200], "x": text or ""})
        bind.execute(sa.text("UPDATE classes SET study_id = :i, study_on = :off WHERE id = :c"),
                     {"i": sid, "c": class_id, "off": False})


def downgrade() -> None:
    bind = op.get_bind()
    ids = [r[0] for r in bind.execute(sa.text(
        "SELECT id FROM studies WHERE created_by IS NULL AND title LIKE :t"), {"t": "%" + LEGACY}).fetchall()]
    for sid in ids:
        bind.execute(sa.text("UPDATE classes SET study_id = NULL WHERE study_id = :i"), {"i": sid})
        bind.execute(sa.text("DELETE FROM study_documents WHERE study_id = :i"), {"i": sid})
        bind.execute(sa.text("DELETE FROM studies WHERE id = :i"), {"i": sid})
    for table, column in (('study_documents', 'withdrawn_reason'), ('study_documents', 'withdrawn_by'),
                          ('study_documents', 'withdrawn_at'), ('studies', 'paused_by'), ('studies', 'paused_at')):
        if bind.dialect.name == "sqlite":
            op.execute(f"ALTER TABLE {table} DROP COLUMN {column}")          # in place: see 0011
        else:
            op.drop_column(table, column)
    op.drop_table('study_coordinators')
