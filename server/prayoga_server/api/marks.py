# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""In-app marking (decided 15 Dec 2026, migration 0021).

- **Who marks:** the class's teacher and its TAs, on a submission's page: per question marks out of the question's
  maximum (a question without a maximum takes a comment only) and a comment, and an overall comment. Who marked each
  and when is kept; every change is in the audit log (``marks.set``, with what it was).
- **What is marked:** the latest submission by default. An older one can be marked when asked for explicitly
  (``not_latest``) and is labelled "not the latest". Marks stay with the submission they were given on.
- **Release:** the teacher or any TA of the class releases an assignment's marks (``marks.released``: who and when).
  Until then students see nothing of them. On release the students whose submissions have marks get a notice, and an
  e-mail when they keep class e-mails on. Changes after release stay possible; the student is told (one unread notice
  at a time per submission).
- **Save all** (polish-0021): one request for every changed question and the overall comment; all checked before any
  is saved; one audit entry per change.
- **Totals** count only the questions that have a maximum.
- The marks sheet (classes.marks_sheet) and the research study's export (study._pseudonymised) read them.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import classes as K
from ..auth import current_user
from ..db import get_db, utcnow
from ..models import Assignment, AssignmentQuestion, Mark, Notification, SchoolClass, Submission, User, audit
from . import serialize as S
from .members import _name

router = APIRouter(tags=["marks"])


def _staff_ids(db: Session, k: SchoolClass) -> set:
    from .classes import _staff
    return set(_staff(db, k))


def _subs(db: Session, a: Assignment, student_id: int) -> list:
    return db.query(Submission).filter(Submission.assignment_id == a.id, Submission.student_id == student_id) \
        .order_by(Submission.submitted_at, Submission.id).all()


def summary(db: Session, s: Submission, questions: Optional[list] = None) -> dict:
    """{total, max_total, marked, per question {question_id: (marks, max)}} of a submission; totals over the questions
    with a maximum."""
    from .answers import questions_of
    qs = questions if questions is not None else questions_of(db, s.assignment_id)
    rows = {m.question_id: m for m in db.query(Mark).filter(Mark.submission_id == s.id).all()}
    total, max_total = 0.0, 0.0
    for q in qs:
        if q.marks is not None:
            max_total += q.marks
            m = rows.get(q.id)
            if m is not None and m.marks is not None:
                total += m.marks
    return {"total": total, "max_total": max_total, "marked": bool(rows), "rows": rows}


def marks_view(db: Session, s: Submission, a: Assignment, full: bool) -> dict:
    """The marks of a submission. ``full`` (staff, or a student after the release): everything; else only that the
    marks are not released yet."""
    from .answers import questions_of
    subs = _subs(db, a, s.student_id)
    n = next((i + 1 for i, x in enumerate(subs) if x.id == s.id), len(subs))
    released = a.marks_released_at is not None
    out = {"submission_id": s.id, "assignment_id": a.id, "n": n, "m": len(subs), "latest": n == len(subs),
           "released": released, "released_at": S.ts(a.marks_released_at),
           "released_by": _name(db.get(User, a.marks_released_by)) if a.marks_released_by else None}
    if not full:
        return out
    qs = questions_of(db, a.id)
    sm = summary(db, s, qs)
    rows = sm["rows"]

    def who(m):
        return {"marked_by": _name(db.get(User, m.marked_by)) if m and m.marked_by else None,
                "marked_at": S.ts(m.marked_at) if m else None}
    out["questions"] = [{"question_id": q.id, "number": i + 1, "text": q.text[:300], "max": q.marks,
                         "marks": rows[q.id].marks if q.id in rows else None,
                         "comment": rows[q.id].comment if q.id in rows else "", **who(rows.get(q.id))}
                        for i, q in enumerate(qs)]
    overall = rows.get("")
    out.update(comment=overall.comment if overall else "", **{f"comment_{k}": v for k, v in who(overall).items()},
               total=sm["total"], max_total=sm["max_total"], marked=sm["marked"])
    return out


def _context(db: Session, user: User, submission_id: int) -> tuple:
    s = db.get(Submission, submission_id)
    a = db.get(Assignment, s.assignment_id) if s is not None else None
    k = db.get(SchoolClass, a.class_id) if a is not None else None
    if s is None or a is None or k is None:
        raise HTTPException(404, "Submission not found.")
    staff = user.id in _staff_ids(db, k)
    if not (staff or user.is_admin or s.student_id == user.id):
        raise HTTPException(404, "Submission not found.")
    return s, a, k, staff


@router.get("/submissions/{submission_id}/marks")
def get_marks(submission_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The teacher, TAs and admins see the marks; the student only after the release."""
    s, a, k, staff = _context(db, user, submission_id)
    full = staff or user.is_admin or a.marks_released_at is not None
    return {**marks_view(db, s, a, full), "can_mark": staff}


class MarkItem(BaseModel):
    question_id: str = Field("", max_length=32)        # "": the overall comment
    marks: Optional[float] = None
    comment: str = Field("", max_length=20000)


class MarkIn(MarkItem):
    not_latest: bool = False                          # marking an older submission, on purpose


class MarksIn(BaseModel):
    """Save all (polish-0021): every changed question and the overall comment of one submission in one go."""
    items: list[MarkItem] = Field(default_factory=list, max_length=500)
    not_latest: bool = False


def _staff_context(db: Session, user: User, submission_id: int, not_latest: bool) -> tuple:
    s, a, k, staff = _context(db, user, submission_id)
    if not staff:
        raise HTTPException(403, "Only the class's teacher and TAs mark.")
    subs = _subs(db, a, s.student_id)
    if subs and subs[-1].id != s.id and not not_latest:
        raise HTTPException(409, "This is not the student's latest submission: mark the latest, or confirm that you "
                                 "mark this one (it will be labelled “not the latest”).")
    return s, a, subs


def _check(db: Session, a: Assignment, item: MarkItem) -> None:
    """422 / 404 when the item cannot be saved (before anything is saved)."""
    q = None
    if item.question_id:
        q = db.get(AssignmentQuestion, item.question_id)
        if q is None or q.assignment_id != a.id:
            raise HTTPException(404, "No such question in this assignment.")
    if item.marks is not None:
        if q is None or q.marks is None:
            raise HTTPException(422, "This question has no maximum: it takes a comment only. Set a maximum to mark it.")
        if not 0 <= item.marks <= q.marks:
            raise HTTPException(422, f"Marks between 0 and {q.marks:g}.")


def _apply(db: Session, user: User, s: Submission, a: Assignment, subs: list, item: MarkItem) -> bool:
    """Saves one item (checked already); one ``marks.set`` audit entry when it changes anything. True if it did."""
    m = db.query(Mark).filter(Mark.submission_id == s.id, Mark.question_id == item.question_id).one_or_none()
    was = {"marks": m.marks, "comment": m.comment} if m is not None else None
    now = {"marks": item.marks, "comment": item.comment.strip()}
    if was == now or (was is None and now == {"marks": None, "comment": ""}):
        return False
    if now == {"marks": None, "comment": ""}:
        db.delete(m)
    else:
        if m is None:
            m = Mark(submission_id=s.id, question_id=item.question_id)
            db.add(m)
        m.marks, m.comment, m.marked_by, m.marked_at = item.marks, now["comment"], user.id, utcnow()
    audit(db, user.id, "marks.set", a.id, submission=s.id, student=s.student_id, question=item.question_id or None,
          was=was, now=now, not_latest=bool(subs and subs[-1].id != s.id))
    return True


def _tell_student(db: Session, s: Submission, a: Assignment) -> list:
    """After the release the student is told of a change (once while the notice is unread): the e-mails to send."""
    from ..class_notices import notify
    if a.marks_released_at is None:
        return []
    ref = f"marks:{s.id}"
    if db.query(Notification.id).filter(Notification.user_id == s.student_id, Notification.ref == ref,
                                        Notification.read_at.is_(None)).first():
        return []
    return notify(db, [s.student_id], f"Your marks for “{a.title}” were changed", "Open the assignment to see them.",
                  f"/assignments/{a.id}", ref=ref)


@router.put("/submissions/{submission_id}/marks")
def set_mark(submission_id: int, body: MarkIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Marks and a comment for one question (or the overall comment), by the teacher or a TA of the class."""
    from ..class_notices import send
    s, a, subs = _staff_context(db, user, submission_id, body.not_latest)
    _check(db, a, body)
    mails = _tell_student(db, s, a) if _apply(db, user, s, a, subs, body) else []
    db.commit()
    send(mails)
    return {**marks_view(db, s, a, True), "can_mark": True}


@router.put("/submissions/{submission_id}/marks/all")
def set_marks(submission_id: int, body: MarksIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Save all: several questions and the overall comment at once. Every item is checked first, so either all are
    saved or none (the error names the question); one ``marks.set`` audit entry per change; after the release one
    notice to the student."""
    from ..class_notices import send
    s, a, subs = _staff_context(db, user, submission_id, body.not_latest)
    ids = [i.question_id for i in body.items]
    if len(ids) != len(set(ids)):
        raise HTTPException(422, "Each question once.")
    from .answers import questions_of
    number = {q.id: n for n, q in enumerate(questions_of(db, a.id), start=1)}
    for item in body.items:
        try:
            _check(db, a, item)
        except HTTPException as e:
            where = f"Question {number[item.question_id]}" if item.question_id in number else \
                ("Overall comment" if not item.question_id else "A question")
            raise HTTPException(e.status_code, f"{where}: {e.detail} Nothing was saved.")
    changed = sum(_apply(db, user, s, a, subs, item) for item in body.items)
    mails = _tell_student(db, s, a) if changed else []
    db.commit()
    send(mails)
    return {**marks_view(db, s, a, True), "can_mark": True, "changed": changed}


@router.post("/assignments/{assignment_id}/marks/release")
def release_marks(assignment_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The teacher or a TA releases the assignment's marks: who and when are kept and logged; the students whose
    submissions have marks get a notice (and an e-mail if they keep class e-mails on)."""
    from ..class_notices import notify, send
    a = K.assignment_for(db, user, assignment_id, "view")
    k = db.get(SchoolClass, a.class_id)
    if user.id not in _staff_ids(db, k):
        raise HTTPException(403, "Only the class's teacher and TAs release marks.")
    if a.marks_released_at is not None:
        raise HTTPException(409, "The marks of this assignment are released already.")
    a.marks_released_at, a.marks_released_by = utcnow(), user.id
    marked = sorted({sid for (sid,) in db.query(Submission.student_id).join(Mark, Mark.submission_id == Submission.id)
                     .filter(Submission.assignment_id == a.id).all()})
    audit(db, user.id, "marks.released", a.id, students=len(marked))
    mails = notify(db, marked, f"Marks for “{a.title}” are released", f"In “{k.title}”: open the assignment to see "
                   "your marks and comments.", f"/assignments/{a.id}")
    db.commit()
    send(mails)
    return {"released_at": S.ts(a.marks_released_at), "released_by": _name(user), "students": len(marked)}
