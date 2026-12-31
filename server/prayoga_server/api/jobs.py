# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Jobs: submit (limits checked first), list, status, cancel, live progress (Server-Sent Events)."""
from __future__ import annotations

import asyncio
import json
from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from .. import access as A
from .. import examples as EX
from ..auth import current_user
from ..db import get_db, session_factory
from ..models import ACTIVE_JOB_STATUSES, Job, Project, User, audit
from ..products import JOB_KINDS
from ..quotas import check_new_job
from . import serialize as S

router = APIRouter(tags=["jobs"])

_dispatch: Optional[Callable[[Job], None]] = None


def set_dispatcher(fn: Optional[Callable[[Job], None]]) -> None:
    """How queued jobs are sent to the workers (default: Celery). Tests replace it."""
    global _dispatch
    _dispatch = fn


def dispatch(job: Job) -> None:
    if _dispatch is not None:
        return _dispatch(job)
    from ..worker import enqueue
    enqueue(job)


class JobIn(BaseModel):
    kind: str
    project_id: Optional[str] = None
    params: dict = {}


@router.post("/jobs", status_code=201)
def submit_job(body: JobIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    kind = JOB_KINDS.get(body.kind)
    if kind is None:
        raise HTTPException(422, f"unknown job kind '{body.kind}'")
    project = None
    if body.project_id:
        project = A.project_for(db, user, body.project_id, "run")
        if project.product != kind.product:
            raise HTTPException(422, f"this project is a {project.product} project")
    elif kind.needs_project:
        raise HTTPException(422, "this job needs a project")
    job = queue_job(db, user, kind, project, dict(body.params or {}))
    return S.job(job, full=True)


def queue_job(db: Session, user: User, kind, project, params: dict) -> Job:
    """Check and queue one job (the platform's and the product's limits first). Raises ValueError / LimitError /
    AccountError for a refused job, HTTPException 503 when the queue cannot be reached. Used by POST /jobs and by
    follow-up jobs (a Properties recipe's next part)."""
    limits = check_new_job(db, user, project)             # LimitError / AccountError -> handlers in main.py
    limits = EX.project_limits(db, user, project, limits)  # an example with Advanced resources: boosted
    if kind.prepare is not None:
        params = kind.prepare(db, user, project, params)  # ValueError
    params = kind.check(params, limits)                   # ValueError / LimitError
    if kind.admit is not None:
        kind.admit(db, user, limits)                      # e.g. one Quantum ESPRESSO job at a time per user
    job = Job(owner_id=user.id, project_id=project.id if project else None, product=kind.product, kind=kind.key,
              params=params, queue=(kind.route(params) if kind.route else None) or kind.queue or limits["platform.queue"],
              time_limit_s=int(limits["platform.job_time_limit_s"]))
    db.add(job)
    db.flush()                                            # the job's id, for the audit entry (it was empty before)
    audit(db, user.id, "job.submitted", job.id, kind=kind.key)
    db.commit()
    try:
        dispatch(job)
    except Exception as exc:  # noqa: BLE001  (queue unreachable: do not leave a phantom job counting against limits)
        job.status, job.error, job.message = "failed", f"Could not queue the job: {exc}", "failed"
        db.commit()
        raise HTTPException(503, "The job queue is not available right now. Please try again shortly.") from None
    db.refresh(job)
    return job


@router.get("/jobs")
def list_jobs(active: bool = False, limit: int = 50, user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = db.query(Job).filter(Job.owner_id == user.id)
    from ..classes import hidden_copy_filter
    hide = hidden_copy_filter(db, user)               # jobs of copies of illustrative projects hidden from a student
    if hide is not None:
        from sqlalchemy import or_, select
        q = q.filter(or_(Job.project_id.is_(None), Job.project_id.in_(select(Project.id).where(hide))))
    if active:
        q = q.filter(Job.status.in_(ACTIVE_JOB_STATUSES))
    return [S.job(j) for j in q.order_by(Job.created_at.desc()).limit(max(1, min(limit, 200))).all()]


@router.get("/jobs/{job_id}")
def get_job(job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return S.job(A.job_for(db, user, job_id, "view"), full=True)


@router.post("/jobs/{job_id}/figures")
def make_figures(job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """"Make figures" on a finished run from before the figures: drawn from its stored results as the run would have
    drawn them, saved in its project, recorded as the run's figures_file (then "Download figures"). 422 when the run
    has them already or its stored results do not allow them."""
    from .. import figures as FIG
    A.job_for(db, user, job_id, "run")                     # the figures are saved in the run's project
    db.close()                                           # the figures are drawn with sessions of their own
    fid = FIG.make_for_job(job_id)                       # ValueError -> 422
    with session_factory()() as s:
        audit(s, user.id, "job.figures", job_id, file=fid)
        s.commit()
        return S.job(s.get(Job, job_id), full=True)


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    j = A.job_for(db, user, job_id, "cancel")
    if j.status in ACTIVE_JOB_STATUSES:
        j.cancel_requested = True
        if j.status == "queued":                         # not started: cancel at once (the worker skips it)
            j.status, j.message = "cancelled", "Cancelled before it started."
        audit(db, user.id, "job.cancel", j.id)
        db.commit()
    return S.job(j)


def _snapshot(job_id: str) -> Optional[dict]:
    with session_factory()() as s:
        j = s.get(Job, job_id)
        return None if j is None else S.job(j)


@router.get("/jobs/{job_id}/events")
async def job_events(job_id: str, request: Request, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    """Server-Sent Events: a ``job`` event whenever status/progress/message changes; ends when the job ends.
    (Send the Authorization header - with fetch() streaming, not EventSource.)"""
    A.job_for(db, user, job_id, "view")
    db.close()

    async def stream():
        last = None
        idle = 0
        while True:
            if await request.is_disconnected():
                return
            snap = await run_in_threadpool(_snapshot, job_id)
            if snap is None:
                return
            key = (snap["status"], snap["progress"], snap["message"], snap["metric"], snap.get("queue_position"))
            if key != last:
                last, idle = key, 0
                yield f"event: job\ndata: {json.dumps(snap)}\n\n"
            else:
                idle += 1
                if idle % 30 == 0:
                    yield ": keep-alive\n\n"
            if snap["status"] not in ACTIVE_JOB_STATUSES:
                return
            await asyncio.sleep(0.5)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
