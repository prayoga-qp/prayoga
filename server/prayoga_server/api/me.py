# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The logged-in user: profile, plan, limits and usage, access requests, notifications; and the registry."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import entitlements
from ..auth import current_user
from ..db import get_db, utcnow
from ..models import AccessRequest, Notification, Project, ProjectMember, User, audit
from ..products import JOB_KINDS, PRODUCTS
from ..quotas import usage
from . import serialize as S

router = APIRouter(tags=["me"])


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    unread = db.query(Notification).filter(Notification.user_id == user.id, Notification.read_at.is_(None)).count()
    from ..classes import allowed_by_groups, block_reasons, opened
    why = block_reasons(db, user)                    # illustrative projects closed: the account and / or a class
    from .. import group_plans as GP
    from ..models import Group
    gid = GP.resolve(db, user)[1]
    g = db.get(Group, gid) if gid else None
    plan_group = None if g is None else {"id": g.id, "name": g.name, "own_values": bool(GP.group_values(g, user.plan)),
                                         "pool": {"caps": GP.pool_caps(g), "usage": GP.pool_usage(db, g.id)}
                                         if GP.pool_caps(g) else None}
    return {**S.user(user, with_limits=True), "usage": usage(db, user), "unread_notifications": unread,
            "plan_group": plan_group,
            "examples_hidden": bool(why), "examples_block": why,
            "examples_granted": sorted(opened(db, user)) if why else [],
            # an edu site: what the user's groups allow (open to them once no other reason closes them)
            "examples_group_allowed": sorted(allowed_by_groups(db, user)) if "site" in why else []}


@router.get("/registry")
def registry(user: User = Depends(current_user)):
    """Every limit (label, unit, kind, built-in plan values), the products and their job kinds - for the UI."""
    return {"limits": [s.as_dict() for s in entitlements.specs()],
            "products": [{"key": k, "name": v} for k, v in PRODUCTS.items()],
            "job_kinds": [{"key": k.key, "product": k.product, "label": k.label} for k in JOB_KINDS.values()]}


class AccessRequestIn(BaseModel):
    limit_key: str
    requested_value: Optional[str] = Field(None, max_length=80)
    message: str = Field("", max_length=2000)
    group_id: Optional[str] = None            # a Teacher request: the group to teach in (G3)


@router.post("/me/access-requests", status_code=201)
def request_access(body: AccessRequestIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..classes import TEACHER_REQUEST, file_teacher_request
    if body.limit_key == TEACHER_REQUEST:                # "Teacher": the permission to make classes (an admin decides)
        from ..site import classes_on
        if not classes_on():
            raise HTTPException(404, "This is a research site: it has no classes.")
        from .. import groups as G
        if body.group_id:
            G.group_or_404(db, body.group_id)
        if (body.group_id in G.teacher_groups(db, user)) if body.group_id else user.is_teacher:
            raise HTTPException(409, "You can make classes already.")
        if len((body.message or "").strip()) < 3:
            raise HTTPException(422, "Say in a few words what you want to teach.")
        r = file_teacher_request(db, user, body.message.strip(), body.group_id)
        if r is None:
            raise HTTPException(409, "You already have an open request for this.")
        db.commit()
        db.refresh(r)
        return S.access_request(r)
    if body.limit_key not in entitlements.REGISTRY:
        raise HTTPException(422, f"unknown limit '{body.limit_key}'")
    if body.requested_value not in (None, ""):
        try:
            entitlements.spec(body.limit_key).coerce(body.requested_value)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
    open_same = db.query(AccessRequest).filter(AccessRequest.user_id == user.id, AccessRequest.status == "open",
                                               AccessRequest.limit_key == body.limit_key).first()
    if open_same:
        raise HTTPException(409, "You already have an open request for this.")
    r = AccessRequest(user_id=user.id, limit_key=body.limit_key, requested_value=body.requested_value or None,
                      message=body.message)
    db.add(r)
    audit(db, user.id, "access.requested", body.limit_key, value=body.requested_value)
    db.commit()
    db.refresh(r)
    return S.access_request(r)


@router.get("/me/access-requests")
def my_access_requests(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(AccessRequest).filter(AccessRequest.user_id == user.id) \
        .order_by(AccessRequest.created_at.desc()).all()
    return [S.access_request(r) for r in rows]


@router.get("/me/notifications")
def my_notifications(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(Notification).filter(Notification.user_id == user.id) \
        .order_by(Notification.created_at.desc()).limit(100).all()
    return [_with_state(db, user, S.notification(n)) for n in rows]


def _with_state(db: Session, user: User, out: dict) -> dict:
    """An invitation's notice: whether it can still be accepted here ("pending"), is hidden by the class block or the
    account switch ("hidden", with why), or was answered or withdrawn ("done")."""
    if out["kind"] == "invitation" and out.get("ref"):
        from .. import classes as K
        m = db.query(ProjectMember).filter(ProjectMember.project_id == out["ref"], ProjectMember.user_id == user.id,
                                           ProjectMember.status == "invited").one_or_none()
        p = db.get(Project, out["ref"]) if m is not None else None
        if p is None:
            out["invitation"] = "done"
        elif K.hides_example(db, user, p.example_id):
            out["invitation"], out["hidden_reason"] = "hidden", K.block_text(db, user)
        else:
            out["invitation"] = "pending"
    return out


class MePatch(BaseModel):
    email_notices: Optional[bool] = None


@router.patch("/me")
def change_me(body: MePatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The user's own settings: class notices by e-mail on or off."""
    if body.email_notices is not None and body.email_notices != bool(user.email_notices):
        user.email_notices = body.email_notices
        audit(db, user.id, "me.email_notices", str(user.id), on=body.email_notices)
        db.commit()
    return {"email_notices": bool(user.email_notices)}


@router.post("/me/notifications/read")
def mark_read(user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.query(Notification).filter(Notification.user_id == user.id, Notification.read_at.is_(None)) \
        .update({Notification.read_at: utcnow()}, synchronize_session=False)
    db.commit()
    return {"ok": True}
