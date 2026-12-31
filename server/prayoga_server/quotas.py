# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Usage of a user, and the checks of their limits before a project, an upload or a job is accepted."""
from __future__ import annotations

import datetime
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from .db import utcnow
from .entitlements import LimitError, at_most, user_limits
from .models import ACTIVE_JOB_STATUSES, Job, Project, StoredFile, User

MB = 1024 * 1024


class AccountError(PermissionError):
    """The account may not compute (pending approval or disabled)."""


def month_start(now: Optional[datetime.datetime] = None) -> datetime.datetime:
    now = now or utcnow()
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def day_start(now: Optional[datetime.datetime] = None) -> datetime.datetime:
    now = now or utcnow()
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def owned_files(user_id: int):
    """The files that count against a user's storage: those in the projects they own (whoever uploaded them or ran
    the job that made them - collaboration C3) and their own files outside any project. Submitted snapshots of an
    assignment (frozen projects) do not count: they are kept for the course (assignments A2)."""
    from sqlalchemy import and_, or_, select
    mine = select(Project.id).where(Project.owner_id == user_id, Project.frozen_at.is_(None))
    return or_(StoredFile.project_id.in_(mine), and_(StoredFile.project_id.is_(None), StoredFile.owner_id == user_id))


def storage_holder(db: Session, user: User, project: Optional[Project]) -> User:
    """Whose storage a file in ``project`` counts against: the project's owner (``user`` without a project)."""
    if project is None or project.owner_id == user.id:
        return user
    return db.get(User, project.owner_id) or user


def usage(db: Session, user: User, now: Optional[datetime.datetime] = None) -> dict:
    now = now or utcnow()
    files = db.query(func.count(StoredFile.id), func.coalesce(func.sum(StoredFile.size), 0)) \
        .filter(owned_files(user.id)).one()
    from sqlalchemy import or_, select
    live = or_(Job.project_id.is_(None),                 # the copies of jobs in a submitted snapshot do not count
               Job.project_id.notin_(select(Project.id).where(Project.frozen_at.isnot(None))))
    cpu = db.query(func.coalesce(func.sum(Job.cpu_seconds), 0.0)) \
        .filter(Job.owner_id == user.id, Job.created_at >= month_start(now), live).scalar()
    return {
        # illustrative projects (settings.example) do not count: one per example, see examples.py; nor do the
        # submitted snapshots of assignments
        "projects": sum(1 for (st,) in db.query(Project.settings).filter(Project.owner_id == user.id,
                                                                         Project.frozen_at.is_(None)).all()
                        if not (isinstance(st, dict) and st.get("example"))),
        # every project the user owns (the admin user page shows both: the plan counts only "projects")
        "projects_owned": db.query(func.count(Project.id)).filter(Project.owner_id == user.id).scalar(),
        "files": int(files[0]),
        "storage_mb": round(int(files[1]) / MB, 3),
        "jobs_active": db.query(func.count(Job.id)).filter(Job.owner_id == user.id,
                                                          Job.status.in_(ACTIVE_JOB_STATUSES)).scalar(),
        "jobs_today": db.query(func.count(Job.id)).filter(Job.owner_id == user.id,
                                                         Job.created_at >= day_start(now), live).scalar(),
        "cpu_hours_month": round(float(cpu) / 3600.0, 4),
    }


def check_account(user: User) -> None:
    if user.status == "pending":
        raise AccountError("Your account is waiting for approval by an administrator.")
    if user.status == "disabled":
        from .config import get_settings
        raise AccountError(f"Your account is disabled. Contact {get_settings().support_email}.")


def check_new_project(db: Session, user: User) -> None:
    check_account(user)
    limits, use = user_limits(user), usage(db, user)
    at_most(limits, "storage.max_projects", use["projects"] + 1, "Projects")


# what an upload is for -> (the on/off limit it needs, the size limit that replaces storage.max_upload_mb)
UPLOAD_PURPOSES = {"wannier_import": ("wannier.import", "wannier.max_import_mb")}


def check_upload(db: Session, user: User, size: int, purpose: Optional[str] = None,
                 project: Optional[Project] = None) -> None:
    """An upload by ``user`` into ``project``: the size of one file and what it is for follow the uploader's plan;
    the number of files and the total storage, the plan of the project's owner (whose storage it counts against)."""
    check_account(user)
    if size <= 0:
        raise ValueError("file size must be positive")
    limits = user_limits(user)
    holder = storage_holder(db, user, project)
    hl, use = user_limits(holder), usage(db, holder)
    whose = "your" if holder.id == user.id else f"the project owner's ({holder.name or 'the owner'})"
    size_mb = size / MB
    cap_key = "storage.max_upload_mb"
    if purpose:
        if purpose not in UPLOAD_PURPOSES:
            raise ValueError(f"purpose: one of {', '.join(UPLOAD_PURPOSES)}")
        need, cap_key = UPLOAD_PURPOSES[purpose]
        if not limits.get(need):
            raise LimitError("Importing a Wannier run is not included in your plan.", need, False, True)
    if size_mb > limits[cap_key]:
        raise LimitError(f"This file is {size_mb:.1f} MB; your plan allows uploads up to "
                         f"{limits[cap_key]} MB.", cap_key, limits[cap_key], round(size_mb, 1))
    at_most(hl, "storage.max_files", use["files"] + 1, "Files" if holder.id == user.id else "The project owner's files")
    total = use["storage_mb"] + size_mb
    if total > hl["storage.max_total_mb"]:
        raise LimitError(f"This upload would bring {whose} storage to {total:.1f} MB; the plan allows "
                         f"{hl['storage.max_total_mb']} MB. Delete old files or projects first.",
                         "storage.max_total_mb", hl["storage.max_total_mb"], round(total, 1))
    from .group_plans import check_pool
    check_pool(db, holder, project, add_mb=size_mb)     # the group's pool (G8)


def check_new_job(db: Session, user: User, project: Optional[Project] = None) -> dict:
    """Platform limits for a new job (and the pool of the group it counts against: G8); returns the user's limits
    (for the product's own check)."""
    check_account(user)
    limits, use = user_limits(user), usage(db, user)
    at_most(limits, "platform.max_concurrent_jobs", use["jobs_active"] + 1, "Jobs running or queued at once")
    at_most(limits, "platform.max_jobs_per_day", use["jobs_today"] + 1, "Jobs today")
    if use["cpu_hours_month"] >= limits["platform.cpu_hours_per_month"]:
        raise LimitError(f"You have used your compute budget for this month "
                         f"({limits['platform.cpu_hours_per_month']} CPU-h).", "platform.cpu_hours_per_month",
                         limits["platform.cpu_hours_per_month"], use["cpu_hours_month"])
    from .group_plans import check_pool
    check_pool(db, user, project, new_job=True)
    return limits


def retention_days(limits: dict, kind: str) -> int:
    """Uploads are kept for the input retention; results - and copies of results, such as a DFT run's files imported
    into SKFitter - for the result retention."""
    return int(limits["storage.result_retention_days" if kind in ("result", "copy") else "storage.input_retention_days"])


def expires_at(f: StoredFile, limits: dict) -> datetime.datetime:
    days = retention_days(limits, f.kind)
    if f.kind == "result" and f.name.endswith("_qe_density.zip"):   # a DFT run's charge density: its own, shorter time
        days = min(days, int(limits.get("dft.density_retention_days") or days))
    return f.created_at + datetime.timedelta(days=days)
