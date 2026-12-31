# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""DFT illustrative projects (examples/dft/<id>/, G-6): listed with the Materials ones (product "dft"), opened as a DFT
project of the user's own whose run is the example's finished run (a dft.example job copies and reads it: bands, run
summary, provenance, runs list), opened again it is the same project (the run copied again if its files are gone);
"try this" makes a new DFT project with the recipe changed; access as for every illustrative project. A small example
is made here from the hBN illustrative project's Quantum ESPRESSO files."""
import gzip
import json
import os
import shutil

import pytest

from conftest import ROOT

HBN = os.path.join(ROOT, "examples", "skfitter", "hbn-valley")
pytestmark = pytest.mark.skipif(not os.path.isfile(os.path.join(HBN, "qe_bands.xml")), reason="no hBN example data")


@pytest.fixture
def dft_examples(env, tmp_path):
    import prayoga_dft.qe as Q
    root = tmp_path / "examples"
    d = root / "dft" / "dft-hbn"
    d.mkdir(parents=True)
    for name in ("qe_bands.in", "qe_scf.out", "qe_projwfc_up"):
        shutil.copyfile(os.path.join(HBN, name), d / name)
    with open(os.path.join(HBN, "qe_bands.xml"), "rb") as src, gzip.open(d / "qe_bands.xml.gz", "wb") as dst:
        shutil.copyfileobj(src, dst)
    (d / "provenance.json").write_text(json.dumps({"format": "prayog-qe-provenance", "program": {"version": "7.5"}}))
    recipe = Q.load_template("hbn")
    (d / "recipe.json").write_text(json.dumps(recipe))
    (d / "summary.json").write_text(json.dumps({"qe": {"gap_eV": 4.6748, "gap_direct": True, "fermi_energy_eV": -4.049,
                                                       "seconds": 77.0, "nprocs": 4, "qe_version": "7.5",
                                                       "steps": {"scf": {"seconds": 12}}, "warnings": []}}))
    (d / "GUIDE.md").write_text("# hBN\n\nA wide gap.\n")
    (d / "example.json").write_text(json.dumps({
        "id": "dft-hbn", "order": 1, "name": "hBN (DFT)", "material": "hBN monolayer", "speciality": ["2D"],
        "summary": "A wide-gap layer.", "seed": "hbn", "recipe": "recipe.json", "run": "summary.json",
        "files": ["qe_bands.xml.gz", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "provenance.json"],
        "reference": "PBE about 4.7 eV", "check": "OK",
        "tries": [{"id": "dos", "title": "With the density of states", "about": "adds the DOS", "change": {"dos": True}},
                  {"id": "kmesh", "title": "A coarse k-mesh", "about": "3 x 3 x 1",
                   "change": {"set": {"scf.kmesh": [3, 3, 1]}, "unset": ["bands.nbnd"]}},
                  {"id": "bigger", "title": "A 2 % larger lattice", "about": "strain", "change": {"scale": 1.02}}]}))
    env(PRAYOGA_EXAMPLES_DIR=str(root))
    return root


def test_list_open_reopen_and_try(dft_examples, client, alice, admin):
    rows = client.get("/api/examples", headers=alice).json()
    dft = [r for r in rows if r["product"] == "dft"]
    assert [r["id"] for r in dft] == ["dft-hbn"]
    assert dft[0]["result"]["gap_eV"] == 4.6748 and dft[0]["tries"][0]["id"] == "dos" and "change" not in dft[0]["tries"][0]
    one = client.get("/api/examples/dft-hbn", headers=alice).json()
    assert one["guide"].startswith("# hBN") and one["files"][0] == "provenance.json" and one["reference"]

    # open: a DFT project whose run is the example's finished run (the job runs inline in the tests)
    p = client.post("/api/examples/dft-hbn/open", headers=alice).json()
    assert p["product"] == "dft" and p["settings"]["example"] == "dft-hbn"
    mem = p["settings"]["dft"]
    assert mem["qe"]["recipe"]["name"] == "Monolayer hBN"
    job = client.get(f"/api/jobs/{mem['job']}", headers=alice).json()
    assert job["status"] == "succeeded", (job.get("error"), job.get("log", "")[-1500:])
    assert job["kind"] == "dft.example" and job["queue"] != "qe"
    r = job["result"]
    assert r["qe"]["gap_eV"] == 4.6748 and r["meta"]["nk"] == 129 and r["tick_labels"][:2] == ["Γ", "K"]
    prov = json.loads(client.get(f"/api/files/{r['qe_files']['provenance.json']}/download", headers=alice).content)
    assert prov["program"]["version"] == "7.5" and prov["illustrative_project"]["id"] == "dft-hbn"
    runs = client.get(f"/api/dft/projects/{p['id']}/runs", headers=alice).json()
    assert [x["job_id"] for x in runs] == [mem["job"]] and runs[0]["gap_eV"] == 4.6748
    import io
    import zipfile                                   # the run's figures, saved as a run made here saves them
    fig = client.get(f"/api/jobs/{mem['job']}", headers=alice).json()["result"]["figures_file"]
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{fig}/download", headers=alice).content))
    assert sorted(n.split("/")[-1] for n in z.namelist()) == ["hbn_1_band_structure.png", "hbn_1_band_structure.svg"]
    from conftest import remade_figures
    remade_figures(client, alice, mem["job"])            # "Make figures" on a run from before the figures
    assert client.post("/api/skfitter/bands", headers=alice, json={"job_id": mem["job"]}).status_code == 200
    assert client.get("/api/dft", headers=alice).json()["budget"]["used"] == 0          # not Quantum ESPRESSO hours

    # again: the same project; with a file of the run gone, the run is copied in again
    again = client.post("/api/examples/dft-hbn/open", headers=alice).json()
    assert again["id"] == p["id"] and again["settings"]["dft"]["job"] == mem["job"]
    fid = r["qe_files"]["qe_bands.xml"]
    assert client.delete(f"/api/files/{fid}", headers=alice).status_code in (200, 204)
    third = client.post("/api/examples/dft-hbn/open", headers=alice).json()
    assert third["id"] == p["id"] and third["settings"]["dft"]["job"] != mem["job"]
    assert client.get(f"/api/jobs/{third['settings']['dft']['job']}", headers=alice).json()["status"] == "succeeded"

    # try this: a new DFT project with the recipe changed
    t = client.post("/api/examples/dft-hbn/try/dos", headers=alice)
    assert t.status_code == 201, t.text
    t = t.json()
    tm = t["settings"]["dft"]
    assert t["product"] == "dft" and "example" not in t["settings"] and tm["qe"]["recipe"]["dos"] == {}
    assert tm["from_example"]["id"] == "dft-hbn" and tm["seed"] == "hbn_dos" and "With the density" in t["name"]
    k = client.post("/api/examples/dft-hbn/try/kmesh", headers=alice).json()["settings"]["dft"]["qe"]["recipe"]
    assert k["scf"]["kmesh"] == [3, 3, 1] and "nbnd" not in k["bands"]
    big = client.post("/api/examples/dft-hbn/try/bigger", headers=alice).json()["settings"]["dft"]["qe"]["recipe"]
    import prayoga_dft.qe as Q
    v0 = Q.load_template("hbn")["structure"]["lattice"]
    assert big["structure"]["lattice"] != v0
    assert client.post("/api/examples/dft-hbn/try/nope", headers=alice).status_code == 404

    # the dft.example job only fills the example's own project
    other = t["id"]                                                       # a DFT project of hers, not the example
    bad = client.post("/api/jobs", headers=alice, json={"kind": "dft.example", "project_id": other,
                                                         "params": {"example": "dft-hbn"}})
    assert bad.status_code == 422

    # access: an admin limits the example to other users
    client.put("/api/admin/examples/dft-hbn", headers=admin, json={"all_users": False, "user_ids": [], "advanced": False})
    assert client.get("/api/examples/dft-hbn", headers=alice).status_code == 404
    assert client.post("/api/examples/dft-hbn/try/dos", headers=alice).status_code == 404
    lst = client.get("/api/admin/examples", headers=admin).json()
    assert next(x for x in lst if x["id"] == "dft-hbn")["product"] == "dft"


def test_apply_try_spin_reapplies_the_protocol():
    """A spin change applies the protocol again (spin-orbit needs fully relativistic files); unset / set / dos."""
    from prayoga_server import examples as EX

    class Lib(dict):
        sources = {}

        def __len__(self):
            return 1
    called = {}
    import prayoga_dft.qe_library as L
    orig = L.apply_protocol

    def fake(r, lib, protocol, library=None):
        called["args"] = (protocol, library, r["spin"])
        return dict(r, protocol={"name": protocol, "library": "FR"}), ["files from FR"]
    L.apply_protocol = fake
    try:
        r, notes = EX.apply_try({"spin": "none", "protocol": {"name": "fast", "library": "SSSP"}, "hubbard": {"u": {}},
                                 "bands": {"nbnd": 12}}, {"spin": "soc", "unset": ["hubbard"], "dos": {"kspacing": 0.1}},
                                Lib())
    finally:
        L.apply_protocol = orig
    assert called["args"] == ("fast", None, "soc") and notes == ["files from FR"]
    assert "hubbard" not in r and r["dos"] == {"kspacing": 0.1} and r["protocol"]["library"] == "FR"


REAL = ["dft-si", "dft-c", "dft-gaas", "dft-mgo", "dft-zno", "dft-cu", "dft-fe", "dft-nio", "dft-mos2", "dft-bi2se3",
        "dft-2d-mos2-layers", "dft-2d-tmd-soc", "dft-2d-mos2-stacking",
        "dft-spin-valleys", "dft-spin-bilayers", "dft-spin-rashba", "dft-nio-uv", "dft-ph-si", "dft-ph-mgo", "dft-ph-fe"]
PHONONS = {"dft-ph-si", "dft-ph-mgo", "dft-ph-fe"}
SPIN = {"dft-spin-valleys", "dft-spin-bilayers", "dft-spin-rashba"}


@pytest.mark.parametrize("example_id", REAL)
def test_the_ten_are_complete(env, example_id):
    """The pilot's ten: their files, a recipe without errors, a guide, a check that says OK, and every "try this"
    gives a recipe without errors (protocol changes are left to the server's library)."""
    import prayoga_dft.qe as Q
    from prayoga_server import examples as EX
    ex = EX.get_example(example_id)
    if ex is None:
        pytest.skip("examples/dft not in this checkout")
    assert ex["product"] == "dft" and ex["check"].startswith("OK")
    for name, path in EX.dft_files(ex).items():
        assert os.path.isfile(path), path
    assert {"qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "provenance.json"} <= set(EX.dft_files(ex))
    recipe = EX.dft_recipe(ex)
    assert not Q.errors(Q.normalize(recipe)[1])
    if example_id in SPIN:                                # the spin texture, as format version 2 (sigma)
        import prayoga_dft.qe_results as QR
        with EX.unpacked(EX.dft_files(ex)["qe_spin_texture.json"]) as (path, _):
            with open(path, encoding="utf-8") as fh:
                tex = json.load(fh)
        QR.check_spin_texture(tex)
        assert tex["version"] == 2 and recipe.get("spin_texture")
        assert max(abs(v) for row in tex["sz"] for v in row) > 0.5      # sigma, not bands.x's s = sigma / 2
    if example_id in PHONONS:                             # the phonons (P3) with their files and sum rules
        import prayoga_dft.qe_phonons as PH
        assert {"qe_phonons.json", "qe_ph_dyn.zip", "matdyn.freq", "matdyn.freq.gp", "matdyn.phdos"} <= set(
            EX.dft_files(ex)) and recipe.get("phonons")
        with EX.unpacked(EX.dft_files(ex)["qe_phonons.json"]) as (path, _):
            with open(path, encoding="utf-8") as fh:
                ph = json.load(fh)
        g = ph["gamma"]
        assert g["asr_applied"] and min(g["frequencies_cm1"]) >= 0 and PH.born_asr(g.get("born") or []) == (
            g.get("born") or []) and ph["dispersion"]["ticks"] and ph["dos"]
        for i in range(3):                                # charge neutrality: the Born charges sum to zero
            assert abs(sum(b["Z"][i][i] for b in g.get("born") or [])) < 1e-9
    pub = EX.public(ex, with_guide=True)
    assert pub["guide"].startswith("# ") and pub["result"]["qe_version"] == "7.5"
    assert len(ex["tries"]) >= 2
    for t in ex["tries"]:
        change = {k: v for k, v in t["change"].items() if k not in ("protocol", "library")}
        r, _ = EX.apply_try(recipe, change, None)
        assert not Q.errors(Q.normalize(r)[1]), (t["id"], Q.errors(Q.normalize(r)[1]))
        assert r != recipe or "protocol" in t["change"], t["id"]


@pytest.fixture
def defect_example(env, tmp_path):
    """A defect illustrative project (D-3): the defect run and its host reference, from the hBN files."""
    import prayoga_dft.qe as Q
    import prayoga_dft.qe_defect_states as DS
    root = tmp_path / "examples"
    d = root / "dft" / "dft-def-x"
    d.mkdir(parents=True)
    base = Q.load_template("hbn")
    sc = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    recipes = {
        ".": dict(base, defect={"label": "X", "host": base["name"], "supercell": sc, "atoms": [1], "shells": [],
                                "vacancies": [], "center": [0.333, 0.667, 0.0], "cells": 1, "host_recipe": base}),
        "host": dict(base, defect={"label": "host", "reference": True, "host": base["name"], "supercell": sc,
                                   "cells": 1, "atoms": [], "vacancies": [], "shells": []})}
    for sub, rec in recipes.items():
        out = d / sub
        out.mkdir(exist_ok=True)
        for name in ("qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_bands.xml"):
            shutil.copyfile(os.path.join(HBN, name), out / name)
        st = DS.defect_states(HBN, rec)
        (out / "qe_defect_states.json").write_text(json.dumps(st))
        (out / "recipe.json").write_text(json.dumps(rec))
        (out / "summary.json").write_text(json.dumps({"qe": {"gap_eV": 4.6748, "total_energy_eV": -542.4,
                                                             "defect_states": DS.summary_of(st), "warnings": []}}))
    files = ["qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_defect_states.json"]
    (d / "GUIDE.md").write_text("# A defect\n")
    (d / "example.json").write_text(json.dumps({
        "id": "dft-def-x", "order": 20, "name": "A defect", "material": "hBN", "speciality": ["Defect"],
        "summary": "A defect with its host.", "seed": "defect", "recipe": "recipe.json", "run": "summary.json",
        "files": files, "reference": "-", "check": "OK", "tries": [],
        "runs": [{"seed": "host", "title": "Host reference", "recipe": "host/recipe.json", "run": "host/summary.json",
                  "files": [f"host/{n}" for n in files]}]}))
    env(PRAYOGA_EXAMPLES_DIR=str(root))
    return root


def test_defect_example(defect_example, client, alice):
    one = client.get("/api/examples/dft-def-x", headers=alice).json()
    assert one["runs"] == [{"seed": "host", "title": "Host reference"}]
    p = client.post("/api/examples/dft-def-x/open", headers=alice).json()
    mem = p["settings"]["dft"]
    assert len(mem["extra_jobs"]) == 1
    host = client.get(f"/api/jobs/{mem['extra_jobs'][0]}", headers=alice).json()
    main = client.get(f"/api/jobs/{mem['job']}", headers=alice).json()
    assert host["status"] == main["status"] == "succeeded", (host.get("error"), main.get("error"))
    assert host["result"]["seed"] == "host" and "qe_defect_states.json" in main["result"]["qe_files"]
    runs = client.get(f"/api/dft/projects/{p['id']}/runs", headers=alice).json()
    assert {r["job_id"] for r in runs} == {mem["job"], host["id"]}
    lv = client.get(f"/api/dft/runs/{mem['job']}/defect_levels", headers=alice)
    assert lv.status_code == 200, lv.text
    assert lv.json()["host_job"] == host["id"] and lv.json()["edges_from"] == "host reference"
    s = client.get(f"/api/dft/runs/{mem['job']}/formation_setup", headers=alice).json()
    assert [h["job_id"] for h in s["hosts"]] == [host["id"]] and [c["q"] for c in s["charges"]] == [0]
    f = client.post("/api/dft/defects/formation", headers=alice, json={"job_ids": [mem["job"]]})
    assert f.status_code == 200, f.text
    assert abs(f.json()["charges"][0]["formation_at_vbm_eV"]) < 1e-6
    # again: the same project and runs; a lost host file brings the host run back
    again = client.post("/api/examples/dft-def-x/open", headers=alice).json()
    assert again["settings"]["dft"]["extra_jobs"] == mem["extra_jobs"]
    fid = host["result"]["qe_files"]["qe_bands.xml"]
    client.delete(f"/api/files/{fid}", headers=alice)
    third = client.post("/api/examples/dft-def-x/open", headers=alice).json()
    assert third["settings"]["dft"]["extra_jobs"] != mem["extra_jobs"] and third["settings"]["dft"]["job"] == mem["job"]


def test_examples_for_some_plans_only(monkeypatch):
    """example.json "plans": only users on those plans (and the users an admin lists, and admins) see it."""
    from types import SimpleNamespace as NS
    from prayoga_server import examples as E
    monkeypatch.setattr(E, "get_example", lambda i: {"id": i, "plans": ["advanced"]} if i == "big" else {"id": i})
    acc = {"all_users": True, "user_ids": [7], "advanced": False}
    free = NS(is_admin=False, id=5, plan=NS(key="free"))
    adv = NS(is_admin=False, id=6, plan=NS(key="advanced"))
    listed = NS(is_admin=False, id=7, plan=NS(key="free"))
    admin = NS(is_admin=True, id=1, plan=NS(key="free"))
    assert not E.can_access(None, free, "big", acc)
    assert E.can_access(None, adv, "big", acc) and E.can_access(None, listed, "big", acc)
    assert E.can_access(None, admin, "big", acc) and E.can_access(None, free, "small", acc)
    assert not E.can_access(None, adv, "big", dict(acc, all_users=False))


RENAMED = ["dft-si", "dft-c", "dft-gaas", "dft-mgo", "dft-zno", "dft-cu", "dft-fe", "dft-nio", "dft-mos2", "dft-bi2se3"]
WANNIER_COPIES = ["wannier-copper-ds", "wannier-gaas-sp", "wannier-iron-spd", "wannier-silicon-sp3"]
PILOT = "G-6 " + "pilot"                     # the pilot's prefix, no longer in the examples' run names (24 Nov 2026)


def _run_names(folder):
    """Every place a finished run names its recipe: recipe.json, summary.json, provenance.json and, in qe_run.zip,
    recipe.yaml, provenance.json and qe_run.json."""
    import zipfile
    import yaml
    names = {}
    for f, key in (("recipe.json", ("name",)), ("summary.json", ("recipe",)), ("provenance.json", ("recipe", "name"))):
        p = os.path.join(folder, f)
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as fh:
                v = json.load(fh)
            if f == "summary.json" and "recipe" not in v:
                v = v["qe"]                                           # the run summary keeps it under "qe"
            for k in key:
                v = v[k]
            names[f] = v
    z = os.path.join(folder, "qe_run.zip")
    if os.path.isfile(z):
        with zipfile.ZipFile(z) as zf:
            names["zip:recipe.yaml"] = yaml.safe_load(zf.read("recipe.yaml"))["name"]
            names["zip:provenance.json"] = json.loads(zf.read("provenance.json"))["recipe"]["name"]
            names["zip:qe_run.json"] = json.loads(zf.read("qe_run.json"))["recipe"]
    return names


@pytest.mark.parametrize("folder", [os.path.join("dft", e) for e in RENAMED] +
                         [os.path.join("wannier", w, "dft") for w in WANNIER_COPIES])
def test_run_names_without_the_pilot_prefix(folder):
    """The pilot runs' recipes are named after the material ("MoS2 monolayer"), the same in every file of the run."""
    d = os.path.join(ROOT, "examples", folder)
    if not os.path.isdir(d):
        pytest.skip("examples/dft not in this checkout")
    names = _run_names(d)
    assert names and len(set(names.values())) == 1, names
    assert not next(iter(names.values())).startswith(PILOT), names


def test_renamed_examples_open(env, client, alice):
    """Each renamed example opens as a project of her own: the dft.example job copies and reads the run, under its
    new name, with the run's own numbers. One app and one user for all ten (the set-up is shared)."""
    from prayoga_server import examples as EX
    opened = 0
    for example_id in RENAMED:
        ex = EX.get_example(example_id)
        if ex is None:
            continue
        with open(os.path.join(ex["_dir"], "recipe.json"), encoding="utf-8") as fh:
            want = json.load(fh)["name"]
        p = client.post(f"/api/examples/{example_id}/open", headers=alice)
        assert p.status_code == 200, (example_id, p.text)
        mem = p.json()["settings"]["dft"]
        assert mem["qe"]["recipe"]["name"] == want and not want.startswith(PILOT), example_id
        job = client.get(f"/api/jobs/{mem['job']}", headers=alice).json()
        assert job["status"] == "succeeded", (example_id, job.get("error"), job.get("log", "")[-1500:])
        with open(os.path.join(ex["_dir"], "summary.json"), encoding="utf-8") as fh:
            summary = json.load(fh)
        assert job["result"]["qe"]["recipe"] == want, example_id
        gap = (summary.get("qe") or summary).get("gap_eV")
        assert gap is None or job["result"]["qe"]["gap_eV"] == pytest.approx(gap), example_id
        opened += 1
    if not opened:
        pytest.skip("examples/dft not in this checkout")


def test_phonon_examples_open(env, client, alice):
    """The phonon examples open as projects of her own, with the phonons readable from the run (the Born charges with
    the sum rule; ph.x's own kept)."""
    from prayoga_server import examples as EX
    opened = 0
    for example_id in sorted(PHONONS):
        if EX.get_example(example_id) is None:
            continue
        p = client.post(f"/api/examples/{example_id}/open", headers=alice)
        assert p.status_code == 200, (example_id, p.text)
        job_id = p.json()["settings"]["dft"]["job"]
        job = client.get(f"/api/jobs/{job_id}", headers=alice).json()
        assert job["status"] == "succeeded", (example_id, job.get("error"), job.get("log", "")[-1500:])
        r = client.get(f"/api/dft/runs/{job_id}/phonons", headers=alice)
        assert r.status_code == 200, (example_id, r.text)
        ph = r.json()
        assert ph["dispersion"]["ticks"] and ph["dos"], example_id
        if example_id != "dft-ph-fe":
            assert ph["gamma"]["epsilon"] and ph["gamma"]["born_raw"], example_id
        opened += 1
    if not opened:
        pytest.skip("examples/dft not in this checkout")
