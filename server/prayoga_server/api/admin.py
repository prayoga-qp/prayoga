# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Admin panel API: users (plan, role, status, per-user overrides), plans, access requests, jobs,
usage report, clean-up, audit log. Every change is written to the audit log.

Group admins (G4) use some of these routes within their groups (groups.scope): their members (list, page, account
approval and status, the Teacher / Study coordinator roles in their groups, grants and activity in their groups),
the Teacher requests made in their groups, their classes, the usage report and the audit entries of their groups.
Everything else here is for site admins (403 for a group admin; 404 for a user outside their groups)."""
from __future__ import annotations

import csv
import io
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import entitlements
from .. import groups as G
from ..auth import admin_user, current_user
from ..db import get_db, utcnow
from ..models import (ACTIVE_JOB_STATUSES, ROLES, USER_STATUSES, AccessRequest, AuditLog, Job, Notification, Plan,
                      User, audit)
from ..quotas import usage
from . import serialize as S

router = APIRouter(prefix="/admin", tags=["admin"])


def manager(user: User = Depends(current_user), db: Session = Depends(get_db)) -> User:
    """A site admin, or a group admin (``user.scope``: None for a site admin, else their groups)."""
    user.scope = G.manager_user(db, user)
    return user


def _user_in_scope(db: Session, admin: User, user_id: int) -> User:
    u = db.get(User, user_id)
    if u is None or not G.in_scope(db, admin.scope, user_id):
        raise HTTPException(404, "User not found.")
    return u


def _plan(db: Session, key: str) -> Plan:
    p = db.query(Plan).filter(Plan.key == key).one_or_none()
    if p is None:
        raise HTTPException(404, f"Plan '{key}' not found.")
    return p


def _clean(values: Optional[dict]) -> dict:
    try:
        return entitlements.clean_values(values)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


# -- users ----------------------------------------------------------------------------------------------------
@router.get("/users")
def list_users(q: str = "", status: str = "", admin: User = Depends(manager), db: Session = Depends(get_db)):
    query = db.query(User)
    if admin.scope is not None:
        query = query.filter(User.id.in_(G.users_in(db, admin.scope)))
    if q:
        like = f"%{q.lower()}%"
        query = query.filter(or_(User.email.ilike(like), User.name.ilike(like), User.organization.ilike(like),
                                 User.country.ilike(like)))
    if status:
        query = query.filter(User.status == status)
    rows = query.order_by(User.created_at.desc()).limit(500).all()
    return [{**S.user(u), "usage": usage(db, u)} for u in rows]


@router.get("/users/{user_id}")
def get_user(user_id: int, admin: User = Depends(manager), db: Session = Depends(get_db)):
    u = _user_in_scope(db, admin, user_id)
    return {**S.user(u, with_limits=True), "usage": usage(db, u)}


class UserPatch(BaseModel):
    plan: Optional[str] = None
    role: Optional[str] = None
    status: Optional[str] = None
    teacher: Optional[bool] = None                     # the Teacher permission: may make classes (classes A1)
    examples_closed: Optional[bool] = None             # illustrative projects closed for this account (A5b)
    study_coordinator: Optional[bool] = None           # the Study coordinator permission (A7d)
    group_id: Optional[str] = None                     # the group of the Teacher / Study coordinator role (G3)
    overrides: Optional[Dict[str, Any]] = None        # replaces all overrides; a value of null removes a key
    set_overrides: Optional[Dict[str, Any]] = None    # adds / changes some overrides; null removes that key


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserPatch, admin: User = Depends(manager), db: Session = Depends(get_db)):
    u = _user_in_scope(db, admin, user_id)
    if admin.scope is not None:                       # a group admin: the account's status and the roles in their groups
        if any(v is not None for v in (body.plan, body.role, body.examples_closed, body.overrides, body.set_overrides)):
            raise HTTPException(403, "Plans, roles, limits and illustrative projects are set by site administrators.")
        if u.is_admin and body.status is not None:
            raise HTTPException(403, "A site administrator's account is changed by site administrators.")
        if (body.teacher is not None or body.study_coordinator is not None) and body.group_id is None:
            mine = [g for g in G.full_groups(db, u) if g in admin.scope] or list(admin.scope)
            body.group_id = mine[0] if len(mine) == 1 else None
            if body.group_id is None:
                raise HTTPException(422, "Choose the group (group_id).")
        if body.group_id is not None and body.group_id not in admin.scope:
            raise HTTPException(403, "You can give roles only in your own groups.")
    changes = {}
    if body.plan is not None and body.plan != (u.plan.key if u.plan else None):
        u.plan_id = _plan(db, body.plan).id
        changes["plan"] = body.plan
    if body.role is not None and body.role != u.role:
        if body.role not in ROLES:
            raise HTTPException(422, f"role must be one of {', '.join(ROLES)}")
        if u.id == admin.id and body.role != "admin":
            raise HTTPException(422, "You cannot remove your own admin role.")
        u.role = changes["role"] = body.role
    if body.status is not None and body.status != u.status:
        if body.status not in USER_STATUSES:
            raise HTTPException(422, f"status must be one of {', '.join(USER_STATUSES)}")
        if u.id == admin.id and body.status != "active":
            raise HTTPException(422, "You cannot disable your own account.")
        u.status = changes["status"] = body.status
    if body.examples_closed is not None and body.examples_closed != bool(u.examples_closed):
        u.examples_closed = changes["examples_closed"] = body.examples_closed
        db.add(Notification(user_id=u.id, kind="account",
                            title="Illustrative projects are closed for your account" if body.examples_closed else
                            "Illustrative projects are open for your account",
                            body="An administrator closed them; your copies of them are hidden until they are opened."
                            if body.examples_closed else "An administrator opened them (a class you are a student in "
                            "may still hide them until it closes).", link=None if body.examples_closed else "/"))
    from ..site import classes_on
    if not classes_on() and (body.teacher or body.study_coordinator):
        raise HTTPException(422, "This is a research site: it has no classes, so no Teacher or Study coordinator.")
    for flag, role in (("study_coordinator", "is_study_coordinator"), ("teacher", "is_teacher")):
        on = getattr(body, flag)
        if on is None:
            continue
        if on or body.group_id:                        # a role in one group (made a member of it if need be)
            gids = [G.target_group(db, u, body.group_id, "give the role")]
        else:                                          # off without a group: in every group
            gids = [m.group_id for m in G.memberships(db, u, active=False) if getattr(m, role)]
        changed = [g for g in gids if G.set_role(db, admin, u, g, role, on)]
        if not changed:
            continue
        changes[flag] = on
        if body.group_id or on:
            changes["group"] = gids[0]
        if flag == "study_coordinator":
            db.add(Notification(user_id=u.id, kind="account", link="/study" if on else None,
                                title="You are a study coordinator" if on else "Your Study coordinator permission was removed",
                                body="An administrator assigns you to classes; they appear under Study." if on else ""))
        else:
            db.add(Notification(user_id=u.id, kind="account",
                                title="You can now make classes" if on else "Your Teacher permission was removed",
                                body="Classes are under Teaching." if on else "Your classes stay; you cannot make new ones.",
                                link="/classes"))
    if body.overrides is not None:
        u.overrides = _clean({k: v for k, v in body.overrides.items() if v is not None})
        changes["overrides"] = u.overrides
    if body.set_overrides is not None:
        cur = dict(u.overrides or {})
        for k, v in body.set_overrides.items():
            if v is None:
                cur.pop(k, None)
            else:
                cur.update(_clean({k: v}))
        u.overrides = cur
        changes["overrides"] = cur
    if changes:
        audit(db, admin.id, "admin.user_updated", str(u.id), group_id=changes.get("group"), **changes)
        if "status" in changes and changes["status"] == "active":
            db.add(Notification(user_id=u.id, kind="account", title="Your account is active",
                                body="You can now create projects and run calculations.", link="/"))
    db.commit()
    db.refresh(u)
    return {**S.user(u, with_limits=True), "usage": usage(db, u)}


# -- plans ----------------------------------------------------------------------------------------------------
class PlanIn(BaseModel):
    key: str = Field(..., pattern=r"^[a-z][a-z0-9_-]{1,39}$")
    name: str = Field(..., min_length=1, max_length=80)
    description: str = ""
    limits: Dict[str, Any] = {}
    copy_from: Optional[str] = "base"


class PlanPatch(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=80)
    description: Optional[str] = None
    limits: Optional[Dict[str, Any]] = None             # merged into the plan's limits


@router.get("/plans")
def list_plans(admin: User = Depends(manager), db: Session = Depends(get_db)):
    out = []
    for p in db.query(Plan).order_by(Plan.id).all():
        out.append({**S.plan(p), "users": db.query(User).filter(User.plan_id == p.id).count()})
    return out


@router.post("/plans", status_code=201)
def create_plan(body: PlanIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    if db.query(Plan).filter(Plan.key == body.key).count():
        raise HTTPException(409, f"Plan '{body.key}' already exists.")
    base = dict(_plan(db, body.copy_from).limits) if body.copy_from else {}
    p = Plan(key=body.key, name=body.name, description=body.description, limits={**base, **_clean(body.limits)})
    db.add(p)
    audit(db, admin.id, "admin.plan_created", body.key, limits=p.limits)
    db.commit()
    return S.plan(p)


@router.patch("/plans/{key}")
def update_plan(key: str, body: PlanPatch, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    p = _plan(db, key)
    if body.name is not None:
        p.name = body.name
    if body.description is not None:
        p.description = body.description
    if body.limits:
        p.limits = {**(p.limits or {}), **_clean(body.limits)}
    audit(db, admin.id, "admin.plan_updated", key, limits=body.limits or {}, name=body.name)
    db.commit()
    return S.plan(p)


@router.delete("/plans/{key}")
def delete_plan(key: str, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    if key in entitlements.BUILTIN_PLANS:
        raise HTTPException(422, "Built-in plans cannot be deleted.")
    p = _plan(db, key)
    if db.query(User).filter(User.plan_id == p.id).count():
        raise HTTPException(409, "Move this plan's users to another plan first.")
    db.delete(p)
    audit(db, admin.id, "admin.plan_deleted", key)
    db.commit()
    return {"ok": True}


# -- access requests ------------------------------------------------------------------------------------------
@router.get("/access-requests")
def list_access_requests(status: str = "open", admin: User = Depends(manager), db: Session = Depends(get_db)):
    """Site admins: every request. Group admins: the Teacher requests made in their groups."""
    q = db.query(AccessRequest)
    if admin.scope is not None:
        from ..classes import TEACHER_REQUEST
        q = q.filter(AccessRequest.group_id.in_(admin.scope or ["-"]), AccessRequest.limit_key == TEACHER_REQUEST)
    if status:
        q = q.filter(AccessRequest.status == status)
    return [S.access_request(r) for r in q.order_by(AccessRequest.created_at).all()]


class Decision(BaseModel):
    approve: bool
    value: Optional[Any] = None          # override to grant; default: the requested value (or true for a feature)
    note: str = ""
    group_id: Optional[str] = None       # a Teacher request: the group to teach in (default: the request's)


@router.post("/access-requests/{request_id}")
def decide_access_request(request_id: int, body: Decision, admin: User = Depends(manager),
                          db: Session = Depends(get_db)):
    r = db.get(AccessRequest, request_id)
    from ..classes import TEACHER_REQUEST as _T
    if r is None or (admin.scope is not None and (r.limit_key != _T or r.group_id not in admin.scope)):
        raise HTTPException(404, "Request not found.")
    if admin.scope is not None and body.group_id is not None and body.group_id not in admin.scope:
        raise HTTPException(403, "You can give roles only in your own groups.")
    if r.status != "open":
        raise HTTPException(409, "This request was already decided.")
    from ..classes import TEACHER_REQUEST
    if r.limit_key == TEACHER_REQUEST:                  # the Teacher permission, not a limit
        r.status = "approved" if body.approve else "rejected"
        r.decided_by, r.decided_at, r.decision_note = admin.id, utcnow(), body.note
        if body.approve:
            gid = G.target_group(db, r.user, body.group_id or r.group_id, "approve the request")
            G.set_role(db, admin, r.user, gid, "is_teacher", True)
            r.group_id = gid
        db.add(Notification(user_id=r.user_id, kind="access_request",
                            title=f"Your request to teach was {r.status}" + (": you can make classes under Classes"
                                                                             if body.approve else ""),
                            body=body.note, link="/classes"))
        audit(db, admin.id, f"admin.access_{r.status}", str(r.id), group_id=r.group_id, limit=r.limit_key,
              user=r.user_id, teacher=bool(body.approve))
        db.commit()
        return S.access_request(r)
    spec = entitlements.spec(r.limit_key)
    if body.approve:
        value = body.value if body.value is not None else r.requested_value
        if value is None:
            if spec.kind != "bool":
                raise HTTPException(422, "Give the value to grant for this limit.")
            value = True
        try:
            value = spec.coerce(value)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        r.user.overrides = {**(r.user.overrides or {}), r.limit_key: value}
    r.status = "approved" if body.approve else "rejected"
    r.decided_by, r.decided_at, r.decision_note = admin.id, utcnow(), body.note
    db.add(Notification(user_id=r.user_id, kind="access_request",
                        title=f"Your request for '{spec.label}' was {r.status}", body=body.note, link="/account"))
    audit(db, admin.id, f"admin.access_{r.status}", str(r.id), limit=r.limit_key, user=r.user_id)
    db.commit()
    return S.access_request(r)


# -- jobs, usage, clean-up, audit -----------------------------------------------------------------------------
@router.get("/jobs")
def list_all_jobs(active: bool = True, limit: int = 100, admin: User = Depends(admin_user),
                  db: Session = Depends(get_db)):
    q = db.query(Job)
    if active:
        q = q.filter(Job.status.in_(ACTIVE_JOB_STATUSES))
    return [S.job(j) for j in q.order_by(Job.created_at.desc()).limit(max(1, min(limit, 500))).all()]


@router.post("/jobs/{job_id}/cancel")
def admin_cancel_job(job_id: str, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    j = db.get(Job, job_id)
    if j is None:
        raise HTTPException(404, "Job not found.")
    if j.status in ACTIVE_JOB_STATUSES:
        j.cancel_requested = True
        if j.status == "queued":
            j.status, j.message = "cancelled", "Cancelled by an administrator."
        audit(db, admin.id, "admin.job_cancel", j.id, owner=j.owner_id)
        db.commit()
    return S.job(j)


# -- clean-up of a user's projects and files (the project routes give admins read-only access) -------------------
@router.get("/users/{user_id}/projects")
def user_projects(user_id: int, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """The projects a user owns and those shared with them, newest change first: files (count, bytes), ``relation``
    ("owner", or the user's role in someone else's project), the owner's name, and ``others`` - how many people
    besides the owner are members or invited."""
    from sqlalchemy import func
    from ..models import Project, ProjectMember, StoredFile
    if db.get(User, user_id) is None:
        raise HTTPException(404, "User not found.")
    roles = dict(db.query(ProjectMember.project_id, ProjectMember.role).filter(
        ProjectMember.user_id == user_id, ProjectMember.status == "active", ProjectMember.role != "owner").all())
    rows = db.query(Project).filter(or_(Project.owner_id == user_id, Project.id.in_(list(roles) or [""]))) \
        .order_by(Project.updated_at.desc()).all()
    ids = [p.id for p in rows]
    files = {pid: (n, b) for pid, n, b in db.query(StoredFile.project_id, func.count(StoredFile.id),
                                                    func.coalesce(func.sum(StoredFile.size), 0))
             .filter(StoredFile.project_id.in_(ids)).group_by(StoredFile.project_id).all()} if ids else {}
    others = dict(db.query(ProjectMember.project_id, func.count(ProjectMember.id))
                  .filter(ProjectMember.project_id.in_(ids), ProjectMember.role != "owner")
                  .group_by(ProjectMember.project_id).all()) if ids else {}
    owners = {u.id: u.name or u.email for u in db.query(User).filter(User.id.in_({p.owner_id for p in rows}))} if rows else {}
    return [{**S.project(p), "files": int(files.get(p.id, (0, 0))[0]), "bytes": int(files.get(p.id, (0, 0))[1]),
             "others": int(others.get(p.id, 0)), "members": int(others.get(p.id, 0)),
             "relation": "owner" if p.owner_id == user_id else roles.get(p.id),
             "owner_name": owners.get(p.owner_id)} for p in rows]


@router.get("/users/{user_id}/jobs")
def user_jobs(user_id: int, limit: int = 100, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """The jobs a user started: queued and running first, then the most recent (``limit``), with the project's name."""
    from ..models import Project
    if db.get(User, user_id) is None:
        raise HTTPException(404, "User not found.")
    active = db.query(Job).filter(Job.owner_id == user_id, Job.status.in_(ACTIVE_JOB_STATUSES)) \
        .order_by(Job.created_at.desc()).all()
    recent = db.query(Job).filter(Job.owner_id == user_id, Job.status.notin_(ACTIVE_JOB_STATUSES)) \
        .order_by(Job.created_at.desc()).limit(max(1, min(limit, 500))).all()
    jobs = active + recent
    names = dict(db.query(Project.id, Project.name).filter(Project.id.in_({j.project_id for j in jobs if j.project_id}))) \
        if jobs else {}
    return [{**S.job(j), "project_name": names.get(j.project_id)} for j in jobs]


class AdminGrantIn(BaseModel):
    example_id: str = Field(..., min_length=1, max_length=80)
    reason: str = Field(..., min_length=3, max_length=2000)


@router.post("/users/{user_id}/grants", status_code=201)
def admin_grant(user_id: int, body: AdminGrantIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """An admin opens one illustrative project to a user whose illustrative projects are closed (the account switch or
    a class): in force until withdrawn, outside any class."""
    from .. import classes as K
    from .. import examples as EX
    from ..models import ExampleGrant
    from .classes import grant_view
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(404, "User not found.")
    ex = EX.get_example(body.example_id)
    if ex is None:
        raise HTTPException(404, "No such illustrative project.")
    if db.query(ExampleGrant).filter(ExampleGrant.user_id == user_id, ExampleGrant.example_id == body.example_id,
                                     ExampleGrant.granted_by == admin.id, ExampleGrant.withdrawn_at.is_(None)).first():
        raise HTTPException(409, "You have granted this illustrative project to this person already.")
    g = ExampleGrant(user_id=user_id, example_id=body.example_id, reason=body.reason.strip(), class_id=None,
                     class_title="", granted_by=admin.id)
    db.add(g)
    db.flush()
    K.forget(db)
    from .classes import grant_text
    db.add(Notification(user_id=user_id, kind="grant", title=f"The illustrative project “{ex['name']}” is open to you",
                        body=grant_text(db, u, ex["name"], g.reason, body.example_id), link=K.example_link(body.example_id)))
    audit(db, admin.id, "grant.made", str(g.id), user=user_id, example=body.example_id, reason=g.reason)
    db.commit()
    return grant_view(db, g)


@router.get("/users/{user_id}/grants")
def user_grants(user_id: int, admin: User = Depends(manager), db: Session = Depends(get_db)):
    """The illustrative projects opened to this user by grants (classes A4): in force and withdrawn, newest first."""
    from ..models import ExampleGrant
    from .classes import grant_view
    _user_in_scope(db, admin, user_id)
    rows = db.query(ExampleGrant).filter(ExampleGrant.user_id == user_id) \
        .order_by(ExampleGrant.granted_at.desc(), ExampleGrant.id.desc()).all()
    return [grant_view(db, g) for g in rows]


# == classes (A6) =====================================================================================================
def _class_row(db: Session, k) -> dict:
    """One class for Admin -> Classes: who, what, how much (the storage its deletion frees: the snapshots' files;
    students' working copies stay theirs), when created / closed, the last activity."""
    import datetime as _dt
    from sqlalchemy import func
    from ..models import Assignment, ClassMember, Project, StoredFile, Submission
    from .classes import _name
    from .study import class_coordinators
    aids = [a for (a,) in db.query(Assignment.id).filter(Assignment.class_id == k.id).all()]
    subs = db.query(func.count(Submission.id), func.max(Submission.submitted_at)).filter(
        Submission.assignment_id.in_(aids or ["-"])).one()
    snaps = [p for (p,) in db.query(Submission.project_id).filter(Submission.assignment_id.in_(aids or ["-"]),
                                                                    Submission.project_id.isnot(None)).all()]
    freed = db.query(func.coalesce(func.sum(StoredFile.size), 0)).filter(
        StoredFile.project_id.in_(snaps or ["-"])).scalar() if snaps else 0
    students = db.query(func.count(ClassMember.id)).filter(ClassMember.class_id == k.id, ClassMember.role == "student",
                                                           ClassMember.status == "active").scalar()
    copies = [p for (p,) in db.query(Project.id).filter(Project.assignment_id.in_(aids or ["-"]),
                                                          Project.frozen_at.is_(None)).all()]
    times = [k.updated_at, subs[1],
             db.query(func.max(ClassMember.requested_at)).filter(ClassMember.class_id == k.id).scalar(),
             db.query(func.max(Assignment.updated_at)).filter(Assignment.class_id == k.id).scalar(),
             db.query(func.max(Job.created_at)).filter(Job.project_id.in_(copies)).scalar() if copies else None]
    last = max((t for t in times if isinstance(t, _dt.datetime)), default=k.created_at)
    return {"id": k.id, "title": k.title, "term": k.term, "status": k.status, "teacher": _name(db.get(User, k.owner_id)),
            "teacher_id": k.owner_id, "advanced": bool(k.advanced), "students": students, "assignments": len(aids),
            "submissions": subs[0], "storage_bytes": int(freed or 0), "created_at": S.ts(k.created_at),
            "coordinators": class_coordinators(db, k), "study_id": k.study_id, "study_arm": k.study_arm,
            "study_on": bool(k.study_on), "study_requested_at": S.ts(k.study_requested_at),
            "closed_at": S.ts(k.closed_at), "last_activity": S.ts(last), "group_id": k.group_id,
            "group": _group_name(db, k.group_id)}


def _group_name(db: Session, group_id: Optional[str]) -> Optional[str]:
    from ..models import Group
    g = db.get(Group, group_id) if group_id else None
    return g.name if g else None


@router.get("/users/{user_id}/classes")
def user_classes(user_id: int, admin: User = Depends(manager), db: Session = Depends(get_db)):
    """The classes the user teaches or is a TA of (a group admin: those of their groups), with Admin -> Classes'
    columns and the user's ``role`` there."""
    from ..models import ClassMember, SchoolClass
    _user_in_scope(db, admin, user_id)
    ta = {c for (c,) in db.query(ClassMember.class_id).filter(ClassMember.user_id == user_id, ClassMember.role == "ta",
                                                             ClassMember.status == "active").all()}
    rows = db.query(SchoolClass).filter(or_(SchoolClass.owner_id == user_id, SchoolClass.id.in_(ta or {"-"})))
    if admin.scope is not None:
        rows = rows.filter(SchoolClass.group_id.in_(admin.scope or ["-"]))
    return [{**_class_row(db, k), "role": "teacher" if k.owner_id == user_id else "ta"}
            for k in rows.order_by(SchoolClass.created_at.desc()).all()]


@router.get("/users/{user_id}/studies")
def user_studies(user_id: int, admin: User = Depends(manager), db: Session = Depends(get_db)):
    """The studies the user coordinates - the whole study, or a class of it (a group admin: those of their groups):
    group, classes, the approval's state, consents."""
    from ..models import ClassCoordinator, SchoolClass, Study, StudyCoordinator
    from .study import _study_json
    _user_in_scope(db, admin, user_id)
    whole = {s for (s,) in db.query(StudyCoordinator.study_id).filter(StudyCoordinator.user_id == user_id).all()}
    via = {s for (s,) in db.query(SchoolClass.study_id).join(ClassCoordinator, ClassCoordinator.class_id == SchoolClass.id)
           .filter(ClassCoordinator.user_id == user_id, SchoolClass.study_id.isnot(None)).all()}
    rows = db.query(Study).filter(Study.id.in_((whole | via) or {"-"}))
    if admin.scope is not None:
        rows = rows.filter(Study.group_id.in_(admin.scope or ["-"]))
    return [{**_study_json(db, st), "coordinates": "study" if st.id in whole else "classes"}
            for st in rows.order_by(Study.created_at.desc()).all()]


@router.get("/classes")
def admin_classes(q: str = "", status: str = "", closed_months: Optional[int] = None, group_id: str = "",
                  admin: User = Depends(manager), db: Session = Depends(get_db)):
    """Every class on the site (Admin -> Classes; a group admin: their groups' classes), newest first;
    ``closed_months``: closed more than that many months (30 days each) ago."""
    import datetime as _dt
    from ..models import SchoolClass
    rows = db.query(SchoolClass)
    if admin.scope is not None:
        rows = rows.filter(SchoolClass.group_id.in_(admin.scope or ["-"]))
    if group_id:                                       # one group's classes (its group page)
        rows = rows.filter(SchoolClass.group_id == group_id)
    if status:
        rows = rows.filter(SchoolClass.status == status)
    if closed_months is not None:
        rows = rows.filter(SchoolClass.status == "closed", SchoolClass.closed_at.isnot(None),
                           SchoolClass.closed_at < utcnow() - _dt.timedelta(days=30 * max(0, closed_months)))
    out = [_class_row(db, k) for k in rows.order_by(SchoolClass.created_at.desc()).all()]
    from ..models import Group
    allowed = {}
    for r in out:                                      # may the viewer switch Advanced resources (G8)?
        if admin.scope is None:
            r["can_advanced"] = True
        else:
            if r["group_id"] not in allowed:
                g = db.get(Group, r["group_id"]) if r["group_id"] else None
                allowed[r["group_id"]] = bool(g is not None and (g.plan_ceiling or {}).get("advanced_classes"))
            r["can_advanced"] = allowed[r["group_id"]]
    if q.strip():
        t = q.strip().lower()
        out = [r for r in out if t in f"{r['title']} {r['term']} {r['teacher']}".lower()]
    return out


class AdminClassPatch(BaseModel):
    advanced: Optional[bool] = None


@router.patch("/classes/{class_id}")
def admin_patch_class(class_id: str, body: AdminClassPatch, admin: User = Depends(manager),
                      db: Session = Depends(get_db)):
    """Advanced resources for a class: its students' assignment copies run with the Advanced plan's per-job resources
    (as an illustrative project's copies do). A site admin; or a group admin of the class's group when its ceiling
    allows it (G8). Audited; the teacher is told."""
    from ..models import Group, SchoolClass
    k = db.get(SchoolClass, class_id)
    if k is None or (admin.scope is not None and k.group_id not in admin.scope):
        raise HTTPException(404, "Class not found.")
    if admin.scope is not None:
        g = db.get(Group, k.group_id)
        if not (g is not None and (g.plan_ceiling or {}).get("advanced_classes")):
            raise HTTPException(403, "A site admin allows a group's admins to give its classes Advanced resources "
                                     "(the group's ceiling).")
    if body.advanced is not None and body.advanced != bool(k.advanced):
        k.advanced = body.advanced
        audit(db, admin.id, "admin.class_updated", k.id, advanced=body.advanced)
        db.add(Notification(user_id=k.owner_id, kind="class", link=f"/classes/{k.id}",
                            title=f"“{k.title}”: Advanced resources {'on' if body.advanced else 'off'}"[:255],
                            body="Your students' assignment copies run with the Advanced plan's resources per job."
                            if body.advanced else "Your students' assignment copies run with their own plan again."))
        db.commit()
    return _class_row(db, k)


@router.get("/users/{user_id}/grants-made")
def user_grants_made(user_id: int, admin: User = Depends(manager), db: Session = Depends(get_db)):
    """The grants this user made (as a teacher, or an administrator): in force first, then newest first."""
    from ..models import ExampleGrant
    from .classes import grant_view
    _user_in_scope(db, admin, user_id)
    rows = db.query(ExampleGrant).filter(ExampleGrant.granted_by == user_id) \
        .order_by(ExampleGrant.withdrawn_at.isnot(None), ExampleGrant.granted_at.desc(), ExampleGrant.id.desc()).all()
    return [grant_view(db, g) for g in rows]


@router.get("/users/{user_id}/activity")
def user_activity(user_id: int, limit: int = 200, admin: User = Depends(manager), db: Session = Depends(get_db)):
    """Audit-log entries about a user, newest first: what they did, what admins did to their account, projects and
    files (including admins' views of their projects), and changes to their projects' members. ``actor``: the name
    of whoever did it (None: the system)."""
    from ..models import Project
    _user_in_scope(db, admin, user_id)
    mine = {pid for (pid,) in db.query(Project.id).filter(Project.owner_id == user_id)}
    targets = {str(user_id), f"user:{user_id}"} | mine | {f"project:{p}" for p in mine}
    out, n = [], max(1, min(limit, 1000))
    rows = db.query(AuditLog)
    if admin.scope is not None:                        # a group admin: only the entries of their groups
        rows = rows.filter(AuditLog.group_id.in_(admin.scope or ["-"]))
    for a in rows.order_by(AuditLog.id.desc()).limit(20000):
        d = a.detail or {}
        if (a.actor_id == user_id or a.target in targets or d.get("owner") == user_id or d.get("user") == user_id
                or d.get("to") == user_id):
            out.append(a)
            if len(out) >= n:
                break
    actors = {x.id: x.name or x.email for x in db.query(User).filter(User.id.in_({a.actor_id for a in out if a.actor_id}))} \
        if out else {}
    return [{"id": a.id, "at": S.ts(a.at), "actor_id": a.actor_id, "actor": actors.get(a.actor_id),
             "action": a.action, "target": a.target, "detail": a.detail} for a in out]


class CleanupReason(BaseModel):
    reason: str = Field("", max_length=500)             # told to the owner and kept in the audit log


@router.delete("/projects/{project_id}")
def admin_delete_project(project_id: str, body: Optional[CleanupReason] = None, admin: User = Depends(admin_user),
                         db: Session = Depends(get_db)):
    """Delete a user's project with its files (refused while a job of it is queued or running: cancel it first).
    The owner gets a notice; the audit log keeps the owner, name, file count and reason."""
    from ..models import Project
    from .projects import remove_project
    p = db.get(Project, project_id)
    if p is None:
        raise HTTPException(404, "Project not found.")
    if db.query(Job).filter(Job.project_id == p.id, Job.status.in_(ACTIVE_JOB_STATUSES)).count():
        raise HTTPException(409, "A job of this project is queued or running: cancel it first.")
    owner, name, reason = p.owner_id, p.name, (body.reason if body else "").strip()
    n = remove_project(db, p)
    db.add(Notification(user_id=owner, kind="admin_cleanup", title=f"An administrator deleted your project “{name}”"[:255],
                        body=reason))
    audit(db, admin.id, "admin.project_deleted", project_id, owner=owner, name=name, files=n, reason=reason)
    db.commit()
    return {"ok": True, "deleted_files": n}


@router.delete("/files/{file_id}")
def admin_delete_file(file_id: str, body: Optional[CleanupReason] = None, admin: User = Depends(admin_user),
                      db: Session = Depends(get_db)):
    """Delete one of a user's files (storage and row). The owner gets a notice; the audit log keeps the reason."""
    from ..models import StoredFile
    from .projects import delete_file
    f = db.get(StoredFile, file_id)
    if f is None:
        raise HTTPException(404, "File not found.")
    owner, name, size, project, reason = f.owner_id, f.name, f.size, f.project_id, (body.reason if body else "").strip()
    delete_file(db, f)
    db.add(Notification(user_id=owner, kind="admin_cleanup", title=f"An administrator deleted your file “{name}”"[:255],
                        body=reason))
    audit(db, admin.id, "admin.file_deleted", file_id, owner=owner, name=name, size=size, project=project,
          reason=reason)
    db.commit()
    return {"ok": True}


@router.get("/usage.csv")
def usage_report(admin: User = Depends(manager), db: Session = Depends(get_db)):
    """Every user's usage (a group admin: their groups' members)."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["user_id", "email", "name", "plan", "status", "role", "projects", "files", "storage_mb",
                "jobs_today", "cpu_hours_this_month", "created", "last_login", "organization", "country"])
    users = db.query(User)
    if admin.scope is not None:
        users = users.filter(User.id.in_(G.users_in(db, admin.scope)))
    for u in users.order_by(User.id).all():
        use = usage(db, u)
        w.writerow([u.id, u.email, u.name, u.plan.key if u.plan else "", u.status, u.role, use["projects"],
                    use["files"], use["storage_mb"], use["jobs_today"], use["cpu_hours_month"],
                    S.ts(u.created_at), S.ts(u.last_login), u.organization or "", u.country or ""])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="prayoga_usage.csv"'})


@router.post("/cleanup")
def run_cleanup_now(dry_run: bool = True, admin: User = Depends(admin_user)):
    from ..cleanup import run_cleanup
    report = run_cleanup(dry_run=dry_run)
    return report


@router.get("/audit")
def audit_log(limit: int = 200, admin: User = Depends(manager), db: Session = Depends(get_db)):
    """The audit log, newest first (a group admin: the entries of their groups)."""
    rows = db.query(AuditLog)
    if admin.scope is not None:
        rows = rows.filter(AuditLog.group_id.in_(admin.scope or ["-"]))
    rows = rows.order_by(AuditLog.id.desc()).limit(max(1, min(limit, 1000))).all()
    return [{"id": a.id, "at": S.ts(a.at), "actor_id": a.actor_id, "action": a.action, "target": a.target,
             "detail": a.detail, "group_id": a.group_id} for a in rows]
