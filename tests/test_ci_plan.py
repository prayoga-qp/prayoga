# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The CI layout (21 Dec 2026): fast checks on every push (tests.yml), slow ones on pull requests to main / nightly /
by hand (slow.yml, qe-image.yml), a newer push cancelling the older run, and the paths a push changed deciding which
fast jobs run (.github/scripts/ci_plan.py)."""
import importlib.util
import os

import yaml

import _paths

ROOT = _paths.ROOT
WF = os.path.join(ROOT, ".github", "workflows")


def _plan_module():
    spec = importlib.util.spec_from_file_location("ci_plan", os.path.join(ROOT, ".github", "scripts", "ci_plan.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _wf(name):
    with open(os.path.join(WF, name), encoding="utf-8") as fh:
        w = yaml.safe_load(fh)
    w["on"] = w.get("on", w.get(True))           # YAML 1.1 reads the key "on" as True
    return w


def test_paths_decide_the_fast_jobs():
    plan = _plan_module().plan
    run = lambda files: {k: v for k, v in plan(files).items() if k != "why"}       # noqa: E731
    assert run(["web/src/pages/dft/QeCalculation.tsx"]) == {"web": True, "root": False, "server": False}
    assert run(["docs/guide/DFT.md", "README.md"]) == {"web": False, "root": True, "server": False}
    assert run(["dft/prayoga_dft/qe_run.py"]) == {"web": False, "root": True, "server": True}
    assert run(["web/public/about.html"]) == {"web": True, "root": True, "server": False}   # root tests read it
    assert run(["server/prayoga_server/api/dft.py", "web/src/lib/qe.ts"]) == {"web": True, "root": True, "server": True}
    assert run([".github/workflows/tests.yml"]) == {"web": True, "root": True, "server": True}
    assert run([]) == {"web": True, "root": True, "server": True}                         # nothing known: all


def test_fast_on_every_push_slow_on_pull_requests_nightly_and_by_hand():
    fast = _wf("tests.yml")
    assert "push" in fast["on"] and "pull_request" not in fast["on"]
    assert fast["concurrency"]["cancel-in-progress"] is True and "github.ref" in fast["concurrency"]["group"]
    assert {j for j in fast["jobs"]} == {"plan", "test", "server", "web", "tested"}
    text = open(os.path.join(WF, "tests.yml"), encoding="utf-8").read()
    assert "docker build" not in text and "build-push-action" not in text and "windows" not in text   # slow: elsewhere
    assert "./.github/actions/server-setup" in text and "cache: npm" in text and "cache: pip" in text
    setup = open(os.path.join(os.path.dirname(WF), "actions", "server-setup", "action.yml"), encoding="utf-8").read()
    assert "actions/cache@v4" in setup and "kwant-wheels" in setup and "cache: pip" in setup   # shared with slow.yml
    # in parallel; the web platform's long tests (marked slow) only in slow.yml, and every one of them there
    assert text.count("pytest -q -n auto") == 2 and '-m "not slow"' in text
    assert "-m slow" in open(os.path.join(WF, "slow.yml"), encoding="utf-8").read()
    assert "slow:" in open(os.path.join(os.path.dirname(os.path.dirname(WF)), "pyproject.toml"), encoding="utf-8").read()
    for name in ("slow.yml", "qe-image.yml"):
        w = _wf(name)
        assert w["on"]["pull_request"]["branches"] == ["main"] and "schedule" in w["on"] and "workflow_dispatch" in w["on"]
        assert w["concurrency"]["cancel-in-progress"] is True
    assert "paths" in _wf("qe-image.yml")["on"]["pull_request"]
    slow = open(os.path.join(WF, "slow.yml"), encoding="utf-8").read()
    assert "windows-latest" in slow and "lock.py check" in slow and "cache-from: type=gha" in slow
    assert "qe-worker-image" not in _wf("qe.yml")["jobs"]
