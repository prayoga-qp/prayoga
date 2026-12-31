# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The D-2 defect states pilot (tools/dft_pilot/run_defect_states.py) against a test site with the stand-in pw.x: its
cases, the judging of the levels, and a dry run (hBN C_B with spins and its host reference built and checked; the
stand-in library has no Si, Mo or S files: those stop at the build)."""
import importlib.util
import os

import pytest

from conftest import ROOT
from test_dft_web import advanced, qe  # noqa: F401,F811  (fixtures)

PILOT = os.path.join(ROOT, "tools", "dft_pilot", "run_defect_states.py")


def _pilot():
    spec = importlib.util.spec_from_file_location("run_defect_states", PILOT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def lv(**k):
    base = {"gap_eV": 4.0, "shift_eV": 0.1, "edges_from": "host reference", "levels": [], "moments": {}, "warnings": []}
    return dict(base, **k)


def level(ch, e, occ, el="C", loc=0.7):
    return {"band": 65, "channel": ch, "energy_eV": e, "occupation": occ, "localisation": loc, "where": "gap",
            "character": [{"element": el, "l": "p", "share": 0.6}]}


def test_cases_and_judge():
    P = _pilot()
    assert [c["id"] for c in P.CASES] == ["hbn_cb", "si_v", "mos2_vs", "si_v_jt"]
    c = P.CASES[0]
    good = lv(levels=[level("up", 1.0, 1.0), level("down", 2.0, 0.0)], moments={"total": 1.0, "region": 0.7})
    ok, text = P.judge(c, good, {})
    assert ok and "moment 1.00 uB" in " ".join(text)
    assert not P.judge(c, lv(levels=[level("up", 1.0, 1.0)], moments={"total": 1.0}), {})[0]       # no empty down level
    assert not P.judge(c, dict(good, moments={"total": 0.0}), {})[0]
    mos2 = P.CASES[2]
    assert P.judge(mos2, lv(levels=[level("all", 3.0, 0.0, "Mo")]), {})[0]
    assert not P.judge(mos2, lv(levels=[level("all", 3.0, 1.0, "Mo")]), {})[0]
    jt = P.CASES[3]
    res = {"qe": {"relax": {"max_displacement_A": 0.3}}}
    assert P.judge(jt, lv(levels=[level("all", 0.1, 1.0, "Si")]), res)[0]
    assert not P.judge(jt, lv(levels=[level("all", 0.1, 1.0, "Si")]), {"qe": {"relax": {"max_displacement_A": 0.01}}})[0]


def test_dry_run(qe, client, advanced, capsys):
    from prayoga_server.main import app
    P = _pilot()
    email = client.get("/api/me", headers=advanced).json()["email"]
    assert P.main(["--user", email, "--dry-run", "--poll", "0.2"], app=app) == 0
    out = capsys.readouterr().out
    assert "| hBN: C_B, spin-polarised (32 atoms) | - | - | - | checked |" in out
    assert "Si: V_Si (63 atoms)" in out and "error" in out
    assert "symmetry broken" not in out                                       # the optional case only when named
    assert any(p["name"] == "D-2 defect states" for p in client.get("/api/projects", headers=advanced).json())
    with pytest.raises(SystemExit):
        P.main(["--user", email, "--only", "nope"], app=app)
