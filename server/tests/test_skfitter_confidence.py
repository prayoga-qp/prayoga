# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Phase C3: the confidence checks of a saved fit (skfitter.confidence = SKFitter's confidence.report, M1-M4 and M7) on
a real off-path fixture (fixtures/skfitter_hbn_offpath: hBN bands along the path and at 27 k-points off it, one SCF):
M1 is graded on the unseen points - the held-out share of a fit that used the off-path run, all of them for a fit
that did not - and is n/a without the off-path run."""
import os

import pytest

from conftest import upload

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "fixtures", "skfitter_hbn_offpath")
FILES = {"qe_xml": "qe_bands.xml", "qe_bands_in": "qe_bands.in", "qe_scf": "qe_scf.out", "qe_projwfc": "qe_projwfc_up",
         "extra_xml": "extra_bands.xml", "extra_bands_in": "extra_bands.in", "extra_projwfc": "extra_projwfc_up"}
CFG = {"orbital_config": {"B": ["pz"], "N": ["pz"]}, "magnetic_orbitals": {}, "n_bands_below": 1, "n_bands_above": 1,
       "n_neighbors": 3, "symprec": 1e-3, "fit_eta": True, "fixed_eta": 2.5, "include_soc": False,
       "non_orthogonal": True, "tb_nelect": None}
OPTS = {"method": "ls", "n_starts": 1, "refine_max_nfev": 200, "seed": 0}


def submit(client, h, project, kind, params):
    r = client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params})
    return r.json() if r.status_code < 300 else {"status": "refused", "error": r.json().get("detail")}


@pytest.fixture
def hbn(client, alice):
    project = client.post("/api/projects", headers=alice, json={"product": "skfitter", "name": "hBN off path"}).json()["id"]
    ids = {}
    for role, name in FILES.items():
        with open(os.path.join(DATA, name), "rb") as fh:
            ids[role] = upload(client, alice, project, name=name, data=fh.read()).json()["id"]
    return project, ids


def read(client, h, project, files):
    dft = submit(client, h, project, "skfitter.dft", {"dft": {"code": "espresso", "files": files}, "seed": "hbn"})
    assert dft["status"] == "succeeded", dft
    return dft["result"]


def fit_and_check(client, h, project, res, cfg, **conf):
    ref = {"dft": res["dft"], "elements": res["meta"]["elements"], "cfg": cfg}
    fit = submit(client, h, project, "skfitter.fit", dict(ref, opts=OPTS, initial={}, bounds={}, seed="hbn"))
    assert fit["status"] == "succeeded", fit
    job = submit(client, h, project, "skfitter.confidence",
                 dict(ref, seed="hbn", param_file=fit["result"]["param_file"], **conf))
    assert job["status"] == "succeeded", job
    assert job["result"]["report_file"]                     # <seed>_confidence_report.json in the project's results
    return fit["result"], job["result"]


def test_the_fixture_is_off_the_path_and_from_one_scf(client, alice, hbn):
    project, ids = hbn
    res = read(client, alice, project, ids)
    assert res["meta"]["nk"] == 65 and res["extra"]["kpoints"] == 27 and res["extra"]["bands"] == res["meta"]["nbands"]
    assert not any("off-path" in w for w in res["warnings"])           # same E_F, enough bands


def test_m1_on_the_held_out_points(client, alice, hbn):
    project, ids = hbn
    res = read(client, alice, project, ids)
    cfg = dict(CFG, extra_kpoints={"weight": 1.0, "holdout": 0.3, "seed": 0})
    fit, rep = fit_and_check(client, alice, project, res, cfg)
    assert fit["report_extra"]["extra_kpoints"]["holdout"]["n_k"] == 8          # round(0.3 x 27), all distinct
    m1 = rep["metrics"]["M1"]
    assert m1["n_unseen_k"] == 8 and m1["grade"] in ("green", "amber", "red")
    assert m1["unseen_rmse_near_meV"] > 0 and m1["path_rmse_near_meV"] > 0
    assert rep["off_path"] == {"given": True, "fitted": True, "held_out": 8}
    assert rep["metrics"]["M7"]["smin_path"] > 0 and rep["metrics"]["M7"]["grade"] in ("green", "amber", "red")
    assert rep["metrics"]["M3"]["grade"] != "n/a"                      # projections along the path and off it
    assert rep["overall"] in ("green", "amber", "red") and any(line.startswith("M1 bands, unseen") for line in rep["lines"])
    assert rep["lines"][-1].startswith("Overall") or any(line.startswith("Overall") for line in rep["lines"])


def test_m1_on_all_points_when_the_fit_did_not_use_them(client, alice, hbn):
    project, ids = hbn
    res = read(client, alice, project, ids)
    fit, rep = fit_and_check(client, alice, project, res, dict(CFG, extra_kpoints=None), window=0.8)
    assert fit["report_extra"]["extra_kpoints"] is None                # the off-path run was not fitted
    assert rep["metrics"]["M1"]["n_unseen_k"] == 27 and rep["off_path"]["fitted"] is False
    assert rep["window_eV"] == 0.8
    assert any("all of them are unseen" in n for n in rep["notes"])


def test_a_set_up_from_before_c3_still_fits_the_off_path_run(client, alice, hbn):
    """No extra_kpoints key with the off-path file (a C0 set-up): fitted with the defaults, as then."""
    project, ids = hbn
    res = read(client, alice, project, ids)
    fit, rep = fit_and_check(client, alice, project, res, dict(CFG))
    assert fit["report_extra"]["extra_kpoints"]["fit"]["n_k"] == 27 and rep["off_path"] == {"given": True, "fitted": True,
                                                                                             "held_out": 0}
    assert rep["metrics"]["M1"]["grade"] == "n/a"                       # all fitted, none held out


def test_m1_is_na_without_an_off_path_run(client, alice, hbn):
    project, ids = hbn
    res = read(client, alice, project, {r: ids[r] for r in ("qe_xml", "qe_bands_in", "qe_scf", "qe_projwfc")})
    _, rep = fit_and_check(client, alice, project, res, dict(CFG), erange=[-3, 1])
    assert rep["metrics"]["M1"]["grade"] == "n/a" and rep["off_path"]["given"] is False
    assert rep["window_reference"] == "requested range" and rep["energy_window_eV"] == [-3.0, 1.0]


def test_bad_requests(client, alice, hbn):
    project, ids = hbn
    res = read(client, alice, project, ids)
    ref = {"dft": res["dft"], "elements": res["meta"]["elements"], "cfg": dict(CFG), "seed": "hbn"}
    for extra, msg in (({}, "parameter file"), ({"param_file": "x", "window": 9}, "window"),
                       ({"param_file": "x", "erange": [1]}, "energy range")):
        r = submit(client, alice, project, "skfitter.confidence", dict(ref, **extra))
        assert r["status"] == "refused" and msg in str(r["error"]), r


def test_a_crash_in_skfitters_checks_is_a_clear_error(client, alice, hbn, monkeypatch):
    """The Confidence card's guard: an exception inside SKFitter's confidence checks (issue 41 was an IndexError on a
    compensated magnet, SKFitter < 1.1.5) fails the job with a message that says the fit is not affected, instead of
    a bare traceback line; the fit and the card's 'Check confidence' button stay usable."""
    from prayoga_server.products import skfitter as SK

    def boom(*a, **k):
        raise IndexError("index 38 is out of bounds for axis 1 with size 38")
    monkeypatch.setattr(SK, "confidence_report", boom)
    project, ids = hbn
    res = read(client, alice, project, {r: ids[r] for r in ("qe_xml", "qe_bands_in", "qe_scf", "qe_projwfc")})
    ref = {"dft": res["dft"], "elements": res["meta"]["elements"], "cfg": dict(CFG)}
    fit = submit(client, alice, project, "skfitter.fit", dict(ref, opts=OPTS, initial={}, bounds={}, seed="hbn"))
    assert fit["status"] == "succeeded", fit
    job = submit(client, alice, project, "skfitter.confidence", dict(ref, seed="hbn", param_file=fit["result"]["param_file"]))
    assert job["status"] == "failed", job
    err = job["error"]
    assert "confidence checks stopped on this fit (IndexError: index 38" in err and "not affected" in err, err
    assert f"SKFitter {SK.engine_version()}" in err
