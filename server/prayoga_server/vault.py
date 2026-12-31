# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Secrets the server keeps on someone's behalf (models.Secret), encrypted with a key derived from PRAYOGA_SECRET_KEY
(Fernet: AES-128-CBC with an HMAC). The plain value is only ever used by the server - API responses carry ``info``
(whether one is stored, its last characters, when and by whom). If the secret key of the site changes, stored values
can no longer be read: ``get`` then returns None and ``info`` says so, and the key is entered again.

Names in use: ``MP_KEY`` (a Materials Project API key; project_id None = the site's, set by an admin).
"""
from __future__ import annotations

import base64
import hashlib
from typing import Optional

from sqlalchemy.orm import Session

from .config import get_settings
from .models import Secret

MP_KEY = "materials_project_api_key"
MAX_LENGTH = 400


def _fernet():
    from cryptography.fernet import Fernet
    # "prayog-vault:" stays as it is after the PRAYOGA rename: it is part of the key derivation, and a new value would
    # make every stored secret unreadable
    digest = hashlib.sha256(b"prayog-vault:" + get_settings().secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _row(db: Session, name: str, project_id: Optional[str]) -> Optional[Secret]:
    q = db.query(Secret).filter(Secret.name == name)
    q = q.filter(Secret.project_id.is_(None)) if project_id is None else q.filter(Secret.project_id == project_id)
    return q.order_by(Secret.id.desc()).first()


def hint_of(value: str) -> str:
    return "…" + value[-4:] if len(value) > 8 else "…"


def put(db: Session, name: str, value: str, project_id: Optional[str] = None, actor_id: Optional[int] = None) -> Secret:
    """Store (or replace) a secret; the caller commits."""
    value = value.strip()
    if not value or len(value) > MAX_LENGTH:
        raise ValueError(f"a key of 1 to {MAX_LENGTH} characters")
    token = _fernet().encrypt(value.encode()).decode()
    row = _row(db, name, project_id)
    if row is None:
        row = Secret(name=name, project_id=project_id)
        db.add(row)
    row.value, row.hint, row.updated_by = token, hint_of(value), actor_id
    return row


def get(db: Session, name: str, project_id: Optional[str] = None) -> Optional[str]:
    """The plain value, or None (none stored, or stored under another secret key of the site)."""
    row = _row(db, name, project_id)
    if row is None:
        return None
    from cryptography.fernet import InvalidToken
    try:
        return _fernet().decrypt(row.value.encode()).decode()
    except (InvalidToken, ValueError):
        return None


def remove(db: Session, name: str, project_id: Optional[str] = None) -> bool:
    q = db.query(Secret).filter(Secret.name == name)
    q = q.filter(Secret.project_id.is_(None)) if project_id is None else q.filter(Secret.project_id == project_id)
    n = q.delete(synchronize_session=False)
    return bool(n)


def info(db: Session, name: str, project_id: Optional[str] = None) -> dict:
    """What a page may show about a stored secret (never the value)."""
    row = _row(db, name, project_id)
    if row is None:
        return {"stored": False}
    return {"stored": True, "hint": row.hint, "readable": get(db, name, project_id) is not None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None, "updated_by": row.updated_by}
