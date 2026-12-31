# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The G-6 pilot script (tools/dft_pilot/run_pilot.py) against a test site with the stand-in pw.x / projwfc.x: its
structures are the expected crystals, the checks of a result against the references, and a run of two materials
(diamond runs - the stand-in gives hBN's bands, so its check fails as it should -; NiO gets its antiferromagnetic
moments and DFT+U, then stops at the checks: the stand-in library has no Ni file); the report is saved in the
project, and a second call does not run diamond again."""
import importlib.util
import os

import pytest

from conftest import ROOT
from test_dft_web import advanced, posix_programs, project, qe  # noqa: F401,F811  (fixtures)

PILOT = os.path.join(ROOT, "tools", "dft_pilot", "run_pilot.py")


def _pilot():
    spec = importlib.util.spec_from_file_location("run_pilot", PILOT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_structures_are_the_expected_crystals():
    pytest.importorskip("pymatgen")
    from pymatgen.core import Structure
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer
    P = _pilot()
    assert len(P.MATERIALS) == 10 and len({m["id"] for m in P.MATERIALS}) == 10
    for m in P.MATERIALS:
        st = Structure.from_str(m["poscar"], fmt="poscar")
        assert min(st.distance_matrix[i][j] for i in range(len(st)) for j in range(len(st)) if i != j) > 1.4 \
            if len(st) > 1 else True, m["id"]
        sg = SpacegroupAnalyzer(st, symprec=0.01).get_space_group_number()
        assert sg == (m["spacegroup"] or 225), (m["id"], sg)          # NiO's AFM cell is rock salt without moments
    nio = Structure.from_str(P.NIO, fmt="poscar")
    assert len(nio) == 4 and abs(nio.volume - 4.177 ** 3 / 2) < 1e-3


def test_judge():
    P = _pilot()
    by = {m["id"]: m for m in P.MATERIALS}
    assert P.judge(by["si"], {"gap_eV": 0.57, "gap_direct": False})[0]
    ok, text = P.judge(by["si"], {"gap_eV": 0.57, "gap_direct": True})
    assert not ok and "expected the other" in text
    assert not P.judge(by["mgo"], {"gap_eV": 3.0, "gap_direct": True})[0]
    assert P.judge(by["cu"], {"gap_eV": 0.0, "band_overlap": True})[0]
    assert not P.judge(by["cu"], {"gap_eV": 1.0, "band_overlap": False})[0]
    assert P.judge(by["fe"], {"gap_eV": 0.0, "band_overlap": True, "total_magnetization": 2.25})[0]
    assert P.judge(by["nio"], {"gap_eV": 3.1, "site_moments": [1.68, -1.68, 0.0, 0.0], "total_magnetization": 0.0})[0]
    ok, text = P.judge(by["nio"], {"gap_eV": 3.1, "site_moments": [1.68, 1.68, 0, 0], "total_magnetization": 3.4})
    assert not ok and "net 3.40" in text
    assert P.judge(by["nio"], {"gap_eV": 3.1, "absolute_magnetization": 3.5, "total_magnetization": 0.01})[0]


@posix_programs
def test_pilot_run(qe, app, client, advanced, capsys, monkeypatch):
    import prayoga_dft.qe as Q
    P = _pilot()
    prepare = P.prepare

    def hbn_path(api, m, args, pid):                     # the stand-in pw.x gives hBN's 129 k-points
        recipe, check, notes = prepare(api, m, args, pid)
        recipe["bands"]["path"] = Q.load_template("hbn")["bands"]["path"]
        return recipe, api.call("POST", "/dft/check", {"recipe": recipe, "project_id": pid}), notes
    monkeypatch.setattr(P, "prepare", hbn_path)
    assert P.main(["--user", "alice@example.org", "--only", "c,nio", "--poll", "0.05"], app=app) == 0
    out = capsys.readouterr().out
    assert "# G-6 pilot" in out and "| C (diamond) |" in out and "check failed" in out
    assert "gap 4.67" in out                                       # the stand-in's hBN bands: CHECK, not OK
    projects = [p for p in client.get("/api/projects", headers=advanced).json() if p["name"] == "G-6 pilot"]
    assert len(projects) == 1
    pid = projects[0]["id"]
    runs = client.get(f"/api/dft/projects/{pid}/runs", headers=advanced).json()
    assert [r["seed"] for r in runs] == ["g6_c"]
    run = client.get(f"/api/jobs/{runs[0]['job_id']}", headers=advanced).json()
    assert run["result"]["qe"]["recipe"] == "C (diamond)"          # the material, no "G-6 pilot: " prefix
    files = [f["name"] for f in client.get(f"/api/projects/{pid}", headers=advanced).json()["files"]]
    assert any(n.startswith("g6_pilot_report_") for n in files) and any(n.startswith("g6_pilot_results_") for n in files)
    # NiO: the moments split Ni into Ni1 (+) and Ni2 (-), U from the suggestions; the stand-in library has no Ni
    assert "no Ni file" in out or "Ni1" in out
    # again: diamond is not run again
    assert P.main(["--user", "alice@example.org", "--only", "c", "--no-save", "--poll", "0.05"], app=app) == 0
    assert len(client.get(f"/api/dft/projects/{pid}/runs", headers=advanced).json()) == 1
    # a dry run only checks
    P.main(["--user", "alice@example.org", "--only", "c", "--dry-run"], app=app)
    assert "| checked" in capsys.readouterr().out


def test_pilot_needs_the_advanced_plan(qe, app, client, alice):
    P = _pilot()
    with pytest.raises(SystemExit) as e:
        P.main(["--user", "nobody@example.org"], app=app)
    assert "log in once" in str(e.value)
    client.get("/api/me", headers=alice)
    with pytest.raises(SystemExit) as e:
        P.main(["--user", "alice@example.org", "--only", "c"], app=app)
    assert "may not run Quantum ESPRESSO" in str(e.value)
