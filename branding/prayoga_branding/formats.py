# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""File-format markers after the PRAYOG -> PRAYOGA rename (issue 38; the same rule as SKFitter 1.1.4's
skfitter.formats).

PRAYOGA's files carry a ``format`` marker. Files written before 1.0 spell most of them ``prayog-...`` (MARKERS).
Step 1 (0.x): every reader accepts both ``prayog-X`` and ``prayoga-X``. Step 2 (1.0): the writers write
``prayoga-X``; the readers still accept both, so older files (and the examples, whose recorded model hashes are over
the files as written) keep loading. Readers compare with same_format / is_format, never with ``==``.
Markers that were new after the rename (prayoga-properties-recipe, prayoga-wannier-export) are read in both spellings
too.
"""
from __future__ import annotations

OLD_PREFIX = "prayog-"
NEW_PREFIX = "prayoga-"
MARKERS = ("prayog-qe-recipe", "prayog-qe-provenance", "prayog-qe-defect-states", "prayog-qe-spin-texture",
           "prayog-wannier-recipe", "prayog-wannier-bands", "prayog-wannier-summary", "prayog-sk-model",
           "prayog-tb-model", "prayog-modified-model", "prayog-continuum-model", "prayog-property-result")


def canonical_format(fmt):
    """The marker as the readers compare it: ``prayoga-X`` -> ``prayog-X``; anything else unchanged."""
    if isinstance(fmt, str) and fmt.startswith(NEW_PREFIX):
        return OLD_PREFIX + fmt[len(NEW_PREFIX):]
    return fmt


def new_spelling(fmt):
    """``prayog-X`` -> ``prayoga-X`` (what the writers write since step 2); anything else unchanged."""
    if isinstance(fmt, str) and fmt.startswith(OLD_PREFIX) and not fmt.startswith(NEW_PREFIX):
        return NEW_PREFIX + fmt[len(OLD_PREFIX):]
    return fmt


def same_format(fmt, marker) -> bool:
    """True if ``fmt`` is ``marker`` in either spelling."""
    return canonical_format(fmt) == canonical_format(marker)


def is_format(data, marker) -> bool:
    """True if the dict ``data`` carries ``marker`` in either spelling."""
    return isinstance(data, dict) and same_format(data.get("format"), marker)
