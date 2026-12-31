# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Admin: the SKFitter starting-value parameter sets - review (values, a pair's integrals at a distance), import
source files (DFTB .skf, NIST table, Harrison r_d / term values, NRL parameter files), edit on-site energies and
the description, switch a set on / off, add a set, restore an earlier version or the shipped one. Every change
is written to the audit log."""
from __future__ import annotations

import base64
import binascii
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import skfitter.params as SP

from .. import paramsets as PS
from ..auth import admin_user
from ..db import get_db
from ..models import User, audit

router = APIRouter(prefix="/admin/paramsets", tags=["admin"])
IMPORT_MAX = 60 * 1024 * 1024          # all files of one import together (decoded)
META_FIELDS = ("name", "description", "source", "url", "licence", "citation", "version", "notes")


def _set(set_id: str) -> dict:
    d = PS.get(set_id)
    if d is None:
        raise HTTPException(404, "Parameter set not found.")
    return d


def _detail(d: dict) -> dict:
    """A set for the admin page: the summary, the on-site table, the pairs / r_d / NRL elements (no big tables)."""
    out = {**SP.summary(d), "origin": d.get("origin"), "modified": d.get("modified", False),
           "import_notes": d.get("import_notes") or [], "onsite": d.get("onsite") or {},
           "history": PS.history(d["id"])}
    kind = d["kind"]
    if kind == "dftb":
        out["pairs"] = sorted(d.get("pairs") or {})
        out["grid"] = d.get("grid")
    elif kind == "harrison":
        out["harrison"] = d.get("harrison") or {}
    elif kind == "nrl":
        out["nrl"] = {el: {"title": e.get("title"), "style": e.get("style"), "rcut_bohr": e.get("rcut"),
                           "families": sorted(e.get("onsite") or {}), "integrals": sorted(e.get("H") or {})}
                      for el, e in (d.get("nrl") or {}).items()}
    if kind in ("nist", "harrison"):
        out["configurations"] = {el: a.get("conf") for el, a in (d.get("atoms") or {}).items()}
    return out


def _fail(exc: Exception):
    raise HTTPException(422, str(exc)) from None


@router.get("")
def list_sets(admin: User = Depends(admin_user)):
    return [{**SP.summary(d), "origin": d.get("origin"), "modified": d.get("modified", False)} for d in PS.all_sets()]


@router.get("/{set_id}")
def get_set(set_id: str, admin: User = Depends(admin_user)):
    return _detail(_set(set_id))


@router.get("/{set_id}/preview")
def preview(set_id: str, a: str, b: str, r: float, admin: User = Depends(admin_user)):
    """On-site energies of a and b and every integral between them at distance r (Angstrom)."""
    if not 0.5 <= r <= 10.0:
        raise HTTPException(422, "The distance must be between 0.5 and 10 Å.")
    if a not in SP.Z_OF or b not in SP.Z_OF:
        raise HTTPException(422, "Unknown element.")
    return SP.preview(_set(set_id), a, b, r)


class NewSet(BaseModel):
    id: str = Field(..., max_length=41)
    kind: str
    name: str = Field(..., min_length=1, max_length=120)
    copy_of: Optional[str] = None              # start from another set of the same kind


@router.post("")
def create_set(body: NewSet, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    if not PS.ID_RE.match(body.id):
        raise HTTPException(422, "The id must be 2-41 lower-case letters, digits or '-'.")
    if PS.get(body.id) is not None:
        raise HTTPException(409, f"A set '{body.id}' exists already.")
    try:
        if body.copy_of:
            src = _set(body.copy_of)
            if src["kind"] != body.kind:
                raise HTTPException(422, "The copied set must be of the same kind.")
            data = {k: v for k, v in src.items() if k not in ("origin", "modified", "updated", "updated_by")}
            data.update({"id": body.id, "name": body.name, "import_notes": [f"copy of {body.copy_of}"]})
        else:
            data = SP.empty_set(body.kind, {"id": body.id, "name": body.name})
        d = PS.save(data, admin.email)
    except SP.ParamSetError as exc:
        _fail(exc)
    audit(db, admin.id, "admin.paramset_created", body.id, kind=body.kind, copy_of=body.copy_of)
    db.commit()
    return _detail(d)


class MetaPatch(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    description: Optional[str] = Field(None, max_length=2000)
    source: Optional[str] = Field(None, max_length=500)
    url: Optional[str] = Field(None, max_length=500)
    licence: Optional[str] = Field(None, max_length=500)
    citation: Optional[str] = Field(None, max_length=3000)
    version: Optional[str] = Field(None, max_length=200)
    notes: Optional[str] = Field(None, max_length=3000)
    enabled: Optional[bool] = None
    onsite: Optional[Dict[str, Dict[str, Optional[float]]]] = None     # {El: {s: eV | null}}
    rd: Optional[Dict[str, Optional[float]]] = None                     # Harrison: {El: r_d (Angstrom) | null}


@router.patch("/{set_id}")
def update_set(set_id: str, body: MetaPatch, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    d = _set(set_id)
    data = {k: v for k, v in d.items() if k not in ("origin", "modified")}
    changes = {}
    for f in META_FIELDS:
        v = getattr(body, f)
        if v is not None and v != data.get(f):
            data[f] = v
            changes[f] = v if len(str(v)) < 200 else f"{str(v)[:200]}…"
    if body.enabled is not None and body.enabled != data.get("enabled", True):
        data["enabled"] = body.enabled
        changes["enabled"] = body.enabled
    try:
        if body.onsite:
            data = SP.edit_onsite(data, body.onsite)
            changes["onsite"] = body.onsite
        if body.rd:
            if data["kind"] != "harrison":
                raise SP.ParamSetError("r_d values belong to the Harrison set")
            h = dict(data.get("harrison") or {})
            rd = dict(h.get("rd") or {})
            for el, v in body.rd.items():
                if el not in SP.Z_OF:
                    raise SP.ParamSetError(f"'{el}' is not an element symbol")
                if v is None:
                    rd.pop(el, None)
                elif not 0.05 < float(v) < 5.0:
                    raise SP.ParamSetError(f"r_d = {v} Å for {el} is implausible")
                else:
                    rd[el] = float(v)
            data["harrison"] = {**h, "rd": rd}
            changes["rd"] = body.rd
    except SP.ParamSetError as exc:
        _fail(exc)
    if not changes:
        return _detail(d)
    data["import_notes"] = ["edited: " + ", ".join(sorted(changes))]
    new = PS.save(data, admin.email)
    audit(db, admin.id, "admin.paramset_updated", set_id, **changes)
    db.commit()
    return _detail(new)


class UploadFile_(BaseModel):
    name: str = Field(..., max_length=255)
    data: str                                   # base64


class ImportIn(BaseModel):
    files: List[UploadFile_]
    replace: bool = False                       # start from an empty set of this kind (else add / update)


@router.post("/{set_id}/import")
def import_files(set_id: str, body: ImportIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Read uploaded source files into a set (checked and converted; the previous version stays restorable)."""
    d = _set(set_id)
    files, total = {}, 0
    for f in body.files:
        try:
            blob = base64.b64decode(f.data, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(422, f"{f.name}: not base64 data") from None
        total += len(blob)
        if total > IMPORT_MAX:
            raise HTTPException(413, f"The files are too large together (more than {IMPORT_MAX // 2**20} MB).")
        files[f.name] = blob
    data = {k: v for k, v in d.items() if k not in ("origin", "modified")}
    try:
        new = SP.import_files(data, files, replace=body.replace)
    except SP.ParamSetError as exc:
        _fail(exc)
    saved = PS.save(new, admin.email)
    audit(db, admin.id, "admin.paramset_imported", set_id, files=sorted(files), replace=body.replace,
          notes=new.get("import_notes"))
    db.commit()
    return _detail(saved)


@router.post("/{set_id}/revert")
def revert(set_id: str, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Back to the shipped version (a set the admin added is removed); the dropped version stays in the history."""
    _set(set_id)
    d = PS.revert(set_id)
    audit(db, admin.id, "admin.paramset_reverted", set_id)
    db.commit()
    return _detail(d) if d is not None else {"id": set_id, "removed": True}


class RestoreIn(BaseModel):
    version: str


@router.post("/{set_id}/restore")
def restore(set_id: str, body: RestoreIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    try:
        d = PS.restore(set_id, body.version, admin.email)
    except SP.ParamSetError as exc:
        _fail(exc)
    audit(db, admin.id, "admin.paramset_restored", set_id, version=body.version)
    db.commit()
    return _detail(d)
