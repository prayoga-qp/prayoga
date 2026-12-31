# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Admin: who may open each illustrative project ("Materials - Illustrative Projects"), and whether its projects run
with the Advanced plan's resources. Stored in example_access (no row = all users, no Advanced resources); every
change is written to the audit log. See prayoga_server/examples.py."""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import examples as EX
from ..auth import admin_user
from ..db import get_db
from ..models import ExampleAccess, Project, User, audit

router = APIRouter(prefix="/admin/examples", tags=["admin"])


def _row(db: Session, ex: dict, copies: dict) -> dict:
    acc = EX.access(db, ex["id"])
    users = db.query(User).filter(User.id.in_(acc["user_ids"])).all() if acc["user_ids"] else []
    by_id = {u.id: u for u in users}
    return {"id": ex["id"], "order": ex.get("order"), "name": ex["name"], "material": ex["material"],
            "all_users": acc["all_users"], "advanced": acc["advanced"],
            "users": [{"id": u.id, "email": u.email, "name": u.name, "status": u.status}
                      for u in (by_id[i] for i in acc["user_ids"] if i in by_id)],
            "projects": copies.get(ex["id"], 0), "product": ex.get("product", "skfitter")}


def _copies(db: Session) -> dict:
    """How many users have opened each example (their own project of it)."""
    out: dict = {}
    for p in db.query(Project).filter(Project.product.in_(("skfitter", "dft", "negf", "properties", "wannier"))).all():
        ex = EX.project_example(p)
        if ex:
            out[ex] = out.get(ex, 0) + 1
    return out


@router.get("")
def list_example_access(admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    copies = _copies(db)
    return [_row(db, ex, copies) for ex in EX.all_examples()]


class AccessIn(BaseModel):
    all_users: bool = True
    user_ids: List[int] = Field(default_factory=list, max_length=5000)
    advanced: bool = False


@router.put("/{example_id}")
def set_example_access(example_id: str, body: AccessIn, admin: User = Depends(admin_user),
                       db: Session = Depends(get_db)):
    ex = EX.get_example(example_id)
    if ex is None:
        raise HTTPException(404, "Illustrative project not found.")
    ids = list(dict.fromkeys(int(i) for i in body.user_ids))          # unique, in the order given
    found = {u.id for u in db.query(User.id).filter(User.id.in_(ids)).all()} if ids else set()
    missing = [i for i in ids if i not in found]
    if missing:
        raise HTTPException(422, f"unknown user id(s): {', '.join(map(str, missing))}")
    row = db.get(ExampleAccess, example_id)
    before = EX.access(db, example_id)
    if row is None:
        row = ExampleAccess(example_id=example_id)
        db.add(row)
    row.all_users, row.user_ids, row.advanced, row.updated_by = body.all_users, ids, body.advanced, admin.id
    audit(db, admin.id, "example.access", example_id, before=before,
          after={"all_users": body.all_users, "user_ids": ids, "advanced": body.advanced})
    db.commit()
    return _row(db, ex, _copies(db))
