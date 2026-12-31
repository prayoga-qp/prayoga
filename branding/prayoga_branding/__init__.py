# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""PRAYOGA's name, its expansion, the tagline, the credit line, the licence and the copyright notice, in one place for every Python program (launcher, docs tools, tests).

    Platform for Research and Academia: Yoga of Gyana and Application

How to write it:
  * running text (docs, descriptions, about pages): ``EXPANSION`` as it is - no capitals or marks inside words;
  * where the acronym is the point (about page heading or intro, splash screen, slides): mark the letters of
    ``EXPANSION_MARKS`` in bold, or in the accent colour in a user interface. "Yo" is marked as two letters - the
    mark shows the choice is deliberate; the "o" is never capitalised;
  * the logo image stays as it is ("PRAYOGA" only).

The web keeps the same data in web/src/lib/branding.ts and web/public/branding.json (written from this module by
tools/branding/make_branding_json.py); tests/test_branding_expansion.py checks they agree. Standard library only:
the launcher imports it in every desktop edition.
"""
from __future__ import annotations

import html as _html
from typing import List, Tuple

NAME = "PRAYOGA"
EXPANSION = "Platform for Research and Academia: Yoga of Gyana and Application"
# [start, end) character ranges of EXPANSION whose letters spell PRAYOGA: P, R, A, Yo, G, A
EXPANSION_MARKS: Tuple[Tuple[int, int], ...] = ((0, 1), (13, 14), (26, 27), (36, 38), (44, 45), (54, 55))
ACCENT = "#6a3fb5"                     # the accent purple of the web pages and the launcher
NAME_WITH_EXPANSION = f"{NAME} ({EXPANSION})"

# Licence and copyright (decided 22 Nov 2026): one place. The holder's name is "Indian Institute of Technology Bombay"
# (no comma), as in the attorney's No Objection Letter for the copyright application (23 Dec 2026; the form with a
# comma, used from 28 Nov, was replaced everywhere). To change it: change COPYRIGHT_HOLDER here, run
# tools/branding/make_branding_json.py and tools/licensing/headers.py (every source file's header), replace the notice
# in the Markdown / HTML pages (git grep the old name), and the tests check the rest agrees.
LICENSE_SPDX = "AGPL-3.0-or-later"
LICENSE_NAME = "GNU Affero General Public License, version 3 or (at your option) any later version"
COPYRIGHT_YEAR = "2026"
COPYRIGHT_HOLDER = "Indian Institute of Technology Bombay"
COPYRIGHT_NOTICE = f"Copyright (C) {COPYRIGHT_YEAR} {COPYRIGHT_HOLDER}"
SOURCE_URL = "https://github.com/prayoga-qp/prayoga"   # where every user of a PRAYOGA server can get the source

# The tagline, and the credit line (decided 23 Nov 2026) on the home / about page, the app's About text, the README
# and the docs footer. The Hub supports the project; the copyright holder stays COPYRIGHT_HOLDER - never word the
# credit as ownership ("developed by", "a product of").
TAGLINE = "Made in India, Made for the World"
CREDIT_LINE = "Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India"
HUB_URL = "https://qmdhub.co.in/"
NQM_URL = "https://dst.gov.in/"


def segments(text: str = EXPANSION, marks=EXPANSION_MARKS) -> List[Tuple[str, bool]]:
    """``text`` cut into (piece, marked) pairs at the mark ranges, in order."""
    out, pos = [], 0
    for a, b in marks:
        if a > pos:
            out.append((text[pos:a], False))
        out.append((text[a:b], True))
        pos = b
    if pos < len(text):
        out.append((text[pos:], False))
    return out


def marked_letters() -> str:
    """The marked letters joined: "PRAYoGA" (upper-cased it is the name)."""
    return "".join(piece for piece, marked in segments() if marked)


def marked_html(color: str = ACCENT, bold: bool = True) -> str:
    """The expansion as HTML (Qt rich text, web pages) with the marked letters in ``color`` and/or bold."""
    style = ";".join(s for s in (f"color:{color}" if color else "", "font-weight:700" if bold else "") if s)
    return "".join(f"<span style='{style}'>{_html.escape(p)}</span>" if m else _html.escape(p)
                   for p, m in segments())


def as_dict() -> dict:
    """What web/public/branding.json holds."""
    return {"name": NAME, "expansion": EXPANSION, "marks": [list(m) for m in EXPANSION_MARKS], "accent": ACCENT,
            "license": LICENSE_SPDX, "copyright": COPYRIGHT_NOTICE, "source": SOURCE_URL, "tagline": TAGLINE,
            "credit": CREDIT_LINE}
