# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The research study (classes A7d; decided 13 Dec 2026; a per-class switch since 14 Dec 2026, migration 0019).

- **A study** (Study coordinators and admins make them, under Study) holds the consent wording the ethics committee
  approved, the **ethics approval** (PDF, with committee, approval number, valid from / until, PI, institution; later
  approvals as **renewals**) and the **participant information sheet** (PDF). Documents are kept with the class records
  (never deleted). A study can span several classes - also of other institutions on this server - each with an **arm**
  label ("PRAYOGA", "comparison").
- **Per class, off by default**: a class runs normally without it, and its students see nothing about a study. An
  admin or the class's assigned coordinator switches it on - only with the approval valid today, the information
  sheet, the approved wording, an arm and an independent coordinator (never the class's teacher or a TA). The teacher
  can only request it.
- **Paused**: when no approval is valid today (after "valid until", until a renewal is uploaded): no new consent and no
  export; students can still withdraw.
- **Study coordinator** is a site-wide permission an administrator gives (user page, audited). An administrator
  assigns coordinators to classes (Admin -> Classes).
- **Students** of a class with the study on see the study banner: the information sheet, the approval (document and
  number), the approved wording and an unticked choice, which they may tick and untick (withdraw) at any time - no
  effect on grades. Each change is audited. A student gets a pseudonym per class on their first choice.
- **Teacher and TAs** see nothing about consent - not who consented, not how many - until the coordinator releases
  it for the class after final grades; then the roster shows it.
- **The coordinator** of a class sees the students and their choices, releases the choices to the teacher, downloads
  the consenting students' data pseudonymised (with study and arm; no names, e-mail addresses or roll numbers) per
  class or for the whole study (optionally one arm), and the key (pseudonym -> student) separately.
- Audited: the switch, the documents, the wording, consent changes, requests, exports.
"""
from __future__ import annotations

import base64
import csv
import datetime
import hashlib
import io
import json
import os
import secrets
import tempfile
import zipfile
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from .. import classes as K
from ..auth import current_user
from ..db import get_db, utcnow
from ..models import (Assignment, AuditLog, ClassCoordinator, ClassMember, FrozenAttachment, Notification,
                      SchoolClass, Study, StudyConsent, StudyCoordinator, StudyDocument, Submission, User, audit)
from . import serialize as S
from .members import _find, _name

router = APIRouter(tags=["study"])

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
DOC_KINDS = ("approval", "renewal", "info_sheet")
MAX_PDF = 10 * 1024 * 1024


def today() -> datetime.date:
    return utcnow().date()


def _new_pseudonym(db: Session, k: SchoolClass) -> str:
    while True:
        code = "S-" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
        if not db.query(StudyConsent.id).filter(StudyConsent.class_id == k.id, StudyConsent.pseudonym == code).first():
            return code


def released(k: SchoolClass) -> bool:
    return k.consent_released_at is not None


def consents_for_staff(db: Session, k: SchoolClass) -> Optional[dict]:
    """{student id: consented} for the teacher and TAs - only once the coordinator has released it (else None)."""
    if not released(k):
        return None
    return {c.student_id: bool(c.consented) for c in db.query(StudyConsent).filter(StudyConsent.class_id == k.id)}


# == the study's state ================================================================================================
LEGACY = " study (from before 0019)"        # migration 0020's name for a class's per-class consent from before studies


def _docs(db: Session, study_id: str, withdrawn: bool = False) -> list:
    """The study's documents in upload order; withdrawn ones only when asked (managers' record)."""
    q = db.query(StudyDocument).filter(StudyDocument.study_id == study_id)
    if not withdrawn:
        q = q.filter(StudyDocument.withdrawn_at.is_(None))
    return q.order_by(StudyDocument.uploaded_at, StudyDocument.id).all()


def current_approval(db: Session, study: Study, on: Optional[datetime.date] = None) -> Optional[StudyDocument]:
    """The approval or renewal valid on the day (today), the latest uploaded of those (withdrawn ones never)."""
    day = on or today()
    valid = [d for d in _docs(db, study.id) if d.kind in ("approval", "renewal") and d.valid_from and d.valid_until
             and d.valid_from <= day <= d.valid_until]
    return valid[-1] if valid else None


def last_approval(db: Session, study: Study) -> Optional[StudyDocument]:
    """The approval in force, else the last one uploaded (for its particulars)."""
    return current_approval(db, study) or next(
        (d for d in reversed(_docs(db, study.id)) if d.kind in ("approval", "renewal")), None)


def info_sheet(db: Session, study: Study) -> Optional[StudyDocument]:
    sheets = [d for d in _docs(db, study.id) if d.kind == "info_sheet"]
    return sheets[-1] if sheets else None


def study_state(db: Session, st: Study, on: Optional[datetime.date] = None) -> str:
    """valid (an approval valid today), paused (paused by hand), expired (approvals, none valid today) or
    "no approval" (none uploaded). Only "valid" takes new consent and allows exports."""
    if st.paused_at is not None:
        return "paused"
    if current_approval(db, st, on):
        return "valid"
    return "expired" if last_approval(db, st) else "no approval"


def class_study(db: Session, k: SchoolClass) -> Optional[Study]:
    return db.get(Study, k.study_id) if k.study_id else None


def study_status(db: Session, k: SchoolClass) -> Optional[str]:
    """None (off: nothing about a study is shown), "on", or "paused" (no new consent, no export)."""
    st = class_study(db, k) if k.study_on else None
    if st is None:
        return None
    return "on" if study_state(db, st) == "valid" else "paused"


def coordinator_ids(db: Session, k: SchoolClass) -> set:
    """Who coordinates the class: its own coordinators and its study's."""
    out = {u for (u,) in db.query(ClassCoordinator.user_id).filter(ClassCoordinator.class_id == k.id).all()}
    if k.study_id:
        out |= {u for (u,) in db.query(StudyCoordinator.user_id).filter(StudyCoordinator.study_id == k.study_id).all()}
    return out


def _doc_json(d: StudyDocument, url: str) -> dict:
    out = {"id": d.id, "kind": d.kind, "name": d.name, "size": d.size, "sha256": d.sha256,
           "uploaded_at": S.ts(d.uploaded_at), "url": url}
    if d.kind in ("approval", "renewal"):
        out.update(committee=d.committee, approval_number=d.approval_number, pi=d.pi, institution=d.institution,
                   valid_from=d.valid_from.isoformat() if d.valid_from else None,
                   valid_until=d.valid_until.isoformat() if d.valid_until else None)
    return out


def banner(db: Session, k: SchoolClass) -> Optional[dict]:
    """What the class's students see of the study (None when it is off): its title, status, the approval in force (or
    the last one, when paused) and the information sheet, with their download links."""
    status = study_status(db, k)
    if status is None:
        return None
    st = class_study(db, k)
    appr = last_approval(db, st)
    sheet = info_sheet(db, st)
    url = lambda d: f"/api/classes/{k.id}/study/documents/{d.id}"        # noqa: E731
    return {"status": status, "title": st.title, "text": st.consent_text,
            "approval": _doc_json(appr, url(appr)) if appr else None,
            "info_sheet": _doc_json(sheet, url(sheet)) if sheet else None}


# == the student ======================================================================================================
class ConsentIn(BaseModel):
    consented: bool


def _student_class(db: Session, user: User, class_id: str) -> SchoolClass:
    k = K.class_for(db, user, class_id, "view")
    m = K.membership(db, user, k)
    if m is None or m.role != "student" or m.status != "active":
        raise HTTPException(403, "Only the class's students choose about the study.")
    if study_status(db, k) is None:
        raise HTTPException(404, "This class has no research study.")
    return k


@router.get("/classes/{class_id}/consent")
def my_consent(class_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    k = _student_class(db, user, class_id)
    c = db.query(StudyConsent).filter(StudyConsent.class_id == k.id, StudyConsent.student_id == user.id).one_or_none()
    return {**banner(db, k), "consented": bool(c.consented) if c else False, "chosen": c is not None,
            "updated_at": S.ts(c.updated_at) if c else None}


@router.put("/classes/{class_id}/consent")
def set_consent(class_id: str, body: ConsentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    k = _student_class(db, user, class_id)
    if body.consented and study_status(db, k) == "paused":
        raise HTTPException(409, "The study is paused until its ethics approval is renewed: no new consent now. You "
                                 "can still withdraw.")
    c = db.query(StudyConsent).filter(StudyConsent.class_id == k.id, StudyConsent.student_id == user.id).one_or_none()
    if c is None:
        c = StudyConsent(class_id=k.id, student_id=user.id, consented=False, pseudonym=_new_pseudonym(db, k))
        db.add(c)
    if c.id is None or bool(c.consented) != body.consented:
        c.consented, c.updated_at = body.consented, utcnow()
        audit(db, user.id, "study.consent", k.id, consented=body.consented, study=k.study_id, arm=k.study_arm)
    db.commit()
    return my_consent(class_id, user, db)


@router.get("/classes/{class_id}/study/documents/{doc_id}")
def class_document(class_id: str, doc_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The study's approval or information sheet, for the class's members while the study is on (or paused)."""
    k = K.class_for(db, user, class_id, "view")
    d = db.get(StudyDocument, doc_id)
    if study_status(db, k) is None or d is None or d.study_id != k.study_id or d.withdrawn_at is not None:
        raise HTTPException(404, "Document not found.")
    return _pdf(d)


def _pdf(d: StudyDocument) -> Response:
    from ..storage import get_storage
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in d.name)[:120] or "document.pdf"
    return Response(get_storage().get_bytes(d.key), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{safe}"'})


class RequestIn(BaseModel):
    message: str = Field("", max_length=2000)


@router.post("/classes/{class_id}/study-request")
def request_study(class_id: str, body: RequestIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The teacher asks for the research study in their class: the admins and the class's coordinators are told."""
    k = K.class_for(db, user, class_id, "view")
    if K.role_in(db, user, k) != "teacher":
        raise HTTPException(403, "Only the class's teacher can ask for the research study.")
    if k.study_on:
        raise HTTPException(409, "The research study is already on in this class.")
    k.study_requested_at, k.study_requested_by = utcnow(), user.id
    to = {u for (u,) in db.query(User.id).filter(User.role == "admin").all()} | coordinator_ids(db, k)
    for uid in to:
        db.add(Notification(user_id=uid, kind="class", link="/study",
                            title=f"Research study requested for “{k.title}”"[:255],
                            body=(body.message or f"{_name(user)} asks for the research study in this class.")[:2000]))
    audit(db, user.id, "study.requested", k.id, message=body.message[:500])
    db.commit()
    return {"requested_at": S.ts(k.study_requested_at)}


# == studies (coordinators and admins) ================================================================================
def _manager(user: User) -> User:
    from sqlalchemy.orm import object_session
    from .. import groups as G
    if not (user.is_admin or user.is_study_coordinator or G.admin_groups(object_session(user), user)):
        raise HTTPException(404, "Not found.")
    return user


def _as_group_admin(db: Session, user: User, st: Study) -> bool:
    """A group admin of the study's group who is not one of its coordinators (G4): sees it, adds and removes its
    coordinators and pauses it; does not change its wording or documents, nor export."""
    from .. import groups as G
    return G.is_group_admin_of(db, user, st.group_id) and not _coordinates_study(db, user, st)


def _coordinates_study(db: Session, user: User, st: Study) -> bool:
    if not user.is_study_coordinator:
        return False
    if st.created_by == user.id or db.query(StudyCoordinator.id).filter(
            StudyCoordinator.study_id == st.id, StudyCoordinator.user_id == user.id).first():
        return True
    mine = [c for (c,) in db.query(ClassCoordinator.class_id).filter(ClassCoordinator.user_id == user.id).all()]
    return bool(mine) and db.query(SchoolClass.id).filter(SchoolClass.id.in_(mine),
                                                         SchoolClass.study_id == st.id).first() is not None


def _editor(db: Session, user: User, st: Study) -> None:
    if not user.is_admin and _as_group_admin(db, user, st):
        raise HTTPException(403, "A group admin sees the study; its coordinators or a site admin change it.")


def _staffer(db: Session, user: User, study_id: str) -> Study:
    """The study, for a site admin or a group admin of its group (who add and remove its coordinators)."""
    from .. import groups as G
    if not (user.is_admin or G.admin_groups(db, user)):
        raise HTTPException(403, "Administrators only.")
    st = _study(db, user, study_id)
    if not (user.is_admin or G.is_group_admin_of(db, user, st.group_id)):
        raise HTTPException(403, "Site admins, and the admins of the study's group, choose its coordinators.")
    return st


def _visible(db: Session, user: User, st: Study) -> bool:
    """Admins see every study; a group admin their groups' studies; a coordinator the studies they made, coordinate,
    or have a class in."""
    if user.is_admin:
        return True
    from .. import groups as G
    if G.is_group_admin_of(db, user, st.group_id):
        return True
    if not user.is_study_coordinator:
        return False
    if st.created_by == user.id or db.query(StudyCoordinator.id).filter(
            StudyCoordinator.study_id == st.id, StudyCoordinator.user_id == user.id).first():
        return True
    mine = [c for (c,) in db.query(ClassCoordinator.class_id).filter(ClassCoordinator.user_id == user.id).all()]
    return bool(mine) and db.query(SchoolClass.id).filter(SchoolClass.id.in_(mine),
                                                         SchoolClass.study_id == st.id).first() is not None


def _study(db: Session, user: User, study_id: str) -> Study:
    _manager(user)
    st = db.get(Study, study_id)
    if st is None or not _visible(db, user, st):
        raise HTTPException(404, "Study not found.")
    return st


def _study_json(db: Session, st: Study) -> dict:
    """A study for its managers: state, the approval's particulars, coordinators, classes (arm, switch, their own
    coordinators), consents given / withdrawn, and every document (withdrawn ones marked)."""
    appr = last_approval(db, st)
    url = lambda d: f"/api/study/studies/{st.id}/documents/{d.id}"       # noqa: E731
    classes = db.query(SchoolClass).filter(SchoolClass.study_id == st.id).order_by(SchoolClass.created_at).all()
    ids = [k.id for k in classes]
    rows = db.query(StudyConsent.consented).filter(StudyConsent.class_id.in_(ids or ["-"])).all()

    def people(q):
        return [{"id": u.id, "name": _name(u)} for u in q.order_by(User.name, User.id).all()]
    docs = []
    for d in _docs(db, st.id, withdrawn=True):
        j = _doc_json(d, url(d))
        if d.withdrawn_at is not None:
            j.update(withdrawn_at=S.ts(d.withdrawn_at), withdrawn_reason=d.withdrawn_reason)
        docs.append(j)
    from ..models import Group
    grp = db.get(Group, st.group_id) if st.group_id else None
    return {"id": st.id, "title": st.title, "text": st.consent_text, "created_at": S.ts(st.created_at),
            "group_id": st.group_id, "group": grp.name if grp else None,
            "status": study_state(db, st), "paused_at": S.ts(st.paused_at),
            "legacy": st.created_by is None and st.title.endswith(LEGACY),
            "approval": _doc_json(appr, url(appr)) if appr else None, "documents": docs,
            "coordinators": people(db.query(User).join(StudyCoordinator, StudyCoordinator.user_id == User.id)
                                   .filter(StudyCoordinator.study_id == st.id)),
            "consents": {"given": sum(1 for (c,) in rows if c), "withdrawn": sum(1 for (c,) in rows if not c)},
            "classes": [{"id": k.id, "title": k.title, "term": k.term, "teacher": _name(db.get(User, k.owner_id)),
                         "arm": k.study_arm, "on": bool(k.study_on), "requested_at": S.ts(k.study_requested_at),
                         "coordinators": people(db.query(User).join(ClassCoordinator, ClassCoordinator.user_id == User.id)
                                                .filter(ClassCoordinator.class_id == k.id))} for k in classes]}


def _unique_title(db: Session, title: str, other_than: Optional[str] = None) -> None:
    """Two studies of one name are easy to mix up (a coordinator added to one, the classes in the other): refused."""
    t = title.strip().lower()
    for st in db.query(Study).all():
        if st.id != other_than and st.title.strip().lower() == t:
            raise HTTPException(409, f"A study called “{st.title}” exists already: open it, or choose another name.")


class StudyIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    text: str = Field("", max_length=20000)
    group_id: Optional[str] = None          # the study's group (G3; default: the maker's only one)


class StudyPatchIn(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    text: Optional[str] = Field(None, max_length=20000)


@router.get("/study/studies")
def studies(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Admins: every study (Admin -> Studies); group admins: their groups'; coordinators: theirs."""
    from .. import groups as G
    if not (user.is_admin or user.is_study_coordinator or G.admin_groups(db, user)):
        return []
    return [_study_json(db, st) for st in db.query(Study).order_by(Study.created_at.desc()).all()
            if _visible(db, user, st)]


@router.get("/study/studies/{study_id}")
def study_one(study_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _study_json(db, _study(db, user, study_id))


class PauseIn(BaseModel):
    paused: bool
    reason: str = Field("", max_length=500)


@router.post("/study/studies/{study_id}/pause")
def pause_study(study_id: str, body: PauseIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Pause the study in all its classes (no new consent, no export; withdrawing still works), or resume it."""
    st = _study(db, user, study_id)
    if body.paused != (st.paused_at is not None):
        st.paused_at, st.paused_by = (utcnow(), user.id) if body.paused else (None, None)
        audit(db, user.id, "study.paused" if body.paused else "study.resumed", st.id, reason=body.reason[:500])
        db.commit()
    return _study_json(db, st)


class WhoIn(BaseModel):
    who: str = Field(..., min_length=1, max_length=255)      # an e-mail address or the account's exact name


def _staff_of_study(db: Session, st: Study) -> dict:
    """{user id: class title} of the teachers and active TAs of the study's classes."""
    out = {}
    for k in db.query(SchoolClass).filter(SchoolClass.study_id == st.id).all():
        for uid in _grading_staff(db, k):
            out.setdefault(uid, k.title)
    return out


@router.post("/study/studies/{study_id}/coordinators", status_code=201)
def add_study_coordinator(study_id: str, body: WhoIn, admin: User = Depends(current_user), db: Session = Depends(get_db)):
    """An admin (a site admin, or a group admin of the study's group) adds a coordinator of the whole study (every
    class in it), giving the Study coordinator permission if the account has not got it. Never a teacher or TA of one
    of the study's classes (independent of grading)."""
    st = _staffer(db, admin, study_id)
    u = _find(db, body.who)
    staff = _staff_of_study(db, st)
    if u.id in staff:
        raise HTTPException(409, f"{_name(u)} teaches or is a TA in “{staff[u.id]}”, a class of this study: the "
                                 "coordinator must be independent of grading.")
    if not db.query(StudyCoordinator.id).filter(StudyCoordinator.study_id == st.id,
                                                StudyCoordinator.user_id == u.id).first():
        from .. import groups as G
        gid = st.group_id or G.target_group(db, u, None, "make them a coordinator")
        granted = G.set_role(db, admin, u, gid, "is_study_coordinator", True)
        db.add(StudyCoordinator(study_id=st.id, user_id=u.id, added_by=admin.id))
        db.add(Notification(user_id=u.id, kind="class", link=f"/study/s/{st.id}",
                            title=f"You coordinate the study “{st.title}”"[:255],
                            body="Its classes, consent choices and exports are under Study."))
        audit(db, admin.id, "study.coordinator_added", st.id, user=u.id, permission_granted=granted)
        db.commit()
    return _study_json(db, st)


def candidates(db: Session, q: str, exclude: set, limit: int = 10) -> list:
    """Active accounts whose name or e-mail address contains ``q`` (2 characters at least), for a picker: id, name,
    e-mail. ``exclude``: those who cannot be chosen (already in, or refused by a rule)."""
    from sqlalchemy import func, or_
    q = (q or "").strip().lower()
    if len(q) < 2:
        return []
    like = f"%{q}%"
    rows = db.query(User).filter(User.status == "active", or_(func.lower(User.email).like(like),
                                                                 func.lower(User.name).like(like))) \
        .order_by(User.name, User.email).limit(limit + len(exclude)).all()
    return [{"id": u.id, "name": _name(u), "email": u.email} for u in rows if u.id not in exclude][:limit]


@router.get("/study/studies/{study_id}/coordinator-candidates")
def coordinator_candidates(study_id: str, q: str = "", admin: User = Depends(current_user),
                           db: Session = Depends(get_db)):
    """Who an admin may add as a coordinator of the study: not one already, and not a teacher or TA of its classes."""
    st = _staffer(db, admin, study_id)
    have = {u for (u,) in db.query(StudyCoordinator.user_id).filter(StudyCoordinator.study_id == st.id).all()}
    return candidates(db, q, have | set(_staff_of_study(db, st)))


@router.delete("/study/studies/{study_id}/coordinators/{user_id}")
def remove_study_coordinator(study_id: str, user_id: int, admin: User = Depends(current_user),
                             db: Session = Depends(get_db)):
    """Not when a class of the study is on and would be left without any coordinator. The permission stays."""
    st = _staffer(db, admin, study_id)
    row = db.query(StudyCoordinator).filter(StudyCoordinator.study_id == st.id,
                                            StudyCoordinator.user_id == user_id).one_or_none()
    if row is None:
        raise HTTPException(404, "Not a coordinator of this study.")
    for k in db.query(SchoolClass).filter(SchoolClass.study_id == st.id, SchoolClass.study_on.is_(True)).all():
        if coordinator_ids(db, k) == {user_id}:
            raise HTTPException(409, f"The study is on in “{k.title}” and this is its only coordinator: add another "
                                     "or switch the study off there first.")
    db.delete(row)
    db.add(Notification(user_id=user_id, kind="class", link="/study",
                        title=f"You no longer coordinate the study “{st.title}”"[:255],
                        body="An administrator removed you from its coordinators."))
    audit(db, admin.id, "study.coordinator_removed", st.id, user=user_id)
    db.commit()
    return _study_json(db, st)


@router.post("/study/studies", status_code=201)
def create_study(body: StudyIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _manager(user)
    _unique_title(db, body.title)
    from .. import groups as G
    gid = G.choose(db, body.group_id, None if user.is_admin else G.coordinator_groups(db, user), "make a study")
    st = Study(title=body.title.strip(), consent_text=body.text.strip(), created_by=user.id, group_id=gid)
    db.add(st)
    db.flush()
    audit(db, user.id, "study.created", st.id, title=st.title, group_id=gid)
    db.commit()
    return _study_json(db, st)


@router.patch("/study/studies/{study_id}")
def edit_study(study_id: str, body: StudyPatchIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The title and the approved consent wording."""
    st = _study(db, user, study_id)
    _editor(db, user, st)
    if body.title is not None and body.title.strip() != st.title:
        _unique_title(db, body.title, st.id)
        st.title = body.title.strip()
        audit(db, user.id, "study.renamed", st.id, title=st.title)
    if body.text is not None and body.text.strip() != st.consent_text:
        st.consent_text = body.text.strip()
        audit(db, user.id, "study.wording", st.id, length=len(st.consent_text))
    db.commit()
    return _study_json(db, st)


class DocumentIn(BaseModel):
    kind: str
    name: str = Field(..., min_length=1, max_length=255)
    content_b64: str
    committee: str = Field("", max_length=255)
    approval_number: str = Field("", max_length=100)
    valid_from: Optional[datetime.date] = None
    valid_until: Optional[datetime.date] = None
    pi: str = Field("", max_length=200)
    institution: str = Field("", max_length=255)
    replaces: Optional[str] = None           # a document of this study that this one replaces (it is withdrawn)


@router.post("/study/studies/{study_id}/documents", status_code=201)
def add_document(study_id: str, body: DocumentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A PDF: the ethics approval (or a renewal: with committee, approval number, valid from / until, PI and
    institution), or the participant information sheet. Kept for good; a renewal resumes a paused study."""
    from ..storage import get_storage
    st = _study(db, user, study_id)
    _editor(db, user, st)
    if body.kind not in DOC_KINDS:
        raise HTTPException(422, "kind: approval, renewal or info_sheet")
    try:
        data = base64.b64decode(body.content_b64, validate=True)
    except ValueError:
        raise HTTPException(422, "content_b64: not base64") from None
    if not data.startswith(b"%PDF-"):
        raise HTTPException(422, "The document must be a PDF.")
    if len(data) > MAX_PDF:
        raise HTTPException(422, f"The document is larger than {MAX_PDF // (1024 * 1024)} MB.")
    if body.kind != "info_sheet":
        missing = [f for f in ("committee", "approval_number", "pi", "institution") if not getattr(body, f).strip()]
        missing += [f for f in ("valid_from", "valid_until") if getattr(body, f) is None]
        if missing:
            raise HTTPException(422, "The approval needs: " + ", ".join(missing))
        if body.valid_until < body.valid_from:
            raise HTTPException(422, "valid until is before valid from")
        if body.kind == "renewal" and not any(d.kind == "approval" for d in _docs(db, st.id)) and not body.replaces:
            raise HTTPException(409, "Upload the first approval before a renewal.")
    old = None
    if body.replaces:
        old = db.get(StudyDocument, body.replaces)
        if old is None or old.study_id != st.id or old.withdrawn_at is not None:
            raise HTTPException(404, "The document to replace is not a current document of this study.")
    d = StudyDocument(study_id=st.id, kind=body.kind, name=body.name.strip(), sha256=hashlib.sha256(data).hexdigest(),
                      size=len(data), uploaded_by=user.id, key="")
    if body.kind != "info_sheet":
        d.committee, d.approval_number = body.committee.strip(), body.approval_number.strip()
        d.pi, d.institution = body.pi.strip(), body.institution.strip()
        d.valid_from, d.valid_until = body.valid_from, body.valid_until
    db.add(d)
    db.flush()
    d.key = f"studies/{st.id}/{d.id}.pdf"
    get_storage().put_bytes(d.key, data, "application/pdf")
    if old is not None:
        _withdraw(db, user, old, f"replaced by {d.name}")
    audit(db, user.id, "study.document", st.id, kind=d.kind, document=d.id, name=d.name, sha256=d.sha256,
          approval_number=d.approval_number or None, valid_until=d.valid_until.isoformat() if d.valid_until else None)
    db.commit()
    return _study_json(db, st)


def _withdraw(db: Session, user: User, d: StudyDocument, reason: str) -> None:
    d.withdrawn_at, d.withdrawn_by, d.withdrawn_reason = utcnow(), user.id, reason[:500]
    audit(db, user.id, "study.document_withdrawn", d.study_id, document=d.id, kind=d.kind, name=d.name,
          reason=d.withdrawn_reason)


class WithdrawIn(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500)


@router.post("/study/studies/{study_id}/documents/{doc_id}/withdraw")
def withdraw_document(study_id: str, doc_id: str, body: WithdrawIn, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    """A wrongly uploaded document: kept for the record (managers see it, marked), gone for students; an approval
    withdrawn may pause the study's classes (no approval valid today)."""
    st = _study(db, user, study_id)
    _editor(db, user, st)
    d = db.get(StudyDocument, doc_id)
    if d is None or d.study_id != st.id:
        raise HTTPException(404, "Document not found.")
    if d.withdrawn_at is None:
        _withdraw(db, user, d, body.reason.strip())
        db.commit()
    return _study_json(db, st)


@router.get("/study/studies/{study_id}/documents/{doc_id}")
def study_document(study_id: str, doc_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    st = _study(db, user, study_id)
    d = db.get(StudyDocument, doc_id)
    if d is None or d.study_id != st.id:
        raise HTTPException(404, "Document not found.")
    return _pdf(d)


# == a class's study (its coordinator, or an admin) ===================================================================
def _coordinates(db: Session, user: User, k: SchoolClass) -> bool:
    """The Study coordinator permission and assigned to the class, or to its study."""
    return bool(user.is_study_coordinator and user.id in coordinator_ids(db, k))   # the role in a group (G3)


def _coordinated(db: Session, user: User, class_id: str) -> SchoolClass:
    """A class the user coordinates (Study coordinator permission and assigned to it); 404 otherwise."""
    k = db.get(SchoolClass, class_id)
    if k is None or not _coordinates(db, user, k):
        raise HTTPException(404, "Class not found.")
    return k


def _grading_staff(db: Session, k: SchoolClass) -> set:
    return {k.owner_id} | {u for (u,) in db.query(ClassMember.user_id).filter(
        ClassMember.class_id == k.id, ClassMember.role == "ta", ClassMember.status == "active").all()}


def why_not_on(db: Session, k: SchoolClass, st: Optional[Study], arm: str) -> List[str]:
    """What is missing before the study can be switched on in the class (empty: it can)."""
    out = []
    if st is None:
        return ["choose the study"]
    state = study_state(db, st)
    if state == "paused":
        out.append("the study is paused: resume it under Study")
    elif state != "valid":
        out.append("an ethics approval valid today (PDF with committee, number, validity, PI, institution)"
                   + (" - the last one has expired: add a renewal" if state == "expired" else ""))
    if not info_sheet(db, st):
        out.append("the participant information sheet (PDF)")
    if not (st.consent_text or "").strip():
        out.append("the approved consent wording")
    if not arm.strip():
        out.append("the class's arm label")
    coords = coordinator_ids(db, k)
    if not coords:
        out.append("a study coordinator (Study -> the study -> Coordinators, or Admin -> Classes)")
    elif coords & _grading_staff(db, k):
        out.append("a coordinator independent of grading (not the class's teacher or a TA)")
    return out


def _study_row(db: Session, k: SchoolClass) -> dict:
    rows = db.query(StudyConsent).filter(StudyConsent.class_id == k.id).all()
    students = db.query(ClassMember).filter(ClassMember.class_id == k.id, ClassMember.role == "student",
                                            ClassMember.status.in_(("active", "removed"))).count()
    st = class_study(db, k)
    return {"id": k.id, "title": k.title, "term": k.term, "status": k.status, "teacher": _name(db.get(User, k.owner_id)),
            "students": students, "consented": sum(1 for c in rows if c.consented),
            "chosen": len(rows), "released_at": S.ts(k.consent_released_at), "closed_at": S.ts(k.closed_at),
            "study_id": k.study_id, "study_title": st.title if st else None, "arm": k.study_arm,
            "on": bool(k.study_on), "study_status": study_status(db, k) or "off",
            "study_state": study_state(db, st) if st else None, "legacy": bool(st and st.created_by is None
                                                                                and st.title.endswith(LEGACY)),
            "requested_at": S.ts(k.study_requested_at), "missing": why_not_on(db, k, st, k.study_arm),
            "coordinators": [{"id": u.id, "name": _name(u)} for u in db.query(User).filter(
                User.id.in_(list(coordinator_ids(db, k)) or [-1])).order_by(User.name).all()]}


@router.get("/study/classes")
def study_classes(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The classes the user coordinates: assigned to the class, or to its study."""
    if not user.is_study_coordinator:
        return []
    ids = [c for (c,) in db.query(ClassCoordinator.class_id).filter(ClassCoordinator.user_id == user.id).all()]
    sids = [c for (c,) in db.query(StudyCoordinator.study_id).filter(StudyCoordinator.user_id == user.id).all()]
    return [_study_row(db, k) for k in db.query(SchoolClass).filter(
        SchoolClass.id.in_(ids or ["-"]) | SchoolClass.study_id.in_(sids or ["-"]))
        .order_by(SchoolClass.created_at.desc()).all()]


@router.get("/study/classes/{class_id}/settings")
def class_study_settings(class_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The class's study, arm, switch and what is missing - for an admin or the class's coordinator (no students)."""
    k = db.get(SchoolClass, class_id)
    if k is None or not (user.is_admin or _coordinates(db, user, k)):
        raise HTTPException(404, "Class not found.")
    return _study_row(db, k)


@router.get("/study/classes/{class_id}")
def study_class(class_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The coordinator's view: each student with their choice and pseudonym."""
    k = _coordinated(db, user, class_id)
    consents = {c.student_id: c for c in db.query(StudyConsent).filter(StudyConsent.class_id == k.id)}
    members = db.query(ClassMember).filter(ClassMember.class_id == k.id, ClassMember.role == "student",
                                           ClassMember.status.in_(("active", "removed"))) \
        .order_by(ClassMember.roll_number, ClassMember.id).all()
    out = _study_row(db, k)
    out["students_list"] = [{"user_id": m.user_id, "name": _name(db.get(User, m.user_id)),
                             "roll_number": m.roll_number or "", "status": m.status,
                             "consented": bool(consents[m.user_id].consented) if m.user_id in consents else False,
                             "chosen": m.user_id in consents,
                             "pseudonym": consents[m.user_id].pseudonym if m.user_id in consents else None,
                             "updated_at": S.ts(consents[m.user_id].updated_at) if m.user_id in consents else None}
                            for m in members]
    return out


class ClassStudyIn(BaseModel):
    study_id: Optional[str] = None
    arm: Optional[str] = Field(None, max_length=64)
    on: Optional[bool] = None


@router.patch("/study/classes/{class_id}")
def set_class_study(class_id: str, body: ClassStudyIn, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    """The class's study, arm and switch - by an admin or the class's coordinator. On only when why_not_on is empty;
    the study cannot change once students have chosen under it."""
    k = db.get(SchoolClass, class_id)
    if k is None or not (user.is_admin or _coordinates(db, user, k)):
        raise HTTPException(404, "Class not found.")
    chosen = db.query(StudyConsent.id).filter(StudyConsent.class_id == k.id).first() is not None
    changes: dict = {}
    if "study_id" in body.model_fields_set and body.study_id != k.study_id:
        if chosen:
            old = class_study(db, k)
            name = f"“{old.title}”" if old else "the class's earlier consent (before studies)"
            raise HTTPException(409, f"Students of this class already chose under the study {name}, so the class stays "
                                     "with it (their choices are records of that study). Either complete that study "
                                     "(approval, information sheet, wording, coordinator) and switch it on here, or "
                                     "leave it off and run the new study in a new class.")
        if body.study_id is not None and db.get(Study, body.study_id) is None:
            raise HTTPException(422, "No such study.")
        k.study_id, changes["study"] = body.study_id, body.study_id
        if body.study_id is None:
            k.study_on = False
    if body.arm is not None and body.arm.strip() != k.study_arm:
        k.study_arm = changes["arm"] = body.arm.strip()
    if body.on is not None and body.on != bool(k.study_on):
        if body.on:
            missing = why_not_on(db, k, class_study(db, k), k.study_arm)
            if missing:
                raise HTTPException(409, "The research study cannot be switched on yet. Missing: " + "; ".join(missing))
            db.add(Notification(user_id=k.owner_id, kind="class", link=f"/classes/{k.id}",
                                title=f"“{k.title}”: the research study is on"[:255],
                                body="Your students now see the study's information and its consent choice. You will "
                                     "not see who takes part until the coordinator releases it after final grades."))
        k.study_on = changes["on"] = body.on
    if changes:
        audit(db, user.id, "study.class", k.id, study=k.study_id, arm=k.study_arm, on=bool(k.study_on),
              changed=sorted(changes))
    db.commit()
    return _study_row(db, k)


@router.post("/study/classes/{class_id}/release")
def release(class_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """After final grades: the teacher and TAs may now see who consented. Cannot be taken back."""
    k = _coordinated(db, user, class_id)
    if k.consent_released_at is None:
        k.consent_released_at = utcnow()
        audit(db, user.id, "study.released", k.id)
        db.add(Notification(user_id=k.owner_id, kind="class", link=f"/classes/{k.id}?tab=people",
                            title=f"“{k.title}”: the study's consent choices are released"[:255],
                            body="The students' table shows who agreed to take part."))
        db.commit()
    return _study_row(db, k)


@router.get("/study/classes/{class_id}/key.csv")
def study_key(class_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The key: pseudonym -> student (name, e-mail, roll number), for the coordinator only."""
    k = _coordinated(db, user, class_id)
    rolls = dict(db.query(ClassMember.user_id, ClassMember.roll_number).filter(ClassMember.class_id == k.id).all())
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["pseudonym", "consented", "name", "email", "roll_number", "updated_at"])
    for c in db.query(StudyConsent).filter(StudyConsent.class_id == k.id).order_by(StudyConsent.pseudonym).all():
        u = db.get(User, c.student_id)
        w.writerow([c.pseudonym, "yes" if c.consented else "no", _name(u), u.email if u else "",
                    rolls.get(c.student_id, ""), S.ts(c.updated_at)])
    audit(db, user.id, "study.key_downloaded", k.id)
    db.commit()
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="study_key.csv"'})


def _pseudonymised(db: Session, k: SchoolClass, consenters: dict, tag: dict) -> list:
    """Every submission of the consenting students, without names: pseudonym, assignment, number, times, late, the
    answers (question text, answer, frozen outputs with provenance), the runs, and the freeze / unfreeze times; each
    record with ``tag`` (study, arm, class)."""
    out = []
    for a in db.query(Assignment).filter(Assignment.class_id == k.id).order_by(Assignment.created_at).all():
        subs = db.query(Submission).filter(Submission.assignment_id == a.id,
                                           Submission.student_id.in_(list(consenters) or [-1])) \
            .order_by(Submission.student_id, Submission.submitted_at, Submission.id).all()
        n: dict = {}
        for s in subs:
            n[s.student_id] = n.get(s.student_id, 0) + 1
            out.append({**tag, "pseudonym": consenters[s.student_id], "assignment": a.title, "assignment_id": a.id,
                        "due_at": S.ts(s.due_at), "submission": n[s.student_id], "submitted_at": S.ts(s.submitted_at),
                        "late": bool(s.late), "note": s.note, "answers": s.answers or [], "runs": s.runs or [],
                        "marks": _marks_for_export(db, a, s)})
        for sid, code in consenters.items():
            events = db.query(AuditLog).filter(AuditLog.actor_id == sid, AuditLog.target == a.id,
                                               AuditLog.action.in_(("answer.frozen", "answer.unfrozen"))) \
                .order_by(AuditLog.at).all()
            if events:
                out.append({**tag, "pseudonym": code, "assignment": a.title, "assignment_id": a.id, "freeze_events": [
                    {"at": S.ts(e.at), "action": e.action, "question": (e.detail or {}).get("question"),
                     "kind": (e.detail or {}).get("kind")} for e in events]})
    return out


def _marks_for_export(db: Session, a: Assignment, s: Submission) -> Optional[dict]:
    """The submission's marks for the study (consenting students only - the export holds no one else): per question
    number, maximum and marks, the total over the questions with a maximum, and whether they were released. Comments
    stay out (free text may name people). None when it has no marks."""
    from .answers import questions_of
    from .marks import summary
    qs = questions_of(db, a.id)
    sm = summary(db, s, qs)
    if not sm["marked"]:
        return None
    rows = sm["rows"]
    return {"released": a.marks_released_at is not None, "total": sm["total"], "max_total": sm["max_total"],
            "questions": [{"number": i + 1, "max": q.marks, "marks": rows[q.id].marks if q.id in rows else None}
                          for i, q in enumerate(qs)]}


def _exportable(db: Session, k: SchoolClass) -> Study:
    st = class_study(db, k)
    if st is None:
        raise HTTPException(409, "This class has no research study.")
    if study_state(db, st) != "valid":
        raise HTTPException(409, "The study is paused or has no ethics approval valid today: no export until it is "
                                 "resumed or a renewal is added.")
    return st


def _export_zip(db: Session, user: User, st: Study, classes: list, target: str, arm: Optional[str]):
    """data.json (submissions and freeze events, each with study, arm and class), the frozen figures and tables under
    files/<class>/<pseudonym>/, and README.txt."""
    from ..storage import get_storage
    fd, path = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    storage = get_storage()
    data, files, students = [], 0, 0
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for k in classes:
            consenters = {c.student_id: c.pseudonym for c in db.query(StudyConsent).filter(
                StudyConsent.class_id == k.id, StudyConsent.consented.is_(True))}
            students += len(consenters)
            tag = {"study": st.title, "study_id": st.id, "arm": k.study_arm, "class": k.id}
            data += _pseudonymised(db, k, consenters, tag)
            aids = [a for (a,) in db.query(Assignment.id).filter(Assignment.class_id == k.id).all()]
            for f in db.query(FrozenAttachment).filter(FrozenAttachment.assignment_id.in_(aids or ["-"]),
                                                       FrozenAttachment.student_id.in_(list(consenters) or [-1]),
                                                       FrozenAttachment.key.isnot(None)).all():
                with tempfile.TemporaryDirectory() as tmp:
                    local = os.path.join(tmp, "x")
                    try:
                        storage.download_to(f.key, local)
                    except Exception:  # noqa: BLE001 - a missing object is left out (noted in the audit entry)
                        continue
                    zf.write(local, f"files/{k.id}/{consenters[f.student_id]}/{f.id}_{f.name}")
                    files += 1
        appr = current_approval(db, st)
        zf.writestr("README.txt", f"PRAYOGA study export: study \"{st.title}\" ({st.id}), ethics approval "
                                  f"{appr.approval_number} ({appr.committee}, valid until {appr.valid_until}); "
                                  f"{len(classes)} class(es){f', arm {arm}' if arm else ''}; {students} consenting "
                                  f"student(s); made {S.ts(utcnow())}. Pseudonymised: no names, e-mail addresses or "
                                  "roll numbers. The keys are downloaded separately, per class.\n")
        zf.writestr("data.json", json.dumps(data, indent=1, default=str))
    audit(db, user.id, "study.exported", target, study=st.id, arm=arm, classes=[k.id for k in classes],
          students=students, records=len(data), files=files)
    db.commit()
    return FileResponse(path, media_type="application/zip", filename="study_export.zip",
                        background=BackgroundTask(os.remove, path))


@router.get("/study/classes/{class_id}/export.zip")
def study_export(class_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The class's consenting students' data, pseudonymised, with study and arm."""
    k = _coordinated(db, user, class_id)
    st = _exportable(db, k)
    return _export_zip(db, user, st, [k], k.id, None)


@router.get("/study/studies/{study_id}/export.zip")
def study_export_all(study_id: str, arm: Optional[str] = None, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    """The study's export (optionally one arm): an admin's covers all its classes, a coordinator's those they
    coordinate."""
    st = _study(db, user, study_id)
    if study_state(db, st) != "valid":
        raise HTTPException(409, "The study is paused or has no ethics approval valid today: no export until it is "
                                 "resumed or a renewal is added.")
    classes = [k for k in db.query(SchoolClass).filter(SchoolClass.study_id == st.id).order_by(SchoolClass.created_at)
               if (user.is_admin or _coordinates(db, user, k)) and (arm is None or k.study_arm == arm)]
    if not classes:
        raise HTTPException(404, "None of the study's classes you coordinate" + (f" in arm {arm}" if arm else "") + ".")
    return _export_zip(db, user, st, classes, st.id, arm)


# == the administrator ================================================================================================
class CoordinatorsIn(BaseModel):
    user_ids: List[int]


@router.get("/admin/study-coordinators")
def coordinators(admin: User = Depends(current_user), db: Session = Depends(get_db)):
    """Everyone with the Study coordinator permission (a group admin: in their groups)."""
    from .. import groups as G
    from ..models import GroupMember
    scope = G.manager_user(db, admin)
    ids = db.query(GroupMember.user_id).filter(GroupMember.status == "active", GroupMember.student_only.is_(False),
                                               GroupMember.is_study_coordinator.is_(True))
    if scope is not None:
        ids = ids.filter(GroupMember.group_id.in_(scope or ["-"]))
    return [{"id": u.id, "name": _name(u), "email": u.email}
            for u in db.query(User).filter(User.id.in_(ids)).order_by(User.name, User.email).all()]


@router.put("/admin/classes/{class_id}/coordinators")
def set_coordinators(class_id: str, body: CoordinatorsIn, admin: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    """The class's study coordinators (each must have the permission), by a site admin or a group admin of the
    class's group. Audited; added coordinators are told."""
    from .. import groups as G
    k = db.get(SchoolClass, class_id)
    if k is None or not (admin.is_admin or G.is_group_admin_of(db, admin, k.group_id)):
        if k is not None and not G.admin_groups(db, admin):
            raise HTTPException(403, "Administrators only.")
        raise HTTPException(404, "Class not found.")
    want = set(body.user_ids)
    users = {u.id: u for u in db.query(User).filter(User.id.in_(list(want) or [-1])).all()}
    from .. import groups as G
    bad = [i for i in want if i not in users or not G.is_coordinator(db, users[i], k.group_id)]
    if bad:
        raise HTTPException(422, "Only users with the Study coordinator permission in the class's group can be "
                                 "assigned.")
    staff = {k.owner_id} | {u for (u,) in db.query(ClassMember.user_id).filter(
        ClassMember.class_id == k.id, ClassMember.role == "ta", ClassMember.status == "active").all()}
    grading = sorted(want & staff)
    if grading:
        names = ", ".join(_name(users[i]) for i in grading)
        raise HTTPException(409, f"{names}: the teacher or a TA of this class cannot be its study coordinator - the "
                                 "coordinator must be independent of grading.")
    have = {c.user_id: c for c in db.query(ClassCoordinator).filter(ClassCoordinator.class_id == k.id)}
    study_level = coordinator_ids(db, k) - set(have)
    if not want and have and k.study_on and not study_level:
        raise HTTPException(409, "The research study is on in this class: switch it off before removing its last "
                                 "coordinator.")
    for uid in want - set(have):
        db.add(ClassCoordinator(class_id=k.id, user_id=uid, added_by=admin.id))
        db.add(Notification(user_id=uid, kind="class", link="/study",
                            title=f"You coordinate the study in “{k.title}”"[:255],
                            body="Its consent choices and exports are under Study."))
    for uid in set(have) - want:
        db.delete(have[uid])
    if want != set(have):
        audit(db, admin.id, "admin.class_coordinators", k.id, coordinators=sorted(want))
    db.commit()
    return class_coordinators(db, k)


def class_coordinators(db: Session, k: SchoolClass) -> list:
    return [{"id": u.id, "name": _name(u)} for u in db.query(User).join(
        ClassCoordinator, ClassCoordinator.user_id == User.id).filter(ClassCoordinator.class_id == k.id).all()]
