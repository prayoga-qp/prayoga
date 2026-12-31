# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The licence header of PRAYOGA's source files, from prayoga_branding (one place):

    # SPDX-License-Identifier: AGPL-3.0-or-later
    # Copyright (C) 2026 Indian Institute of Technology Bombay

at the top of every Python, shell, TypeScript and TSX file (``//`` comments there), after a ``#!`` line and a Python
coding line. One folder carries another licence (FOLDER_LICENSES): wbdriver/, the separate WannierBerri program
prayoga-wb, is GPL-2.0-or-later (docs/LICENSES.md, "WannierBerri boundary"), with the same copyright line. Run after changing prayoga_branding's LICENSE_SPDX or COPYRIGHT_NOTICE:

    python tools/licensing/headers.py           # writes / updates the headers
    python tools/licensing/headers.py --check   # lists the files without the current header (exit 1)

tests/test_spdx_headers.py runs the check.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "branding"))
import prayoga_branding as B  # noqa: E402

PREFIX = {".py": "#", ".sh": "#", ".ts": "//", ".tsx": "//"}
SKIP = ("node_modules/", "third_party/", "examples/")      # nothing of ours to label there
OLD = re.compile(r"^(#|//) (SPDX-License-Identifier: .*|Copyright \(C\) .*)\r?$")


FOLDER_LICENSES = {"wbdriver/": "GPL-2.0-or-later"}   # folders under another licence than prayoga_branding's


def license_for(rel: str = "") -> str:
    """The SPDX licence of the repository file ``rel`` (forward slashes)."""
    for folder, spdx in FOLDER_LICENSES.items():
        if rel.replace(os.sep, "/").startswith(folder):
            return spdx
    return B.LICENSE_SPDX


def header(ext: str, rel: str = "") -> list:
    p = PREFIX[ext]
    return [f"{p} SPDX-License-Identifier: {license_for(rel)}", f"{p} {B.COPYRIGHT_NOTICE}"]


def files() -> list:
    """The repository's source files these headers belong in (git's list; a walk without git)."""
    try:
        out = subprocess.run(["git", "ls-files", "*.py", "*.sh", "*.ts", "*.tsx"], cwd=ROOT, capture_output=True,
                             text=True, check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        out = []
        for d, dirs, names in os.walk(ROOT):
            dirs[:] = [x for x in dirs if x not in (".git", "node_modules", "__pycache__", "dist", "build")]
            out += [os.path.relpath(os.path.join(d, n), ROOT).replace(os.sep, "/") for n in names
                    if os.path.splitext(n)[1] in PREFIX]
    return sorted(f for f in out if not f.startswith(SKIP))


def _split(lines: list, ext: str) -> int:
    """How many leading lines stay above the header: a #! line, then (Python) a coding line."""
    n = 0
    if lines and lines[0].startswith("#!"):
        n = 1
    if ext == ".py" and len(lines) > n and re.match(r"^#.*coding[:=]", lines[n]):
        n += 1
    return n


def fixed(text: str, ext: str, rel: str = "") -> str:
    """``text`` with the current header (any older one replaced); ``rel`` (the file's path) picks the licence."""
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    n = _split(lines, ext)
    rest = lines[n:]
    while rest and OLD.match(rest[0]):
        rest.pop(0)
    out = lines[:n] + header(ext, rel) + rest
    return nl.join(out) + (nl if text.endswith(("\n", "\r")) or not text else "")


def has_header(text: str, ext: str, rel: str = "") -> bool:
    lines = text.splitlines()
    n = _split(lines, ext)
    return [x.rstrip("\r") for x in lines[n:n + 2]] == header(ext, rel)


def check() -> list:
    """The files without the current header."""
    bad = []
    for rel in files():
        with open(os.path.join(ROOT, rel), encoding="utf-8", newline="") as fh:
            if not has_header(fh.read(), os.path.splitext(rel)[1], rel):
                bad.append(rel)
    return bad


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--check" in argv:
        bad = check()
        for rel in bad:
            print("no licence header:", rel)
        return 1 if bad else 0
    changed = 0
    for rel in files():
        path = os.path.join(ROOT, rel)
        with open(path, encoding="utf-8", newline="") as fh:
            text = fh.read()
        new = fixed(text, os.path.splitext(rel)[1], rel)
        if new != text:
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(new)
            changed += 1
    print(f"{changed} files updated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
