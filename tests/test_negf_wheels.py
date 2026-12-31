# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The NEGF wheel build (.github/workflows/negf-wheels.yml; negf/README.md "Installing Kwant 1.5.0") stays consistent: the workflow and its copy agree, the
scripts it calls exist, the Kwant source patching still applies, and an installed Kwant passes the smoke test."""
import importlib.util
import os
import subprocess
import sys

import pytest

import _paths

ROOT = _paths.ROOT
WF = os.path.join(ROOT, ".github", "workflows", "negf-wheels.yml")
WF_COPY = os.path.join(ROOT, "packaging", "github-workflow-negf-wheels.yml")
SCRIPTS = os.path.join(ROOT, "packaging", "negf_wheels")


def _read(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read().replace("\r\n", "\n")


def test_workflow_copy_is_identical():
    assert _read(WF) == _read(WF_COPY)


def test_workflow_calls_existing_scripts():
    text = _read(WF)
    for script in ("prepare_sources.py", "mumps_env.py", "smoke_test.py"):
        assert f"packaging/negf_wheels/{script}" in text
        assert os.path.isfile(os.path.join(SCRIPTS, script))
    yaml = pytest.importorskip("yaml")
    jobs = yaml.safe_load(text)["jobs"]
    assert set(jobs) == {"plan", "wheels", "release"}


def _prepare():
    spec = importlib.util.spec_from_file_location("prepare_sources", os.path.join(SCRIPTS, "prepare_sources.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_source_pins_match_the_workflow():
    mod = _prepare()
    text = _read(WF)
    for name, (version, digest) in mod.SOURCES.items():
        assert f"build/negf-src/{name}-{version}" in text
        assert len(digest) == 64


def test_kwant_patching_applies(tmp_path):
    """The two build changes apply to a setup.py with Kwant 1.5.0's line (no download needed)."""
    mod = _prepare()
    src = tmp_path / "kwant-1.5.0"
    src.mkdir()
    (src / "setup.py").write_text("x = 1\n    else:\n        cythonize = version_is_from_git\n")
    done = mod.patch_kwant(src, tmp_path / "no-patches")
    assert "cythonize = True" in (src / "setup.py").read_text()
    assert 'numpy>=2.0' in (src / "pyproject.toml").read_text()
    assert len(done) == 2


def test_installed_kwant_passes_smoke_test():
    pytest.importorskip("kwant")
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "smoke_test.py")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "OK" in r.stdout


def test_downloads_survive_a_dropped_connection(tmp_path):
    """A broken pipe or reset while fetching the sources (seen in a Docker build on GitHub) is tried again, with
    longer waits; after the last attempt the script stops with the reason. No partial file is left behind."""
    mod = _prepare()
    calls, waits = [], []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise BrokenPipeError(32, "Broken pipe")
        return "ok"
    assert mod.with_retries("sources", flaky, sleep=waits.append) == "ok"
    assert (len(calls), waits) == (3, [5.0, 10.0])

    def reset():
        raise ConnectionResetError("reset by peer")
    with pytest.raises(SystemExit, match="failed 2 times.*ConnectionResetError"):
        mod.with_retries("sources", reset, attempts=2, sleep=waits.append)
    dest = tmp_path / "x.tar.gz"
    with pytest.raises(OSError):
        mod.download("http://127.0.0.1:9/nothing.tar.gz", dest)              # nothing listens on port 9
    assert not dest.exists() and not (tmp_path / "x.tar.gz.part").exists()
