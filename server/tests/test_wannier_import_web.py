# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Importing a Wannier run on the server: the import project, uploads with purpose wannier_import (the plan's import
limit; off on Base), the wannier.import job (accepted / warned / refused / an administrator's override), the run in
the runs list as imported, and Properties: the run's postw90 files reached through a properties.model job (route
w90), the import's warnings and source in every route-w90 result. Data: the silicon sp3 example
(tests/test_wannier_import.py builds the zips)."""
import json
import os
import sys

import pytest

from conftest import ROOT, upload

sys.path.insert(0, os.path.join(ROOT, "tests"))
import test_wannier_import as T  # noqa: E402


def submit(client, h, project, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params})


@pytest.fixture
def advanced(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    return alice


def _up(client, h, pid, path, purpose="wannier_import"):
    data = open(path, "rb").read()
    r = client.post(f"/api/projects/{pid}/files", headers=h,
                    json={"name": os.path.basename(path), "size": len(data), "purpose": purpose})
    assert r.status_code == 201, r.text
    link = r.json()["upload"]
    assert client.put(link["url"].replace("http://testserver", ""), content=data, headers=link["headers"]).status_code == 200
    return client.post(f"/api/files/{r.json()['file']['id']}/complete", headers=h).json()["id"]


def _import(client, h, tmp_path, model=None, **params):
    tmp_path.mkdir(parents=True, exist_ok=True)
    pid = client.post("/api/wannier/import/project", headers=h).json()["id"]
    a = _up(client, h, pid, T.run_zip(tmp_path / f"{T.SEED}_wannier_run.zip", model=model))
    b = _up(client, h, pid, T.postw90_zip(tmp_path / f"{T.SEED}_postw90_files.zip"))
    return pid, submit(client, h, pid, "wannier.import", {"files": [a, b], **params}).json()


def test_base_plan_cannot_import(client, alice, tmp_path):
    no = client.post("/api/wannier/import/project", headers=alice)              # refused, and says why
    assert no.status_code == 403 and no.json()["limit"] == "wannier.import" and "not included in your plan" in no.text
    pid = client.post("/api/projects", headers=alice, json={"product": "wannier", "name": "w"}).json()["id"]
    r = client.post(f"/api/projects/{pid}/files", headers=alice,
                    json={"name": "x.zip", "size": 10, "purpose": "wannier_import"})
    assert r.status_code in (402, 403) and "not included" in r.text
    assert client.post(f"/api/projects/{pid}/files", headers=alice,
                       json={"name": "x.zip", "size": 10, "purpose": "other"}).status_code == 422


def test_import_and_use_from_properties(client, advanced, tmp_path):
    h = advanced
    pid, job = _import(client, h, tmp_path)
    assert job["status"] == "succeeded", (job.get("error"), job.get("log", "")[-1500:])
    again = client.post("/api/wannier/import/project", headers=h).json()
    assert again["id"] == pid and again["name"] == "Imported Wannier runs"          # one project for all imports
    r = job["result"]
    assert r["route"] == "imported" and r["seed"] == T.SEED and r["num_wann"] == 8 and r["efermi_eV"] == 6.2026
    import io
    import zipfile
    figs = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{r['figures_file']}/download", headers=h).content))
    stems = {n.split("/")[-1].rsplit(".", 1)[0] for n in figs.namelist()}     # the imported run's plots as figures
    assert stems and all(st.startswith(T.SEED) for st in stems) and len(figs.namelist()) == 2 * len(stems), stems
    from conftest import remade_figures
    remade_figures(client, h, job["id"])                  # "Make figures" on a run from before the figures
    imp = r["imported"]
    assert [s["name"] for s in imp["sources"]] == [f"{T.SEED}_wannier_run.zip", f"{T.SEED}_postw90_files.zip"]
    assert all(len(s["sha256"]) == 64 for s in imp["sources"]) and imp["verdict"] == "ok" and imp["date"]
    assert imp["band_check"]["max_meV"] < 1 and r["postw90"]["file"] and r["model_file"] and r["summary_file"]
    runs = client.get(f"/api/wannier/projects/{pid}/runs", headers=h).json()
    item = next(x for x in runs if x["job_id"] == job["id"])
    assert item["route"] == "imported" and item["imported"]["sources"][0]["name"].endswith("_wannier_run.zip")
    assert any(x["job_id"] == job["id"] for x in client.get("/api/wannier/runs", headers=h).json())
    rep = client.get(f"/api/wannier/runs/{job['id']}/report", headers=h)
    assert rep.status_code == 200
    # Properties: the model from the imported run; its postw90 files reach the route-w90 calculations
    pp = client.post("/api/projects", headers=h, json={"product": "properties", "name": "Si"}).json()["id"]
    mj = submit(client, h, pp, "properties.model", {"model_file": r["model_file"], "copy": True,
                                                    "wannier_run": job["id"]}).json()
    assert mj["status"] == "succeeded", mj.get("error")
    from prayoga_server import db as D
    from prayoga_server.models import User
    from prayoga_server.products.properties import prepare_calculations
    calcs = [{"calculator": "geometric.ahc", "engine": "wannierberri", "inputs": {}}]
    with D.session_factory()() as s:
        u = s.query(User).filter(User.email == "alice@example.org").one()
        p = prepare_calculations(s, u, None, {"model_file": mj["result"]["model_file"], "calculations": calcs})
    w = p["_w90"]
    assert w["file"] == r["postw90"]["file"] and w["job"] == job["id"] and w["seed"] == T.SEED
    assert w["efermi"] == 6.2026 and "unusable" not in w
    assert w["imported"]["sources"][1]["name"] == f"{T.SEED}_postw90_files.zip" and w["imported"]["warnings"] == []
    assert w.get("symmetry") is None or isinstance(w["symmetry"], dict)


def test_band_difference_warns_refuses_and_admin_overrides(client, advanced, admin, tmp_path):
    _, job = _import(client, advanced, tmp_path / "a", model=T._shifted_model(0.02))
    assert job["status"] == "succeeded" and job["result"]["imported"]["verdict"] == "warn"
    assert any("differ by up to 20.0 meV" in x for x in job["result"]["warnings"])
    _, job = _import(client, advanced, tmp_path / "b", model=T._shifted_model(0.08))
    assert job["status"] == "failed" and "Not imported" in job["error"] and "80.0 meV" in job["error"]
    r = _import(client, advanced, tmp_path / "c", model=T._shifted_model(0.08), override=True)[1]
    assert "only an administrator" in json.dumps(r)
    # an administrator (on the Advanced plan) imports with the override
    aid = client.get("/api/me", headers=admin).json()["id"]
    client.patch(f"/api/admin/users/{aid}", headers=admin, json={"plan": "advanced"})
    _, job = _import(client, admin, tmp_path / "d", model=T._shifted_model(0.08), override=True)
    assert job["status"] == "succeeded", job.get("error")
    assert job["result"]["imported"]["override"] and job["result"]["imported"]["override_by"]


def test_route_w90_results_carry_the_import():
    from prayoga_server.products.properties import note_imported
    imp = {"sources": [{"name": "fe_wannier_export.zip", "sha256": "a" * 64}], "date": "2026-11-21T10:00:00+00:00",
           "warnings": ["model vs .chk / .eig: the bands differ by up to 3.0 meV"], "override": False}
    r = note_imported({"engine_info": {"route": "w90"}, "warnings": [], "notes": []}, imp)
    assert r["warnings"] == ["imported Wannier run: model vs .chk / .eig: the bands differ by up to 3.0 meV"]
    assert "route w90 from an imported Wannier run (fe_wannier_export.zip; sha256 aaaaaaaaaaaa…" in r["notes"][0]
    tb = note_imported({"engine_info": {"route": "tb"}, "warnings": [], "notes": []}, imp)
    assert tb["warnings"] == [] and "imported_run" not in tb


def test_export_for_another_server_round_trip(client, advanced, login, tmp_path):
    """A run's one-file export (streamed through a short-lived link, no login header) imports back on its own."""
    import io
    import uuid
    import zipfile
    from prayoga_server import db as D
    from prayoga_server.models import Job, User
    h = advanced
    pid = client.post("/api/projects", headers=h, json={"product": "wannier", "name": "si"}).json()["id"]
    run = _up(client, h, pid, T.run_zip(tmp_path / f"{T.SEED}_wannier_run.zip"), purpose=None)
    p90 = _up(client, h, pid, T.postw90_zip(tmp_path / f"{T.SEED}_postw90_files.zip"), purpose=None)
    with D.session_factory()() as s:
        u = s.query(User).filter(User.email == "alice@example.org").one()
        j = Job(id=uuid.uuid4().hex, owner_id=u.id, project_id=pid, kind="wannier.qe", product="wannier",
                status="succeeded", params={"recipe": {"seed": T.SEED}, "_dft": {"recipe": {"name": "Si"}}},
                result={"seed": T.SEED, "files": {"wannier_run.zip": run}, "postw90": {"file": p90}})
        s.add(j)
        s.commit()
        jid = j.id
    link = client.post(f"/api/wannier/runs/{jid}/export-link", headers=h).json()
    assert link["filename"] == f"{T.SEED}_wannier_export.zip"
    r = client.get(link["url"])                                     # no Authorization header: the token is the key
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert {"export.json", "qe_recipe.json", f"{T.SEED}_postw90_files.zip", "wannier_summary.json"} <= set(z.namelist())
    assert json.loads(z.read("export.json"))["job"] == jid and json.loads(z.read("qe_recipe.json")) == {"name": "Si"}
    assert client.get(link["url"][:-3] + "abc").status_code == 403
    assert client.post(f"/api/wannier/runs/{jid}/export-link", headers=login("bob@example.org")).status_code in (403, 404)
    exp = tmp_path / "export.zip"
    exp.write_bytes(r.content)
    ipid = client.post("/api/wannier/import/project", headers=h).json()["id"]
    fid = _up(client, h, ipid, str(exp))
    job = submit(client, h, ipid, "wannier.import", {"files": [fid]}).json()
    assert job["status"] == "succeeded", job.get("error")
    assert job["result"]["qe_recipe"] == {"name": "Si"} and job["result"]["imported"]["sources"][0]["name"] == "export.zip"


def test_server_folder_import_for_administrators(client, advanced, admin, env, tmp_path):
    """A local install's import folder: administrators list it and import from it without uploading; others cannot,
    and no name leaves the folder."""
    folder = tmp_path / "import"
    folder.mkdir()
    exp = IM_export(tmp_path, folder / f"{T.SEED}_wannier_export.zip")
    (folder / "notes.txt").write_text("x")
    env(PRAYOGA_IMPORT_DIR=str(folder))
    aid = client.get("/api/me", headers=admin).json()["id"]
    client.patch(f"/api/admin/users/{aid}", headers=admin, json={"plan": "advanced"})
    listed = client.get("/api/wannier/import/server-files", headers=admin).json()
    assert listed["enabled"] and [f["name"] for f in listed["files"]] == [os.path.basename(exp)]
    assert client.get("/api/wannier/import/server-files", headers=advanced).json() == {"enabled": False, "files": []}
    pid = client.post("/api/wannier/import/project", headers=admin).json()["id"]
    job = submit(client, admin, pid, "wannier.import", {"server_files": [os.path.basename(exp)]}).json()
    assert job["status"] == "succeeded", job.get("error")
    assert job["result"]["imported"]["from"] == "server folder"
    assert job["result"]["imported"]["sources"][0]["name"] == os.path.basename(exp)
    for bad in ("../x.zip", "notes.txt/../../etc/passwd", "missing.zip"):
        r = submit(client, admin, pid, "wannier.import", {"server_files": [bad]})
        assert r.status_code == 422 or r.json().get("status") == "failed", (bad, r.text)
    r = client.post("/api/wannier/import/project", headers=advanced)
    assert r.status_code == 200, (r.status_code, r.text)
    upid = r.json()["id"]
    r = submit(client, advanced, upid, "wannier.import", {"server_files": [os.path.basename(exp)]})
    assert r.status_code == 422 and "only an administrator" in r.text


def IM_export(tmp_path, dest):
    from prayoga_wannier import importer as IM
    run = T.run_zip(tmp_path / f"{T.SEED}_wannier_run.zip")
    p90 = T.postw90_zip(tmp_path / f"{T.SEED}_postw90_files.zip")
    return IM.export_zip(str(dest), run_zip=run, postw90_zip=p90, info={"seed": T.SEED})



def test_server_folder_source_deleted_after_import(client, advanced, admin, env, tmp_path):
    """An import from the server's folder stores its own copies: the source deleted afterwards, the run still works
    (its postw90 zip downloads whole, Properties still reaches it for route w90), and no stored file shares the
    source's inode (the work folder's hard link, if any, is gone with the job)."""
    import zipfile
    from prayoga_server import storage as ST
    folder = tmp_path / "import"
    folder.mkdir()
    exp = IM_export(tmp_path, folder / f"{T.SEED}_wannier_export.zip")
    env(PRAYOGA_IMPORT_DIR=str(folder))
    aid = client.get("/api/me", headers=admin).json()["id"]
    client.patch(f"/api/admin/users/{aid}", headers=admin, json={"plan": "advanced"})
    pid = client.post("/api/wannier/import/project", headers=admin).json()["id"]
    job = submit(client, admin, pid, "wannier.import", {"server_files": [os.path.basename(exp)]}).json()
    assert job["status"] == "succeeded", job.get("error")
    p90 = job["result"]["postw90"]["file"]
    from prayoga_server import db as D
    from prayoga_server.models import StoredFile
    with D.session_factory()() as s:
        keys = [f.key for f in s.query(StoredFile).filter(StoredFile.job_id == job["id"]).all()]
    src_ino = os.stat(exp).st_ino
    st = ST.get_storage()
    assert keys and all(os.stat(st.path(k)).st_ino != src_ino for k in keys)
    inner = zipfile.ZipFile(exp).read(f"{T.SEED}_postw90_files.zip")
    os.remove(exp)                                                      # the administrator tidies the folder
    got = client.get(f"/api/files/{p90}/download", headers=admin).content
    assert got == inner and zipfile.ZipFile(__import__("io").BytesIO(got)).testzip() is None
    pp = client.post("/api/projects", headers=admin, json={"product": "properties", "name": "Si"}).json()["id"]
    mj = submit(client, admin, pp, "properties.model", {"model_file": job["result"]["model_file"], "copy": True,
                                                        "wannier_run": job["id"]}).json()
    assert mj["status"] == "succeeded", mj.get("error")
    from prayoga_server.models import User
    from prayoga_server.products.properties import prepare_calculations
    with D.session_factory()() as s:
        u = s.query(User).filter(User.email == "admin@example.org").one()
        p = prepare_calculations(s, u, None, {"model_file": mj["result"]["model_file"], "calculations": [
            {"calculator": "geometric.ahc", "engine": "wannierberri", "inputs": {}}]})
    assert p["_w90"]["file"] == p90 and "unusable" not in p["_w90"]


def test_imported_model_above_the_upload_limit_is_read(client, advanced, tmp_path, monkeypatch):
    """A model made or imported on the server is its own: the upload limit does not apply to it (the EuMn2Bi2 O2 V4
    import: a 393 MB model, refused as "too large for a model file" by every check). Here the limit is 0 MB, so every
    file is above it: the imported run's model is read by the calculation form's check, the recipe check (source
    wannier_run) and NEGF's device view; the same bytes uploaded are refused, naming the setting; a read that would not
    fit in memory is refused with the numbers; a model is read once."""
    from prayoga_server import config, db as D, model_files
    from prayoga_server.models import StoredFile
    from prayoga_server.storage import get_storage
    h = advanced
    _, job = _import(client, h, tmp_path / "imp")
    assert job["status"] == "succeeded", job.get("error")
    fid = job["result"]["model_file"]
    monkeypatch.setenv("PRAYOGA_MODEL_UPLOAD_MAX_MB", "0")
    config.get_settings.cache_clear()
    model_files.clear()
    with D.session_factory()() as s:
        f = s.get(StoredFile, fid)
        assert f.kind == "result" and f.size > 0                     # above the limit
        data = get_storage().open(f.key).read()
    pp = client.post("/api/projects", headers=h, json={"product": "properties", "name": "big"}).json()["id"]
    bands = [{"calculator": "electronic.bands", "inputs": {}}]
    r = client.post("/api/properties/check", headers=h, json={"model_file": fid, "project_id": pp, "calculations": bands})
    assert r.status_code == 200, r.text
    assert r.json()["model"]["orbitals_per_cell"] == 8 and not r.json()["calculations"][0].get("refused")
    rc = client.post("/api/properties/recipe/check", headers=h, json={
        "project_id": pp, "recipe": {"format": "prayoga-properties-recipe", "version": 1,
                                     "source": {"wannier_run": job["id"]}, "calculations": bands}})
    assert rc.status_code == 200 and rc.json()["ok"], rc.text
    dev = client.post("/api/negf/device", headers=h, json={"model_file": fid, "spec": {}, "project_id": pp})
    assert dev.status_code == 200, dev.text
    # read once: the cache answers the next check without the storage
    read = model_files._read_stored

    def no_read(f, what):
        raise AssertionError("read again")
    monkeypatch.setattr(model_files, "_read_stored", no_read)
    assert client.post("/api/properties/check", headers=h,
                       json={"model_file": fid, "project_id": pp, "calculations": bands}).status_code == 200
    monkeypatch.setattr(model_files, "_read_stored", read)
    # the same model uploaded: the upload limit applies, and says which setting it is
    up = upload(client, h, pp, name="si_model.json", data=data).json()["id"]
    bad = client.post("/api/properties/check", headers=h, json={"model_file": up, "project_id": pp, "calculations": bands})
    assert bad.status_code == 422 and "PRAYOGA_MODEL_UPLOAD_MAX_MB" in bad.text and "uploaded" in bad.text
    # memory: a read that would not fit is refused with the numbers (not attempted); the free memory is patched, so
    # this is the same on every platform
    model_files.clear()
    need = model_files.read_need_mb(len(data))
    monkeypatch.setattr(model_files, "free_mb", lambda: need)          # half of it is the budget: too little
    mem = client.post("/api/properties/check", headers=h, json={"model_file": fid, "project_id": pp, "calculations": bands})
    assert mem.status_code == 422 and "needs about" in mem.text and "free now" in mem.text
    assert "PRAYOGA_MODEL_LOAD_MAX_MB" in mem.text
    monkeypatch.setattr(model_files, "free_mb", lambda: 4 * need)      # enough
    assert client.post("/api/properties/check", headers=h,
                       json={"model_file": fid, "project_id": pp, "calculations": bands}).status_code == 200
    # free memory not found: a fixed budget, and the message says so (not skipped)
    model_files.clear()
    monkeypatch.setattr(model_files, "free_mb", lambda: None)
    monkeypatch.setattr(model_files, "UNKNOWN_FREE_MB", need / 2)
    unk = client.post("/api/properties/check", headers=h, json={"model_file": fid, "project_id": pp, "calculations": bands})
    assert unk.status_code == 422 and "could not be found" in unk.text and "PRAYOGA_MODEL_LOAD_MAX_MB" in unk.text
    # the setting wins over the free memory
    monkeypatch.setenv("PRAYOGA_MODEL_LOAD_MAX_MB", "1")
    monkeypatch.setattr(model_files, "READ_FACTOR", 1e7)
    config.get_settings.cache_clear()
    lim = client.post("/api/properties/check", headers=h, json={"model_file": fid, "project_id": pp, "calculations": bands})
    assert lim.status_code == 422 and "the limit is 1 MB" in lim.text
    model_files.clear()


def test_free_memory_is_found_on_this_platform():
    """Linux (cgroup / MemAvailable), Windows (GlobalMemoryStatusEx) and macOS (vm_stat) give a number."""
    from prayoga_server import model_files
    free = model_files.free_mb()
    assert free is not None and 0 < free < float("inf")


def test_vm_stat_output_is_read():
    from prayoga_server import model_files
    text = ("Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
            "Pages free:                               10000.\n"
            "Pages active:                            500000.\n"
            "Pages inactive:                           20000.\n"
            "Pages speculative:                         3000.\n"
            "Pages throttled:                              0.\n"
            "Pages wired down:                        100000.\n")
    assert model_files.parse_vm_stat(text) == (10000 + 20000 + 3000) * 16384
    with pytest.raises(ValueError):
        model_files.parse_vm_stat("nothing here")
