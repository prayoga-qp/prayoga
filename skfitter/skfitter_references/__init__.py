# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""SKFitter's references: the papers behind its methods, as .bib files in this folder (see README.md).

Read with PRAYOGA's bibtex reader, ``prayoga_core.references`` (part of the same core package; from a source checkout
without the package installed, the repository's core/ folder is used).
"""
import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent


def bibtex():
    """The ``prayoga_core.references`` module, or None when it cannot be found."""
    try:
        from prayoga_core import references
    except ImportError:
        core = DIR.parents[1] / "core"                       # a source checkout: <repo>/core/prayoga_core
        if not (core / "prayoga_core" / "references.py").is_file():
            return None
        sys.path.insert(0, str(core))
        from prayoga_core import references
    return references


def get_references():
    """Every reference in this folder's .bib files, in file-name then in-file order ([] if none, or no reader)."""
    refs = bibtex()
    return refs.load_references(DIR) if refs else []
