# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The GitHub release by hand, when the workflow's release job did not run (docs/RELEASING.md, "The GitHub release
by hand"): the same notes, the six files as published on PyPI, and SHA256SUMS.

    python tools/release/github_release.py 1.0.1 --out release-1.0.1

Downloads prayoga-core, prayoga and prayoga-wb X.Y.Z (wheel and sdist each) from PyPI into --out, checks each file's
SHA-256 against PyPI's, writes notes.md (tools/release/notes.py --strict) and SHA256SUMS, and prints the
`gh release create` command to run. It creates nothing on GitHub itself. --dist FOLDER takes the files from a folder
(a run's "dists" artifact) instead, still checked against PyPI unless --no-pypi-check.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import notes as N  # noqa: E402

PROJECTS = ("prayoga-core", "prayoga", "prayoga-wb")
REPOSITORY = "prayoga-qp/prayoga"


def pypi_files(project, version, fetch=None):
    """{filename: {"url", "sha256"}} of one project's release on PyPI (its JSON API)."""
    url = f"https://pypi.org/pypi/{project}/{version}/json"
    data = fetch(url) if fetch else json.load(urllib.request.urlopen(url, timeout=60))
    return {u["filename"]: {"url": u["url"], "sha256": u["digests"]["sha256"]} for u in data["urls"]}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def prepare(version, out, dist=None, check_pypi=True, fetch=None, download=None):
    """Fills `out` with the six files, notes.md and SHA256SUMS; returns the gh command (a list)."""
    os.makedirs(out, exist_ok=True)
    published = {}
    if check_pypi or not dist:
        for p in PROJECTS:
            published.update(pypi_files(p, version, fetch))
    names = []
    if dist:
        for f in sorted(os.listdir(dist)):
            if f.endswith((".whl", ".tar.gz")):
                shutil.copyfile(os.path.join(dist, f), os.path.join(out, f))
                names.append(f)
    else:
        for f, info in sorted(published.items()):
            (download or urllib.request.urlretrieve)(info["url"], os.path.join(out, f))
            names.append(f)
    if len(names) != 6:
        raise SystemExit(f"want the six files of {version} (wheel and sdist of {', '.join(PROJECTS)}), have {names}")
    for f in names:
        if published and published.get(f, {}).get("sha256") != sha256(os.path.join(out, f)):
            raise SystemExit(f"{f}: its SHA-256 is not PyPI's (or PyPI has no such file)")
    with open(os.path.join(out, "SHA256SUMS"), "w", encoding="utf-8", newline="\n") as fh:
        fh.writelines(f"{sha256(os.path.join(out, f))}  {f}\n" for f in names)
    with open(os.path.join(out, "notes.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(N.notes(version, strict=True))
    pre = any(x in version for x in ("a", "b", "rc", "dev"))
    return (["gh", "release", "create", f"v{version}", "--repo", REPOSITORY, "--verify-tag",
             "--title", f"PRAYOGA {version}", "--notes-file", os.path.join(out, "notes.md")]
            + (["--prerelease"] if pre else []) + [os.path.join(out, f) for f in names]
            + [os.path.join(out, "SHA256SUMS")])


def main(argv=None):
    ap = argparse.ArgumentParser(description="The GitHub release by hand (prints the gh command; creates nothing).")
    ap.add_argument("version")
    ap.add_argument("--out", help="folder for the files (default release-X.Y.Z)")
    ap.add_argument("--dist", help="take the six files from this folder instead of PyPI")
    ap.add_argument("--no-pypi-check", action="store_true", help="with --dist: do not compare with PyPI's SHA-256")
    a = ap.parse_args(argv)
    cmd = prepare(a.version, a.out or f"release-{a.version}", a.dist, check_pypi=not a.no_pypi_check)
    print("Checked. To create the release (then check it on GitHub):\n")
    print(" ".join(f'"{c}"' if " " in c else c for c in cmd))
    return 0


if __name__ == "__main__":
    sys.exit(main())
