# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The D-3 formation energy pilot (tools/dft_pilot/run_formation.py): its cases and a dry run on a test site (no D-2
runs there: each case says what is missing; without the D-2 project the pilot stops)."""
import importlib.util
import os

import pytest

from conftest import ROOT
from test_dft_web import advanced, qe  # noqa: F401,F811  (fixtures)

PILOT = os.path.join(ROOT, "tools", "dft_pilot", "run_formation.py")


def _pilot():
    spec = importlib.util.spec_from_file_location("run_formation", PILOT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_dry_run(qe, client, advanced, capsys):
    from prayoga_server.main import app
    P = _pilot()
    assert list(P.CASES) == ["si_v", "mos2_vs"]
    email = client.get("/api/me", headers=advanced).json()["email"]
    with pytest.raises(SystemExit):                       # no D-2 project yet
        P.main(["--user", email, "--dry-run"], app=app)
    client.post("/api/projects", headers=advanced, json={"product": "dft", "name": "D-2 defect states"})
    assert P.main(["--user", email, "--dry-run", "--charges=-1,1,2"], app=app) == 0
    out = capsys.readouterr().out
    assert "no d2_si_v run in the project" in out and "no d2_mos2_vs run in the project" in out
    with pytest.raises(SystemExit):
        P.main(["--user", email, "--only", "nope"], app=app)
    with pytest.raises(SystemExit):
        P.main(["--user", email, "--charges", "a"], app=app)
