# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Defects in the DFT module (D-1) on the server: the host's sites, empty places and supercells; the defect supercell
recipe with the library's file for a new element and the relaxation; the checks with the Advanced plan's 128 atoms;
and a run with a relaxation (stand-in pw.x, tests/fake_qe.py): the relaxed structure in the result, its file, the
run zip, the runs list and the comparison."""
import io
import os
import sys
import zipfile

import pytest

from conftest import ROOT

TESTS = os.path.join(ROOT, "tests")
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)
from test_dft_web import HBN, advanced, project, qe, submit  # noqa: E402,F401  (fixtures)

pytestmark = [pytest.mark.skipif(not os.path.isfile(os.path.join(HBN, "qe_bands.xml")), reason="no hBN example data"),
              pytest.mark.skipif(os.name != "posix", reason="stand-in programs need a POSIX shell")]


def hbn(client, h):
    return client.get("/api/dft/templates/hbn", headers=h).json()["recipe"]


def test_sites_and_build(qe, client, advanced):
    h = advanced
    r = hbn(client, h)
    s = client.post("/api/dft/defects/sites", headers=h, json={"recipe": r})
    assert s.status_code == 200, s.text
    s = s.json()
    assert [c["species"] for c in s["sites"]["classes"]] == ["B", "N"]
    assert s["interstitials"][0]["neighbours"] == {"B": 3, "N": 3}
    rec = s["supercells"]["recommended"]
    assert (rec["atoms"], rec["matrix"]) == (32, [[4, 0, 0], [0, 4, 0], [0, 0, 1]])
    assert s["supercells"]["max_atoms"] == 128 and s["supercells"]["dimensionality"] == "2D"
    assert client.post("/api/dft/defects/sites", headers=h, json={"recipe": r, "min_distance": 50}).status_code == 422

    b = client.post("/api/dft/defects/build", headers=h, json={
        "recipe": r, "matrix": rec["matrix"], "operations": [{"kind": "substitution", "site": 1, "element": "C"}],
        "relax": {"free_radius": 4.0}})
    assert b.status_code == 200, b.text
    b = b.json()
    d = b["recipe"]
    assert d["species"]["C"] == {"pseudo": "C.pbe-n-kjpaw_psl.1.0.0.UPF"} and d["defect"]["label"] == "C_B"
    assert d["relax"] == {"free_radius": 4.0, "center": [0.5, 0.5, 0.0]}
    assert b["defect"]["atoms_total"] == 32 and b["notes"][0].startswith("C_B: 32 atoms")
    chk = client.post("/api/dft/check", headers=h, json={"recipe": d}).json()
    assert chk["ok"], [i for i in chk["issues"] if i["level"] == "error"]
    assert "relax.in" in chk["inputs"] and "calculation = 'relax'" in chk["inputs"]["relax.in"]
    assert chk["estimate"]["relax_steps"] and chk["estimate"]["atoms"] == 32
    assert any(i["code"] == "relax.atoms" for i in chk["issues"])

    # what cannot be done says why
    bad = client.post("/api/dft/defects/build", headers=h, json={"recipe": r, "matrix": [2, 2, 1],
                                                                 "operations": [{"kind": "vacancy", "site": 7}]})
    assert bad.status_code == 422 and "the host has 2 atoms" in bad.json()["detail"]
    assert client.post("/api/dft/defects/build", headers=h, json={"recipe": r, "matrix": [2, 2, 1]}).status_code == 422
    again = client.post("/api/dft/defects/build", headers=h, json={"recipe": d, "matrix": [1, 1, 1],
                                                                   "operations": [{"kind": "vacancy", "site": 1}]})
    assert again.status_code == 422 and "already a defect supercell" in again.json()["detail"]


def test_atom_limits(qe, client, advanced, alice, admin):
    r = hbn(client, advanced)
    big = client.post("/api/dft/defects/build", headers=advanced, json={
        "recipe": r, "matrix": [9, 9, 1], "operations": [{"kind": "vacancy", "site": 1}]}).json()["recipe"]
    assert len(big["structure"]["atoms"]) == 161
    chk = client.post("/api/dft/check", headers=advanced, json={"recipe": big}).json()
    assert any(i["code"] == "limit.max_atoms" and "(128)" in i["message"] for i in chk["issues"])
    st = client.get("/api/dft", headers=advanced).json()
    assert st["limits"]["dft.max_atoms"]["value"] == 128


def test_run_with_relaxation(qe, client, advanced):
    h = advanced
    pid = project(client, h)
    r = hbn(client, h)
    r["relax"] = {"fixed": [1]}
    job = submit(client, h, pid, {"recipe": r, "seed": "rel"}).json()
    assert job.get("status") == "succeeded", (job.get("error"), job.get("log", "")[-2000:])
    res = job["result"]
    rel = res["qe"]["relax"]
    assert rel["converged"] and rel["bfgs_steps"] == 3 and rel["fixed_atoms"] == 1
    assert rel["displacements"][0]["atom"] == 2 and rel["all_displacements_A"][0] == 0.0
    assert res["qe"]["steps"]["relax"]["bfgs_steps"] == 3
    relaxed = res["relaxed_recipe"]
    assert "relax" not in relaxed and abs(relaxed["structure"]["atoms"][1][1] - 0.669666666667) < 1e-8
    f = client.get(f"/api/files/{res['qe_files']['qe_relaxed.yaml']}/download", headers=h)
    assert f.status_code == 200 and b"0.669666666" in f.content
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{res['qe_files']['qe_run.zip']}/download",
                                              headers=h).content))
    assert {"relax.in", "relax.out", "qe_relaxed.yaml", "scf.in"} <= set(z.namelist())
    assert "0.6696666667" in z.read("scf.in").decode()
    runs = client.get(f"/api/dft/projects/{pid}/runs", headers=h).json()
    plain = submit(client, h, pid, {"template": "hbn", "seed": "plain"}).json()
    assert plain["status"] == "succeeded"
    c = client.post("/api/dft/compare", headers=h, json={"job_ids": [job["id"], plain["id"]]}).json()
    row = {x["key"]: x for x in c["rows"]}["relax"]
    assert row["differs"] and row["values"][0].startswith("3 steps") and row["values"][1] == "-"
    assert runs[0]["job_id"] == job["id"]


def test_advanced_plan_moves_to_128_atoms(env, client, advanced):
    """A site set up before D-1 has Advanced at 40 atoms: seed_plans raises it to 128; an admin's other value stays."""
    from prayoga_server.db import session_factory
    from prayoga_server.entitlements import seed_plans
    from prayoga_server.models import Plan
    with session_factory()() as s:
        adv = s.query(Plan).filter_by(key="advanced").one()
        adv.limits = {**adv.limits, "dft.max_atoms": 40}
        s.commit()
        seed_plans(s)
        assert s.query(Plan).filter_by(key="advanced").one().limits["dft.max_atoms"] == 128
        adv = s.query(Plan).filter_by(key="advanced").one()
        adv.limits = {**adv.limits, "dft.max_atoms": 60}
        s.commit()
        seed_plans(s)
        assert s.query(Plan).filter_by(key="advanced").one().limits["dft.max_atoms"] == 60


def test_d2_build_spin_distort_and_reference(qe, client, advanced):
    h = advanced
    r = hbn(client, h)
    b = client.post("/api/dft/defects/build", headers=h, json={
        "recipe": r, "matrix": [4, 4, 1], "operations": [{"kind": "vacancy", "site": 2}], "relax": {},
        "spin": {"moment": 1}, "distort": {"amplitude": 0.1}})
    assert b.status_code == 200, b.text
    b = b.json()
    d = b["recipe"]
    assert d["spin"] == "collinear" and d["species"]["B1"]["starting_magnetization"] == 0.5
    assert d["extra"]["system"]["tot_magnetization"] == 1.0
    assert b["defect"]["distortion"]["atoms"] == b["defect"]["shells"][0]
    chk = client.post("/api/dft/check", headers=h, json={"recipe": d}).json()
    assert chk["ok"], [i for i in chk["issues"] if i["level"] == "error"]
    bad = client.post("/api/dft/defects/build", headers=h, json={
        "recipe": r, "matrix": [4, 4, 1], "operations": [{"kind": "vacancy", "site": 2}], "distort": {}})
    assert bad.status_code == 422 and "needs the relaxation" in bad.json()["detail"]

    ref = client.post("/api/dft/defects/reference", headers=h, json={"recipe": r, "matrix": [4, 4, 1], "like": d})
    assert ref.status_code == 200, ref.text
    ref = ref.json()
    assert ref["defect"]["reference"] and len(ref["recipe"]["structure"]["atoms"]) == 32
    assert ref["recipe"]["cutoffs"] == d["cutoffs"] and "relax" not in ref["recipe"]
    assert client.post("/api/dft/check", headers=h, json={"recipe": ref["recipe"]}).json()["ok"]
    assert client.post("/api/dft/defects/reference", headers=h, json={"recipe": r, "matrix": [3, 3, 1],
                                                                      "like": d}).status_code == 422
    own = client.post("/api/dft/defects/reference", headers=h, json={"recipe": d})     # from the defect alone
    assert own.status_code == 200, own.text
    assert own.json()["recipe"]["structure"] == ref["recipe"]["structure"]
    assert client.post("/api/dft/defects/reference", headers=h, json={"recipe": own.json()["recipe"]}).status_code == 422


def test_d2_defect_levels(qe, client, advanced):
    """A made-up defect run on the stand-in pw.x (the hBN example's 2 atoms, a defect field saying atom 1 is the
    defect) and a host reference: the states file, the levels endpoint with and without the host."""
    h = advanced
    pid = project(client, h)
    r = hbn(client, h)
    sc = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    d = dict(r, defect={"label": "X_B", "host": r["name"], "supercell": sc, "atoms": [1], "shells": [],
                        "vacancies": []})
    job = submit(client, h, pid, {"recipe": d, "seed": "dft_x"}).json()
    assert job.get("status") == "succeeded", (job.get("error"), job.get("log", "")[-2000:])
    res = job["result"]
    assert res["qe"]["defect_states"]["label"] == "X_B" and "qe_defect_states.json" in res["qe_files"]
    alone = client.get(f"/api/dft/runs/{job['id']}/defect_levels", headers=h)
    assert alone.status_code == 200, alone.text
    alone = alone.json()
    assert alone["edges_from"].startswith("the defect cell's own") and alone["host_job"] is None
    assert alone["gap_eV"] > 4 and alone["states"]["all"]

    href = dict(r, defect={"label": "host", "reference": True, "host": r["name"], "supercell": sc, "atoms": [],
                           "vacancies": [], "shells": []})
    hj = submit(client, h, pid, {"recipe": href, "seed": "dft_host"}).json()
    assert hj["status"] == "succeeded"
    lv = client.get(f"/api/dft/runs/{job['id']}/defect_levels", headers=h).json()
    assert lv["host_job"] == hj["id"] and lv["edges_from"] == "host reference" and lv["shift_eV"] == 0.0
    assert [c["job_id"] for c in lv["host_candidates"]] == [hj["id"]]
    own = client.get(f"/api/dft/runs/{job['id']}/defect_levels?host=none", headers=h).json()
    assert own["host_job"] is None and own["edges_from"].startswith("the defect cell's own")
    assert client.get(f"/api/dft/runs/{hj['id']}/defect_levels", headers=h).status_code == 422
    assert lv["alignment"]["method"] == "the occupied states of the atoms far from the defect"

    # a run of the first D-2 version (no far atoms' data): read again from its files
    import json
    from prayoga_server.api import dft as api_dft
    from prayoga_server.db import session_factory
    from prayoga_server.models import StoredFile
    from prayoga_server.storage import get_storage
    with session_factory()() as s:
        sf = s.get(StoredFile, res["qe_files"]["qe_defect_states.json"])
        old = json.loads(get_storage().get_bytes(sf.key))
        old["version"] = 1
        old.pop("far")
        get_storage().put_bytes(sf.key, json.dumps(old).encode(), "application/json")
    api_dft._STATES_CACHE.clear()
    again = client.get(f"/api/dft/runs/{job['id']}/defect_levels", headers=h).json()
    assert again["alignment"]["method"] == "the occupied states of the atoms far from the defect"
    assert job["id"] in api_dft._STATES_CACHE

    plain = submit(client, h, pid, {"template": "hbn", "seed": "plain"}).json()
    assert client.get(f"/api/dft/runs/{plain['id']}/defect_levels", headers=h).status_code == 404
    assert client.get(f"/api/dft/runs/{job['id']}/defect_levels?host={plain['id']}", headers=h).status_code == 422


def test_d3_charge_and_element_recipes(qe, client, advanced):
    h = advanced
    r = hbn(client, h)
    b = client.post("/api/dft/defects/build", headers=h, json={
        "recipe": r, "matrix": [4, 4, 1], "operations": [{"kind": "vacancy", "site": 2}], "relax": {}, "charge": 1})
    assert b.status_code == 200, b.text
    d = b.json()["recipe"]
    assert d["extra"]["system"]["tot_charge"] == 1.0 and d["defect"]["charge"] == 1 and "relax" in d
    c = client.post("/api/dft/defects/charge", headers=h, json={"recipe": d, "charge": -1})
    assert c.status_code == 200, c.text
    assert c.json()["recipe"]["extra"]["system"]["tot_charge"] == -1.0
    assert client.post("/api/dft/check", headers=h, json={"recipe": c.json()["recipe"]}).json()["ok"]
    assert client.post("/api/dft/defects/charge", headers=h, json={"recipe": d, "charge": 9}).status_code == 422
    e = client.post("/api/dft/defects/element", headers=h, json={"recipe": d, "element": "n"})
    assert e.status_code == 200, e.text
    ref = e.json()["recipe"]
    assert [a[0] for a in ref["structure"]["atoms"]] == ["N", "N"] and ref["scf"]["kmesh"] == [1, 1, 1]
    assert client.post("/api/dft/check", headers=h, json={"recipe": ref}).json()["ok"]
    assert client.post("/api/dft/defects/element", headers=h, json={"recipe": d, "element": "B"}).status_code == 422


def test_d3_formation(qe, client, advanced):
    """Made-up runs on the stand-in pw.x (the hBN example: every run has its total energy): a neutral and a +1
    'defect' of hBN's own two atoms, the host reference and a B 'reference'; the formation energy endpoint."""
    h = advanced
    pid = project(client, h)
    r = hbn(client, h)
    sc = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    base = {"label": "X", "host": r["name"], "supercell": sc, "atoms": [1], "shells": [], "vacancies": [],
            "center": [0.333333, 0.666667, 0.0], "image_distance_A": 2.5, "cells": 1, "host_recipe": r}
    j0 = submit(client, h, pid, {"recipe": dict(r, defect=dict(base, charge=0)), "seed": "x0"}).json()
    j1 = submit(client, h, pid, {"recipe": dict(r, defect=dict(base, charge=1), extra={"system": {"tot_charge": 1.0}}),
                                 "seed": "x1"}).json()
    hj = submit(client, h, pid, {"recipe": dict(r, defect={"label": "host", "reference": True, "host": r["name"],
                                                           "supercell": sc, "cells": 1, "atoms": [], "vacancies": [],
                                                           "shells": []}), "seed": "host"}).json()
    b_only = dict(r, name="B reference", structure=dict(r["structure"], atoms=[["B"] + list(a[1:])
                                                                               for a in r["structure"]["atoms"]]))
    b_only["species"] = {"B": r["species"]["B"]}
    bj = submit(client, h, pid, {"recipe": b_only, "seed": "bref"}).json()
    for j in (j0, j1, hj, bj):
        assert j.get("status") == "succeeded", (j.get("error"), j.get("log", "")[-1500:])
    assert j0["result"]["qe"]["total_energy_eV"] < 0
    s = client.get(f"/api/dft/runs/{j0['id']}/formation_setup", headers=h).json()
    assert sorted(c["q"] for c in s["charges"]) == [0, 1] and [x["job_id"] for x in s["hosts"]] == [hj["id"]]
    assert [x["job_id"] for x in s["elements"]["B"]] == [bj["id"]] and s["needed"] == ["B", "N"]
    body = {"job_ids": [j0["id"], j1["id"]], "references": {"B": bj["id"]}, "rich": "B", "epsilon": 5.0}
    f = client.post("/api/dft/defects/formation", headers=h, json=body)
    assert f.status_code == 200, f.text
    f = f.json()
    rows = {c["q"]: c for c in f["charges"]}
    # the same atoms and energy as the host: E_f(q=0) = 0; q=+1: + E_VBM + the correction
    assert abs(rows[0]["formation_at_vbm_eV"]) < 1e-6 and rows[0]["added"] == {}
    assert rows[1]["correction"]["e_corr_eV"] == 0.0                     # a 2D layer: no correction, said
    assert any("2D" in w for w in f["warnings"])
    assert abs(rows[1]["formation_at_vbm_eV"] - rows[1]["q_vbm_eV"]) < 1e-6
    assert f["host_job"] == hj["id"] and f["chemical_potentials"] == {}      # the host's own atoms: no mu needed
    assert f["references"][0]["element"] == "B"
    assert len(f["segments"]) >= 1 and f["gap_eV"] > 4
    assert client.get(f"/api/dft/runs/{hj['id']}/formation_setup", headers=h).status_code == 422


def test_d3_formation_correction_path(qe, client, advanced, monkeypatch):
    """The charged state's correction through the endpoint (the stand-in hBN cell treated as 3D)."""
    from prayoga_server.api import dft as api_dft
    h = advanced
    pid = project(client, h)
    r = hbn(client, h)
    sc = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    base = {"label": "X", "host": r["name"], "supercell": sc, "atoms": [1], "shells": [], "vacancies": [],
            "center": [0.333333, 0.666667, 0.0], "image_distance_A": 2.5, "cells": 1, "host_recipe": r}
    j1 = submit(client, h, pid, {"recipe": dict(r, defect=dict(base, charge=1), extra={"system": {"tot_charge": 1.0}}),
                                 "seed": "x1"}).json()
    hj = submit(client, h, pid, {"recipe": dict(r, defect={"label": "host", "reference": True, "host": r["name"],
                                                           "supercell": sc, "cells": 1, "atoms": [], "vacancies": [],
                                                           "shells": []}), "seed": "host"}).json()
    real = api_dft._formation_setup
    monkeypatch.setattr(api_dft, "_formation_setup", lambda *a: dict(real(*a), dimensionality="3D"))
    # the same atoms as the host: no chemical potential needed
    f = client.post("/api/dft/defects/formation", headers=h, json={"job_ids": [j1["id"]], "epsilon": 5.0})
    assert f.status_code == 200, f.text
    c = f.json()["charges"][0]["correction"]
    assert c["e_pc_eV"] != 0 and c["sampled"] >= 1 and c["profile"]       # (a layer as 3D: not physical, a path)
    assert abs(c["e_corr_eV"] - (c["e_pc_eV"] - c["alignment_V"])) < 1e-4
    assert f.json()["host_job"] == hj["id"]
