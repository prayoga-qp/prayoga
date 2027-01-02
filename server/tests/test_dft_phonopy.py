# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Phonons by finite displacements on the server (P4 part 3, claude/dft-phonons-plan.md), with the stand-in programs
(tests/fake_qe.py: forces of an Einstein solid): the Advanced plan's supercell and displacement limits (D7), Check with
the supercell, the time and the parts of whole supercells (the cell's own run the last item, D2), a run that keeps
qe_phonons.json, phonopy's file and the forces, and a run in parts - one job after another, the last part the cell."""
import copy
import io
import zipfile

import pytest

from test_dft_phonons import advanced, pytestmark, qe, submit  # noqa: F401  (the stand-in QE and the plan)

pytest.importorskip("phonopy")


def recipe(client, h, **ph):
    r = copy.deepcopy(client.get("/api/dft/templates/hbn", headers=h).json()["recipe"])
    r["electrons"]["conv_thr"] = 1e-12
    r["phonons"] = {"method": "finite_displacement", "supercell": [3, 3, 1], **ph}
    return r


def project(client, h):
    return client.post("/api/projects", headers=h, json={"product": "dft", "name": "hBN by displacements"}).json()["id"]


def test_check_shows_the_supercell_and_the_parts(qe, client, alice, admin):  # noqa: F811
    base = client.post("/api/dft/check", headers=alice, json={"recipe": recipe(client, alice)}).json()
    assert not base["ok"] and any(i["code"] == "limit.phonons" for i in base["issues"])          # D7: Advanced only
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    ok = client.post("/api/dft/check", headers=alice, json={"recipe": recipe(client, alice)}).json()
    assert ok["ok"], [i for i in ok["issues"] if i["level"] == "error"]
    ph = ok["phonons"]
    assert ph["method"] == "finite_displacement" and ph["supercell_atoms"] == 18 and ph["displacements"] == 2
    assert ph["items"] == 3 and ph["parts"] == [[1, 3]] and ph["seconds_each"] > 0 and len(ph["seconds_items"]) == 3
    note = next(i for i in ok["issues"] if i["code"] == "phonons.parts")["message"]
    assert note.startswith("supercell 3 x 3 x 1: 18 atoms") and "in this run, then the cell's own run" in note
    assert "of pw.x for the supercells on 1 process and about" in note and "GB (main queue; rough)" in note
    assert not any(i["code"] == "phonons.supercell" for i in ok["issues"])      # merged into the one line
    big = client.post("/api/dft/check", headers=alice, json={"recipe": recipe(client, alice, supercell=[9, 9, 1])}).json()
    assert not big["ok"] and "162 atoms; your plan allows 128" in next(
        i for i in big["issues"] if i["code"] == "limit.phonon_supercell")["message"]


def test_a_run_keeps_its_phonons_phonopy_s_file_and_the_forces(qe, client, advanced):  # noqa: F811
    h = advanced
    pid = project(client, h)
    job = submit(client, h, pid, {"recipe": recipe(client, h), "seed": "hbn"}).json()
    assert job["status"] == "succeeded", (job.get("error"), job.get("log", "")[-2000:])
    r = job["result"]
    assert {"qe_phonons.json", "qe_phonopy.yaml", "qe_fd_forces.zip", "qe_bands.xml"} <= set(r["qe_files"])
    assert r["qe"]["phonons"]["method"] == "finite_displacement" and r["qe"]["phonons"]["done"] == [1, 2]
    ph = client.get(f"/api/dft/runs/{job['id']}/phonons", headers=h).json()
    assert ph["method"] == "finite_displacement" and ph["supercell_atoms"] == 18 and len(ph["dispersion"]["branches"]) == 6
    assert ph["gamma"]["frequencies_cm1"][:3] == pytest.approx([0, 0, 0], abs=0.5) and ph["imaginary"] is None
    assert "supercell 2 of 2" in job["log"]
    files = {f["name"] for f in client.get(f"/api/projects/{pid}", headers=h).json()["files"]}
    assert {"hbn_qe_phonons.json", "hbn_qe_phonopy.yaml", "hbn_qe_fd_forces.zip"} <= files
    run_zip = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{r['qe_files']['qe_run.zip']}/download",
                                                    headers=h).content))
    names = set(run_zip.namelist())
    assert {"hbn_qe_phonopy.yaml", "hbn_qe_fd_forces.zip", "qe_phonons.json", "qe_bands.xml"} <= names, names
    assert b'"finite_displacement"' in run_zip.read("qe_phonons.json")


def test_a_run_in_parts_ends_with_the_cell(qe, client, advanced, monkeypatch):  # noqa: F811
    """Each supercell a part of its own, and the cell's run the last: three jobs; each part carries the forces so far."""
    import prayoga_dft.qe_phonons as PH
    monkeypatch.setattr(PH, "parts", lambda nq, per_q, budget: [(i, i) for i in range(1, nq + 1)])
    h = advanced
    pid = project(client, h)
    first = submit(client, h, pid, {"recipe": recipe(client, h), "seed": "hbn"}).json()
    assert first["status"] == "succeeded", (first.get("error"), first.get("log", "")[-2000:])
    pp = first["result"]["phonon_part"]
    assert (pp["index"], pp["start_q"], pp["last_q"], pp["final"]) == (1, 1, 1, False) and pp["parts"] == [[1, 1], [2, 2], [3, 3]]
    assert list(first["result"]["qe_files"]) == ["qe_fd_forces.zip"]
    runs = client.get(f"/api/dft/projects/{pid}/runs", headers=h).json()
    assert len(runs) == 3
    jobs = [client.get(f"/api/jobs/{x['job_id']}", headers=h).json() for x in runs]
    last = jobs[0]
    assert all(j["status"] == "succeeded" for j in jobs), [(j.get("error"), j.get("log", "")[-1500:]) for j in jobs]
    assert last["params"]["phonon_part"]["start_q"] == 3 and last["result"]["phonon_part"]["final"]
    assert "the last is the cell" in last["log"]
    ph = client.get(f"/api/dft/runs/{last['id']}/phonons", headers=h).json()
    assert ph["displacements"] == 2 and ph["method"] == "finite_displacement"
    with zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{last['result']['qe_files']['qe_fd_forces.zip']}/download",
                                               headers=h).content)) as z:
        assert {"disp_001_scf.out", "disp_002_scf.out"} <= set(z.namelist())


def test_the_supercells_memory_chooses_the_queue_or_refuses(env, tmp_path, client, advanced):  # noqa: F811
    """fd_si's default supercell (2 x 2 x 2 of the cubic cell, 64 atoms; pw.x: 4.18 GB on 4 processes) on a small queue
    of 4 GB: the main queue, the note says why and offers the 54-atom 3 x 3 x 3; with a main worker of 2 GB too, the
    Check refuses with the reason and the offer."""
    import json
    import os
    import sys
    from _qe_fixtures import upf_text
    from conftest import ROOT
    sys.path.insert(0, os.path.join(ROOT, "tools", "dft_pilot"))
    import run_phonon_examples as RP
    lib = tmp_path / "si"
    lib.mkdir()
    (lib / "Si.pbe-n-rrkjus_psl.1.0.0.UPF").write_text(upf_text("Si", "US", "scalar", 4.0, 30.0, 240.0,
                                                                [("3S", 0), ("3P", 1)]))
    base = dict(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([str(lib)]), PRAYOGA_QE_NPROCS="4",
                PRAYOGA_QE_CPUS="0", PRAYOGA_QE_SMALL_NPROCS="4", PRAYOGA_QE_SMALL_MINUTES="90",
                PRAYOGA_QE_SMALL_MEMORY="4g", PRAYOGA_QE_MEMORY="36g")
    env(**base)
    _t, si = RP.comparison_recipes()["fd_si"]
    c = client.post("/api/dft/check", headers=advanced, json={"recipe": si}).json()
    assert c["ok"], [i for i in c["issues"] if i["level"] == "error"]
    ph = c["phonons"]
    assert ph["supercell_atoms"] == 64 and ph["memory_mb"] > 4096 and c["lane"]["queue"] == "qe"
    note = next(i for i in c["issues"] if i["code"] == "phonons.parts")["message"]
    assert "more than the small queue's 4.0 GB (QE_SMALL_MEMORY): the main queue" in note, note
    assert ph["smaller"]["matrix"] == [[3, 0, 0], [0, 3, 0], [0, 0, 3]] and ph["smaller"]["atoms"] == 54
    assert {"X", "W", "L"} <= set(ph["smaller"]["interpolated"]) and ph["smaller"]["exact"] == ["G"]
    env(**dict(base, PRAYOGA_QE_MEMORY="2g", PRAYOGA_QE_SMALL_MINUTES="0"))
    bad = client.post("/api/dft/check", headers=advanced, json={"recipe": si}).json()
    err = next(i for i in bad["issues"] if i["code"] == "phonons.memory")["message"]
    assert not bad["ok"] and "more than the Quantum ESPRESSO worker's 2.0 GB (QE_MEMORY)" in err, err
    assert "the smaller supercell 3 x 3 x 3 (54 atoms" in err and "phonons.supercell: [[3, 0, 0]" in err


def test_a_smeared_insulator_s_lo_to_term_with_an_earlier_gap(qe, client, advanced):  # noqa: F811
    """Smearing is not taken for a metal when the project's earlier SCF of the same structure shows a gap
    (gap_evidence): the plan says the LO-TO term is missing because of the method."""
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job, Project
    from prayoga_server.products import dft as KQ
    h = advanced
    r = recipe(client, h)
    r["occupations"] = {"kind": "smearing", "smearing": "mv", "degauss": 0.01}
    bare = client.post("/api/dft/check", headers=h, json={"recipe": r}).json()
    assert "no SCF of this structure showing a gap" in bare["phonons"]["nac"]["reason"]
    pid = project(client, h)
    earlier = copy.deepcopy(r)
    earlier.pop("phonons")
    uid = client.get("/api/me", headers=h).json()["id"]
    with session_factory()() as s:
        s.add(Job(id="earlierbn", owner_id=uid, project_id=pid, product="dft", kind="dft.qe", status="succeeded",
                  params={"recipe": earlier}, result={"qe": {"recipe": "hBN", "gap_eV": 4.5}}))
        s.commit()
    c = client.post("/api/dft/check", headers=h, json={"recipe": r, "project_id": pid}).json()
    nac = c["phonons"]["nac"]
    assert nac["mode"] == "off" and nac["insulator"]
    assert nac["reason"].startswith("missing because of the method: an insulator (run hBN's SCF: a gap of 4.50 eV")
    with session_factory()() as s:
        ev = KQ.phonon_evidence(s, s.get(Project, pid), r)
    assert ev == {"gap": {"gap_eV": 4.5, "run": "earlierbn", "name": "hBN"}}


def test_a_hubbard_supercell_over_natx_is_refused(qe, client, advanced, env):  # noqa: F811
    """The Check uses the QE build's natx (PRAYOGA_QE_NATX; the image's 256): a supercell with a HUBBARD card over
    it is refused with the largest that fits - pw.x would stop in card_hubbard."""
    import json
    h = advanced
    r = recipe(client, h)                                       # hBN 3 x 3 x 1: 18 atoms
    r["hubbard"] = {"projector": "atomic", "u": {"B-2p": 1.0}}
    ok = client.post("/api/dft/check", headers=h, json={"recipe": r}).json()
    assert not any(i["code"] == "phonons.natx" for i in ok["issues"])
    env(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([qe]), PRAYOGA_QE_NATX="10")
    c = client.post("/api/dft/check", headers=h, json={"recipe": r}).json()
    msg = next(i for i in c["issues"] if i["code"] == "phonons.natx")["message"]
    assert not c["ok"] and "18 atoms with a HUBBARD card" in msg and "compiled for at most 10" in msg
    assert "the largest that fits: 2 x 2 x 1" in msg and "8 atoms" in msg, msg


def test_the_queue_of_a_run_by_displacements(qe, client, advanced, admin, monkeypatch):  # noqa: F811
    """The Run section's Queue (1.0.1) for phonons by finite displacements: Automatic takes a short one to the small
    queue (every part within QE_SMALL_MINUTES), Main / Small when chosen; the Check says where, with the supercells'
    pools when there are any (each pool keeps POOL_MIN_PROCS processes: none on 4)."""
    from prayoga_server import config
    from prayoga_server.api import jobs as jobs_api
    jobs_api.set_dispatcher(lambda job: None)
    uid = client.get("/api/me", headers=advanced).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"set_overrides": {
        "dft.max_active": 9, "platform.max_concurrent_jobs": 9}})
    for k, v in {"PRAYOGA_QE_SMALL_MINUTES": "600", "PRAYOGA_QE_SMALL_NPROCS": "4"}.items():
        monkeypatch.setenv(k, v)
    config.get_settings.cache_clear()
    pid = project(client, advanced)
    rec = recipe(client, advanced)
    c = client.post("/api/dft/check", headers=advanced, json={"recipe": rec}).json()
    assert c["ok"], [i for i in c["issues"] if i["level"] == "error"]
    assert c["lane"]["queue"] == "qe-small" and c["lane"]["chosen"] is False
    assert "supercells" not in c["lane"]["pools"]                          # 4 processes: one pool
    auto = submit(client, advanced, pid, {"recipe": rec, "seed": "auto"})
    assert auto.status_code == 201 and auto.json()["queue"] == "qe-small", auto.text
    main = submit(client, advanced, pid, {"recipe": rec, "seed": "main", "queue": "main"})
    assert main.status_code == 201 and main.json()["queue"] == "qe", main.text
    c = client.post("/api/dft/check", headers=advanced, json={"recipe": rec, "queue": "main"}).json()
    assert c["lane"]["queue"] == "qe" and c["lane"]["chosen"] is True
    assert c["phonons"]["method"] == "finite_displacement"
