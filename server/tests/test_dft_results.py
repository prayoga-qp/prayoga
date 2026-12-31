# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The DFT module's results and runs (G-4), with the stand-in pw.x / projwfc.x of test_dft_web: a run with a density of
states (its file, GET /dft/runs/{job}/dos, in the zip), the provenance record of every run, a project's run history,
comparing two or three runs (bands with E - E_F, the settings that differ), and the monthly Quantum ESPRESSO hours
(dft.qe_hours_month: Advanced 20 h, Base 0, an admin can change it per user; wall time in the current UTC month)."""
import copy
import datetime
import io
import json
import zipfile

from test_dft_web import advanced, posix_programs, project, qe, submit  # noqa: F401,F811  (fixtures)


def _recipe(client, h, **change):
    r = client.get("/api/dft/templates/hbn", headers=h).json()["recipe"]
    r = copy.deepcopy(r)
    r.update(change)
    return r


def _run(client, h, pid, recipe, seed="hbn"):
    job = submit(client, h, pid, {"recipe": recipe, "seed": seed}).json()
    assert job.get("status") == "succeeded", (job.get("detail"), job.get("error"), job.get("log", "")[-1500:])
    return job


@posix_programs
def test_dos_provenance_history_and_compare(qe, client, advanced):
    h = advanced
    pid = project(client, h)
    plain = _run(client, h, pid, _recipe(client, h), seed="plain")
    with_dos = _recipe(client, h, dos={"kmesh": [12, 12, 1]})
    with_dos["cutoffs"] = {"ecutwfc": 70, "ecutrho": 560}
    dos_job = _run(client, h, pid, with_dos, seed="dos")

    # the density of states: a file, the route, the summary, the zip
    r = dos_job["result"]
    assert set(r["qe"]["steps"]) == {"scf", "bands", "projwfc", "dos", "dos_projwfc"}
    assert r["qe"]["dos"]["points"] == 601 and r["qe"]["dos"]["kmesh"] == [12, 12, 1]
    dos = client.get(f"/api/dft/runs/{dos_job['id']}/dos", headers=h)
    assert dos.status_code == 200, dos.text
    d = dos.json()
    assert len(d["energies"]) == 601 and [p["element"] + p["l"] for p in d["projected"]] == ["Bs", "Bp", "Ns", "Np"]
    assert d["fermi_eV"] == r["qe"]["fermi_energy_eV"]
    assert client.get(f"/api/dft/runs/{plain['id']}/dos", headers=h).status_code == 404
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{r['qe_files']['qe_run.zip']}/download", headers=h).content))
    assert {"qe_dos.json", "dos_nscf.in", "dos_projwfc.in", "provenance.json"} <= set(z.namelist())

    # provenance: the recipe, the files with md5, the program, the user
    prov = json.loads(client.get(f"/api/files/{r['qe_files']['provenance.json']}/download", headers=h).content)
    assert prov["format"] == "prayoga-qe-provenance"
    assert prov["program"]["version"] == "7.5" and prov["program"]["steps"][-1] == "dos_projwfc"
    assert [p["file"] for p in prov["pseudopotentials"]] == [with_dos["species"]["B"]["pseudo"], with_dos["species"]["N"]["pseudo"]]
    assert all(len(p["md5"]) == 32 for p in prov["pseudopotentials"])
    assert prov["user"]["name"] and "email" not in prov["user"] and prov["job"]["id"] == dos_job["id"]   # names only
    assert prov["recipe"]["cutoffs"]["ecutwfc"] == 70 and prov["result"]["gap_eV"] == r["qe"]["gap_eV"]
    assert prov["files"]["qe_dos.json"] == r["qe_files"]["qe_dos.json"]

    # the project's runs, newest first
    runs = client.get(f"/api/dft/projects/{pid}/runs", headers=h).json()
    assert [x["job_id"] for x in runs] == [dos_job["id"], plain["id"]]
    assert runs[0]["has_dos"] and not runs[1]["has_dos"] and runs[0]["provenance_file"]
    assert runs[0]["settings"]["cutoffs"] == "70 / 560 Ry" and runs[0]["settings"]["dos"] == "12 x 12 x 1"
    assert runs[0]["wall_seconds"] is not None and runs[0]["status"] == "succeeded"
    other = project(client, h, "other")
    assert client.get(f"/api/dft/projects/{other}/runs", headers=h).json() == []

    # compare: bands relative to E_F, one axis, the settings that differ
    c = client.post("/api/dft/compare", headers=h, json={"job_ids": [plain["id"], dos_job["id"]], "emin": -4, "emax": 4})
    assert c.status_code == 200, c.text
    c = c.json()
    assert c["same_path"] and [x["job_id"] for x in c["runs"]] == [plain["id"], dos_job["id"]]
    a = c["runs"][0]
    assert len(a["x"]) == 129 and a["ticks"][0][1] == "Γ" and 0 < len(a["bands"]) < 12
    assert all(len(b) == 129 for b in a["bands"])
    diff = {row["key"] for row in c["rows"] if row["differs"]}
    assert {"cutoffs", "dos"} <= diff and "spin" not in diff
    bad = client.post("/api/dft/compare", headers=h, json={"job_ids": [plain["id"]]})
    assert bad.status_code == 422
    assert client.post("/api/dft/compare", headers=h, json={"job_ids": [plain["id"], "nope"]}).status_code == 404


@posix_programs
def test_other_users_cannot_see_runs(qe, client, advanced, login):
    pid = project(client, advanced)
    job = _run(client, advanced, pid, _recipe(client, advanced, dos=True))
    bob = login("bob@example.org")
    assert client.get(f"/api/dft/runs/{job['id']}/dos", headers=bob).status_code == 404
    assert client.get(f"/api/dft/projects/{pid}/runs", headers=bob).status_code == 404
    assert client.post("/api/dft/compare", headers=bob, json={"job_ids": [job["id"], job["id"] + "x"]}).status_code == 404


def _set_times(job_id, start, end):
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job
    with session_factory()() as s:
        j = s.get(Job, job_id)
        j.started_at, j.finished_at = start, end
        s.commit()


@posix_programs
def test_monthly_hours(qe, client, advanced, admin, monkeypatch):
    from prayoga_server import models
    from prayoga_server.db import utcnow
    from prayoga_server.quotas import month_start
    h = advanced
    st = client.get("/api/dft", headers=h).json()
    assert st["budget"]["hours"] == 20 and st["budget"]["used"] < 0.01
    assert st["limits"]["dft.qe_hours_month"]["value"] == 20
    pid = project(client, h)
    first = _run(client, h, pid, _recipe(client, h))
    ms = month_start(utcnow())
    # the hours count up to "now": early in a month 19.5 h of it have not passed yet - look from day 20 of the month
    later = ms + datetime.timedelta(days=20)
    monkeypatch.setattr(models, "utcnow", lambda: later)
    # 19.5 h this month, plus a run that started last month (only its part in this month counts)
    _set_times(first["id"], ms + datetime.timedelta(minutes=1), ms + datetime.timedelta(hours=19, minutes=31))
    b = client.get("/api/dft", headers=h).json()["budget"]
    assert abs(b["used"] - 19.5) < 0.01 and abs(b["left"] - 0.5) < 0.01
    second = _run(client, h, pid, _recipe(client, h))                    # 30 min left: still allowed
    _set_times(second["id"], ms - datetime.timedelta(hours=5), ms + datetime.timedelta(minutes=30))
    r = submit(client, h, pid, {"template": "hbn", "seed": "x"})
    assert r.status_code == 403, r.text
    body = r.json()
    assert body["limit"] == "dft.qe_hours_month" and "20 h" in body["detail"] and "0 min left" in body["detail"]
    # an admin gives this user more hours
    uid = client.get("/api/me", headers=h).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"overrides": {"dft.qe_hours_month": 25.5}})
    assert client.get("/api/dft", headers=h).json()["budget"]["hours"] == 25.5
    assert submit(client, h, pid, {"template": "hbn", "seed": "x"}).json()["status"] == "succeeded"


def test_base_plan_has_no_hours(qe, client, alice, admin):
    assert client.get("/api/dft", headers=alice).json()["budget"]["hours"] == 0
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"overrides": {
        "dft.qe_run": True, "dft.max_kpoints_scf": 20000, "dft.max_kpoints_bands": 2000, "dft.max_bands": 1000,
        "dft.qe_max_ecutwfc": 120, "dft.qe_max_ecutrho": 1200}})
    r = submit(client, alice, project(client, alice), {"template": "hbn", "seed": "g"})
    assert r.status_code == 403 and r.json()["limit"] == "dft.qe_hours_month", r.text
    assert "no Quantum ESPRESSO hours" in r.json()["detail"]


def test_check_warns_about_time_hours_and_memory(qe, client, advanced, admin, monkeypatch):
    from prayoga_server.api.dft import memory_mb
    from prayoga_server.config import get_settings
    assert memory_mb("6g") == 6144 and memory_mb("6000m") == 6000 and memory_mb("") is None and memory_mb("x") is None
    h = advanced
    codes = lambda: {i["code"] for i in client.post("/api/dft/check", headers=h, json={"template": "hbn"}).json()["issues"]}
    assert not {"time.job_limit", "time.hours_left", "memory.worker"} & codes()
    uid = client.get("/api/me", headers=h).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"overrides": {"platform.job_time_limit_s": 30,
                                                                               "dft.qe_hours_month": 0.001}})
    monkeypatch.setattr(get_settings(), "qe_memory", "50m")
    assert {"time.job_limit", "time.hours_left", "memory.worker"} <= codes()


def test_check_warns_the_292_atom_twisted_bilayer_about_memory(monkeypatch):
    """Roadmap item 7: the 11.64 deg twisted bilayer (292 atoms, PAW, 24 processes) was killed three times by the
    memory limit; the check now warns before it starts - on all processes together, with what to change."""
    import os
    import sys
    import yaml
    import prayoga_dft.qe as Q
    from prayoga_server import config
    from prayoga_server.api.dft import _resource_warnings
    from prayoga_server.config import get_settings
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tests")
    sys.path.insert(0, root)
    import test_qe_memory as T
    est = Q.estimate_size(T._tbg_recipe(), T._pseudos())
    monkeypatch.setattr(config, "qe_processes", lambda s, cpus=None: (24, ""))
    monkeypatch.setattr(get_settings(), "qe_memory", "36g")
    w = [i for i in _resource_warnings(None, None, {}, est) if i.code == "memory.worker"]
    assert len(w) == 1, w
    msg = w[0].message
    for part in ("on 24 MPI processes", "Davidson", "augmentation charges", "36 GB (QE_MEMORY)", "tqr", "ppcg",
                 "fewer MPI processes"):
        assert part in msg, (part, msg)
    monkeypatch.setattr(get_settings(), "qe_memory", "120g")
    assert not [i for i in _resource_warnings(None, None, {}, est) if i.code == "memory.worker"]
