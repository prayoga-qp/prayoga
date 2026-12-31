# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Every Python file of the repository compiles without a SyntaxWarning (an invalid escape such as "\\l" in a normal
string: Python 3.12 warns, a later Python will refuse) or DeprecationWarning. Plot labels with TeX go in raw strings,
r"$\\log_{10}(I_d)$" (negf/prayoga_negf/jobs.py had the only one, 24 Nov 2026)."""
import os
import warnings

import _paths

ROOT = _paths.ROOT
SKIP = {".git", "node_modules", "__pycache__", "build", "dist", ".venv", "venv", ".pytest_cache", "data"}


def _python_files():
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = [x for x in dirs if x not in SKIP and not x.endswith(".egg-info")]
        for f in files:
            if f.endswith(".py"):
                yield os.path.join(d, f)


def test_no_syntax_warnings():
    bad, n = [], 0
    for path in _python_files():
        with open(path, "rb") as fh:
            src = fh.read()
        n += 1
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            compile(src, path, "exec", dont_inherit=True)
        bad += [f"{os.path.relpath(path, ROOT)}:{w.lineno}: {w.message}" for w in caught
                if issubclass(w.category, (SyntaxWarning, DeprecationWarning))]
    assert n > 100, n
    assert not bad, "\n".join(bad)
