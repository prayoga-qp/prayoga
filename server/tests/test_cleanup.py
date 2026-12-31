# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
import datetime
import types

from conftest import upload

from prayoga_server.db import utcnow


def age_file(file_id, days):
    from prayoga_server import db
    from prayoga_server.models import StoredFile
    with db.session_factory()() as s:
        f = s.get(StoredFile, file_id)
        f.created_at = utcnow() - datetime.timedelta(days=days)
        s.commit()


def setup_files(client, h):
    pid = client.post("/api/projects", headers=h, json={"product": "demo", "name": "Old stuff"}).json()["id"]
    old = upload(client, h, pid, "old.xml", b"o" * 100).json()["id"]
    soon = upload(client, h, pid, "soon.xml", b"s" * 100).json()["id"]
    fresh = upload(client, h, pid, "fresh.xml", b"f" * 100).json()["id"]
    age_file(old, 31)          # Base plan keeps uploads 30 days
    age_file(soon, 25)         # within the 7-day warning window
    return pid, old, soon, fresh


def test_cleanup_deletes_expired_and_warns_once(client, alice, env):
    from prayoga_server.cleanup import run_cleanup
    pid, old, soon, fresh = setup_files(client, alice)
    sent = []
    dry = run_cleanup(dry_run=True, notify=lambda *a: sent.append(a))
    assert dry["deleted_files"] == 1 and dry["warned_users"] == 1 and sent == []
    assert len(client.get(f"/api/projects/{pid}", headers=alice).json()["files"]) == 3

    report = run_cleanup(notify=lambda *a: sent.append(a))
    assert report["deleted_files"] == 1 and report["warned_users"] == 1
    names = [f["name"] for f in client.get(f"/api/projects/{pid}", headers=alice).json()["files"]]
    assert names == ["soon.xml", "fresh.xml"]
    assert client.get(f"/api/files/{old}/download", headers=alice).status_code == 404
    assert len(sent) == 1 and sent[0][0] == "alice@example.org" and "soon.xml" in sent[0][2]
    notes = client.get("/api/me/notifications", headers=alice).json()
    assert notes[0]["kind"] == "expiry_warning" and "Old stuff" in notes[0]["body"]

    again = run_cleanup(notify=lambda *a: sent.append(a))
    assert again["deleted_files"] == 0 and again["warned_users"] == 0 and len(sent) == 1


def test_upgrade_keeps_files_longer(client, alice, admin, env):
    from prayoga_server.cleanup import run_cleanup
    pid, old, soon, fresh = setup_files(client, alice)
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})     # 180 days
    report = run_cleanup(notify=lambda *a: None)
    assert report["deleted_files"] == 0 and report["warned_users"] == 0


def test_results_follow_result_retention(client, alice, env):
    from prayoga_server.cleanup import run_cleanup
    job = client.post("/api/jobs", headers=alice, json={"kind": "demo.compute",
                                                        "params": {"nx": 5, "ny": 5}}).json()
    fid = job["result"]["arrays_file"]
    age_file(fid, 60)                                   # Base: results kept 90 days
    assert run_cleanup(notify=lambda *a: None)["deleted_files"] == 0
    age_file(fid, 91)
    assert run_cleanup(notify=lambda *a: None)["deleted_files"] == 1


def test_stale_pending_upload_removed(client, alice, env):
    from prayoga_server import db
    from prayoga_server.cleanup import run_cleanup
    from prayoga_server.models import StoredFile
    pid = client.post("/api/projects", headers=alice, json={"product": "demo", "name": "p"}).json()["id"]
    fid = client.post(f"/api/projects/{pid}/files", headers=alice, json={"name": "a", "size": 5}).json()["file"]["id"]
    assert run_cleanup(notify=lambda *a: None)["stale_uploads"] == 0
    with db.session_factory()() as s:
        s.get(StoredFile, fid).created_at = utcnow() - datetime.timedelta(hours=25)
        s.commit()
    assert run_cleanup(notify=lambda *a: None)["stale_uploads"] == 1
    assert client.get(f"/api/projects/{pid}", headers=alice).json()["files"] == []


def test_stale_running_jobs_are_reaped(client, alice, env):
    from prayoga_server import db
    from prayoga_server.cleanup import reap_stale_jobs
    from prayoga_server.models import Job, User
    client.get("/api/me", headers=alice)
    with db.session_factory()() as s:
        u = s.query(User).filter_by(email="alice@example.org").one()
        s.add_all([Job(id="a" * 32, owner_id=u.id, product="demo", kind="k", status="running",
                       time_limit_s=60, started_at=utcnow() - datetime.timedelta(minutes=30)),
                   Job(id="b" * 32, owner_id=u.id, product="demo", kind="k", status="running",
                       time_limit_s=3600, started_at=utcnow() - datetime.timedelta(minutes=30))])
        s.commit()
        assert reap_stale_jobs(s) == 1
        assert s.get(Job, "a" * 32).status == "failed" and s.get(Job, "b" * 32).status == "running"


def test_jobs_of_a_stopped_worker_are_closed(client, alice, env):
    """No heartbeat for STALE_HEARTBEAT_S: the worker stopped (closed); a fresh heartbeat: still running; a worker
    starting again on the same host closes what it ran before, whatever the heartbeat says."""
    from prayoga_server import db
    from prayoga_server.cleanup import STALE_HEARTBEAT_S, reap_stale_jobs
    from prayoga_server.models import Job, User
    client.get("/api/me", headers=alice)
    now = utcnow()
    with db.session_factory()() as s:
        u = s.query(User).filter_by(email="alice@example.org").one()
        mk = lambda jid, beat, worker: Job(id=jid * 32, owner_id=u.id, product="wannier", kind="k",  # noqa: E731
                                           status="running", time_limit_s=172800, started_at=now - datetime.timedelta(hours=1),
                                           heartbeat_at=now - datetime.timedelta(seconds=beat), worker=worker)
        s.add_all([mk("c", STALE_HEARTBEAT_S + 60, "qe-1"), mk("d", 20, "qe-2"), mk("e", 20, "qe-1")])
        s.commit()
        assert reap_stale_jobs(s, now=now) == 1
        c = s.get(Job, "c" * 32)
        assert c.status == "failed" and "worker stopped" in c.error and "out of memory" in c.error
        assert s.get(Job, "d" * 32).status == "running" and s.get(Job, "e" * 32).status == "running"
        assert reap_stale_jobs(s, now=now, worker="qe-1") == 1                # qe-1 started again
        e = s.get(Job, "e" * 32)
        assert e.status == "failed" and "restarted" in e.error and s.get(Job, "d" * 32).status == "running"


def test_heartbeat_keeps_a_job_alive_and_stops_a_closed_one(client, alice, env, monkeypatch):
    """execute_job writes heartbeat_at and the worker host; when the row is closed meanwhile, the runner is told to
    stop (ctx.cancelled() turns true) instead of running on for a job nobody waits for."""
    import time as _t
    from prayoga_server import db, jobs as J
    from prayoga_server.models import Job, User
    monkeypatch.setattr(J, "HEARTBEAT_S", 0.05)
    client.get("/api/me", headers=alice)
    with db.session_factory()() as s:
        uid = s.query(User).filter_by(email="alice@example.org").one().id
        s.add(Job(id="h" * 32, owner_id=uid, product="x", kind="k", status="running", time_limit_s=60,
                  started_at=utcnow(), heartbeat_at=utcnow() - datetime.timedelta(hours=1)))
        s.commit()
    ctx = J.JobContext("h" * 32, uid, None, 60, None, db.session_factory(), "/tmp")
    beat = J._Heartbeat(db.session_factory(), "h" * 32, ctx)
    beat.start()
    _t.sleep(0.3)
    with db.session_factory()() as s:
        assert utcnow() - s.get(Job, "h" * 32).heartbeat_at < datetime.timedelta(seconds=5)
        s.get(Job, "h" * 32).status = "failed"                                 # closed by hand / the reaper
        s.commit()
    _t.sleep(0.3)
    assert ctx._cancelled and ctx.cancelled()
    beat.stop()
    assert J.worker_name()


def test_admin_can_run_cleanup(client, alice, admin, env):
    setup_files(client, alice)
    r = client.post("/api/admin/cleanup?dry_run=true", headers=admin).json()
    assert r["dry_run"] is True and r["deleted_files"] == 1


def test_a_job_whose_worker_process_is_killed_is_closed_at_once(client, alice, env):
    """Celery reports a killed worker process (WorkerLostError, signal 9: most often out of memory): the job is closed
    with that reason at once; other failures and other tasks are left to the job itself."""
    from prayoga_server import db
    from prayoga_server.models import Job, User
    from prayoga_server.worker import _on_task_failure, run_job

    class WorkerLostError(Exception):
        pass

    client.get("/api/me", headers=alice)
    with db.session_factory()() as s:
        u = s.query(User).filter_by(email="alice@example.org").one()
        for jid in "fgh":
            s.add(Job(id=jid * 32, owner_id=u.id, product="properties", kind="k", status="running",
                      time_limit_s=3600, started_at=utcnow()))
        s.commit()
    lost = WorkerLostError("Worker exited prematurely: signal 9 (SIGKILL) Job: 540.")
    _on_task_failure(sender=run_job, exception=lost, args=["f" * 32])
    _on_task_failure(sender=run_job, exception=ValueError("in the job"), args=["g" * 32])
    _on_task_failure(sender=types.SimpleNamespace(name="prayoga.cleanup"), exception=lost, args=["h" * 32])
    with db.session_factory()() as s:
        f = s.get(Job, "f" * 32)
        assert f.status == "failed" and "killed (signal 9)" in f.error and "out of memory" in f.error
        assert s.get(Job, "g" * 32).status == "running" and s.get(Job, "h" * 32).status == "running"
