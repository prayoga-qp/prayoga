# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Similar answers (1.0.1): the class's teacher and TAs only - a flag for review, never a verdict or a penalty; students
never see it (prayoga_server.similarity for the method).

- GET /assignments/{id}/similarity: per question the pairs of students whose free-text answers score from the low
  floor up, the flagged ones first (Jaccard >= T or containment >= T_c: the class's settings, or ``threshold`` /
  ``containment``; ``common_share``: the server's PRAYOGA_SIMILARITY_COMMON_SHARE, or this), with both answers and
  links to both snapshots, and how much common phrasing was dropped. ``submissions``:
  "latest" (default; each student's latest submission) or "all" (every submission, one pair per two students: their
  most similar). ``question``: one question only.
- GET /assignments/{id}/similarity.csv: the same pairs as CSV.
Each run is audited (``similarity.run`` / ``similarity.export``: who, the settings, how many pairs). Everything runs
on the server; nothing goes to an outside service.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import classes as K
from .. import similarity as SIM
from ..auth import current_user
from ..db import get_db
from ..models import Assignment, AssignmentQuestion, ClassMember, SchoolClass, Submission, User, audit
from . import serialize as S
from .members import _name

router = APIRouter(tags=["similarity"])

CSV_COLUMNS = ("question", "flagged", "score", "containment", "shared_phrases", "same_values", "roll_a", "student_a",
               "submission_a", "submitted_at_a", "roll_b", "student_b", "submission_b", "submitted_at_b", "answer_a",
               "answer_b")


def _staff_assignment(db: Session, user: User, assignment_id: str) -> tuple:
    a = K.assignment_for(db, user, assignment_id, "view")
    k = db.get(SchoolClass, a.class_id)
    from .classes import _staff
    if user.id not in _staff(db, k):
        raise HTTPException(403, "Only the class's teacher and TAs see similar answers.")
    return a, k


def _setting(name: str, given: Optional[float], stored: Optional[float], default: float) -> float:
    v = float(given if given is not None else (stored if stored is not None else default))
    if not 0 < v <= 1:
        raise HTTPException(422, f"{name}: above 0, at most 1")
    return v


def run(db: Session, a: Assignment, k: SchoolClass, *, submissions: str = "latest", threshold: Optional[float] = None,
        containment: Optional[float] = None, common_share: Optional[float] = None, floor: Optional[float] = None,
        question: Optional[str] = None) -> dict:
    """The check (see the module): {"threshold", "containment", "common_share", "floor", "submissions", "questions":
    [{id, number, compared, skipped_short, common_dropped, common_share_of_answer, common_heavy, flagged, pairs:
    [{score, containment, shared, same_values, flagged, flagged_by, a, b}]}], "pairs", "flagged"}."""
    if submissions not in ("latest", "all"):
        raise HTTPException(422, "submissions: latest or all")
    thr = _setting("threshold", threshold, k.similarity_threshold, SIM.DEFAULT_THRESHOLD)
    con = _setting("containment", containment, k.similarity_containment, SIM.DEFAULT_CONTAINMENT)
    from ..config import get_settings
    com = _setting("common_share", common_share, None, get_settings().similarity_common_share)
    flo = SIM.LIST_FLOOR if floor is None else float(floor)
    if not 0 <= flo <= 1:
        raise HTTPException(422, "floor: from 0 to 1")
    subs = db.query(Submission).filter(Submission.assignment_id == a.id) \
        .order_by(Submission.student_id, Submission.submitted_at, Submission.id).all()
    number: dict = {}
    by_student: dict = {}
    for s in subs:
        by_student.setdefault(s.student_id, []).append(s)
        number[s.id] = len(by_student[s.student_id])
    use = [s for ss in by_student.values() for s in (ss[-1:] if submissions == "latest" else ss)]
    rolls = dict(db.query(ClassMember.user_id, ClassMember.roll_number).filter(ClassMember.class_id == k.id).all())
    names = {uid: _name(db.get(User, uid)) for uid in by_student}
    qs = db.query(AssignmentQuestion).filter(AssignmentQuestion.assignment_id == a.id) \
        .order_by(AssignmentQuestion.position, AssignmentQuestion.created_at).all()
    if question is not None and question not in {q.id for q in qs}:
        raise HTTPException(404, "No such question in this assignment.")
    out = []
    for i, q in enumerate(qs, 1):
        if question is not None and q.id != question:
            continue
        entries, side = [], {}
        for s in use:
            x = next((e for e in s.answers or [] if e.get("question_id") == q.id), None)
            if x is None:
                continue
            values = [x.get("value")] + [f.get("value") for f in x.get("attachments") or [] if f.get("kind") == "value"]
            key = f"{s.id}"
            entries.append({"key": key, "student": s.student_id, "text": x.get("answer") or "", "values": values})
            side[key] = {"student_id": s.student_id, "student": names.get(s.student_id, ""),
                         "roll_number": rolls.get(s.student_id, ""), "submission_id": s.id,
                         "submission": number[s.id], "latest": s is by_student[s.student_id][-1],
                         "project_id": s.project_id, "submitted_at": S.ts(s.submitted_at), "late": bool(s.late),
                         "answer": x.get("answer") or ""}
        res = SIM.compare(q.text or "", entries, threshold=thr, containment=con, common_share=com, floor=flo)
        out.append({"id": q.id, "number": i, "text": q.text or "", "compared": res["compared"],
                    "skipped_short": res["skipped_short"], "common_dropped": res["common_dropped"],
                    "common_share_of_answer": res["common_share_of_answer"], "common_heavy": res["common_heavy"],
                    "flagged": sum(p["flagged"] for p in res["pairs"]),
                    "pairs": [{**{k_: v for k_, v in p.items() if k_ not in ("a", "b")}, "a": side[p["a"]],
                               "b": side[p["b"]]} for p in res["pairs"]]})
    return {"threshold": thr, "containment": con, "common_share": com, "floor": flo,
            "defaults": not any(v is not None for v in (threshold, containment, k.similarity_threshold,
                                                        k.similarity_containment)),
            "submissions": submissions, "questions": out, "pairs": sum(len(q["pairs"]) for q in out),
            "flagged": sum(q["flagged"] for q in out),
            "method": f"word 3-gram shingles: flagged at Jaccard >= {thr:g} or containment >= {con:g}, listed from "
                      f"Jaccard {flo:g}; numbers, the question's text and phrases in {com:.0%} or more of the answers "
                      "left out",
            "note": "A flag for review by the teacher or a TA, never a verdict or a penalty. Students do not see it."}


def _audited(res: dict, submissions: str, question: Optional[str]) -> dict:
    return {"submissions": submissions, "threshold": res["threshold"], "containment": res["containment"],
            "common_share": res["common_share"], "floor": res["floor"], "question": question, "pairs": res["pairs"],
            "flagged": res["flagged"]}


@router.get("/assignments/{assignment_id}/similarity")
def similarity(assignment_id: str, submissions: str = Query("latest"), threshold: Optional[float] = Query(None),
               containment: Optional[float] = Query(None), common_share: Optional[float] = Query(None),
               floor: Optional[float] = Query(None), question: Optional[str] = Query(None),
               user: User = Depends(current_user), db: Session = Depends(get_db)):
    a, k = _staff_assignment(db, user, assignment_id)
    res = run(db, a, k, submissions=submissions, threshold=threshold, containment=containment,
              common_share=common_share, floor=floor, question=question)
    audit(db, user.id, "similarity.run", a.id, **_audited(res, submissions, question))
    db.commit()
    return res


@router.get("/assignments/{assignment_id}/similarity.csv")
def similarity_csv(assignment_id: str, submissions: str = Query("latest"), threshold: Optional[float] = Query(None),
                   containment: Optional[float] = Query(None), common_share: Optional[float] = Query(None),
                   floor: Optional[float] = Query(None), question: Optional[str] = Query(None),
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    import csv
    import io
    from fastapi.responses import Response
    a, k = _staff_assignment(db, user, assignment_id)
    res = run(db, a, k, submissions=submissions, threshold=threshold, containment=containment,
              common_share=common_share, floor=floor, question=question)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_COLUMNS)
    w.writeheader()
    for q in res["questions"]:
        for p in q["pairs"]:
            w.writerow({"question": q["number"], "flagged": "yes" if p["flagged"] else "", "score": p["score"],
                        "containment": p["containment"],
                        "shared_phrases": p["shared"], "same_values": " ".join(p["same_values"]),
                        "roll_a": p["a"]["roll_number"], "student_a": p["a"]["student"],
                        "submission_a": p["a"]["submission"], "submitted_at_a": p["a"]["submitted_at"],
                        "roll_b": p["b"]["roll_number"], "student_b": p["b"]["student"],
                        "submission_b": p["b"]["submission"], "submitted_at_b": p["b"]["submitted_at"],
                        "answer_a": p["a"]["answer"], "answer_b": p["b"]["answer"]})
    audit(db, user.id, "similarity.export", a.id, **_audited(res, submissions, question))
    db.commit()
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in a.title)[:60] or "assignment"
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{safe}_similar_answers.csv"'})
