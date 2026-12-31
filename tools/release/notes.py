# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The release notes of one version, from docs/RELEASE_NOTES.md, for the GitHub release (docs/RELEASING.md).

    python tools/release/notes.py 1.0.0 --strict > notes.md

Prints the section "## v1.0.0 ..." (to the next "## v" heading or the closing "---"), then the images' notices: the
licences and the written offer for the source of Quantum ESPRESSO and Wannier90 (GPL-2.0) in the QE worker image.
--strict (a real release): the heading must not say "not yet released", and the section must not be empty. Without it
(a dry run), a pre-release without a section of its own (1.0.0rc1) gets the notes of its release (1.0.0)."""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NOTES = os.path.join(ROOT, "docs", "RELEASE_NOTES.md")
FOOTER = """
---

**Container images** (ghcr.io/prayoga-qp): `prayoga-server`, `prayoga-qe-worker` and `prayoga-web`, tagged
`{version}`. Each image carries PRAYOGA's licence and its third-party notices in `/usr/share/doc/prayoga/`. The QE
worker image holds Quantum ESPRESSO and Wannier90 (GPL-2.0), with the written offer for their source:
[deploy/notices/qe-worker.md](https://github.com/prayoga-qp/prayoga/blob/v{version}/deploy/notices/qe-worker.md).

**Python packages** (PyPI): `prayoga` / `prayoga-core` {version} (AGPL-3.0-or-later) and `prayoga-wb` {version}
(GPL-2.0-or-later, WannierBerri's separate program). SHA-256 sums of the attached files: `SHA256SUMS`.
"""


def section(text, version):
    """(heading, body) of the version's section, or SystemExit."""
    lines = text.splitlines()
    head = re.compile(rf"^## v{re.escape(version)}(\s|$)")
    start = next((i for i, ln in enumerate(lines) if head.match(ln)), None)
    if start is None:
        raise SystemExit(f"docs/RELEASE_NOTES.md has no section '## v{version}'")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## v") or lines[i].strip() == "---"),
               len(lines))
    return lines[start], "\n".join(lines[start + 1:end]).strip()


def notes(version, strict=False, text=None):
    if text is None:
        with open(NOTES, encoding="utf-8") as fh:
            text = fh.read()
    try:
        heading, body = section(text, version)
    except SystemExit:
        base = re.match(r"\d+\.\d+\.\d+", version).group(0)        # a dry run of 1.0.0rc1: the notes of 1.0.0
        if strict or base == version:
            raise
        heading, body = section(text, base)
    if strict and "not yet released" in heading:
        raise SystemExit(f"docs/RELEASE_NOTES.md: '{heading}' - write the release date in the heading "
                         f"(## v{version} (<date>)) before tagging")
    if strict and not body:
        raise SystemExit(f"docs/RELEASE_NOTES.md: the section of v{version} is empty")
    return f"{heading[3:]}\n\n{body}\n{FOOTER.format(version=version)}"


def main(argv=None):
    ap = argparse.ArgumentParser(description="The release notes of one version (GitHub release body).")
    ap.add_argument("version")
    ap.add_argument("--strict", action="store_true", help="a real release: no 'not yet released', no empty section")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    print(notes(a.version, a.strict), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
