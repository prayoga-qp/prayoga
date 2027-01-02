# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Where a route-A Wannier run goes (1.0.1), as a QE run of the DFT page: the Check gives the queue, the rough time of
each step (the DFT part unless the DFT run's density is kept, the nscf on the full mesh, pw2wannier90.x, wannier90.x)
and the nscf's k-point pools; Automatic sends a short run to the small queue; Main / Small for a plan with
dft.queue_choice, Small refused over QE_SMALL_MEMORY; the time it was queued with is recorded for the calibration."""
import json
import os
import sys

import pytest

from conftest import ROOT

TESTS = os.path.join(ROOT, "tests")
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)
HBN = os.path.join(ROOT, "examples", "skfitter", "hbn-valley")
pytestmark = pytest.mark.skipif(not os.path.isfile(os.path.join(HBN, "qe_bands.xml")), reason="no hBN example data")

RECIPE = {"format": "prayoga-wannier-recipe", "version": 1, "seed": "hbn", "mesh": [6, 6, 1], "source": {"qe_recipe": "hbn"},
          "projections": {"B": ["pz"], "N": ["pz"]}, "exclude_bands": [1], "num_bands": 8,
          "windows": {"outer": [-8.0, 8.0], "frozen": [-1.0, 1.0]}}


@pytest.fixture
def qe(env, tmp_path, monkeypatch):
    from _qe_fixtures import make_library
    pseudo = make_library(str(tmp_path / "pseudo"))
    from prayoga_server import config
    monkeypatch.setattr(config, "container_cpus", lambda: (8, None))
    env(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([pseudo]), PRAYOGA_QE_NPROCS="4")
    return pseudo


@pytest.fixture
def advanced(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced", "set_overrides": {
        "dft.max_active": 9, "wannier.max_active": 9, "platform.max_concurrent_jobs": 9}})
    return alice


def setting(monkeypatch, **kw):
    from prayoga_server import config
    for k, v in kw.items():
        monkeypatch.setenv(k, v)
    config.get_settings.cache_clear()


def test_lane_and_route():
    """The estimate itself: the steps, a short hBN run on the small queue, the DFT part gone with a kept density."""
    import prayoga_dft.qe as Q
    from prayoga_server.products import wannier as KW
    qrec = Q.load_template("hbn")
    lane = KW.wannier_lane(RECIPE, qrec, None, from_run=False)
    assert set(lane["steps"]) == {"dft", "nscf", "pw2wannier90", "wannier90"}
    assert lane["seconds"] == pytest.approx(sum(lane["steps"].values()), abs=0.5)
    assert lane["steps"]["pw2wannier90"] == pytest.approx(KW.P2W_FACTOR * lane["steps"]["nscf"], abs=0.1)
    kept = KW.wannier_lane(RECIPE, qrec, None, from_run=True)
    assert "dft" not in kept["steps"] and kept["seconds"] < lane["seconds"]
    bigger = KW.wannier_lane(dict(RECIPE, mesh=[12, 12, 1]), qrec, None, from_run=True)
    assert bigger["steps"]["nscf"] > kept["steps"]["nscf"]                 # 4x the k-points
    assert KW._density_kept({"_dft": {"files": {"qe_density.zip": "f1"}}})
    assert not KW._density_kept({"_dft": {"files": {}}}) and not KW._density_kept({})


def test_check_queue_choice_and_record(qe, client, advanced, admin, monkeypatch):
    from prayoga_server import db
    from prayoga_server.api import jobs as jobs_api
    from prayoga_server.models import Job
    jobs_api.set_dispatcher(lambda job: None)
    pid = client.post("/api/projects", headers=advanced, json={"product": "wannier", "name": "w"}).json()["id"]
    st = client.get("/api/wannier", headers=advanced).json()
    assert st["queue_choice"] is False and st["queues"]["small"] is None     # no small worker
    c = client.post("/api/wannier/check", headers=advanced, json={"recipe": RECIPE}).json()
    assert c["ok"], c["issues"]
    assert c["lane"]["queue"] == "qe" and c["lane"]["nprocs"] == 4 and c["lane"]["seconds"] > 0
    assert c["lane"]["pools"] >= 1 and set(c["lane"]["steps"]) >= {"dft", "nscf"}

    setting(monkeypatch, PRAYOGA_QE_SMALL_MINUTES="600", PRAYOGA_QE_SMALL_NPROCS="2")
    assert client.get("/api/wannier", headers=advanced).json()["queue_choice"] is True
    c = client.post("/api/wannier/check", headers=advanced, json={"recipe": RECIPE}).json()
    assert c["lane"]["queue"] == "qe-small" and c["lane"]["nprocs"] == 2 and c["lane"]["chosen"] is False
    auto = client.post("/api/jobs", headers=advanced, json={"kind": "wannier.qe", "project_id": pid,
                                                             "params": {"recipe": RECIPE}})
    assert auto.status_code == 201 and auto.json()["queue"] == "qe-small", auto.text     # Automatic: the small queue
    main = client.post("/api/jobs", headers=advanced, json={"kind": "wannier.qe", "project_id": pid,
                                                             "params": {"recipe": RECIPE, "queue": "main"}})
    assert main.status_code == 201 and main.json()["queue"] == "qe", main.text
    with db.session_factory()() as s:
        te = s.get(Job, main.json()["id"]).params["time_estimate"]
    assert te["queue"] == "qe" and te["nprocs"] == 4 and te["seconds"] > 0          # for the calibration
    c = client.post("/api/wannier/check", headers=advanced, json={"recipe": RECIPE, "queue": "main"}).json()
    assert c["lane"]["queue"] == "qe" and c["lane"]["chosen"] is True

    setting(monkeypatch, PRAYOGA_QE_SMALL_MEMORY="1m")                     # Small over its memory: refused
    c = client.post("/api/wannier/check", headers=advanced, json={"recipe": RECIPE, "queue": "small"}).json()
    assert c["ok"] is False and any(i["code"] == "queue.small_memory" for i in c["issues"])
    over = client.post("/api/jobs", headers=advanced, json={"kind": "wannier.qe", "project_id": pid,
                                                             "params": {"recipe": RECIPE, "queue": "small"}})
    assert over.status_code == 422 and "QE_SMALL_MEMORY" in over.json()["detail"], over.text
    c = client.post("/api/wannier/check", headers=advanced, json={"recipe": RECIPE}).json()
    assert c["lane"]["queue"] == "qe"                                      # Automatic: the main queue then
    setting(monkeypatch, PRAYOGA_QE_SMALL_MEMORY="")

    uid = client.get("/api/me", headers=advanced).json()["id"]             # without dft.queue_choice
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"set_overrides": {
        "dft.max_active": 9, "wannier.max_active": 9, "platform.max_concurrent_jobs": 9, "dft.queue_choice": False}})
    no = client.post("/api/jobs", headers=advanced, json={"kind": "wannier.qe", "project_id": pid,
                                                           "params": {"recipe": RECIPE, "queue": "main"}})
    assert no.status_code in (402, 403, 422) and "dft.queue_choice" in no.text, no.text
    c = client.post("/api/wannier/check", headers=advanced, json={"recipe": RECIPE, "queue": "main"}).json()
    assert c["lane"]["chosen"] is False


def test_check_is_calibrated_on_wannier_runs(qe, client, advanced):
    from test_dft_calibration import finished_runs
    c0 = client.post("/api/wannier/check", headers=advanced, json={"recipe": RECIPE}).json()["lane"]
    assert "calibration" not in c0
    finished_runs([("qe", 100.0, 200.0)] * 3, kind="wannier.qe")
    finished_runs([("qe", 100.0, 900.0)] * 3, kind="dft.qe")              # the DFT runs: not these
    c = client.post("/api/wannier/check", headers=advanced, json={"recipe": RECIPE}).json()["lane"]
    assert c["calibration"]["factor"] == pytest.approx(2.0) and c["calibration"]["runs"] == 3
    assert c["seconds"] == pytest.approx(2.0 * c["seconds_model"], abs=0.2)
