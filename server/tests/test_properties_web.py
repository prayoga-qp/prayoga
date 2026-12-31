# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Properties on the web (phase M3b): the product, its limits (and the renamed SKFitter ones), the registry and check
endpoints, and the job kinds properties.electronic / properties.geometric on an uploaded model."""
import json
import os

import numpy as np
import pytest

from conftest import ROOT, remade_figures, upload


def submit(client, h, project, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params})


@pytest.fixture
def project(client, alice):
    return client.post("/api/projects", headers=alice, json={"product": "properties", "name": "MoS2"}).json()["id"]


@pytest.fixture
def advanced(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    return alice


def _upload_model(client, h, project, model, name):
    return upload(client, h, project, name=name, data=json.dumps(model.to_dict()).encode()).json()["id"]


@pytest.fixture
def mos2(client, alice, project):
    from prayoga_tb import textbook
    return _upload_model(client, alice, project, textbook.mos2_three_band(), "mos2_model.json")


def test_product_limits_and_renames(client, alice):
    from prayoga_server.entitlements import RENAMED, renamed_values
    reg = client.get("/api/registry", headers=alice).json()
    assert "properties" in [p["key"] for p in reg["products"]]
    keys = {s["key"] for s in reg["limits"]}
    assert {"properties.enabled", "properties.electronic.enabled", "properties.geometric.enabled",
            "properties.max_kpoints", "properties.max_matrix", "properties.max_sweep_points"} <= keys
    assert "skfitter.properties" not in keys and "skfitter.max_property_kpoints" not in keys
    assert RENAMED["skfitter.properties"] == "properties.geometric.enabled"
    assert renamed_values({"skfitter.properties": True, "skfitter.max_property_kpoints": 5}) == \
        {"properties.geometric.enabled": True, "properties.max_kpoints": 5}
    me = client.get("/api/me", headers=alice).json()["limits"]
    assert me["properties.enabled"] and me["properties.electronic.enabled"] and not me["properties.geometric.enabled"]
    assert me["properties.max_kpoints"] == 64_000
    assert not me["properties.optical.enabled"] and not me["properties.boltzmann.enabled"]     # advanced plan only


def test_registry_endpoint(client, alice, advanced):
    r = client.get("/api/properties/registry", headers=alice).json()
    fam = {f["id"]: f for f in r["families"]}
    assert fam["electronic"]["installed"] and fam["geometric"]["allowed"] and not fam["magnetic"]["installed"]
    assert fam["optical"]["installed"] and fam["boltzmann"]["installed"]
    calc = {c["id"]: c for c in r["calculators"]}
    assert calc["geometric.ahc"]["inputs"]["mesh"]["kind"] == "mesh" and calc["geometric.shc"]["requires"]["spinful"]
    assert r["limits"]["properties.max_matrix"] == 400


def test_check_endpoint(client, alice, project, mos2):
    body = {"model_file": mos2, "project_id": project, "calculations": [
        {"calculator": "geometric.ahc", "inputs": {"mesh": [40, 40, 40]}},
        {"calculator": "electronic.dos", "inputs": {"mesh": [300, 300, 1]}},
        {"calculator": "geometric.chern", "inputs": {"nk": 1}}]}
    r = client.post("/api/properties/check", headers=alice, json=body).json()
    assert r["model"]["formula"] == "Mo" and r["model"]["two_d"]
    assert not [i for i in r["eligible"]["geometric.shc"] if i["level"] == "error"]          # MoS2 here is spinful
    ahc, dos, chern = r["calculations"]
    assert ahc["cost"]["kpoints"] == 1600 and ahc["limit"] == "properties.geometric.enabled"   # base plan
    assert any("time-reversal" in i["message"] for i in ahc["issues"])
    assert dos["cost"]["kpoints"] == 90_000 and dos["limit"] == "properties.max_kpoints" and "64000" in dos["refused"]
    assert "nk" in chern["refused"]
    bad = client.post("/api/properties/check", headers=alice, json={"model_file": "nope"})
    assert bad.status_code == 404


def test_electronic_job(client, alice, project, mos2):
    j = submit(client, alice, project, "properties.electronic", {"model_file": mos2, "calculations": [
        {"calculator": "electronic.bands", "inputs": {"weights": "orbital"}},
        {"calculator": "electronic.dos", "inputs": {"mesh": [24, 24, 1]}},
        {"calculator": "electronic.edges"}]}).json()
    assert j["status"] == "succeeded", j
    res = j["result"]
    bands, dos, edges = res["results"]
    assert bands["views"][0]["type"] == "bands" and set(bands["views"][0]["weights"]) == {"dz2", "dxy", "dx2y2"}
    assert "2.0000" in dict(dos["summary"])["electrons per cell below E_F"]
    assert abs(edges["data"]["edges"]["gap"] - 1.5898) < 1e-3
    assert res["files"]["zip"] and any(n.endswith(".csv") for n in bands["files"])
    assert res["kernel"]["orbitals"] == 6
    assert client.get(f"/api/files/{res['files']['zip']}/download", headers=alice).status_code in (200, 307)
    # "Download figures": one PNG and one SVG per plotted view, named as its CSV (tables: CSV only), with the footer
    import io
    import zipfile
    from prayoga_server.storage import get_storage
    from prayoga_server.db import session_factory
    from prayoga_server.models import StoredFile
    assert res["figures_file"] == res["files"]["figures_zip"]
    with session_factory()() as s:
        key = s.get(StoredFile, res["figures_file"]).key
    z = zipfile.ZipFile(io.BytesIO(get_storage().get_bytes(key)))
    figs = sorted(n for n in z.namelist())
    stems = {n.rsplit(".", 1)[0] for n in figs}
    csvs = {f"properties/{n[:-4]}" for r in res["results"] for n in r["files"] if n.endswith(".csv")}
    tables = {f"properties/{n[:-4]}" for r in res["results"] for n in r["files"] if n.endswith(".csv")
              for k, v in enumerate(r["views"]) if v["type"] == "table" and n.split("_", 4)[3:4] == [str(k + 1)]}
    assert tables                                        # electronic.edges: a table
    assert stems == csvs - tables and len(figs) == 2 * len(stems), (stems, csvs)
    svg = z.read(next(n for n in figs if n.endswith(".svg"))).decode()
    assert "PRAYOGA · Band structure" in svg and f"run {j['id'][:12]}" in svg
    remade_figures(client, alice, j["id"])                # "Make figures" on a run from before the figures


def test_compare_names_models_by_file_id(client, alice, project, mos2):
    from prayoga_tb import apply, textbook
    other = _upload_model(client, alice, project, apply(textbook.mos2_three_band(), [
        {"kind": "onsite_shift", "shift": 0.02}]), "shifted_model.json")
    j = submit(client, alice, project, "properties.electronic", {"model_file": mos2, "calculations": [
        {"calculator": "electronic.compare", "inputs": {"models": [other], "labels": ["shifted"], "dk": 0.05}}]}).json()
    assert j["status"] == "succeeded", j
    r = j["result"]["results"][0]
    assert r["inputs"]["models"] == [other] and abs(r["views"][-1]["rows"][0][1] - 20.0) < 1e-6


def test_geometric_needs_the_plan_and_runs(client, alice, admin, project):
    from prayoga_tb import textbook
    h = _upload_model(client, alice, project, textbook.haldane(t2=0.1, M=0.1), "haldane_model.json")
    calcs = [{"calculator": "geometric.chern", "inputs": {"nk": 24}},
             {"calculator": "geometric.ahc", "inputs": {"mesh": [40, 40, 1], "energies": {"min": 0, "max": 0, "n": 1},
                                                        "smearing": 0}}]
    r = submit(client, alice, project, "properties.geometric", {"model_file": h, "calculations": calcs})
    assert r.status_code == 403 and r.json()["limit"] == "properties.geometric.enabled"
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    j = submit(client, alice, project, "properties.geometric", {"model_file": h, "calculations": calcs}).json()
    assert j["status"] == "succeeded", j
    chern, ahc = j["result"]["results"]
    r = submit(client, alice, project, "properties.geometric", {"model_file": h, "calculations": [
        {"calculator": "geometric.ahc", "inputs": {"energies": {"min": -1, "max": 1, "n": 6000}}}]})
    assert r.status_code == 403 and r.json()["limit"] == "properties.max_sweep_points"
    assert abs(chern["data"]["occupied"]["C"] + 1) < 1e-9
    assert ahc["calculator"]["id"] == "geometric.ahc" and np.isfinite(ahc["data"]["sigma"][0])


def test_job_checks_and_worker_limits(client, alice, project, mos2):
    r = submit(client, alice, project, "properties.electronic", {"model_file": mos2, "calculations": [
        {"calculator": "geometric.chern"}]})
    assert r.status_code == 422 and "not a electronic property" in r.text
    r = submit(client, alice, project, "properties.electronic", {"model_file": mos2, "calculations": [
        {"calculator": "electronic.dos", "inputs": {"energies": {"min": -1, "max": 1, "n": 2000}}}]})
    assert r.status_code == 201                                # a DOS grid is not a sweep
    r = submit(client, alice, project, "properties.geometric", {"model_file": mos2, "calculations": [
        {"calculator": "geometric.ahc", "inputs": {"energies": {"min": -1, "max": 1, "n": 2000}}}]})
    assert r.status_code == 403 and r.json()["limit"] == "properties.geometric.enabled"
    r = submit(client, alice, project, "properties.electronic", {"model_file": mos2, "calculations": [
        {"calculator": "electronic.nope"}]})
    assert r.status_code == 422 and "unknown property" in r.text
    j = submit(client, alice, project, "properties.electronic", {"model_file": mos2, "calculations": [
        {"calculator": "electronic.dos", "inputs": {"mesh": [300, 300, 1]}}]}).json()
    assert j["status"] == "failed" and "k-points" in j["error"]
    from prayoga_tb import textbook
    cubic = _upload_model(client, alice, project, textbook.cubic_s(), "cubic_model.json")
    j = submit(client, alice, project, "properties.electronic", {"model_file": cubic, "calculations": [
        {"calculator": "electronic.edges"}]}).json()
    assert j["status"] == "failed" and "metal" in j["error"]


def test_model_and_modify_jobs_of_a_properties_project(client, alice, project, mos2):
    assert client.get("/api/properties/fits", headers=alice).json() == []
    m = submit(client, alice, project, "properties.model", {"model_file": mos2}).json()
    assert m["status"] == "succeeded", m
    assert m["result"]["summary"]["formula"] == "Mo" and m["result"]["model_file"] == mos2
    j = submit(client, alice, project, "properties.modify", {"model_file": mos2, "modifiers": [
        {"kind": "zeeman", "B": [0, 0, 10]}]}).json()
    assert j["status"] == "succeeded", j
    e = submit(client, alice, project, "properties.electronic", {"model_file": j["result"]["model_file"], "calculations": [
        {"calculator": "electronic.edges"}]}).json()
    assert e["status"] == "succeeded", e
    assert e["result"]["results"][0]["model"]["modifiers"][0]["kind"] == "zeeman"
    r = submit(client, alice, project, "negf.model", {"model_file": mos2})       # a Properties project runs its own kinds
    assert r.status_code == 422


def test_wannierberri_engine(client, advanced, project, monkeypatch):
    """M3e: a calculation may name an engine; it is checked against the calculator and what can be used here."""
    from prayoga_tb import textbook
    from prayoga_properties import engines
    h = _upload_model(client, advanced, project, textbook.haldane(t2=0.1, M=0.1), "haldane_model.json")
    reg = client.get("/api/properties/registry", headers=advanced).json()
    assert reg["engines"]["native"]["ok"] and "wannierberri" in reg["engines"]
    r = submit(client, advanced, project, "properties.geometric", {"model_file": h, "calculations": [
        {"calculator": "geometric.chern", "engine": "wannierberri"}]})
    assert r.status_code == 422 and "not available" in r.text
    c = client.post("/api/properties/check", headers=advanced, json={"model_file": h, "calculations": [
        {"calculator": "geometric.wilson", "engine": "wannierberri"}]}).json()
    assert "not available" in c["calculations"][0]["refused"]
    calcs = [{"calculator": "geometric.ahc", "engine": "wannierberri",
              "inputs": {"mesh": [30, 30, 1], "energies": {"min": 0, "max": 0, "n": 1}, "smearing": 0, "refine": False}},
             {"calculator": "geometric.ahc",
              "inputs": {"mesh": [30, 30, 1], "energies": {"min": 0, "max": 0, "n": 1}, "smearing": 0, "refine": False}}]
    if reg["engines"]["wannierberri"]["ok"]:
        j = submit(client, advanced, project, "properties.geometric", {"model_file": h, "calculations": calcs}).json()
        assert j["status"] == "succeeded", j
        wb, native = j["result"]["results"]
        assert wb["engine"] == "wannierberri" and native["engine"] == "native"
        assert abs(wb["data"]["sigma"][0] - native["data"]["sigma"][0]) < 1e-5
    from prayoga_properties.engines import wbremote          # the status of whichever backend is in use (driver)
    monkeypatch.setattr(wbremote, "status", lambda refresh=False: {
        "ok": False, "version": None, "flavour": None, "driver": None,
        "message": "Properties needs WannierBerri 1.5 or later."})
    engines.status(refresh=True)
    try:
        assert not client.get("/api/properties/registry", headers=advanced).json()["engines"]["wannierberri"]["ok"]
        r = submit(client, advanced, project, "properties.geometric", {"model_file": h, "calculations": calcs[:1]})
        assert r.status_code == 422 and "Properties needs WannierBerri" in r.text
        c = client.post("/api/properties/check", headers=advanced, json={"model_file": h, "calculations": calcs[:1]})
        assert "Properties needs WannierBerri" in c.json()["calculations"][0]["refused"]
    finally:
        engines._STATUS.clear()


def _fake_wannier_run(client, h, project_id, model, postw90=True, spin="spinor", zip_data=b"PK" + b"0" * 100):
    """A finished wannier.qe job with a postw90 zip (not a real one: the w90 route is only chosen, then refused by the
    model check or used for its record) and the run's model file."""
    import uuid
    from prayoga_server import db as D
    from prayoga_server.models import Job, User
    model_fid = _upload_model(client, h, project_id, model, "fe_model.json")
    zip_fid = upload(client, h, project_id, name="fe_postw90_files.zip", data=zip_data).json()["id"]
    qe = json.load(open(os.path.join(ROOT, "examples", "wannier", "wannier-iron-soc", "dft", "recipe.json")))
    with D.session_factory()() as s:
        u = s.query(User).filter(User.email == "alice@example.org").one()
        j = Job(id=uuid.uuid4().hex, owner_id=u.id, project_id=project_id, kind="wannier.qe", product="wannier", status="succeeded",
                params={"recipe": {"seed": "fe", "projections": {"Fe": ["s", "p", "d"]},
                                   "options": {"use_ws_distance": True}, "source": {"qe_recipe": qe}}},
                result={"seed": "fe", "spin": spin, "efermi_eV": 18.0067, "model_file": model_fid,
                        "postw90": ({"file": zip_fid, "total_bytes": 102, "files": {"fe.chk": 1, "fe.eig": 1,
                                                                                    "fe.mmn": 1, "fe.spn": 1}}
                                    if postw90 else None)})
        s.add(j)
        s.commit()
        return j.id, model_fid, zip_fid


def test_wannierberri_w90_route_plumbing(client, advanced, project):
    """A Properties job with the WannierBerri engine gets the postw90 files of the Wannier run behind its model
    (``_w90``: through the properties.model job's wannier_run), never from the user; a model that is not byte for byte
    the run's own (modified, or another file) falls back to the tb route with the reason."""
    from prayoga_properties.engines import wbremote
    from prayoga_server import db as D
    from prayoga_server.models import User
    from prayoga_server.products.properties import prepare_calculations
    m = _spinful_toy()
    run_id, run_model, zip_fid = _fake_wannier_run(client, advanced, project, m)
    mj = submit(client, advanced, project, "properties.model",
                {"model_file": run_model, "copy": True, "wannier_run": run_id}).json()
    assert mj["status"] == "succeeded", mj
    model = mj["result"]["model_file"]
    calcs = [{"calculator": "geometric.shc", "engine": "wannierberri",
              "inputs": {"mesh": [8, 8, 1], "energies": {"min": 0, "max": 0, "n": 1}, "refine": False}}]
    with D.session_factory()() as s:
        u = s.query(User).filter(User.email == "alice@example.org").one()
        p = prepare_calculations(s, u, None, {"model_file": model, "calculations": calcs, "_w90": {"file": "x"}})
        assert prepare_calculations(s, u, None, {"model_file": model, "calculations": [
            {"calculator": "geometric.ahc"}]}).get("_w90") is None          # native: nothing looked up
    w = p["_w90"]
    assert w["file"] == zip_fid and w["job"] == run_id and w["spin"] and not w["ryoo"] and "unusable" not in w
    assert w["efermi"] == 18.0067 and w["use_ws_distance"] and w["run_model_file"] == run_model
    sym = w["symmetry"]
    assert sym["proj"] == ["Fe:s;p;d"] and sym["atom_name"] == ["Fe"] and sym["magmom"] == [[0.0, 0.0, 0.5]] and sym["soc"]
    if not wbremote.status()["ok"]:
        return
    # the copied model is the run's own: the w90 route is chosen; the zip here is not a real one, so it fails there
    j = submit(client, advanced, project, "properties.geometric", {"model_file": model, "calculations": calcs}).json()
    assert j["params"]["_w90"]["file"] == zip_fid
    assert j["status"] == "failed" and ("zip" in j["error"].lower() or "postw90" in j["error"]), j["error"]
    # a modified model: tb, with the reason
    mod = submit(client, advanced, project, "properties.modify", {"model_file": model, "modifiers": [
        {"kind": "zeeman", "B": [0, 0, 1]}]}).json()
    j = submit(client, advanced, project, "properties.geometric",
               {"model_file": mod["result"]["model_file"], "calculations": calcs}).json()
    assert j["status"] == "succeeded", j.get("error")
    r = j["result"]["results"][0]
    assert r["engine_info"]["route"] == "tb" and any("modifiers" in x for x in r["warnings"])


def _spinful_toy():
    """Kane-Mele as a "Wannier" model (kind wannier), so the tb fallback is a warning."""
    from prayoga_tb import textbook as T
    from prayoga_tb.model import TBModel
    km = T.kane_mele(lam_so=0.1, lam_v=0.05)
    return TBModel(lattice=km.lattice, species=km.species, frac_coords=km.frac_coords,
                   site_orbitals=[km.orbital_labels(i) for i in range(2)], onsite=[km.onsite(i) for i in range(2)],
                   hoppings=dict(km._hop), spinful=True, soc=True, kind="wannier")


def test_postw90_engine_runs_on_the_qe_worker(client, advanced, project, monkeypatch, tmp_path):
    """The postw90 engine: refused without a QE worker; with one, the job goes to the qe queue, and the worker runs the
    QE bin dir's postw90.x on the Wannier run's own files (a stand-in program here)."""
    import io
    import stat
    import sys
    import zipfile
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from test_properties_postw90 import FAKE
    from prayoga_server.products.properties import route_calculations
    calcs = [{"calculator": "geometric.ahc", "engine": "postw90",
              "inputs": {"mesh": [4, 4, 1], "energies": {"min": 0, "max": 0, "n": 1}, "smearing": 0, "refine": False}}]
    assert route_calculations({"calculations": calcs}) == "qe"
    assert route_calculations({"calculations": [{"calculator": "geometric.ahc"}]}) is None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for ext, data in (("chk", b"\0"), ("eig", b"1 1 0\n"), ("mmn", b"x"), ("spn", b"\0\1"),
                          ("win", b"num_wann = 4\nbegin projections\nC: pz\nend projections\n")):
            zf.writestr(f"fe.{ext}", data)
    m = _spinful_toy()
    run_id, run_model, zip_fid = _fake_wannier_run(client, advanced, project, m, zip_data=buf.getvalue())
    model = submit(client, advanced, project, "properties.model",
                   {"model_file": run_model, "copy": True, "wannier_run": run_id}).json()["result"]["model_file"]
    r = submit(client, advanced, project, "properties.geometric", {"model_file": model, "calculations": calcs})
    assert r.status_code == 422 and "Quantum ESPRESSO worker" in r.text
    reg = client.get("/api/properties/registry", headers=advanced).json()
    assert not reg["engines"]["postw90"]["ok"]
    bindir = tmp_path / "qebin"
    bindir.mkdir()
    prog = bindir / "postw90.x"
    prog.write_text(FAKE.format(python=sys.executable).lstrip())
    prog.chmod(prog.stat().st_mode | stat.S_IEXEC)
    from prayoga_server.config import get_settings
    # the settings changed in place: re-reading them (the env fixture) would empty a shared test database (CI)
    monkeypatch.setattr(get_settings(), "qe_available", True)
    monkeypatch.setattr(get_settings(), "qe_bin_dir", str(bindir))
    from prayoga_properties.engines import postw90 as P9
    monkeypatch.setattr(P9, "LAUNCHER", [sys.executable])        # the stand-in is a Python script (Windows too)
    assert client.get("/api/properties/registry", headers=advanced).json()["engines"]["postw90"]["ok"]
    j = submit(client, advanced, project, "properties.geometric", {"model_file": model, "calculations": calcs}).json()
    assert j["status"] == "succeeded", j.get("error")
    res = j["result"]["results"][0]
    assert res["engine"] == "postw90" and res["engine_info"]["route"] == "w90" and res["engine_info"]["runs"] == 1
    assert abs(res["data"]["sigma"][0]) < 1e-9                # the stand-in's σ_xy = 3 E (E_F of the model: 0)
    from prayoga_server import db as D
    from prayoga_server.models import Job
    with D.session_factory()() as s_:
        assert s_.get(Job, j["id"]).queue == "qe"
    # optics (postw90 only: its engine need not be named) and Boltzmann transport with the postw90 engine named
    # (its default engine is native)
    for kind, calc, inputs, eng in (("properties.optical", "optical.kubo", {"mesh": [4, 4, 1],
                                                                              "freqs": {"min": 0, "max": 1, "n": 11}}, None),
                                    ("properties.boltzmann", "boltzmann.transport",
                                     {"mesh": [4, 4, 1], "mu": {"min": -0.1, "max": 0.1, "n": 3}}, "postw90")):
        j = submit(client, advanced, project, kind, {"model_file": model, "calculations": [
            {"calculator": calc, "inputs": inputs, **({"engine": eng} if eng else {})}]}).json()
        assert j["status"] == "succeeded", j.get("error")
        assert j["result"]["results"][0]["engine"] == "postw90" and j["params"]["calculations"][0]["engine"] == "postw90"
        with D.session_factory()() as s_:
            assert s_.get(Job, j["id"]).queue == "qe"
    # a WannierBerri system already cached for these files (an earlier job on this worker): postw90.x still gets them
    from types import SimpleNamespace
    from prayoga_server.products.properties import _wb_cache
    cache = _wb_cache(SimpleNamespace(workdir=os.path.join(get_settings().work_dir, "job_x")), zip_fid)
    os.makedirs(cache, exist_ok=True)
    open(os.path.join(cache, "done"), "w").close()
    boltz = {"calculator": "boltzmann.transport", "engine": "postw90",
             "inputs": {"mesh": [4, 4, 1], "mu": {"min": -0.1, "max": 0.1, "n": 3}}}
    j = submit(client, advanced, project, "properties.boltzmann", {"model_file": model, "calculations": [boltz]}).json()
    assert j["status"] == "succeeded", j.get("error")
    # a collinear run (the channels fe_up, fe_dn): Boltzmann transport on both; a calculation that does not add
    # channels up is refused with the reason
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for ch in ("up", "dn"):
            for ext, data in (("chk", b"\0"), ("eig", b"1 1 0\n"), ("mmn", b"x"), ("win", b"num_wann = 4\n")):
                zf.writestr(f"fe_{ch}.{ext}", data)
    run_c, run_model_c, _ = _fake_wannier_run(client, advanced, project, m, spin="collinear", zip_data=buf.getvalue())
    model_c = submit(client, advanced, project, "properties.model",
                     {"model_file": run_model_c, "copy": True, "wannier_run": run_c}).json()["result"]["model_file"]
    j = submit(client, advanced, project, "properties.boltzmann", {"model_file": model_c, "calculations": [boltz]}).json()
    assert j["status"] == "succeeded", j.get("error")
    w = j["params"]["_w90"]
    assert w["collinear"] and w["seeds"] == ["fe_up", "fe_dn"] and "unusable" not in w and not w["spin"]
    res = j["result"]["results"][0]
    assert res["engine_info"]["spin_channels"] == ["up", "down"] and res["engine_info"]["runs"] == 2
    j = submit(client, advanced, project, "properties.geometric", {"model_file": model_c, "calculations": calcs}).json()
    assert j["status"] == "failed" and "collinear run" in j["error"], j.get("error")
    fam = {f["id"]: f for f in client.get("/api/properties/registry", headers=advanced).json()["families"]}
    assert fam["optical"]["installed"] and fam["optical"]["allowed"] and fam["boltzmann"]["allowed"]


def test_a_stale_cache_copy_is_not_counted_and_goes_with_its_id(tmp_path):
    from types import SimpleNamespace
    """The engine keeps an unreadable cache aside as <id>.stale-<time> when it rebuilds it; the worker's cache
    folder does not count those copies against WB_CACHE_KEEP and removes one when its id is gone."""
    from prayoga_server.products import properties as PP
    root = tmp_path / "wb_cache"
    for d in ("a", "a.stale-20261125-110300", "gone.stale-20261120-000000", "b"):
        (root / d).mkdir(parents=True)
    path = PP._wb_cache(SimpleNamespace(workdir=str(tmp_path / "job_x")), "c")
    assert path == str(root / "c")
    left = sorted(os.listdir(root))
    assert "a.stale-20261125-110300" in left and "gone.stale-20261120-000000" not in left and {"a", "b"} <= set(left)
