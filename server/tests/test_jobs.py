# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
import threading
import time

import numpy as np
import pytest

from prayoga_server.products import JOB_KINDS, JobKind, register_job


def submit(client, h, params, kind="demo.compute", project_id=None):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "params": params, "project_id": project_id})


def test_job_runs_and_saves_its_files(client, alice):
    from demo_product import grid
    r = submit(client, alice, {"mode": "grid", "nx": 40, "ny": 30})
    assert r.status_code == 201, r.text
    job = r.json()
    assert job["status"] == "succeeded" and job["progress"] == 1.0 and job["queue"] == "normal"
    res = job["result"]
    np.testing.assert_allclose(res["arrays"]["grid"], grid(40, 30), rtol=1e-12, atol=0)
    got = client.get(f"/api/files/{res['arrays_file']}/download", headers=alice)
    import io
    npz = np.load(io.BytesIO(got.content))
    np.testing.assert_allclose(npz["grid"], grid(40, 30))
    listed = client.get("/api/jobs", headers=alice).json()
    assert [j["id"] for j in listed] == [job["id"]]
    assert client.get("/api/me", headers=alice).json()["usage"]["files"] == 2       # data + export zip count


def test_bad_parameters_and_limits_are_refused_before_queueing(client, alice):
    r = submit(client, alice, {"nx": 300, "ny": 300})
    assert r.status_code == 403 and r.json()["limit"] == "demo.max_points"
    r = submit(client, alice, {"mode": "sideways"})
    assert r.status_code == 422
    assert submit(client, alice, {}, kind="nope.kind").status_code == 422
    assert submit(client, alice, {}, kind="transport.compute").status_code == 422      # a module that left PRAYOGA
    assert client.get("/api/jobs", headers=alice).json() == []


def test_job_in_a_project(client, alice):
    pid = client.post("/api/projects", headers=alice, json={"product": "demo", "name": "p"}).json()["id"]
    r = submit(client, alice, {"nx": 5, "ny": 5}, project_id=pid)
    assert r.status_code == 201 and r.json()["project_id"] == pid
    proj = client.get(f"/api/projects/{pid}", headers=alice).json()
    assert len(proj["jobs"]) == 1 and proj["files"][0]["kind"] == "result"
    sk = client.post("/api/projects", headers=alice, json={"product": "skfitter", "name": "s"}).json()["id"]
    assert submit(client, alice, {"nx": 5, "ny": 5}, project_id=sk).status_code == 422


# -- queue limits (jobs stay queued: no worker) ----------------------------------------------------------------
@pytest.fixture
def no_worker():
    from prayoga_server.api import jobs as jobs_api
    jobs_api.set_dispatcher(lambda job: None)
    yield
    jobs_api.set_dispatcher(None)


def test_concurrent_and_daily_limits(client, alice, admin, no_worker):
    p = {"nx": 5, "ny": 5}
    j1 = submit(client, alice, p).json()
    assert j1["status"] == "queued"
    r = submit(client, alice, p)
    assert r.status_code == 403 and r.json()["limit"] == "platform.max_concurrent_jobs"
    assert client.post(f"/api/jobs/{j1['id']}/cancel", headers=alice).json()["status"] == "cancelled"
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin,
                 json={"set_overrides": {"platform.max_jobs_per_day": 2, "platform.max_concurrent_jobs": 5}})
    assert submit(client, alice, p).status_code == 201
    r = submit(client, alice, p)
    assert r.status_code == 403 and r.json()["limit"] == "platform.max_jobs_per_day"


def test_cpu_budget(client, alice, env):
    from prayoga_server import db
    from prayoga_server.models import Job, User
    client.get("/api/me", headers=alice)
    with db.session_factory()() as s:
        u = s.query(User).filter_by(email="alice@example.org").one()
        s.add(Job(owner_id=u.id, product="demo", kind="demo.compute", status="succeeded",
                  cpu_seconds=10 * 3600 + 1))
        s.commit()
    r = submit(client, alice, {"nx": 5, "ny": 5})
    assert r.status_code == 403 and r.json()["limit"] == "platform.cpu_hours_per_month"


def test_queue_unavailable_marks_job_failed(client, alice):
    from prayoga_server.api import jobs as jobs_api

    def broken(job):
        raise ConnectionError("redis down")

    jobs_api.set_dispatcher(broken)
    try:
        r = submit(client, alice, {"nx": 5, "ny": 5})
    finally:
        jobs_api.set_dispatcher(None)
    assert r.status_code == 503
    assert client.get("/api/jobs", headers=alice).json()[0]["status"] == "failed"
    assert client.get("/api/me", headers=alice).json()["usage"]["jobs_active"] == 0


# -- cancel and time limit inside a running job ----------------------------------------------------------------
def _loop_check(limits):
    return {}


def _loop_run(ctx, params, limits):
    t0 = time.monotonic()
    while time.monotonic() - t0 < params.get("seconds", 10):
        ctx.check()
        ctx.progress(0.5, "looping", force=True)
        time.sleep(0.05)
    return {"finished": True}


register_job(JobKind("demo.test_loop", "demo", "test loop", lambda p, l: p, _loop_run))


def _create_job(client, h, **kw):
    from prayoga_server import db
    from prayoga_server.models import Job, User
    client.get("/api/me", headers=h)
    with db.session_factory()() as s:
        u = s.query(User).filter_by(email="alice@example.org").one()
        j = Job(owner_id=u.id, product="demo", kind="demo.test_loop", **kw)
        s.add(j)
        s.commit()
        return j.id


def test_cancel_running_job(client, alice, monkeypatch):
    from prayoga_server import jobs
    monkeypatch.setattr(jobs, "CANCEL_POLL_S", 0.05)
    jid = _create_job(client, alice, params={"seconds": 20})
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("status", jobs.execute_job(jid)))
    t.start()
    for _ in range(100):
        if client.get(f"/api/jobs/{jid}", headers=alice).json()["status"] == "running":
            break
        time.sleep(0.05)
    t0 = time.monotonic()
    assert client.post(f"/api/jobs/{jid}/cancel", headers=alice).status_code == 200
    t.join(10)
    assert out["status"] == "cancelled" and time.monotonic() - t0 < 5
    j = client.get(f"/api/jobs/{jid}", headers=alice).json()
    assert j["status"] == "cancelled" and j["finished_at"]


def test_time_limit_stops_job(client, alice):
    from prayoga_server import jobs
    jid = _create_job(client, alice, params={"seconds": 20}, time_limit_s=1)
    t0 = time.monotonic()
    assert jobs.execute_job(jid) == "failed"
    assert time.monotonic() - t0 < 5
    j = client.get(f"/api/jobs/{jid}", headers=alice).json()
    assert "time limit" in j["error"] and j["cpu_seconds"] >= 0


def test_runner_crash_is_reported_not_raised(client, alice):
    from prayoga_server import jobs

    def boom(ctx, params, limits):
        raise ZeroDivisionError("oops")

    register_job(JobKind("demo.test_boom", "demo", "boom", lambda p, l: p, boom))
    jid = _create_job(client, alice)
    from prayoga_server import db
    from prayoga_server.models import Job
    with db.session_factory()() as s:
        s.get(Job, jid).kind = "demo.test_boom"
        s.commit()
    assert jobs.execute_job(jid) == "failed"
    j = client.get(f"/api/jobs/{jid}", headers=alice).json()
    assert "ZeroDivisionError" in j["error"] and "Traceback" in j["log"]
    JOB_KINDS.pop("demo.test_boom")


def test_events_stream(client, alice):
    r = submit(client, alice, {"nx": 5, "ny": 5})
    jid = r.json()["id"]
    with client.stream("GET", f"/api/jobs/{jid}/events", headers=alice) as s:
        text = "".join(s.iter_text())
    assert text.startswith("event: job") and '"status": "succeeded"' in text


def test_other_users_cannot_see_or_cancel(client, alice, login):
    jid = submit(client, alice, {"nx": 5, "ny": 5}).json()["id"]
    bob = login("bob@example.org")
    assert client.get(f"/api/jobs/{jid}", headers=bob).status_code == 404
    assert client.post(f"/api/jobs/{jid}/cancel", headers=bob).status_code == 404


def test_nul_characters_do_not_leave_a_job_running(client, alice, monkeypatch):
    """Program output can hold NUL characters, which PostgreSQL does not store: the job still ends (G-6: a GaAs run
    stayed 'running' because its error log could not be saved)."""
    def nul(ctx, params, limits):
        ctx.progress(0.5, "half\x00way", force=True)
        ctx.log("pw.x said \x00\x00 then stopped")
        raise ValueError("too many bands are not converged\x00")
    monkeypatch.setitem(JOB_KINDS, "demo.test_nul", JobKind("demo.test_nul", "demo", "nul", lambda p, l: p, nul))
    job = submit(client, alice, {}, kind="demo.test_nul").json()
    assert job["status"] == "failed" and job["error"] == "too many bands are not converged"
    assert "\x00" not in job["log"] and "pw.x said  then stopped" in job["log"]

    def unsaveable(ctx, params, limits):
        return {"x": object()}                       # a result that cannot be stored as JSON
    monkeypatch.setitem(JOB_KINDS, "demo.test_bad", JobKind("demo.test_bad", "demo", "bad", lambda p, l: p,
                                                                   unsaveable))
    job = submit(client, alice, {}, kind="demo.test_bad").json()
    assert job["status"] == "failed" and "could not be saved" in job["error"]


def test_database_blips_do_not_end_a_running_job(tmp_path):
    """A dropped connection while polling for Cancel or writing progress (seen as psycopg EMPTY_QUERY on 'BEGIN'
    during a 10-hour fit) is logged and skipped; the job keeps running and the next poll tries again."""
    from sqlalchemy.exc import OperationalError
    from prayoga_server.jobs import JobContext

    class Broken:
        def __enter__(self):
            raise OperationalError("SELECT jobs.cancel_requested", {}, Exception("EMPTY_QUERY"))

        def __exit__(self, *a):
            return False

    ctx = JobContext("j1", 1, None, 3600, storage=None, factory=Broken, workdir=str(tmp_path))
    assert ctx.cancelled() is False
    ctx.check()                                      # no exception: the job goes on
    ctx.progress(0.5, "halfway", metric=1.0, force=True)
    assert "cancel check skipped" in ctx.log_text() and "progress update skipped" in ctx.log_text()
