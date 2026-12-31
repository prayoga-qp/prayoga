# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""PRAYOGA's expansion: one wording everywhere, one source of the marked letters.

* prayoga_branding (Python), web/src/lib/branding.ts and web/public/branding.json hold the same expansion and mark
  ranges, and the ranges spell PRAYOGA (P, R, A, Yo, G, A - "Yo" two letters, its "o" lower case);
* no file has an old or misspelt wording (the forbidden forms are built from pieces so this file has none);
* every mention of the expansion in the repository is the expansion word for word;
* the places that describe the project carry it (package metadata, image labels, pages, docs)."""
import json
import os
import re
import subprocess

import pytest

import _paths
import prayoga_branding as B

ROOT = _paths.ROOT
FORBIDDEN = [                                     # (pattern, flags, what it is)
    (re.escape("YO" + "ga"), 0, "capitalised o of Yo"),
    (re.escape("Gya" + "ana"), re.I, "old spelling of Gyana"),
    (r"\ba " + "yoga" + r" of\b", re.I, "old wording (an article before Yoga)"),
    (r"Yoga of " + "Global", re.I, "the expansion used before the rename"),
    (r"Global " + "Quantum Phenomena", re.I, "the expansion used before the rename"),
]
SKIP_DIRS = {".git", "node_modules", "__pycache__", "dist", "build", "Claude outputs", ".venv"}


def text_files():
    """The repository's text files: git's list when there is one, else a walk (without examples' data)."""
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
        names = [n for n in out.decode("utf-8", "replace").split("\0") if n]
    except (OSError, subprocess.CalledProcessError):
        names = []
        for d, dirs, files in os.walk(ROOT):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not (d == ROOT and x == "examples")]
            names += [os.path.relpath(os.path.join(d, f), ROOT) for f in files]
    for n in names:
        p = os.path.join(ROOT, n)
        if not os.path.isfile(p) or os.path.getsize(p) > 5_000_000:
            continue
        with open(p, "rb") as fh:
            data = fh.read()
        if b"\0" in data[:8192]:
            continue
        yield n, data.decode("utf-8", "replace")


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def test_the_marks_spell_prayoga():
    marked = [p for p, m in B.segments() if m]
    assert marked == ["P", "R", "A", "Yo", "G", "A"]
    assert B.marked_letters().upper() == B.NAME == "PRAYOGA"
    assert "".join(p for p, _ in B.segments()) == B.EXPANSION
    for a, b in B.EXPANSION_MARKS:                # each mark starts a word
        assert a == 0 or not B.EXPANSION[a - 1].isalpha(), (a, b)
    assert B.EXPANSION == "Platform for Research and Academia: Yoga of Gyana and Application"


def test_prayoga_tb_reexports_the_same_constant():
    from prayoga_tb import branding
    assert branding.EXPANSION == B.EXPANSION and branding.EXPANSION_MARKS == B.EXPANSION_MARKS


def test_web_constants_and_json_match():
    ts = read(os.path.join("web", "src", "lib", "branding.ts"))
    m = re.search(r'export const EXPANSION = "([^"]+)";', ts)
    assert m and m.group(1) == B.EXPANSION
    m = re.search(r"export const EXPANSION_MARKS[^=]*= (\[\[.*?\]\]);", ts)
    assert m and [tuple(x) for x in json.loads(m.group(1))] == list(B.EXPANSION_MARKS)
    for const in ("TAGLINE", "CREDIT_LINE"):
        m = re.search(rf'export const {const} = "([^"]+)";', ts)
        assert m and m.group(1) == getattr(B, const), const
    assert json.loads(read(os.path.join("web", "public", "branding.json"))) == B.as_dict()
    import importlib.util
    spec = importlib.util.spec_from_file_location("mbj", os.path.join(ROOT, "tools", "branding", "make_branding_json.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert read(os.path.join("web", "public", "branding.json")) == mod.text(), \
        "run python tools/branding/make_branding_json.py"


def test_no_old_or_misspelt_wording():
    bad = []
    for name, text in text_files():
        for pat, flags, what in FORBIDDEN:
            for mo in re.finditer(pat, text, flags):
                bad.append(f"{name}:{text.count(chr(10), 0, mo.start()) + 1}: {what}")
    assert not bad, "\n".join(bad)


def test_every_expansion_is_word_for_word():
    bad = []
    for name, text in text_files():
        for mo in re.finditer(r"platform\s+for\s+research", text, re.I):
            if text[mo.start():mo.start() + len(B.EXPANSION)] != B.EXPANSION:
                bad.append(f"{name}:{text.count(chr(10), 0, mo.start()) + 1}: "
                           f"{text[mo.start():mo.start() + len(B.EXPANSION) + 10]!r}")
    assert not bad, "\n".join(bad)


@pytest.mark.parametrize("rel", ["pyproject.toml", "web/index.html", "web/public/about.html", "web/package.json",
                                 "server/Dockerfile", "web/Dockerfile", "docs/CORE_PACKAGE.md", "docs/WEB_PLATFORM.md",
                                 "docs/RENAME_PRAYOGA.md", "THIRD_PARTY_NOTICES.md"])
def test_the_descriptions_carry_it(rel):
    assert B.EXPANSION in read(rel.replace("/", os.sep))


def test_pyproject_description_is_plain():
    m = re.search(r'^description = "([^"]*)"', read("pyproject.toml"), re.M)
    assert m and f"PRAYOGA ({B.EXPANSION})" in m.group(1)


def test_image_labels():
    for rel, n in (("server/Dockerfile", 2), ("web/Dockerfile", 1)):
        labels = re.findall(r'org\.opencontainers\.image\.description="([^"]*)"', read(rel))
        assert labels == [f"PRAYOGA ({B.EXPANSION})"] * n, (rel, labels)


def test_about_page_marks_from_the_json():
    html = read(os.path.join("web", "public", "about.html"))
    assert f'id="expansion">{B.EXPANSION}</p>' in html            # plain without the script
    assert 'fetch("/branding.json")' in html


def test_marked_html():
    h = B.marked_html("#123456")
    assert re.sub(r"<[^>]+>", "", h) == B.EXPANSION
    assert re.findall(r"<span[^>]*>([^<]*)</span>", h) == ["P", "R", "A", "Yo", "G", "A"]
