# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Console output of the command lines in UTF-8.

A Windows console with a legacy code page (cp1252, cp437, ...) cannot encode σ, Å, ħ, → and the like: print()
raises UnicodeEncodeError and the command fails. ``utf8_stdio()``, called at the start of every command line,
writes UTF-8 instead and replaces what still cannot be written.
"""
from __future__ import annotations

import sys


def utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):      # not a text stream (redirected to a custom object)
            pass
