# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Phonons by DFPT on the server (P3 part 3, claude/dft-phonons-plan.md), with stand-in pw.x / ph.x / q2r.x / matdyn.x
(tests/fake_qe.py): the Advanced plan only (D7), Check with the time and the parts of whole q-points (D2), a run that
keeps qe_phonons.json and the dynamical matrices, a run in parts - one job after another, the last gathering the
earlier parts' matrices - and the refusals (an SCF's density as it is, a relaxation with parts, a part that is not
one)."""
import copy
import json
import os
import sys

import pytest

from conftest import ROOT

TESTS = os.path.join(ROOT, "tests")
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)
HBN = os.path.join(ROOT, "examples", "skfitter", "hbn-valley")
pytestmark = [pytest.mark.skipif(not os.path.isfile(os.path.join(HBN, "qe_bands.xml")), reason="no hBN example data"),
              pytest.mark.skipif(os.name != "posix", reason="stand-in programs need a POSIX shell")]


@pytest.fixture
def qe(env, tmp_path, monkeypatch):
    from _qe_fixtures import make_library
    pseudo = make_library(str(tmp_path / "pseudo"))
    bindir = tmp_path / "qe-bin"
    bindir.mkdir()
    fake = os.path.join(TESTS, "fake_qe.py")
    for prog, arg in (("pw.x", "pw"), ("projwfc.x", "projwfc"), ("pp.x", "pp"), ("bands.x", "bandsx"), ("ph.x", "ph"),
                      ("q2r.x", "q2r"), ("matdyn.x", "matdyn")):
        p = bindir / prog
        p.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{fake}" {arg} "$@"\n')
        p.chmod(0o755)
    for k, v in (("FAKE_QE_DATA", HBN), ("FAKE_QE_DELAY", "0.001"), ("FAKE_QE", ""), ("FAKE_QE_NQ", "2")):
        monkeypatch.setenv(k, v)
    env(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([pseudo]), PRAYOGA_QE_BIN_DIR=str(bindir),
        PRAYOGA_QE_NPROCS="1")
    return pseudo


@pytest.fixture
def advanced(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    return alice


def recipe(client, h, **ph):
    r = copy.deepcopy(client.get("/api/dft/templates/hbn", headers=h).json()["recipe"])
    r["electrons"]["conv_thr"] = 1e-12
    r["phonons"] = {"qmesh": [2, 2, 1], **ph}
    return r


def project(client, h):
    return client.post("/api/projects", headers=h, json={"product": "dft", "name": "hBN phonons"}).json()["id"]


def submit(client, h, pid, params):
    return client.post("/api/jobs", headers=h, json={"kind": "dft.qe", "project_id": pid, "params": params})


@pytest.fixture
def two_parts(monkeypatch):
    """Each q-point a part of its own (as when one q-point fills most of a job)."""
    import prayoga_dft.qe_phonons as PH
    monkeypatch.setattr(PH, "parts", lambda nq, per_q, budget: [(i, i) for i in range(1, nq + 1)])


def test_check_shows_the_parts_and_the_plan(qe, client, alice, admin):
    base = client.post("/api/dft/check", headers=alice, json={"recipe": recipe(client, alice)}).json()
    assert not base["ok"] and any(i["code"] == "limit.phonons" for i in base["issues"])          # D7: Advanced only
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    ok = client.post("/api/dft/check", headers=alice, json={"recipe": recipe(client, alice)}).json()
    assert ok["ok"], [i for i in ok["issues"] if i["level"] == "error"]
    ph = ok["phonons"]
    assert ph["qmesh"] == [2, 2, 1] and ph["q_irreducible"] == 2 and ph["parts"] == [[1, 2]] and ph["seconds"] > 0
    note = next(i for i in ok["issues"] if i["code"] == "phonons.parts")
    assert "2 q-point(s)" in note["message"] and "in this run, after the SCF" in note["message"]
    assert note["message"].startswith("q-mesh 2 x 2 x 1: 2 q-point(s) after symmetry")       # one line: the q-mesh merged in
    assert not any(i["code"] == "phonons.qmesh" for i in ok["issues"])
    assert "of ph.x on 1 process (main queue; rough)" in note["message"]
    assert "ph.in" not in (ok["inputs"] or {})                   # the pw.x inputs as before


def test_check_refuses_a_q_point_too_long_and_relax_with_parts(qe, client, advanced, monkeypatch, two_parts):
    h = advanced
    ok = client.post("/api/dft/check", headers=h, json={"recipe": recipe(client, h)}).json()
    assert ok["phonons"]["parts"] == [[1, 1], [2, 2]]
    assert "in 2 jobs one after another (q-points 1, 2)" in next(
        i for i in ok["issues"] if i["code"] == "phonons.parts")["message"]
    r = recipe(client, h)
    r["relax"] = {"forc_conv_thr": 1e-5}
    bad = client.post("/api/dft/check", headers=h, json={"recipe": r}).json()
    assert not bad["ok"] and any(i["code"] == "phonons.relax_parts" for i in bad["issues"])
    import prayoga_dft.qe_phonons as PH
    monkeypatch.setattr(PH, "parts", lambda nq, per_q, budget: None)
    bad = client.post("/api/dft/check", headers=h, json={"recipe": recipe(client, h)}).json()
    assert not bad["ok"] and any(i["code"] == "phonons.time" for i in bad["issues"])
    r = submit(client, h, project(client, h), {"recipe": recipe(client, h), "seed": "hbn"})
    assert r.status_code == 422 and "does not fit in one job" in r.json()["detail"]


def test_a_run_keeps_its_phonons(qe, client, advanced):
    h = advanced
    pid = project(client, h)
    job = submit(client, h, pid, {"recipe": recipe(client, h, dos={"mesh": [8, 8, 1], "deltaE": 50}),
                                  "seed": "hbn"}).json()
    assert job["status"] == "succeeded", (job.get("error"), job.get("log", "")[-2000:])
    r = job["result"]
    assert {"qe_phonons.json", "qe_ph_dyn.zip", "qe_bands.xml"} <= set(r["qe_files"]) and "phonon_part" not in r
    assert r["qe"]["phonons"]["q_done"] == [1, 2] and r["qe"]["phonons"]["epsilon_inf"] > 1
    ph = client.get(f"/api/dft/runs/{job['id']}/phonons", headers=h).json()
    assert ph["format"] == "prayoga-qe-phonons" and len(ph["dispersion"]["branches"]) == 6 and ph["dos"]["total"]
    assert ph["gamma"]["born"] and ph["imaginary"] is None
    runs = client.get(f"/api/dft/projects/{pid}/runs", headers=h).json()
    assert runs[0]["has_phonons"] and runs[0]["phonon_part"] is None
    files = {f["name"] for f in client.get(f"/api/projects/{pid}", headers=h).json()["files"]}
    assert {"hbn_qe_phonons.json", "hbn_qe_ph_dyn.zip"} <= files
    import io
    import zipfile
    figs = client.get(f"/api/files/{r['figures_file']}/download", headers=h)
    names = zipfile.ZipFile(io.BytesIO(figs.content)).namelist()
    assert {"hbn/hbn_5_phonon_dispersion.png", "hbn/hbn_5_phonon_dispersion.svg", "hbn/hbn_6_phonon_dos.png"} <= set(names), names
    # matdyn.x's own files are kept; the run's zip holds every file the run made (not SKFitter's read)
    assert {"hbn.freq.gp", "hbn.freq", "hbn.phdos"} <= files and {"matdyn.freq.gp", "matdyn.phdos"} <= set(r["qe_files"])
    run_zip = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{r['qe_files']['qe_run.zip']}/download", headers=h).content))
    assert {"hbn_qe_ph_dyn.zip", "hbn_qe_density.zip", "hbn.freq", "hbn.freq.gp", "qe_projwfc_up", "qe_phonons.json",
            "hbn_dft_cache.npz", "hbn.phdos",
            "ph.in", "ph.out", "q2r.out", "matdyn.out"} <= set(run_zip.namelist()), run_zip.namelist()
    assert all(v >= 0 or v < -1e-9 for v in ph["gamma"]["frequencies_cm1"]) and "-0.0" not in json.dumps(ph["gamma"])


def test_the_project_zip_says_which_run_made_each_file(qe, client, advanced):
    """Two runs with the same seed: the older files get an id prefix, and index.csv names the run of each file."""
    import csv
    import io
    import zipfile
    h = advanced
    pid = project(client, h)
    a = submit(client, h, pid, {"template": "hbn", "seed": "hbn"}).json()
    b = submit(client, h, pid, {"template": "hbn", "seed": "hbn"}).json()
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/projects/{pid}/archive", headers=h).content))
    rows = list(csv.DictReader(io.StringIO(z.read("index.csv").decode())))
    by = {r["path"]: r for r in rows}
    assert set(by) == set(z.namelist()) - {"index.csv"}
    cur = by["results/hbn_qe_bands.xml"]
    assert (cur["run"], cur["newest_of_its_name"], cur["run_status"], cur["run_kind"]) == (b["id"], "yes", "succeeded", "dft.qe")
    old = [r for r in rows if r["file"] == "hbn_qe_bands.xml" and r["newest_of_its_name"] == "no"]
    assert len(old) == 1 and old[0]["run"] == a["id"] and old[0]["path"].startswith("results/") and old[0]["run_created"]


def test_a_run_in_parts_is_a_chain_of_jobs(qe, client, advanced, two_parts):
    h = advanced
    pid = project(client, h)
    first = submit(client, h, pid, {"recipe": recipe(client, h), "seed": "hbn"}).json()
    assert first["status"] == "succeeded", (first.get("error"), first.get("log", "")[-2000:])
    pp = first["result"]["phonon_part"]
    assert (pp["index"], pp["start_q"], pp["last_q"], pp["final"]) == (1, 1, 1, False)
    assert "qe_bands.xml" not in first["result"]["qe_files"] and "part 1 of 2" in first["log"]
    r = client.get(f"/api/dft/runs/{first['id']}/phonons", headers=h)
    assert r.status_code == 404 and "part 1 of 2" in r.json()["detail"]
    runs = client.get(f"/api/dft/projects/{pid}/runs", headers=h).json()
    assert len(runs) == 2                                                      # the next part was queued (and ran)
    second = client.get(f"/api/jobs/{runs[0]['job_id']}", headers=h).json()
    assert second["status"] == "succeeded", (second.get("error"), second.get("log", "")[-2000:])
    assert second["params"]["phonon_continue"] == first["id"]
    assert second["params"]["phonon_part"]["dyn_file"] == pp["dyn_file"]
    res = second["result"]
    assert res["phonon_part"]["final"] and res["qe"]["phonons"]["q_done"] == [1, 2] and "qe_bands.xml" in res["qe_files"]
    ph = client.get(f"/api/dft/runs/{second['id']}/phonons", headers=h).json()
    assert ph["gamma"]["epsilon"]                                  # Gamma was the first part's q-point
    assert runs[0]["phonon_part"]["final"] and runs[1]["phonon_part"] == {"index": 1, "start_q": 1, "last_q": 1,
                                                                          "final": False, "parts": 2}
    # a part cannot be continued twice into another chain by hand: the last part is not a part to continue
    bad = submit(client, h, pid, {"phonon_continue": second["id"]})
    assert bad.status_code == 422 and "not a finished part" in bad.json()["detail"]


def test_a_chain_that_cannot_go_on_says_why(qe, client, advanced, admin, two_parts, monkeypatch):
    from prayoga_server.products import JOB_KINDS
    h = advanced
    calls = []
    real = JOB_KINDS["dft.qe"].admit

    def admit(db, user, limits):
        calls.append(1)
        if len(calls) > 1:
            raise ValueError("The Quantum ESPRESSO queue is full (9 jobs waiting). Please try again later.")
        return real(db, user, limits)
    import dataclasses
    monkeypatch.setitem(JOB_KINDS, "dft.qe", dataclasses.replace(JOB_KINDS["dft.qe"], admit=admit))
    pid = project(client, h)
    first = submit(client, h, pid, {"recipe": recipe(client, h), "seed": "hbn"}).json()
    got = client.get(f"/api/jobs/{first['id']}", headers=h).json()
    assert got["result"]["phonons_stopped"].startswith("Part 2 of 2 of the phonons was not queued: The Quantum")
    assert len(client.get(f"/api/dft/projects/{pid}/runs", headers=h).json()) == 1


def test_refusals(qe, client, advanced):
    h = advanced
    pid = project(client, h)
    plain = submit(client, h, pid, {"template": "hbn", "seed": "hbn"}).json()
    assert plain["status"] == "succeeded"
    r = submit(client, h, pid, {"recipe": recipe(client, h), "seed": "hbn", "from_run": plain["id"]})
    assert r.status_code == 422 and "wavefunctions" in r.json()["detail"]
    r = submit(client, h, pid, {"phonon_continue": plain["id"]})
    assert r.status_code == 422 and "not a finished part" in r.json()["detail"]
    r = submit(client, h, pid, {"phonon_continue": "nope"})
    assert r.status_code == 422 and "No phonon run" in r.json()["detail"]
    r = submit(client, h, pid, {"template": "hbn", "seed": "x", "phonon_part": {"index": 2}})    # stripped, no phonons
    assert r.status_code == 201


def test_check_uses_the_processes_the_worker_gets(qe, env, client, advanced):
    """QE_NPROCS 24 with the worker's share QE_CPUS 4: Check and the status say 4 (the run's mpirun -np), not 24."""
    env(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([qe]), PRAYOGA_QE_NPROCS="24", PRAYOGA_QE_CPUS="4",
        PRAYOGA_QE_SPARE_CPUS="0")
    from prayoga_server.config import get_settings, qe_processes
    assert qe_processes(get_settings(), (64, None)) == (4, "4 processes instead of QE_NPROCS=24: the QE worker's share of 4 CPUs (QE_CPUS)")
    assert qe_processes(get_settings(), (64, 2.0))[0] == 2                         # the worker's own cgroup, if smaller
    assert client.get("/api/dft", headers=advanced).json()["nprocs"] == 4 or os.cpu_count() < 4
    ok = client.post("/api/dft/check", headers=advanced, json={"recipe": recipe(client, advanced)}).json()
    assert ok["phonons"]["nprocs"] == min(4, os.cpu_count() or 4)


def test_the_check_names_the_lane_the_dispatcher_picks(qe, env, client, advanced, two_parts):
    """The stack (21 Dec): worker-qe QE_NPROCS / QE_CPUS 24, the small lane QE_SMALL_NPROCS 4 for runs of at most
    QE_SMALL_MINUTES 90. Si goes to the small lane with -np 4: the Check says so, with that lane's processes and time,
    and every part of a phonon run in parts goes to the same lane."""
    env(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([qe]), PRAYOGA_QE_NPROCS="24", PRAYOGA_QE_CPUS="24",
        PRAYOGA_QE_SPARE_CPUS="0", PRAYOGA_QE_SMALL_NPROCS="4", PRAYOGA_QE_SMALL_MINUTES="90")
    h = advanced
    from prayoga_server.products import dft as KQ
    ok = client.post("/api/dft/check", headers=h, json={"recipe": recipe(client, h)}).json()
    lane = ok["lane"]
    assert (lane["queue"], lane["label"], lane["nprocs"], lane["parts"]) == ("qe-small", "small queue", 4, 2)
    assert ok["phonons"]["nprocs"] == 4 and ok["phonons"]["lane"] == "small queue"
    assert "on 4 processes (small queue, every part; rough)" in next(i for i in ok["issues"] if i["code"] == "phonons.parts")["message"]
    lib = KQ.get_library()
    small = KQ.qe_lane(recipe(client, h), lib, {"platform.job_time_limit_s": 900})
    assert lane["seconds"] == small["seconds"] > 0
    pid = project(client, h)
    first = submit(client, h, pid, {"recipe": recipe(client, h), "seed": "hbn"}).json()
    runs = client.get(f"/api/dft/projects/{pid}/runs", headers=h).json()
    queues = {client.get(f"/api/jobs/{r['job_id']}", headers=h).json()["queue"] for r in runs}
    assert first["queue"] == "qe-small" and queues == {"qe-small"} and len(runs) == 2
    # a run longer than the small lane takes: the main queue, its 24 processes (within the CPUs here), for every part
    env(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([qe]), PRAYOGA_QE_SMALL_MINUTES="0.001")
    big = client.post("/api/dft/check", headers=h, json={"recipe": recipe(client, h)}).json()["lane"]
    from prayoga_server.config import get_settings, qe_processes
    assert (big["queue"], big["label"], big["nprocs"]) == ("qe", "main queue", qe_processes(get_settings())[0])
    pid2 = project(client, h)
    submit(client, h, pid2, {"recipe": recipe(client, h), "seed": "hbn"})
    runs = client.get(f"/api/dft/projects/{pid2}/runs", headers=h).json()
    assert {client.get(f"/api/jobs/{r['job_id']}", headers=h).json()["queue"] for r in runs} == {"qe"}


def test_check_times_for_the_stack_si_recipes(env, tmp_path, client, advanced):
    """dft-si's recipe with phonons, as the stack ran it (21 Dec 2026; 4 processes): ph.x 37.6 s at q 2x2x2 and 296.6 s
    at 4x4x4 - the Check says about 40 s and about 5 min, in the note and in the plan alike."""
    import copy as _copy
    from _qe_fixtures import upf_text
    lib = tmp_path / "si-pseudo"
    lib.mkdir()
    (lib / "Si.pbe-n-rrkjus_psl.1.0.0.UPF").write_text(upf_text("Si", "US", "scalar", 4.0, 30.0, 240.0,
                                                                [("3S", 0), ("3P", 1)]))
    env(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([str(lib)]), PRAYOGA_QE_NPROCS="4",
        PRAYOGA_QE_CPUS="0", PRAYOGA_QE_SMALL_NPROCS="4", PRAYOGA_QE_SMALL_MINUTES="90")
    a = 2.7155
    rec = {"format": "prayoga-qe-recipe", "version": 1, "name": "Si",
           "structure": {"lattice": {"ibrav": 0, "vectors": [[0, a, a], [a, 0, a], [a, a, 0]]}, "positions": "crystal",
                         "atoms": [["Si", 0.5, 0.5, 0.5], ["Si", 0.75, 0.75, 0.75]]},
           "species": {"Si": {"pseudo": "Si.pbe-n-rrkjus_psl.1.0.0.UPF"}}, "spin": "none",
           "cutoffs": {"ecutwfc": 30, "ecutrho": 240}, "occupations": {"kind": "smearing", "smearing": "mv", "degauss": 0.01},
           "scf": {"kmesh": [11, 11, 11]}, "electrons": {"conv_thr": 1e-12},
           "bands": {"nbnd": "auto", "path": {"units": "crystal_b", "points": [
               [0.0, 0.0, 0.0, 23, "G"], [0.5, 0.0, 0.5, 12, "X"], [0.5, 0.25, 0.75, 8, "W"], [0.375, 0.375, 0.75, 25, "K"],
               [0.0, 0.0, 0.0, 20, "G"], [0.5, 0.5, 0.5, 14, "L"], [0.625, 0.25, 0.625, 8, "U"],
               [0.5, 0.25, 0.75, 17, "W"], [0.5, 0.5, 0.5, 14, "L"], [0.375, 0.375, 0.75, 1, "K"],
               [0.625, 0.25, 0.625, 8, "U"], [0.5, 0.0, 0.5, 1, "X"]]}},
           "dos": {}}                                   # dft-si's: its path and the electronic DOS
    whole = {(2, 2, 2): 72.5}                           # the whole 2x2x2 run (with both DOS): 72.5 s
    for q, measured, said in (([2, 2, 2], 37.6, "about 40 s of ph.x on 4 processes"),
                              ([4, 4, 4], 296.6, "about 5 min of ph.x on 4 processes")):
        r = _copy.deepcopy(rec)
        r["phonons"] = {"qmesh": q}
        c = client.post("/api/dft/check", headers=advanced, json={"recipe": r}).json()
        assert c["lane"]["nprocs"] == 4 and c["phonons"]["seconds"] == pytest.approx(measured, rel=0.15)
        assert c["phonons"]["time_factor"] == {"factor": 1.0, "moment": None, "source": None, "note": None}  # no moment
        assert said in next(i for i in c["issues"] if i["code"] == "phonons.parts")["message"]
        assert c["phonons"]["seconds_post"] == pytest.approx(3.0 + 6.5)                  # q2r.x, matdyn.x and its DOS
        if tuple(q) in whole:
            assert c["lane"]["seconds"] == pytest.approx(whole[tuple(q)], rel=0.25)


def test_a_magnet_s_moment_from_an_earlier_scf(env, tmp_path, client, advanced):
    """ph.x's time for a magnet (x1.75 from 2 Bohr magnetons per atom): the moment of the project's earlier SCF of the
    same structure (a cell within 2 %) decides, else the factor as an upper bound; the job keeps it (a request's own is
    dropped)."""
    import copy as _copy
    import sys as _sys
    from _qe_fixtures import upf_text
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job, Project, User
    from prayoga_server.products import dft as KQ
    _sys.path.insert(0, os.path.join(ROOT, "tools", "dft_pilot"))
    import run_phonon_examples as RP
    lib = tmp_path / "ni-pseudo"
    lib.mkdir()
    (lib / "ni_pbe_v1.4.uspp.F.UPF").write_text(upf_text("Ni", "US", "scalar", 18.0, 40.0, 320.0,
                                                         [("3S", 0), ("3P", 1), ("4S", 0), ("3D", 2)]))
    env(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([str(lib)]), PRAYOGA_QE_NPROCS="4",
        PRAYOGA_QE_CPUS="0")
    _t, ni = RP.calibration_recipes()["ph_ni"]
    bound = client.post("/api/dft/check", headers=advanced, json={"recipe": ni}).json()
    assert bound["ok"], [i for i in bound["issues"] if i["level"] == "error"]
    assert bound["phonons"]["time_factor"]["source"] == "upper bound"
    note = next(i for i in bound["issues"] if i["code"] == "phonons.parts")["message"]
    assert "x1.75 for a magnet: an upper bound" in note
    pid = client.post("/api/projects", headers=advanced, json={"product": "dft", "name": "Ni"}).json()["id"]
    earlier = _copy.deepcopy(ni)
    earlier["structure"]["lattice"]["vectors"] = [[x * 1.01 for x in v] for v in ni["structure"]["lattice"]["vectors"]]
    earlier.pop("phonons")
    uid = client.get("/api/me", headers=advanced).json()["id"]
    with session_factory()() as s:
        s.add(Job(id="earlierni", owner_id=uid, project_id=pid, product="dft", kind="dft.qe", status="succeeded",
                  params={"recipe": earlier}, result={"qe": {"recipe": "Ni", "total_magnetization": 0.65,
                                                              "absolute_magnetization": 0.75}}))
        s.commit()
    c = client.post("/api/dft/check", headers=advanced, json={"recipe": ni, "project_id": pid}).json()
    tf = c["phonons"]["time_factor"]
    assert tf["source"] == "earlier run" and tf["run"] == "earlierni" and tf["factor"] == 1.0 and tf["moment"] == 0.75
    assert c["phonons"]["seconds"] == pytest.approx(bound["phonons"]["seconds"] / 1.75, rel=0.01)
    assert "for a magnet" not in next(i for i in c["issues"] if i["code"] == "phonons.parts")["message"]
    with session_factory()() as s:
        p = KQ.prepare_qe(s, s.get(User, uid), s.get(Project, pid), {"recipe": ni, "magnetic": {"moment": 0.0}})
        assert p["magnetic"] == {"moment": 0.75, "run": "earlierni", "name": "Ni"}
        other = _copy.deepcopy(ni)                      # 3 % from the earlier run's cell: another structure
        other["structure"]["lattice"]["vectors"] = [[x * 1.04 for x in v] for v in ni["structure"]["lattice"]["vectors"]]
        assert "magnetic" not in KQ.prepare_qe(s, s.get(User, uid), s.get(Project, pid), {"recipe": other})
        assert KQ.check_qe(p, {"dft.enabled": True, "dft.qe_run": True, "dft.phonons": True,
                               "platform.job_time_limit_s": 86400})["magnetic"]["moment"] == 0.75
