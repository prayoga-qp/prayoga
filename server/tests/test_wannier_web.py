# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The Wannier sub-module of Tight Binding on the server (W2): the jobs wannier.qe (route A), wannier.w90 (route B),
wannier.restart and wannier.model, their plan limits, and the routes of /api/wannier (status, check with a DFT run's
bands, windows from its projections, runs, report, band plot). The DFT module keeps each run's charge density (without
the wavefunctions) for dft.density_retention_days, so route A can start from a finished run without a new SCF.

With the stand-in pw.x / projwfc.x of test_dft_web (tests/fake_qe.py): the density kept, check and windows on the hBN
run. With wannier90.x on PATH: route B on Wannier90's test case 11 (Si), a restart, the model made again. With
Quantum ESPRESSO too (pw.x, projwfc.x, pw2wannier90.x on PATH and PRAYOGA_WANNIER_PSEUDO: a folder with
Si.pbe-n-van.UPF): route A from a finished DFT run, end to end.
"""
import datetime
import gzip
import io
import json
import os
import re
import shutil
import sys
import zipfile

import pytest

from conftest import ROOT, upload

TESTS = os.path.join(ROOT, "tests")
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)
HBN = os.path.join(ROOT, "examples", "skfitter", "hbn-valley")
W90_DATA = os.path.join(ROOT, "tests", "data", "wannier90_examples")
posix = pytest.mark.skipif(os.name != "posix", reason="stand-in programs need a POSIX shell")
needs_hbn = pytest.mark.skipif(not os.path.isfile(os.path.join(HBN, "qe_bands.xml")), reason="no hBN example data")
needs_w90 = pytest.mark.skipif(shutil.which("wannier90.x") is None, reason="wannier90.x not on PATH")
W90_PSEUDO = os.environ.get("PRAYOGA_WANNIER_PSEUDO")              # read now: the env fixture clears PRAYOGA_*
QE_NP = os.environ.get("PRAYOGA_QE_NP", "1")
needs_qe = pytest.mark.skipif(not (shutil.which("wannier90.x") and shutil.which("pw.x") and shutil.which("projwfc.x")
                                   and shutil.which("pw2wannier90.x") and W90_PSEUDO),
                              reason="needs Quantum ESPRESSO, Wannier90 and PRAYOGA_WANNIER_PSEUDO")


def _bindir(tmp_path, fake: bool):
    """A folder with pw.x / projwfc.x (stand-ins, or the real ones) and the real wannier90.x / pw2wannier90.x."""
    bindir = tmp_path / "qe-bin"
    bindir.mkdir(exist_ok=True)
    fake_py = os.path.join(TESTS, "fake_qe.py")
    for prog, arg in (("pw.x", "pw"), ("projwfc.x", "projwfc")):
        p = bindir / prog
        if fake:
            p.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{fake_py}" {arg} "$@"\n')
            p.chmod(0o755)
        elif shutil.which(prog):
            p.symlink_to(shutil.which(prog))
    for prog in ("wannier90.x", "pw2wannier90.x"):
        if shutil.which(prog):
            (bindir / prog).symlink_to(shutil.which(prog))
    return str(bindir)


@pytest.fixture
def qe(env, tmp_path, monkeypatch):
    from _qe_fixtures import make_library
    pseudo = make_library(str(tmp_path / "pseudo"))
    monkeypatch.setenv("FAKE_QE_DATA", HBN)
    monkeypatch.setenv("FAKE_QE_DELAY", "0.001")
    monkeypatch.setenv("FAKE_QE", "")
    env(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([pseudo]),
        PRAYOGA_QE_BIN_DIR=_bindir(tmp_path, fake=True), PRAYOGA_QE_NPROCS="1")
    return pseudo


@pytest.fixture
def advanced(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    return alice


def project(client, h, name="w", product="wannier"):
    r = client.post("/api/projects", headers=h, json={"product": product, "name": name})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def submit(client, h, pid, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": pid, "params": params})


HBN_RECIPE = {"format": "prayog-wannier-recipe", "version": 1, "seed": "hbn", "mesh": [6, 6, 1],    # the pi bands
              "projections": {"B": ["pz"], "N": ["pz"]}, "exclude_bands": [1], "num_bands": 8,
              "windows": {"outer": [-8.0, 8.0], "frozen": [-1.0, 1.0]}}


# == the DFT module keeps the charge density ========================================================================
@posix
@needs_hbn
def test_dft_run_keeps_its_density(qe, client, advanced, admin):
    h = advanced
    pid = project(client, h, "hbn", product="dft")
    job = submit(client, h, pid, "dft.qe", {"template": "hbn", "seed": "hbn"}).json()
    assert job["status"] == "succeeded", job.get("error")
    r = job["result"]
    assert r["qe"]["density_prefix"] and r["qe_files"]["qe_density.zip"]
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{r['qe_files']['qe_density.zip']}/download",
                                              headers=h).content))
    names = z.namelist()
    assert any(n.endswith("charge-density.dat") for n in names)
    assert not any(os.path.basename(n).startswith("wfc") for n in names)           # no wavefunctions
    files = {f["name"]: f for f in client.get(f"/api/projects/{pid}", headers=h).json()["files"]}

    def days(f):
        return (datetime.datetime.fromisoformat(f["expires_at"].rstrip("Z"))
                - datetime.datetime.fromisoformat(f["created_at"].rstrip("Z"))).days
    me = client.get("/api/me", headers=h).json()["limits"]
    assert days(files["hbn_qe_density.zip"]) == me["dft.density_retention_days"] == 30
    assert days(files["hbn_qe_bands.xml"]) == me["storage.result_retention_days"] > 30
    st = client.get("/api/wannier", headers=h).json()
    assert st["density_retention_days"] == 30 and st["route_a_allowed"] is True
    assert st["limits"]["wannier.max_wann"]["value"] == 200


@posix
def test_a_run_from_an_earlier_scf_lends_that_density(qe, client, advanced):
    """A DFT run made with "From this SCF" keeps no density of its own: a Wannier run from it uses the density of the
    run it started from (the same SCF), not a new SCF."""
    from prayoga_server import db as D
    from prayoga_server.models import User
    from prayoga_server.products.wannier import dft_run_info
    h = advanced
    pid = project(client, h, "hbn", product="dft")
    first = submit(client, h, pid, "dft.qe", {"template": "hbn", "seed": "hbn"}).json()
    assert first["status"] == "succeeded", first.get("error")
    recipe = client.get("/api/dft/templates/hbn", headers=h).json()["recipe"]
    second = submit(client, h, pid, "dft.qe", {"recipe": recipe, "seed": "hbn_bands2", "from_run": first["id"]}).json()
    assert second["status"] == "succeeded", second.get("error")
    assert "qe_density.zip" not in second["result"]["qe_files"]
    with D.session_factory()() as s:
        u = s.query(User).filter(User.email == "alice@example.org").one()
        d = dft_run_info(s, u, second["id"])
        mine = dft_run_info(s, u, first["id"])
    assert d["files"]["qe_density.zip"] == first["result"]["qe_files"]["qe_density.zip"] == mine["files"]["qe_density.zip"]
    assert d["density_from"]["job_id"] == first["id"] and d["prefix"] is None
    assert "density_from" not in mine


# == plan limits ======================================================================================================
@posix
def test_base_plan_and_limits(qe, client, alice):
    st = client.get("/api/wannier", headers=alice).json()
    assert st["route_a_allowed"] is False and st["limits"]["wannier.max_kpoints"]["value"] == 400
    pid = project(client, alice)
    rec = dict(HBN_RECIPE, source={"qe_recipe": "hbn"})
    r = submit(client, alice, pid, "wannier.qe", {"recipe": rec})
    assert r.status_code == 403 and r.json()["limit"] == "wannier.qe_run"
    big = dict(rec, mesh=[8, 8, 8])
    c = client.post("/api/wannier/check", headers=alice, json={"recipe": big}).json()
    assert not c["ok"] and any(i["code"] == "limit.max_kpoints" for i in c["issues"])
    assert c["kpoints"] == 512 and c["num_wann"] == 2
    # route B: the .win's sizes against the plan
    win = "num_wann = 40\nnum_bands = 40\nmp_grid = 4 4 4\n"
    ids = {k: upload(client, alice, pid, f"x.{k}", win.encode() if k == "win" else b"0" * 100).json()["id"]
           for k in ("win", "amn", "mmn", "eig")}
    r = submit(client, alice, pid, "wannier.w90", {"files": ids, "efermi": 0.0, "seed": "x"})
    assert r.status_code == 403 and r.json()["limit"] == "wannier.max_wann"
    r = submit(client, alice, pid, "wannier.w90", {"files": {k: v for k, v in ids.items() if k != "eig"}})
    assert r.status_code == 422 and ".eig" in r.json()["detail"]


def test_recipe_file_parse_and_check_yaml(env, client, alice):
    """A recipe file (YAML or JSON) read for the page: its YAML back, a DFT run as the source when it has none, and the
    check returns the recipe as YAML (the text the Run step shows and lets the user edit)."""
    text = "format: prayog-wannier-recipe\nversion: 1\nseed: gaas  # comment\nmesh: [4, 4, 4]\nprojections:\n  Ga: [sp3]\n"
    r = client.post("/api/wannier/parse", headers=alice, json={"text": text}).json()
    assert r["recipe"]["seed"] == "gaas" and r["recipe"]["projections"] == {"Ga": ["sp3"]} and r["notes"] == []
    assert "source" not in r["recipe"] and "seed: gaas" in r["yaml"]
    r = client.post("/api/wannier/parse", headers=alice, json={"text": text + "source: {qe_recipe: hbn}\n",
                                                               "dft_run": "a" * 32}).json()
    assert r["recipe"]["source"] == {"dft_run": "a" * 32} and "qe_recipe" in r["notes"][0]
    r = client.post("/api/wannier/parse", headers=alice, json={"text": json.dumps({"seed": "x", "source": {"dft_run": "b" * 32}}),
                                                               "dft_run": "a" * 32}).json()
    assert r["recipe"]["source"] == {"dft_run": "b" * 32} and r["notes"] == []
    for bad in ("seed: [1, 2\n", "- a list\n- not a mapping\n", "{not json"):
        assert client.post("/api/wannier/parse", headers=alice, json={"text": bad}).status_code == 422
    assert client.post("/api/wannier/parse", headers=alice, json={"text": "a: 1", "fmt": "toml"}).status_code == 422
    rec = dict(HBN_RECIPE, source={"qe_recipe": "hbn"})
    c = client.post("/api/wannier/check", headers=alice, json={"recipe": rec}).json()
    assert "format: prayog-wannier-recipe" in c["yaml"] and "qe_recipe: hbn" in c["yaml"]


def test_available_with_a_separate_qe_worker(env, client, alice, tmp_path, monkeypatch):
    """The docker stacks: the API's image has no QE (no qe_bin_dir, nothing on its PATH); the QE worker's image ships
    wannier90.x, so a server with a QE worker offers Wannier90. With qe_bin_dir the file itself decides."""
    from prayoga_server import config

    def status(**settings):
        for k, v in settings.items():
            monkeypatch.setenv(k, v)
        config.get_settings.cache_clear()
        return client.get("/api/wannier", headers=alice).json()["available"]

    monkeypatch.setenv("PATH", str(tmp_path))                 # no wannier90.x on this process's PATH
    assert status(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_BIN_DIR="") is True
    assert status(PRAYOGA_QE_AVAILABLE="false") is False
    empty = tmp_path / "bin"
    empty.mkdir()
    assert status(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_BIN_DIR=str(empty)) is False
    (empty / "wannier90.x").write_text("")
    assert status() is True


def test_wannier_switched_off(env, client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    r = client.patch(f"/api/admin/users/{uid}", headers=admin, json={"set_overrides": {"wannier.enabled": False}})
    assert r.status_code == 200, r.text
    assert client.get("/api/wannier", headers=alice).status_code == 403
    assert client.get("/api/wannier/runs", headers=alice).status_code == 403


# == check and windows on a DFT run ==================================================================================
@posix
@needs_hbn
def test_check_and_windows_from_a_dft_run(qe, client, advanced):
    h = advanced
    dft = submit(client, h, project(client, h, "hbn", product="dft"), "dft.qe", {"template": "hbn", "seed": "hbn"}).json()
    assert dft["status"] == "succeeded", dft.get("error")
    c = client.post("/api/wannier/check", headers=h, json={"recipe": HBN_RECIPE, "dft_run": dft["id"]}).json()
    assert c["num_wann"] == 2 and c["num_bands"] == 8 and c["kpoints"] == 36
    assert c["efermi_eV"] == pytest.approx(dft["result"]["qe"]["fermi_energy_eV"], abs=1e-6)
    assert c["win"], c["issues"]
    assert re.search(r"num_wann\s*= 2", c["win"]) and "B:pz" in c["win"] and "begin kpoint_path" in c["win"]
    assert "K'" not in c["win"] and " Kp " in c["win"]                    # Wannier90 reads no quotes
    # a frozen window with more bands than Wannier functions is refused on the run's bands
    bad = dict(HBN_RECIPE, windows={"outer": [-8.0, 8.0], "frozen": [-8.0, 1.0]})       # pi and sigma
    c2 = client.post("/api/wannier/check", headers=h, json={"recipe": bad, "dft_run": dft["id"]}).json()
    assert not c2["ok"] and any(i["code"] == "windows.frozen_too_many" for i in c2["issues"])
    assert c2["win"] is None
    w = client.post("/api/wannier/windows", headers=h, json={"dft_run": dft["id"],
                                                             "projections": {"B": ["pz"], "N": ["pz"]}}).json()
    win = w["windows"]
    assert win["outer"][0] < 0 < win["outer"][1]
    ch = w["channels"]["up"]
    assert len(ch["projectability"]) == 12 and 0 < ch["count"] <= 2.01                  # pz on B and N: ~2 states
    assert len(ch["energies"]) == 12 and len(ch["energies"][0]) == len(w["x"]) == len(dft["result"]["x"])
    assert w["tick_labels"] == dft["result"]["tick_labels"]
    ok = client.post("/api/wannier/check", headers=h, json={"recipe": dict(HBN_RECIPE, windows=win),
                                                            "dft_run": dft["id"]}).json()
    assert not any(i["code"].startswith("windows.") and i["level"] == "error" for i in ok["issues"]), ok["issues"]
    sp3 = client.post("/api/wannier/windows", headers=h, json={"dft_run": dft["id"], "projections": {"B": ["sp2"]}})
    assert sp3.status_code == 200 and sp3.json()["windows"]
    assert client.post("/api/wannier/windows", headers=h,
                       json={"dft_run": dft["id"], "projections": {"Si": ["sp3"]}}).status_code == 422
    assert client.post("/api/wannier/windows", headers=h,
                       json={"dft_run": "nope", "projections": {"B": ["pz"]}}).status_code == 404
    # route A from this run: the run's own recipe and files are looked up on the server (a fake one is replaced)
    pid = project(client, h)
    r = submit(client, h, pid, "wannier.qe", {"recipe": dict(HBN_RECIPE, source={"dft_run": dft["id"]}),
                                              "_dft": {"files": {"qe_density.zip": "someone-elses"}}}).json()
    assert r["params"]["dft_run"] == dft["id"] and r["params"]["_dft"]["job_id"] == dft["id"]
    assert r["params"]["_dft"]["files"]["qe_density.zip"] == dft["result"]["qe_files"]["qe_density.zip"]
    # the stand-in pw.x has no nscf: the job fails, with the step named
    assert r["status"] == "failed" and r["error"]


# == route B, restart, model ========================================================================================
def _si11_ids(client, h, pid):
    ids = {}
    for role in ("amn", "mmn", "eig"):
        with open(os.path.join(W90_DATA, f"si11.{role}.gz"), "rb") as fh:
            ids[role] = upload(client, h, pid, f"si11.{role}.gz", fh.read()).json()["id"]
    with open(os.path.join(W90_DATA, "si11.win"), "rb") as fh:
        ids["win"] = upload(client, h, pid, "si11.win", fh.read()).json()["id"]
    return ids


@posix
@needs_w90
def test_route_b_restart_and_model(qe, client, alice):
    h = alice                                                       # route B is on the Base plan
    pid = project(client, h, "si")
    job = submit(client, h, pid, "wannier.w90", {"files": _si11_ids(client, h, pid), "efermi": 6.5, "seed": "si"}).json()
    assert job["status"] == "succeeded", (job.get("error"), job.get("log", "")[-2000:])
    assert job["queue"] == "qe"
    r = job["result"]
    assert r["route"] == "B" and r["num_wann"] == 4 and r["seeds"] == ["si"]
    omega_bohr2 = r["quality"]["si"]["spreads"]["Total"] / 0.529177210903 ** 2
    assert omega_bohr2 == pytest.approx(22.738497, abs=1e-3)               # Wannier90's benchmark
    assert {"si.win", "si.wout", "si_hr.dat", "si.chk", "si.eig", "wannier_run.zip"} <= set(r["files"])
    assert r["model_file"] and r["bands_file"]                            # W4c: a band plot for route B too
    figs = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{r['figures_file']}/download", headers=h).content))
    assert sorted(figs.namelist()) == [f"si/si_{n}.{x}" for n in ("1_bands", "2_convergence", "3_decay")
                                       for x in ("png", "svg")]           # every plot of the result step
    assert "Wannier model vs DFT" in figs.read("si/si_1_bands.svg").decode() and \
        f"run {job['id'][:12]}" in figs.read("si/si_3_decay.svg").decode()
    run_zip = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{r['files']['wannier_run.zip']}/download",
                                                    headers=h).content))
    names = run_zip.namelist()
    assert {"si.win", "si.wout", "si_hr.dat", "si_model.json", "wannier_summary.json"} <= set(names)
    raw_model = client.get(f"/api/files/{r['model_file']}/download", headers=h).content
    model = json.loads(raw_model)
    assert model["kind"] == "wannier"
    from prayoga_tb.io import model_sha256                    # the run records its model's canonical hash
    assert json.loads(run_zip.read("wannier_summary.json"))["model_sha256"] == model_sha256(raw_model)

    rep = client.get(f"/api/wannier/runs/{job['id']}/report", headers=h).json()
    ch = rep["channels"]["si"]
    assert len(ch["spreads"]["each"]) == 4 and len(ch["centres"]) == 4
    assert ch["band_error_mesh"]["max"] < 1e-3
    assert len(ch["decay"]["distance"]) == len(ch["decay"]["max_hopping"]) > 10
    b = client.get(f"/api/wannier/runs/{job['id']}/bands", headers=h).json()        # the structure's path, mesh points
    assert b["dft"]["source"] == "structure" and [t[1] for t in b["dft"]["ticks"]][:3] == ["Γ", "X", "W"]
    assert len(b["dft"]["points"]["si"]["x"]) > 5 and len(b["model"]["si"]) == 4

    runs = client.get("/api/wannier/runs", headers=h).json()
    assert [x["job_id"] for x in runs] == [job["id"]] and runs[0]["model_file"] == r["model_file"]
    assert runs[0]["project_name"] == "si" and runs[0]["omega"]["si"] == pytest.approx(r["quality"]["si"]["spreads"]["Total"])

    # more iterations from the .chk
    rs = submit(client, h, pid, "wannier.restart", {"job": job["id"], "localise": 20}).json()
    assert rs["status"] == "succeeded", (rs.get("error"), rs.get("log", "")[-2000:])
    assert rs["result"]["restarted_from"] == job["id"] and rs["result"]["model_file"] != r["model_file"]
    # the model again, with a hopping cut-off
    m = submit(client, h, pid, "wannier.model", {"job": job["id"], "hop_cutoff": 0.01}).json()
    assert m["status"] == "succeeded", m.get("error")
    assert m["result"]["route"] == "model" and m["result"]["num_orbitals"] == 4
    assert m["result"]["n_hoppings"] < model_hoppings(client, h, r["model_file"])
    # route C: an uploaded _hr.dat and .wout
    hr = client.get(f"/api/files/{r['files']['si_hr.dat']}/download", headers=h).content
    wout = client.get(f"/api/files/{r['files']['si.wout']}/download", headers=h).content
    c = submit(client, h, pid, "wannier.model", {"hr": upload(client, h, pid, "x_hr.dat", hr).json()["id"],
                                                 "wout": upload(client, h, pid, "x.wout", wout).json()["id"],
                                                 "efermi": 6.5, "seed": "x"}).json()
    assert c["status"] == "succeeded", c.get("error")
    assert c["result"]["route"] == "C" and c["result"]["num_orbitals"] == 4
    # "Continue in Properties": a new project with a copy of the run's model
    np_ = client.post(f"/api/wannier/runs/{job['id']}/continue", headers=h, json={"target": "properties"})
    assert np_.status_code == 201, np_.text
    np_ = np_.json()
    assert np_["product"] == "properties" and np_["name"] == "si - properties"
    mem = np_["settings"]["properties"]
    assert mem["source"] == {"kind": "wannier", "name": "si", "spin": "none"} and mem["wannier_run"] == job["id"]
    mj = client.get(f"/api/jobs/{mem['model_job']}", headers=h).json()
    assert mj["status"] == "succeeded", mj.get("error")
    assert mj["result"]["model_file"] != r["model_file"] and mj["result"]["wannier_run"] == job["id"]
    files = {f["id"]: f for f in client.get(f"/api/projects/{np_['id']}", headers=h).json()["files"]}
    assert files[mj["result"]["model_file"]]["name"] == "si_model.json"
    assert client.post(f"/api/wannier/runs/{job['id']}/continue", headers=h, json={"target": "dft"}).status_code == 422
    proj = client.get(f"/api/wannier/projects/{pid}/runs", headers=h).json()
    assert len(proj) == 4 and proj[-1]["job_id"] == job["id"]          # (the Properties job is in its own project)
    # one Wannier job at a time, someone else's run refused
    bob = client.post("/api/auth/dev-login", json={"email": "bob@example.org"}).json()["access_token"]
    hb = {"Authorization": f"Bearer {bob}"}
    assert client.get(f"/api/wannier/runs/{job['id']}/report", headers=hb).status_code == 404
    r2 = submit(client, hb, project(client, hb), "wannier.restart", {"job": job["id"]})
    assert r2.status_code == 422


def model_hoppings(client, h, fid):
    sys.path.insert(0, os.path.join(ROOT, "tb"))
    import tempfile
    from prayoga_tb import load_model
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "m.json")
        with open(p, "wb") as fh:
            fh.write(client.get(f"/api/files/{fid}/download", headers=h).content)
        return load_model(p).n_hoppings


@posix
@needs_w90
def test_route_b_upload_limit(qe, client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"set_overrides": {"wannier.max_upload_mb": 0}})
    pid = project(client, alice)
    r = submit(client, alice, pid, "wannier.w90", {"files": _si11_ids(client, alice, pid)})
    assert r.status_code == 403 and r.json()["limit"] == "wannier.max_upload_mb"


# == route A end to end, from a finished DFT run =====================================================================
SI_QE = {"format": "prayog-qe-recipe", "version": 1, "name": "Si for Wannier90",
         "structure": {"lattice": {"ibrav": 0, "vectors": [[0, 2.7155, 2.7155], [2.7155, 0, 2.7155],
                                                           [2.7155, 2.7155, 0]]},
                       "positions": "crystal", "atoms": [["Si", 0, 0, 0], ["Si", 0.25, 0.25, 0.25]]},
         "species": {"Si": {"pseudo": "Si.pbe-n-van.UPF"}}, "spin": "none", "cutoffs": {"ecutwfc": 25, "ecutrho": 200},
         "occupations": {"kind": "fixed"}, "scf": {"kmesh": [6, 6, 6]},
         "bands": {"nbnd": 12, "path": {"units": "crystal_b", "points": [[0.5, 0.5, 0.5, 20, "L"], [0, 0, 0, 20, "G"],
                                                                         [0.5, 0, 0.5, 1, "X"]]}}}


@posix
@needs_qe
def test_route_a_from_a_dft_run(env, client, advanced, tmp_path, monkeypatch):
    monkeypatch.setenv("OMPI_ALLOW_RUN_AS_ROOT", "1")
    monkeypatch.setenv("OMPI_ALLOW_RUN_AS_ROOT_CONFIRM", "1")
    env(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([W90_PSEUDO]),
        PRAYOGA_QE_BIN_DIR=_bindir(tmp_path, fake=False), PRAYOGA_QE_NPROCS=QE_NP)
    h = advanced
    dft = submit(client, h, project(client, h, "si", product="dft"), "dft.qe", {"recipe": SI_QE, "seed": "si"}).json()
    assert dft["status"] == "succeeded", (dft.get("error"), dft.get("log", "")[-3000:])
    rec = {"format": "prayog-wannier-recipe", "version": 1, "seed": "si", "source": {"dft_run": dft["id"]},
           "mesh": [4, 4, 4], "projections": {"Si": ["sp3"]}, "num_bands": 12,
           "windows": {"outer": [-15.0, 12.0], "frozen": [-15.0, 1.0]}}
    c = client.post("/api/wannier/check", headers=h, json={"recipe": rec}).json()
    assert c["ok"], c["issues"]
    pid = project(client, h, "si wannier")
    job = submit(client, h, pid, "wannier.qe", {"recipe": rec}).json()
    assert job["status"] == "succeeded", (job.get("error"), job.get("log", "")[-3000:])
    r = job["result"]
    assert r["route"] == "A" and r["density_reused"] is True and r["dft_run"] == dft["id"]
    assert r["num_wann"] == 8 and r["converged"]["si"]["localisation"]
    assert r["quality"]["si"]["band_error_mesh"]["max"] < 1e-3
    b = client.get(f"/api/wannier/runs/{job['id']}/bands", headers=h).json()
    assert b["format"] == "prayoga-wannier-bands" and len(b["model"]["si"]) == 8
    assert len(b["dft"]["x"]) == 41 and [t[1] for t in b["dft"]["ticks"]] == ["L", "Γ", "X"]
    assert b["dft"]["energies"] and len(b["dft"]["energies"][0]) == 41
    figs = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{r['figures_file']}/download", headers=h).content))
    assert {n.split("/")[-1].rsplit(".", 1)[0] for n in figs.namelist()} == {"si_1_bands", "si_2_convergence",
                                                                            "si_3_decay"}
    # the QE time of the Wannier run counts in the DFT hours (the DFT run's and the Wannier run's wall time)
    def wall(j):
        return (datetime.datetime.fromisoformat(j["finished_at"].rstrip("Z"))
                - datetime.datetime.fromisoformat(j["started_at"].rstrip("Z"))).total_seconds()
    used = client.get("/api/wannier", headers=h).json()["budget"]["used"] * 3600
    assert used >= wall(dft) + wall(job) - 15                       # (hours rounded to 1e-3 = 3.6 s each)
    rs = submit(client, h, pid, "wannier.restart", {"job": job["id"], "localise": 20}).json()
    assert rs["status"] == "succeeded", (rs.get("error"), rs.get("log", "")[-2000:])
    b2 = client.get(f"/api/wannier/runs/{rs['id']}/bands", headers=h).json()
    assert b2["dft"]["energies"] == b["dft"]["energies"] and len(b2["model"]["si"]) == 8


@posix
@needs_qe
def test_postw90_files_kept_and_regenerated(env, client, advanced, tmp_path, monkeypatch):
    """postw90 in the recipe: the files in a zip of their own, with the versions; wannier.postw90 makes them for a
    finished run (a new Wannierisation from its DFT run: the old .chk would not fit a new nscf), also for a restart
    (its iterations added)."""
    monkeypatch.setenv("OMPI_ALLOW_RUN_AS_ROOT", "1")
    monkeypatch.setenv("OMPI_ALLOW_RUN_AS_ROOT_CONFIRM", "1")
    env(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([W90_PSEUDO]),
        PRAYOGA_QE_BIN_DIR=_bindir(tmp_path, fake=False), PRAYOGA_QE_NPROCS=QE_NP)
    h = advanced
    qe = dict(SI_QE, spin="noncollinear", bands=dict(SI_QE["bands"], nbnd=24))
    dft = submit(client, h, project(client, h, "si nc", product="dft"), "dft.qe", {"recipe": qe, "seed": "si"}).json()
    assert dft["status"] == "succeeded", (dft.get("error"), dft.get("log", "")[-3000:])
    rec = {"format": "prayog-wannier-recipe", "version": 1, "seed": "si", "source": {"dft_run": dft["id"]},
           "mesh": [4, 4, 4], "projections": {"Si": ["sp3"]}, "num_bands": 24,
           "windows": {"outer": [-15.0, 12.0], "frozen": [-15.0, 1.0]}}
    c = client.post("/api/wannier/check", headers=h, json={"recipe": dict(rec, postw90={"keep_files": True,
                                                                                        "spin": True})}).json()
    assert c["ok"], c["issues"]
    size = next(i for i in c["issues"] if i["code"] == "postw90.size")
    assert size["level"] == "note" and ".mmn" in size["message"] and "nntot ~8" in size["message"]
    pid = project(client, h, "si postw90")
    job = submit(client, h, pid, "wannier.qe", {"recipe": dict(rec, postw90={"keep_files": True, "spin": True})}).json()
    assert job["status"] == "succeeded", (job.get("error"), job.get("log", "")[-3000:])
    r = job["result"]
    p = r["postw90"]
    assert p["file"] == r["files"]["si_postw90_files.zip"] and set(p["files"]) == {
        "si.win", "si.nnkp", "si.chk", "si.eig", "si.mmn", "si.spn"}
    assert r["versions"]["wannier90"] == "3.1.0" and r["versions"]["pw2wannier90.x"]
    import io
    import zipfile
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{p['file']}/download", headers=h).content))
    assert "si.spn" in z.namelist() and "si.mmn" in z.namelist() and not any(n.endswith(".amn") for n in z.namelist())
    run = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{r['files']['wannier_run.zip']}/download",
                                                headers=h).content))
    assert not any(n.endswith((".mmn", ".spn")) for n in run.namelist())   # the normal download stays small
    # a run without them: wannier.postw90 makes them (and a restart's iterations are added)
    plain = submit(client, h, pid, "wannier.qe", {"recipe": rec}).json()
    assert plain["status"] == "succeeded" and plain["result"].get("postw90") is None
    rs = submit(client, h, pid, "wannier.restart", {"job": plain["id"], "localise": 10}).json()
    assert rs["status"] == "succeeded", (rs.get("error"), rs.get("log", "")[-2000:])
    g = submit(client, h, pid, "wannier.postw90", {"job": rs["id"], "spin": True}).json()
    assert g["status"] == "succeeded", (g.get("error"), g.get("log", "")[-3000:])
    gr = g["result"]
    assert gr["postw90_of"]["job_id"] == rs["id"] and gr["postw90_of"]["origin"] == plain["id"]
    assert gr["postw90_of"]["localise_added"] == 10 and "si.spn" in gr["postw90"]["files"]
    assert any("new Wannierisation" in n for n in gr["notes"])
    assert g["params"]["recipe"]["iterations"]["localise"] == 210 and g["params"]["recipe"]["postw90"]["spin"]
    bad = submit(client, h, pid, "wannier.postw90", {"job": dft["id"]})
    assert bad.status_code in (400, 422)


def test_recipe_takes_the_spin_of_its_dft_run():
    from prayoga_server.products.wannier import with_dft_spin
    rec = {"seed": "si"}
    assert with_dft_spin(rec, dict(SI_QE, spin="soc"))["spin"] == "spinor"
    assert with_dft_spin(rec, dict(SI_QE, spin="noncollinear"))["spin"] == "spinor"
    assert with_dft_spin(rec, dict(SI_QE, spin="collinear"))["spin"] == "collinear"
    assert "spin" not in with_dft_spin(rec, SI_QE) and with_dft_spin({"spin": "none"}, dict(SI_QE, spin="soc")) == \
        {"spin": "none"}                                            # given: kept (the run then says it does not fit)


@posix
@needs_qe
def test_route_a_spinors_keep_their_spin_matrices(env, client, advanced, tmp_path, monkeypatch):
    """A non-collinear DFT run gives spinor Wannier functions (the recipe need not say so) with sigma(R); a restart
    and a model made again keep them (from the saved subspace spin, the .spn is not kept)."""
    monkeypatch.setenv("OMPI_ALLOW_RUN_AS_ROOT", "1")
    monkeypatch.setenv("OMPI_ALLOW_RUN_AS_ROOT_CONFIRM", "1")
    env(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([W90_PSEUDO]),
        PRAYOGA_QE_BIN_DIR=_bindir(tmp_path, fake=False), PRAYOGA_QE_NPROCS=QE_NP)
    h = advanced
    qe = dict(SI_QE, spin="noncollinear", bands=dict(SI_QE["bands"], nbnd=24))
    dft = submit(client, h, project(client, h, "si nc", product="dft"), "dft.qe", {"recipe": qe, "seed": "si"}).json()
    assert dft["status"] == "succeeded", (dft.get("error"), dft.get("log", "")[-3000:])
    assert client.get("/api/dft/runs", headers=h).json()[0]["soc"]           # the page's picker: spinors
    rec = {"format": "prayog-wannier-recipe", "version": 1, "seed": "si", "source": {"dft_run": dft["id"]},
           "mesh": [4, 4, 4], "projections": {"Si": ["sp3"]}, "num_bands": 24,
           "windows": {"outer": [-15.0, 12.0], "frozen": [-15.0, 1.0]}}
    c = client.post("/api/wannier/check", headers=h, json={"recipe": rec}).json()
    assert c["ok"], c["issues"]
    assert c["num_wann"] == 16 and "spinors" in c["win"]
    pid = project(client, h, "si spinor")
    job = submit(client, h, pid, "wannier.qe", {"recipe": rec}).json()
    assert job["status"] == "succeeded", (job.get("error"), job.get("log", "")[-3000:])
    r = job["result"]
    assert r["spin"] == "spinor" and r["num_wann"] == 16 and r["spin_matrices"]
    assert "si_spin_subspace.npz" in r["files"] and "si.chk" in r["files"]
    rs = submit(client, h, pid, "wannier.restart", {"job": job["id"], "localise": 10}).json()
    assert rs["status"] == "succeeded", (rs.get("error"), rs.get("log", "")[-2000:])
    assert rs["result"]["spin_matrices"]
    mj = submit(client, h, pid, "wannier.model", {"job": job["id"], "hop_cutoff": 0.001}).json()
    assert mj["status"] == "succeeded", (mj.get("error"), mj.get("log", "")[-2000:])
    from prayoga_tb import TBModel
    path = tmp_path / "m.json"
    path.write_bytes(client.get(f"/api/files/{mj['result']['model_file']}/download", headers=h).content)
    assert TBModel.load(str(path)).spin_matrices
