# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""PRAYOGA pins SKFitter 1.1.5 (AGPL-3.0-or-later since 1.1.4; 1.1.5 published 10 Dec 2026) everywhere it names
it, so the whole is AGPL-3.0-or-later; the installed
SKFitter has the public workflow functions that replaced WORKAROUND S8 / S9."""
import os
import re

import pytest

import _paths

ROOT = _paths.ROOT
TAG, COMMIT, VERSION = "v1.1.5", "d30c57f", "1.1.5"


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def test_one_pin_everywhere():
    py = _read("pyproject.toml")
    pins = re.findall(r'"skfitter([=<>~!][^"]*)"', py)
    assert pins == [f"=={VERSION}"] and f"{TAG} = commit {COMMIT}" in py      # from PyPI, pinned exactly
    assert "git+" not in py                                                  # PyPI refuses a git dependency
    docker = _read("server", "Dockerfile")
    assert f"tag {TAG} = commit {COMMIT}" in docker and not re.search(r"apt-get install[^\n]*\bgit\b", docker)
    assert (f"SKFitter {VERSION} | AGPL-3.0-or-later | https://pypi.org/project/skfitter/{VERSION}/ (source: "
            f"https://github.com/sundeep-kapila/skfitter, tag {TAG})") in _read("deploy", "notices", "server.md")
    lic = _read("docs", "LICENSES.md")
    assert f"| SKFitter {VERSION} | AGPL-3.0-or-later |" in lic and "the whole is AGPL-3.0-or-later" in lic
    for doc in (("README.md",), ("docs", "CORE_PACKAGE.md"), ("docs", "SKFITTER_WEB.md")):
        text = _read(*doc)
        assert "SKFitter, a dependency, is AGPL-3.0-only" not in text and "skfitter@v1" not in text, doc


def test_the_installed_skfitter_has_the_public_workflow():
    skfitter = pytest.importorskip("skfitter")
    major_minor_patch = tuple(int(x) for x in skfitter.__version__.split(".")[:3])
    if major_minor_patch < (1, 1, 4):
        pytest.skip(f"SKFitter {skfitter.__version__} installed (the pin is {TAG})")
    import skfitter.formats  # noqa: F401
    import skfitter.wannier as SW
    import skfitter.workflow as W
    for name in ("fit_report", "suggest", "spin_bands", "confidence", "at_bounds"):
        assert callable(getattr(W, name)), name
    assert callable(SW.periodic_mesh) and callable(SW.default_mesh)
