# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""One public contact: the only e-mail address on a real domain in the repository's tracked files is
support@prayoga-qp.in - the package metadata, the README and about page, the docs, the image labels. Placeholders on
the reserved example domains (RFC 2606 / 6761: example.org / .com / .net, *.example, *.invalid, *.test, *.localhost)
pass: test log-ins, "--user you@example.org" in a tool's help. SSH and git log-ins written like addresses (ssh
azureuser@host, git@github.com:org/repo) are not e-mail addresses. Licence and third-party texts keep their own,
and so do the tests of the e-mail scanners themselves. Zip and gzip members are searched too; binary files are not."""
import gzip
import io
import os
import re
import subprocess
import zipfile

import pytest

import _paths

ROOT = _paths.ROOT
CONTACT = "support@prayoga-qp.in"
EMAIL = re.compile(rb"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")
RESERVED = re.compile(rb"(^|\.)(example\.(org|com|net)|example|invalid|test|localhost)$", re.I)
LOGIN = re.compile(rb"\b(ssh|scp|sftp|rsync)\s[^\n]*$")             # "ssh -i key azureuser@host" (on the line before)
LICENCE = re.compile(r"(^|/)(LICENSE|LICENCE|COPYING|NOTICE|THIRD_PARTY|DATA_LICENSE)[^/]*$|(^|/)licenses?/|"
                     r"^deploy/notices/|^docs/LICENSES\.md$|^third_party/", re.I)
SCANNER_TESTS = {"tests/test_public_contact.py", "tests/test_no_personal_emails.py"}


def tracked() -> list:
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    return [f for f in out.decode("utf-8").split("\0") if f and not LICENCE.search(f) and f not in SCANNER_TESTS]


def addresses(name: str, data: bytes, depth: int = 0):
    """(where, address) of every address on a real domain other than the contact, zips and gzip files opened."""
    if name.endswith(".zip") and depth < 3:
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            return
        for n in z.namelist():
            if not LICENCE.search(n):
                yield from addresses(f"{name}!{n}", z.read(n), depth + 1)
        return
    if name.endswith(".gz"):
        try:
            data = gzip.decompress(data)
        except OSError:
            return
        name = name[:-3]
    if b"\0" in data[:8192]:                             # binary (images, numpy files): no text to read
        return
    for m in EMAIL.finditer(data):
        if RESERVED.search(m.group(1)) or m.group(0).decode("ascii", "replace").lower() == CONTACT:
            continue
        if LOGIN.search(data[max(0, m.start() - 40):m.start()]) or data[m.end():m.end() + 1] == b":":
            continue                                     # an SSH log-in or a git remote (git@github.com:org/repo)
        yield name, m.group(0).decode("utf-8", "replace")


def test_the_only_public_address_is_the_support_address():
    found = []
    for f in tracked():
        p = os.path.join(ROOT, f)
        if not os.path.isfile(p):
            continue
        with open(p, "rb") as fh:
            found += list(addresses(f, fh.read()))
    assert not found, (f"{len(found)} e-mail address(es) other than {CONTACT} on a real domain: "
                       + "; ".join(f"{w}: {a.split('@')[0][:2]}…@{a.split('@')[1]}" for w, a in found[:12]))


def test_the_contact_is_where_people_look():
    """The package metadata of the three packages (authors "PRAYOGA authors, IIT Bombay"), the README, the about page,
    the image labels (authors, vendor), SECURITY.md and CONTRIBUTING.md give the support address; the QMD Hub is
    credited as the funder, never named as an author."""
    def read(rel):
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            return fh.read()
    for toml in ("pyproject.toml", os.path.join("wbdriver", "pyproject.toml"),     # prayoga-core, prayoga-wb, prayoga
                 os.path.join("packaging", "meta-prayoga", "pyproject.toml")):
        text = read(toml)
        assert f'authors = [{{ name = "PRAYOGA authors, IIT Bombay", email = "{CONTACT}" }}]' in text, toml
        assert "Quantum Materials and Devices Hub" not in text, toml   # the funder (README), not an author
    assert CONTACT in read("README.md") and f"mailto:{CONTACT}" in read(os.path.join("web", "public", "about.html"))
    for docker in (os.path.join("server", "Dockerfile"), os.path.join("web", "Dockerfile")):
        text = read(docker)
        labels = text.count("org.opencontainers.image.title=")
        assert labels and text.count(f'org.opencontainers.image.authors="PRAYOGA authors, IIT Bombay <{CONTACT}>"') \
            == labels == text.count('org.opencontainers.image.vendor="Indian Institute of Technology Bombay"'), docker
        assert "Quantum Materials and Devices Hub" not in text           # the funder, credited in the README
    assert CONTACT in read("SECURITY.md") and CONTACT in read("CONTRIBUTING.md")


def test_the_scanner():
    hit = lambda text: [a for _, a in addresses("x.md", text.encode())]       # noqa: E731
    assert hit("write to a.person@university.edu") == ["a.person@university.edu"]
    assert hit(f"{CONTACT}, alice@example.org, x@foo.invalid, Carol@Example.ORG") == []
    assert hit("ssh -i key.pem azureuser@prayoga-qp.in; git clone git@github.com:prayoga-qp/prayoga.git") == []
    assert hit("mail ops@prayoga-qp.in") == ["ops@prayoga-qp.in"]
