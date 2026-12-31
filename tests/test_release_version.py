# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""One version in every place that declares one (tools/release/version.py; docs/RELEASING.md)."""
import importlib.util
import os
import shutil

import pytest

import _paths

ROOT = _paths.ROOT


def _load():
    spec = importlib.util.spec_from_file_location("prayoga_release_version",
                                                  os.path.join(ROOT, "tools", "release", "version.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_one_version_everywhere():
    V = _load()
    version = V.check()
    assert V.PEP440.match(version), version
    assert {rel for rel, _, _ in V.found()} >= {"pyproject.toml", "packaging/meta-prayoga/pyproject.toml",
                                                "wbdriver/pyproject.toml", "web/package.json",
                                                "core/prayoga_core/__init__.py", "wbdriver/prayoga_wb/__init__.py"}


def test_prayoga_core_reports_the_version():
    """prayoga_core.__version__ (the checkout's: _paths puts core/ first) is the one version; prayoga_wb's is one of
    the places check() reads, and the smoke test checks both in an installed release."""
    import prayoga_core
    assert os.path.dirname(prayoga_core.__file__) == os.path.join(ROOT, "core", "prayoga_core")
    assert prayoga_core.__version__ == _load().check()


def test_npm_form():
    V = _load()
    assert [V.npm(v) for v in ("1.0.0", "1.0.0rc1", "1.0.0.dev0", "1.1.0b2")] == \
        ["1.0.0", "1.0.0-rc.1", "1.0.0-dev.0", "1.1.0-b.2"]
    with pytest.raises(ValueError):
        V.npm("1.0")


def test_set_and_tag_check(tmp_path):
    V = _load()
    for rel in {rel for rel, _, _ in V.PLACES}:
        os.makedirs(tmp_path / os.path.dirname(rel), exist_ok=True)
        shutil.copy(os.path.join(ROOT, rel), tmp_path / rel)
    old = V.ROOT
    try:
        V.ROOT = str(tmp_path)
        assert V.set_version("2.3.4rc5") == "2.3.4rc5"
        assert V.check("v2.3.4rc5") == "2.3.4rc5"
        assert '"prayoga-core==2.3.4rc5"' in (tmp_path / "packaging/meta-prayoga/pyproject.toml").read_text()
        assert '__version__ = "2.3.4rc5"' in (tmp_path / "core/prayoga_core/__init__.py").read_text()
        assert (tmp_path / "web/package.json").read_text().count('"version": "2.3.4-rc.5"') == 1
        with pytest.raises(SystemExit, match="not the version in the files"):
            V.check("v2.3.4")
        p = tmp_path / "tb/prayoga_tb/__init__.py"
        p.write_text(p.read_text().replace('"2.3.4rc5"', '"2.3.3"'))
        with pytest.raises(SystemExit, match="disagree"):
            V.check()
    finally:
        V.ROOT = old
