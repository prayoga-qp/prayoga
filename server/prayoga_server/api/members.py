# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Sharing a project (collaboration C2): its members, invitations, roles, leaving and handing it over.

- The owner invites an existing, active account by e-mail or by its exact name, as editor or viewer. The invitation
  is a member row with status "invited" (no access yet) and an in-app notice; the invitee accepts or declines it
  (GET /me/invitations). Only accounts an admin has activated can be invited: an e-mail address is not verified by
  itself (docs/ACCESS.md).
- The owner changes a member's role, removes a member, or hands the project over to an active member (who becomes the
  owner; the old owner stays as editor). A member may leave. Every change is in the audit log, and the people
  concerned get a notice.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import access as A
from .. import classes as K
from ..auth import current_user
from ..db import get_db, utcnow
from ..models import Notification, Project, ProjectMember, User, audit
from . import serialize as S

router = APIRouter(tags=["members"])
SHARED_ROLES = ("editor", "viewer")


def _notify(db: Session, user_id: int, kind: str, title: str, body: str = "", link: Optional[str] = None,
            ref: Optional[str] = None) -> None:
    db.add(Notification(user_id=user_id, kind=kind, title=title[:255], body=body, link=link, ref=ref))


def _blocked_from(db: Session, u: User, p: Project) -> bool:
    """A copy of an illustrative project the class block (or the account switch) hides from ``u``."""
    return K.hides_example(db, u, p.example_id)


def _name(u: Optional[User]) -> str:
    return (u.name or u.email or f"user {u.id}") if u is not None else "someone"


def _row(db: Session, project: Project, user_id: int) -> Optional[ProjectMember]:
    return db.query(ProjectMember).filter(ProjectMember.project_id == project.id,
                                          ProjectMember.user_id == user_id).one_or_none()


def member_view(db: Session, m: ProjectMember, show_email: bool) -> dict:
    u = db.get(User, m.user_id)
    return {"user_id": m.user_id, "name": _name(u), **({"email": u.email} if show_email and u is not None else {}),
            "role": m.role, "status": m.status, "added_by": m.added_by, "created_at": S.ts(m.created_at),
            "accepted_at": S.ts(m.accepted_at)}


@router.get("/projects/{project_id}/members")
def list_members(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The project's members (owner first) and pending invitations. E-mail addresses: for the owner only."""
    p = A.project_for(db, user, project_id, "view")
    rows = db.query(ProjectMember).filter(ProjectMember.project_id == p.id).order_by(ProjectMember.id).all()
    rows.sort(key=lambda m: (m.role != "owner", m.status != "active", m.id))
    owner = A.role_of(db, user, p) == "owner"
    return [member_view(db, m, owner) for m in rows]


class InviteIn(BaseModel):
    who: str = Field(..., min_length=1, max_length=255)       # an e-mail address or the account's exact name
    role: str = "viewer"


def _find(db: Session, who: str) -> User:
    who = who.strip()
    q = db.query(User).filter(User.status == "active")
    found = q.filter(func.lower(User.email) == who.lower()).all() if "@" in who else q.filter(User.name == who).all()
    if len(found) != 1:
        raise HTTPException(404 if not found else 409,
                            "No active account with that e-mail address or name." if not found else
                            "More than one account has that name: invite by e-mail address.")
    return found[0]


@router.post("/projects/{project_id}/members", status_code=201)
def invite(project_id: str, body: InviteIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = A.project_for(db, user, project_id, "manage_members")
    if body.role not in SHARED_ROLES:
        raise HTTPException(422, "role: editor or viewer")
    u = _find(db, body.who)
    if u.id == p.owner_id:
        raise HTTPException(409, "That is the project's owner.")
    if _row(db, p, u.id) is not None:
        raise HTTPException(409, "That account is a member or invited already.")
    if _blocked_from(db, u, p):
        why = ("is a student in an open class" if "class" in K.block_reasons(db, u)
               else "has illustrative projects closed for their account")
        raise HTTPException(409, f"{_name(u)} {why} and cannot open copies of this illustrative project: grant them "
                                 "the example first (the class page, or an administrator), then invite them.")
    m = ProjectMember(project_id=p.id, user_id=u.id, role=body.role, status="invited", added_by=user.id)
    db.add(m)
    _notify(db, u.id, "invitation", f"{_name(user)} invited you to the project “{p.name}” as {body.role}",
            "Accept or decline it here or under Invitations on your projects page.", "/projects", p.id)
    audit(db, user.id, "project.member_invited", p.id, user=u.id, role=body.role)
    db.commit()
    return member_view(db, m, True)


class RoleIn(BaseModel):
    role: str


@router.patch("/projects/{project_id}/members/{user_id}")
def change_role(project_id: str, user_id: int, body: RoleIn, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    p = A.project_for(db, user, project_id, "manage_members")
    if body.role not in SHARED_ROLES:
        raise HTTPException(422, "role: editor or viewer (to make someone the owner, hand the project over)")
    m = _row(db, p, user_id)
    if m is None or m.role == "owner":
        raise HTTPException(404, "Member not found.")
    if m.role != body.role:
        old, m.role = m.role, body.role
        if m.status == "active":
            _notify(db, user_id, "membership", f"Your role in “{p.name}” is now {body.role}",
                link=f"/projects/{p.id}")
        audit(db, user.id, "project.member_role", p.id, user=user_id, role=body.role, was=old)
        db.commit()
    return member_view(db, m, True)


@router.delete("/projects/{project_id}/members/{user_id}")
def remove_member(project_id: str, user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The owner removes a member or withdraws an invitation; a member removes themselves (leaves)."""
    p = db.get(Project, project_id)
    leaving = p is not None and user_id == user.id and A.role_of(db, user, p) in SHARED_ROLES
    if leaving and p.assignment_id:
        raise HTTPException(409, "The members of a class's projects are set by the class.")
    if not leaving:
        p = A.project_for(db, user, project_id, "manage_members")
    m = _row(db, p, user_id)
    if m is None or m.role == "owner" or user_id == p.owner_id:
        raise HTTPException(404 if m is None else 409,
                            "Member not found." if m is None else "The owner cannot leave: hand the project over first.")
    db.delete(m)
    if leaving:
        _notify(db, p.owner_id, "membership", f"{_name(user)} left the project “{p.name}”",
                link=f"/projects/{p.id}")
        audit(db, user.id, "project.member_left", p.id)
    else:
        if m.status == "active":
            _notify(db, user_id, "membership", f"You are no longer a member of “{p.name}”",
                    link="/projects")
        audit(db, user.id, "project.member_removed", p.id, user=user_id, status=m.status)
    db.commit()
    return {"ok": True}


class TransferIn(BaseModel):
    user_id: int


@router.post("/projects/{project_id}/transfer")
def transfer(project_id: str, body: TransferIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Hand the project over to an active member: they become its owner, the old owner stays as editor. (The
    project's storage then counts for the new owner; jobs keep counting for whoever started them.)"""
    p = A.project_for(db, user, project_id, "manage_members")
    m = _row(db, p, body.user_id)
    if m is None or m.status != "active" or m.role == "owner":
        raise HTTPException(404, "Hand the project over to one of its active members.")
    mine = _row(db, p, user.id)
    if mine is None:                                     # a project from before its owner row (should not happen)
        mine = ProjectMember(project_id=p.id, user_id=user.id, role="owner", status="active", added_by=user.id)
        db.add(mine)
    mine.role, m.role, p.owner_id = "editor", "owner", body.user_id
    _notify(db, body.user_id, "membership", f"{_name(user)} handed the project “{p.name}” over to you",
            "You are its owner now; they stay as editor.", f"/projects/{p.id}")
    audit(db, user.id, "project.transferred", p.id, to=body.user_id)
    db.commit()
    return {"ok": True, "owner_id": p.owner_id}


# == the invitee's side ===============================================================================================
@router.get("/me/invitations")
def my_invitations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(ProjectMember).filter(ProjectMember.user_id == user.id, ProjectMember.status == "invited") \
        .order_by(ProjectMember.created_at.desc()).all()
    out = []
    for m in rows:
        p = db.get(Project, m.project_id)
        if p is not None:
            hidden = _blocked_from(db, user, p)
            out.append({"project_id": p.id, "project": p.name, "product": p.product, "role": m.role,
                        "invited_by": _name(db.get(User, m.added_by)) if m.added_by else None,
                        "created_at": S.ts(m.created_at), "hidden": hidden,
                        "hidden_reason": K.block_text(db, user) if hidden else ""})
    return out


def _invitation(db: Session, user: User, project_id: str) -> tuple:
    m = db.query(ProjectMember).filter(ProjectMember.project_id == project_id, ProjectMember.user_id == user.id,
                                       ProjectMember.status == "invited").one_or_none()
    p = db.get(Project, project_id) if m is not None else None
    if m is None or p is None:
        raise HTTPException(404, "Invitation not found.")
    return m, p


@router.post("/me/invitations/{project_id}/accept")
def accept(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m, p = _invitation(db, user, project_id)
    if _blocked_from(db, user, p):
        raise HTTPException(403, f"This copy of an illustrative project is {K.block_text(db, user)}: it cannot be "
                                 "opened now. Ask for a grant of the example, or decline.")
    m.status, m.accepted_at = "active", utcnow()
    _notify(db, p.owner_id, "membership", f"{_name(user)} joined the project “{p.name}” as {m.role}",
            link=f"/projects/{p.id}")
    audit(db, user.id, "project.invitation_accepted", p.id, role=m.role)
    db.commit()
    return S.project(p)


@router.post("/me/invitations/{project_id}/decline")
def decline(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m, p = _invitation(db, user, project_id)
    db.delete(m)
    _notify(db, p.owner_id, "membership", f"{_name(user)} declined the invitation to “{p.name}”",
            link=f"/projects/{p.id}")
    audit(db, user.id, "project.invitation_declined", p.id)
    db.commit()
    return {"ok": True}
