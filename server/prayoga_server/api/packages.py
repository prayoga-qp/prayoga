# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Course packages in libraries (groups G9b; packages.py, docs/guide/PACKAGES.md).

- GET /packages: the packages of the libraries the user reads (their own; the site's; their groups'), and the
  libraries they may add to.
- POST /packages?library=user|group|site[&group_id=]: add a package (a file upload); a library holds one of each key
  and version.
- GET /packages/{id}, GET /packages/{id}/file, DELETE /packages/{id}.
- POST /classes/{id}/packages/{package_id}/use {"items": [...]}: "Use in my class" - draft assignments.
- POST /classes/{id}/packages/import: "Import and use in class" - into one's own library, then into the class.

The lists never carry the questions' text or marking guides (the file does: it is for the staff who may read the
library). Students read no library."""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import classes as K
from .. import packages as PK
from ..auth import current_user
from ..db import get_db
from ..models import CoursePackage, Group, User, audit
from . import serialize as S
from .members import _name

router = APIRouter(tags=["packages"])


def _limit_bytes() -> int:
    return int((PK.max_mb() * PK.MAX_ASSIGNMENTS + 16) * PK.MB)


def _read_upload(file: UploadFile) -> bytes:
    data = file.file.read(_limit_bytes() + 1)
    if len(data) > _limit_bytes():
        raise HTTPException(413, "This file is larger than a package may be.")
    if not data:
        raise HTTPException(422, "The file is empty.")
    return data


def package_view(db: Session, user: User, cp: CoursePackage) -> dict:
    g = db.get(Group, cp.group_id) if cp.group_id else None
    return {"id": cp.id, "library": cp.library, "group_id": cp.group_id, "group": g.name if g else None,
            "mine": cp.owner_id == user.id, "key": cp.key, "version": cp.version, "title": cp.title,
            "author": cp.author, "licence": cp.licence, "description": cp.description, "size": cp.size,
            "sha256": cp.sha256, "uploaded_by": _name(db.get(User, cp.uploaded_by)) if cp.uploaded_by else None,
            "uploaded_at": S.ts(cp.uploaded_at), "assignments": (cp.manifest or {}).get("assignments", []),
            "can_delete": PK.can_add(db, user, cp.library, cp.group_id)}


def libraries(db: Session, user: User) -> list:
    """The libraries the user reads, each with whether they may add to it."""
    out = [{"library": "user", "group_id": None, "name": "My library", "can_add": PK.can_add(db, user, "user")}]
    scopes = PK.readable_scopes(db, user)
    if "site" in scopes:
        out.append({"library": "site", "group_id": None, "name": "Site library", "can_add": PK.can_add(db, user, "site")})
    for sc in scopes:
        if sc.startswith("group:"):
            g = db.get(Group, sc[6:])
            if g is not None:
                out.append({"library": "group", "group_id": g.id, "name": f"{g.name} library",
                            "can_add": PK.can_add(db, user, "group", g.id)})
    return out


@router.get("/packages")
def list_packages(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(CoursePackage).filter(CoursePackage.scope.in_(PK.readable_scopes(db, user))) \
        .order_by(CoursePackage.key, CoursePackage.version.desc(), CoursePackage.uploaded_at.desc()).all()
    return {"libraries": libraries(db, user), "packages": [package_view(db, user, cp) for cp in rows]}


@router.post("/packages", status_code=201)
def add_package(library: str = "user", group_id: Optional[str] = None, file: UploadFile = File(...),
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    if library not in PK.LIBRARIES:
        raise HTTPException(422, f"library: one of {', '.join(PK.LIBRARIES)}")
    if library == "group" and (not group_id or db.get(Group, group_id) is None):
        raise HTTPException(404, "No such group.")
    if not PK.can_add(db, user, library, group_id):
        raise HTTPException(403, {"site": "Only a site admin adds to the site library.",
                                  "group": "Only the group's admins add to its library.",
                                  "user": "Teachers keep a library of their own."}[library])
    data = _read_upload(file)
    try:
        cp = PK.add_to_library(db, user, data, library, group_id)
    except FileExistsError as exc:
        raise HTTPException(409, str(exc)) from None
    db.commit()
    return package_view(db, user, cp)


def _package(db: Session, user: User, package_id: str, write: bool = False) -> CoursePackage:
    cp = PK.package_for(db, user, package_id, write=write)
    if cp is None:
        if write and PK.package_for(db, user, package_id) is not None:
            raise HTTPException(403, "You may use this package, not delete it.")
        raise HTTPException(404, "Package not found.")
    return cp


@router.get("/packages/{package_id}")
def get_package(package_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return package_view(db, user, _package(db, user, package_id))


@router.get("/packages/{package_id}/file")
def package_file(package_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    cp = _package(db, user, package_id)
    audit(db, user.id, "package.downloaded", cp.id, group_id=cp.group_id, key=cp.key, version=cp.version)
    db.commit()
    return Response(PK.package_bytes(cp), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{cp.key}-v{cp.version}{PK.SUFFIX}"'})


@router.delete("/packages/{package_id}")
def delete_package(package_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Out of the library. Assignments made from it keep everything (they are copies)."""
    from ..copying import delete_objects
    cp = _package(db, user, package_id, write=True)
    key = cp.file_key
    audit(db, user.id, "package.deleted", cp.id, group_id=cp.group_id, scope=cp.scope, key=cp.key, version=cp.version)
    db.delete(cp)
    db.commit()
    delete_objects([key])
    return {"ok": True}


class UseIn(BaseModel):
    items: List[str] = Field(default_factory=list, max_length=PK.MAX_ASSIGNMENTS)   # empty: every assignment


def _made(db: Session, user: User, made: list) -> list:
    from .classes import assignment_view
    return [assignment_view(db, user, a, "teacher") for a in made]


@router.post("/classes/{class_id}/packages/{package_id}/use", status_code=201)
def use_package(class_id: str, package_id: str, body: UseIn, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    """"Use in my class": the package's assignments (or some) as drafts, the teacher owning the starting projects."""
    k = K.class_for(db, user, class_id, "manage_assignments")
    cp = _package(db, user, package_id)
    made = PK.use_in_class(db, user, k, cp, items=body.items or None)
    db.commit()
    return _made(db, user, made)


@router.post("/classes/{class_id}/packages/import", status_code=201)
def import_and_use(class_id: str, file: UploadFile = File(...), user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    """"Import and use in class": the file into the teacher's own library (the same file there already is used
    again), then every assignment into the class as drafts."""
    import hashlib
    k = K.class_for(db, user, class_id, "manage_assignments")
    data = _read_upload(file)
    pkg = PK.read(data)
    scope = PK.scope_of("user", user_id=user.id)
    cp = db.query(CoursePackage).filter(CoursePackage.scope == scope, CoursePackage.key == pkg.manifest["key"],
                                        CoursePackage.version == pkg.manifest["version"]).one_or_none()
    if cp is not None and cp.sha256 != hashlib.sha256(data).hexdigest():
        raise HTTPException(409, f"Your library has a different {cp.key} v{cp.version}: give the new one a higher "
                                 "version, or use the one in your library.")
    if cp is None:
        cp = PK.add_to_library(db, user, data, "user")
    made = PK.use_in_class(db, user, k, cp)
    db.commit()
    return _made(db, user, made)


class ExportIn(BaseModel):
    assignment_ids: List[str] = Field(default_factory=list, max_length=PK.MAX_ASSIGNMENTS)   # empty: all, oldest first
    key: str = Field(..., min_length=1, max_length=64)
    version: int = Field(1, ge=1)
    title: str = Field(..., min_length=1, max_length=200)
    author: str = Field("", max_length=200)                   # empty: the teacher's name
    licence: str = Field("All rights reserved", min_length=1, max_length=200)
    description: str = Field("", max_length=20000)
    download: bool = False                                    # the file in the answer (else JSON)
    libraries: List[str] = Field(default_factory=list, max_length=20)   # "user", "site", "group:<id>": added there


@router.post("/classes/{class_id}/packages/export")
def export_class_package(class_id: str, body: ExportIn, user: User = Depends(current_user),
                         db: Session = Depends(get_db)):
    """"Export as course package…" (the teacher): the class's assignments (all, or those chosen, in that order) as a
    package - the same as the command line's export - added to the libraries named (where the teacher may add) and /
    or answered as the file."""
    k = K.class_for(db, user, class_id, "manage_assignments")
    if not PK.KEY.match(body.key):
        raise HTTPException(422, "key: a-z, 0-9 and '-', at most 64")
    targets = []
    for lib in dict.fromkeys(body.libraries):
        library, group_id = ("group", lib[6:]) if lib.startswith("group:") else (lib, None)
        if library not in PK.LIBRARIES or not PK.can_add(db, user, library, group_id):
            raise HTTPException(403, f"You may not add to the library {lib}.")
        targets.append((library, group_id))
    if not targets and not body.download:
        raise HTTPException(422, "Download it, or add it to a library (or both).")
    data, report = PK.export_class(db, k, key=body.key, version=body.version, title=body.title.strip(),
                                   author=body.author.strip() or _name(user), licence=body.licence.strip(),
                                   description=body.description, assignment_ids=body.assignment_ids or None)
    added = []
    for library, group_id in targets:
        try:
            added.append(PK.add_to_library(db, user, data, library, group_id))
        except FileExistsError as exc:
            raise HTTPException(409, str(exc)) from None
    audit(db, user.id, "package.exported", k.id, group_id=k.group_id, key=body.key, version=body.version,
          assignments=report["assignments"], libraries=[cp.scope for cp in added], download=body.download)
    db.commit()
    if body.download:
        return Response(data, media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="{body.key}-v{body.version}{PK.SUFFIX}"'})
    return {"report": report, "added": [package_view(db, user, cp) for cp in added]}
