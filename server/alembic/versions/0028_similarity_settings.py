# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Similar answers (1.0.1, 30 Dec 2026): the class settings of the check (NULL: the default in
prayoga_server.similarity) - ``classes.similarity_threshold`` (T, the Jaccard score from which a pair of answers is
flagged for the teacher and TAs to review; 0.3) and ``similarity_containment`` (T_c, the containment - "of the
shorter" - from which it is; 0.7). Set by the teacher; logged. (The share of answers from which a phrase is common
phrasing is a server setting, PRAYOGA_SIMILARITY_COMMON_SHARE.)

Only adds; the downgrade drops the column (SQLite in place).

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-30
"""
from alembic import op
import sqlalchemy as sa


revision = '0028'
down_revision = '0027'
branch_labels = None
depends_on = None


COLUMNS = ('similarity_threshold', 'similarity_containment')


def upgrade() -> None:
    for c in COLUMNS:
        op.add_column('classes', sa.Column(c, sa.Float(), nullable=True))


def downgrade() -> None:
    for c in reversed(COLUMNS):
        if op.get_bind().dialect.name == "sqlite":
            op.execute(f"ALTER TABLE classes DROP COLUMN {c}")      # in place: see 0011
        else:
            op.drop_column('classes', c)
