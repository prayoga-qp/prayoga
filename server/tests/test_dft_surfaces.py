# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Surfaces and adsorbates in the DFT module (D-4) on the server: terminations, the slab recipe, adsorption sites,
adsorbates, the references (oriented bulk, clean slab, molecules) - each passing the checks; and runs on the stand-in
programs (tests/fake_qe.py, the hBN example's results): the pp.x step's work function, the surface energy and the
adsorption energy endpoints."""
import os
import sys

import numpy as np
import pytest

from conftest import ROOT

TESTS = os.path.join(ROOT, "tests")
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)
from test_dft_web import HBN, advanced, project, qe, submit  # noqa: E402,F401  (fixtures)

pytestmark = [pytest.mark.skipif(not os.path.isfile(os.path.join(HBN, "qe_bands.xml")), reason="no hBN example data"),
              pytest.mark.skipif(os.name != "posix", reason="stand-in programs need a POSIX shell")]

DIAMOND = ("C\n1.0\n0 1.7834 1.7834\n1.7834 0 1.7834\n1.7834 1.7834 0\nC\n2\nDirect\n0 0 0\n0.25 0.25 0.25\n")


def ok(client, h, recipe):
    chk = client.post("/api/dft/check", headers=h, json={"recipe": recipe}).json()
    assert chk["ok"], [i for i in chk["issues"] if i["level"] == "error"]
    return chk


def test_builder_endpoints(qe, client, advanced):
    h = advanced
    bulk = client.post("/api/dft/structure/read", headers=h, json={"text": DIAMOND, "filename": "POSCAR"}).json()
    bulk = bulk["recipe"]
    o = client.post("/api/dft/surfaces/options", headers=h, json={"recipe": bulk, "miller": [1, 1, 1], "layers": 6})
    assert o.status_code == 200, o.text
    o = o.json()
    assert len(o["terminations"]) == 2 and o["miller_primitive"] == [1, 1, 1]
    assert client.post("/api/dft/surfaces/options", headers=h, json={"recipe": bulk}).status_code == 422
    assert client.post("/api/dft/surfaces/options", headers=h,
                       json={"recipe": bulk, "miller": [0, 0, 0]}).status_code == 422
    b = client.post("/api/dft/surfaces/build", headers=h, json={"recipe": bulk, "miller": [1, 0, 0], "layers": 6,
                                                                "supercell": [2, 2], "relax": {}})
    assert b.status_code == 200, b.text
    b = b.json()
    slab = b["recipe"]
    assert b["surface"]["layers"] == 6 and len(slab["structure"]["atoms"]) == 24
    assert slab["relax"]["fixed"] == list(range(1, 13)) and slab["extra"]["control"]["tefield"]
    chk = ok(client, h, slab)
    assert chk["estimate"]["atoms"] == 24
    s = client.post("/api/dft/surfaces/sites", headers=h, json={"recipe": slab}).json()
    kinds = {x["kind"] for x in s["sites"]}
    assert "ontop" in kinds and "bridge" in kinds
    a = client.post("/api/dft/surfaces/adsorbate", headers=h,
                    json={"recipe": slab, "adsorbates": [{"species": "O", "site": "ontop-1"}]})
    assert a.status_code == 200, a.text
    ad = a.json()["recipe"]
    assert ad["species"]["O"]["pseudo"] == "O.paw.pbe.z_6.ld1.psl.v0.1.upf"
    assert ad["surface"]["coverage_ML"] == 0.25
    ok(client, h, ad)
    for kind, extra in (("bulk", {}), ("clean", {}), ("molecule", {"species": "CO"}), ("molecule", {"species": "O"})):
        src = slab if kind == "bulk" else ad
        r = client.post("/api/dft/surfaces/reference", headers=h, json=dict({"recipe": src, "kind": kind}, **extra))
        assert r.status_code == 200, (kind, r.text)
        ok(client, h, r.json()["recipe"])
    assert client.post("/api/dft/surfaces/reference", headers=h,
                       json={"recipe": slab, "kind": "clean"}).status_code == 422
    assert client.post("/api/dft/surfaces/adsorbate", headers=h,
                       json={"recipe": slab, "adsorbates": [{"species": "O", "site": "nowhere"}]}).status_code == 422


def _layer(client, h):
    """hBN as a made-up 'slab' (the stand-in returns hBN's results for every run): ibrav 0, in the middle of c."""
    import prayoga_dft.qe as Q
    r = client.get("/api/dft/templates/hbn", headers=h).json()["recipe"]
    n, _ = Q.normalize(r)
    cell = Q.cell_vectors(n["structure"]["lattice"])
    r["structure"] = {"lattice": {"ibrav": 0, "vectors": np.round(cell, 10).tolist()}, "positions": "crystal",
                      "atoms": [[a[0], a[1], a[2], 0.45] for a in r["structure"]["atoms"]]}
    return r


def test_surface_runs(qe, client, advanced):
    h = advanced
    pid = project(client, h)
    r = _layer(client, h)
    info = {"kind": "slab", "label": "(001) 1x1", "host": "hBN", "supercell": [[1, 0], [0, 1]], "layers": 1,
            "area_A2": 5.43, "fix": "bottom", "symmetric": True, "dipole": None, "adsorbates": []}
    slab = submit(client, h, pid, {"recipe": dict(r, surface=info, relax={}), "seed": "slab"}).json()
    bulk = submit(client, h, pid, {"recipe": dict(r, surface={"kind": "bulk", "label": "(001) 1x1", "host": "hBN",
                                                              "supercell": [[1, 0], [0, 1]]}), "seed": "bulk"}).json()
    ad_atoms = r["structure"]["atoms"] + [["N", 0.0, 0.0, 0.55]]
    ad_info = dict(info, kind="adsorbate", adsorbates=[{"species": "N", "kind": "ontop"}], adsorbate_label="N@ontop",
                   coverage_ML=1.0, slab_atoms=2)
    ad = submit(client, h, pid, {"recipe": dict(r, structure=dict(r["structure"], atoms=ad_atoms), surface=ad_info),
                                 "seed": "ad"}).json()
    clean = submit(client, h, pid, {"recipe": dict(r, surface=dict(info, reference=True)), "seed": "clean"}).json()
    n_only = dict(r, name="N reference", species={"N": r["species"]["N"]},
                  structure=dict(r["structure"], atoms=[["N"] + list(a[1:]) for a in r["structure"]["atoms"]]))
    nref = submit(client, h, pid, {"recipe": n_only, "seed": "nref"}).json()
    for j in (slab, bulk, ad, clean, nref):
        assert j.get("status") == "succeeded", (j.get("error"), j.get("log", "")[-1500:])
    assert abs(slab["result"]["qe"]["surface"]["work_function_eV"] - 4.5) < 1e-3
    assert "qe_potential.json" in slab["result"]["qe_files"]
    assert "surface" not in (bulk["result"]["qe"] or {}) or bulk["result"]["qe"]["surface"] is None
    w = client.get(f"/api/dft/runs/{slab['id']}/work_function", headers=h)
    assert w.status_code == 200, w.text
    w = w.json()
    assert abs(w["work_function"]["work_function_eV"] - 4.5) < 1e-3 and len(w["profile"]["z_A"]) > 10
    assert client.get(f"/api/dft/runs/{bulk['id']}/work_function", headers=h).status_code == 404
    st = client.get(f"/api/dft/runs/{ad['id']}/surface_setup", headers=h).json()
    assert [x["job_id"] for x in st["bulk"]] == [bulk["id"]] and st["needed"] == ["N"]
    assert {x["job_id"] for x in st["clean"]} == {slab["id"], clean["id"]}
    assert [x["job_id"] for x in st["elements"]["N"]] == [nref["id"]]
    g = client.post("/api/dft/surfaces/energy", headers=h, json={"slab_job": slab["id"]})
    assert g.status_code == 200, g.text
    g = g.json()
    e = slab["result"]["qe"]["total_energy_eV"]
    de = slab["result"]["qe"]["relax"]["energy_change_eV"]
    assert g["bulk_job"] == bulk["id"] and abs(g["unrelaxed_eV_A2"] - (-de) / (2 * 5.43)) < 1e-5
    assert g["faces"] in ("top relaxed", "not relaxed")
    a = client.post("/api/dft/surfaces/adsorption", headers=h, json={"job_id": ad["id"]})
    assert a.status_code == 200, a.text
    a = a.json()
    assert a["clean_job"] == clean["id"] and a["reference_runs"][0]["job_id"] == nref["id"]
    assert abs(a["adsorption_eV"] - (-e / 2)) < 1e-3                     # the same energies: minus the N reference
    assert a["work_function_change_eV"] == 0.0
    assert client.post("/api/dft/surfaces/adsorption", headers=h, json={"job_id": slab["id"]}).status_code == 422
    assert client.post("/api/dft/surfaces/energy", headers=h, json={"slab_job": ad["id"]}).status_code == 422
