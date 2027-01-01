# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The workers' work folder (``work_dir``): what is in it, what may go, and how full it is (1.0.x, 29 Dec 2026).

- **A job's folder** (``job_<id>_*``, jobs.execute_job) is removed when its job ends. A worker process that is killed
  (out of memory, the hard time limit, a container restart or crash) never gets there, so ``sweep`` removes every job
  folder whose job is no longer queued or running - at each worker's start, every 10 minutes (beat) and in the nightly
  clean-up. (On the desktop stack 14 such folders of failed jobs held ~325 GB, Oct-Dec 2026.) A job folder younger
  than ``GRACE_S`` (10 minutes) is never removed, whatever its job's status: defence in depth. Today the order already
  makes a sweep safe (execute_job commits ``running`` before it makes the folder, and removes the folder before the
  final status), but a later retry or job kind could break that.
- **A kept folder** (``kept/<name>``) outlives its job on purpose: work that a later job continues (e.g. a run in
  resumable parts). ``keep()`` makes one with ``KEPT.json`` - which job made it, why, when it was last used and for how
  many days it is kept after that; ``touch()`` marks a use; ``release()`` removes it when its work is done. ``sweep``
  removes one only when it has expired and no job that uses it (``jobs`` in KEPT.json) is queued or running.
- **How full:** ``usage()`` adds up the folder (cached in ``.usage.json`` by each sweep). With ``work_max_gb`` set, new
  QE jobs are refused above it and administrators get a notice at 90 %. The free space the containers report
  (statvfs) is shown too, but inside Docker Desktop it is the virtual disk's, not the host drive's.

Nothing else is kept in the work folder: kept charge densities, region files and a run's results are stored files
(``files``), which the retention clean-up handles.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import time
from typing import Optional

JOB_DIR = re.compile(r"^job_([0-9a-f]{32})_")
KEPT_DIR = "kept"
KEPT_INFO = "KEPT.json"
USAGE_FILE = ".usage.json"
WARN_SHARE = 0.9                       # administrators are told at this share of work_max_gb
GRACE_S = 600                          # a job folder younger than this (its mtime) is never removed
SKIP = {USAGE_FILE, "celerybeat-schedule", "celerybeat-schedule.db", KEPT_DIR}


def _root(work_root: Optional[str] = None) -> str:
    if work_root is None:
        from .config import get_settings
        work_root = get_settings().work_dir
    return work_root


def _now() -> float:
    return time.time()


def dir_size(path: str) -> int:
    total = 0
    for root, dirs, files in os.walk(path, onerror=lambda e: None):
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return total


# ---------------------------------------------------------------------------------------------- kept folders
def keep(name: str, *, owner_job: str, why: str, days: float, work_root: Optional[str] = None) -> str:
    """A kept folder (made, or found again for the same name): its path. ``days``: kept that long after its last
    use."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", name):
        raise ValueError(f"a kept folder's name: {name!r}")
    path = os.path.join(_root(work_root), KEPT_DIR, name)
    os.makedirs(path, exist_ok=True)
    info = read_info(path) or {"name": name, "owner_job": owner_job, "why": why,
                               "created": datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds"), "jobs": []}
    info["keep_days"] = float(days)
    return _touch(path, info, owner_job)


def read_info(path: str) -> Optional[dict]:
    p = os.path.join(path, KEPT_INFO)
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _touch(path: str, info: dict, job_id: Optional[str]) -> str:
    info["last_used"] = _now()
    if job_id and job_id not in info.setdefault("jobs", []):
        info["jobs"].append(job_id)
    tmp = os.path.join(path, KEPT_INFO + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(info, fh, indent=1)
    os.replace(tmp, os.path.join(path, KEPT_INFO))
    return path


def touch(path: str, job_id: Optional[str] = None) -> None:
    """A job uses the kept folder now (it is kept ``keep_days`` from now)."""
    info = read_info(path) or {"name": os.path.basename(path), "jobs": [], "keep_days": 30.0}
    _touch(path, info, job_id)


def release(path: str) -> None:
    """The kept folder's work is done: remove it."""
    shutil.rmtree(path, ignore_errors=True)


# ---------------------------------------------------------------------------------------------- the sweep
def _rel(path: str, root: str) -> str:
    """A path relative to the work root, with / on every system (the report and the logs read the same on Windows)."""
    return os.path.relpath(path, root).replace(os.sep, "/")


def sweep(db, work_root: Optional[str] = None, *, dry_run: bool = False) -> dict:
    """Remove job folders whose job is not queued or running (or unknown) and kept folders that expired with no job
    of theirs active; measure the folder. {"removed": [{"path", "gb", "why"}], "removed_gb", "kept": [...],
    "usage": usage()}."""
    from .models import ACTIVE_JOB_STATUSES, Job
    root = _root(work_root)
    out = {"removed": [], "removed_gb": 0.0, "kept": [], "dry_run": dry_run}
    if not os.path.isdir(root):
        out["usage"] = usage(root, measure=False)
        return out
    entries = [e for e in os.listdir(root) if e not in SKIP]
    ids = {m.group(1) for e in entries for m in [JOB_DIR.match(e)] if m}
    kept_root = os.path.join(root, KEPT_DIR)
    kept = [os.path.join(kept_root, d) for d in (os.listdir(kept_root) if os.path.isdir(kept_root) else [])]
    infos = {p: read_info(p) for p in kept}
    for i in infos.values():
        ids |= set((i or {}).get("jobs") or [])
    status = dict(db.query(Job.id, Job.status).filter(Job.id.in_(ids)).all()) if ids else {}

    def drop(path, why):
        gb = dir_size(path) / 1e9
        out["removed"].append({"path": _rel(path, root), "gb": round(gb, 3), "why": why})
        out["removed_gb"] += gb
        if not dry_run:
            shutil.rmtree(path, ignore_errors=True)

    now = _now()
    for e in entries:
        m = JOB_DIR.match(e)
        path = os.path.join(root, e)
        if not m or not os.path.isdir(path):
            continue
        st = status.get(m.group(1))
        if st in ACTIVE_JOB_STATUSES:
            continue
        if now - os.path.getmtime(path) < GRACE_S:
            out["kept"].append({"path": _rel(path, root), "why": f"younger than {GRACE_S // 60} minutes (its job is "
                                                                 f"{st or 'not in the database'})"})
            continue
        drop(path, f"its job is {st}" if st else "its job is not in the database")
    for path, info in infos.items():
        if not os.path.isdir(path):
            continue
        info = info or {}
        jobs = info.get("jobs") or []
        last = float(info.get("last_used") or os.path.getmtime(path))
        days = float(info.get("keep_days") or 30.0)
        if any(status.get(j) in ACTIVE_JOB_STATUSES for j in jobs):
            out["kept"].append({"path": _rel(path, root), "why": "a job of it is queued or running"})
            continue
        if now - last > days * 86400:
            drop(path, f"kept {days:g} days after its last use ({info.get('why') or 'no reason recorded'})")
        else:
            out["kept"].append({"path": _rel(path, root), "why": info.get("why"),
                                "until": datetime.datetime.fromtimestamp(last + days * 86400, datetime.timezone.utc).replace(tzinfo=None).isoformat(timespec="minutes")})
    out["removed_gb"] = round(out["removed_gb"], 3)
    out["usage"] = usage(root, measure=True, save=not dry_run)
    return out


# ---------------------------------------------------------------------------------------------- how full
def usage(work_root: Optional[str] = None, *, measure: bool = False, save: bool = False) -> dict:
    """{"gb" (the folder's contents), "kept_gb", "jobs_gb", "cap_gb" (work_max_gb, 0: none), "share" (of the cap),
    "free_gb", "total_gb" (statvfs: inside Docker Desktop the virtual disk's), "measured_at"} - measured now, or the
    last sweep's numbers."""
    from .config import get_settings
    root = _root(work_root)
    cap = float(get_settings().work_max_gb or 0.0)
    cached = os.path.join(root, USAGE_FILE)
    rec = None
    if not measure:
        try:
            with open(cached, encoding="utf-8") as fh:
                rec = json.load(fh)
        except (OSError, ValueError):
            rec = None
    if rec is None and not measure:                    # not measured yet: the next sweep does it
        rec = {"gb": 0.0, "kept_gb": 0.0, "jobs_gb": 0.0, "measured_at": None}
    if rec is None:
        kept = dir_size(os.path.join(root, KEPT_DIR)) if os.path.isdir(os.path.join(root, KEPT_DIR)) else 0
        total = dir_size(root) if os.path.isdir(root) else 0
        rec = {"gb": round(total / 1e9, 4), "kept_gb": round(kept / 1e9, 4), "jobs_gb": round((total - kept) / 1e9, 4),
               "measured_at": datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")}
        if save and os.path.isdir(root):
            try:
                with open(cached + ".tmp", "w", encoding="utf-8") as fh:
                    json.dump(rec, fh)
                os.replace(cached + ".tmp", cached)
            except OSError:
                pass
    try:
        du = shutil.disk_usage(root if os.path.isdir(root) else os.path.dirname(os.path.abspath(root)) or ".")
        rec.update(free_gb=round(du.free / 1e9, 1), total_gb=round(du.total / 1e9, 1))
    except OSError:
        rec.update(free_gb=None, total_gb=None)
    rec["cap_gb"] = cap
    rec["share"] = round(rec["gb"] / cap, 3) if cap > 0 else None
    return rec


def full_message(rec: Optional[dict] = None) -> Optional[str]:
    """Why new QE jobs are refused now (the work folder at its cap), or None."""
    rec = rec or usage()
    if rec.get("cap_gb") and rec["gb"] >= rec["cap_gb"]:
        return (f"The server's work disk is full ({rec['gb']:.0f} GB of the {rec['cap_gb']:.0f} GB it may use): new "
                "Quantum ESPRESSO jobs wait until an administrator frees space. Running jobs go on.")
    return None


def notify_admins(db, rec: dict) -> bool:
    """One notice a day to the administrators when the work folder is above WARN_SHARE of its cap."""
    from .models import Notification, User
    if not rec.get("cap_gb") or rec["gb"] < WARN_SHARE * rec["cap_gb"]:
        return False
    since = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) - datetime.timedelta(days=1)
    admins = db.query(User).filter(User.role == "admin").all()
    sent = False
    for a in admins:
        if db.query(Notification).filter(Notification.user_id == a.id, Notification.kind == "work_disk",
                                         Notification.created_at >= since).first():
            continue
        db.add(Notification(user_id=a.id, kind="work_disk", title=f"The work disk is {100 * rec['share']:.0f} % full",
                            body=(f"The workers' work folder holds {rec['gb']:.0f} GB of the {rec['cap_gb']:.0f} GB "
                                  f"it may use (PRAYOGA_WORK_MAX_GB); kept folders {rec['kept_gb']:.0f} GB. New QE "
                                  "jobs are refused at the cap. Check the host drive's free space too (inside Docker "
                                  "Desktop the containers cannot see it).")))
        sent = True
    db.commit()
    return sent


def run_sweep(dry_run: bool = False) -> dict:
    """The sweep with its own database session, then the administrators' notice."""
    from .db import session_factory
    with session_factory()() as db:
        out = sweep(db, dry_run=dry_run)
        if not dry_run:
            notify_admins(db, out["usage"])
    return out


def main(argv=None) -> int:
    """python -m prayoga_server.workdirs [--dry-run]: the sweep now (what it removes, what stays kept, how full)."""
    import argparse
    p = argparse.ArgumentParser(prog="python -m prayoga_server.workdirs", description=main.__doc__)
    p.add_argument("--dry-run", action="store_true", help="only say what would be removed")
    a = p.parse_args(argv)
    out = run_sweep(dry_run=a.dry_run)
    for r in out["removed"]:
        print(f"{'would remove' if a.dry_run else 'removed'} {r['path']} ({r['gb']:.1f} GB): {r['why']}")
    for k in out["kept"]:
        print(f"kept {k['path']}: {k.get('why')}{' until ' + k['until'] if k.get('until') else ''}")
    u = out["usage"]
    print(f"work folder: {u['gb']:.1f} GB (kept folders {u['kept_gb']:.1f} GB)"
          + (f" of {u['cap_gb']:.0f} GB allowed" if u.get("cap_gb") else " (no cap: PRAYOGA_WORK_MAX_GB)")
          + (f"; the disk the containers see: {u['free_gb']:.0f} GB free of {u['total_gb']:.0f} GB (inside Docker "
             "Desktop the virtual disk, not the host drive)" if u.get("free_gb") is not None else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
