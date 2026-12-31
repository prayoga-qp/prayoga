# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Groups (G3): joining, approval, members and their roles; the site admin's groups.

- Everyone signed in sees the groups' names (to ask to join one) and their own memberships.
- Asking to join: a pending membership for the group's admins (active at once when the group needs no approval).
- A group admin (or a site admin) approves or declines, adds people, gives and takes the Teacher and Study
  coordinator roles, makes a student-only member a full one (or back), and removes members. Only a site admin
  appoints group admins. Every change is in the audit log with the group (a group admin sees it, G4).
- The site admin makes groups and changes their name, kind, e-mail domains and whether joining needs approval.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import groups as G
from ..auth import admin_user, current_user
from ..db import get_db, utcnow
from ..models import GROUP_KINDS, Group, GroupMember, Notification, User, audit
from . import serialize as S
from .members import _find, _name

router = APIRouter(tags=["groups"])


def _managed(db: Session, user: User, group_id: str) -> Group:
    """The group, for a site admin or one of its group admins; 404 for everyone else (as if it were not there)."""
    g = G.group_or_404(db, group_id)
    if not G.can_manage(db, user, g.id):
        raise HTTPException(404, "Group not found.")
    return g


def _member_json(db: Session, m: GroupMember) -> dict:
    u = db.get(User, m.user_id)
    return {"user_id": m.user_id, "name": _name(u), "email": u.email if u else "", "status": m.status,
            "student_only": bool(m.student_only), "group_admin": bool(m.is_group_admin), "teacher": bool(m.is_teacher),
            "study_coordinator": bool(m.is_study_coordinator), "joined_by": m.joined_by,
            "approved_at": S.ts(m.approved_at), "created_at": S.ts(m.created_at),
            "account_pending": bool(u is not None and u.status == "pending")}


def _group_json(db: Session, g: Group, counts: bool = False) -> dict:
    out = {"id": g.id, "name": g.name, "kind": g.kind, "email_domains": list(g.email_domains or []),
           "approval_required": bool(g.approval_required), "created_at": S.ts(g.created_at)}
    if counts:
        rows = db.query(GroupMember).filter(GroupMember.group_id == g.id).all()
        out["members"] = sum(1 for m in rows if m.status == "active")
        out["pending"] = sum(1 for m in rows if m.status == "pending")
        out["students"] = sum(1 for m in rows if m.status == "active" and m.student_only)
        out["admins"] = [_name(db.get(User, m.user_id)) for m in rows if m.is_group_admin and m.status == "active"]
    return out


def _tell(db: Session, user_id: int, title: str, body: str = "", link: Optional[str] = "/account") -> None:
    db.add(Notification(user_id=user_id, kind="account", title=title[:255], body=body, link=link))


# == everyone ==========================================================================================================
@router.get("/groups")
def list_groups(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Every group's name and kind, with the user's own membership (or null)."""
    mine = {m.group_id: m for m in G.memberships(db, user, active=False)}
    return [{**_group_json(db, g), "membership": _member_json(db, mine[g.id]) if g.id in mine else None,
             "manage": G.can_manage(db, user, g.id)}
            for g in db.query(Group).order_by(Group.name).all()]


class JoinIn(BaseModel):
    message: str = Field("", max_length=2000)


@router.post("/groups/{group_id}/join", status_code=201)
def join(group_id: str, body: JoinIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Ask to join: pending for the group's admins, or active at once when the group needs no approval."""
    g = G.group_or_404(db, group_id)
    m = G.member(db, user.id, g.id)
    if m is not None:
        if m.status == "pending":
            raise HTTPException(409, "You have asked already: a group admin will answer.")
        raise HTTPException(409, "You are a student member of this group: a group admin can make you a full member."
                            if m.student_only else "You are a member of this group already.")
    pending = bool(g.approval_required)
    m = GroupMember(group_id=g.id, user_id=user.id, status="pending" if pending else "active", joined_by="request",
                    approved_at=None if pending else utcnow())
    db.add(m)
    db.flush()
    audit(db, user.id, "group.join_requested" if pending else "group.member_added", g.id, group_id=g.id, user=user.id,
          message=body.message[:500])
    for a in db.query(GroupMember).filter(GroupMember.group_id == g.id, GroupMember.is_group_admin.is_(True),
                                          GroupMember.status == "active").all():
        _tell(db, a.user_id, f"{_name(user)} asks to join {g.name}" if pending else f"{_name(user)} joined {g.name}",
              body.message[:500], "/admin?tab=groups")
    db.commit()
    return _member_json(db, m)


# == group admins (and site admins) ====================================================================================
@router.get("/groups/{group_id}/members")
def members(group_id: str, status: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    g = _managed(db, user, group_id)
    q = db.query(GroupMember).filter(GroupMember.group_id == g.id)
    if status:
        q = q.filter(GroupMember.status == status)
    return sorted((_member_json(db, m) for m in q.all()), key=lambda x: (x["status"] != "pending", x["name"].lower()))


@router.get("/groups/{group_id}/candidates")
def candidates(group_id: str, q: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Who a group admin may add: active accounts by name or e-mail (2 letters at least), not members already."""
    from .study import candidates as find
    g = _managed(db, user, group_id)
    inside = {u for (u,) in db.query(GroupMember.user_id).filter(GroupMember.group_id == g.id).all()}
    return find(db, q, inside)


class AddIn(BaseModel):
    who: str = Field(..., min_length=1, max_length=255)       # an e-mail address or the account's exact name
    student_only: bool = False


@router.post("/groups/{group_id}/members", status_code=201)
def add_member(group_id: str, body: AddIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    g = _managed(db, user, group_id)
    u = _find(db, body.who)
    m = G.member(db, u.id, g.id)
    if m is not None and m.status == "active" and (m.student_only == body.student_only or body.student_only):
        raise HTTPException(409, f"{_name(u)} is a member of {g.name} already.")
    m = G.ensure_member(db, u, g.id, user.id, "admin", student_only=body.student_only)
    _tell(db, u.id, f"You are a member of {g.name}", f"{_name(user)} added you.")
    db.commit()
    return _member_json(db, m)


def _row(db: Session, g: Group, user_id: int) -> GroupMember:
    m = G.member(db, user_id, g.id)
    if m is None:
        raise HTTPException(404, "Not a member of this group.")
    return m


@router.post("/groups/{group_id}/members/{user_id}/approve")
def approve(group_id: str, user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    g = _managed(db, user, group_id)
    m = _row(db, g, user_id)
    if m.status != "pending":
        raise HTTPException(409, "This membership is not waiting for approval.")
    m.status, m.approved_by, m.approved_at = "active", user.id, utcnow()
    audit(db, user.id, "group.member_approved", g.id, group_id=g.id, user=user_id)
    # one approval (Sundeep, 19 Dec): an account still waiting for approval (PRAYOGA_REQUIRE_APPROVAL) is approved with
    # its first group membership, by that group's admin; accounts in no group still wait for a site admin
    u = db.get(User, user_id)
    if u is not None and u.status == "pending":
        u.status = "active"
        audit(db, user.id, "account.approved", str(u.id), group_id=g.id, by=_name(user), group=g.name,
              text=f"approved by {_name(user)} for {g.name}")
        db.add(Notification(user_id=u.id, kind="account", title="Your account is active",
                            body=f"{_name(user)} approved it for {g.name}: you can now create projects and run "
                                 "calculations.", link="/"))
    _tell(db, user_id, f"You are a member of {g.name}", f"{_name(user)} approved your request.")
    db.commit()
    return _member_json(db, m)


@router.post("/groups/{group_id}/members/{user_id}/decline")
def decline(group_id: str, user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    g = _managed(db, user, group_id)
    m = _row(db, g, user_id)
    if m.status != "pending":
        raise HTTPException(409, "This membership is not waiting for approval.")
    db.delete(m)
    audit(db, user.id, "group.member_declined", g.id, group_id=g.id, user=user_id)
    _tell(db, user_id, f"Your request to join {g.name} was declined", "", None)
    db.commit()
    return {"ok": True}


class MemberPatch(BaseModel):
    teacher: Optional[bool] = None
    study_coordinator: Optional[bool] = None
    group_admin: Optional[bool] = None          # site admins only
    student_only: Optional[bool] = None


@router.patch("/groups/{group_id}/members/{user_id}")
def change_member(group_id: str, user_id: int, body: MemberPatch, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    """Roles in the group. A student-only member holds none: making someone student-only takes their roles away, and
    giving a role makes them a full member. Group admins are appointed by a site admin."""
    g = _managed(db, user, group_id)
    m = _row(db, g, user_id)
    if m.status != "active":
        raise HTTPException(409, "Approve the membership first.")
    if body.group_admin is not None and not user.is_admin:
        raise HTTPException(403, "Only a site admin appoints group admins.")
    if body.group_admin is False and user_id == user.id and not user.is_admin:
        raise HTTPException(422, "You cannot remove your own group admin role.")
    target = db.get(User, user_id)
    from ..site import classes_on
    if not classes_on() and (body.teacher or body.study_coordinator):
        raise HTTPException(422, "This is a research site: it has no classes, so no Teacher or Study coordinator.")
    changed = {}
    if body.student_only is True and not m.student_only:
        for role in G.ROLES:
            if getattr(m, role):
                setattr(m, role, False)
                changed[role.removeprefix("is_")] = False
        m.student_only = changed["student_only"] = True
    elif body.student_only is False and m.student_only:
        m.student_only = changed["student_only"] = False
    for field, role in (("teacher", "is_teacher"), ("study_coordinator", "is_study_coordinator"),
                        ("group_admin", "is_group_admin")):
        on = getattr(body, field)
        if on is not None and G.set_role(db, user, target, g.id, role, on):
            changed[field] = on
    if changed:
        audit(db, user.id, "group.member_changed", g.id, group_id=g.id, user=user_id, **changed)
        words = {"teacher": "Teacher (make classes)", "study_coordinator": "Study coordinator",
                 "group_admin": "group admin", "student_only": "student-only member"}
        gained = [words[k] for k, v in changed.items() if v]
        lost = [words[k] for k, v in changed.items() if not v]
        _tell(db, user_id, f"Your roles in {g.name} changed",
              "; ".join(x for x in (f"now: {', '.join(gained)}" if gained else "",
                                    f"no longer: {', '.join(lost)}" if lost else "") if x))
    db.commit()
    return _member_json(db, m)


@router.delete("/groups/{group_id}/members/{user_id}")
def remove_member(group_id: str, user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Removes someone from the group (their projects, classes and submissions stay theirs)."""
    g = _managed(db, user, group_id)
    m = _row(db, g, user_id)
    if m.is_group_admin and not user.is_admin:
        raise HTTPException(403, "Only a site admin removes a group admin.")
    db.delete(m)
    audit(db, user.id, "group.member_removed", g.id, group_id=g.id, user=user_id)
    _tell(db, user_id, f"You are no longer a member of {g.name}", "", None)
    db.commit()
    return {"ok": True}


# == the illustrative projects an education site opens to the group (G7) ================================================
@router.get("/groups/{group_id}/examples")
def group_examples(group_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Every illustrative project, and whether the group allows it (on an edu site only the allowed ones are open to
    its members, and its teachers grant only from them)."""
    from .. import examples as EX
    g = _managed(db, user, group_id)
    allowed = set(g.allowed_examples or [])
    return [{"id": ex["id"], "name": ex.get("name", ex["id"]), "product": ex.get("product") or "skfitter",
             "allowed": ex["id"] in allowed} for ex in EX.all_examples()]


class ExamplesIn(BaseModel):
    allowed: List[str] = Field(default_factory=list, max_length=500)


@router.put("/groups/{group_id}/examples")
def set_group_examples(group_id: str, body: ExamplesIn, user: User = Depends(current_user),
                       db: Session = Depends(get_db)):
    """The group admins (or a site admin) choose the group's illustrative projects. Logged with what changed."""
    from .. import classes as K
    from .. import examples as EX
    g = _managed(db, user, group_id)
    known = {ex["id"] for ex in EX.all_examples()}
    unknown = sorted(set(body.allowed) - known)
    if unknown:
        raise HTTPException(422, f"No such illustrative project: {', '.join(unknown[:5])}.")
    was, now = set(g.allowed_examples or []), set(body.allowed)
    if was != now:
        g.allowed_examples = sorted(now)
        audit(db, user.id, "group.examples", g.id, group_id=g.id, added=sorted(now - was), removed=sorted(was - now))
        K.forget(db)
        db.commit()
    return group_examples(group_id, user, db)


# == plans per group (G8) ==============================================================================================
@router.get("/groups/{group_id}/plans")
def group_plans(group_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The group's values of Base and Advanced for its members (with the site's values and the caps), the ceiling,
    and the pool's caps and usage."""
    from .. import group_plans as GP
    return GP.view(db, _managed(db, user, group_id))


class PlansIn(BaseModel):
    plans: Dict[str, Dict[str, Optional[float]]] = Field(default_factory=dict)   # plan -> limit -> value (None: the site's)
    # site admins only: the caps (the ceiling's limits; None: the site plan's own value), saved with the values -
    # e.g. "Raise the cap to 20 too" (Sundeep, 18 Dec)
    caps: Optional[Dict[str, Optional[float]]] = None


@router.put("/groups/{group_id}/plans")
def set_group_plans(group_id: str, body: PlansIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The group's admins (or a site admin) set the group's values: within the ceiling. Logged."""
    from .. import group_plans as GP
    from ..entitlements import REGISTRY
    from ..models import Plan
    g = _managed(db, user, group_id)
    plans = {p.key: p for p in db.query(Plan).filter(Plan.key.in_(GP.PLAN_KEYS)).all()}
    if body.caps is not None:
        if not user.is_admin:
            raise HTTPException(403, "Only a site admin sets the group's caps.")
        old_ceiling = dict(g.plan_ceiling or {})
        ceiling = {**old_ceiling, "limits": _clean_ceiling(CeilingIn(limits=body.caps))["limits"]}
        if ceiling != old_ceiling:
            g.plan_ceiling = ceiling                                  # checked against below; logged with the values
            audit(db, user.id, "group.changed", g.id, group_id=g.id, plan_ceiling=ceiling)
    out = {}
    for key, values in body.plans.items():
        if key not in plans:
            raise HTTPException(422, f"plan: one of {', '.join(plans)}")
        row = {}
        for k, v in values.items():
            if k not in GP.GROUP_KEYS:
                raise HTTPException(422, f"{k}: a group sets only {', '.join(GP.GROUP_KEYS)}")
            if v is None:
                continue
            try:
                v = REGISTRY[k].coerce(v)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            top = GP.cap(g, plans[key], k)
            if v > top:
                raise HTTPException(422, f"{REGISTRY[k].label} ({plans[key].name}): at most {top} for this group - "
                                         + ("raise the cap with it." if user.is_admin
                                            else "ask a site admin to raise the cap."))
            row[k] = v
        if row:
            out[key] = row
    was = dict(g.plan_limits or {})
    if out != was:
        g.plan_limits = out
        audit(db, user.id, "group.plans", g.id, group_id=g.id, was=was, now=out)
    GP.forget(db)
    db.commit()
    return GP.view(db, g)


# == the site admin ====================================================================================================
class GroupIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    kind: str = "institute"
    email_domains: List[str] = Field(default_factory=list, max_length=50)
    approval_required: bool = True


class CeilingIn(BaseModel):
    limits: Dict[str, Optional[float]] = Field(default_factory=dict)   # the most a member may get from the group
    pool: Dict[str, Optional[float]] = Field(default_factory=dict)     # the group's totals (G8)
    advanced_classes: bool = False                                     # its admins switch Advanced for its classes


class GroupPatch(BaseModel):
    plan_ceiling: Optional[CeilingIn] = None
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    kind: Optional[str] = None
    email_domains: Optional[List[str]] = Field(None, max_length=50)
    approval_required: Optional[bool] = None


def _clean_domains(ds: List[str]) -> List[str]:
    out = []
    for d in ds:
        d = d.strip().lower().lstrip("@")
        if not d:
            continue
        if "." not in d or " " in d or "@" in d or len(d) > 120:
            raise HTTPException(422, f"Not an e-mail domain: {d!r} (e.g. iitb.ac.in).")
        if d not in out:
            out.append(d)
    return out


def _clean_ceiling(c: CeilingIn) -> dict:
    from .. import group_plans as GP
    from ..entitlements import REGISTRY
    limits, pool = {}, {}
    for k, v in c.limits.items():
        if k not in GP.GROUP_KEYS:
            raise HTTPException(422, f"{k}: a ceiling covers only {', '.join(GP.GROUP_KEYS)}")
        if v is not None:
            try:
                limits[k] = REGISTRY[k].coerce(v)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
    for k, v in c.pool.items():
        if k not in GP.POOL:
            raise HTTPException(422, f"pool: {', '.join(GP.POOL)}")
        if v is not None:
            if v < 0:
                raise HTTPException(422, f"pool {k}: at least 0")
            pool[k] = int(v) if k == "jobs_per_day" else float(v)
    return {"limits": limits, "pool": pool, "advanced_classes": bool(c.advanced_classes)}


def _check_name(db: Session, name: str, other_than: Optional[str] = None) -> str:
    name = name.strip()
    for (gid, n) in db.query(Group.id, Group.name).all():
        if gid != other_than and n.strip().lower() == name.lower():
            raise HTTPException(409, f"A group called “{n}” exists already.")
    return name


@router.get("/admin/groups")
def admin_groups(admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    return [_group_json(db, g, counts=True) for g in db.query(Group).order_by(Group.name).all()]


@router.post("/admin/groups", status_code=201)
def create_group(body: GroupIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    if body.kind not in GROUP_KINDS:
        raise HTTPException(422, f"kind: one of {', '.join(GROUP_KINDS)}")
    g = Group(name=_check_name(db, body.name), kind=body.kind, email_domains=_clean_domains(body.email_domains),
              approval_required=body.approval_required, allowed_examples=[], created_by=admin.id)
    db.add(g)
    db.flush()
    audit(db, admin.id, "group.created", g.id, group_id=g.id, name=g.name, kind=g.kind, email_domains=g.email_domains)
    db.commit()
    return _group_json(db, g, counts=True)


@router.patch("/admin/groups/{group_id}")
def edit_group(group_id: str, body: GroupPatch, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    g = G.group_or_404(db, group_id)
    changes = {}
    if body.name is not None and body.name.strip() != g.name:
        g.name = changes["name"] = _check_name(db, body.name, g.id)
    if body.kind is not None and body.kind != g.kind:
        if body.kind not in GROUP_KINDS:
            raise HTTPException(422, f"kind: one of {', '.join(GROUP_KINDS)}")
        g.kind = changes["kind"] = body.kind
    if body.email_domains is not None:
        ds = _clean_domains(body.email_domains)
        if ds != list(g.email_domains or []):
            g.email_domains = changes["email_domains"] = ds
    if body.approval_required is not None and body.approval_required != bool(g.approval_required):
        g.approval_required = changes["approval_required"] = body.approval_required
    if body.plan_ceiling is not None:
        ceiling = _clean_ceiling(body.plan_ceiling)
        if ceiling != (g.plan_ceiling or {}):
            g.plan_ceiling = changes["plan_ceiling"] = ceiling
    if changes:
        audit(db, admin.id, "group.changed", g.id, group_id=g.id, **changes)
    db.commit()
    return _group_json(db, g, counts=True)
