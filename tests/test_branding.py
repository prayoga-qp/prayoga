# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The PRAYOGA logo and icons (tools/branding/make_icons.py): one 1024 px logo, its sizes, the icons of the web pages,
and the wordmark font's licence in the notices."""
import os

import pytest

import _paths

PIL = pytest.importorskip("PIL.Image")
R = _paths.ROOT


def path(*p):
    return os.path.join(R, *p)


def test_logo_and_its_copies():
    assert PIL.open(path("logo.png")).size == (1024, 1024)
    assert PIL.open(path("web", "public", "logo.png")).size == (256, 256)
    assert PIL.open(path("web", "public", "apple-touch-icon.png")).size == (180, 180)
    assert PIL.open(path("web", "public", "favicon-32.png")).size == (32, 32)


def test_icon_file():
    have = {w for w, h in PIL.open(path("web", "public", "favicon.ico")).info["sizes"]}
    assert {16, 32, 48} <= have


def test_pages_use_them():
    for page in (("web", "index.html"), ("web", "public", "about.html")):
        text = open(path(*page), encoding="utf-8").read()
        assert "favicon.ico" in text and "apple-touch-icon.png" in text


def test_wordmark_font_licence():
    text = open(path("THIRD_PARTY_NOTICES.md"), encoding="utf-8").read()
    assert "Cinzel" in text and "SIL OPEN FONT LICENSE Version 1.1" in text
