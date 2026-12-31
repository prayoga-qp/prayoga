# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""SKFitter on the web: the desktop's first three screens (DFT data, fit set-up, fit result) give the same numbers."""
import io
import json
import os
import zipfile

import numpy as np
import pytest

from conftest import ROOT, upload
from prayoga_server.products.skfitter import normalize_spec

DATA = os.path.join(ROOT, "examples", "skfitter", "graphene-basic")
pytestmark = pytest.mark.skipif(not os.path.isfile(os.path.join(DATA, "vasprun.xml")), reason="no SKFitter sample data")

CFG = {  # tests/skfitter_case.py: graphene, p_z only (the regression baseline's set-up)
    "orbital_config": {"C": ["pz"]}, "magnetic_orbitals": {},
    "n_bands_below": 1, "n_bands_above": 1, "n_neighbors": 2, "symprec": 1e-3,
    "fit_eta": False, "fixed_eta": 2.5, "include_soc": False, "non_orthogonal": False, "tb_nelect": None,
}
OPTS = {"method": "ls", "n_starts": 2, "refine_max_nfev": 100, "seed": 0, "k_stride": 1}


def read(name):
    with open(os.path.join(DATA, name), "rb") as fh:
        return fh.read()


@pytest.fixture
def project(client, alice):
    return client.post("/api/projects", headers=alice, json={"product": "skfitter", "name": "graphene"}).json()["id"]


@pytest.fixture
def dft_job(client, alice, project):
    """The DFT screen: upload vasprun.xml + KPOINTS, read them."""
    ids = {role: upload(client, alice, project, name=name, data=read(name)).json()["id"]
           for role, name in (("vasprun", "vasprun.xml"), ("kpoints", "KPOINTS"))}
    job = client.post("/api/jobs", headers=alice, json={"kind": "skfitter.dft", "project_id": project,
                      "params": {"dft": {"code": "vasp", "files": ids}, "seed": "graphene"}}).json()
    assert job["status"] == "succeeded", job
    return job


def submit(client, h, project, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params})


def fit_params(dft_job, **kw):
    r = dft_job["result"]
    return {"dft": r["dft"], "elements": r["meta"]["elements"], "cfg": dict(CFG), **kw}


def test_forms(client, alice):
    import skfitter.workflow as J
    f = client.get("/api/skfitter/forms", headers=alice).json()
    assert [c["value"] for c in f["codes"]] == ["vasp", "espresso"]
    assert [x["role"] for x in f["files"]["vasp"]] == ["kpoints", "vasprun"]
    assert all(x["required"] for x in f["files"]["vasp"])
    assert {x["role"]: x["required"] for x in f["files"]["espresso"]}["qe_scf"] is False
    assert f["orbital_layout"][0] == {"family": "s", "orbitals": ["s", "s*"]}
    assert f["presets"]["MoS2-type d"] == ["dz2", "d_e2", "d_e1"] and "(preset)" not in f["presets"]
    assert f["fit_options"] == J.DEFAULT_FIT_OPTS


def test_dft_data_is_read_like_the_desktop(client, alice, dft_job):
    import skfitter.workflow as J
    r = dft_job["result"]
    assert r["meta"]["formula"] == "C" and r["meta"]["spacegroup"] == "P6/mmm" and r["meta"]["nk"] == 300
    assert r["meta"]["has_projection"] and r["kpath_mode"] == "line" and r["warnings"] == []
    assert r["tick_labels"] == ["Γ", "M", "K", "Γ"] and len(r["x"]) == 300
    assert r["elements"] == [{"symbol": "C", "count": 2, "Z": 6, "default_orbitals": J.default_orbitals(6),
                              "default_magnetic": []}]
    assert r["dft"]["cache_file"] and r["seed"] == "graphene"


def test_band_plot(client, alice, dft_job, login):
    jid = dft_job["id"]
    b = client.post("/api/skfitter/bands", headers=alice, json={"job_id": jid}).json()
    assert len(b["panels"]) == 1 and b["panels"][0]["title"] == "Bands"
    assert {x["label"] for x in b["legend"]} >= {"s", "p"} and b["colorbar"] is None
    t = b["panels"][0]["traces"]
    assert len(t) > 1 and all(len(x["x"]) == len(x["y"]) and len(x["x"]) % 3 == 0 for x in t)
    assert b["tick_labels"] == ["Γ", "M", "K", "Γ"]
    o = client.post("/api/skfitter/bands", headers=alice, json={"job_id": jid, "color_by": "orbital", "orbital": "pz",
                                                               "emin": -3, "emax": 3}).json()
    assert o["colorbar"]["label"] == "pz weight" and o["window"] == [-3, 3]
    n = client.post("/api/skfitter/bands", headers=alice, json={"job_id": jid, "color_by": "none"}).json()
    assert len(n["panels"][0]["traces"]) == 1 and n["legend"] == []
    assert client.post("/api/skfitter/bands", headers=alice, json={"job_id": jid, "emin": 2, "emax": 1}).status_code == 422
    assert client.post("/api/skfitter/bands", headers=login("bob@example.org"), json={"job_id": jid}).status_code == 404


def test_setup_checks_window_orbitals_and_plan(client, alice, dft_job):
    jid = dft_job["id"]
    r = client.post("/api/skfitter/setup", headers=alice, json={"job_id": jid, "cfg": CFG, "opts": OPTS}).json()
    assert r["orbital_error"] == "" and r["basis"] == 2 and r["dim"] == 2 and r["limit"] is None
    assert r["orbital_warning"] == ""
    none = dict(CFG, orbital_config={"C": []})             # no orbital for any element: cannot build a model
    r0 = client.post("/api/skfitter/setup", headers=alice, json={"job_id": jid, "cfg": none}).json()
    assert "at least one orbital" in r0["orbital_error"] and r0["orbital_warning"] == ""
    assert r["window"]["first"] == 3 and r["window"]["count"] == 2 and r["window"]["vbm"] == 3
    assert r["plot"]["fitted"] and r["plot"]["others"]
    bad = dict(CFG, orbital_config={"C": ["p", "pz"]})
    r = client.post("/api/skfitter/setup", headers=alice, json={"job_id": jid, "cfg": bad, "opts": {"method": "de"}}).json()
    assert "overlap" in r["orbital_error"] and r["limit"]["limit"] == "skfitter.differential_evolution"
    r = client.post("/api/skfitter/setup", headers=alice, json={"job_id": jid, "cfg": CFG, "opts": {"n_starts": 9}}).json()
    assert r["limit"]["limit"] == "skfitter.max_ls_starts" and r["limit"]["allowed"] == 8
    assert client.post("/api/skfitter/setup", headers=alice,
                       json={"job_id": jid, "cfg": dict(CFG, orbital_config={"X": ["s"]})}).status_code == 422


def test_orbital_character_of_the_fitted_bands(client, alice, dft_job):
    jid = dft_job["id"]
    r = client.post("/api/skfitter/character", headers=alice, json={"job_id": jid, "cfg": CFG}).json()
    assert r["points"] and r["k"]["index"] == r["points"][0]["index"] and r["k"]["distance"] == 0
    if not r["error"]:                                        # the example has orbital projections
        assert len(r["rows"]) == 2 and r["channels"][-1] == "unassigned"
        for row in r["rows"]:
            assert abs(sum(row["weights"].values()) - max(1.0, row["total"])) < 1e-3
    last = r["points"][-1]
    r2 = client.post("/api/skfitter/character", headers=alice, json={"job_id": jid, "cfg": CFG, "point": last["label"]}).json()
    assert r2["k"]["index"] == last["index"]
    r3 = client.post("/api/skfitter/character", headers=alice, json={"job_id": jid, "cfg": CFG, "k": last["frac"]}).json()
    assert r3["k"]["index"] == last["index"] and r3["k"]["distance"] < 1e-6
    assert client.post("/api/skfitter/character", headers=alice, json={"job_id": jid, "cfg": CFG, "k": [0, 0]}).status_code == 422


def figure_names(client, alice, res) -> list:
    """The figures of a result (its figures zip): each name once, without the folder and the .png / .svg."""
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{res['figures_file']}/download", headers=alice).content))
    names = [n.split("/")[-1] for n in z.namelist()]
    stems = sorted({n.rsplit(".", 1)[0] for n in names})
    assert sorted(names) == sorted([f"{st}.png" for st in stems] + [f"{st}.svg" for st in stems])
    return stems


def figure_text(client, alice, res, name) -> str:
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{res['figures_file']}/download", headers=alice).content))
    return z.read(name).decode("utf-8")


def test_model_fit_and_reload_match_the_desktop(client, alice, project, dft_job, tmp_path, login):
    import skfitter.workflow as J
    model = submit(client, alice, project, "skfitter.model", fit_params(dft_job)).json()
    assert model["status"] == "succeeded", model
    m = model["result"]
    assert m["param_keys"] == ["e_orbit0_C_pz", "v_C_pz-C_pz_ppp_0"]
    assert m["info"]["n_params"] == 2 and m["groups"]["v_C_pz-C_pz_ppp_0"] == "Hopping"

    # the desktop: same files and set-up -> build_fitter / default_initials / run_fit_job
    proj = tmp_path / "desktop"
    dft = J.prepare_project(str(proj), "vasp", {"vasprun": os.path.join(DATA, "vasprun.xml"),
                                                "kpoints": os.path.join(DATA, "KPOINTS")}, lambda *a: None, lambda *a: None)
    fitter = J.build_fitter(CFG, str(proj))
    assert m["initial"] == pytest.approx(J.default_initials(fitter, dft))
    assert {k: tuple(v) for k, v in m["bounds"].items()} == {k: J.default_bound(k) for k in m["param_keys"]}

    fit = submit(client, alice, project, "skfitter.fit", fit_params(dft_job, opts=OPTS, initial=m["initial"],
                                                                     bounds=m["bounds"], seed="graphene")).json()
    assert fit["status"] == "succeeded", fit
    assert "DFT data read from dft_cache.npz" in fit["log"]          # the DFT screen's cache is reused
    res = fit["result"]
    direct = J.run_fit_job(dict(CFG), dict(OPTS), m["initial"], {k: tuple(v) for k, v in m["bounds"].items()}, str(proj),
                           "graphene", lambda *a: None, lambda *a: None, lambda: False, log=lambda *a: None, dft=dft)
    for k, v in direct["fitter"].opt_params.items():
        assert res["params"][k] == pytest.approx(float(v), rel=1e-9, abs=1e-12)
    assert res["rmse_meV"] == pytest.approx(direct["rmse"] * 1000)
    assert len(res["e_dft"]) == 2 and len(res["e_dft"][0]) == 300 == len(res["x"])
    assert [r["key"] for r in res["rows"]][0] == "e_orbit0_C_pz" and res["cancelled"] is False
    assert res["convergence"]["n"] and res["tick_labels"] == ["Γ", "M", "K", "Γ"]
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{res['files']['zip']}/download", headers=alice).content))
    assert sorted(n.split("/")[-1] for n in z.namelist()) == ["graphene_fit.json", "graphene_fit.png", "graphene_fit.txt",
                                                               "graphene_settings.json"]
    # "Download figures": every plot of the result step (the fit against DFT, the fit's progress) as PNG + SVG
    assert figure_names(client, alice, res) == ["graphene_1_fit_vs_dft", "graphene_2_fit_progress"]
    svg = figure_text(client, alice, res, "graphene/graphene_1_fit_vs_dft.svg")
    assert "Tight-binding vs DFT (orthogonal)" in svg and "RMSE = " in svg and "SKFitter fit" in svg
    assert f"model {res['model_sha256'][:16]}" in svg and f"run {fit['id'][:12]}" in svg
    from conftest import remade_figures                   # "Make figures" on a fit from before the figures
    assert remade_figures(client, alice, fit["id"], login) == ["graphene/graphene_1_fit_vs_dft.png",
        "graphene/graphene_1_fit_vs_dft.svg", "graphene/graphene_2_fit_progress.png", "graphene/graphene_2_fit_progress.svg"]
    saved = json.loads(z.read("graphene/graphene_fit.json"))
    assert saved["parameters"]["v_C_pz-C_pz_ppp_0"] == pytest.approx(res["params"]["v_C_pz-C_pz_ppp_0"])

    # "Starting values from a saved fit" and "Use saved parameters (no refit)"
    pf = client.post("/api/skfitter/paramfile", headers=alice, json={"file_id": res["files"]["graphene_fit.json"]}).json()
    assert pf["ok"] and pf["params"]["v_C_pz-C_pz_ppp_0"] == pytest.approx(res["params"]["v_C_pz-C_pz_ppp_0"])
    load = submit(client, alice, project, "skfitter.load", fit_params(dft_job, param_file=res["files"]["graphene_fit.txt"],
                                                                      seed="graphene")).json()
    assert load["status"] == "succeeded", load
    assert load["result"]["rmse_meV"] == pytest.approx(res["rmse_meV"], rel=1e-6)
    assert load["result"]["loaded_from"] == "graphene_fit.txt"
    assert figure_names(client, alice, load["result"]) == ["graphene_1_fit_vs_dft"]      # no fit progress: no fit
    other = submit(client, alice, project, "skfitter.load", fit_params(dft_job, cfg=dict(CFG, n_neighbors=3),
                   param_file=res["files"]["graphene_fit.json"], seed="graphene")).json()
    assert other["status"] == "failed" and "different settings" in other["error"]


def test_fit_limits(client, alice, project, dft_job):
    for opts, limit in (({"method": "de"}, "skfitter.differential_evolution"), ({"n_starts": 20}, "skfitter.max_ls_starts"),
                        ({"refine_max_nfev": 1000}, "skfitter.max_ls_evaluations")):
        r = submit(client, alice, project, "skfitter.fit", fit_params(dft_job, opts=opts, seed="g"))
        assert r.status_code == 403 and r.json()["limit"] == limit
    r = submit(client, alice, project, "skfitter.fit", fit_params(dft_job, opts=OPTS, seed="g",
                                                                  bounds={"v_C_pz-C_pz_ppp_0": [2, 1]}))
    assert r.status_code == 422 and "lower bound" in r.json()["detail"]
    r = submit(client, alice, project, "skfitter.fit", fit_params(dft_job, opts=OPTS, seed=" "))
    assert r.status_code == 422 and "seedname" in r.json()["detail"]
    r = submit(client, alice, project, "skfitter.dft", {"dft": {"code": "vasp", "files": {"vasprun": "x"}}, "seed": "a"})
    assert r.status_code == 422 and "KPOINTS" in r.json()["detail"]
    assert client.post("/api/jobs", headers=alice, json={"kind": "skfitter.fit",
                       "params": fit_params(dft_job, opts=OPTS, seed="g")}).status_code == 422      # needs a project


def test_stop_keeps_the_best_parameters(client, alice, project, dft_job, monkeypatch):
    """Cancel during a fit = the desktop's "Stop and keep the best so far": the job succeeds with what it has."""
    from prayoga_server import jobs as JB
    calls = {"n": 0}

    def cancelled(self):
        calls["n"] += 1
        return calls["n"] > 25

    monkeypatch.setattr(JB.JobContext, "cancelled", cancelled)
    job = submit(client, alice, project, "skfitter.fit", fit_params(dft_job, opts=dict(OPTS, n_starts=8), seed="g")).json()
    assert job["status"] == "succeeded", job
    assert job["result"]["cancelled"] is True and "Stopped by the user" in job["result"]["stop_reason"]
    assert np.isfinite(job["result"]["rmse_meV"])


# -- step 4: Wannier export and properties (Advanced plan) -----------------------------------------------------------
RETIRED = [dict(kind="bc", source="sk", mode="path", component="z", dk=0.02),
           dict(kind="sbc", source="sk", dk=0.05),
           dict(kind="ahc", source="sk", nk=[12, 12, 1], emin=-1, emax=1, num_efermi=11),
           dict(kind="shc", source="sk", nk=[4, 4, 1]),
           dict(kind="shc_T", source="sk", nk=[4, 4, 1], temperatures=[10])]
BANDS = dict(kind="bands", source="wb")


@pytest.fixture
def advanced(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    return alice


def _fit(client, h, project, dft_job):
    fit = submit(client, h, project, "skfitter.fit", fit_params(dft_job, opts=OPTS, seed="graphene")).json()
    assert fit["status"] == "succeeded", fit
    return fit["result"]


def test_export_and_band_check_need_the_advanced_plan(client, alice, project, dft_job):
    res = _fit(client, alice, project, dft_job)
    ref = fit_params(dft_job, seed="graphene", param_file=res["param_file"])
    r = submit(client, alice, project, "skfitter.export", dict(ref, kmesh=[12, 12, 1]))
    assert r.status_code == 403 and r.json()["limit"] == "properties.geometric.enabled"
    r = submit(client, alice, project, "skfitter.properties", dict(ref, specs=[BANDS]))
    assert r.status_code == 403 and r.json()["limit"] == "properties.geometric.enabled"


def test_property_calculations_moved_to_properties(client, advanced, project, dft_job):
    """M3f: step 4 keeps the Wannier export and its band check; Berry curvature, AHC and SHC are refused with a
    pointer to Properties, which computes them from the same fit (POST /properties/continue)."""
    h = advanced
    res = _fit(client, h, project, dft_job)
    ref = fit_params(dft_job, seed="graphene", param_file=res["param_file"])
    for spec in RETIRED:
        r = submit(client, h, project, "skfitter.properties", dict(ref, specs=[spec]))
        assert r.status_code == 422 and "now computed in Properties" in r.json()["detail"], (spec, r.json())
    for spec, text in ((dict(kind="magic"), "kind"), (dict(kind="bands", source="sk"), "bands source"), (BANDS, "Export the Wannier")):
        r = submit(client, h, project, "skfitter.properties", dict(ref, specs=[spec]))
        assert r.status_code == 422 and text in r.json()["detail"], r.json()
    r = submit(client, h, project, "skfitter.properties", dict(ref, specs=[]))
    assert r.status_code == 422 and "band check" in r.json()["detail"]
    # the same fit in Properties
    fit_job = next(j["id"] for j in client.get(f"/api/projects/{project}", headers=h).json()["jobs"]
                   if j["kind"] == "skfitter.fit" and j["status"] == "succeeded")
    p = client.post("/api/properties/continue", headers=h, json={"fit_job": fit_job}).json()
    assert p["product"] == "properties" and "continued_from" not in p["settings"]     # not an illustrative project
    mem = p["settings"]["properties"]
    assert mem["source"]["fit_job"] == fit_job and "preset" not in mem
    model = client.get(f"/api/jobs/{mem['model_job']}", headers=h).json()
    assert model["status"] == "succeeded", model
    j = submit(client, h, p["id"], "properties.geometric", {"model_file": model["result"]["model_file"], "calculations": [
        {"calculator": "geometric.berry_curvature", "inputs": {"dk": 0.02}}]}).json()
    assert j["status"] == "succeeded", j
    assert client.post("/api/properties/continue", headers=h, json={"fit_job": "nope"}).status_code == 404


def _desktop_fitter(tmp_path):
    import skfitter.workflow as J
    proj = tmp_path / "desktop"
    dft = J.prepare_project(str(proj), "vasp", {"vasprun": os.path.join(DATA, "vasprun.xml"),
                                                "kpoints": os.path.join(DATA, "KPOINTS")}, lambda *a: None, lambda *a: None)
    fitter = J.run_fit_job(dict(CFG), dict(OPTS), {}, {}, str(proj), "graphene", lambda *a: None, lambda *a: None,
                           lambda: False, log=lambda *a: None, dft=dft)["fitter"]
    from prayoga_server.products.skfitter import _J
    _J().export_wannier(fitter, "graphene", str(proj), None, log=lambda *a: None)     # PRAYOGA's stand-in
    return fitter, proj


def test_wannierberri_status_is_reported(client, alice):
    f = client.get("/api/skfitter/forms", headers=alice).json()
    assert set(f["wannierberri"]) == {"ok", "version", "flavour", "message"}
    assert f["wannierberri"]["ok"] or "WannierBerri" in f["wannierberri"]["message"]


def _wb_ok():
    try:
        from prayoga_server.products.skfitter import wannierberri_status
        return wannierberri_status()["ok"]
    except Exception:  # noqa: BLE001
        return False


def test_band_check_matches_the_desktop_and_stops(client, advanced, project, dft_job, tmp_path, monkeypatch):
    """The band check of the export: since SKFitter 1.1 the written model is read back and compared with SKFitter's
    bands (skfitter.wannier.compare_bands, PRAYOGA's stand-in for the old WannierBerri band plot)."""
    from prayoga_server.products.skfitter import _J
    J = _J()
    h = advanced
    res = _fit(client, h, project, dft_job)
    ref = fit_params(dft_job, seed="graphene", param_file=res["param_file"])
    exp = submit(client, h, project, "skfitter.export", dict(ref, kmesh=[12, 12, 1])).json()
    assert exp["status"] == "succeeded", exp
    assert exp["result"]["names"] == {"tb": "graphene_tb.dat", "hr": "graphene_hr.dat", "centres": "graphene_centres.xyz",
                                      "check": "graphene_wannier_check.json", "png": "graphene_wannier_bands.png",
                                      "zip": "graphene_wannier.zip"}
    job = submit(client, h, project, "skfitter.properties", dict(ref, specs=[BANDS], wannier=exp["result"]["files"])).json()
    assert job["status"] == "succeeded", (job.get("error"), job.get("log", "")[-3000:])
    (item,) = job["result"]["items"]
    assert item["tag"] == "wb_bands" and item.get("png") and not item.get("error"), item
    fitter, proj = _desktop_fitter(tmp_path)
    d = J.run_property(fitter, normalize_spec(BANDS, True, True), str(proj), "graphene", lambda *a: None,
                       lambda *a: None, lambda: False)
    assert [list(r) for r in item["summary"]] == [[str(k), str(v)] for k, v in d["summary"]]
    # Cancel stops after the current step and keeps what is done
    from prayoga_server import jobs as JB
    published = {"n": 0}
    publish = JB.JobContext.publish

    def publish_and_count(self, partial):
        published["n"] += 1
        publish(self, partial)

    monkeypatch.setattr(JB.JobContext, "publish", publish_and_count)
    monkeypatch.setattr(JB.JobContext, "cancelled", lambda self: published["n"] >= 1)
    job = submit(client, h, project, "skfitter.properties",
                 dict(ref, specs=[BANDS, BANDS], wannier=exp["result"]["files"])).json()
    assert job["status"] == "succeeded", job
    assert job["result"]["stopped"] == "Stopped by the user." and len(job["result"]["items"]) == 1


def test_per_shell_hoppings(client, alice, project, dft_job):
    """Fit set-up "Hopping integrals vs distance": per neighbour shell, independent integrals and no η."""
    cfg = dict(CFG, hopping_mode="shell")
    model = submit(client, alice, project, "skfitter.model", fit_params(dft_job, cfg=cfg)).json()
    assert model["status"] == "succeeded", model
    m = model["result"]
    assert m["param_keys"] == ["e_orbit0_C_pz", "v_C_pz-C_pz_ppp_0", "v_C_pz-C_pz_ppp_1"]
    assert m["cfg"]["hopping_mode"] == "shell" and m["env"]["hopping_mode"] == "shell"
    assert len(m["env"]["shell_distances"]) == 2 and m["env"]["shell_distances"][0] == pytest.approx(m["env"]["d0"])
    fit = submit(client, alice, project, "skfitter.fit", fit_params(dft_job, cfg=cfg, opts=OPTS, initial=m["initial"],
                                                                     bounds=m["bounds"], seed="graphene_sh")).json()
    assert fit["status"] == "succeeded", fit
    pm = client.post("/api/skfitter/parammap", headers=alice,
                     json={"job_id": dft_job["id"], "fit_job_id": fit["id"]}).json()
    assert pm["hopping_mode"] == "shell"
    second = [b for b in pm["bonds"] if b["dist"] > 1.1 * pm["d0"]][0]
    row = [r for r in second["integrals"] if r["key"] == "v_C_pz-C_pz_ppp"][0]
    assert row["shell_key"] == "v_C_pz-C_pz_ppp_1" and row["value"] == pytest.approx(fit["result"]["params"]["v_C_pz-C_pz_ppp_1"])
    bad = submit(client, alice, project, "skfitter.model", fit_params(dft_job, cfg=dict(CFG, hopping_mode="spline")))
    assert bad.status_code == 422


def test_dft_band_plot_as_a_frozen_view(client, alice, dft_job):
    """Classes, Freeze & attach on the DFT step: the band plot as a view (fig:dft_bands), and its "Single orbital"
    colouring as the weights of that orbital (mode weights), from the stored DFT data."""
    from prayoga_server import freeze_sources as FS
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job
    with session_factory()() as s:
        job = s.get(Job, dft_job["id"])
        plain = dict((t, v) for t, _, v in FS.views_for_job(job))
        coloured = dict((t, v) for t, _, v in FS.views_for_job(job, group="All pz"))
        assert FS.views_for_job(job, group="Xx pz")[0][2].get("weights") is None
    v = plain["fig:dft_bands"]
    assert v["type"] == "bands" and "weights" not in v and [lab for _, lab in v["ticks"]] == ["Γ", "M", "K", "Γ"]
    assert len(v["energies"]) == len(v["x"])
    w = coloured["fig:dft_bands"]["weights"]["All pz"]
    assert len(w) == len(v["x"]) and len(w[0]) == len(v["energies"][0]) and 0 <= min(map(min, w)) <= max(map(max, w)) <= 1
    out, kept = FS.apply_view_state(coloured["fig:dft_bands"], {"mode": "weights", "group": "All pz", "y_range": [-3, 3]})
    assert out["colors"]["label"] == "weight: All pz" and kept == {"y_range": [-3.0, 3.0], "mode": "weights", "group": "All pz"}
    with pytest.raises(ValueError):
        FS.apply_view_state(v, {"mode": "weights", "group": "All pz"})
