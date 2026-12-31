# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""PRAYOGA's one version number, in every place that declares it (docs/RELEASING.md).

A release carries one version everywhere: the three Python distributions (prayoga-core, the meta package prayoga and
its pin of prayoga-core, prayoga-wb), the __version__ of the packages that have one, and the web front end (npm's
form of the same version: 1.0.0rc1 -> 1.0.0-rc.1).

    python tools/release/version.py                 # print the version, fail if the places disagree
    python tools/release/version.py --tag v1.0.0    # ... and fail unless it is the tag's version (the release workflow)
    python tools/release/version.py set 1.0.0rc1    # write a version into every place (a dry run, or the release commit)
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PEP440 = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:(a|b|rc)(\d+))?(?:\.dev(\d+))?$")   # the forms PRAYOGA uses
PY_VERSION = r'(?m)^(__version__ = ")([^"]+)(")'
TOML_VERSION = r'(?m)^(version = ")([^"]+)(")'
# (file, pattern with the version as group 2, "py" = the PEP 440 form / "npm" = npm's form)
PLACES = (
    ("pyproject.toml", TOML_VERSION, "py"),
    ("packaging/meta-prayoga/pyproject.toml", TOML_VERSION, "py"),
    ("packaging/meta-prayoga/pyproject.toml", r'("prayoga-core==)([^"]+)(")', "py"),
    ("wbdriver/pyproject.toml", TOML_VERSION, "py"),
    ("wbdriver/prayoga_wb/__init__.py", PY_VERSION, "py"),
    ("core/prayoga_core/__init__.py", PY_VERSION, "py"),
    ("server/prayoga_server/__init__.py", PY_VERSION, "py"),
    ("tb/prayoga_tb/__init__.py", PY_VERSION, "py"),
    ("properties/prayoga_properties/__init__.py", PY_VERSION, "py"),
    ("negf/prayoga_negf/__init__.py", PY_VERSION, "py"),
    ("web/package.json", r'(?m)^(  "version": ")([^"]+)(")', "npm"),
    ("web/package-lock.json", r'(?m)^(  "version": ")([^"]+)(")', "npm"),                   # the top-level entry
    ("web/package-lock.json", r'("packages": \{\s*"": \{\s*"name": "prayoga-web",\s*"version": ")([^"]+)(")', "npm"),
)


def npm(v: str) -> str:
    """npm's (SemVer) form of a PEP 440 version: 1.0.0 -> 1.0.0, 1.0.0rc1 -> 1.0.0-rc.1, 1.0.0.dev0 -> 1.0.0-dev.0."""
    m = PEP440.match(v)
    if not m:
        raise ValueError(f"{v!r} is not a version of the form X.Y.Z, X.Y.Z(a|b|rc)N or X.Y.Z[...].devN")
    out = ".".join(m.group(i) for i in (1, 2, 3))
    pre = [f"{m.group(4)}.{m.group(5)}"] if m.group(4) else []
    if m.group(6) is not None:
        pre.append(f"dev.{m.group(6)}")
    return out + ("-" + ".".join(pre) if pre else "")


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8", newline="") as fh:
        return fh.read()


def found():
    """[(file, version written there, form)] for every place; a place whose pattern is missing gives None."""
    out = []
    for rel, pat, form in PLACES:
        ms = re.findall(pat, _read(rel))
        out.append((rel, ms[0][1] if len(ms) == 1 else None, form))
    return out


def check(tag=None):
    """The one version, or SystemExit naming the places that disagree (and the tag, if it differs)."""
    places = found()
    missing = [rel for rel, v, _ in places if v is None]
    if missing:
        raise SystemExit("version not found (exactly once) in: " + ", ".join(missing))
    py = {v for _, v, form in places if form == "py"}
    if len(py) != 1:
        raise SystemExit("the versions disagree:\n" + "\n".join(f"  {rel}: {v}" for rel, v, _ in places))
    version = py.pop()
    bad = [f"  {rel}: {v} (want {npm(version)})" for rel, v, form in places if form == "npm" and v != npm(version)]
    if bad:
        raise SystemExit("the web front end's version is not the release's (npm form):\n" + "\n".join(bad))
    if tag is not None and tag.removeprefix("v") != version:
        raise SystemExit(f"the tag {tag} is not the version in the files ({version}): "
                         f"run python tools/release/version.py set {tag.removeprefix('v')} and commit, then tag")
    return version


def set_version(version):
    npm(version)                                                          # refuses a form PRAYOGA does not use
    texts = {}
    for rel, pat, form in PLACES:
        text = texts.get(rel, _read(rel))
        new, n = re.subn(pat, lambda m: m.group(1) + (version if form == "py" else npm(version)) + m.group(3), text,
                         count=1)
        if n != 1:
            raise SystemExit(f"version not found in {rel}")
        texts[rel] = new
    for rel, text in texts.items():
        with open(os.path.join(ROOT, rel), "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
    return check()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("action", nargs="?", choices=["check", "set"], default="check")
    ap.add_argument("version", nargs="?")
    ap.add_argument("--tag", help="the release tag (vX.Y.Z): fail unless the files carry its version")
    a = ap.parse_args(argv)
    if a.action == "set":
        if not a.version:
            ap.error("set needs a version")
        print(set_version(a.version))
    else:
        print(check(a.tag))


if __name__ == "__main__":
    sys.exit(main())
