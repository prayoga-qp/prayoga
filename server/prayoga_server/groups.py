# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Groups (G3): who belongs to which group, and the roles that live in a group.

- **Membership** (group_members): ``active`` or ``pending`` (waiting for a group admin). A user joins by asking
  (``request``), by the e-mail domain at the first login (``domain``: pending unless the group needs no approval), as
  a student through a class (``class``: active, ``student_only``), or is added by a group admin or a site admin
  (``admin``). ``upgrade``: put there by migration 0022.
- **student_only** members have no rights in the group beyond being students in its classes (decided 16 Dec).
- **Roles in a group** (full, active members only): group admin (appointed by a site admin), Teacher (makes classes
  in the group), Study coordinator. ``users.is_teacher`` / ``users.is_study_coordinator`` are no longer read; a role in
  any group is what the API reports as ``is_teacher`` / ``is_study_coordinator``.
- Classes and studies belong to a group (``group_id``). A site without groups (a new install before the site admin
  makes one) keeps studies without a group.
"""
from __future__ import annotations

from typing import Iterable, List, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .db import utcnow
from .models import Group, GroupMember, User, audit

ROLES = ("is_teacher", "is_study_coordinator", "is_group_admin")


def member(db: Session, user_id: int, group_id: str) -> Optional[GroupMember]:
    return db.query(GroupMember).filter(GroupMember.group_id == group_id, GroupMember.user_id == user_id).one_or_none()


def memberships(db: Session, user: User, active: bool = True) -> List[GroupMember]:
    q = db.query(GroupMember).filter(GroupMember.user_id == user.id)
    if active:
        q = q.filter(GroupMember.status == "active")
    return q.all()


def _with_role(db: Session, user: User, role: str) -> List[str]:
    return [m.group_id for m in memberships(db, user) if not m.student_only and getattr(m, role)]


def teacher_groups(db: Session, user: User) -> List[str]:
    """The groups in which ``user`` may make classes."""
    return _with_role(db, user, "is_teacher")


def coordinator_groups(db: Session, user: User) -> List[str]:
    return _with_role(db, user, "is_study_coordinator")


def admin_groups(db: Session, user: User) -> List[str]:
    """The groups ``user`` is a group admin of."""
    return _with_role(db, user, "is_group_admin")


def full_groups(db: Session, user: User) -> List[str]:
    """The groups ``user`` is an active, full (not student-only) member of."""
    return [m.group_id for m in memberships(db, user) if not m.student_only]


def is_teacher(db: Session, user: User) -> bool:
    return bool(teacher_groups(db, user))


def is_coordinator(db: Session, user: User, group_id: Optional[str] = None) -> bool:
    """A Study coordinator (in ``group_id``, or in any group when it is None or the thing has no group)."""
    groups = coordinator_groups(db, user)
    return group_id in groups if group_id else bool(groups)


def can_manage(db: Session, user: User, group_id: str) -> bool:
    """A site admin, or a group admin of ``group_id``."""
    return user.is_admin or group_id in admin_groups(db, user)


def group_or_404(db: Session, group_id: str) -> Group:
    g = db.get(Group, group_id)
    if g is None:
        raise HTTPException(404, "Group not found.")
    return g


def choose(db: Session, given: Optional[str], options: Iterable[str], what: str) -> Optional[str]:
    """The group of something new: ``given`` when set (it must be one of ``options``); else the only option; else,
    when the site has exactly one group, that one (if allowed: ``options`` None means any group); 422 when there is
    a choice to make; None when the site has no groups at all."""
    opts = None if options is None else list(dict.fromkeys(options))
    if given:
        group_or_404(db, given)
        if opts is not None and given not in opts:
            raise HTTPException(403, f"You cannot {what} in that group.")
        return given
    if opts is not None and len(opts) == 1:
        return opts[0]
    all_groups = [g for (g,) in db.query(Group.id).all()]
    if not all_groups:
        return None
    if len(all_groups) == 1 and (opts is None or all_groups[0] in opts):
        return all_groups[0]
    if opts is not None and not opts:
        raise HTTPException(403, f"You cannot {what} in any group.")
    raise HTTPException(422, f"Choose the group to {what} in (group_id).")


def target_group(db: Session, user: User, given: Optional[str], what: str) -> str:
    """The group in which ``user`` gets a role (or a request is decided): ``given``; else the user's only full group;
    else, when the user is in none, the site's only group. 422 when there is a choice to make or no group at all."""
    if given:
        group_or_404(db, given)
        return given
    full = full_groups(db, user)
    if len(full) == 1:
        return full[0]
    if not full:
        only = [g for (g,) in db.query(Group.id).limit(2).all()]
        if len(only) == 1:
            return only[0]
        if not only:
            raise HTTPException(422, f"There are no groups yet: make one (Admin -> Groups) to {what}.")
    raise HTTPException(422, f"Choose the group to {what} in (group_id).")


def ensure_member(db: Session, user: User, group_id: str, actor_id: Optional[int], joined_by: str,
                  student_only: bool = False) -> GroupMember:
    """An active membership of ``user`` in the group (made, or a pending one approved). An existing student-only
    membership becomes full when ``student_only`` is False."""
    m = member(db, user.id, group_id)
    if m is None:
        m = GroupMember(group_id=group_id, user_id=user.id, status="active", student_only=student_only,
                        joined_by=joined_by, approved_by=actor_id, approved_at=utcnow())
        db.add(m)
        db.flush()
        audit(db, actor_id, "group.member_added", group_id, group_id=group_id, user=user.id, joined_by=joined_by,
              student_only=student_only)
        return m
    if m.status != "active":
        m.status, m.approved_by, m.approved_at = "active", actor_id, utcnow()
        m.student_only = student_only
        audit(db, actor_id, "group.member_approved", group_id, group_id=group_id, user=user.id, student_only=student_only)
    elif m.student_only and not student_only:
        m.student_only = False
        audit(db, actor_id, "group.member_full", group_id, group_id=group_id, user=user.id)
    return m


def set_role(db: Session, actor: User, user: User, group_id: str, role: str, on: bool) -> bool:
    """Turns a role (is_teacher / is_study_coordinator / is_group_admin) on or off in a group, making ``user`` a full
    member first when it is turned on. True if it changed. Logged."""
    assert role in ROLES
    m = member(db, user.id, group_id)
    if on:
        m = ensure_member(db, user, group_id, actor.id, "admin")
    if m is None or bool(getattr(m, role)) == on:
        return False
    setattr(m, role, on)
    audit(db, actor.id, "group.role", group_id, group_id=group_id, user=user.id, role=role.removeprefix("is_"), on=on)
    return True


def join_by_domain(db: Session, user: User) -> None:
    """At the first login: the groups whose e-mail domains include the user's - a pending membership (active when the
    group needs no approval)."""
    domain = (user.email or "").rsplit("@", 1)[-1].lower() if "@" in (user.email or "") else ""
    if not domain:
        return
    for g in db.query(Group).all():
        if domain in [d.strip().lower().lstrip("@") for d in (g.email_domains or [])] and member(db, user.id, g.id) is None:
            pending = bool(g.approval_required)
            db.add(GroupMember(group_id=g.id, user_id=user.id, status="pending" if pending else "active",
                               joined_by="domain", approved_at=None if pending else utcnow()))
            audit(db, None, "group.member_domain", g.id, group_id=g.id, user=user.id, pending=pending)


def view(db: Session, user: User) -> list:
    """The user's groups for /me and the admin user page: [{id, name, kind, status, student_only, roles...}]."""
    out = []
    for m in memberships(db, user, active=False):
        g = db.get(Group, m.group_id)
        if g is None:
            continue
        out.append({"id": g.id, "name": g.name, "kind": g.kind, "status": m.status, "student_only": bool(m.student_only),
                    "group_admin": bool(m.is_group_admin), "teacher": bool(m.is_teacher),
                    "study_coordinator": bool(m.is_study_coordinator)})
    return sorted(out, key=lambda x: x["name"].lower())


# == scoping (G4): what a group admin sees and does ====================================================================
# Site admins see and do everything. A group admin works only within the groups they administer: the users who are
# members of them (any status, students included), the access requests made in them, their classes and studies (read-
# only views, logged), and the audit entries tagged with them. Site-wide things (plans, jobs, other users' projects,
# clean-up, structure databases, parameter sets, illustrative projects, feedback) stay with the site admins.
def scope(db: Session, user: User) -> Optional[List[str]]:
    """None for a site admin (everything); else the groups ``user`` administers ([] for nobody's admin)."""
    return None if user.is_admin else admin_groups(db, user)


def manager_user(db: Session, user: User) -> List[str]:
    """403 unless a site admin or a group admin; returns the scope (None: all)."""
    s = scope(db, user)
    if s is not None and not s:
        raise HTTPException(403, "Administrators only.")
    return s


def users_in(db: Session, groups: List[str]):
    """A query of the ids of the members (any status) of ``groups``."""
    return db.query(GroupMember.user_id).filter(GroupMember.group_id.in_(groups or ["-"]))


def in_scope(db: Session, groups: Optional[List[str]], user_id: int) -> bool:
    if groups is None:
        return True
    return db.query(GroupMember.id).filter(GroupMember.group_id.in_(groups or ["-"]),
                                           GroupMember.user_id == user_id).first() is not None


def site_only(groups: Optional[List[str]], what: str = "This") -> None:
    if groups is not None:
        raise HTTPException(403, f"{what} is for site administrators.")


def is_group_admin_of(db: Session, user: User, group_id: Optional[str]) -> bool:
    """A group admin (not a site admin) of ``group_id``."""
    return bool(group_id) and not user.is_admin and group_id in admin_groups(db, user)
