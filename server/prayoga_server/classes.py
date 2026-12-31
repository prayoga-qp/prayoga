# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Who may do what with a class and its assignments (classes A1): the one place that decides, as access.py does for
projects.

Roles:
- **Teacher** is a role in a group (groups.py, G3), given by a site admin or a group admin; only teachers make classes,
  in a group where they teach (classes.group_id). The teacher of a class is its owner (classes.owner_id).
- A student approved into a class becomes a student-only member of the class's group (no other rights in it).
- **TA** and **Student** are roles per class (class_members), one role per person per class. A TA is added by the
  teacher. A student asks to join with the class's code (``requested``) and becomes ``active`` when the teacher or a
  TA approves; a removed student's row stays as ``removed`` (their submissions are kept).

ACTIONS says which roles may do each action in a class; ASSIGNMENT_ACTIONS the same for an assignment of it. Someone
who is not an active member gets 404 (a pending request or a removed student included); a member whose role does not
allow the action gets 403 naming the role. A draft class is hidden from its students, and so is a draft assignment.

Admins (a group admin of the class's group: the read-only look only, logged with the group; and removing a TA):
- with PRAYOGA_ADMIN_CAN_VIEW_PROJECTS (default true) they may look at every class, its roster and its downloads
  read-only (ADMIN_VIEW_ACTIONS); each such look is in the audit log (admin.view, "class:<id>");
- they may always grant and withdraw illustrative projects and delete classes and assignments with submissions
  (ADMIN_POWERS; the routes ask for a confirmation and audit it).
"""
from __future__ import annotations

import secrets
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .access import Denied, admin_can_view
from .models import Assignment, ClassMember, SchoolClass, User

ROLES = ("teacher", "ta", "student")
ACTIONS: dict = {
    "view": {"teacher", "ta", "student"},          # the class, its open and closed assignments; a student's own work
    "view_roster": {"teacher", "ta"},              # members, requests, every student's copies and submissions
    "export": {"teacher", "ta"},                   # the submissions as CSV / zip
    "approve_joins": {"teacher", "ta"},            # approve or decline join requests
    "edit": {"teacher"},                           # title, term, open / close, the join code
    "manage_tas": {"teacher"},
    "remove_student": {"teacher"},
    "delete_submissions": {"teacher"},             # "Delete this student's submissions" (with a confirmation)
    "grant": {"teacher"},                          # open an illustrative project to a TA or student (A4)
    "manage_assignments": {"teacher"},             # create, edit, open, close, delete (without submissions)
    "delete": {"teacher"},                         # the class (without submissions; with them: admins only)
    "start": {"student"},                          # my copy of an open assignment
    "submit": {"student"},                         # a snapshot of my copy, while the assignment is open
}
ADMIN_VIEW_ACTIONS = {"view", "view_roster", "export"}
ADMIN_POWERS = {"grant", "delete"}
HIDDEN_FROM_STUDENTS = {"draft"}

# join codes: no 0/O, 1/I/L, so a code read out in class is typed right
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8


def new_join_code(db: Session) -> str:
    """A code no other class has (8 characters: ~10^12 codes)."""
    while True:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        if db.execute(select(SchoolClass.id).where(SchoolClass.join_code == code)).first() is None:
            return code


def normal_code(code: str) -> str:
    """A code as typed ("abcd-efgh ", lower case, spaces or dashes) in its stored form."""
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def membership(db: Session, user: Optional[User], k: Optional[SchoolClass]) -> Optional[ClassMember]:
    if user is None or k is None:
        return None
    return db.query(ClassMember).filter(ClassMember.class_id == k.id, ClassMember.user_id == user.id).one_or_none()


def role_in(db: Session, user: Optional[User], k: Optional[SchoolClass]) -> Optional[str]:
    """teacher / ta / student (active members only), or None."""
    if user is None or k is None:
        return None
    if k.owner_id == user.id:
        return "teacher"
    m = membership(db, user, k)
    if m is None or m.status != "active" or m.role not in ROLES:
        return None
    if m.role == "student" and k.status in HIDDEN_FROM_STUDENTS:
        return None
    return m.role


def allows(role: Optional[str], action: str) -> bool:
    if action not in ACTIONS:
        raise KeyError(f"unknown action {action!r}")
    return role is not None and role in ACTIONS[action]


def _group_admin(db: Session, user: Optional[User], k: SchoolClass, action: str) -> bool:
    """A group admin of the class's group (G4): the same read-only look as a site admin's (logged with the group);
    no other powers (removing a TA is in the route)."""
    from . import groups as G
    if user is None or action not in ADMIN_VIEW_ACTIONS or not admin_can_view() or not G.is_group_admin_of(db, user, k.group_id):
        return False
    from .db import session_factory
    from .models import audit
    try:
        with session_factory()() as s:
            audit(s, user.id, "admin.view", f"class:{k.id}", group_id=k.group_id, need=action, as_group_admin=True)
            s.commit()
    except Exception:  # noqa: BLE001
        import logging
        logging.getLogger(__name__).exception("audit log entry for a group admin's view failed")
    return True


def _admin(db: Session, user: Optional[User], k: SchoolClass, action: str) -> bool:
    if user is not None and not user.is_admin:
        return _group_admin(db, user, k, action)
    if user is None or not user.is_admin:
        return False
    if action in ADMIN_POWERS:
        return True
    if action in ADMIN_VIEW_ACTIONS and admin_can_view():
        from .access import _admin_view
        _admin_view(db, user, "view", f"class:{k.id}")                   # logged, as a project view is
        return True
    return False


def check_class(db: Session, user: Optional[User], k: Optional[SchoolClass], action: str) -> Optional[str]:
    """Raise Denied unless ``user`` may do ``action`` in the class; returns their role (None: an admin's)."""
    if k is None:
        raise Denied(404, "Class not found.")
    role = role_in(db, user, k)
    if role is None:
        if _admin(db, user, k, action):
            return None
        raise Denied(404, "Class not found.")
    if not allows(role, action):
        if _admin(db, user, k, action):
            return None
        raise Denied(403, f"Your role in this class ({role}) does not allow this ({action.replace('_', ' ')}).")
    return role


def check_assignment(db: Session, user: Optional[User], a: Optional[Assignment], action: str) -> Optional[str]:
    """As check_class, for an assignment of the class (``action`` from ACTIONS); a draft assignment is hidden from
    students."""
    if a is None:
        raise Denied(404, "Assignment not found.")
    k = db.get(SchoolClass, a.class_id)
    if k is None:
        raise Denied(404, "Assignment not found.")
    if role_in(db, user, k) == "student" and a.status in HIDDEN_FROM_STUDENTS:
        raise Denied(404, "Assignment not found.")           # a draft: as if it did not exist, whatever the action
    try:
        return check_class(db, user, k, action)
    except Denied as exc:
        if exc.status == 404:
            raise Denied(404, "Assignment not found.") from None
        raise


def class_for(db: Session, user: User, class_id: Optional[str], action: str) -> SchoolClass:
    """The class, or an HTTPException (404 / 403) - for the routes."""
    k = db.get(SchoolClass, class_id) if class_id else None
    try:
        check_class(db, user, k, action)
    except Denied as exc:
        raise HTTPException(exc.status, str(exc)) from None
    return k


def assignment_for(db: Session, user: User, assignment_id: Optional[str], action: str) -> Assignment:
    a = db.get(Assignment, assignment_id) if assignment_id else None
    try:
        check_assignment(db, user, a, action)
    except Denied as exc:
        raise HTTPException(exc.status, str(exc)) from None
    return a


def my_access(db: Session, user: User, k: SchoolClass) -> dict:
    """{"my_role", "my_status", "can": {action: bool}} for the web (no audit entry)."""
    role = role_in(db, user, k)
    m = membership(db, user, k)
    if role is not None:
        can_do = {x: allows(role, x) for x in ACTIONS}
    else:
        can_do = {x: False for x in ACTIONS}
    if user.is_admin:
        for x in ACTIONS:
            can_do[x] = can_do[x] or x in ADMIN_POWERS or (x in ADMIN_VIEW_ACTIONS and admin_can_view())
    else:
        from . import groups as G
        if G.is_group_admin_of(db, user, k.group_id):           # a group admin: the read-only look (G4)
            for x in ACTIONS:
                can_do[x] = can_do[x] or (x in ADMIN_VIEW_ACTIONS and admin_can_view())
    return {"my_role": role, "my_status": m.status if m is not None else None, "can": can_do}


def visible_classes(db: Session, user: User):
    """A query of the classes ``user`` teaches, assists or takes as an active student (drafts not for students)."""
    staff = select(ClassMember.class_id).where(ClassMember.user_id == user.id, ClassMember.role == "ta",
                                               ClassMember.status == "active")
    taking = select(ClassMember.class_id).where(ClassMember.user_id == user.id, ClassMember.role == "student",
                                                ClassMember.status == "active")
    return db.query(SchoolClass).filter(or_(
        SchoolClass.owner_id == user.id, SchoolClass.id.in_(staff),
        SchoolClass.id.in_(taking) & SchoolClass.status.notin_(tuple(HIDDEN_FROM_STUDENTS))))


def new_class(db: Session, user: User, **fields) -> SchoolClass:
    """A new class of ``user`` (a draft with a join code) and its teacher row (flushed, not committed). The caller
    checks that ``user`` is a teacher."""
    k = SchoolClass(owner_id=user.id, join_code=new_join_code(db), **fields)
    db.add(k)
    db.flush()
    db.add(ClassMember(class_id=k.id, user_id=user.id, role="teacher", status="active", decided_by=user.id))
    return k


def require_teacher(db: Session, user: User, group_id: Optional[str] = None) -> str:
    """The group the user makes a class in: ``group_id``, or their only teaching group. 403 without the Teacher role
    (in that group); 422 when they teach in several groups and named none."""
    from . import groups as G
    mine = G.teacher_groups(db, user)
    if not mine:
        raise HTTPException(403, "Making classes needs the Teacher permission: ask for it under Request access.")
    return G.choose(db, group_id, mine, "make a class")


# == teacher requests (classes A4) =====================================================================================
TEACHER_REQUEST = "role.teacher"           # access_requests.limit_key of a request for the Teacher permission


def file_teacher_request(db: Session, user: User, message: str, group_id: Optional[str] = None):
    """A request for the Teacher permission (Request access, or the registration tick box), for an admin to decide;
    None if one is open already. Not committed. ``group_id``: the group asked for (default: the user's only full
    group, if any); its group admins decide it (G4), site admins always may."""
    from .models import AccessRequest, audit
    open_one = db.query(AccessRequest).filter(AccessRequest.user_id == user.id, AccessRequest.status == "open",
                                              AccessRequest.limit_key == TEACHER_REQUEST).first()
    if open_one is not None:
        return None
    if group_id is None:
        from . import groups as G
        full = G.full_groups(db, user)
        group_id = full[0] if len(full) == 1 else None
    r = AccessRequest(user_id=user.id, limit_key=TEACHER_REQUEST, requested_value=None, message=message[:2000],
                      group_id=group_id)
    db.add(r)
    db.flush()
    audit(db, user.id, "access.requested", TEACHER_REQUEST, group_id=group_id)
    return r


# == the illustrative-project block (classes A4; the account switch A5b) ===============================================
# While a user's account has illustrative projects closed (the registration tick box "I'm joining PRAYOGA as a student
# in a course", or an admin), or they are an active student of a class that is not closed, every illustrative project
# and every copy of one (projects.example_id) that they are a member of is hidden from them: left out of the lists and
# refused with 404 on every route. Admins are never blocked. A grant (example_grants, in force until withdrawn) opens one example and the
# user's copies of it, whatever classes they are in. Nothing is deleted; it all comes back when the block ends.
# On an education site (PRAYOGA_SITE=edu; G7) illustrative projects are closed to everyone but site admins ("site"):
# only those the user's groups allow (groups.allowed_examples, chosen by the group admins) are open - and only while
# nothing else closes them (an open class of theirs, the account switch); grants open single ones as before, and a
# teacher grants only from the class's group's subset.
def _cache(db: Session) -> dict:
    return db.info.setdefault("classes_block", {})


def forget(db: Session) -> None:
    """Drop this session's answers of blocked() / granted() (after a change that moves them)."""
    db.info.pop("classes_block", None)


def block_reasons(db: Session, user: Optional[User]) -> list:
    """Why illustrative projects are closed to ``user``: "account" (users.examples_closed, until an admin opens them)
    and / or "class" (an active student of a class that is not closed); [] for nobody and for admins."""
    if user is None or getattr(user, "is_admin", False):
        return []
    from .site import site_type
    out = ["site"] if site_type() == "edu" else []
    out += ["account"] if getattr(user, "examples_closed", False) else []
    c = _cache(db)
    if ("class", user.id) not in c:
        c[("class", user.id)] = db.query(ClassMember.id).join(SchoolClass, SchoolClass.id == ClassMember.class_id) \
            .filter(ClassMember.user_id == user.id, ClassMember.role == "student", ClassMember.status == "active",
                    SchoolClass.status != "closed").first() is not None
    return out + (["class"] if c[("class", user.id)] else [])


def blocked(db: Session, user: Optional[User]) -> bool:
    return bool(block_reasons(db, user))


def granted(db: Session, user: User) -> set:
    """The examples opened to ``user`` by grants in force."""
    from .models import ExampleGrant
    c = _cache(db)
    if ("granted", user.id) not in c:
        c[("granted", user.id)] = {ex for (ex,) in db.query(ExampleGrant.example_id).filter(
            ExampleGrant.user_id == user.id, ExampleGrant.withdrawn_at.is_(None)).all()}
    return c[("granted", user.id)]


def allowed_by_groups(db: Session, user: User) -> set:
    """The illustrative projects the user's groups allow (an edu site; G7): any of their active memberships."""
    from .models import Group, GroupMember
    c = _cache(db)
    if ("allowed", user.id) not in c:
        out = set()
        for (ex,) in db.query(Group.allowed_examples).join(GroupMember, GroupMember.group_id == Group.id).filter(
                GroupMember.user_id == user.id, GroupMember.status == "active").all():
            out |= set(ex or [])
        c[("allowed", user.id)] = out
    return c[("allowed", user.id)]


def opened(db: Session, user: User) -> set:
    """The examples open to a blocked ``user``: their grants, and on an edu site the subset their groups allow when
    nothing but the site closes them."""
    out = set(granted(db, user))
    if block_reasons(db, user) == ["site"]:
        out |= allowed_by_groups(db, user)
    return out


def hides_example(db: Session, user: Optional[User], example_id: Optional[str]) -> bool:
    """Whether the block hides this illustrative project (and copies of it) from ``user``."""
    return bool(example_id) and blocked(db, user) and example_id not in opened(db, user)


def class_blocked(db: Session, user: Optional[User]) -> bool:
    """A student in an open class (the block that classes start and end)."""
    return "class" in block_reasons(db, user)


def hidden_copy_filter(db: Session, user: User):
    """A SQL condition on Project that leaves out the copies the block hides from ``user`` (None: nothing hidden)."""
    from .models import Project
    if not blocked(db, user):
        return None
    ok = opened(db, user)
    cond = Project.example_id.is_(None)
    return or_(cond, Project.example_id.in_(ok)) if ok else cond


def example_link(example_id: str) -> str:
    """The app page of an illustrative project: /m/<module>/examples/<id>."""
    from . import examples as EX
    ex = EX.get_example(example_id) or {}
    slug = {"skfitter": "tight-binding", "wannier": "tight-binding"}.get(ex.get("product") or "skfitter",
                                                                         ex.get("product") or "tight-binding")
    return f"/m/{slug}/examples/{example_id}"


def block_text(db: Session, user: User) -> str:
    """Why illustrative projects are hidden from ``user``, in their words: "while you're a student in <class>", or
    "closed for your account"."""
    reasons = block_reasons(db, user)
    if "class" in reasons:
        titles = [t for (t,) in db.query(SchoolClass.title).join(ClassMember, ClassMember.class_id == SchoolClass.id)
                  .filter(ClassMember.user_id == user.id, ClassMember.role == "student", ClassMember.status == "active",
                          SchoolClass.status != "closed").order_by(SchoolClass.title).all()]
        return "hidden while you're a student in " + ", ".join(f"“{t}”" for t in titles)
    if "account" in reasons:
        return "hidden: illustrative projects are closed for your account"
    if "site" in reasons:
        return "on this education site, only the illustrative projects your group allows are open"
    return ""


def notify_block_changes(db: Session, user_ids, was: dict) -> None:
    """After a change (a class closed or reopened, a student removed, a class deleted): tell each user in ``was``
    ({user id: blocked before}) whose block ended or began."""
    from .models import Notification
    forget(db)
    for uid in user_ids:
        u = db.get(User, uid)
        now = class_blocked(db, u)
        if was.get(uid) and not now:
            db.add(Notification(user_id=uid, kind="class", title="Illustrative projects are back",
                                body="You are no longer a student in an open class: the illustrative projects and "
                                     "your copies of them are shown again.", link="/"))
        elif now and not was.get(uid):
            db.add(Notification(user_id=uid, kind="class", title="Illustrative projects are hidden",
                                body="Illustrative projects and your copies of them are hidden while you are a "
                                     "student in an open class; they come back when the class closes.",
                                link="/classes"))


def blocked_now(db: Session, user_ids) -> dict:
    forget(db)
    return {uid: class_blocked(db, db.get(User, uid)) for uid in user_ids}
