# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Retention and housekeeping, run every night by Celery beat (``prayoga.cleanup``) or by hand:

    python -m prayoga_server.cleanup [--dry-run]

1. Files older than their owner's retention (``storage.input_retention_days`` for uploads,
   ``storage.result_retention_days`` for results) are deleted. Retention follows the owner's *current*
   plan, so an upgrade immediately keeps files longer. The files of submitted assignment snapshots (frozen projects)
   are kept: they go with the assignment or the snapshot; so are copies of illustrative projects hidden from their
   owner by the block of classes (no warning either).
2. Owners get one notice (in the app, and by e-mail when SMTP is configured) ``expiry_warning_days`` before
   their files are deleted.
3. Uploads that were started but never completed are removed after ``pending_upload_ttl_hours``.
4. Jobs left "running" by a worker that died are marked failed (also every few minutes: ``reap_stale_jobs``).
5. The work folder: folders of jobs that are not queued or running and expired kept folders are removed (also every
   10 minutes and at each worker's start: ``workdirs.sweep``).
"""
from __future__ import annotations

import argparse
import datetime
import logging
import smtplib
from collections import defaultdict
from email.message import EmailMessage
from typing import Optional

from .config import get_settings
from .db import session_factory, utcnow
from .entitlements import user_limits
from .models import Job, Notification, Project, StoredFile, User, audit
from .quotas import expires_at
from .storage import Storage, get_storage

log = logging.getLogger("prayoga.cleanup")
STALE_MARGIN_S = 300


def send_email(to: str, subject: str, body: str) -> bool:
    s = get_settings()
    if not s.smtp_host or not to:
        return False
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.smtp_from, to, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
            smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password or "")
            smtp.send_message(msg)
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("e-mail to %s failed: %s", to, exc)
        return False


OUT_OF_MEMORY_HINT = ("the job running out of memory (the system stops the process). Run it again; if it stops "
                      "again, ask for less (a coarser k-mesh, fewer energies, symmetrisation on) or give the worker "
                      "more memory (WORKER_MEMORY).")
STALE_HEARTBEAT_S = 300          # a running job without a heartbeat (jobs.HEARTBEAT_S) for this long: its worker stopped


def reap_stale_jobs(db, now: Optional[datetime.datetime] = None, worker: Optional[str] = None) -> int:
    """Close running jobs that cannot finish: past their time limit, without a heartbeat for STALE_HEARTBEAT_S (their
    worker was restarted, recreated or crashed), or - with worker= - those of a worker host that has just started
    again (whatever it was running died with it). Returns how many were closed."""
    now = now or utcnow()
    n = 0
    for job in db.query(Job).filter(Job.status == "running").all():
        limit = datetime.timedelta(seconds=int(job.time_limit_s) + STALE_MARGIN_S)
        if worker and job.worker == worker:
            why = "Stopped: its worker was restarted while it ran. Run it again."
        elif job.heartbeat_at is not None and now - job.heartbeat_at > datetime.timedelta(seconds=STALE_HEARTBEAT_S):
            why = (f"Stopped: its worker stopped (no sign of life for {int((now - job.heartbeat_at).total_seconds() // 60)} "
                   f"min) - a restart or a crash, most often {OUT_OF_MEMORY_HINT}")
        elif job.started_at is not None and now - job.started_at > limit:
            why = "Stopped: the job exceeded its time limit or its worker stopped."
        else:
            continue
        job.status, job.finished_at = "failed", now
        job.error = job.error or why
        job.message = "failed"
        n += 1
    db.commit()
    return n


def run_cleanup(factory=None, storage: Optional[Storage] = None, now: Optional[datetime.datetime] = None,
                dry_run: bool = False, notify=send_email) -> dict:
    settings = get_settings()
    factory = factory or session_factory()
    storage = storage or get_storage()
    now = now or utcnow()
    warn_before = datetime.timedelta(days=settings.expiry_warning_days)
    report = {"deleted_files": 0, "deleted_mb": 0.0, "stale_uploads": 0, "warned_users": 0, "stale_jobs": 0,
              "dry_run": dry_run}

    with factory() as db:
        users = {u.id: u for u in db.query(User).all()}
        limits = {uid: user_limits(u) for uid, u in users.items()}
        projects = {p.id: p.name for p in db.query(Project.id, Project.name).all()}
        holders = dict(db.query(Project.id, Project.owner_id).all())   # retention: the project owner's plan (C3)
        # submitted snapshots of assignments are kept until the assignment (or the snapshot) is deleted; so are the
        # copies of illustrative projects hidden from a student by the block of classes (they come back unchanged)
        frozen = {pid for (pid,) in db.query(Project.id).filter(Project.frozen_at.isnot(None)).all()}
        from .classes import hides_example
        for pid, ex, owner in db.query(Project.id, Project.example_id, Project.owner_id).filter(
                Project.example_id.isnot(None)).all():
            if owner in users and hides_example(db, users[owner], ex):
                frozen.add(pid)
        to_warn = defaultdict(list)

        for f in db.query(StoredFile).all():
            if f.status == "pending":
                if now - f.created_at > datetime.timedelta(hours=settings.pending_upload_ttl_hours):
                    report["stale_uploads"] += 1
                    if not dry_run:
                        storage.delete(f.key)
                        db.delete(f)
                continue
            if f.project_id in frozen:
                continue
            holder = holders.get(f.project_id, f.owner_id) if f.project_id else f.owner_id
            exp = expires_at(f, limits[holder])
            if exp <= now:
                report["deleted_files"] += 1
                report["deleted_mb"] += f.size / (1024 * 1024)
                if not dry_run:
                    storage.delete(f.key)
                    audit(db, None, "file.expired", f.id, name=f.name, owner=f.owner_id, size=f.size)
                    db.delete(f)
            elif exp - now <= warn_before and f.warned_at is None:
                to_warn[holder].append((f, exp))

        for uid, items in to_warn.items():
            report["warned_users"] += 1
            if dry_run:
                continue
            first = min(exp for _, exp in items)
            lines = [f"- {f.name} (project: {projects.get(f.project_id, '-')}), deleted after {exp:%d %b %Y}"
                     for f, exp in sorted(items, key=lambda t: t[1])]
            title = f"{len(items)} file(s) will be deleted from {first:%d %b %Y}"
            body = ("These files in PRAYOGA reach the end of your plan's retention period:\n\n" + "\n".join(lines) +
                    "\n\nDownload anything you want to keep (Projects > Download as zip) before then.")
            db.add(Notification(user_id=uid, kind="expiry_warning", title=title, body=body))
            for f, _ in items:
                f.warned_at = now
            notify(users[uid].email, "PRAYOGA: " + title, body)

        if not dry_run:
            report["stale_jobs"] = reap_stale_jobs(db, now)
        try:
            from .workdirs import notify_admins, sweep
            w = sweep(db, dry_run=dry_run)
            report["work_removed"], report["work_removed_gb"] = len(w["removed"]), w["removed_gb"]
            report["work_gb"] = w["usage"]["gb"]
            if not dry_run:
                notify_admins(db, w["usage"])
        except Exception as exc:  # noqa: BLE001  (the retention clean-up must not stop on the work folder)
            log.warning("work folder sweep failed: %s", exc)
        if not dry_run:
            audit(db, None, "cleanup.run", "", **{k: v for k, v in report.items() if k != "dry_run"})
        db.commit()
    report["deleted_mb"] = round(report["deleted_mb"], 3)
    log.info("clean-up: %s", report)
    return report


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="PRAYOGA retention clean-up")
    p.add_argument("--dry-run", action="store_true", help="report what would be deleted, change nothing")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    print(run_cleanup(dry_run=args.dry_run))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
