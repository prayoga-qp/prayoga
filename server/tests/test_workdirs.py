# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The work folder (prayoga_server.workdirs, 1.0.x): the sweep removes the folders of jobs that are not queued or
running (a killed worker never removes its own - 325 GB of them on the desktop stack, Dec 2026) and expired kept
folders whose jobs are done, keeps the rest and every job folder younger than 10 minutes; a worker's start sweeps; the cap (PRAYOGA_WORK_MAX_GB) refuses new QE
jobs and tells the administrators at 90 %; the live check and the nightly clean-up report it."""
import datetime
import json
import os
import time

import pytest

from prayoga_server.db import utcnow


def jobs(statuses):
    """Jobs with these statuses (id = the letter x 32)."""
    from prayoga_server import db
    from prayoga_server.models import Job, User
    with db.session_factory()() as s:
        u = s.query(User).filter_by(email="alice@example.org").one()
        for letter, st in statuses.items():
            s.add(Job(id=letter * 32, owner_id=u.id, product="dft", kind="dft.qe", status=st, time_limit_s=3600,
                      started_at=utcnow(), heartbeat_at=utcnow(), worker="qe-1"))
        s.commit()


def folder(root, name, mb=1, age_s=3600):
    """A folder of mb MB, last changed age_s seconds ago (older than the sweep's grace period unless asked)."""
    p = root / name
    p.mkdir(parents=True, exist_ok=True)
    (p / "big.dat").write_bytes(b"x" * int(mb * 1e6))
    t = time.time() - age_s
    os.utime(p, (t, t))
    return p


def test_the_sweep(client, alice, env, tmp_path):
    import prayoga_server.workdirs as WD
    from prayoga_server import db
    client.get("/api/me", headers=alice)
    jobs({"a": "running", "b": "queued", "c": "failed", "d": "succeeded", "e": "cancelled"})
    root = tmp_path / "work"
    for x in "abcde":
        folder(root, f"job_{x * 32}_tmp1")
    folder(root, f"job_{'f' * 32}_gone")                               # a job not in the database
    folder(root, "other")                                              # not a job's: left alone
    (root / "celerybeat-schedule").write_text("x")
    # kept folders: expired and done, expired but a job of it running, recent
    old = WD.keep("old", owner_job="c" * 32, why="a run in parts", days=1, work_root=str(root))
    busy = WD.keep("busy", owner_job="c" * 32, why="a run in parts", days=1, work_root=str(root))
    WD.touch(busy, "a" * 32)
    WD.keep("fresh", owner_job="d" * 32, why="a run in parts", days=30, work_root=str(root))
    for p in (old, busy):
        info = WD.read_info(p)
        info["last_used"] = time.time() - 3 * 86400
        with open(os.path.join(p, WD.KEPT_INFO), "w") as fh:
            json.dump(info, fh)
    with db.session_factory()() as s:
        dry = WD.sweep(s, str(root), dry_run=True)
        assert len(dry["removed"]) == 5 and (root / f"job_{'c' * 32}_tmp1").exists()
        out = WD.sweep(s, str(root))
    gone = {r["path"] for r in out["removed"]}
    assert gone == {f"job_{x * 32}_tmp{n}" for x, n in (("c", 1), ("d", 1), ("e", 1))} | {f"job_{'f' * 32}_gone",
                                                                                          "kept/old"}
    assert any("not in the database" in r["why"] for r in out["removed"])
    assert sorted(os.listdir(root)) == sorted(["job_" + "a" * 32 + "_tmp1", "job_" + "b" * 32 + "_tmp1", "other",
                                               "celerybeat-schedule", "kept", WD.USAGE_FILE])
    assert sorted(os.listdir(root / "kept")) == ["busy", "fresh"]
    kept = {k["path"]: k for k in out["kept"]}
    assert "running" in kept["kept/busy"]["why"] and kept["kept/fresh"]["until"]
    assert out["removed_gb"] == pytest.approx(0.004, abs=1e-3)                # 4 job folders of 1 MB
    u = out["usage"]
    assert u["gb"] == pytest.approx(0.003, abs=1e-3) and u["kept_gb"] == pytest.approx(0.0, abs=1e-4)
    assert WD.usage(str(root))["gb"] == u["gb"]                            # the cached measurement


def test_young_job_folders_are_kept(client, alice, env, tmp_path):
    """The grace period: a folder younger than 10 minutes stays, whether its job failed or is not (yet) in the
    database; an older one of the same kind goes."""
    import prayoga_server.workdirs as WD
    from prayoga_server import db
    client.get("/api/me", headers=alice)
    jobs({"7": "failed"})
    root = tmp_path / "work"
    folder(root, f"job_{'7' * 32}_young", age_s=60)
    folder(root, f"job_{'8' * 32}_young", age_s=WD.GRACE_S - 30)         # not in the database
    folder(root, f"job_{'7' * 32}_old", age_s=WD.GRACE_S + 30)
    with db.session_factory()() as s:
        out = WD.sweep(s, str(root))
    assert [r["path"] for r in out["removed"]] == [f"job_{'7' * 32}_old"]
    kept = {k["path"]: k["why"] for k in out["kept"]}
    assert kept[f"job_{'7' * 32}_young"] == "younger than 10 minutes (its job is failed)"
    assert kept[f"job_{'8' * 32}_young"] == "younger than 10 minutes (its job is not in the database)"
    assert (root / f"job_{'8' * 32}_young").is_dir()


def test_a_workers_start_sweeps(client, alice, env, tmp_path, monkeypatch):
    import threading
    import prayoga_server.workdirs as WD
    from prayoga_server import worker
    client.get("/api/me", headers=alice)
    done = threading.Event()
    monkeypatch.setattr(WD, "run_sweep", lambda dry_run=False: done.set())
    worker.close_jobs_of_previous_run()
    assert done.wait(5)


def test_the_cap(client, alice, admin, env, tmp_path):
    """Above PRAYOGA_WORK_MAX_GB new QE jobs are refused with the reason; at 90 % the administrators get one notice a
    day; the live check says it."""
    import prayoga_server.workdirs as WD
    from prayoga_server import db
    from prayoga_server.live_check import checks
    from prayoga_server.models import Notification
    client.get("/api/me", headers=alice)
    client.get("/api/me", headers=admin)
    root = tmp_path / "work"
    folder(root, "kept/run1", mb=9.5)
    env(PRAYOGA_WORK_MAX_GB="0.01", PRAYOGA_QE_AVAILABLE="true")
    with db.session_factory()() as s:
        out = WD.sweep(s)
        assert WD.full_message(out["usage"]) is None and out["usage"]["share"] == pytest.approx(0.95, abs=0.01)
        assert WD.notify_admins(s, out["usage"]) is True and WD.notify_admins(s, out["usage"]) is False
        assert s.query(Notification).filter(Notification.kind == "work_disk").count() == 1
    line = next(c for c in checks() if c[1] == "work folder")
    assert line[0] == "WARN" and "of 0.01 GB allowed" in line[2] and "kept folders 0.0095 GB" in line[2]
    folder(root, "kept/run2", mb=2)
    with db.session_factory()() as s:
        WD.sweep(s)
    from prayoga_server.products.dft import admit_qe
    from prayoga_server.models import User
    with db.session_factory()() as s, pytest.raises(ValueError, match="work disk is full"):
        admit_qe(s, s.query(User).filter_by(email="alice@example.org").one(), {"dft.qe_hours_month": 10,
                                                                               "dft.max_active": 1})
    assert next(c for c in checks() if c[1] == "work folder")[0] == "FAIL"


def test_the_nightly_cleanup_sweeps(client, alice, env, tmp_path):
    from prayoga_server.cleanup import run_cleanup
    client.get("/api/me", headers=alice)
    jobs({"9": "failed"})
    folder(tmp_path / "work", f"job_{'9' * 32}_x")
    rep = run_cleanup(notify=lambda *a: None)
    assert rep["work_removed"] == 1 and not (tmp_path / "work" / f"job_{'9' * 32}_x").exists()


def test_paths_are_reported_with_slashes(monkeypatch):
    """On Windows the report says kept/old, not kept\\old (217a2e4 on Windows)."""
    import ntpath
    import prayoga_server.workdirs as WD
    monkeypatch.setattr(WD.os, "sep", "\\")
    monkeypatch.setattr(WD.os.path, "relpath", ntpath.relpath)
    assert WD._rel("C:\\data\\work\\kept\\old", "C:\\data\\work") == "kept/old"
