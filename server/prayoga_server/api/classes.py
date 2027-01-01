# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Classes and their assignments (classes A3). The rules are in prayoga_server/classes.py, the copies in copying.py;
the plan in docs (claude/assignments-plan.md until the guide is written).

Classes
- A teacher (the Teacher role in a group, G3) makes a class in that group: title, term; a draft with a join code.
- draft -> open -> closed, closed -> open; open -> draft only while no student has asked to join.
- Joining: an active account sends the class's code (while the class is open) and waits; the teacher or a TA
  approves (the student becomes active) or declines (the request goes; asking again is allowed). The student is told
  either way; the teacher and the TAs are told of each request.
- TAs: the teacher adds them by e-mail address or exact name (active accounts; one role per person per class). A TA
  sees the roster and every student's copy and snapshot read-only, and approves or declines requests.
- Removing a TA: their view of the copies goes. Removing a student: their row stays as "removed" (the block of
  illustrative projects ends for that class), their working copies become ordinary projects of theirs, their
  snapshots stay (course records), read-only and seen by the teacher and the TAs.
- "Delete this student's submissions": the teacher only, with the number of snapshots shown (a stale page cannot
  delete more than it showed).
- Deleting a class: the teacher only while none of its assignments has a submission; with submissions an admin only,
  with their number. The snapshots go; the students' copies stay theirs.
- Downloads (teacher, TAs, admins): the submissions as CSV, or as a zip with the CSV, each snapshot's files and its
  calculations (jobs.json).

Assignments (of a class)
- The template is a project the teacher owns (not a student's copy or a snapshot).
- draft (teacher and TAs only) -> open -> closed, closed -> open; open -> draft only before any student started.
- Start (open assignment, open class): the student's copy of the template's inputs and set-up, without results; it
  counts against the student's plan; the teacher and the TAs are its viewers; sharing is off. Starting again returns
  the copy.
- Submit (open assignment, open class): a read-only snapshot of the copy with its results; late after the due date
  (not refused); again allowed, the latest counts; not while a calculation of the copy is queued or running.
- Deleting an assignment: as for a class (teacher without submissions; admin with their number).

Every change, deletion and download is in the audit log.
"""
from __future__ import annotations

import csv
import datetime
import io
import json
import os
import tempfile
import zipfile
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from .. import access as P
from .. import classes as K
from .. import copying as C
from ..auth import current_user
from ..db import get_db, utcnow
from ..entitlements import LimitError, user_limits
from ..models import (ACTIVE_JOB_STATUSES, CLASS_STATUSES, Assignment, AssignmentCopy, AuditLog, ClassMember,
                      ExampleGrant, Job, Notification, Project, ProjectMember, SchoolClass, StoredFile, Submission,
                      User, audit)
from ..quotas import MB, check_account, check_new_project, usage
from . import serialize as S
from .members import _find, _name

router = APIRouter(tags=["classes"])
TRANSITIONS = {("draft", "open"), ("open", "closed"), ("closed", "open"), ("open", "draft")}


# == helpers ==========================================================================================================
def _notify(db: Session, user_id: int, title: str, body: str = "", link: Optional[str] = None,
            kind: str = "class") -> None:
    db.add(Notification(user_id=user_id, kind=kind, title=title[:255], body=body, link=link))


def snapshot_name(a: Assignment, student: Optional[User], n: int) -> str:
    """A submitted snapshot's name (the page title, the browser tab, the zip): "<assignment> — <student> — submission n"."""
    return f"{a.title} — {_name(student)} — submission {n}"[:255]


def snapshot_view(db: Session, viewer: User, p: Project) -> Optional[dict]:
    """A submitted snapshot's header: who submitted it, when, which of their submissions it is, on time or late against
    the due date then, the note, and the ways on (the assignment, the student's working copy, their other submissions).
    The e-mail address for the class's teacher, TAs and administrators only."""
    s = db.query(Submission).filter(Submission.project_id == p.id).one_or_none()
    a = db.get(Assignment, s.assignment_id) if s is not None else None
    if s is None or a is None:
        return None
    student = db.get(User, s.student_id)
    mine = viewer.id == s.student_id
    k = db.get(SchoolClass, a.class_id)
    staff = viewer.role == "admin" or (k is not None and viewer.id in _staff(db, k))
    subs = _submissions_q(db, [a.id], s.student_id).order_by(Submission.submitted_at, Submission.id).all()
    n = next((i + 1 for i, x in enumerate(subs) if x.id == s.id), len(subs))
    row = db.query(AssignmentCopy).filter(AssignmentCopy.assignment_id == a.id,
                                          AssignmentCopy.student_id == s.student_id).one_or_none()
    copy = db.get(Project, row.project_id) if row is not None and row.project_id else None
    copy_ok = copy is not None and copy.assignment_id == a.id and (mine or staff)
    return {"submission_id": s.id, "assignment_id": a.id, "assignment": a.title, "class_id": a.class_id,
            "class_title": k.title if k else "",
            "student_id": s.student_id, "student": _name(student), "mine": mine,
            "roll_number": db.query(ClassMember.roll_number).filter(
                ClassMember.class_id == a.class_id, ClassMember.user_id == s.student_id).scalar() or "",
            **({"email": student.email} if staff and student is not None and student.email != _name(student) else {}),
            "submitted_at": S.ts(s.submitted_at), "n": n, "m": len(subs), "late": bool(s.late),
            "due_at": S.ts(s.due_at), "note": s.note, "student_removed": db.query(ClassMember.id).filter(
                ClassMember.class_id == a.class_id, ClassMember.user_id == s.student_id,
                ClassMember.status == "removed").first() is not None,
            "copy_id": copy.id if copy_ok else None,
            "title": f"{a.title} — {'you' if mine else _name(student)} — submission {n}",
            "others": [{"project_id": x.project_id, "n": i + 1, "submitted_at": S.ts(x.submitted_at), "late": bool(x.late)}
                       for i, x in enumerate(subs) if x.id != s.id and x.project_id],
            "answers": s.answers, "runs": s.runs, **guides_for_snapshot(db, a, staff, mine)}


def guides_now(a: Assignment) -> bool:
    """Whether the assignment's students see its marking guides now (on their own submission pages)."""
    setting = a.guides_to_students or "never"
    return setting == "always" or (setting == "released" and a.marks_released_at is not None)


def guides_for_snapshot(db: Session, a: Assignment, staff: bool, mine: bool) -> dict:
    """The marking guides on a submission's page ({question id: guide}, the questions as they are now): for the
    teacher, TAs and admins; for the student who submitted it only as the assignment's setting allows."""
    show = guides_now(a)
    if not (staff or (mine and show)):
        return {}
    from .answers import questions_of
    guides = {q.id: q.marking_guide for q in questions_of(db, a.id) if (q.marking_guide or "").strip()}
    return {"marking_guides": guides, "guides_to_students": a.guides_to_students or "never",
            "guides_shown_to_students": show} if guides else {}


def grant_text(db: Session, u: Optional[User], name: str, reason: str, example_id: Optional[str] = None) -> str:
    """What a grant's notice tells the person to do: open the illustrative project, or find their copy."""
    again = " again" if u is not None and K.blocked(db, u) else ""
    has_copy = u is not None and example_id is not None and db.query(Project.id).filter(
        Project.owner_id == u.id, Project.example_id == example_id).first() is not None
    where = " Open it from Illustrative projects" + (", or find your copy under Projects." if has_copy else ".")
    return f"“{name}” is open to you{again}.{where}" + (f"\nReason: {reason}" if reason else "")


def _naive_utc(t: Optional[datetime.datetime]) -> Optional[datetime.datetime]:
    if t is not None and t.tzinfo is not None:
        t = t.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return t


def _staff(db: Session, k: SchoolClass) -> list:
    """The teacher and the active TAs of the class (their ids)."""
    tas = [uid for (uid,) in db.query(ClassMember.user_id).filter(
        ClassMember.class_id == k.id, ClassMember.role == "ta", ClassMember.status == "active").all()]
    return [k.owner_id] + [u for u in tas if u != k.owner_id]


def _active_students(db: Session, k: SchoolClass) -> list:
    return [uid for (uid,) in db.query(ClassMember.user_id).filter(
        ClassMember.class_id == k.id, ClassMember.role == "student", ClassMember.status == "active").all()]


def _assignments(db: Session, k: SchoolClass) -> list:
    return db.query(Assignment).filter(Assignment.class_id == k.id).order_by(Assignment.created_at, Assignment.id).all()


def _class_projects(db: Session, k: SchoolClass, student_id: Optional[int] = None) -> list:
    """The students' copies and snapshots of the class's assignments (of one student)."""
    ids = [a.id for a in _assignments(db, k)]
    if not ids:
        return []
    q = db.query(Project).filter(Project.assignment_id.in_(ids))
    if student_id is not None:
        q = q.filter(Project.owner_id == student_id)
    return q.all()


def _add_viewers(db: Session, project: Project, user_ids: list, by: int) -> None:
    have = {uid for (uid,) in db.query(ProjectMember.user_id).filter(ProjectMember.project_id == project.id).all()}
    for uid in user_ids:
        if uid not in have and uid != project.owner_id:
            db.add(ProjectMember(project_id=project.id, user_id=uid, role="viewer", status="active", added_by=by,
                                 accepted_at=utcnow()))


def _remove_viewers(db: Session, project_ids: list, user_ids: list) -> None:
    if project_ids and user_ids:
        db.query(ProjectMember).filter(ProjectMember.project_id.in_(project_ids), ProjectMember.user_id.in_(user_ids),
                                       ProjectMember.role == "viewer").delete(synchronize_session=False)


def _release(db: Session, p: Project, staff: list) -> None:
    """A student's working copy leaves its assignment: an ordinary project of theirs (sharing back on)."""
    _remove_viewers(db, [p.id], staff)
    p.assignment_id = None


def _delete_project(db: Session, p: Project) -> int:
    from .projects import remove_project
    return remove_project(db, p)


def _submissions_q(db: Session, assignment_ids: list, student_id: Optional[int] = None):
    q = db.query(Submission).filter(Submission.assignment_id.in_(assignment_ids or ["-"]))
    if student_id is not None:
        q = q.filter(Submission.student_id == student_id)
    return q


def _delete_snapshots(db: Session, subs: list) -> int:
    """Delete these submissions and their snapshot projects; the number of snapshots deleted."""
    n = 0
    for s in subs:
        p = db.get(Project, s.project_id) if s.project_id else None
        if p is not None:
            _delete_project(db, p)
            n += 1
        db.delete(s)
    return n


def _template(db: Session, user: User, project_id: Optional[str]) -> Optional[Project]:
    if not project_id:
        return None
    p = P.project_for(db, user, project_id, "view")
    if P.role_of(db, user, p) != "owner":
        raise HTTPException(403, "Hand out a project you own (make a copy of it first if it is someone else's).")
    if p.assignment_id or p.frozen_at:
        raise HTTPException(409, "A student's copy or a submitted snapshot cannot be a template.")
    return p


def _confirm(given: Optional[int], count: int, what: str) -> None:
    if given != count:
        raise HTTPException(409, f"{what}: confirm with the number of submissions ({count}).")


# == views ============================================================================================================
def submission_view(s: Submission, removed: bool = False) -> dict:
    return {"id": s.id, "assignment_id": s.assignment_id, "student_id": s.student_id, "project_id": s.project_id,
            "from_project_id": s.from_project_id, "submitted_at": S.ts(s.submitted_at), "late": bool(s.late),
            "due_at": S.ts(s.due_at), "note": s.note, "student_removed": removed}


def _marks_of(db: Session, s: Submission) -> dict:
    """A submission's marks in short (the lists of submissions): {"marks": {total, max_total}} when it has any."""
    from .marks import summary
    sm = summary(db, s)
    return {"marks": {"total": sm["total"], "max_total": sm["max_total"]}} if sm["marked"] else {}


def member_view(db: Session, m: ClassMember, show_email: bool) -> dict:
    u = db.get(User, m.user_id)
    out = {"user_id": m.user_id, "name": _name(u), **({"email": u.email} if show_email and u else {}),
           "role": m.role, "status": m.status, "message": m.message, "roll_number": m.roll_number or "",
           "requested_at": S.ts(m.requested_at),
           "decided_at": S.ts(m.decided_at), "removed_at": S.ts(m.removed_at)}
    if m.role == "ta":                    # a TA from outside the class's group (a co-teacher elsewhere; G4)
        k = db.get(SchoolClass, m.class_id)
        out["outside_group"] = bool(k is not None and k.group_id and m.user_id not in _full_members(db, k.group_id))
    return out


def _other_groups(db: Session, user_id: int, but: Optional[str]) -> list:
    """The groups a user is an active full member of, other than ``but``."""
    from ..models import GroupMember
    return [g for (g,) in db.query(GroupMember.group_id).filter(GroupMember.user_id == user_id,
                                                                 GroupMember.status == "active",
                                                                 GroupMember.student_only.is_(False)).all() if g != but]


def _full_members(db: Session, group_id: str) -> set:
    from ..models import GroupMember
    return {u for (u,) in db.query(GroupMember.user_id).filter(GroupMember.group_id == group_id,
                                                                GroupMember.status == "active",
                                                                GroupMember.student_only.is_(False)).all()}


def assignment_view(db: Session, user: User, a: Assignment, role: Optional[str], full: bool = False) -> dict:
    tpl = db.get(Project, a.template_project_id) if a.template_project_id else None
    out = {"id": a.id, "class_id": a.class_id, "title": a.title, "description": a.description, "status": a.status,
           "due_at": S.ts(a.due_at), "created_at": S.ts(a.created_at), "updated_at": S.ts(a.updated_at),
           "marks_released_at": S.ts(a.marks_released_at),
           "marks_released_by": _name(db.get(User, a.marks_released_by)) if a.marks_released_by else None}
    if full:
        from .answers import questions_view
        out["due_history"] = due_history(db, a)
        out["questions"] = questions_view(db, a.id, staff=role != "student")
    if role == "student":
        c = db.query(AssignmentCopy).filter(AssignmentCopy.assignment_id == a.id,
                                            AssignmentCopy.student_id == user.id).one_or_none()
        copy = db.get(Project, c.project_id) if c is not None and c.project_id else None
        mine = copy is not None and copy.assignment_id == a.id
        out["my_copy"] = {"id": copy.id, "name": copy.name, "product": copy.product} if mine else None
        out["my_submissions"] = [{**submission_view(s), **(_marks_of(db, s) if a.marks_released_at else {})}
                                 for s in _submissions_q(db, [a.id], user.id)
                                 .order_by(Submission.submitted_at.desc(), Submission.id.desc()).all()]
    else:                                                    # teacher, TA, admin
        out["template"] = {"id": tpl.id, "name": tpl.name, "product": tpl.product} if tpl is not None else None
        out["guides_to_students"] = a.guides_to_students or "never"
        if a.package_key:                                    # made from a course package (G9b): "vN available"
            from .. import packages as PK
            out["package"] = {"id": a.package_id, "key": a.package_key, "item": a.package_item,
                              "version": a.package_version, "newer": PK.newer_version(db, user, a),
                              "library": PK.library_name(db, a.package_id)}
        out["copies"] = db.query(func.count(AssignmentCopy.id)).filter(AssignmentCopy.assignment_id == a.id).scalar()
        out["submitted"] = db.query(func.count(func.distinct(Submission.student_id))).filter(
            Submission.assignment_id == a.id).scalar()
        out["submissions"] = _submissions_q(db, [a.id]).count()
        out["students_total"] = len(_active_students(db, db.get(SchoolClass, a.class_id)))
        if full:
            out["students"] = _assignment_table(db, a)
    return out


def due_history(db: Session, a: Assignment) -> list:
    """The assignment's due dates over time, from the audit log: [{at, by, from, to}] oldest first ("from" of the first
    change is the due date at creation)."""
    rows = db.query(AuditLog).filter(AuditLog.target == a.id,
                                     AuditLog.action.in_(("assignment.created", "assignment.updated"))) \
        .order_by(AuditLog.at, AuditLog.id).all()
    out, current = [], None
    for r in rows:
        d = r.detail or {}
        if "due_at" not in d:
            continue
        if r.action == "assignment.created":
            current = d["due_at"]
            continue
        who = db.get(User, r.actor_id) if r.actor_id else None
        out.append({"at": S.ts(r.at), "by": _name(who) if who else None, "from": d.get("due_was", current),
                    "to": d["due_at"]})
        current = d["due_at"]
    return out


def next_due(db: Session, user: User, k: SchoolClass, role: Optional[str]) -> Optional[dict]:
    """The class's next due date: for a student the earliest open assignment with a due date they have not submitted;
    for the teacher and the TAs the earliest open assignment with a due date (overdue once it has passed)."""
    if k.status != "open":
        return None
    q = db.query(Assignment).filter(Assignment.class_id == k.id, Assignment.status == "open",
                                    Assignment.due_at.isnot(None))
    if role == "student":
        done = db.query(Submission.assignment_id).filter(Submission.student_id == user.id)
        q = q.filter(Assignment.id.notin_(done))
    a = q.order_by(Assignment.due_at, Assignment.id).first()
    if a is None:
        return None
    return {"assignment_id": a.id, "title": a.title, "due_at": S.ts(a.due_at), "overdue": a.due_at < utcnow()}


def _assignment_table(db: Session, a: Assignment) -> list:
    """One row per student of the class (active and removed): their copy, its last calculation, their submissions."""
    rows = db.query(ClassMember).filter(ClassMember.class_id == a.class_id, ClassMember.role == "student",
                                        ClassMember.status.in_(("active", "removed"))) \
        .order_by(ClassMember.requested_at, ClassMember.id).all()
    out = []
    for m in rows:
        u = db.get(User, m.user_id)
        c = db.query(AssignmentCopy).filter(AssignmentCopy.assignment_id == a.id,
                                            AssignmentCopy.student_id == m.user_id).one_or_none()
        copy = db.get(Project, c.project_id) if c is not None and c.project_id else None
        copy = copy if copy is not None and copy.assignment_id == a.id else None
        last = db.query(Job).filter(Job.project_id == copy.id).order_by(Job.created_at.desc()).first() \
            if copy is not None else None
        subs = _submissions_q(db, [a.id], m.user_id).order_by(Submission.submitted_at.desc(), Submission.id.desc()).all()
        out.append({"user_id": m.user_id, "name": _name(u), "email": u.email if u else None, "status": m.status,
                    "roll_number": m.roll_number or "",
                    "copy": {"id": copy.id, "updated_at": S.ts(copy.updated_at),
                             "started_at": S.ts(c.started_at)} if copy is not None else None,
                    "last_job": {"kind": last.kind, "status": last.status, "at": S.ts(last.created_at)}
                    if last is not None else None,
                    "submissions": [{**submission_view(s, m.status == "removed"), **_marks_of(db, s)} for s in subs]})
    return out


def class_view(db: Session, user: User, k: SchoolClass, full: bool = False) -> dict:
    acc = K.my_access(db, user, k)
    staff_view = acc["can"]["view_roster"]
    out = {"id": k.id, "title": k.title, "term": k.term, "status": k.status, "teacher": _name(db.get(User, k.owner_id)),
           "teacher_id": k.owner_id, "advanced": bool(k.advanced), "created_at": S.ts(k.created_at),
           "updated_at": S.ts(k.updated_at), "group_id": k.group_id, **acc}
    if k.group_id:
        from .. import groups as G
        from ..models import Group
        g = db.get(Group, k.group_id)
        out["group"] = g.name if g else None
        out["group_admin"] = G.is_group_admin_of(db, user, k.group_id)      # may remove TAs (G4)
    from ..site import site_type
    if acc["can"].get("grant") and site_type() == "edu" and not user.is_admin:
        # an edu site: a teacher grants only what the class's group allows (G7); the dialog lists these
        from ..models import Group
        g = db.get(Group, k.group_id) if k.group_id else None
        out["grantable_examples"] = sorted((g.allowed_examples or []) if g else [])
    out["next_due"] = next_due(db, user, k, acc["my_role"]) if acc["can"]["view"] else None
    if staff_view:                                    # similar answers (1.0.1): staff only
        from .. import similarity as SIM
        out["similarity_threshold"] = k.similarity_threshold
        out["similarity_containment"] = k.similarity_containment
        out["similarity_defaults"] = {"threshold": SIM.DEFAULT_THRESHOLD, "containment": SIM.DEFAULT_CONTAINMENT}
    if acc["my_role"] == "student":
        mine = K.membership(db, user, k)
        out["my_roll_number"] = mine.roll_number if mine is not None else ""
    counts = dict(db.query(ClassMember.status, func.count(ClassMember.id)).filter(
        ClassMember.class_id == k.id, ClassMember.role == "student").group_by(ClassMember.status).all())
    out["students"] = counts.get("active", 0)
    if staff_view:
        out["requests"] = counts.get("requested", 0)
        out["removed"] = counts.get("removed", 0)
    if acc["can"]["edit"]:
        out["join_code"] = k.join_code
    if acc["my_role"] in ("teacher", "ta", "student"):
        from .study import study_status
        # the research study: nothing when it is off; "on" or "paused" (no approval valid today) when it is on
        out["study"] = study_status(db, k)
        if acc["my_role"] == "teacher":
            out["study_requested_at"] = S.ts(k.study_requested_at)
    if full:
        role = acc["my_role"]
        assignments = _assignments(db, k)
        if role == "student":
            assignments = [a for a in assignments if a.status not in K.HIDDEN_FROM_STUDENTS]
        out["assignments"] = [assignment_view(db, user, a, role) for a in assignments]
        if staff_view:
            rows = db.query(ClassMember).filter(ClassMember.class_id == k.id) \
                .order_by(ClassMember.requested_at, ClassMember.id).all()
            per = dict(_submissions_q(db, [a.id for a in assignments]).with_entities(
                Submission.student_id, func.count(Submission.id)).group_by(Submission.student_id).all())
            from .study import consents_for_staff
            consents = consents_for_staff(db, k)          # nothing until the study coordinator releases it
            out["members"] = [{**member_view(db, m, True), "submissions": per.get(m.user_id, 0),
                               **({"consented": consents.get(m.user_id, False)} if consents is not None
                                  and m.role == "student" else {})} for m in rows]
            out["consent_released"] = consents is not None
            out["grants"] = [grant_view(db, g) for g in db.query(ExampleGrant).filter(ExampleGrant.class_id == k.id)
                             .order_by(ExampleGrant.withdrawn_at.isnot(None), ExampleGrant.granted_at.desc(),
                                       ExampleGrant.id.desc()).all()]                     # in force first
            out["submissions_total"] = _submissions_q(db, [a.id for a in _assignments(db, k)]).count()
    return out


# == classes ==========================================================================================================
class ClassIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    term: str = Field("", max_length=80)
    group_id: Optional[str] = None          # the class's group (G3; default: the teacher's only teaching group)


@router.get("/classes")
def list_classes(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The classes I teach, assist or take, and my join requests waiting for an answer."""
    rows = K.visible_classes(db, user).order_by(SchoolClass.created_at.desc()).all()
    waiting = db.query(ClassMember).filter(ClassMember.user_id == user.id, ClassMember.status == "requested").all()
    requests = []
    for m in waiting:
        k = db.get(SchoolClass, m.class_id)
        if k is not None:
            requests.append({"class_id": k.id, "title": k.title, "term": k.term, "teacher": _name(db.get(User, k.owner_id)),
                             "requested_at": S.ts(m.requested_at)})
    from .. import groups as G
    from ..models import Group
    teach = G.teacher_groups(db, user)
    return {"classes": [class_view(db, user, k) for k in rows], "requests": requests,
            "can_teach": bool(teach), "teaching_groups": [{"id": g.id, "name": g.name} for g in
                                                           db.query(Group).filter(Group.id.in_(teach or ["-"]))
                                                           .order_by(Group.name).all()]}


@router.get("/me/due")
def my_due(days: int = 7, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """For a student: the open assignments of their open classes they have not submitted, due within ``days`` (and
    those overdue), soonest first."""
    now = utcnow()
    classes = db.query(SchoolClass).join(ClassMember, ClassMember.class_id == SchoolClass.id).filter(
        ClassMember.user_id == user.id, ClassMember.role == "student", ClassMember.status == "active",
        SchoolClass.status == "open").all()
    if not classes:
        return []
    titles = {k.id: k.title for k in classes}
    done = db.query(Submission.assignment_id).filter(Submission.student_id == user.id)
    rows = db.query(Assignment).filter(Assignment.class_id.in_(list(titles)), Assignment.status == "open",
                                       Assignment.due_at.isnot(None),
                                       Assignment.due_at <= now + datetime.timedelta(days=max(0, min(days, 60))),
                                       Assignment.id.notin_(done)).order_by(Assignment.due_at).all()
    return [{"assignment_id": a.id, "title": a.title, "class_id": a.class_id, "class_title": titles[a.class_id],
             "due_at": S.ts(a.due_at), "overdue": a.due_at < now} for a in rows]


@router.post("/classes", status_code=201)
def create_class(body: ClassIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    check_account(user)
    gid = K.require_teacher(db, user, body.group_id)
    k = K.new_class(db, user, title=body.title.strip(), term=body.term.strip(), group_id=gid)
    audit(db, user.id, "class.created", k.id, title=k.title, group_id=gid)
    db.commit()
    return class_view(db, user, k, full=True)


@router.get("/classes/{class_id}")
def get_class(class_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    k = K.class_for(db, user, class_id, "view")
    return class_view(db, user, k, full=True)


class ClassPatch(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    term: Optional[str] = Field(None, max_length=80)
    status: Optional[str] = None
    similarity_threshold: Optional[float] = Field(None, gt=0, le=1)     # similar answers (1.0.1): T
    similarity_containment: Optional[float] = Field(None, gt=0, le=1)   # T_c
    clear_similarity: bool = False                                       # both back to the defaults


@router.patch("/classes/{class_id}")
def update_class(class_id: str, body: ClassPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    k = K.class_for(db, user, class_id, "edit")
    changes: dict = {}
    if body.title is not None and body.title.strip() != k.title:
        k.title = changes["title"] = body.title.strip()
    if body.term is not None and body.term.strip() != k.term:
        k.term = changes["term"] = body.term.strip()
    for f in ("similarity_threshold", "similarity_containment"):
        v = getattr(body, f)
        if body.clear_similarity:
            v = None
        if (v is not None or body.clear_similarity) and v != getattr(k, f):
            setattr(k, f, None if v is None else float(v))
            changes[f] = getattr(k, f)
    students = []
    if body.status is not None and body.status != k.status:
        if body.status not in CLASS_STATUSES or (k.status, body.status) not in TRANSITIONS:
            raise HTTPException(422, f"A class cannot go from {k.status} to {body.status}.")
        if body.status == "draft" and db.query(ClassMember).filter(
                ClassMember.class_id == k.id, ClassMember.role == "student").count():
            raise HTTPException(409, "Students have asked to join: close the class instead.")
        students = _active_students(db, k)
        was = K.blocked_now(db, students)
        k.status = changes["status"] = body.status
        k.closed_at = utcnow() if body.status == "closed" else None
        db.flush()
        K.notify_block_changes(db, students, was)    # closing ends the block (or reopening starts it again)
    if changes:
        audit(db, user.id, "class.updated", k.id, **changes)
        db.commit()
    return class_view(db, user, k, full=True)


@router.post("/classes/{class_id}/join-code")
def new_code(class_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A new join code; the old one stops working (members stay)."""
    k = K.class_for(db, user, class_id, "edit")
    k.join_code = K.new_join_code(db)
    audit(db, user.id, "class.code_replaced", k.id)
    db.commit()
    return {"join_code": k.join_code}


class DeleteIn(BaseModel):
    submissions: Optional[int] = None        # with submissions: their number, as shown (admins only)


@router.delete("/classes/{class_id}")
def delete_class(class_id: str, body: Optional[DeleteIn] = None, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    """The class and its assignments. The teacher: only while none has a submission. With submissions: an admin,
    with their number (download them first: /classes/{id}/submissions.zip). Snapshots go; copies stay the students'."""
    k = K.class_for(db, user, class_id, "delete")
    ids = [a.id for a in _assignments(db, k)]
    subs = _submissions_q(db, ids).all()
    if subs:
        if not user.is_admin:
            raise HTTPException(409, f"This class has {len(subs)} submission(s): close it instead. Only an admin "
                                     "can delete a class with submissions.")
        _confirm((body or DeleteIn()).submissions, len(subs), "Deleting this class deletes its submissions")
    staff = _staff(db, k)
    snapshots = _delete_snapshots(db, subs)
    copies = 0
    for p in _class_projects(db, k):
        if p.frozen_at is None:
            _release(db, p, staff)
            copies += 1
        else:                                             # a snapshot without its submission row (should not happen)
            _delete_project(db, p)
            snapshots += 1
    audit(db, user.id, "class.deleted", k.id, title=k.title, assignments=len(ids), submissions=len(subs),
          snapshots=snapshots, copies=copies)
    students = _active_students(db, k)
    was = K.blocked_now(db, students)
    from .answers import frozen_keys
    keys = frozen_keys(db, ids)
    db.flush()
    db.delete(k)
    db.flush()
    K.notify_block_changes(db, students, was)
    db.commit()
    C.delete_objects(keys)
    return {"ok": True, "deleted_snapshots": snapshots, "released_copies": copies}


# -- joining ----------------------------------------------------------------------------------------------------------
class JoinIn(BaseModel):
    code: str = Field(..., min_length=4, max_length=32)
    message: str = Field("", max_length=1000)
    roll_number: str = Field("", max_length=40)


@router.post("/classes/join", status_code=201)
def join(body: JoinIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Ask to join a class with its code: the request waits for the teacher or a TA. An account still waiting for
    approval may ask too: the teacher's or TA's approval approves it (19 Dec)."""
    if user.status != "pending":
        check_account(user)                              # disabled accounts: no
    k = db.query(SchoolClass).filter(SchoolClass.join_code == K.normal_code(body.code)).one_or_none()
    if k is None or k.status != "open":
        raise HTTPException(404, "No open class has this code. Check it with your teacher.")
    m = K.membership(db, user, k)
    if k.owner_id == user.id or (m is not None and m.role != "student"):
        raise HTTPException(409, "You teach or assist this class.")
    if m is not None and m.status == "active":
        raise HTTPException(409, "You are a student of this class already.")
    if m is not None and m.status == "requested":
        return {"class_id": k.id, "title": k.title, "status": "requested"}
    if m is None:
        m = ClassMember(class_id=k.id, user_id=user.id, role="student")
        db.add(m)
    m.status, m.message, m.requested_at = "requested", body.message, utcnow()
    m.roll_number = body.roll_number.strip()
    m.decided_by = m.decided_at = m.removed_by = m.removed_at = None
    for uid in _staff(db, k):
        _notify(db, uid, f"{_name(user)} asks to join “{k.title}”", "Approve or decline it on the class page.",
                f"/classes/{k.id}?tab=people")
    audit(db, user.id, "class.join_requested", k.id)
    db.commit()
    return {"class_id": k.id, "title": k.title, "status": "requested"}


def _request_row(db: Session, k: SchoolClass, user_id: int) -> ClassMember:
    m = db.query(ClassMember).filter(ClassMember.class_id == k.id, ClassMember.user_id == user_id,
                                     ClassMember.status == "requested").one_or_none()
    if m is None:
        raise HTTPException(404, "Request not found.")
    return m


@router.post("/classes/{class_id}/requests/{user_id}/approve")
def approve(class_id: str, user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    k = K.class_for(db, user, class_id, "approve_joins")
    m = _request_row(db, k, user_id)
    m.status, m.decided_by, m.decided_at = "active", user.id, utcnow()
    if k.group_id:                       # a student-only member of the class's group (G3), unless a member already
        from .. import groups as G
        student = db.get(User, user_id)
        if G.member(db, user_id, k.group_id) is None or G.member(db, user_id, k.group_id).status != "active":
            G.ensure_member(db, student, k.group_id, user.id, "class", student_only=True)
    # one approval (Sundeep, 19 Dec): an account still waiting for approval (PRAYOGA_REQUIRE_APPROVAL) is approved
    # with its class: a student, with the illustrative projects closed for the account (as a student's sign-up)
    student = db.get(User, user_id)
    if student is not None and student.status == "pending":
        student.status = "active"
        if not student.examples_closed:
            student.examples_closed = True
            audit(db, user.id, "user.examples_closed", str(student.id), by="class approval", **{"class": k.id})
        audit(db, user.id, "account.approved", str(student.id), group_id=k.group_id, by=_name(user),
              **{"class": k.id, "text": f"approved by {_name(user)} for {k.title}"})
        _notify(db, user_id, "Your account is active",
                f"{_name(user)} approved it for “{k.title}”: you can now work on its assignments.", f"/classes/{k.id}")
    K.forget(db)
    _notify(db, user_id, f"You are a student of “{k.title}”",
            "Its assignments are under Classes. Illustrative projects and your copies of them are hidden while you "
            "are a student in an open class; they come back when the class closes.", f"/classes/{k.id}")
    audit(db, user.id, "class.join_approved", k.id, user=user_id)
    db.commit()
    return member_view(db, m, True)


@router.post("/classes/{class_id}/requests/{user_id}/decline")
def decline(class_id: str, user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    k = K.class_for(db, user, class_id, "approve_joins")
    m = _request_row(db, k, user_id)
    db.delete(m)
    _notify(db, user_id, f"Your request to join “{k.title}” was declined", "You may ask again with the code.", "/classes")
    audit(db, user.id, "class.join_declined", k.id, user=user_id)
    db.commit()
    return {"ok": True}


# -- TAs, removal, a student's submissions ----------------------------------------------------------------------------
class TaIn(BaseModel):
    who: str = Field(..., min_length=1, max_length=255)      # an e-mail address or the account's exact name


@router.get("/classes/{class_id}/ta-candidates")
def ta_candidates(class_id: str, q: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Who the teacher may add as a TA: active accounts by name or e-mail, not already in the class and not one of its
    study coordinators (independent of grading)."""
    from .study import candidates, coordinator_ids
    k = K.class_for(db, user, class_id, "manage_tas")
    inside = {u for (u,) in db.query(ClassMember.user_id).filter(ClassMember.class_id == k.id,
                                                                  ClassMember.status != "removed").all()}
    return candidates(db, q, inside | {k.owner_id} | coordinator_ids(db, k))


@router.post("/classes/{class_id}/tas", status_code=201)
def add_ta(class_id: str, body: TaIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    k = K.class_for(db, user, class_id, "manage_tas")
    u = _find(db, body.who)
    m = K.membership(db, u, k)
    if u.id == k.owner_id or (m is not None and m.status != "removed"):
        raise HTTPException(409, "That account is in this class already (one role per person per class).")
    from .study import coordinator_ids
    if u.id in coordinator_ids(db, k):
        raise HTTPException(409, f"{_name(u)} is this class's study coordinator, who must be independent of grading: "
                                 "they cannot be a TA of it.")
    if m is None:
        m = ClassMember(class_id=k.id, user_id=u.id, role="ta")
        db.add(m)
    m.role, m.status, m.decided_by, m.decided_at, m.removed_by, m.removed_at = "ta", "active", user.id, utcnow(), None, None
    for p in _class_projects(db, k):
        _add_viewers(db, p, [u.id], user.id)
    _notify(db, u.id, f"{_name(user)} added you as a TA of “{k.title}”", "It is under Classes.",
            f"/classes/{k.id}")
    outside = bool(k.group_id) and u.id not in _full_members(db, k.group_id)
    audit(db, user.id, "class.ta_added", k.id, group_id=k.group_id, user=u.id, outside_group=outside)
    for g in _other_groups(db, u.id, k.group_id):     # logged in the TA's own groups too (G4)
        audit(db, user.id, "class.ta_added", k.id, group_id=g, user=u.id, class_group=k.group_id, outside_group=outside)
    db.commit()
    return member_view(db, m, True)


@router.delete("/classes/{class_id}/members/{user_id}")
def remove_member(class_id: str, user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The teacher removes a TA (their view of the copies goes) or a student (their row stays as "removed", their
    copies become ordinary projects of theirs, their snapshots stay)."""
    k0 = db.get(SchoolClass, class_id)
    m = db.query(ClassMember).filter(ClassMember.class_id == class_id, ClassMember.user_id == user_id).one_or_none() \
        if k0 is not None else None
    from .. import groups as G
    if m is not None and m.role == "ta" and k0 is not None and G.is_group_admin_of(db, user, k0.group_id):
        k = k0                            # a group admin removes a TA of their group's class (G4)
    else:
        k = K.class_for(db, user, class_id, "manage_tas" if m is not None and m.role == "ta" else "remove_student")
    if m is None or m.role == "teacher" or m.status == "removed":
        raise HTTPException(404 if m is None or m.status == "removed" else 409,
                            "The teacher cannot be removed." if m is not None and m.role == "teacher" else
                            "Member not found.")
    if m.status == "requested":
        raise HTTPException(409, "Decline the request instead.")
    if m.role == "ta":
        _remove_viewers(db, [p.id for p in _class_projects(db, k)], [user_id])
        db.delete(m)
        _notify(db, user_id, f"You are no longer a TA of “{k.title}”", link="/classes")
        audit(db, user.id, "class.ta_removed", k.id, group_id=k.group_id, user=user_id)
        for g in _other_groups(db, user_id, k.group_id):              # and in the TA's own groups (G4)
            audit(db, user.id, "class.ta_removed", k.id, group_id=g, user=user_id, class_group=k.group_id)
    else:
        staff = _staff(db, k)
        released = 0
        for p in _class_projects(db, k, user_id):
            if p.frozen_at is None:
                _release(db, p, staff)
                released += 1
        was = K.blocked_now(db, [user_id])
        m.status, m.removed_by, m.removed_at = "removed", user.id, utcnow()
        kept = _submissions_q(db, [a.id for a in _assignments(db, k)], user_id).count()
        _notify(db, user_id, f"You were removed from the class “{k.title}”",
                "Your copies stay in your projects; your submissions stay with the class.", "/projects")
        db.flush()
        K.notify_block_changes(db, [user_id], was)
        audit(db, user.id, "class.student_removed", k.id, user=user_id, copies=released, submissions_kept=kept)
    db.commit()
    return {"ok": True}


class CountIn(BaseModel):
    submissions: int = Field(..., ge=0)                       # the number shown in the confirmation


@router.delete("/classes/{class_id}/students/{user_id}/submissions")
def delete_student_submissions(class_id: str, user_id: int, body: CountIn, user: User = Depends(current_user),
                               db: Session = Depends(get_db)):
    """"Delete this student's submissions": every snapshot of theirs in this class's assignments."""
    k = K.class_for(db, user, class_id, "delete_submissions")
    m = db.query(ClassMember).filter(ClassMember.class_id == k.id, ClassMember.user_id == user_id,
                                     ClassMember.role == "student").one_or_none()
    if m is None:
        raise HTTPException(404, "Student not found.")
    subs = _submissions_q(db, [a.id for a in _assignments(db, k)], user_id).all()
    _confirm(body.submissions, len(subs), "Deleting this student's submissions")
    n = _delete_snapshots(db, subs)
    from .answers import frozen_keys
    from ..models import FrozenAttachment
    aids = [a.id for a in _assignments(db, k)]
    keys = frozen_keys(db, aids, user_id, detached_only=True)        # the answers' current ones stay with the answers
    db.query(FrozenAttachment).filter(FrozenAttachment.assignment_id.in_(aids or ["-"]),
                                      FrozenAttachment.student_id == user_id,
                                      FrozenAttachment.detached_at.isnot(None)).delete(synchronize_session=False)
    audit(db, user.id, "class.submissions_deleted", k.id, user=user_id, submissions=len(subs), snapshots=n)
    db.commit()
    C.delete_objects(keys)
    return {"ok": True, "deleted": len(subs)}


# -- downloads --------------------------------------------------------------------------------------------------------
CSV_COLUMNS = ["class", "term", "assignment", "roll_number", "student", "email", "submission", "submitted_at", "late", "note",
               "files", "student_removed", "snapshot_id", "questions", "answered", "runs"]


def _csv_rows(db: Session, k: SchoolClass) -> list:
    rows = []
    removed = {uid for (uid,) in db.query(ClassMember.user_id).filter(ClassMember.class_id == k.id,
                                                                      ClassMember.status == "removed").all()}
    rolls = dict(db.query(ClassMember.user_id, ClassMember.roll_number).filter(ClassMember.class_id == k.id).all())
    for a in _assignments(db, k):
        subs = _submissions_q(db, [a.id]).order_by(Submission.student_id, Submission.submitted_at, Submission.id).all()
        number: dict = {}
        for s in subs:
            u = db.get(User, s.student_id)
            number[s.student_id] = number.get(s.student_id, 0) + 1
            files = db.query(func.count(StoredFile.id)).filter(StoredFile.project_id == s.project_id).scalar() \
                if s.project_id else 0
            rows.append({"class": k.title, "term": k.term, "assignment": a.title, "student": _name(u),
                         "roll_number": rolls.get(s.student_id, ""),
                         "email": u.email if u else "", "submission": number[s.student_id],
                         "submitted_at": S.ts(s.submitted_at), "late": "yes" if s.late else "no", "note": s.note,
                         "files": files, "student_removed": "yes" if s.student_id in removed else "no",
                         "snapshot_id": s.project_id or "",
                         "answered": sum(1 for x in (s.answers or []) if _counts(x)) if s.answers is not None else "",
                         "questions": len(s.answers) if s.answers is not None else "",
                         "runs": len(s.runs) if s.runs is not None else "", "_s": s, "_a": a})
    return rows


def _counts(x: dict) -> bool:
    """A submitted answer that counts: text, a typed number or a frozen output - a frozen one where the question asks
    for it."""
    if x.get("require_frozen") and any(k != "text" for k in x.get("kinds") or []) and not x.get("attachments"):
        return False
    return bool((x.get("answer") or "").strip() or (x.get("value") or "").strip() or x.get("attachments"))


def _csv_text(rows: list) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


def _safe(text: str) -> str:
    return "".join(c if c.isalnum() or c in "._-" else "_" for c in (text or ""))[:60] or "x"


@router.get("/classes/{class_id}/submissions.csv")
def submissions_csv(class_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    k = K.class_for(db, user, class_id, "export")
    rows = _csv_rows(db, k)
    audit(db, user.id, "class.submissions_downloaded", k.id, format="csv", submissions=len(rows))
    db.commit()
    return Response(_csv_text(rows), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{_safe(k.title)}_submissions.csv"'})


@router.get("/classes/{class_id}/submissions.zip")
def submissions_zip(class_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The CSV, and per submission its snapshot's files (inputs/, results/) and its calculations (jobs.json)."""
    from .projects import write_project_files
    k = K.class_for(db, user, class_id, "export")
    rows = _csv_rows(db, k)
    fd, path = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("submissions.csv", _csv_text(rows))
        for r in rows:
            p = db.get(Project, r["snapshot_id"]) if r["snapshot_id"] else None
            if p is None:
                continue
            prefix = f"{_safe(r['_a'].title)}/{_safe(r['student'])}_{r['_s'].student_id}/submission_{r['submission']}/"
            write_project_files(db, zf, p, prefix)
            jobs = db.query(Job).filter(Job.project_id == p.id).order_by(Job.created_at, Job.id).all()
            zf.writestr(prefix + "jobs.json", json.dumps([{**S.job(j), "params": j.params, "result": j.result}
                                                          for j in jobs], indent=1, default=str))
            if r["_s"].answers is not None:
                zf.writestr(prefix + "answers.json", json.dumps(r["_s"].answers, indent=1, default=str))
            if r["_s"].runs is not None:
                zf.writestr(prefix + "runs.json", json.dumps(r["_s"].runs, indent=1, default=str))
    audit(db, user.id, "class.submissions_downloaded", k.id, format="zip", submissions=len(rows))
    db.commit()
    return FileResponse(path, media_type="application/zip", filename=f"{_safe(k.title)}_submissions.zip",
                        background=BackgroundTask(os.remove, path))


# == grants of illustrative projects (A4) =============================================================================
def grant_view(db: Session, g: ExampleGrant) -> dict:
    from .. import examples as EX
    ex = EX.get_example(g.example_id)
    return {"id": g.id, "user_id": g.user_id, "user": _name(db.get(User, g.user_id)), "example_id": g.example_id,
            "example": ex["name"] if ex else g.example_id, "reason": g.reason, "class_id": g.class_id,
            "class_title": g.class_title, "granted_by": _name(db.get(User, g.granted_by)) if g.granted_by else None,
            "granted_by_id": g.granted_by, "granted_at": S.ts(g.granted_at),
            "withdrawn_by": _name(db.get(User, g.withdrawn_by)) if g.withdrawn_by else None,
            "withdrawn_at": S.ts(g.withdrawn_at), "in_force": g.withdrawn_at is None}


class GrantIn(BaseModel):
    user_id: int
    example_id: str = Field(..., min_length=1, max_length=80)
    reason: str = Field(..., min_length=3, max_length=2000)


@router.get("/classes/{class_id}/grants")
def list_grants(class_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The grants made in this class (in force and withdrawn), newest first."""
    k = K.class_for(db, user, class_id, "view_roster")
    rows = db.query(ExampleGrant).filter(ExampleGrant.class_id == k.id) \
        .order_by(ExampleGrant.granted_at.desc(), ExampleGrant.id.desc()).all()
    return [grant_view(db, g) for g in rows]


@router.post("/classes/{class_id}/grants", status_code=201)
def make_grant(class_id: str, body: GrantIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The teacher (or an admin), during the class, opens one illustrative project to one TA or student of it: the
    example and their copies of it, whatever classes they are in, until the grant is withdrawn."""
    from .. import examples as EX
    k = K.class_for(db, user, class_id, "grant")
    if k.status == "closed":
        raise HTTPException(409, "Grants are made during a class: this one is closed.")
    m = db.query(ClassMember).filter(ClassMember.class_id == k.id, ClassMember.user_id == body.user_id,
                                     ClassMember.status == "active", ClassMember.role.in_(("ta", "student"))) \
        .one_or_none()
    if m is None:
        raise HTTPException(404, "Grant to a TA or a student of this class.")
    if EX.get_example(body.example_id) is None:
        raise HTTPException(404, "No such illustrative project.")
    from ..site import site_type
    if site_type() == "edu" and not user.is_admin:      # an edu site: only from the subset the class's group allows (G7)
        from ..models import Group
        g = db.get(Group, k.group_id) if k.group_id else None
        if g is None or body.example_id not in (g.allowed_examples or []):
            raise HTTPException(403, "On this education site a teacher grants only the illustrative projects the class's "
                                     "group allows (its group admins choose them).")
    if db.query(ExampleGrant).filter(ExampleGrant.user_id == body.user_id, ExampleGrant.example_id == body.example_id,
                                     ExampleGrant.granted_by == user.id, ExampleGrant.withdrawn_at.is_(None)).first():
        raise HTTPException(409, "You have granted this illustrative project to this person already.")
    g = ExampleGrant(user_id=body.user_id, example_id=body.example_id, reason=body.reason.strip(), class_id=k.id,
                     class_title=k.title, granted_by=user.id)
    db.add(g)
    db.flush()
    K.forget(db)
    ex = EX.get_example(body.example_id)
    _notify(db, body.user_id, f"{_name(user)} opened the illustrative project “{ex['name']}” to you",
            grant_text(db, db.get(User, body.user_id), ex["name"], g.reason, body.example_id), K.example_link(body.example_id), "grant")
    audit(db, user.id, "grant.made", str(g.id), user=body.user_id, example=body.example_id, reason=g.reason,
          **{"class": k.id})
    db.commit()
    return grant_view(db, g)


@router.delete("/grants/{grant_id}")
def withdraw_grant(grant_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Withdraw a grant: the teacher who made it, or an admin. It stays in the history."""
    g = db.get(ExampleGrant, grant_id)
    k = db.get(SchoolClass, g.class_id) if g is not None and g.class_id else None
    mine = g is not None and g.granted_by == user.id
    if g is None or not (mine or user.is_admin):
        if g is not None and k is not None and K.role_in(db, user, k) in ("teacher", "ta"):
            raise HTTPException(403, "Only the teacher who made a grant, or an admin, withdraws it.")
        raise HTTPException(404, "Grant not found.")
    if g.withdrawn_at is not None:
        raise HTTPException(409, "This grant was withdrawn already.")
    g.withdrawn_by, g.withdrawn_at = user.id, utcnow()
    K.forget(db)
    _notify(db, g.user_id, f"An illustrative project opened to you was closed again ({g.example_id})",
            "It is hidden again while you are a student in an open class.", "/classes")
    audit(db, user.id, "grant.withdrawn", str(g.id), user=g.user_id, example=g.example_id, **{"class": g.class_id})
    db.commit()
    return grant_view(db, g)


# == assignments ======================================================================================================
class AssignmentIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field("", max_length=20000)
    template_project_id: str = Field(..., min_length=1, max_length=32)
    due_at: Optional[datetime.datetime] = None


@router.post("/classes/{class_id}/assignments", status_code=201)
def create_assignment(class_id: str, body: AssignmentIn, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    k = K.class_for(db, user, class_id, "manage_assignments")
    tpl = _template(db, user, body.template_project_id)
    a = Assignment(class_id=k.id, template_project_id=tpl.id, title=body.title.strip(), description=body.description,
                   due_at=_naive_utc(body.due_at))
    db.add(a)
    db.flush()
    audit(db, user.id, "assignment.created", a.id, **{"class": k.id, "template": tpl.id, "title": a.title,
                                                      "due_at": S.ts(a.due_at)})
    db.commit()
    return assignment_view(db, user, a, "teacher", full=True)


@router.get("/assignments/{assignment_id}")
def get_assignment(assignment_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = K.assignment_for(db, user, assignment_id, "view")
    role = K.role_in(db, user, db.get(SchoolClass, a.class_id))
    return assignment_view(db, user, a, role, full=True)


class AssignmentPatch(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = Field(None, max_length=20000)
    template_project_id: Optional[str] = Field(None, min_length=1, max_length=32)
    due_at: Optional[datetime.datetime] = None
    clear_due: bool = False
    status: Optional[str] = None
    guides_to_students: Optional[str] = None       # never / released / always (the marking guides; 0027)


@router.patch("/assignments/{assignment_id}")
def update_assignment(assignment_id: str, body: AssignmentPatch, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    a = K.assignment_for(db, user, assignment_id, "manage_assignments")
    changes: dict = {}
    if body.title is not None and body.title.strip() != a.title:
        a.title = changes["title"] = body.title.strip()
    if body.description is not None and body.description != a.description:
        a.description, changes["description"] = body.description, True
    if body.template_project_id is not None and body.template_project_id != a.template_project_id:
        a.template_project_id = changes["template"] = _template(db, user, body.template_project_id).id
    was = S.ts(a.due_at)
    if body.clear_due and a.due_at is not None:
        a.due_at, changes["due_at"], changes["due_was"] = None, None, was
    elif body.due_at is not None and _naive_utc(body.due_at) != a.due_at:
        a.due_at = _naive_utc(body.due_at)
        changes["due_at"], changes["due_was"] = S.ts(a.due_at), was
    if body.guides_to_students is not None and body.guides_to_students != (a.guides_to_students or "never"):
        from ..models import GUIDES_TO_STUDENTS
        if body.guides_to_students not in GUIDES_TO_STUDENTS:
            raise HTTPException(422, f"guides_to_students: one of {', '.join(GUIDES_TO_STUDENTS)}")
        a.guides_to_students = changes["guides_to_students"] = body.guides_to_students
    if body.status is not None and body.status != a.status:
        if body.status not in CLASS_STATUSES or (a.status, body.status) not in TRANSITIONS:
            raise HTTPException(422, f"An assignment cannot go from {a.status} to {body.status}.")
        if body.status == "draft" and db.query(AssignmentCopy).filter(AssignmentCopy.assignment_id == a.id).count():
            raise HTTPException(409, "Students have started it: close it instead.")
        if body.status == "open" and (a.template_project_id is None or db.get(Project, a.template_project_id) is None):
            raise HTTPException(409, "The template project is gone: choose another one first.")
        published = a.status == "draft" and body.status == "open"
        a.status = changes["status"] = body.status
    else:
        published = False
    mails: list = []
    if changes:
        from ..class_notices import notify as class_notify
        audit(db, user.id, "assignment.updated", a.id, **changes)
        k = db.get(SchoolClass, a.class_id)
        due = f"due {a.due_at:%d %b %Y, %H:%M} UTC" if a.due_at else "no due date"
        if published and k.status == "open":                 # a new assignment: its students are told
            mails += class_notify(db, _active_students(db, k), f"New assignment in “{k.title}”: “{a.title}”",
                                  f"It is open now ({due}).", f"/assignments/{a.id}")
        elif "due_at" in changes and a.status == "open":     # students see open assignments only
            what = "now has no due date" if a.due_at is None else "has a new due date"
            mails += class_notify(db, _active_students(db, k), f"“{a.title}” {what}",
                                  f"Class “{k.title}”: {due}.", f"/assignments/{a.id}")
        db.commit()
    from ..class_notices import send as send_mails
    send_mails(mails)
    return assignment_view(db, user, a, "teacher", full=True)


@router.delete("/assignments/{assignment_id}")
def delete_assignment(assignment_id: str, body: Optional[DeleteIn] = None, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    """The teacher: only while it has no submission (otherwise close it). With submissions: an admin, with their
    number. Snapshots go; the students' copies stay theirs."""
    a = K.assignment_for(db, user, assignment_id, "delete")
    subs = _submissions_q(db, [a.id]).all()
    if subs:
        if not user.is_admin:
            raise HTTPException(409, f"This assignment has {len(subs)} submission(s): close it instead. Only an "
                                     "admin can delete an assignment with submissions.")
        _confirm((body or DeleteIn()).submissions, len(subs), "Deleting this assignment deletes its submissions")
    k = db.get(SchoolClass, a.class_id)
    staff = _staff(db, k)
    snapshots = _delete_snapshots(db, subs)
    copies = 0
    for p in db.query(Project).filter(Project.assignment_id == a.id).all():
        if p.frozen_at is None:
            _release(db, p, staff)
            copies += 1
        else:
            _delete_project(db, p)
            snapshots += 1
    audit(db, user.id, "assignment.deleted", a.id, **{"class": a.class_id, "title": a.title,
                                                      "submissions": len(subs), "snapshots": snapshots,
                                                      "copies": copies})
    from .answers import frozen_keys
    keys = frozen_keys(db, [a.id])
    db.flush()
    db.delete(a)
    db.commit()
    C.delete_objects(keys)
    return {"ok": True, "deleted_snapshots": snapshots, "released_copies": copies}


def _open_for_work(db: Session, a: Assignment, what: str) -> SchoolClass:
    k = db.get(SchoolClass, a.class_id)
    if a.status != "open" or k is None or k.status != "open":
        state = a.status if a.status != "open" else f"in a {k.status if k else 'deleted'} class"
        raise HTTPException(409, f"This assignment is {state}: {what} only while it and its class are open.")
    return k


def _check_storage(db: Session, user: User, files: list) -> None:
    limits, use = user_limits(user), usage(db, user)
    total = use["storage_mb"] + C.copy_bytes(db, files) / MB
    if use["files"] + len(files) > limits["storage.max_files"]:
        raise LimitError(f"Your copy would bring your files to {use['files'] + len(files)}; your plan allows "
                         f"{limits['storage.max_files']}.", "storage.max_files", limits["storage.max_files"],
                         use["files"] + len(files))
    if total > limits["storage.max_total_mb"]:
        raise LimitError(f"Your copy would bring your storage to {total:.1f} MB; your plan allows "
                         f"{limits['storage.max_total_mb']} MB. Delete old files or projects first.",
                         "storage.max_total_mb", limits["storage.max_total_mb"], round(total, 1))


@router.post("/assignments/{assignment_id}/start")
def start(assignment_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """My copy of the template (its inputs and set-up, no results), or the one I have."""
    a = K.assignment_for(db, user, assignment_id, "start")
    row = db.query(AssignmentCopy).filter(AssignmentCopy.assignment_id == a.id,
                                          AssignmentCopy.student_id == user.id).one_or_none()
    have = db.get(Project, row.project_id) if row is not None and row.project_id else None
    if have is not None and have.assignment_id == a.id:
        return S.project(have)
    k = _open_for_work(db, a, "starting")
    tpl = db.get(Project, a.template_project_id) if a.template_project_id else None
    if tpl is None:
        raise HTTPException(409, "The assignment's template project is gone: tell your teacher.")
    check_account(user)
    check_new_project(db, user)
    files, _ = C.plan_copy(db, tpl, with_results=False)
    _check_storage(db, user, files)
    p, report = C.copy_project(db, tpl, user, name=a.title, with_results=False, assignment_id=a.id)
    try:
        _add_viewers(db, p, _staff(db, k), k.owner_id)
        if row is None:
            row = AssignmentCopy(assignment_id=a.id, student_id=user.id)
            db.add(row)
        row.project_id, row.started_at = p.id, utcnow()
        audit(db, user.id, "assignment.started", a.id, project=p.id, files=report.files,
              dropped=len(report.dropped))
        db.commit()
    except Exception:
        db.rollback()
        C.delete_objects(report.keys)
        raise
    return S.project(p)


class SubmitIn(BaseModel):
    note: str = Field("", max_length=5000)


@router.post("/assignments/{assignment_id}/submit", status_code=201)
def submit(assignment_id: str, body: SubmitIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A read-only snapshot of my copy, with its results, as it is now."""
    a = K.assignment_for(db, user, assignment_id, "submit")
    k = _open_for_work(db, a, "submitting")
    row = db.query(AssignmentCopy).filter(AssignmentCopy.assignment_id == a.id,
                                          AssignmentCopy.student_id == user.id).one_or_none()
    copy = db.get(Project, row.project_id) if row is not None and row.project_id else None
    if copy is None or copy.assignment_id != a.id:
        raise HTTPException(409, "Start the assignment first: there is no copy of yours to submit.")
    if db.query(func.count(Job.id)).filter(Job.project_id == copy.id, Job.status.in_(ACTIVE_JOB_STATUSES)).scalar():
        raise HTTPException(409, "A calculation of your copy is queued or running: wait for it, or cancel it, "
                                 "then submit.")
    now = utcnow()
    n = _submissions_q(db, [a.id], user.id).count() + 1
    snap, report = C.copy_project(db, copy, user, name=snapshot_name(a, user, n), with_results=True,
                                  assignment_id=a.id, frozen=True)
    try:
        _add_viewers(db, snap, _staff(db, k), k.owner_id)
        from .answers import runs_of, snapshot_answers
        s = Submission(assignment_id=a.id, student_id=user.id, project_id=snap.id, from_project_id=copy.id,
                       submitted_at=now, late=bool(a.due_at and now > a.due_at), due_at=a.due_at, note=body.note,
                       answers=snapshot_answers(db, a, user.id), runs=runs_of(db, copy.id))
        db.add(s)
        audit(db, user.id, "assignment.submitted", a.id, project=snap.id, number=n, late=s.late,
              files=report.files, jobs=report.jobs)
        db.commit()
    except Exception:
        db.rollback()
        C.delete_objects(report.keys)
        raise
    return submission_view(s)


# == roll numbers, the log of staff views, the marks sheet (A7c) ======================================================
class MemberPatch(BaseModel):
    roll_number: str = Field(..., max_length=40)


@router.patch("/classes/{class_id}/members/{user_id}")
def change_member(class_id: str, user_id: int, body: MemberPatch, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    """The teacher or a TA corrects a student's roll number."""
    k = K.class_for(db, user, class_id, "approve_joins")
    m = db.query(ClassMember).filter(ClassMember.class_id == k.id, ClassMember.user_id == user_id,
                                     ClassMember.role == "student").one_or_none()
    if m is None:
        raise HTTPException(404, "Student not found.")
    if body.roll_number.strip() != (m.roll_number or ""):
        audit(db, user.id, "class.roll_number", k.id, user=user_id, was=m.roll_number or "",
              now=body.roll_number.strip())
        m.roll_number = body.roll_number.strip()
        db.commit()
    return member_view(db, m, True)


STAFF_VIEW_GAP = datetime.timedelta(minutes=10)


def log_staff_view(db: Session, user: User, p: Project, what: str) -> None:
    """A teacher or TA (a viewer member, not the owner) opens or downloads a student's assignment copy or snapshot:
    written to the audit log as class.staff_view (at most one entry per person, project and kind of look in 10
    minutes), so the student can see it on request. Admins' looks are logged as admin.view by access.py."""
    if not p.assignment_id or p.owner_id == user.id:
        return
    a = db.get(Assignment, p.assignment_id)
    k = db.get(SchoolClass, a.class_id) if a else None
    if k is None or user.id not in _staff(db, k):
        return
    since = utcnow() - STAFF_VIEW_GAP
    recent = db.query(AuditLog).filter(AuditLog.actor_id == user.id, AuditLog.action == "class.staff_view",
                                       AuditLog.target == f"project:{p.id}", AuditLog.at >= since).all()
    if any((x.detail or {}).get("what") == what for x in recent):
        return
    audit(db, user.id, "class.staff_view", f"project:{p.id}", what=what, student=p.owner_id, assignment=a.id,
          snapshot=p.frozen_at is not None)
    db.commit()


@router.get("/assignments/{assignment_id}/views")
def my_work_views(assignment_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """For the student: who of the staff (or an administrator) opened or downloaded their copy or snapshots of this
    assignment, and when (newest first)."""
    a = K.assignment_for(db, user, assignment_id, "start")
    projects = {p.id: p for p in db.query(Project).filter(Project.assignment_id == a.id, Project.owner_id == user.id)}
    if not projects:
        return []
    subs = {s.project_id: i + 1 for i, s in enumerate(_submissions_q(db, [a.id], user.id)
                                                       .order_by(Submission.submitted_at, Submission.id).all())}
    targets = [f"project:{pid}" for pid in projects]
    rows = db.query(AuditLog).filter(AuditLog.target.in_(targets),
                                     AuditLog.action.in_(("class.staff_view", "admin.view"))) \
        .order_by(AuditLog.at.desc(), AuditLog.id.desc()).limit(500).all()
    k = db.get(SchoolClass, a.class_id)
    roles = {m.user_id: m.role for m in db.query(ClassMember).filter(ClassMember.class_id == k.id)} if k else {}
    out = []
    for r in rows:
        pid = r.target.split(":", 1)[1]
        who = db.get(User, r.actor_id) if r.actor_id else None
        role = "administrator" if r.action == "admin.view" else {"teacher": "teacher", "ta": "TA"}.get(
            roles.get(r.actor_id), "teacher" if k and r.actor_id == k.owner_id else "staff")
        out.append({"at": S.ts(r.at), "who": _name(who), "role": role,
                    "what": (r.detail or {}).get("what") or (r.detail or {}).get("need") or "view",
                    "project_id": pid, "submission": subs.get(pid)})
    return out


MARKS_FIXED = ["roll_number", "student", "email", "status", "submitted_at", "submission", "late", "late_by_hours"]


@router.get("/assignments/{assignment_id}/marks.csv")
def marks_sheet(assignment_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The marks sheet (EE787 layout): one row per student of the class (removed ones marked); the marked submission -
    the latest one that has marks, else the latest (time, number, late and by how many hours against the due date
    then); a column per question (headed with its maximum) with the marks given in the app, subtotal (the questions
    with a maximum), penalty / bonus and reason to fill in, total, the overall comment, who marked, which submission,
    and the snapshot's page."""
    from .answers import questions_of
    from .marks import summary
    a = K.assignment_for(db, user, assignment_id, "export")
    k = db.get(SchoolClass, a.class_id)
    qs = questions_of(db, a.id)
    qcols = [f"Q{i + 1}" + (f" ({q.marks:g})" if q.marks is not None else " (comment only)") for i, q in enumerate(qs)]
    head = ["Roll number", "Student", "E-mail", "Status", "Submitted", "Submission", "Late", "Late by (h)", *qcols,
            "Subtotal", "Penalty / bonus", "Reason", "Total", "Comments", "Marked by", "Marked submission", "Snapshot"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(head)
    members = db.query(ClassMember).filter(ClassMember.class_id == k.id, ClassMember.role == "student",
                                           ClassMember.status.in_(("active", "removed"))) \
        .order_by(ClassMember.roll_number, ClassMember.requested_at, ClassMember.id).all()
    fmt = lambda x: f"{x:g}" if x is not None else ""                   # noqa: E731
    for m in members:
        u = db.get(User, m.user_id)
        subs = _submissions_q(db, [a.id], m.user_id).order_by(Submission.submitted_at, Submission.id).all()
        sums = [(x, summary(db, x, qs)) for x in subs]
        marked = [(x, sm) for x, sm in sums if sm["marked"]]
        s, sm = (marked[-1] if marked else (sums[-1] if sums else (None, None)))
        n = next((i + 1 for i, x in enumerate(subs) if s is not None and x.id == s.id), "")
        late_by = ""
        if s is not None and s.late and s.due_at is not None:
            late_by = f"{(s.submitted_at - s.due_at).total_seconds() / 3600:.1f}"
        rows = sm["rows"] if sm else {}
        qmarks = [fmt(rows[q.id].marks) if q.id in rows and q.marks is not None else "" for q in qs]
        by = sorted({_name(db.get(User, r.marked_by)) for r in rows.values() if r.marked_by})
        which = "" if not (sm and sm["marked"]) else ("latest" if n == len(subs) else f"{n} of {len(subs)} (not the latest)")
        total = fmt(sm["total"]) if sm and sm["marked"] else ""
        w.writerow([m.roll_number or "", _name(u), u.email if u else "",
                    "removed" if m.status == "removed" else ("submitted" if s else "not submitted"),
                    S.ts(s.submitted_at) if s else "", n, ("yes" if s.late else "no") if s else "",
                    late_by, *qmarks, total, "", "", total, rows[""].comment if "" in rows else "", "; ".join(by),
                    which, f"/projects/{s.project_id}" if s and s.project_id else ""])
    audit(db, user.id, "assignment.marks_sheet", a.id, students=len(members))
    db.commit()
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{_safe(a.title)}_marks.csv"'})
