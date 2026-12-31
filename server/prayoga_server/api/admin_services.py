# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Admin: the structure databases of the DFT module - the site's Materials Project API key (checked with the Materials
Project, stored encrypted, never shown again: only its last characters) and what is set up (PRAYOGA_STRUCTURE_DATABASES,
PRAYOGA_OPTIMADE_PROVIDERS). Every change is written to the audit log."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import structure_db as SDB
from .. import vault
from ..auth import admin_user
from ..config import get_settings
from ..db import get_db
from ..models import Secret, User, audit

router = APIRouter(prefix="/admin/services", tags=["admin"])


def _state(db: Session) -> dict:
    s = get_settings()
    info = vault.info(db, vault.MP_KEY)
    if info.get("updated_by"):
        u = db.get(User, info["updated_by"])
        info["updated_by"] = u.email if u is not None else None
    return {
        "databases": [{"id": k, "name": v, "enabled": k in s.structure_databases} for k, v in SDB.DATABASES.items()],
        "cod_url": s.cod_url, "mp_api_url": s.mp_api_url,
        "optimade_providers": [{"name": k, "url": v} for k, v in SDB.optimade_providers().items()],
        "materials_project_key": info,
        "project_keys": db.query(Secret).filter(Secret.name == vault.MP_KEY, Secret.project_id.isnot(None)).count(),
        "cache_hours": s.db_cache_hours, "searches_per_minute": s.db_searches_per_minute,
    }


@router.get("")
def services(admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    return _state(db)


class KeyIn(BaseModel):
    key: str


def _error(exc: SDB.DbError) -> HTTPException:
    return HTTPException(exc.status, str(exc)[:1].upper() + str(exc)[1:] + ".")


@router.put("/materials_project")
def set_mp_key(body: KeyIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """The site's Materials Project API key: every DFT project can then search the Materials Project."""
    key = body.key.strip()
    if not key or len(key) > vault.MAX_LENGTH or any(c.isspace() for c in key):
        raise HTTPException(422, "Paste the API key from the Materials Project dashboard (one word, no spaces).")
    try:
        SDB.mp_test_key(key)
    except SDB.DbError as exc:
        raise _error(exc) from None
    vault.put(db, vault.MP_KEY, key, None, admin.id)
    audit(db, admin.id, "admin.mp_key_set", "materials_project", hint=vault.hint_of(key))
    db.commit()
    return _state(db)


@router.post("/materials_project/test")
def test_mp_key(admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Check the stored key with the Materials Project now."""
    key = vault.get(db, vault.MP_KEY)
    if key is None:
        raise HTTPException(404, "No readable Materials Project key is stored.")
    try:
        SDB.mp_test_key(key)
    except SDB.DbError as exc:
        raise _error(exc) from None
    return {"ok": True}


@router.delete("/materials_project")
def remove_mp_key(admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    if vault.remove(db, vault.MP_KEY):
        audit(db, admin.id, "admin.mp_key_removed", "materials_project")
    db.commit()
    return _state(db)
