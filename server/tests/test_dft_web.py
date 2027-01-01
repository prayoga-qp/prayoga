# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The DFT module on the server (job dft.qe), with a stand-in pw.x / projwfc.x (tests/fake_qe.py; the results are the
hBN illustrative project's files): running Quantum ESPRESSO is Advanced only, the plan's DFT limits, one QE job per user
on a queue of its own with its position, the result's band plot and run zip, CPU time of the programs counted, readable
errors, the helper routes (recipes, pseudopotential table, check, import of pw.x inputs), and the way into SKFitter:
the finished runs, "Import from a DFT project" and "Use in SKFitter". Also: the QE limits that were SKFitter's
(skfitter.qe_*) move to dft.* with the admin's values, and the old job kind is refused with a pointer."""
import copy
import io
import json
import os
import sys
import zipfile

import pytest

from conftest import ROOT

TESTS = os.path.join(ROOT, "tests")
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)
HBN = os.path.join(ROOT, "examples", "skfitter", "hbn-valley")
# the stand-in pw.x / projwfc.x of the qe fixture are #!/bin/sh scripts: tests that run them need a POSIX system
# (on Windows: WinError 193); tests that use the fixture only for its settings run everywhere
posix_programs = pytest.mark.skipif(os.name != "posix", reason="stand-in programs need a POSIX shell")
pytestmark = [pytest.mark.skipif(not os.path.isfile(os.path.join(HBN, "qe_bands.xml")), reason="no hBN example data"),
              posix_programs]


@pytest.fixture
def qe(env, tmp_path, monkeypatch):
    """A pseudopotential library (stand-in UPF headers) and stand-in pw.x / projwfc.x; QE switched on."""
    from _qe_fixtures import make_library
    pseudo = make_library(str(tmp_path / "pseudo"))
    bindir = tmp_path / "qe-bin"
    bindir.mkdir()
    fake = os.path.join(TESTS, "fake_qe.py")
    for prog, arg in (("pw.x", "pw"), ("projwfc.x", "projwfc"), ("pp.x", "pp"), ("bands.x", "bandsx")):
        p = bindir / prog
        p.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{fake}" {arg} "$@"\n')
        p.chmod(0o755)
    monkeypatch.setenv("FAKE_QE_DATA", HBN)
    monkeypatch.setenv("FAKE_QE_DELAY", "0.001")
    monkeypatch.setenv("FAKE_QE", "")
    env(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([pseudo]), PRAYOGA_QE_BIN_DIR=str(bindir),
        PRAYOGA_QE_NPROCS="1")
    return pseudo


@pytest.fixture
def advanced(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    return alice


def project(client, h, name="hbn", product="dft"):
    return client.post("/api/projects", headers=h, json={"product": product, "name": name}).json()["id"]


def submit(client, h, pid, params, kind="dft.qe"):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": pid, "params": params})


def test_status_and_helpers(qe, client, alice):
    st = client.get("/api/dft", headers=alice).json()
    assert st["available"] is True and st["allowed"] is False                     # Base plan
    assert {t["id"] for t in st["templates"]} >= {"hbn", "graphene_quick", "ce"}
    assert st["library"]["files"] >= 6 and "Ce" in st["library"]["elements"]
    assert st["limits"]["dft.qe_run"]["value"] is False
    t = client.get("/api/dft/templates/hbn", headers=alice).json()
    assert t["recipe"]["name"] == "Monolayer hBN" and "K_POINTS" not in t["yaml"]
    assert client.get("/api/dft/templates/nope", headers=alice).status_code == 404
    ps = client.get("/api/dft/pseudos", headers=alice, params={"elements": "C,Zn", "spin": "soc"}).json()
    assert ps["options"]["C"][0]["file"] == "C.rel-pbe-n-kjpaw_psl.1.0.0.UPF" and ps["options"]["C"][0]["recommended"]
    assert ps["missing"] == ["Zn"]
    assert ps["recommended_cutoffs"]["ecutwfc"] == 40


def test_check_and_import(qe, client, alice, admin):
    base = client.post("/api/dft/check", headers=alice, json={"template": "hbn"}).json()
    assert not base["ok"] and base["allowed"] is False                         # checked against the Base plan
    assert any(i["code"] == "limit.max_kpoints_scf" for i in base["issues"])
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    ok = client.post("/api/dft/check", headers=alice, json={"template": "hbn"}).json()
    assert ok["ok"] and ok["allowed"] is True
    assert ok["estimate"]["kpoints_bands"] == 129
    assert ok["expected_outputs"] == ["qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up"]
    assert "calculation = 'bands'" in ok["inputs"]["qe_bands.in"]
    recipe = client.get("/api/dft/templates/hbn", headers=alice).json()["recipe"]
    recipe["species"]["B"]["pseudo"] = "../../etc/passwd.UPF"
    bad = client.post("/api/dft/check", headers=alice, json={"recipe": recipe}).json()
    assert not bad["ok"] and bad["inputs"] is None
    assert any(i["code"] == "species.pseudo" for i in bad["issues"])
    with open(os.path.join(ROOT, "tests", "data", "qe_recipes", "script_inputs", "hbn", "scf.in")) as fh:
        scf = fh.read()
    with open(os.path.join(ROOT, "tests", "data", "qe_recipes", "script_inputs", "hbn", "qe_bands.in")) as fh:
        bands = fh.read()
    imp = client.post("/api/dft/import", headers=alice, json={"scf": scf, "bands": bands}).json()
    assert imp["recipe"]["structure"]["lattice"]["ibrav"] == 4
    assert client.post("/api/dft/check", headers=alice, json={"recipe": imp["recipe"]}).json()["ok"]
    assert client.post("/api/dft/check", headers=alice, json={}).status_code == 422
    assert "format: prayog-qe-recipe" in ok["yaml"]
    parsed = client.post("/api/dft/parse", headers=alice, json={"text": ok["yaml"]}).json()
    assert parsed["recipe"] == client.get("/api/dft/templates/hbn", headers=alice).json()["recipe"]
    assert client.post("/api/dft/parse", headers=alice, json={"text": json.dumps(parsed["recipe"])}).json()["recipe"] \
        == parsed["recipe"]
    r = client.post("/api/dft/parse", headers=alice, json={"text": "a: [1, 2"})
    assert r.status_code == 422 and "YAML" in r.json()["detail"]
    assert client.post("/api/dft/parse", headers=alice, json={"text": "- 1\n- 2\n"}).status_code == 422


def test_base_plan_cannot_run(qe, client, alice):
    r = submit(client, alice, project(client, alice), {"template": "hbn", "seed": "hbn"})
    assert r.status_code == 403 and r.json()["limit"] == "dft.qe_run"


def test_run_gives_skfitter_its_dft_data(qe, client, advanced):
    h = advanced
    pid = project(client, h)
    job = submit(client, h, pid, {"template": "hbn", "seed": "hbn"}).json()
    assert job["status"] == "succeeded", (job.get("error"), job.get("log", "")[-2000:])
    assert job["queue"] == "qe"
    r = job["result"]
    assert r["qe"]["kpoints_path"] == 129 and r["qe"]["bands"] == 12 and r["qe"]["template"] == "hbn"
    assert abs(r["qe"]["gap_eV"] - 4.67) < 0.05
    assert r["dft"]["code"] == "espresso" and set(r["dft"]["files"]) == {"qe_xml", "qe_bands_in", "qe_scf", "qe_projwfc"}
    assert r["meta"]["has_projection"] and [e["symbol"] for e in r["elements"]] == ["B", "N"]
    assert r["tick_labels"][:2] == ["Γ", "K"]
    assert job["cpu_seconds"] > 0                                               # the stand-in programs' CPU time
    files = {f["name"]: f for f in client.get(f"/api/projects/{pid}", headers=h).json()["files"]}
    assert {"hbn_qe_bands.xml", "hbn_qe_bands.in", "hbn_qe_scf.out", "hbn_qe_projwfc_up", "hbn_qe_run.zip",
            "hbn_dft_cache.npz"} <= set(files)
    import io
    zbytes = client.get(f"/api/files/{r['qe_files']['qe_run.zip']}/download", headers=h)
    assert zbytes.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(zbytes.content)).namelist()
    assert {"scf.in", "qe_bands.in", "projwfc.in", "recipe.yaml", "qe_run.json", "qe_bands.xml"} <= set(names)
    assert any(n.startswith("pdos/") for n in names)                             # projwfc.x's DOS files are kept
    # the DFT module shows the bands and the lattice with SKFitter's views
    bands = client.post("/api/skfitter/bands", headers=h, json={"job_id": job["id"]})
    assert bands.status_code == 200, bands.text
    assert client.post("/api/skfitter/structure", headers=h, json={"job_id": job["id"]}).status_code == 200


def test_runs_go_into_skfitter(qe, client, advanced):
    """The finished runs are listed; "Import from a DFT project" copies their files into an SKFitter project, which
    reads them like uploaded files and fits on them; the copies outlive the DFT project; "Use in SKFitter" makes a new
    SKFitter project set up to read them."""
    h = advanced
    dpid = project(client, h, "hBN DFT")
    job = submit(client, h, dpid, {"template": "hbn", "seed": "hbn"}).json()
    assert job["status"] == "succeeded", job.get("error")
    runs = client.get("/api/dft/runs", headers=h).json()
    assert [(x["job_id"], x["project_name"], x["seed"], x["template"]) for x in runs] == [(job["id"], "hBN DFT", "hbn", "hbn")]
    assert runs[0]["kpoints"] == 129 and runs[0]["has_projection"] and abs(runs[0]["gap_eV"] - 4.67) < 0.05

    spid = project(client, h, "hBN fit", product="skfitter")
    imp = client.post("/api/skfitter/import_dft", headers=h, json={"project_id": spid, "job_id": job["id"]})
    assert imp.status_code == 200, imp.text
    imp = imp.json()
    assert imp["code"] == "espresso" and imp["seed"] == "hbn"
    assert set(imp["files"]) == {"qe_xml", "qe_bands_in", "qe_scf", "qe_projwfc"}
    sfiles = {f["id"]: f for f in client.get(f"/api/projects/{spid}", headers=h).json()["files"]}
    assert set(imp["files"].values()) <= set(sfiles) and all(sfiles[f]["kind"] == "copy" for f in imp["files"].values())
    import datetime                                              # copies of results are kept as long as results
    life = {f["kind"]: (datetime.datetime.fromisoformat(f["expires_at"].rstrip("Z"))
                        - datetime.datetime.fromisoformat(f["created_at"].rstrip("Z"))).days for f in sfiles.values()}
    me = client.get("/api/me", headers=h).json()["limits"]
    assert life["copy"] == me["storage.result_retention_days"] != me["storage.input_retention_days"]
    assert not set(imp["files"].values()) & set(job["result"]["dft"]["files"].values())          # copies
    read = client.post("/api/jobs", headers=h, json={"kind": "skfitter.dft", "project_id": spid, "params": {
        "dft": {"code": "espresso", "files": imp["files"]}, "seed": "hbn"}}).json()
    assert read["status"] == "succeeded", read.get("error")
    model = client.post("/api/jobs", headers=h, json={"kind": "skfitter.model", "project_id": spid, "params": {
        "dft": read["result"]["dft"], "elements": read["result"]["meta"]["elements"],
        "cfg": {"orbital_config": {"B": ["pz"], "N": ["pz"]}, "magnetic_orbitals": {}, "n_bands_below": 1,
                "n_bands_above": 1, "n_neighbors": 3, "symprec": 1e-3, "fit_eta": True, "fixed_eta": 2.5,
                "include_soc": False, "non_orthogonal": True, "tb_nelect": None}}}).json()
    assert model["status"] == "succeeded", model.get("error")
    # not into someone else's project, not a project of another kind, not someone else's run
    assert client.post("/api/skfitter/import_dft", headers=h, json={"project_id": dpid, "job_id": job["id"]}).status_code == 404
    assert client.post("/api/skfitter/import_dft", headers=h, json={"project_id": spid, "job_id": read["id"]}).status_code == 404

    new = client.post(f"/api/dft/runs/{job['id']}/to_skfitter", headers=h, json={})
    assert new.status_code == 201, new.text
    new = new.json()
    assert new["product"] == "skfitter" and new["name"] == "hBN DFT (from DFT)"
    mem = client.get(f"/api/projects/{new['id']}", headers=h).json()["settings"]["skfitter"]
    assert mem["code"] == "espresso" and mem["auto_read"] is True and set(mem["files"]) == set(imp["files"])
    assert mem["imported_from"] == {"project_id": dpid, "job_id": job["id"]}

    assert client.delete(f"/api/projects/{dpid}", headers=h).status_code in (200, 204)
    assert client.get("/api/dft/runs", headers=h).json() == []
    for fid in imp["files"].values():                                               # the copies are still there
        assert client.get(f"/api/files/{fid}/download", headers=h).status_code == 200


def test_old_skfitter_qe_jobs(qe, client, advanced):
    r = submit(client, advanced, project(client, advanced, product="skfitter"), {"template": "hbn"}, kind="skfitter.qe")
    assert r.status_code == 422 and "DFT module" in r.json()["detail"]
    assert client.get("/api/skfitter/qe", headers=advanced).status_code == 404     # the routes moved to /api/dft


def test_plan_limits_and_errors(qe, client, advanced, admin, monkeypatch):
    h = advanced
    pid = project(client, h)
    uid = client.get("/api/me", headers=h).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"overrides": {"dft.max_kpoints_scf": 100}})
    r = submit(client, h, pid, {"template": "hbn", "seed": "x"})                    # 24 x 24 x 1 = 576 k-points
    assert r.status_code == 403 and r.json()["limit"] == "dft.max_kpoints_scf"
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"overrides": {}})
    r = submit(client, h, pid, {"template": "nope", "seed": "x"})
    assert r.status_code == 422 and "ready-made" in r.json()["detail"]
    recipe = client.get("/api/dft/templates/hbn", headers=h).json()["recipe"]
    recipe["extra"] = {"control": {"outdir": "/etc"}}
    r = submit(client, h, pid, {"recipe": recipe, "seed": "x"})
    assert r.status_code == 422 and "outdir" in r.json()["detail"]
    monkeypatch.setenv("FAKE_QE", "crash")                                          # pw.x fails: a readable error
    job = submit(client, h, pid, {"template": "hbn", "seed": "x"}).json()
    assert job["status"] == "failed"
    assert "cholesky" in job["error"] and "diagonalization" in job["error"]
    assert "Error in routine" in client.get(f"/api/jobs/{job['id']}", headers=h).json()["log"]
    monkeypatch.setenv("FAKE_QE", "abortcrash")                     # the bands run fails after the SCF: files kept
    job = submit(client, h, pid, {"template": "hbn", "seed": "y"}).json()
    assert job["status"] == "failed" and "S matrix not positive definite" in job["error"]
    assert "kept in the project" in job["error"]
    files = {f["name"]: f for f in client.get(f"/api/projects/{pid}", headers=h).json()["files"]}
    assert "y_qe_failed.zip" in files and "y_qe_density.zip" in files
    import io
    import zipfile
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{files['y_qe_failed.zip']['id']}/download", headers=h).content))
    names = set(z.namelist())
    assert {"CRASH", "qe_bands.in", "scf.in", "qe_scf.out", "recipe.yaml", "log.txt"} <= names
    assert "S matrix" in z.read("CRASH").decode()


def test_bands_from_an_earlier_scf(qe, client, advanced, monkeypatch):
    """A failed bands run keeps its SCF; a new run starts from it (no SCF), with other bands settings only."""
    h = advanced
    pid = project(client, h)
    recipe = client.get("/api/dft/templates/hbn", headers=h).json()["recipe"]
    monkeypatch.setenv("FAKE_QE", "abortcrash")
    first = submit(client, h, pid, {"recipe": recipe, "seed": "first"}).json()
    assert first["status"] == "failed" and "first_qe_scf.out" in first["error"]
    monkeypatch.setenv("FAKE_QE", "")
    again = dict(recipe, bands=dict(recipe["bands"], diagonalization="cg"))
    job = submit(client, h, pid, {"recipe": again, "seed": "second", "from_run": first["id"]}).json()
    assert job["status"] == "succeeded", job.get("error")
    qe = job["result"]["qe"]
    assert qe["scf_from"]["job_id"] == first["id"] and "scf" not in qe["steps"] and "bands" in qe["steps"]
    log = client.get(f"/api/jobs/{job['id']}", headers=h).json()["log"]
    assert "no SCF in this run" in log
    runs = {r["seed"]: r for r in client.get(f"/api/dft/projects/{pid}/runs", headers=h).json()}
    assert {s: r["scf_kept"] for s, r in runs.items()} == {"first": True, "second": False}   # no new density
    assert runs["first"]["scf_converged"] is True and runs["second"]["scf_converged"] is None
    assert not any("did not converge" in w for w in job["result"].get("warnings") or [])
    other = dict(recipe, cutoffs=dict(recipe["cutoffs"], ecutwfc=recipe["cutoffs"]["ecutwfc"] + 5))
    r = submit(client, h, pid, {"recipe": other, "seed": "third", "from_run": first["id"]})
    assert r.status_code == 422 and "cutoffs.ecutwfc" in r.json()["detail"]
    r = submit(client, h, pid, {"recipe": recipe, "seed": "x", "from_run": "nope"})
    assert r.status_code == 422 and "No run" in r.json()["detail"]
    r = submit(client, h, pid, {"recipe": recipe, "seed": "x", "scf_from": {"density_file": "f", "job_id": "j",
                                                                            "seed": "s", "scf_out_file": "g"}})
    assert r.json()["result"]["qe"].get("scf_from") is None             # scf_from is the server's: ignored


def test_bands_from_an_unconverged_scf(qe, client, advanced, monkeypatch):
    """pw.x stops an SCF at electron_maxstep, unconverged, but keeps its density: the run fails, the density is kept,
    the runs list says the SCF did not converge (and how far it got), and a run from it carries a warning."""
    h = advanced
    pid = project(client, h)
    recipe = client.get("/api/dft/templates/hbn", headers=h).json()["recipe"]
    monkeypatch.setenv("FAKE_QE", "noconvdone")
    first = submit(client, h, pid, {"recipe": recipe, "seed": "stuck"}).json()
    assert first["status"] == "failed" and "did not converge" in first["error"]
    assert "stuck_qe_density.zip" in first["error"]
    run = {r["seed"]: r for r in client.get(f"/api/dft/projects/{pid}/runs", headers=h).json()}["stuck"]
    assert run["scf_kept"] and run["scf_converged"] is False and run["scf_accuracy_Ry"] == pytest.approx(1e-8)
    monkeypatch.setenv("FAKE_QE", "")
    job = submit(client, h, pid, {"recipe": recipe, "seed": "after", "from_run": first["id"]}).json()
    assert job["status"] == "succeeded", job.get("error")
    assert job["params"]["scf_from"]["converged"] is False
    assert job["result"]["qe"]["scf_from"]["converged"] is False
    assert "qe_bands.xml" in job["result"]["qe"]["fermi_source"]          # pw.x printed none: read from the XML
    assert job["result"]["qe"]["fermi_energy_eV"] is not None
    assert any("did not converge" in w for w in job["result"]["warnings"])
    assert "its SCF did not converge" in client.get(f"/api/jobs/{job['id']}", headers=h).json()["log"]


def test_scf_state():
    from prayoga_server.products.dft import scf_note, scf_state
    out = ("     convergence threshold     =       1.0E-08\n"
           "     estimated scf accuracy    <       1.2E-04 Ry\n     estimated scf accuracy    <       8.6E-07 Ry\n"
           "     convergence NOT achieved after   2 iterations: stopping\n     JOB DONE.\n")
    st = scf_state(out)
    assert st == {"converged": False, "accuracy_Ry": 8.6e-07, "iterations": 2, "conv_thr_Ry": 1e-08}
    assert "8.6e-07 Ry (target 1e-08 Ry)" in scf_note(st)
    assert scf_state("convergence has been achieved in 9 iterations")["converged"] is True
    assert scf_note({"converged": True}) == "" and scf_state("")["converged"] is None


def test_scf_state_of_a_stopped_or_accepted_scf():
    from prayoga_server.products.dft import scf_note, scf_state
    st = scf_state("     convergence threshold     =       1.0E-09\n"
                   "     estimated scf accuracy    <       3.0E-07 Ry\n     Program stopped by user request\n")
    assert st["converged"] is False and st["accuracy_Ry"] == pytest.approx(3e-7)
    note = scf_note({"converged": False, "accepted_Ry": 1e-6, "accuracy_Ry": 2e-7, "conv_thr_Ry": 1e-9,
                     "iterations": 58})
    assert note.startswith("its SCF was accepted at 1.00e-06 Ry by the convergence ladder (target 1.00e-09 Ry")


LADDER = {"accept": [1e-8, 1e-7, 1e-6], "max_iterations": 200, "stall": {"iterations": 20, "factor": 10}}


def test_convergence_ladder_runs(qe, client, advanced, monkeypatch):
    """The convergence ladder on the server: an SCF that stalls is accepted at a looser level - the run succeeds with
    the ladder's record and warning, and a run from it says the SCF was accepted, not converged; one that meets no
    level fails as before and keeps its density (pw.x's soft exit wrote it), which a run can continue."""
    h = advanced
    pid = project(client, h)
    recipe = client.get("/api/dft/templates/hbn", headers=h).json()["recipe"]
    recipe["electrons"] = dict(recipe.get("electrons") or {}, conv_thr=1e-9)
    recipe["convergence"] = LADDER
    monkeypatch.setenv("FAKE_QE_DELAY", "0.002")
    monkeypatch.setenv("FAKE_QE", "ladder_stall")
    job = submit(client, h, pid, {"recipe": recipe, "seed": "floor"}).json()
    assert job["status"] == "succeeded", job.get("error")
    rec = job["result"]["qe"]["scf_convergence"]
    assert rec["stopped"] == "stall" and rec["accepted_Ry"] in (1e-7, 1e-6) and rec["tail_iterations"] == 20
    assert any("SCF: accepted at" in w and "mean +- std over 20 iterations" in w for w in job["result"]["warnings"])
    fs = job["result"]["qe"].get("fermi_source") or job["result"].get("fermi_source") or ""
    assert "unconverged" not in fs                       # L5 02: an accepted SCF is said to be that
    if "has none" in fs:
        assert "stopped by the convergence ladder (accepted at" in fs
    monkeypatch.setenv("FAKE_QE", "")
    plain = dict(recipe)
    del plain["convergence"]
    # the page's check of a recipe edited after "From this SCF -> Continue its SCF" (L5 02): settings only -> still
    # linked; another structure -> said so, with the server's reason
    pre = {"recipe": dict(plain, electrons=dict(plain["electrons"], mixing_beta=0.1)), "project_id": pid,
           "from_run": job["id"], "scf": "continue"}
    ok = client.post("/api/dft/check", json=pre, headers=h).json()["scf_from"]
    assert ok == {"ok": True, "job_id": job["id"], "mode": "continue"}
    moved = copy.deepcopy(plain)
    moved["structure"]["atoms"][0][3] = 0.05
    no = client.post("/api/dft/check", json=dict(pre, recipe=moved), headers=h).json()["scf_from"]
    assert no["ok"] is False and "differs from run" in no["message"] and "structure" in no["message"]
    assert "scf_from" not in client.post("/api/dft/check", json={"recipe": plain, "project_id": pid}, headers=h).json()
    after = submit(client, h, pid, {"recipe": plain, "seed": "after", "from_run": job["id"]}).json()
    assert after["status"] == "succeeded", after.get("error")
    assert after["params"]["scf_from"]["accepted_Ry"] == rec["accepted_Ry"]
    assert any("accepted at" in w and "convergence ladder" in w for w in after["result"]["warnings"])
    monkeypatch.setenv("FAKE_QE", "ladder_fail")
    bad = submit(client, h, pid, {"recipe": recipe, "seed": "stuck"}).json()
    assert bad["status"] == "failed" and "accepted no level" in bad["error"]
    assert "stuck_qe_density.zip" in bad["error"]
    monkeypatch.setenv("FAKE_QE", "")
    cont = submit(client, h, pid, {"recipe": plain, "seed": "finish", "from_run": bad["id"], "scf": "continue"}).json()
    assert cont["status"] == "succeeded", cont.get("error")
    assert cont["result"]["qe"]["scf_from"]["converged"] is False


def test_spin_texture(qe, client, advanced, monkeypatch):
    """A run with spin_texture: bands.x's sigma files and the texture json kept with the run; the endpoint's display
    window keeps the pw.x band numbers; the run zip holds bands.x's own files."""
    import io
    import zipfile
    h = advanced
    pid = project(client, h)
    recipe = client.get("/api/dft/templates/hbn", headers=h).json()["recipe"]
    recipe.update(spin="noncollinear", spin_texture=True)                 # the stand-in library has no FR files
    monkeypatch.setenv("FAKE_QE", "noncolin")
    job = submit(client, h, pid, {"recipe": recipe, "seed": "st"}).json()
    assert job["status"] == "succeeded", job.get("error")
    files = job["result"]["qe_files"]
    assert {"qe_spin_texture.json", "qe_spin.1", "qe_spin.2", "qe_spin.3"} <= set(files)
    assert job["result"]["qe"]["spin_texture"]["pair_rule"] in ("PT", "threshold")
    full = client.get(f"/api/dft/runs/{job['id']}/spin_texture?emin=-50&emax=50", headers=h).json()
    assert full["format"] == "prayoga-qe-spin-texture" and full["job_id"] == job["id"]
    assert full["frame"]["spin_axes"] == "cartesian" and full["energy_reference"] == "absolute"
    n = full["bands_total"]
    assert full["band_index"] == list(range(1, n + 1))
    win = client.get(f"/api/dft/runs/{job['id']}/spin_texture?emin=-1&emax=1", headers=h).json()
    assert 0 < len(win["band_index"]) < n and win["band_index"][0] > 1          # numbers kept, not renumbered
    assert len(win["sz"][0]) == len(win["band_index"])
    runs = client.get(f"/api/dft/projects/{pid}/runs", headers=h).json()
    assert runs[0]["has_spin"] is True
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{files['qe_run.zip']}/download", headers=h).content))
    assert {"qe_spin", "qe_spin.3", "spin_bands.in", "spin_bands.out"} <= set(z.namelist())
    r = client.get(f"/api/dft/runs/{job['id']}/spin_texture?emin=2&emax=1", headers=h)
    assert r.status_code == 422
    plain = submit(client, h, pid, {"template": "hbn", "seed": "plain"}).json()
    assert client.get(f"/api/dft/runs/{plain['id']}/spin_texture", headers=h).status_code == 404


def test_one_qe_job_per_user_and_the_queue(qe, client, advanced, admin, login):
    from prayoga_server.api import jobs as jobs_api
    jobs_api.set_dispatcher(lambda job: None)                                      # nothing runs: jobs stay queued
    bob = login("bob@example.org", "Bob")
    bid = client.get("/api/me", headers=bob).json()["id"]
    client.patch(f"/api/admin/users/{bid}", headers=admin, json={"plan": "advanced"})
    a1 = submit(client, advanced, project(client, advanced), {"template": "graphene_quick"}).json()
    assert a1["status"] == "queued" and a1["queue"] == "qe" and a1["queue_position"] == 1
    r = submit(client, advanced, project(client, advanced, "two"), {"template": "hbn"})
    assert r.status_code == 403 and r.json()["limit"] == "dft.max_active"
    b1 = submit(client, bob, project(client, bob), {"template": "hbn"}).json()
    assert b1["queue_position"] == 2
    q = client.get("/api/dft/queue", headers=bob).json()
    assert (q["queued"], q["running"], q["my_jobs"][0]["position"]) == (2, 0, 2)
    assert client.get(f"/api/jobs/{b1['id']}", headers=bob).json()["queue_position"] == 2
    client.post(f"/api/jobs/{a1['id']}/cancel", headers=advanced)
    assert client.get(f"/api/jobs/{b1['id']}", headers=bob).json()["queue_position"] == 1
    st = client.get("/api/dft", headers=bob).json()
    assert st["queue"] == {"running": 0, "queued": 1} and st["my_jobs"][0]["position"] == 1


def test_queue_is_full_and_qe_not_installed(qe, client, advanced, monkeypatch):
    from prayoga_server import config
    from prayoga_server.api import jobs as jobs_api
    jobs_api.set_dispatcher(lambda job: None)

    def setting(**kw):                                   # change settings only (env() would also reset the database)
        for k, v in kw.items():
            monkeypatch.setenv(k, v)
        config.get_settings.cache_clear()
    setting(PRAYOGA_QE_AVAILABLE="false")
    r = submit(client, advanced, project(client, advanced), {"template": "hbn"})
    assert r.status_code == 422 and "not installed" in r.json()["detail"]
    setting(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_MAX_QUEUE="0")
    r = submit(client, advanced, project(client, advanced), {"template": "hbn"})
    assert r.status_code == 422 and "queue is full" in r.json()["detail"]


def test_short_runs_go_to_the_small_worker(qe, client, advanced, admin, monkeypatch):
    from prayoga_server import config
    from prayoga_server.api import jobs as jobs_api
    jobs_api.set_dispatcher(lambda job: None)
    uid = client.get("/api/me", headers=advanced).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"set_overrides": {"dft.max_active": 3}})

    def setting(**kw):
        for k, v in kw.items():
            monkeypatch.setenv(k, v)
        config.get_settings.cache_clear()
    pid = project(client, advanced)
    r = submit(client, advanced, pid, {"template": "hbn"})                 # off by default: the main QE worker
    assert r.status_code == 201, r.text
    assert r.json()["queue"] == "qe"
    setting(PRAYOGA_QE_SMALL_MINUTES="600", PRAYOGA_QE_SMALL_NPROCS="4")
    recipe = client.get("/api/dft/templates/hbn", headers=advanced).json()["recipe"]
    recipe["scf"].pop("nbnd", None), recipe["bands"].pop("nbnd", None)     # bands from the pseudopotentials
    small = submit(client, advanced, pid, {"recipe": recipe, "seed": "auto"})
    assert small.status_code == 201, small.text                            # hBN: seconds -> the small worker,
    assert small.json()["queue"] == "qe-small" and small.json()["queue_position"] == 1   # in its own line
    setting(PRAYOGA_QE_SMALL_MEMORY="1m")                                  # more memory than the small worker has
    over = submit(client, advanced, pid, {"recipe": recipe, "seed": "big"})
    assert over.status_code == 201 and over.json()["queue"] == "qe", over.text
    client.post(f"/api/jobs/{over.json()['id']}/cancel", headers=advanced)
    setting(PRAYOGA_QE_SMALL_MEMORY="", PRAYOGA_QE_SMALL_MINUTES="0.0001")   # longer than that: the main worker
    big = submit(client, advanced, pid, {"template": "hbn"})
    assert big.status_code == 201, big.text
    assert big.json()["queue"] == "qe" and big.json()["queue_position"] == 2
    st = client.get("/api/dft", headers=advanced).json()
    assert st["queue"] == {"running": 0, "queued": 3}


def test_the_queue_can_be_chosen(qe, client, advanced, admin, monkeypatch):
    """The Run section's Queue (1.0.1): Main / Small for a plan with dft.queue_choice (and site admins); Small refused
    when the memory estimate is over QE_SMALL_MEMORY; a plan without it sends no choice (and one sent is refused);
    QE_QUEUE_CHOICE=false switches it off; the run's record says the queue and whether it was chosen."""
    from prayoga_server import config
    from prayoga_server.api import jobs as jobs_api
    from prayoga_server.products import dft as KQ
    jobs_api.set_dispatcher(lambda job: None)
    uid = client.get("/api/me", headers=advanced).json()["id"]
    more = {"dft.max_active": 9, "platform.max_concurrent_jobs": 9}
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"set_overrides": more})

    def setting(**kw):
        for k, v in kw.items():
            monkeypatch.setenv(k, v)
        config.get_settings.cache_clear()
    pid = project(client, advanced)
    st = client.get("/api/dft", headers=advanced).json()
    assert st["queue_choice"] is False and st["queues"]["small"] is None      # no small worker: nothing to choose
    setting(PRAYOGA_QE_SMALL_MINUTES="600", PRAYOGA_QE_SMALL_NPROCS="4")
    st = client.get("/api/dft", headers=advanced).json()
    assert st["queue_choice"] is True and st["limits"]["dft.queue_choice"]["value"] is True    # Advanced: on
    assert st["queues"] == {"main": {"running": 0, "queued": 0}, "small": {"running": 0, "queued": 0}}
    recipe = client.get("/api/dft/templates/hbn", headers=advanced).json()["recipe"]
    recipe["scf"].pop("nbnd", None), recipe["bands"].pop("nbnd", None)
    auto = submit(client, advanced, pid, {"recipe": recipe, "seed": "auto", "queue": "auto"})
    assert auto.status_code == 201 and auto.json()["queue"] == "qe-small", auto.text       # Automatic: today's rule
    main = submit(client, advanced, pid, {"recipe": recipe, "seed": "main", "queue": "main"})
    assert main.status_code == 201 and main.json()["queue"] == "qe", main.text             # a short run, on Main
    st = client.get("/api/dft", headers=advanced).json()
    assert st["queues"] == {"main": {"running": 0, "queued": 1}, "small": {"running": 0, "queued": 1}}
    c = client.post("/api/dft/check", headers=advanced, json={"recipe": recipe, "queue": "main"}).json()
    assert c["lane"]["queue"] == "qe" and c["lane"]["chosen"] is True
    setting(PRAYOGA_QE_SMALL_MINUTES="0.0001")                             # too long for Automatic's small queue:
    small = submit(client, advanced, pid, {"recipe": recipe, "seed": "small", "queue": "small"})
    assert small.status_code == 201 and small.json()["queue"] == "qe-small", small.text   # Small still takes it
    setting(PRAYOGA_QE_SMALL_MEMORY="1m")                                  # the memory: refused, with the reason
    over = submit(client, advanced, pid, {"recipe": recipe, "seed": "over", "queue": "small"})
    assert over.status_code == 422 and "QE_SMALL_MEMORY" in over.json()["detail"], over.text
    assert "more than the small queue's" in over.json()["detail"]
    c = client.post("/api/dft/check", headers=advanced, json={"recipe": recipe, "queue": "small"}).json()
    assert c["ok"] is False and any(i["code"] == "queue.small_memory" and i["level"] == "error" for i in c["issues"])
    assert client.post("/api/dft/check", headers=advanced, json={"recipe": recipe, "queue": "main"}).json()["ok"]
    bad = submit(client, advanced, pid, {"recipe": recipe, "seed": "bad", "queue": "fast"})
    assert bad.status_code == 422 and "queue: one of" in bad.json()["detail"]
    setting(PRAYOGA_QE_SMALL_MEMORY="")
    # a plan without dft.queue_choice: no choice offered, one sent is refused (Automatic is not a choice)
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"set_overrides": {**more, "dft.queue_choice": False}})
    assert client.get("/api/dft", headers=advanced).json()["queue_choice"] is False
    no = submit(client, advanced, pid, {"recipe": recipe, "seed": "no", "queue": "main"})
    assert no.status_code in (402, 403, 422) and "dft.queue_choice" in no.text, no.text
    ok = submit(client, advanced, pid, {"recipe": recipe, "seed": "ok", "queue": "auto"})
    assert ok.status_code == 201, ok.text
    c = client.post("/api/dft/check", headers=advanced, json={"recipe": recipe, "queue": "main"}).json()
    assert c["lane"]["chosen"] is False                                    # the check ignores a choice not allowed
    # site admins may choose; QE_QUEUE_CHOICE=false switches it off for everyone
    assert client.get("/api/dft", headers=admin).json()["queue_choice"] is True
    setting(PRAYOGA_QE_QUEUE_CHOICE="false")
    assert client.get("/api/dft", headers=admin).json()["queue_choice"] is False
    # the record
    assert KQ.queue_record({"queue": "small"}, "qe-small") == {"queue": "qe-small", "label": "small queue", "chosen": True}
    assert KQ.queue_record({}, None) == {"queue": "qe", "label": "main queue", "chosen": False}


def test_example_projects_do_not_lift_the_dft_limits():
    from prayoga_server import examples as EX
    from prayoga_server.products import load_products
    load_products()
    own = {"dft.qe_run": False, "dft.max_atoms": 2, "skfitter.max_shells": 5}
    adv = {"dft.qe_run": True, "dft.max_atoms": 40, "skfitter.max_shells": 16}
    assert EX.boosted(own, adv) == {**own, "skfitter.max_shells": 16}


def test_old_qe_limits_move_to_the_dft_module(env, client, alice, admin):
    """Plans, users' overrides and open access requests that hold skfitter.qe_* values keep them as dft.*."""
    from prayoga_server.db import session_factory
    from prayoga_server.entitlements import seed_plans
    from prayoga_server.models import AccessRequest, Plan, User
    uid = client.get("/api/me", headers=alice).json()["id"]
    with session_factory()() as s:
        adv = s.query(Plan).filter_by(key="advanced").one()
        lim = {k: v for k, v in adv.limits.items() if not k.startswith("dft.")}
        adv.limits = {**lim, "skfitter.qe_run": True, "skfitter.qe_max_atoms": 64, "skfitter.qe_max_ecutwfc": 150}
        u = s.get(User, uid)
        u.overrides = {"skfitter.qe_max_bands": 77, "dft.max_active": 2, "skfitter.qe_max_active": 3}
        s.add(AccessRequest(user_id=uid, limit_key="skfitter.qe_run", message="please"))
        s.commit()
        seed_plans(s)
        adv = s.query(Plan).filter_by(key="advanced").one()
        assert (adv.limits["dft.qe_run"], adv.limits["dft.max_atoms"], adv.limits["dft.qe_max_ecutwfc"]) == (True, 64, 150)
        assert adv.limits["dft.max_bands"] == 1000 and adv.limits["dft.enabled"] is True     # new keys: built-in values
        assert not any(k.startswith("skfitter.qe_") for k in adv.limits)
        u = s.get(User, uid)
        assert u.overrides == {"dft.max_bands": 77, "dft.max_active": 2}                    # a new-key value wins
        assert s.query(AccessRequest).filter_by(user_id=uid).one().limit_key == "dft.qe_run"
    lim = client.get("/api/me", headers=alice).json()["limits"]
    assert lim["dft.max_bands"] == 77 and "skfitter.qe_max_bands" not in lim


def _cif(tid="hbn"):
    """A ready-made recipe's structure written as a CIF file (pymatgen)."""
    import warnings
    import prayoga_dft.qe as Q
    from pymatgen.core import Lattice, Structure
    from pymatgen.io.cif import CifWriter
    n, _ = Q.normalize(Q.load_template(tid))
    st = Structure(Lattice(Q.cell_vectors(n["structure"]["lattice"])), [Q.element_of(a["species"]) for a in n["structure"]["atoms"]],
                   Q.cartesian_positions(n), coords_are_cartesian=True)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return str(CifWriter(st))


def test_structure_file_becomes_a_recipe(qe, client, advanced):
    """A CIF / POSCAR is read into a complete recipe (library pseudopotentials, cutoffs, k-mesh, the standard path)
    that passes the checks; the cell can be chosen; what cannot be read says why; the 3D view of any recipe."""
    h = advanced
    r = client.post("/api/dft/structure/read", headers=h, json={"text": _cif("ceo2"), "filename": "CeO2.cif"})
    assert r.status_code == 200, r.text
    r = r.json()
    info = r["info"]
    assert (info["formula"], info["spacegroup"]["symbol"], info["atoms"]["used"], info["atoms"]["conventional"]) == \
        ("CeO2", "Fm-3m", 3, 12)
    assert info["path_labels"][:3] == ["G", "X", "W"] and info["missing_pseudos"] == []
    assert set(r["recipe"]["species"]) == {"Ce", "O"} and all(sp["pseudo"] for sp in r["recipe"]["species"].values())
    assert "format: prayoga-qe-recipe" in r["yaml"]
    check = client.post("/api/dft/check", headers=h, json={"recipe": r["recipe"]}).json()
    assert check["ok"], check["issues"]
    assert check["estimate"]["kpoints_scf_irr"] > 0 and "K_POINTS crystal_b" in check["inputs"]["qe_bands.in"]
    conv = client.post("/api/dft/structure/read", headers=h, json={"text": _cif("ceo2"), "filename": "CeO2.cif",
                                                                  "cell": "conventional"}).json()
    assert conv["info"]["atoms"]["used"] == 12
    layer = client.post("/api/dft/structure/read", headers=h, json={"text": _cif("hbn"), "filename": "BN.cif",
                                                                   "cell": "as_given", "vacuum": 25}).json()
    assert layer["info"]["dimensionality"] == "2D" and layer["info"]["vacuum_gap"] == 25.0
    assert layer["info"]["kmesh"][2] == 1 and layer["info"]["path_labels"] == ["G", "M", "K", "G"]

    bad = client.post("/api/dft/structure/read", headers=h, json={"text": "2\n\nC 0 0 0\nC 0 0 1.4\n", "filename": "c2.xyz"})
    assert bad.status_code == 422 and "no unit cell" in bad.json()["detail"]
    big = client.post("/api/dft/structure/read", headers=h, json={"text": "x" * 2_000_001, "filename": "big.cif"})
    assert big.status_code == 422 and "too large" in big.json()["detail"]
    assert client.post("/api/dft/structure/read", headers=h, json={"text": _cif(), "cell": "odd"}).status_code == 422

    view = client.post("/api/dft/structure/view", headers=h, json={"recipe": r["recipe"]})
    assert view.status_code == 200, view.text
    v = view.json()
    assert (v["n_sites"], v["spacegroup"]["symbol"], v["limit"]) == (3, "Fm-3m", None) and v["bonds"]
    assert "skfitter.view_max_atoms" in v["limits"]
    assert client.post("/api/dft/structure/view", headers=h, json={"template": "hbn"}).json()["dimensionality"] == "2D"


def test_structure_file_on_the_base_plan(qe, client, alice):
    """Base users prepare and check recipes from structure files too (Run stays off)."""
    r = client.post("/api/dft/structure/read", headers=alice, json={"text": _cif("ce"), "filename": "Ce.cif"})
    assert r.status_code == 200
    check = client.post("/api/dft/check", headers=alice, json={"recipe": r.json()["recipe"]}).json()
    assert check["allowed"] is False


def test_continue_an_earlier_scf(qe, client, advanced, monkeypatch):
    """P2 (20 Dec 2026): scf "continue" - the SCF runs again from an earlier run's kept density (startingpot 'file')
    with its own conv_thr, bands, k-mesh and tstress / tprnfor; the rest must match (and an electric field too); the
    new run keeps its own density, so a run can continue from it again; a run that finishes an unconverged SCF
    carries no warning about it."""
    h = advanced
    pid = project(client, h)
    recipe = client.get("/api/dft/templates/hbn", headers=h).json()["recipe"]
    monkeypatch.setenv("FAKE_QE", "noconvdone")
    first = submit(client, h, pid, {"recipe": recipe, "seed": "first"}).json()
    assert first["status"] == "failed"                                    # unconverged, its density kept
    monkeypatch.setenv("FAKE_QE", "")
    tighter = dict(recipe, electrons=dict(recipe.get("electrons") or {}, conv_thr=1e-12),
                   scf=dict(recipe.get("scf") or {}, kmesh=[9, 9, 1]),
                   bands=dict(recipe["bands"], nbnd=12), extra={"control": {"tstress": True, "tprnfor": True}})
    job = submit(client, h, pid, {"recipe": tighter, "seed": "second", "from_run": first["id"], "scf": "continue"}).json()
    assert job["status"] == "succeeded", job.get("error")
    assert job["params"]["scf"] == "continue"
    qe = job["result"]["qe"]
    assert qe["scf_from"]["job_id"] == first["id"] and qe["scf_from"]["mode"] == "continue"
    assert qe["scf_from"]["converged"] is False                          # what it started from
    assert qe["scf_from"]["density_read"] is True and qe["scf_from"]["iterations"] >= 1
    assert "scf" in qe["steps"] and "bands" in qe["steps"]
    assert not any("did not converge" in w for w in job["result"]["warnings"])
    log = client.get(f"/api/jobs/{job['id']}", headers=h).json()["log"]
    assert "SCF continued from run" in log and "this run finishes it" in log
    files = {f["name"]: f for f in client.get(f"/api/projects/{pid}", headers=h).json()["files"]}
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{files['second_qe_run.zip']['id']}/download",
                                              headers=h).content))
    scf_in = z.read("scf.in").decode()
    assert "startingpot = 'file'" in scf_in and "tstress = .true." in scf_in and "9 9 1" in scf_in
    runs = {r["seed"]: r for r in client.get(f"/api/dft/projects/{pid}/runs", headers=h).json()}
    assert runs["second"]["scf_kept"] is True and runs["second"]["scf_converged"] is True     # its own density
    third = submit(client, h, pid, {"recipe": tighter, "seed": "third", "from_run": job["id"], "scf": "continue"}).json()
    assert third["status"] == "succeeded", third.get("error")             # continued again, from the continued run
    # what may not change
    other = dict(recipe, cutoffs=dict(recipe["cutoffs"], ecutwfc=recipe["cutoffs"]["ecutwfc"] + 5))
    r = submit(client, h, pid, {"recipe": other, "seed": "x", "from_run": job["id"], "scf": "continue"})
    assert r.status_code == 422 and "cutoffs.ecutwfc" in r.json()["detail"] and "to continue its SCF" in r.json()["detail"]
    field = dict(tighter, extra={"control": {"tefield": True}})
    r = submit(client, h, pid, {"recipe": field, "seed": "x", "from_run": job["id"], "scf": "continue"})
    assert r.status_code == 422 and "extra.control" in r.json()["detail"]
    r = submit(client, h, pid, {"recipe": dict(tighter, relax=True), "seed": "x", "from_run": job["id"], "scf": "continue"})
    assert r.status_code == 422 and "relax" in r.json()["detail"].lower()
    r = submit(client, h, pid, {"recipe": tighter, "seed": "x", "from_run": job["id"], "scf": "again"})
    assert r.status_code == 422 and "scf: one of reuse, continue" in r.json()["detail"]
    r = submit(client, h, pid, {"recipe": tighter, "seed": "x", "scf": "continue"})
    assert r.status_code == 422 and "only with from_run" in r.json()["detail"]


def _hbn_vc(client, h):
    """hBN with explicit lattice vectors (ibrav 0) and a phonon-grade variable-cell relaxation (2Dxy), as the
    Relaxation tab writes it (P1)."""
    import prayoga_dft.qe as Q
    recipe = client.get("/api/dft/templates/hbn", headers=h).json()["recipe"]
    n, _ = Q.normalize(recipe)
    recipe = dict(recipe, structure=dict(recipe["structure"], lattice={
        "ibrav": 0, "vectors": [[round(float(x), 10) for x in v] for v in Q.cell_vectors(n["structure"]["lattice"])]}))
    recipe["relax"] = {"forc_conv_thr": 1e-5, "etot_conv_thr": 1e-6, "cell": {"cell_dofree": "2Dxy", "press_conv_thr": 0.1}}
    recipe["electrons"] = dict(recipe.get("electrons") or {}, conv_thr=1e-12)
    return recipe


def test_continue_a_relaxed_runs_scf(qe, client, advanced, monkeypatch):
    """P2 on a run that relaxed (stack, 20 Dec 2026: g6_si, a vc-relax): its SCF continues with the relaxed structure
    (the run's relaxed_recipe without relax, as the web loads it) and the user's conv_thr / tprnfor / tstress; the
    unrelaxed structure, or a recipe that still relaxes, is refused with the reason."""
    h = advanced
    pid = project(client, h)
    first = submit(client, h, pid, {"recipe": _hbn_vc(client, h), "seed": "vc"}).json()
    assert first["status"] == "succeeded", first.get("error")
    relaxed = first["result"]["relaxed_recipe"]
    assert "relax" not in relaxed and relaxed["structure"]["lattice"] != _hbn_vc(client, h)["structure"]["lattice"]
    runs = {r["seed"]: r for r in client.get(f"/api/dft/projects/{pid}/runs", headers=h).json()}
    assert runs["vc"]["scf_kept"] is True and runs["vc"]["scf_missing"] is None
    cont = dict(relaxed, electrons=dict(relaxed.get("electrons") or {}, conv_thr=1e-13),
                extra={"control": {"tprnfor": True, "tstress": True}})
    job = submit(client, h, pid, {"recipe": cont, "seed": "vc_scf2", "from_run": first["id"], "scf": "continue"}).json()
    assert job["status"] == "succeeded", job.get("error")
    assert job["result"]["qe"]["scf_from"]["mode"] == "continue" and "relax" not in job["result"]["qe"]["steps"]
    unrelaxed = dict(_hbn_vc(client, h))
    unrelaxed.pop("relax")
    r = submit(client, h, pid, {"recipe": unrelaxed, "seed": "x", "from_run": first["id"], "scf": "continue"})
    assert r.status_code == 422 and "structure" in r.json()["detail"]
    r = submit(client, h, pid, {"recipe": dict(cont, relax=_hbn_vc(client, h)["relax"]), "seed": "x",
                                "from_run": first["id"], "scf": "continue"})
    assert r.status_code == 422 and "cannot relax the atoms" in r.json()["detail"]


def test_runs_say_why_no_scf_is_kept(qe, client, advanced, monkeypatch):
    """A run with no kept SCF says why (stack, 20 Dec 2026: runs with no From / Continue buttons): a run from another
    run's SCF, an expired density, an SCF that did not finish."""
    from prayoga_server.db import session_factory
    from prayoga_server.models import StoredFile
    h = advanced
    pid = project(client, h)
    recipe = client.get("/api/dft/templates/hbn", headers=h).json()["recipe"]
    first = submit(client, h, pid, {"recipe": recipe, "seed": "first"}).json()
    second = submit(client, h, pid, {"recipe": recipe, "seed": "second", "from_run": first["id"]}).json()
    assert second["status"] == "succeeded", second.get("error")
    monkeypatch.setenv("FAKE_QE", "oom")
    third = submit(client, h, pid, {"recipe": recipe, "seed": "third"}).json()
    assert third["status"] == "failed"
    runs = {r["seed"]: r for r in client.get(f"/api/dft/projects/{pid}/runs", headers=h).json()}
    assert runs["first"]["scf_missing"] is None
    assert "used the SCF of first" in runs["second"]["scf_missing"]
    assert "did not finish" in runs["third"]["scf_missing"]
    with session_factory()() as s:                         # the density expires (the clean-up deletes the file)
        f = s.get(StoredFile, first["result"]["qe_files"]["qe_density.zip"])
        s.delete(f)
        s.commit()
    run = {r["seed"]: r for r in client.get(f"/api/dft/projects/{pid}/runs", headers=h).json()}["first"]
    assert run["scf_kept"] is False and "expired (kept 30 days)" in run["scf_missing"]
