# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The Wannier functions illustrative projects (examples/wannier/, made by tools/wannier_examples/make_examples.py):
every folder is complete and its numbers are the ones its guide quotes; opening one gives a Wannier project with the
DFT run and the finished Wannier run copied in (report, band plot, restart files); "try this" gives a new project with
the recipe changed and its own copy of the DFT run, whose kept charge density lets route A start at the nscf - the
recipe checks out against that run's bands (or is refused for the reason the try is about)."""
import gzip
import json
import os
import sys

import pytest

from conftest import ROOT

if os.path.join(ROOT, "tests") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "tests"))

EXAMPLES = os.path.join(ROOT, "examples", "wannier")
IDS = sorted(d for d in os.listdir(EXAMPLES) if os.path.isfile(os.path.join(EXAMPLES, d, "example.json"))) \
    if os.path.isdir(EXAMPLES) else []
pytestmark = pytest.mark.skipif(not IDS, reason="no Wannier illustrative projects")


@pytest.fixture
def qe_on(env, tmp_path):
    from _qe_fixtures import make_library
    env(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([make_library(str(tmp_path / "pseudo"))]))


LEAN = {"wannier-iron-spd", "wannier-iron-soc"}         # packed without .chk and _tb.dat (make_examples.LEAN_DROP)
NOT_CONVERGED = {"wannier-iron-spd", "wannier-iron-soc"}  # disentanglement not converged - their guides say so
# iron-soc's stored run says so only because dis_conv_tol 1e-9 was written as 0 (issue 39); its guide explains it
TOLERANCE_AS_ZERO = {"wannier-iron-soc"}


def test_folders_are_complete():
    from prayoga_server import examples as EX
    found = [e for e in EX.all_examples() if e["product"] == "wannier"]
    assert sorted(e["id"] for e in found) == IDS == ["wannier-bilayer-graphene", "wannier-copper-ds", "wannier-gaas-sp",
                                                     "wannier-graphene-pz", "wannier-iron-soc", "wannier-iron-spd",
                                                     "wannier-silicon-sp3"]
    for ex in found:
        for n in list(ex["dft"]["files"]) + list(ex["wannier"]["files"]) + [ex["wannier"]["summary"], ex["wannier"]["bands"],
                                                                            ex["recipe"], ex["dft"]["recipe"], ex["dft"]["run"]]:
            assert os.path.isfile(os.path.join(ex["_dir"], n)), (ex["id"], n)
        assert os.path.isfile(os.path.join(ex["_dir"], "GUIDE.md"))
        names = set(EX.wannier_files(ex))
        seed = ex["seed"]
        channels = EX.wannier_summary(ex)["seeds"]                         # fe_up, fe_dn for collinear iron
        for c in channels:
            assert {f"{c}.win", f"{c}.eig", f"{c}_hr.dat", f"{c}.wout"} <= names, (ex["id"], c)
            assert (f"{c}.chk" in names) == (ex["id"] not in LEAN), (ex["id"], c)
            assert (f"{c}_tb.dat" in names) == (ex["id"] not in LEAN), (ex["id"], c)   # r(R) (W4d) ...
        assert {f"{seed}_model.json", "wannier_summary.json", "wannier_bands.json"} <= names
        assert "qe_density.zip" in EX.dft_files(ex)
        with gzip.open(os.path.join(ex["_dir"], "wannier", f"{seed}_model.json.gz"), "rt") as fh:
            mats = json.load(fh)["matrices"]
        assert mats.get("position")                                          # ... is in every model
        assert bool(mats.get("spin")) == (ex["id"] == "wannier-iron-soc")    # sigma(R) of the spinors
        r = EX.wannier_result(ex)
        assert r["converged"] == (ex["id"] not in NOT_CONVERGED), ex["id"]
        guide = open(os.path.join(ex["_dir"], "GUIDE.md"), encoding="utf-8").read()
        if ex["id"] in TOLERANCE_AS_ZERO:
            assert "issue 39" in ex["expect"] and "issue 39" in guide and "0.000E+00" in guide
        elif ex["id"] in NOT_CONVERGED:
            assert "does not converge" in ex["expect"] and "not converge" in guide
        assert r["num_wann"] == {"wannier-graphene-pz": 2, "wannier-silicon-sp3": 8, "wannier-bilayer-graphene": 4,
                                 "wannier-copper-ds": 7, "wannier-gaas-sp": 8, "wannier-iron-spd": 9,
                                 "wannier-iron-soc": 18}[ex["id"]]
        assert f"Ω = {r['omega_A2']:.2f} Å²" in ex["expect"], ex["id"]       # the guide's number is the run's
        mem = EX.wannier_memory(ex)
        assert mem["mesh"] == EX.wannier_recipe(ex)["mesh"] and mem["source"] == "dft"
        assert mem["spin"] == {"wannier-iron-spd": "collinear", "wannier-iron-soc": "spinor"}.get(ex["id"], "none")
        for t in ex["tries"]:
            assert {"id", "title", "about", "change"} <= set(t)


def test_open_and_try(qe_on, client, alice, admin):
    h = alice                                                          # the Base plan opens them
    uid = client.get("/api/me", headers=h).json()["id"]                # (four "try this" projects: above Base's 3)
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"set_overrides": {"storage.max_projects": 10}})
    lst = {e["id"]: e for e in client.get("/api/examples", headers=h).json()}
    si = lst["wannier-silicon-sp3"]
    assert si["product"] == "wannier" and si["result"]["num_wann"] == 8 and si["recipe"]["projections"] == {"Si": ["sp3"]}
    assert "silicon_model.json" in si["files"] and si["tries"][0]["id"] == "mesh8"
    p = client.post("/api/examples/wannier-silicon-sp3/open", headers=h)
    assert p.status_code == 200, p.text
    p = p.json()
    assert p["product"] == "wannier" and p["settings"]["example"] == "wannier-silicon-sp3"
    mem = p["settings"]["wannier"]
    assert mem["mesh"] == [6, 6, 6] and mem["projections"] == {"Si": ["sp3"]} and mem["dft_run"] and mem["job"]
    dft = client.get(f"/api/jobs/{mem['dft_run']}", headers=h).json()
    assert dft["status"] == "succeeded", dft.get("error")
    assert dft["result"]["qe_files"]["qe_density.zip"] and dft["result"]["qe"]["density_prefix"] == "silicon"
    w = client.get(f"/api/jobs/{mem['job']}", headers=h).json()
    assert w["status"] == "succeeded", w.get("error")
    assert w["result"]["dft_run"] == mem["dft_run"] and w["result"]["density_reused"] and w["result"]["model_file"]
    rep = client.get(f"/api/wannier/runs/{w['id']}/report", headers=h).json()
    assert len(rep["channels"]["silicon"]["spreads"]["each"]) == 8
    b = client.get(f"/api/wannier/runs/{w['id']}/bands", headers=h).json()
    assert len(b["model"]["silicon"]) == 8
    assert client.post("/api/examples/wannier-silicon-sp3/open", headers=h).json()["id"] == p["id"]   # one copy
    # the check of the copy's recipe against its own DFT run
    from prayoga_server import examples as EX
    rec = {**EX.wannier_recipe(EX.get_example("wannier-silicon-sp3")), "source": {"dft_run": mem["dft_run"]}}
    c = client.post("/api/wannier/check", headers=h, json={"recipe": rec}).json()
    assert c["ok"], c["issues"]
    # "try this": a new project with the recipe changed and a DFT run of its own (no Wannier run yet)
    t = client.post("/api/examples/wannier-silicon-sp3/try/mesh8", headers=h)
    assert t.status_code == 201, t.text
    t = t.json()
    tm = t["settings"]["wannier"]
    assert tm["mesh"] == [8, 8, 8] and tm["from_example"]["id"] == "wannier-silicon-sp3" and "job" not in tm
    assert "example" not in t["settings"] and tm["dft_run"] != mem["dft_run"]
    assert client.get(f"/api/jobs/{tm['dft_run']}", headers=h).json()["status"] == "succeeded"
    c = client.post("/api/wannier/check", headers=h, json={"recipe": {**rec, "mesh": [8, 8, 8], "source": {"dft_run": tm["dft_run"]}}}).json()
    assert any(i["code"] == "limit.max_kpoints" for i in c["issues"])          # 512 k-points: above the Base plan
    # the graphene try into the σ bands is refused by the window check, as its guide says
    g = client.post("/api/examples/wannier-graphene-pz/try/frozen-sigma", headers=h).json()
    gm = g["settings"]["wannier"]
    grec = {**EX.wannier_recipe(EX.get_example("wannier-graphene-pz")), "windows": gm["windows"],
            "source": {"dft_run": gm["dft_run"]}}
    c = client.post("/api/wannier/check", headers=h, json={"recipe": grec}).json()
    assert any(i["code"] == "windows.frozen_too_many" for i in c["issues"]), c["issues"]
    # copper's "s and d on the atom": the expert lines go, six functions
    cu = client.post("/api/examples/wannier-copper-ds/try/atom-s", headers=h).json()["settings"]["wannier"]
    assert cu["projections"] == {"Cu": ["s", "d"]} and cu["expert"] == "" and cu["num_wann"] is None
    nf = client.post("/api/examples/wannier-silicon-sp3/try/no-frozen", headers=h).json()["settings"]["wannier"]
    assert nf["windows"] == {"outer": [-15.0, 12.0]}                           # the frozen window is gone


def test_references_page_has_wannier(client, alice):
    from prayoga_server.api import references as API
    API._sections.cache_clear()
    sec = {s["key"]: s for s in client.get("/api/references", headers=alice).json()}
    w = sec["wannier"]
    assert w["program"] == "Tight Binding (Wannier functions)"
    keys = [r["key"] for r in w["references"]]
    assert "marzari1997maximally" in keys and "souza2001maximally" in keys
    assert any("disentanglement" in u for r in w["references"] for u in r["used_for"])


def test_bilayer_gate_tunable_gap():
    """The bilayer's model carries its position matrices: a field across the layers opens the gap at K the guide
    quotes (the gap at K follows DFT in the same field to 0.1 meV, tools/wannier_efield)."""
    import gzip
    from prayoga_server import examples as EX
    from prayoga_tb import TBModel
    from prayoga_tb.analysis import analyse
    ex = EX.get_example("wannier-bilayer-graphene")
    with gzip.open(os.path.join(ex["_dir"], "wannier", "bilayer_model.json.gz"), "rt") as fh:
        m = TBModel.from_dict(json.load(fh))
    assert m.position_matrices and m.n_sites == 4
    assert "bilayer_tb.dat" in EX.wannier_files(ex)                              # restarts keep r(R)
    r = analyse(m, {"analysis": "efield", "sweep": {"E_min": 0.0, "E_max": 0.1, "n": 2}, "mesh": 12})
    assert abs(r["rows"][0]["gap"]) < 2e-3 and r["position_matrices"]
    assert abs(r["rows"][1]["gap"] - 0.214) < 0.005                               # the smallest gap at 0.1 V/Å
    assert "214 meV at 0.1 V/Å" in ex["expect"]



@pytest.mark.slow       # long (whole examples): slow.yml, not the fast checks
def test_lean_iron_examples_open_and_model_again(qe_on, client, alice, admin):
    """The Fe projects are packed without .chk and _tb.dat: they open with both channels (collinear) or their spin
    matrices (spin-orbit), and "the model again" with a cut-off keeps sigma(R) and r(R) from the run's own model."""
    import gzip as _gz
    h = alice
    uid = client.get("/api/me", headers=h).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"set_overrides": {"storage.max_projects": 10}})
    for ex_id, seed, chans, spin_m in (("wannier-iron-spd", "fe", ["fe_up", "fe_dn"], False),
                                      ("wannier-iron-soc", "fe_soc", ["fe_soc"], True)):
        p = client.post(f"/api/examples/{ex_id}/open", headers=h)
        assert p.status_code == 200, p.text
        mem = p.json()["settings"]["wannier"]
        w = client.get(f"/api/jobs/{mem['job']}", headers=h).json()
        assert w["status"] == "succeeded", w.get("error")
        assert w["result"]["seeds"] == chans and bool(w["result"]["spin_matrices"]) == spin_m
        assert not any(n.endswith(".chk") for n in w["result"]["files"])     # the page hides "more iterations"
        rep = client.get(f"/api/wannier/runs/{w['id']}/report", headers=h).json()
        assert sorted(rep["channels"]) == sorted(chans)
        m = client.post("/api/jobs", headers=h, json={"kind": "wannier.model", "project_id": p.json()["id"],
                                                      "params": {"job": w["id"], "hop_cutoff": 1e-3}}).json()
        assert m["status"] == "succeeded", m.get("error")
        assert set(m["result"]["matrices_from_run_model"]) == ({"spin", "position"} if spin_m else {"position"})
        fid = m["result"]["model_file"]
        raw = client.get(f"/api/files/{fid}/download", headers=h).content
        model = json.loads(_gz.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
        assert model["matrices"].get("position") and bool(model["matrices"].get("spin")) == spin_m


def test_admin_lists_wannier_examples_and_advanced_boosts_their_tries(qe_on, client, alice, admin):
    """The admin page's list carries the Wannier projects (product "wannier"), counts their copies, and "Allow
    Advanced plan" reaches the "try this" projects - where route A runs - with route A itself (dft.qe_run)."""
    from prayoga_server import db as DB
    from prayoga_server import examples as EX
    from prayoga_server.models import Project, User
    rows = {r["id"]: r for r in client.get("/api/admin/examples", headers=admin).json()}
    w = {i: r for i, r in rows.items() if r["product"] == "wannier"}
    assert sorted(w) == IDS and all(r["projects"] == 0 for r in w.values())
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"set_overrides": {"storage.max_projects": 10}})
    assert client.post("/api/examples/wannier-silicon-sp3/open", headers=alice).status_code == 200
    t = client.post("/api/examples/wannier-silicon-sp3/try/mesh8", headers=alice).json()
    rows = {r["id"]: r for r in client.get("/api/admin/examples", headers=admin).json()}
    assert rows["wannier-silicon-sp3"]["projects"] == 1                       # the opened copy (tries are not copies)

    def limits():
        with DB.session_factory()() as s:
            return EX.project_limits(s, s.get(User, uid), s.get(Project, t["id"]))
    base = limits()
    assert base["wannier.max_kpoints"] == 400 and not base["dft.qe_run"] and not base["wannier.qe_run"]
    r = client.put("/api/admin/examples/wannier-silicon-sp3", headers=admin, json={"all_users": True, "advanced": True})
    assert r.status_code == 200, r.text
    adv = limits()
    assert adv["wannier.max_kpoints"] == 4096 and adv["dft.qe_run"] and adv["wannier.qe_run"]
    assert adv["dft.qe_hours_month"] == base["dft.qe_hours_month"]          # the account's QE hours stay its own
