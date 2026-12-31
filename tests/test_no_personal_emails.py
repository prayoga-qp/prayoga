# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""No e-mail address in the example and test data the repository ships (the public release): every tracked data file
under examples/, tests/ (fixtures, data) and tools/ - JSON, YAML, text, CSV and the members of zips and gzip files -
is searched; source code is not (its placeholder and support addresses are written on purpose). Only the reserved
example domains (RFC 2606 / 6761: example.org / .com / .net, *.example, *.invalid, *.test, *.localhost) pass. A run's
provenance record names its user without the e-mail: tools/privacy/scrub_emails.py removes it."""
import gzip
import io
import os
import re
import subprocess
import sys
import zipfile

import pytest

import _paths

ROOT = _paths.ROOT
EMAIL = re.compile(rb"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")
RESERVED = re.compile(rb"(^|\.)(example\.(org|com|net)|example|invalid|test|localhost)$", re.I)
SOURCE = (".py", ".pyc", ".ts", ".tsx", ".js", ".cjs", ".mjs", ".sh", ".ps1", ".md", ".cfg", ".toml")
DIRS = ("examples", "tests", "server/tests", "tools")


def tracked() -> list:
    try:
        out = subprocess.run(["git", "ls-files", "-z", *DIRS], cwd=ROOT, capture_output=True, check=True).stdout
        files = [f for f in out.decode("utf-8").split("\0") if f]
    except (OSError, subprocess.CalledProcessError):
        files = [os.path.relpath(os.path.join(dp, f), ROOT) for d in DIRS for dp, _, fs in os.walk(os.path.join(ROOT, d))
                 for f in fs]
    return [f for f in files if not f.endswith(SOURCE) and os.path.isfile(os.path.join(ROOT, f))]


def addresses(name: str, data: bytes, depth: int = 0):
    """(where, address) of every non-reserved e-mail address in a file, zips and gzip files opened."""
    if name.endswith(".zip") and depth < 3:
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            return
        for n in z.namelist():
            if not n.endswith(SOURCE):
                yield from addresses(f"{name}!{n}", z.read(n), depth + 1)
        return
    if name.endswith(".gz"):
        try:
            data = gzip.decompress(data)
        except OSError:
            return
        name = name[:-3]
        if name.endswith(".zip"):
            yield from addresses(name, data, depth + 1)
            return
    for m in EMAIL.finditer(data):
        if not RESERVED.search(m.group(1)):
            yield name, m.group(0).decode("utf-8", "replace")


def test_no_email_address_in_example_or_test_data():
    files = tracked()
    if not files:
        pytest.skip("no tracked data files here")
    found = []
    for f in files:
        with open(os.path.join(ROOT, f), "rb") as fh:
            found += [(w, a.split("@")[0][:2] + "…@" + a.split("@")[1]) for w, a in addresses(f, fh.read())]
    assert not found, (f"{len(found)} e-mail address(es) in tracked data (run tools/privacy/scrub_emails.py): "
                       + "; ".join(f"{w}: {a}" for w, a in found[:12]))


def test_the_scrubber_keeps_names_and_the_rest(tmp_path):
    sys.path.insert(0, os.path.join(ROOT, "tools", "privacy"))
    import json
    import scrub_emails as S
    rec = {"format": "prayog-qe-provenance", "user": {"id": 1, "name": "A. Person", "email": "a.person@university.edu"},
           "job": {"id": "j"}, "result": {"gap_eV": 1.0}}
    text = json.dumps(rec, indent=1).encode()
    out = S.scrub_json(text)
    assert json.loads(out) == dict(rec, user={"id": 1, "name": "A. Person"})
    assert not list(addresses("provenance.json", out)) and list(addresses("provenance.json", text))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("scf.in", b"&control\n/\n")
        z.writestr("provenance.json", text)
    p = tmp_path / "run"
    p.mkdir()
    (p / "qe_run.zip").write_bytes(buf.getvalue())
    (p / "provenance.json").write_bytes(text)
    assert S.main([str(p), "--check"]) == 1
    assert S.main([str(p)]) == 0 and S.main([str(p), "--check"]) == 0
    z = zipfile.ZipFile(p / "qe_run.zip")
    assert z.namelist() == ["scf.in", "provenance.json"] and z.read("scf.in") == b"&control\n/\n"
    assert json.loads(z.read("provenance.json"))["user"] == {"id": 1, "name": "A. Person"}
