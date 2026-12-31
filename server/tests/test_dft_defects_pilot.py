# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The D-1 defects pilot (tools/dft_pilot/run_defects.py) against a test site with the stand-in pw.x / projwfc.x: its
host structures are the expected crystals, the checks of a relaxation, and C on a B site of hBN built, checked and
checked (the stand-in library has no Si, Ga, As, Mo or S files: those stop at the build; the stand-in pw.x's hBN
results do not fit a 32-atom cell, so the runs themselves are tested in test_dft_defects.py)."""
import importlib.util
import os

import pytest

from conftest import ROOT
from test_dft_web import advanced, qe  # noqa: F401,F811  (fixtures)

PILOT = os.path.join(ROOT, "tools", "dft_pilot", "run_defects.py")


def _pilot():
    spec = importlib.util.spec_from_file_location("run_defects", PILOT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_hosts_and_judge():
    pytest.importorskip("pymatgen")
    from pymatgen.core import Structure
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer
    P = _pilot()
    assert [d["id"] for d in P.DEFECTS] == ["si_v", "gaas_asga", "hbn_cb", "mos2_vs"]
    sg = {d["id"]: SpacegroupAnalyzer(Structure.from_str(d["host"], fmt="poscar"), symprec=0.01).get_space_group_number()
          for d in P.DEFECTS if d.get("host")}
    assert sg == {"si_v": 227, "gaas_asga": 216, "hbn_cb": 187, "mos2_vs": 187}
    d = P.DEFECTS[0]
    good = {"qe": {"relax": {"converged": True, "bfgs_steps": 9, "energy_change_eV": -0.4, "max_displacement_A": 0.2}}}
    assert P.judge(d, good)[0]
    bad = {"qe": {"relax": {"converged": False, "bfgs_steps": 50, "energy_change_eV": -0.4, "max_displacement_A": 1.2}}}
    ok, text = P.judge(d, bad)
    assert not ok and "NOT converged" in text and "largest move 1.200" in text
    assert not P.judge(d, {"qe": {}})[0]


def test_dry_run(qe, client, advanced, capsys):
    from prayoga_server.main import app
    P = _pilot()
    email = client.get("/api/me", headers=advanced).json()["email"]
    assert P.main(["--user", email, "--dry-run", "--poll", "0.2"], app=app) == 0
    out = capsys.readouterr().out
    assert "| hBN: C on a B site (C_B, 32 atoms) |" in out and "checked" in out
    assert "Si vacancy" in out and ("error" in out or "check failed" in out)        # no Si file in the test library
    assert any(p["name"] == "D-1 defects" for p in client.get("/api/projects", headers=advanced).json())
    with pytest.raises(SystemExit):
        P.main(["--user", email, "--only", "nope"], app=app)
