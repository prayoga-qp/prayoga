# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Running one job: the context handed to a product's runner, and the job lifecycle in the database.

``execute_job(job_id)`` is what the Celery task calls (and what tests call directly). Cancel and the time
limit are cooperative: the runner calls ``ctx.check()``, which raises when the user pressed Cancel or the
job has run longer than its plan allows. The worker process also has Celery's hard time limit as a backstop.
"""
from __future__ import annotations

import logging
import os
import shutil
import socket
import tempfile
import threading
import time
import traceback
from typing import Optional, Union

from sqlalchemy.exc import DBAPIError, OperationalError

from . import examples as EX
from .db import session_factory, utcnow
from .entitlements import LimitError
from .models import Job, Project, StoredFile, User, audit, new_id
from .products import JOB_KINDS, load_products
from .storage import Storage, get_storage, object_key

PROGRESS_EVERY_S = 0.5            # database updates of progress are throttled to this interval
CANCEL_POLL_S = 1.0               # how often ctx.check() looks at the database for a cancel request
LOG_MAX_CHARS = 20_000
HEARTBEAT_S = 30.0                # a running job writes heartbeat_at this often (cleanup.STALE_HEARTBEAT_S closes it)


class JobCancelled(Exception):
    pass


class JobTimeLimit(Exception):
    pass


class JobContext:
    def __init__(self, job_id: str, owner_id: int, project_id: Optional[str], time_limit_s: int, storage: Storage,
                 factory, workdir: str):
        self.job_id, self.owner_id, self.project_id = job_id, owner_id, project_id
        self.time_limit_s, self.storage, self.factory, self.workdir = time_limit_s, storage, factory, workdir
        self.started = time.monotonic()
        self._last_progress = 0.0
        self._last_cancel_poll = 0.0
        self._cancelled = False
        self._log = []
        self.saved_files = []
        self.extra_cpu_seconds = 0.0      # CPU time of programs the runner started (e.g. pw.x under mpirun)

    # -- cancel and time limit -------------------------------------------------------------------------------
    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def cancelled(self) -> bool:
        now = time.monotonic()
        if not self._cancelled and now - self._last_cancel_poll >= CANCEL_POLL_S:
            self._last_cancel_poll = now
            try:
                with self.factory() as s:
                    self._cancelled = bool(s.query(Job.cancel_requested).filter(Job.id == self.job_id).scalar())
            except (DBAPIError, OperationalError) as exc:   # a dropped connection must not end a long job
                self.log(f"[WARN] cancel check skipped (database: {type(exc).__name__}); retried at the next poll")
        return self._cancelled

    def check(self) -> None:
        if self.elapsed() > self.time_limit_s:
            raise JobTimeLimit(f"Stopped: the job ran longer than your plan's time limit ({self.time_limit_s} s).")
        if self.cancelled():
            raise JobCancelled("Cancelled by the user.")

    # -- reporting --------------------------------------------------------------------------------------------
    def progress(self, fraction: float, message: str = "", metric: Optional[float] = None, force: bool = False):
        now = time.monotonic()
        if not force and now - self._last_progress < PROGRESS_EVERY_S:
            return
        self._last_progress = now
        try:
            with self.factory() as s:
                job = s.get(Job, self.job_id)
                if job is not None:
                    job.progress = float(max(0.0, min(1.0, fraction)))
                    if message:
                        job.message = clean_text(message)[:500]
                    if metric is not None:
                        job.metric = float(metric)
                    s.commit()
        except (DBAPIError, OperationalError) as exc:      # progress is informational: skip it, keep running
            self.log(f"[WARN] progress update skipped (database: {type(exc).__name__})")

    def publish(self, partial: dict) -> None:
        """Show an intermediate result (e.g. a quick preview) while the job is still running."""
        with self.factory() as s:
            job = s.get(Job, self.job_id)
            if job is not None:
                job.result = partial
                s.commit()

    def log(self, text: str) -> None:
        self._log.append(str(text))

    def log_text(self) -> str:
        text = "\n".join(self._log)
        return text if len(text) <= LOG_MAX_CHARS else "...\n" + text[-LOG_MAX_CHARS:]

    # -- files ------------------------------------------------------------------------------------------------
    def save_file(self, name: str, data: Union[bytes, str], content_type: str = "application/octet-stream") -> str:
        """Store a result file (bytes, or the path of a file in the work folder); returns its file id."""
        fid = new_id()
        key = object_key(self.owner_id, self.project_id, fid, name)
        if isinstance(data, bytes):
            self.storage.put_bytes(key, data, content_type)
            size = len(data)
        else:
            self.storage.put_file(key, data, content_type)
            size = os.path.getsize(data)
        with self.factory() as s:
            s.add(StoredFile(id=fid, owner_id=self.owner_id, project_id=self.project_id, job_id=self.job_id,
                             kind="result", name=name, key=key, size=size, content_type=content_type, status="ready"))
            s.commit()
        self.saved_files.append(fid)
        return fid

    def input_path(self, file_id: str) -> str:
        """Download a ready file the job may read (access.job_may_read: of a project where the job's starter may
        view) into the work folder; returns the local path."""
        from .access import job_may_read
        with self.factory() as s:
            f = s.get(StoredFile, file_id)
            if not job_may_read(s, self.owner_id, f):
                raise ValueError(f"file {file_id} not found")
            key, name = f.key, f.name
        path = os.path.join(self.workdir, "inputs", file_id, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not os.path.exists(path):
            self.storage.download_to(key, path)
        return path


def execute_job(job_id: str, factory=None, storage: Optional[Storage] = None, work_root: Optional[str] = None) -> str:
    """Run a queued job to the end; returns its final status. Never raises for a failing runner."""
    load_products()
    factory = factory or session_factory()
    storage = storage or get_storage()
    if work_root is None:
        from .config import get_settings
        work_root = get_settings().work_dir
    with factory() as s:
        job = s.get(Job, job_id)
        if job is None:
            return "missing"
        if job.status != "queued":
            return job.status
        if job.cancel_requested:
            job.status, job.finished_at, job.message = "cancelled", utcnow(), "Cancelled before it started."
            s.commit()
            return job.status
        kind = JOB_KINDS.get(job.kind)
        owner = s.get(User, job.owner_id)
        limits = EX.project_limits(s, owner, s.get(Project, job.project_id) if job.project_id else None)
        job.status, job.started_at, job.message = "running", utcnow(), "running"
        job.heartbeat_at, job.worker = job.started_at, worker_name()
        s.commit()
        params, owner_id, project_id, time_limit = dict(job.params or {}), job.owner_id, job.project_id, job.time_limit_s

    os.makedirs(work_root, exist_ok=True)
    workdir = tempfile.mkdtemp(prefix=f"job_{job_id}_", dir=work_root)
    ctx = JobContext(job_id, owner_id, project_id, time_limit, storage, factory, workdir)
    beat = _Heartbeat(factory, job_id, ctx)
    beat.start()
    cpu0 = time.process_time()
    status, result, error = "failed", None, ""
    try:
        if kind is None:
            raise ValueError(f"unknown job kind '{job.kind}'")
        result = kind.run(ctx, params, limits)
        status = "succeeded"
    except JobCancelled as exc:
        status, error = "cancelled", str(exc)
    except JobTimeLimit as exc:
        status, error = "failed", str(exc)
    except (ValueError, LimitError) as exc:
        status, error = "failed", str(exc)
        ctx.log(traceback.format_exc())
    except Exception as exc:  # noqa: BLE001  (a runner bug must not kill the worker)
        status, error = "failed", f"Internal error: {type(exc).__name__}: {exc}"
        ctx.log(traceback.format_exc())
    finally:
        beat.stop()
        cpu = time.process_time() - cpu0 + ctx.extra_cpu_seconds
        shutil.rmtree(workdir, ignore_errors=True)
        if os.path.exists(workdir):          # a file still open (a child program): the sweep removes it later
            logging.getLogger(__name__).warning("job %s: its work folder %s could not be removed now", job_id, workdir)

    result, error, log_text = clean_text(result), clean_text(error), clean_text(ctx.log_text())
    try:
        _finish(factory, job_id, status, cpu, result, error, log_text)
    except Exception as exc:  # noqa: BLE001  (the job must never stay "running" because its result cannot be saved)
        status = "failed"
        _finish(factory, job_id, status, cpu, None,
                clean_text(f"{error or 'The job finished'}, but its result could not be saved: {type(exc).__name__}")[:2000],
                log_text[-20000:])
    if kind is not None and kind.after is not None:
        try:
            kind.after(factory, job_id, status)
        except Exception:  # noqa: BLE001  (a follow-up must not change the job's own outcome)
            logging.getLogger(__name__).exception("after-hook of job %s (%s) failed", job_id, kind.key)
    return status


def worker_name() -> str:
    """The host running the job (a container's hostname): a worker that starts again on the same host closes the jobs
    it was running when it stopped (worker.py, worker_ready)."""
    return socket.gethostname()[:120]


class _Heartbeat:
    """Writes the running job's heartbeat_at every HEARTBEAT_S. When the row is no longer "running" (closed by the
    stale-job reaper or by hand), it asks the runner to stop, as a cancel does: programs started for a closed job do
    not keep writing progress into it."""

    def __init__(self, factory, job_id: str, ctx: "JobContext"):
        self.factory, self.job_id, self.ctx = factory, job_id, ctx
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"heartbeat-{job_id}", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop.wait(HEARTBEAT_S):
            try:
                with self.factory() as s:
                    n = s.query(Job).filter(Job.id == self.job_id, Job.status == "running") \
                        .update({Job.heartbeat_at: utcnow()}, synchronize_session=False)
                    s.commit()
                if n == 0:
                    self.ctx._cancelled = True
                    return
            except Exception:  # noqa: BLE001  (a database hiccup must not stop the job; the next beat tries again)
                pass


def clean_text(value):
    """Strings without NUL characters (PostgreSQL text and JSON cannot hold them; program output sometimes has them),
    in nested results too."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, dict):
        return {clean_text(k): clean_text(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean_text(v) for v in value]
    return value


def _finish(factory, job_id, status, cpu, result, error, log_text):
    with factory() as s:
        job = s.get(Job, job_id)
        job.status, job.finished_at, job.cpu_seconds = status, utcnow(), float(cpu)
        job.result, job.error, job.log = result, error, log_text
        job.progress = 1.0 if status == "succeeded" else job.progress
        job.message = {"succeeded": "done", "cancelled": "cancelled"}.get(status, "failed")
        if status == "failed":
            audit(s, None, "job.failed", job_id, kind=job.kind, error=error[:300])
        s.commit()
