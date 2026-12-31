# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""server/constraints.txt is a full lock of the server image (tools/release/lock.py): well formed, consistent with
what pyproject.toml and wbdriver/pyproject.toml ask for, and the image check finds what it should. The comparison with
the real image's pip freeze runs in CI after the image is built (.github/workflows/slow.yml, release.yml)."""
import importlib.util
import os
import tomllib

import pytest

import _paths

ROOT = _paths.ROOT
spec = importlib.util.spec_from_file_location("prayoga_release_lock", os.path.join(ROOT, "tools", "release", "lock.py"))
L = importlib.util.module_from_spec(spec)
spec.loader.exec_module(L)


def _text():
    with open(L.LOCK, encoding="utf-8") as fh:
        return fh.read()


def test_lock_is_well_formed():
    _, lock, extra = L.sections(_text())
    pins = [ln for ln in lock if ln.strip()]
    assert len(pins) > 50 and all(L.LINE.match(ln) and "==" in ln for ln in pins), pins[:5]
    names = [L.norm(L.LINE.match(ln).group(1)) for ln in pins + [x for x in extra if L.LINE.match(x)]]
    assert len(names) == len(set(names)), "a package is pinned twice"
    assert pins == sorted(pins, key=lambda ln: L.norm(L.LINE.match(ln).group(1)))
    assert not set(names) & L.EXEMPT
    assert "tzdata" in names and "tzdata" not in L.parse(lock)            # kept, but not in the image
    assert "ray" not in names                                             # the ray-era pins were dropped (7 Dec)


def test_lock_satisfies_the_requirements():
    """Each requirement of prayoga-core, prayoga-wb and the server that the lock pins is met by the pinned version."""
    pytest.importorskip("packaging")
    from packaging.requirements import Requirement
    lock = L.parse(L.sections(_text())[1])
    reqs = []
    for rel in ("pyproject.toml", "wbdriver/pyproject.toml"):
        with open(os.path.join(ROOT, rel), "rb") as fh:
            reqs += tomllib.load(fh)["project"]["dependencies"]
    with open(os.path.join(ROOT, "server", "requirements.txt"), encoding="utf-8") as fh:
        reqs += [ln.split("#")[0].strip() for ln in fh if ln.split("#")[0].strip()]
    bad, checked = [], 0
    for r in map(Requirement, reqs):
        key = L.norm(r.name)
        if key in L.EXEMPT:
            continue
        assert key in lock, f"{r.name} is required but not in the lock"
        checked += 1
        if not r.specifier.contains(lock[key][1], prereleases=True):
            bad.append(f"{r} but the lock pins {lock[key][1]}")
    assert not bad and checked > 20, bad


def test_check_and_write(tmp_path):
    lock = tmp_path / "constraints.txt"
    lock.write_text(f"# head\n{L.BEGIN}\nnumpy==2.0.0\nscipy==1.0\n{L.EXTRA}\nray==2.48.0\n", encoding="utf-8")
    freeze = L.parse(["numpy==2.0.0", "SciPy==1.1", "requests==2.0", "prayoga-core @ file:///src", "pip==24.0",
                      "kwant @ file:///tmp/kwant-wheels/kwant-1.5.0-cp311-cp311-linux_x86_64.whl", "odd @ file:///x"])
    problems, notes = L.compare(freeze, lock.read_text())
    assert problems == ["odd is installed from a URL or a folder, not from the index",
                        "requests==2.0 is installed but not pinned", "SciPy is 1.1 in the image, the lock pins 1.0"]
    assert notes == ["ray==2.48.0 (not in the image)"]
    new = L.write(freeze, lock.read_text())
    assert new == f"# head\n{L.BEGIN}\nnumpy==2.0.0\nrequests==2.0\nSciPy==1.1\n{L.EXTRA}\nray==2.48.0\n"
    assert L.compare({k: v for k, v in freeze.items() if k != "odd"}, new) == ([], notes)
    assert L.compare(L.parse(["numpy==2.0.0"]), new)[0] == ["requests==2.0 is pinned in the lock but not installed",
                                                           "SciPy==1.1 is pinned in the lock but not installed"]
