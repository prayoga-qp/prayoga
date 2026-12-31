# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Write web/public/branding.json (name, expansion, mark ranges, accent, licence, copyright, source, tagline, credit
line) from prayoga_branding, for the static pages (web/public/about.html). Run after changing branding/prayoga_branding:
python tools/branding/make_branding_json.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "branding"))
import prayoga_branding  # noqa: E402

OUT = os.path.join(ROOT, "web", "public", "branding.json")


def text() -> str:
    """One key per line, the mark ranges on one line."""
    d = prayoga_branding.as_dict()
    rows = [f" {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in d.items()]
    return "{\n" + ",\n".join(rows) + "\n}\n"


if __name__ == "__main__":
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text())
    print("wrote", OUT)
