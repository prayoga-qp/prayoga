# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The Check's time and k-point pools (1.0.1): each QE run records the estimate it was queued with; the Check scales
its time by this server's own runs on the queue (the median of actual / estimated over the last ones, from 3 runs,
within 0.2-5 x) and says so; it shows the pw.x / ph.x pools of each step for the queue's processes."""
import datetime
import os
import sys

import pytest

from conftest import ROOT

TESTS = os.path.join(ROOT, "tests")
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)
HBN = os.path.join(ROOT, "examples", "skfitter", "hbn-valley")
pytestmark = pytest.mark.skipif(not os.path.isfile(os.path.join(HBN, "qe_bands.xml")), reason="no hBN example data")


@pytest.fixture
def qe(env, tmp_path, monkeypatch):
    import json
    from _qe_fixtures import make_library
    pseudo = make_library(str(tmp_path / "pseudo"))
    from prayoga_server import config
    monkeypatch.setattr(config, "container_cpus", lambda: (8, None))      # an 8-CPU machine, whatever runs the test
    env(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([pseudo]), PRAYOGA_QE_NPROCS="4")
    return pseudo


@pytest.fixture
def advanced(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced", "set_overrides": {
        "dft.max_active": 9, "platform.max_concurrent_jobs": 9}})
    return alice


def finished_runs(rows, kind="dft.qe"):
    """Finished runs: (queue, estimated s, actual s) each."""
    from prayoga_server import db
    from prayoga_server.models import Job, User
    now = datetime.datetime(2027, 1, 2, 12, 0, 0)
    with db.session_factory()() as s:
        u = s.query(User).filter_by(email="alice@example.org").one()
        for i, (queue, est, actual) in enumerate(rows):
            end = now - datetime.timedelta(minutes=10 * i)
            s.add(Job(owner_id=u.id, product="dft", kind=kind, status="succeeded", time_limit_s=36000, queue=queue,
                      params={"time_estimate": {"seconds": est, "queue": queue, "nprocs": 4}},
                      started_at=end - datetime.timedelta(seconds=actual), finished_at=end))
        s.commit()


def test_a_run_records_its_estimate(qe, client, advanced):
    from prayoga_server.api import jobs as jobs_api
    jobs_api.set_dispatcher(lambda job: None)
    pid = client.post("/api/projects", headers=advanced, json={"product": "dft", "name": "hbn"}).json()["id"]
    r = client.post("/api/jobs", headers=advanced, json={"kind": "dft.qe", "project_id": pid,
                                                           "params": {"template": "hbn"}})
    assert r.status_code == 201, r.text
    te = r.json()["params"]["time_estimate"]
    assert te["queue"] == "qe" and te["nprocs"] == 4 and te["seconds"] > 0


def test_the_calibration(client, advanced, env):
    from prayoga_server import db
    from prayoga_server.products import dft as KQ
    client.get("/api/me", headers=advanced)
    finished_runs([("qe", 600, 1200), ("qe", 600, 1800)])
    with db.session_factory()() as s:
        assert KQ.time_calibration(s, "qe") is None                          # two runs: not yet
    finished_runs([("qe", 600, 2400), ("qe", 30, 3000),                      # 30 s estimated: start-up, left out
                   ("qe-small", 600, 60), ("qe-small", 600, 60), ("qe-small", 600, 60000)])
    with db.session_factory()() as s:
        assert KQ.time_calibration(s, "qe") == {"factor": 3.0, "runs": 3, "queue": "qe"}     # 2, 3, 4
        assert KQ.time_calibration(s, "qe-small") == {"factor": 0.2, "runs": 3, "queue": "qe-small"}   # kept >= 0.2
        assert KQ.time_calibration(s, "qe", kinds=("wannier.qe",)) is None


def test_the_check_shows_the_calibrated_time_and_the_pools(qe, client, advanced):
    import prayoga_dft.qe as Q
    c = client.post("/api/dft/check", headers=advanced, json={"template": "hbn"}).json()
    lane = c["lane"]
    assert lane["nprocs"] == 4 and "calibration" not in lane
    est = Q.estimate_size(Q.load_template("hbn"), None)
    assert set(lane["pools"]) <= {"scf", "bands"} and all(4 % k == 0 and k > 1 for k in lane["pools"].values())
    assert lane["pools"].get("bands") == Q.kpoint_pools(est["kpoints_bands"], 4)
    model = lane["seconds"]
    finished_runs([("qe", 600, 900), ("qe", 600, 900), ("qe", 600, 900)])
    c = client.post("/api/dft/check", headers=advanced, json={"template": "hbn"}).json()
    assert c["lane"]["calibration"] == {"factor": 1.5, "runs": 3, "queue": "qe"}
    assert c["lane"]["seconds_model"] == model and c["lane"]["seconds"] == pytest.approx(model * 1.5, abs=0.1)
