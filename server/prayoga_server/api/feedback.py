# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Feedback from the pages ("Send feedback"; the DFT module's pilot first): any signed-in user sends a kind, an optional
rating and a message, with where it came from; admins list it, mark it read or done and add a note."""
from __future__ import annotations

import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import admin_user, current_user
from ..db import get_db, utcnow
from ..models import FEEDBACK_KINDS, FEEDBACK_STATUSES, Feedback, User, audit

router = APIRouter(tags=["feedback"])
PER_DAY = 20                                       # messages a user may send a day
MESSAGE_MAX = 4000
CONTEXT_KEYS = ("page", "project_id", "job_id", "module", "browser")


class FeedbackIn(BaseModel):
    product: str = Field("", max_length=40)
    kind: str = "other"
    rating: Optional[int] = None
    message: str = Field(..., min_length=1, max_length=MESSAGE_MAX)
    context: dict = {}


def _out(f: Feedback, admin: bool = False) -> dict:
    d = {"id": f.id, "product": f.product, "kind": f.kind, "rating": f.rating, "message": f.message,
         "context": f.context or {}, "status": f.status, "created_at": f.created_at.isoformat() if f.created_at else None}
    if admin:
        d.update({"note": f.note, "user": {"id": f.user.id, "email": f.user.email, "name": f.user.name} if f.user else None,
                  "updated_at": f.updated_at.isoformat() if f.updated_at else None})
    return d


@router.post("/feedback", status_code=201)
def send(body: FeedbackIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.kind not in FEEDBACK_KINDS:
        raise HTTPException(422, f"kind is one of {', '.join(FEEDBACK_KINDS)}")
    if body.rating is not None and not 1 <= body.rating <= 5:
        raise HTTPException(422, "rating is 1 to 5")
    if not body.message.strip():
        raise HTTPException(422, "Write a message.")
    since = utcnow() - datetime.timedelta(days=1)
    if db.query(Feedback).filter(Feedback.user_id == user.id, Feedback.created_at >= since).count() >= PER_DAY:
        raise HTTPException(429, f"You have sent {PER_DAY} messages today: please try again tomorrow, or write to the "
                                 "support address.")
    ctx = {k: str(v)[:300] for k, v in (body.context or {}).items() if k in CONTEXT_KEYS and v is not None}
    f = Feedback(user_id=user.id, product=body.product.strip()[:40], kind=body.kind, rating=body.rating,
                 message=body.message.strip(), context=ctx)
    db.add(f)
    db.flush()
    audit(db, user.id, "feedback.sent", str(f.id), product=f.product, kind=f.kind)
    db.commit()
    return _out(f)


@router.get("/feedback/mine")
def mine(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(Feedback).filter(Feedback.user_id == user.id).order_by(Feedback.created_at.desc()).limit(50).all()
    return [_out(f) for f in rows]


@router.get("/admin/feedback")
def list_feedback(status: Optional[str] = None, product: Optional[str] = None, limit: int = 200,
                  admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    q = db.query(Feedback)
    if status:
        q = q.filter(Feedback.status == status)
    if product:
        q = q.filter(Feedback.product == product)
    rows = q.order_by(Feedback.created_at.desc()).limit(max(1, min(limit, 1000))).all()
    counts = {s: db.query(Feedback).filter(Feedback.status == s).count() for s in FEEDBACK_STATUSES}
    return {"items": [_out(f, admin=True) for f in rows], "counts": counts}


class FeedbackPatch(BaseModel):
    status: Optional[str] = None
    note: Optional[str] = Field(None, max_length=MESSAGE_MAX)


@router.patch("/admin/feedback/{feedback_id}")
def mark(feedback_id: int, body: FeedbackPatch, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    f = db.get(Feedback, feedback_id)
    if f is None:
        raise HTTPException(404, "Feedback not found.")
    if body.status is not None:
        if body.status not in FEEDBACK_STATUSES:
            raise HTTPException(422, f"status is one of {', '.join(FEEDBACK_STATUSES)}")
        f.status = body.status
    if body.note is not None:
        f.note = body.note
    f.updated_at = utcnow()
    audit(db, admin.id, "feedback.marked", str(f.id), status=f.status)
    db.commit()
    return _out(f, admin=True)
