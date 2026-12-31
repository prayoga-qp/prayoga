# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Questions and answers of an assignment (classes A7).

- The teacher writes the questions (Markdown + LaTeX, the expected kinds of response, optional marks), adds, changes,
  reorders and deletes them (``manage_assignments``). A change to a question's text, kinds or marks raises its
  version; once students have started, they are told. A question with answers cannot be deleted.
- A student (``start``/``submit`` rights: an active student of the class) sees the questions of an open or closed
  assignment and writes answers, autosaved while the assignment and its class are open; the newest few earlier states
  are kept (the short draft history).
- Teacher and TAs see every student's answers (``view_roster``).
- Submit copies the answers - with the question text and version they were written against, and the frozen
  attachments - and the runs of the student's copy into the submission (``snapshot_answers``, ``runs_of``).
"""
from __future__ import annotations

import re
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import classes as K
from ..auth import current_user
from ..db import get_db, utcnow
from ..models import (Answer, AnswerRevision, Assignment, AssignmentCopy, AssignmentQuestion, ClassMember,
                      FrozenAttachment, Job, Notification, Project, SchoolClass, Submission, User, audit)
from .. import freeze_sources as FS
from . import serialize as S
from .members import _name

router = APIRouter(tags=["answers"])
KINDS = ("text", "number", "figure", "table")
KEEP_REVISIONS = 10            # the short draft history: earlier states kept per answer
REVISION_GAP_S = 60            # autosaves closer together than this replace the newest kept state


def question_view(q: AssignmentQuestion, n: int, staff: bool = False) -> dict:
    """A question; ``staff`` (the teacher, TAs, and the admins' read-only look) adds the marking guide, which
    students never get (G9b)."""
    out = {"id": q.id, "number": n, "position": q.position, "text": q.text, "kinds": list(q.kinds or []),
           "marks": q.marks, "require_frozen": bool(q.require_frozen), "version": q.version,
           "updated_at": S.ts(q.updated_at)}
    if staff:
        out["marking_guide"] = q.marking_guide or ""
    return out


def questions_of(db: Session, assignment_id: str) -> list:
    return db.query(AssignmentQuestion).filter(AssignmentQuestion.assignment_id == assignment_id) \
        .order_by(AssignmentQuestion.position, AssignmentQuestion.created_at, AssignmentQuestion.id).all()


def questions_view(db: Session, assignment_id: str, staff: bool = False) -> list:
    return [question_view(q, i + 1, staff) for i, q in enumerate(questions_of(db, assignment_id))]


def is_staff(db: Session, user: User, a: Assignment) -> bool:
    """Who sees the marking guides: those who see every student's work (K "view_roster")."""
    return bool(K.my_access(db, user, db.get(SchoolClass, a.class_id))["can"]["view_roster"])


def attachment_view(f: FrozenAttachment) -> dict:
    return {"id": f.id, "question_id": f.question_id, "kind": f.kind, "label": f.label, "name": f.name,
            "content_type": f.content_type, "size": f.size, "sha256": f.sha256, "value": f.value,
            "provenance": f.provenance or {}, "frozen_at": S.ts(f.frozen_at)}


def attachments_of(db: Session, assignment_id: str, student_id: int) -> list:
    return db.query(FrozenAttachment).filter(FrozenAttachment.assignment_id == assignment_id,
                                             FrozenAttachment.student_id == student_id,
                                             FrozenAttachment.detached_at.is_(None)) \
        .order_by(FrozenAttachment.frozen_at, FrozenAttachment.id).all()


def answers_view(db: Session, a: Assignment, student_id: int, history: bool = False) -> list:
    """One entry per question: the question, the student's answer (text, version written against, time), the frozen
    attachments, and (``history``) the earlier states kept."""
    rows = {x.question_id: x for x in db.query(Answer).filter(Answer.assignment_id == a.id,
                                                             Answer.student_id == student_id).all()}
    atts: dict = {}
    copy = my_copy(db, a, student_id)
    for f in attachments_of(db, a.id, student_id):
        atts.setdefault(f.question_id, []).append({**attachment_view(f), **staleness(db, copy, f)})
    out = []
    for i, q in enumerate(questions_of(db, a.id)):
        x = rows.get(q.id)
        entry = {"question": question_view(q, i + 1), "text": x.text if x else "",
                 "value": x.value if x else "", "unit": x.unit if x else "",
                 "question_version": x.question_version if x else None, "updated_at": S.ts(x.updated_at) if x else None,
                 "attachments": atts.get(q.id, [])}
        if history:
            entry["history"] = [{"id": r.id, "saved_at": S.ts(r.saved_at), "text": r.text} for r in (
                db.query(AnswerRevision).filter(AnswerRevision.answer_id == x.id)
                .order_by(AnswerRevision.saved_at.desc(), AnswerRevision.id.desc()).all() if x else [])]
        out.append(entry)
    return out


def staleness(db: Session, copy: Optional[Project], f: FrozenAttachment) -> dict:
    """The re-freeze warning: the copy's set-up was saved again after the freeze, or a newer run of the same
    calculation has finished since. {"stale": [reasons]} (empty: none)."""
    if copy is None:
        return {"stale": []}
    p = f.provenance or {}
    out = []
    if p.get("settings_version") is not None and (copy.settings_version or 1) > int(p["settings_version"]):
        out.append("setup_changed")
    if p.get("job_id") and p.get("kind") and db.query(Job.id).filter(
            Job.project_id == copy.id, Job.kind == p["kind"], Job.status == "succeeded", Job.id != p["job_id"],
            Job.finished_at > f.frozen_at).first():
        out.append("newer_run")
    return {"stale": out}


def answered(entry: dict) -> bool:
    """An answer counts when it has text, a typed number or a frozen output - except that a question that must be
    frozen needs a frozen output (``missing_frozen``)."""
    if missing_frozen(entry):
        return False
    return bool((entry.get("text") or "").strip() or (entry.get("value") or "").strip() or entry.get("attachments"))


def missing_frozen(entry: dict) -> bool:
    q = entry.get("question") or {}
    return bool(q.get("require_frozen")) and any(k != "text" for k in q.get("kinds") or []) \
        and not entry.get("attachments")


def snapshot_answers(db: Session, a: Assignment, student_id: int) -> list:
    """What the submission keeps: per question its number, text, kinds, marks and version, the answer, the frozen
    attachments (with provenance)."""
    return [{"question_id": e["question"]["id"], "number": e["question"]["number"], "question": e["question"]["text"],
             "kinds": e["question"]["kinds"], "marks": e["question"]["marks"], "version": e["question"]["version"],
             "require_frozen": e["question"]["require_frozen"],
             "answer": e["text"], "value": e["value"], "unit": e["unit"],
             "answered_version": e["question_version"], "updated_at": e["updated_at"],
             "attachments": e["attachments"]} for e in answers_view(db, a, student_id)]


def runs_of(db: Session, project_id: str) -> list:
    """The runs (jobs) of a student's copy, oldest first: id, kind, status, parameters, times, CPU seconds."""
    jobs = db.query(Job).filter(Job.project_id == project_id).order_by(Job.created_at, Job.id).all()
    return [{"id": j.id, "kind": j.kind, "status": j.status, "params": j.params or {}, "created_at": S.ts(j.created_at),
             "started_at": S.ts(j.started_at), "finished_at": S.ts(j.finished_at),
             "duration_s": round((j.finished_at - j.started_at).total_seconds(), 1)
             if j.finished_at and j.started_at else None, "cpu_seconds": j.cpu_seconds} for j in jobs]


# == questions (the teacher) ==========================================================================================
class QuestionIn(BaseModel):
    text: str = Field("", max_length=20000)
    kinds: List[str] = Field(default_factory=lambda: ["text"])
    marks: Optional[float] = Field(None, ge=0, le=10000)
    require_frozen: bool = False
    marking_guide: str = Field("", max_length=20000)          # staff only (G9b)


class QuestionPatch(BaseModel):
    text: Optional[str] = Field(None, max_length=20000)
    kinds: Optional[List[str]] = None
    marks: Optional[float] = Field(None, ge=0, le=10000)
    clear_marks: bool = False
    require_frozen: Optional[bool] = None
    marking_guide: Optional[str] = Field(None, max_length=20000)
    position: Optional[int] = None          # the new place, 1-based


def _kinds(kinds: List[str]) -> list:
    bad = [k for k in kinds if k not in KINDS]
    if bad or not kinds:
        raise HTTPException(422, f"kinds: one or more of {', '.join(KINDS)}")
    return [k for k in KINDS if k in kinds]


def _started(db: Session, a: Assignment) -> list:
    """The students who have started the assignment (their copies)."""
    return [s for (s,) in db.query(AssignmentCopy.student_id).filter(AssignmentCopy.assignment_id == a.id).all()]


def _renumber(db: Session, a: Assignment, order: list) -> None:
    for i, q in enumerate(order):
        q.position = i + 1


@router.get("/assignments/{assignment_id}/questions")
def list_questions(assignment_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = K.assignment_for(db, user, assignment_id, "view")
    return questions_view(db, a.id, is_staff(db, user, a))


@router.post("/assignments/{assignment_id}/questions", status_code=201)
def add_question(assignment_id: str, body: QuestionIn, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    a = K.assignment_for(db, user, assignment_id, "manage_assignments")
    order = questions_of(db, a.id)
    q = AssignmentQuestion(assignment_id=a.id, position=len(order) + 1, text=body.text.strip(),
                           kinds=_kinds(body.kinds), marks=body.marks, require_frozen=body.require_frozen,
                           marking_guide=body.marking_guide.strip())
    db.add(q)
    db.flush()
    audit(db, user.id, "question.added", a.id, question=q.id, number=len(order) + 1)
    _tell_started(db, a, f"“{a.title}” has a new question ({len(order) + 1})")
    db.commit()
    return question_view(q, len(order) + 1, staff=True)


def _question(db: Session, user: User, question_id: str, action: str) -> tuple:
    q = db.get(AssignmentQuestion, question_id)
    a = K.assignment_for(db, user, q.assignment_id if q else None, action)
    return q, a


def _tell_started(db: Session, a: Assignment, title: str) -> None:
    """A change to the questions after students started: tell those still in the class."""
    if a.status != "open":
        return
    active = {u for (u,) in db.query(ClassMember.user_id).filter(ClassMember.class_id == a.class_id,
                                                                 ClassMember.role == "student",
                                                                 ClassMember.status == "active").all()}
    for uid in _started(db, a):
        if uid in active:
            db.add(Notification(user_id=uid, kind="class", title=title[:255], link=f"/assignments/{a.id}",
                                body="Your answers are kept; check them against the question as it is now."))


@router.patch("/questions/{question_id}")
def change_question(question_id: str, body: QuestionPatch, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    q, a = _question(db, user, question_id, "manage_assignments")
    changed = {}
    if body.text is not None and body.text.strip() != q.text:
        q.text = body.text.strip()
        changed["text"] = True
    if body.kinds is not None and _kinds(body.kinds) != list(q.kinds or []):
        q.kinds = _kinds(body.kinds)
        changed["kinds"] = q.kinds
    if body.clear_marks and q.marks is not None:
        q.marks = changed["marks"] = None
    elif body.marks is not None and body.marks != q.marks:
        q.marks = changed["marks"] = body.marks
    if body.require_frozen is not None and body.require_frozen != bool(q.require_frozen):
        q.require_frozen = changed["require_frozen"] = body.require_frozen
    guide_changed = body.marking_guide is not None and body.marking_guide.strip() != (q.marking_guide or "")
    if guide_changed:                         # staff only: no new version, no notice to students
        q.marking_guide = body.marking_guide.strip()
    order = questions_of(db, a.id)
    n = order.index(q) + 1
    if changed:
        q.version += 1
        q.updated_at = utcnow()
        _tell_started(db, a, f"Question {n} of “{a.title}” changed")
    if body.position is not None and body.position != n:
        order.remove(q)
        order.insert(max(0, min(len(order), body.position - 1)), q)
        _renumber(db, a, order)
        changed["position"] = body.position
    if changed or guide_changed:
        audit(db, user.id, "question.changed", a.id, question=q.id, version=q.version,
              **{**changed, **({"marking_guide": True} if guide_changed else {})})
        db.commit()
    order = questions_of(db, a.id)
    return question_view(q, order.index(q) + 1, staff=True)


@router.delete("/questions/{question_id}")
def delete_question(question_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    q, a = _question(db, user, question_id, "manage_assignments")
    used = db.query(Answer).filter(Answer.question_id == q.id, Answer.text != "").count() + db.query(
        FrozenAttachment).filter(FrozenAttachment.question_id == q.id).count()
    if used:
        raise HTTPException(409, f"{used} answer(s) to this question exist: change the question instead.")
    db.query(Answer).filter(Answer.question_id == q.id).delete(synchronize_session=False)
    db.delete(q)
    db.flush()
    _renumber(db, a, questions_of(db, a.id))
    audit(db, user.id, "question.deleted", a.id, question=q.id)
    db.commit()
    return {"ok": True}


# == answers (the student) ============================================================================================
class AnswerIn(BaseModel):
    text: Optional[str] = Field(None, max_length=50000)    # the explanation (Markdown + LaTeX); None: unchanged
    value: Optional[str] = Field(None, max_length=60)  # a "number" question: the value, as typed
    unit: Optional[str] = Field(None, max_length=40)


NUMBER_RE = re.compile(r"^[-+−]?(\d+([.,]\d*)?|[.,]\d+)([eE][-+−]?\d+)?$")


def check_number(value: str) -> str:
    """A typed number: digits with an optional sign, decimal point (or comma) and exponent; "" for none."""
    v = (value or "").strip().replace(" ", "")
    if v and not NUMBER_RE.match(v):
        raise HTTPException(422, "The value must be a number (e.g. 32.3, -1.2e-3); put the unit in the unit box and "
                                 "words in the explanation.")
    return v


@router.get("/assignments/{assignment_id}/answers")
def my_answers(assignment_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A student's own answers (with the short history)."""
    a = K.assignment_for(db, user, assignment_id, "start")
    return answers_view(db, a, user.id, history=True)


@router.get("/assignments/{assignment_id}/answers/{student_id}")
def student_answers(assignment_id: str, student_id: int, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    """Teacher and TAs: one student's working answers (read-only)."""
    a = K.assignment_for(db, user, assignment_id, "view_roster")
    _log_answers_look(db, user, a, student_id, "answers")
    return answers_view(db, a, student_id)


def _log_answers_look(db: Session, user: User, a: Assignment, student_id: int, what: str) -> None:
    """A look at a student's answers or frozen outputs is logged against their copy, as a look at the copy is."""
    from .classes import log_staff_view
    p = my_copy(db, a, student_id)
    if p is not None:
        log_staff_view(db, user, p, what)


def _open_for_answers(db: Session, a: Assignment) -> None:
    k = db.get(SchoolClass, a.class_id)
    if a.status != "open" or k is None or k.status != "open":
        raise HTTPException(409, "Answers can be changed only while the assignment and its class are open.")


@router.put("/questions/{question_id}/answer")
def save_answer(question_id: str, body: AnswerIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Autosave: the answer's text. The state before is kept in the short history (autosaves within a minute of the
    newest kept state replace it)."""
    q, a = _question(db, user, question_id, "start")
    _open_for_answers(db, a)
    x = db.query(Answer).filter(Answer.question_id == q.id, Answer.student_id == user.id).one_or_none()
    now = utcnow()
    if x is None:
        x = Answer(assignment_id=a.id, question_id=q.id, student_id=user.id, text="", question_version=q.version,
                   updated_at=now)
        db.add(x)
        db.flush()
    if body.text is not None and body.text != x.text:
        if x.text:
            last = db.query(AnswerRevision).filter(AnswerRevision.answer_id == x.id) \
                .order_by(AnswerRevision.saved_at.desc(), AnswerRevision.id.desc()).first()
            if last is not None and (now - last.saved_at).total_seconds() < REVISION_GAP_S:
                pass                                       # the newest kept state stays as it was a minute ago
            else:
                db.add(AnswerRevision(answer_id=x.id, text=x.text, saved_at=x.updated_at))
                db.flush()
                old = db.query(AnswerRevision.id).filter(AnswerRevision.answer_id == x.id) \
                    .order_by(AnswerRevision.saved_at.desc(), AnswerRevision.id.desc()).offset(KEEP_REVISIONS).all()
                if old:
                    db.query(AnswerRevision).filter(AnswerRevision.id.in_([i for (i,) in old])) \
                        .delete(synchronize_session=False)
        x.text = body.text
    if body.value is not None or body.unit is not None:
        if "number" not in (q.kinds or []):
            raise HTTPException(422, "This question does not ask for a number.")
        if body.value is not None:
            x.value = check_number(body.value)
        if body.unit is not None:
            x.unit = body.unit.strip()
    x.question_version, x.updated_at = q.version, now
    db.commit()
    return {"question_id": q.id, "text": x.text, "value": x.value, "unit": x.unit,
            "question_version": x.question_version, "updated_at": S.ts(now)}


def my_copy(db: Session, a: Assignment, student_id: int) -> Optional[Project]:
    row = db.query(AssignmentCopy).filter(AssignmentCopy.assignment_id == a.id,
                                          AssignmentCopy.student_id == student_id).one_or_none()
    p = db.get(Project, row.project_id) if row is not None and row.project_id else None
    return p if p is not None and p.assignment_id == a.id else None


# == Freeze & Attach (A7b) ============================================================================================
FIGURE_EXT = (".png", ".svg", ".jpg", ".jpeg", ".gif", ".webp", ".pdf")
TABLE_EXT = (".csv", ".tsv", ".dat", ".txt", ".json")
MAX_VALUES = 300


def file_kind(name: str, content_type: str) -> Optional[str]:
    n = (name or "").lower()
    if (content_type or "").startswith("image/") or n.endswith(FIGURE_EXT):
        return "figure"
    if n.endswith(TABLE_EXT) or (content_type or "") in ("text/csv", "text/tab-separated-values"):
        return "table"
    return None


def _copy_runs(db: Session, a: Assignment, user: User) -> tuple:
    copy = my_copy(db, a, user.id)
    if copy is None:
        raise HTTPException(409, "Start the assignment first: freezing works on your copy's runs.")
    return copy, db.query(Job).filter(Job.project_id == copy.id, Job.status == "succeeded") \
        .order_by(Job.finished_at.desc(), Job.created_at.desc()).all()


def _run(db: Session, a: Assignment, user: User, job_id: str) -> tuple:
    copy, runs = _copy_runs(db, a, user)
    j = next((x for x in runs if x.id == job_id), None)
    if j is None:
        raise HTTPException(404, "No such finished run of your copy.")
    return copy, j


def _run_files(db: Session, copy: Project, j: Job) -> list:
    from ..models import StoredFile
    return db.query(StoredFile).filter(StoredFile.job_id == j.id, StoredFile.project_id == copy.id,
                                       StoredFile.status == "ready").order_by(StoredFile.name).all()


def _figures_zip(db: Session, copy: Project, j: Job) -> Optional[bytes]:
    """The run's figures zip (drawn on the server first when the run has none yet but its results allow them)."""
    from .. import figures as FIG
    from ..models import StoredFile
    from ..storage import get_storage
    if not (j.result or {}).get("figures_file") and FIG.can_make(j):
        try:
            FIG.make_for_job(j.id)
        except ValueError:
            pass
        db.expire(j)
    fid = (j.result or {}).get("figures_file")
    f = db.get(StoredFile, fid) if fid else None
    if f is None or f.project_id != copy.id or f.status != "ready":
        return None
    return get_storage().get_bytes(f.key)


def _tables(db: Session, copy: Project, j: Job) -> list:
    out = []
    for tid, title, v in FS.views_for_job(j):
        t = FS.view_table(v)
        if t is not None and t[1]:
            out.append({"table_id": tid, "title": v.get("title") or v.get("type"), "calculation": title,
                        "columns": len(t[0]), "rows": len(t[1])})
    for f in _run_files(db, copy, j):
        if file_kind(f.name, f.content_type) == "table" and not f.name.lower().endswith(".json"):
            out.append({"table_id": f"file:{f.id}", "title": f.name, "calculation": "", "columns": None, "rows": None})
    return out


def _table(db: Session, copy: Project, j: Job, table_id: str) -> tuple:
    """(headers, rows, row labels, title) of one table of the run."""
    from ..models import StoredFile
    from ..storage import get_storage
    if table_id.startswith("file:"):
        f = db.get(StoredFile, table_id[5:])
        if f is None or f.job_id != j.id or f.project_id != copy.id or f.status != "ready":
            raise HTTPException(404, "No such table of that run.")
        h, rows, labels = FS.csv_table(get_storage().get_bytes(f.key))
        return h, rows, labels, f.name
    for tid, title, v in FS.views_for_job(j):
        if tid == table_id:
            t = FS.view_table(v)
            if t is not None:
                return t[0], t[1][:FS.MAX_ROWS], t[2][:FS.MAX_ROWS], v.get("title") or v.get("type")
    raise HTTPException(404, "No such table of that run.")


@router.get("/assignments/{assignment_id}/freezable")
def freezable(assignment_id: str, job_id: Optional[str] = None, user: User = Depends(current_user),
              db: Session = Depends(get_db)):
    """What can be frozen: the finished runs of my copy; for one run, its figures (drawn on the server when it has
    none yet), its table files, its named quantities with units (and, apart, the bookkeeping numbers), and its
    tables to pick one value from."""
    a = K.assignment_for(db, user, assignment_id, "start")
    if job_id is None:
        copy, runs = _copy_runs(db, a, user)
        return {"runs": [{"id": j.id, "kind": j.kind, "finished_at": S.ts(j.finished_at), "params": j.params or {}}
                         for j in runs]}
    copy, j = _run(db, a, user, job_id)
    data = _figures_zip(db, copy, j)
    figures = [{"figure": png, "name": png.rsplit("/", 1)[-1], "svg": bool(svg)}
               for png, svg in (FS.zip_figures(data) if data else [])]
    files = [{"file_id": f.id, "name": f.name, "kind": file_kind(f.name, f.content_type), "size": f.size}
             for f in _run_files(db, copy, j) if file_kind(f.name, f.content_type)]
    named, advanced = FS.quantities(j.result or {})
    return {"figures": figures, "files": files, "quantities": named, "advanced": advanced,
            "tables": _tables(db, copy, j)}


@router.get("/assignments/{assignment_id}/freezable/table")
def freezable_table(assignment_id: str, job_id: str, table_id: str, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    a = K.assignment_for(db, user, assignment_id, "start")
    copy, j = _run(db, a, user, job_id)
    head, rows, labels, title = _table(db, copy, j, table_id)
    return {"title": title, "headers": head, "rows": rows, "row_labels": labels}


@router.get("/assignments/{assignment_id}/freezable/figure")
def freezable_figure(assignment_id: str, job_id: str, figure: str, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    """A preview of one of the run's drawn figures (PNG)."""
    from fastapi.responses import Response
    a = K.assignment_for(db, user, assignment_id, "start")
    copy, j = _run(db, a, user, job_id)
    data = _figures_zip(db, copy, j)
    if data is None or figure not in dict(FS.zip_figures(data)):
        raise HTTPException(404, "No such figure of that run.")
    return Response(FS.zip_member(data, figure), media_type="image/png")


class FreezeIn(BaseModel):
    job_id: str
    file_id: Optional[str] = None          # a figure or table file of the run
    figure: Optional[str] = None           # a drawn figure (its PNG in the run's figures zip; the SVG goes with it)
    path: Optional[str] = None             # a named quantity or a number of the result
    view_id: Optional[str] = None          # a plot as the reader sees it: the view of the stored result, redrawn
    view_state: Optional[dict] = None      # with x_range / y_range / series / bands (nothing else is taken)
    table_id: Optional[str] = None         # a value in a table: the table, its row (0-based) and column
    row: Optional[int] = None
    column: Optional[int] = None
    label: str = Field("", max_length=255)


def _draw(view: dict, calculation: str, j: Job) -> tuple:
    """(PNG, SVG) of a view, drawn on the server with the figures' renderer (prayoga_core.figures), footer with the
    calculation and the run."""
    import os
    import tempfile
    from prayoga_core import figures as FG
    foot = FG.footer(calculation=calculation or j.kind, run=j.id, extra=["frozen view"])
    with tempfile.TemporaryDirectory() as tmp:
        paths = FG.render_view(view, os.path.join(tmp, "view"), footer=foot)
        if not paths:
            raise HTTPException(422, "That view is not a plot.")
        files = {}
        for p in paths:
            with open(p, "rb") as fh:
                files[os.path.splitext(p)[1]] = fh.read()
    return files[".png"], files[".svg"]


def _sha(data: bytes) -> str:
    import hashlib
    return hashlib.sha256(data).hexdigest()


@router.post("/questions/{question_id}/attachments", status_code=201)
def freeze(question_id: str, body: FreezeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Freeze & Attach: an immutable copy of a figure (a drawn PNG with its SVG, or a figure file), a table file, a
    named quantity or number of the result, or one value of a table (with its place), with the provenance (the run,
    its parameters and times, the SHA-256, when frozen), attached to my answer."""
    from ..models import StoredFile, new_id
    from ..storage import get_storage
    q, a = _question(db, user, question_id, "start")
    _open_for_answers(db, a)
    copy, j = _run(db, a, user, body.job_id)
    now = utcnow()
    prov = {"job_id": j.id, "kind": j.kind, "params": j.params or {}, "project_id": copy.id,
            "settings_version": copy.settings_version or 1,
            "created_at": S.ts(j.created_at), "started_at": S.ts(j.started_at), "finished_at": S.ts(j.finished_at),
            "frozen_at": S.ts(now)}
    att = FrozenAttachment(id=new_id(), assignment_id=a.id, question_id=q.id, student_id=user.id,
                           label=body.label.strip(), provenance=prov, frozen_at=now)
    storage = get_storage()
    base = f"frozen/{a.id}/{user.id}/{att.id}"
    if body.figure:
        data = _figures_zip(db, copy, j)
        pairs = dict(FS.zip_figures(data)) if data else {}
        if body.figure not in pairs:
            raise HTTPException(404, "No such figure of that run.")
        png = FS.zip_member(data, body.figure)
        name = body.figure.rsplit("/", 1)[-1]
        att.kind, att.name, att.key, att.content_type, att.size = "figure", name, f"{base}/{name}", "image/png", len(png)
        storage.put_bytes(att.key, png, "image/png")
        att.sha256 = _sha(png)
        prov.update(figure=name, drawn="server (the figures of the run)")
        if pairs[body.figure]:
            svg = FS.zip_member(data, pairs[body.figure])
            storage.put_bytes(f"{att.key[:-4]}.svg", svg, "image/svg+xml")
            prov.update(svg=name[:-4] + ".svg", svg_sha256=_sha(svg))
    elif body.view_id:
        group = (body.view_state or {}).get("group")
        found = next(((title, v) for tid, title, v in FS.views_for_job(j, group=group) if tid == body.view_id), None)
        if found is None:
            raise HTTPException(404, "No such plot in that run.")
        title, v = found
        try:
            view, kept = FS.apply_view_state(v, body.view_state or {})
        except ValueError as exc:
            raise HTTPException(422, f"The plot's view: {exc}") from None
        png, svg = _draw(view, title, j)
        name = "".join(c if c.isalnum() else "_" for c in (v.get("title") or v.get("type") or "figure"))[:60] + ".png"
        att.kind, att.name, att.key, att.content_type, att.size = "figure", name, f"{base}/{name}", "image/png", len(png)
        storage.put_bytes(att.key, png, "image/png")
        storage.put_bytes(f"{att.key[:-4]}.svg", svg, "image/svg+xml")
        att.sha256 = _sha(png)
        prov.update(view_id=body.view_id, view_title=v.get("title"), view_state=kept, figure=name,
                    svg=name[:-4] + ".svg", svg_sha256=_sha(svg), drawn="server (redrawn from the stored result)")
    elif body.file_id:
        f = db.get(StoredFile, body.file_id)
        if f is None or f.job_id != j.id or f.project_id != copy.id or f.status != "ready" \
                or not file_kind(f.name, f.content_type):
            raise HTTPException(404, "No such figure or table of that run.")
        data = storage.get_bytes(f.key)
        att.kind, att.name, att.key, att.content_type = file_kind(f.name, f.content_type), f.name, f"{base}/{f.name}", \
            f.content_type
        storage.put_bytes(att.key, data, f.content_type)
        att.size, att.sha256 = len(data), _sha(data)
        prov.update(file=f.name, file_id=f.id)
    elif body.path:
        try:
            v, unit, label = FS.value_at(j.result or {}, body.path)
        except KeyError:
            raise HTTPException(404, "No such value in that run's result.") from None
        att.kind, att.value = "value", repr(v) if isinstance(v, float) else str(v)
        prov.update(path=body.path, quantity=label, unit=unit)
        att.sha256 = _sha(f"{j.id}:{body.path}:{att.value}".encode())
    elif body.table_id and body.row is not None and body.column is not None:
        head, rows, labels, title = _table(db, copy, j, body.table_id)
        if not (0 <= body.row < len(rows)) or not (0 <= body.column < len(rows[body.row])):
            raise HTTPException(404, "No such cell in that table.")
        cell = rows[body.row][body.column]
        col = str(head[body.column]) if body.column < len(head) else f"column {body.column + 1}"
        att.kind = "value"
        att.value = (repr(cell) if isinstance(cell, float) else str(cell))[:120]
        unit = re.search(r"\(([^()]+)\)\s*$", col)                   # "E − E_F (eV)": eV, as a named value has it
        prov.update(table=title, table_id=body.table_id, row=body.row, column=col,
                    row_key=rows[body.row][0] if rows[body.row] else None,
                    row_label=labels[body.row] if body.row < len(labels) else None,
                    **({"unit": unit.group(1).strip()} if unit else {}))
        att.sha256 = _sha(f"{j.id}:{body.table_id}:{body.row}:{body.column}:{att.value}".encode())
    else:
        raise HTTPException(422, "Give a figure, a view_id, a file_id, a path, or a table_id with a row and a column.")
    att.provenance = prov
    db.add(att)
    audit(db, user.id, "answer.frozen", a.id, question=q.id, attachment=att.id, kind=att.kind, job=j.id)
    db.commit()
    return attachment_view(att)


def _attachment(db: Session, user: User, attachment_id: str, action: str) -> tuple:
    f = db.get(FrozenAttachment, attachment_id)
    a = K.assignment_for(db, user, f.assignment_id if f else None, action)
    return f, a


@router.delete("/attachments/{attachment_id}")
def unfreeze(attachment_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Take a frozen output off my answer (a submission that holds it keeps it)."""
    f, a = _attachment(db, user, attachment_id, "start")
    if f.student_id != user.id:
        raise HTTPException(404, "Attachment not found.")
    _open_for_answers(db, a)
    if f.detached_at is None:
        f.detached_at = utcnow()
        audit(db, user.id, "answer.unfrozen", a.id, attachment=f.id, question=f.question_id)
        db.commit()
    return {"ok": True}


@router.get("/attachments/{attachment_id}/download")
def attachment_download(attachment_id: str, format: str = "", user: User = Depends(current_user),
                        db: Session = Depends(get_db)):
    """The frozen figure or table: for its student, and the class's teacher and TAs (and an admin's look)."""
    from fastapi.responses import RedirectResponse, StreamingResponse
    from ..storage import get_storage
    f = db.get(FrozenAttachment, attachment_id)
    a = db.get(Assignment, f.assignment_id) if f else None
    if f is None or a is None:
        raise HTTPException(404, "Attachment not found.")
    if f.student_id != user.id:
        K.assignment_for(db, user, a.id, "view_roster")
        _log_answers_look(db, user, a, f.student_id, "attachment")
    else:
        K.assignment_for(db, user, a.id, "view")
    if not f.key:
        raise HTTPException(404, "A value has no file.")
    storage = get_storage()
    if format == "svg":                                  # a drawn figure's SVG (kept with its PNG)
        from fastapi.responses import Response
        svg = (f.provenance or {}).get("svg")
        if not svg or not f.key.endswith(".png"):
            raise HTTPException(404, "This figure has no SVG.")
        return Response(storage.get_bytes(f.key[:-4] + ".svg"), media_type="image/svg+xml",
                        headers={"Content-Disposition": f'inline; filename="{svg}"'})
    url = storage.download_link(f.key, f.name)
    if url:
        return RedirectResponse(url, status_code=307)
    fh = storage.open(f.key)

    def chunks():
        with fh:
            while True:
                c = fh.read(1 << 20)
                if not c:
                    return
                yield c
    safe = f.name.replace('"', "")
    return StreamingResponse(chunks(), media_type=f.content_type or "application/octet-stream",
                             headers={"Content-Disposition": f'inline; filename="{safe}"', "Content-Length": str(f.size)})


def frozen_keys(db: Session, assignment_ids: list, student_id: Optional[int] = None, detached_only: bool = False) -> list:
    """The stored objects of frozen attachments (to delete with a class, an assignment or a student's submissions)."""
    q = db.query(FrozenAttachment.key).filter(FrozenAttachment.assignment_id.in_(assignment_ids or ["-"]),
                                              FrozenAttachment.key.isnot(None))
    if student_id is not None:
        q = q.filter(FrozenAttachment.student_id == student_id)
    if detached_only:
        q = q.filter(FrozenAttachment.detached_at.isnot(None))
    keys = [k for (k,) in q.all()]
    return keys + [k[:-4] + ".svg" for k in keys if k.endswith(".png")]   # a drawn figure's SVG goes with it


# == the answers and frozen values export (Should items: integrity checks by hand, instrumentation) =================
ANSWER_COLUMNS = ["roll_number", "student", "submission", "submitted_at", "late", "question", "question_version",
                  "answered_version", "typed_value", "typed_unit", "answer", "frozen_kind", "frozen_label",
                  "frozen_value", "frozen_unit", "frozen_source",
                  "run_id", "run_finished_at", "frozen_at", "sha256", "freezes", "removals",
                  "last_freeze_to_submit_min"]


@router.get("/assignments/{assignment_id}/answers.csv")
def answers_csv(assignment_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Every student's latest submission, one row per frozen output (or one per question without any): the answer,
    the question's version and the version answered, the frozen value / file with its run and SHA-256; and per
    student and question the freeze instrumentation - freezes, removals, minutes from the last freeze to the submit."""
    import csv
    import io
    from fastapi.responses import Response
    from ..models import AuditLog
    a = K.assignment_for(db, user, assignment_id, "export")
    rolls = dict(db.query(ClassMember.user_id, ClassMember.roll_number).filter(ClassMember.class_id == a.class_id).all())
    subs = db.query(Submission).filter(Submission.assignment_id == a.id) \
        .order_by(Submission.student_id, Submission.submitted_at, Submission.id).all()
    latest: dict = {}
    count: dict = {}
    for s in subs:
        latest[s.student_id] = s
        count[s.student_id] = count.get(s.student_id, 0) + 1
    events: dict = {}
    for e in db.query(AuditLog).filter(AuditLog.target == a.id,
                                       AuditLog.action.in_(("answer.frozen", "answer.unfrozen"))).all():
        events.setdefault((e.actor_id, (e.detail or {}).get("question")), []).append(e)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=ANSWER_COLUMNS)
    w.writeheader()
    for sid, s in latest.items():
        u = db.get(User, sid)
        for x in s.answers or []:
            evs = events.get((sid, x.get("question_id")), [])
            frozen = [e.at for e in evs if e.action == "answer.frozen" and e.at <= s.submitted_at]
            base = {"roll_number": rolls.get(sid, ""), "student": _name(u), "submission": count[sid],
                    "submitted_at": S.ts(s.submitted_at), "late": "yes" if s.late else "no",
                    "question": x.get("number"), "question_version": x.get("version"),
                    "answered_version": x.get("answered_version") or "", "answer": x.get("answer") or "",
                    "typed_value": x.get("value") or "", "typed_unit": x.get("unit") or "",
                    "freezes": sum(1 for e in evs if e.action == "answer.frozen" and e.at <= s.submitted_at),
                    "removals": sum(1 for e in evs if e.action == "answer.unfrozen" and e.at <= s.submitted_at),
                    "last_freeze_to_submit_min": f"{(s.submitted_at - max(frozen)).total_seconds() / 60:.1f}"
                    if frozen else ""}
            atts = x.get("attachments") or []
            if not atts:
                w.writerow(base)
            for f in atts:
                p = f.get("provenance") or {}
                w.writerow({**base, "frozen_kind": f.get("kind"), "frozen_label": f.get("label"),
                            "frozen_value": f.get("value") or "", "frozen_unit": p.get("unit") or "",
                            "frozen_source": p.get("path") or p.get("figure") or p.get("file") or (
                                f"{p.get('table')} [row {p.get('row')}, {p.get('column')}]" if p.get("table") else ""),
                            "run_id": p.get("job_id", ""), "run_finished_at": p.get("finished_at", ""),
                            "frozen_at": f.get("frozen_at", ""), "sha256": f.get("sha256", "")})
    audit(db, user.id, "assignment.answers_exported", a.id, students=len(latest))
    db.commit()
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in a.title)[:60] or "assignment"
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{safe}_answers.csv"'})
