# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Plans per group (G8; decided 15-16 Dec 2026, answer 3).

- The site keeps its plans (Base, Advanced); a user without a group keeps the site's values.
- A group's admins may set, for the group's members, other values of the Base and Advanced plans for the platform's
  limits (GROUP_KEYS: storage, files, projects, jobs per day, running jobs, CPU-hours per month), each at most the
  **ceiling** a site admin sets for the group (``plan_ceiling["limits"]``, never below the site plan's own value; a
  key without a ceiling: at most the site plan's value - so a group can lower its limits, and raise them only as far
  as the site admin allows).
- A user in several groups gets **the most generous** of their groups' values (compared on GROUP_KEYS in that order),
  each capped by its group's ceiling; a site admin's per-user overrides win over all.
- **The pool:** the usage counts against the group whose values apply (``charged_group``); a site admin may cap a
  group's total (``plan_ceiling["pool"]``: cpu_hours_month, storage_mb, jobs_per_day). The work in a student's copy
  of an assignment counts against the class's group, whoever the student is.
- **Advanced resources** for a class (its students' copies run with the Advanced plan's resources per job): a group's
  admins may switch them for their classes when ``plan_ceiling["advanced_classes"]`` is true.
Every change is logged with the group.
"""
from __future__ import annotations

import datetime
from typing import Optional, Tuple

from sqlalchemy.orm import Session, object_session

from .entitlements import REGISTRY, clean_values, effective_limits

GROUP_KEYS = ("platform.cpu_hours_per_month", "storage.max_total_mb", "platform.max_jobs_per_day",
              "platform.max_concurrent_jobs", "storage.max_projects", "storage.max_files")
PLAN_KEYS = ("base", "advanced")
POOL = {"cpu_hours_month": ("CPU-hours this month", "CPU-h"), "storage_mb": ("Storage", "MB"),
        "jobs_per_day": ("Jobs today", "")}


def _cache(db: Session) -> dict:
    return db.info.setdefault("group_plans", {})


def forget(db: Session) -> None:
    db.info.pop("group_plans", None)


def site_values(plan) -> dict:
    return effective_limits(plan.limits if plan is not None else {})


def cap(group, plan, key: str):
    """The most the group may give a member on ``plan`` for ``key``: its ceiling, but never below the site plan's
    own value (a ceiling limits raising; lowering is always allowed) - without a ceiling, the site plan's value."""
    site = site_values(plan)[key]
    c = ((group.plan_ceiling or {}).get("limits") or {}).get(key)
    return max(c, site) if c is not None else site


def group_values(group, plan) -> dict:
    """The group's values for ``plan`` (only GROUP_KEYS), each capped."""
    if plan is None:
        return {}
    raw = clean_values(((group.plan_limits or {}).get(plan.key) or {}), drop_unknown=True)
    return {k: min(v, cap(group, plan, k)) for k, v in raw.items() if k in GROUP_KEYS}


def _score(limits: dict) -> tuple:
    return tuple(float(limits.get(k) or 0) for k in GROUP_KEYS)


def resolve(db: Session, user) -> Tuple[dict, Optional[str]]:
    """(the user's effective limits, the group whose values apply - None without a group)."""
    from .models import Group, GroupMember
    c = _cache(db)
    if user.id in c:
        return c[user.id]
    base = site_values(user.plan)
    best, best_gid, best_key = base, None, None
    rows = db.query(Group).join(GroupMember, GroupMember.group_id == Group.id).filter(
        GroupMember.user_id == user.id, GroupMember.status == "active").order_by(Group.name).all()
    for g in rows:
        cand = {**base, **group_values(g, user.plan)}
        key = _score(cand)
        if best_gid is None or key > best_key:
            best, best_gid, best_key = cand, g.id, key
    out = ({**best, **clean_values(user.overrides, drop_unknown=True)}, best_gid)
    c[user.id] = out
    return out


def limits_for(user) -> dict:
    """entitlements.user_limits: the group-aware limits when the user is in a session, else the site's."""
    db = object_session(user)
    if db is None or user.id is None:
        return effective_limits(user.plan.limits if user.plan else {}, user.overrides)
    return resolve(db, user)[0]


def charged_group(db: Session, user, project=None) -> Optional[str]:
    """The group a piece of work counts against: an assignment copy's class's group, else the user's."""
    gid = class_group_of(db, project)
    if gid:
        return gid
    return resolve(db, user)[1] if user is not None else None


def class_group_of(db: Session, project) -> Optional[str]:
    """The group of the class whose assignment ``project`` is a copy (or snapshot) of; None otherwise."""
    from .models import Assignment, SchoolClass
    aid = getattr(project, "assignment_id", None) if project is not None else None
    if not aid:
        return None
    a = db.get(Assignment, aid)
    k = db.get(SchoolClass, a.class_id) if a is not None else None
    return k.group_id if k is not None else None


def pool_usage(db: Session, group_id: str, now: Optional[datetime.datetime] = None) -> dict:
    """What counts against the group's pool: the work of the members whose values come from it, and the work in the
    copies of its classes' assignments (whoever made it); the other groups' class copies are left out."""
    from .db import utcnow
    from .models import GroupMember, Job, Project, StoredFile, User
    from .quotas import MB, day_start, month_start
    now = now or utcnow()
    members = {u for (u,) in db.query(GroupMember.user_id).filter(GroupMember.group_id == group_id,
                                                                  GroupMember.status == "active").all()}
    mine = {u for u in members if resolve(db, db.get(User, u))[1] == group_id}
    groups_of = {}

    def counts(project_id, owner_id) -> bool:
        if project_id is not None:
            if project_id not in groups_of:
                groups_of[project_id] = class_group_of(db, db.get(Project, project_id))
            if groups_of[project_id]:
                return groups_of[project_id] == group_id
        return owner_id in mine
    from .models import Assignment, SchoolClass
    copies = db.query(Project.id).join(Assignment, Assignment.id == Project.assignment_id).join(
        SchoolClass, SchoolClass.id == Assignment.class_id).filter(SchoolClass.group_id == group_id,
                                                                    Project.frozen_at.is_(None))
    copy_ids = {p for (p,) in copies.all()}
    jobs = db.query(Job.project_id, Job.owner_id, Job.cpu_seconds, Job.created_at).filter(
        Job.created_at >= month_start(now),
        (Job.owner_id.in_(mine or {-1})) | (Job.project_id.in_(copy_ids or {"-"}))).all()
    counted = [j for j in jobs if counts(j[0], j[1])]
    files = db.query(StoredFile.project_id, StoredFile.owner_id, StoredFile.size).outerjoin(
        Project, Project.id == StoredFile.project_id).filter(
        ((Project.owner_id.in_(mine or {-1})) & Project.frozen_at.is_(None))
        | (StoredFile.project_id.is_(None) & StoredFile.owner_id.in_(mine or {-1}))
        | StoredFile.project_id.in_(copy_ids or {"-"})).all()
    owners = dict(db.query(Project.id, Project.owner_id).filter(
        Project.id.in_({f[0] for f in files if f[0]} or {"-"})).all())
    storage = sum(int(f[2] or 0) for f in files if counts(f[0], owners.get(f[0], f[1])))
    return {"cpu_hours_month": round(sum(float(j[2] or 0) for j in counted) / 3600.0, 4),
            "storage_mb": round(storage / MB, 3),
            "jobs_per_day": sum(1 for j in counted if j[3] >= day_start(now)),
            "members": len(mine)}


def pool_caps(group) -> dict:
    return {k: v for k, v in ((group.plan_ceiling or {}).get("pool") or {}).items() if k in POOL and v is not None}


def check_pool(db: Session, user, project=None, add_mb: float = 0.0, new_job: bool = False) -> None:
    """LimitError when the work would take the group whose pool it counts against over the pool's cap."""
    from .entitlements import LimitError
    from .models import Group
    gid = charged_group(db, user, project)
    g = db.get(Group, gid) if gid else None
    caps = pool_caps(g) if g is not None else {}
    if not caps:
        return
    use = pool_usage(db, gid)
    if new_job and "jobs_per_day" in caps and use["jobs_per_day"] + 1 > caps["jobs_per_day"]:
        raise LimitError(f"{g.name} has used its jobs for today ({caps['jobs_per_day']}, shared by the group).",
                         "group.jobs_per_day", caps["jobs_per_day"], use["jobs_per_day"] + 1)
    if new_job and "cpu_hours_month" in caps and use["cpu_hours_month"] >= caps["cpu_hours_month"]:
        raise LimitError(f"{g.name} has used its compute budget for this month ({caps['cpu_hours_month']} CPU-h, "
                         "shared by the group).", "group.cpu_hours_month", caps["cpu_hours_month"], use["cpu_hours_month"])
    if add_mb and "storage_mb" in caps and use["storage_mb"] + add_mb > caps["storage_mb"]:
        raise LimitError(f"This upload would bring {g.name}'s storage to {use['storage_mb'] + add_mb:.1f} MB; the "
                         f"group's total is {caps['storage_mb']} MB.", "group.storage_mb", caps["storage_mb"],
                         round(use["storage_mb"] + add_mb, 1))


def view(db: Session, group) -> dict:
    """The group's plans for its page: per plan and limit the site's value, the group's, the cap; the ceiling; the
    pool's caps and usage."""
    from .models import Plan
    plans = {p.key: p for p in db.query(Plan).filter(Plan.key.in_(PLAN_KEYS)).all()}
    out = {"plans": {}, "ceiling": {"limits": dict((group.plan_ceiling or {}).get("limits") or {}),
                                    "pool": pool_caps(group),
                                    "advanced_classes": bool((group.plan_ceiling or {}).get("advanced_classes"))},
           "pool": {"caps": pool_caps(group), "usage": pool_usage(db, group.id)}}
    for key in PLAN_KEYS:
        p = plans.get(key)
        if p is None:
            continue
        site, mine = site_values(p), group_values(group, p)
        out["plans"][key] = {"name": p.name, "limits": [
            {"key": k, "label": REGISTRY[k].label, "unit": REGISTRY[k].unit, "site": site[k], "group": mine.get(k),
             "cap": cap(group, p, k)} for k in GROUP_KEYS]}
    return out
