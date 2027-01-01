# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Celery application: the job task, two queues (normal, high) and the nightly clean-up.

Start a worker (both queues, high first) and the scheduler:

    celery -A prayoga_server.worker worker -Q high,normal --concurrency 2 --loglevel info
    celery -A prayoga_server.worker beat --loglevel info
"""
from __future__ import annotations

from celery import Celery
from celery.schedules import crontab
from celery.signals import task_failure, worker_process_shutdown, worker_ready

from .config import get_settings

settings = get_settings()

app = Celery("prayoga", broker=settings.redis_url)
app.conf.update(
    task_default_queue="normal",
    task_acks_late=True,                    # a job whose worker dies is not lost silently
    task_reject_on_worker_lost=False,
    worker_prefetch_multiplier=1,           # one job at a time per worker process
    worker_max_tasks_per_child=20,          # recycle processes (memory of large DFT runs)
    task_always_eager=settings.celery_eager,
    task_eager_propagates=True,
    broker_connection_retry_on_startup=True,
    timezone="Asia/Kolkata",
    beat_schedule={
        "nightly-cleanup": {"task": "prayoga.cleanup", "schedule": crontab(hour=2, minute=0)},
        "reap-stale-jobs": {"task": "prayoga.reap_stale_jobs", "schedule": 60.0},
        "class-reminders": {"task": "prayoga.class_reminders", "schedule": 600.0},   # due in 24 h / 1 h
        "sweep-work": {"task": "prayoga.sweep_work", "schedule": 600.0},     # folders of jobs that died (workdirs)
    },
)

HARD_LIMIT_MARGIN_S = 60                    # the process is killed this long after the job's own time limit


@app.task(name="prayoga.run_job")
def run_job(job_id: str) -> str:
    from .jobs import execute_job
    from .threads import job_threads
    with job_threads():                      # eager mode (jobs in the API's threads): PRAYOGA_EAGER_JOB_THREADS
        return execute_job(job_id)


@app.task(name="prayoga.class_reminders")
def class_reminders() -> int:
    """Due-date reminders (24 h and 1 h before) to students who have not submitted; their e-mails."""
    from .class_notices import remind
    from .cleanup import send_email
    from .db import session_factory
    with session_factory()() as db:
        mails = remind(db)
    for to, subject, body in mails:
        send_email(to, subject, body)
    from .live_check import beat_heartbeat
    beat_heartbeat()                     # the live check reads it: beat runs (every 600 s)
    return len(mails)


@app.task(name="prayoga.send_emails")
def send_emails(mails: list) -> int:
    """Class notices by e-mail: [(address, subject, text)]; the number sent."""
    from .cleanup import send_email
    return sum(1 for to, subject, body in mails if send_email(to, subject, body))


@app.task(name="prayoga.cleanup")
def cleanup() -> dict:
    from .cleanup import run_cleanup
    return run_cleanup()


@app.task(name="prayoga.reap_stale_jobs")
def reap() -> int:
    from .cleanup import reap_stale_jobs
    from .db import session_factory
    with session_factory()() as db:
        return reap_stale_jobs(db)


@app.task(name="prayoga.sweep_work")
def sweep_work() -> dict:
    """The work folder: folders of jobs that are not queued or running (their worker died before removing them),
    expired kept folders, how full it is (workdirs.py)."""
    from .workdirs import run_sweep
    out = run_sweep()
    return {k: out[k] for k in ("removed_gb",)} | {"removed": len(out["removed"]), "gb": out["usage"]["gb"]}


# COMPAT(prayog): jobs and beat entries queued under the names from before the PRAYOGA rename, one release
app.task(name="prayog.run_job")(run_job.run)   # COMPAT(prayog)
app.task(name="prayog.cleanup")(cleanup.run)   # COMPAT(prayog)
app.task(name="prayog.reap_stale_jobs")(reap.run)   # COMPAT(prayog)


@worker_ready.connect
def close_jobs_of_previous_run(**_kw) -> None:
    """A worker starting on a host that ran jobs before (a restarted container keeps its hostname) closes those jobs
    at once: they died with the old process. Jobs of a worker that came back under another name (a recreated
    container) are closed by the reaper when their heartbeat stops."""
    from .cleanup import reap_stale_jobs
    from .db import session_factory
    from .jobs import worker_name
    try:
        with session_factory()() as db:
            reap_stale_jobs(db, worker=worker_name())
    except Exception:  # noqa: BLE001  (the worker must start even when the database is not reachable yet)
        return
    import threading                       # then the folders those jobs (and any other dead job) left: in the
    from .workdirs import run_sweep        # background, removing hundreds of GB takes a while

    def _sweep():
        try:
            run_sweep()
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=_sweep, name="sweep-work", daemon=True).start()


def close_killed_job(job_id: str, exception) -> bool:
    """A job whose worker process was killed (Celery's WorkerLostError: signal 9 - most often the system stopping a
    process that ran out of memory) is closed at once with that reason, instead of waiting for its heartbeat to go
    stale. Returns whether a running job was closed."""
    from .cleanup import OUT_OF_MEMORY_HINT
    from .db import session_factory, utcnow
    from .models import Job
    sig = "signal 9" if "signal 9" in str(exception) or "SIGKILL" in str(exception) else "a crash"
    with session_factory()() as s:
        n = s.query(Job).filter(Job.id == job_id, Job.status == "running").update(
            {Job.status: "failed", Job.finished_at: utcnow(), Job.message: "failed",
             Job.error: f"Stopped: its worker process was killed ({sig}) - most often {OUT_OF_MEMORY_HINT}"},
            synchronize_session=False)
        s.commit()
    return bool(n)


@task_failure.connect
def _on_task_failure(sender=None, exception=None, args=None, **_kw) -> None:
    if getattr(sender, "name", None) != "prayoga.run_job" or not args:
        return
    if type(exception).__name__ not in ("WorkerLostError", "Terminated"):
        return                                   # failures inside a job are recorded by the job itself
    try:
        close_killed_job(str(args[0]), exception)
    except Exception:  # noqa: BLE001  (the reaper closes it later)
        pass


def enqueue(job) -> None:
    """Send a job to its queue with a hard time limit a little above the plan's limit."""
    run_job.apply_async(args=[job.id], queue=job.queue, time_limit=int(job.time_limit_s) + HARD_LIMIT_MARGIN_S)


@worker_process_shutdown.connect
def stop_the_wannierberri_driver(**_kw) -> None:
    """A worker child that exits (recycled after worker_max_tasks_per_child, or the worker stopping) stops its
    prayoga-wb driver first, with the systems it kept (engines/wbclient.py; atexit does the same for other exits)."""
    try:
        from prayoga_properties.engines import wbclient
        wbclient.shutdown()
    except Exception:  # noqa: BLE001
        pass
