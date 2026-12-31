# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Projects and their files: create, list, rename, delete; upload (two steps), download, zip archive."""
from __future__ import annotations

import os
import re
import tempfile
import zipfile
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from .. import access as A
from .. import examples as EX
from ..auth import current_user
from ..db import get_db
from ..entitlements import user_limits
from ..models import Job, Project, StoredFile, User, audit, new_id
from ..products import PRODUCTS
from ..quotas import check_new_project, check_upload
from .. import storage as ST
from ..storage import LocalStorage, StorageError, get_storage, object_key
from . import serialize as S

router = APIRouter(tags=["projects"])


def delete_file(db: Session, f: StoredFile) -> None:
    get_storage().delete(f.key)
    db.delete(f)


# -- projects -------------------------------------------------------------------------------------------------
SERVER_KEYS = ("example", "continued_from")   # settings only the server sets (an illustrative project's id: access,
                                             # quotas, Advanced resources)


def _settings(new: dict, old: Optional[dict] = None) -> dict:
    """``new`` with the server's own keys taken from ``old`` (never from the client)."""
    out = {k: v for k, v in dict(new or {}).items() if k not in SERVER_KEYS}
    out.update({k: v for k, v in dict(old or {}).items() if k in SERVER_KEYS})
    return out


class ProjectIn(BaseModel):
    product: str
    name: str = Field(..., min_length=1, max_length=120)
    settings: dict = {}


class ProjectPatch(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    settings: Optional[dict] = None
    # the settings_version the change was made on (from GET): a save made on an older version is refused with 409,
    # so two editors cannot overwrite each other's set-up without seeing it (collaboration C3). Without it: saved.
    settings_version: Optional[int] = None


@router.get("/projects")
def list_projects(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from sqlalchemy import func
    rows = A.visible_projects(db, user).order_by(Project.updated_at.desc()).all()
    counts = dict(db.query(StoredFile.project_id, func.count(StoredFile.id))
                  .filter(StoredFile.project_id.in_([p.id for p in rows]))
                  .group_by(StoredFile.project_id).all()) if rows else {}
    roles = A.roles_in(db, user, rows)
    return [{**S.project(p), "file_count": int(counts.get(p.id, 0)), "my_role": roles.get(p.id),
             "owner_name": None if p.owner_id == user.id else (lambda o: (o.name if o else "") or "the owner")(
                 db.get(User, p.owner_id))} for p in rows]


@router.post("/projects", status_code=201)
def create_project(body: ProjectIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.product not in PRODUCTS:
        raise HTTPException(422, f"unknown product '{body.product}'")
    check_new_project(db, user)
    p = A.new_project(db, user, product=body.product, name=body.name.strip(), settings=_settings(body.settings))
    audit(db, user.id, "project.created", p.id, name=p.name)
    db.commit()
    return S.project(p)


@router.get("/projects/{project_id}")
def get_project(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = A.project_for(db, user, project_id, "view")
    if p.assignment_id:                                  # a teacher's / TA's look at a student's work is logged
        from .classes import log_staff_view
        log_staff_view(db, user, p, "open")
    owner = db.get(User, p.owner_id)
    limits = user_limits(owner)
    files = db.query(StoredFile).filter(StoredFile.project_id == p.id).order_by(StoredFile.created_at).all()
    jobs = db.query(Job).filter(Job.project_id == p.id).order_by(Job.created_at.desc()).limit(50).all()
    names = {u.id: u.name or "" for u in db.query(User).filter(User.id.in_({j.owner_id for j in jobs}))} if jobs else {}
    keep = None if p.frozen_at else limits                # a submitted snapshot's files do not expire (cleanup.py)
    out = {**S.project(p), "files": [S.file(f, keep) for f in files],
           "jobs": [{**S.job(j), "started_by": names.get(j.owner_id) or None} for j in jobs],
           **A.my_access(db, user, p)}
    if p.assignment_id:                                  # the trail: Classes › <class> › <assignment> (19 Dec)
        from ..models import Assignment, SchoolClass
        a = db.get(Assignment, p.assignment_id)
        k = db.get(SchoolClass, a.class_id) if a is not None else None
        if a is not None and k is not None:
            out["assignment_trail"] = {"class_id": k.id, "class_title": k.title, "assignment_id": a.id,
                                       "assignment_title": a.title}
    if p.frozen_at is not None and p.assignment_id:      # a submitted snapshot: who, when, which, on time
        from .classes import snapshot_view
        out["submission"] = snapshot_view(db, user, p)
    if EX.advanced_project(db, owner, p):                # an example run with Advanced resources: its own limits
        out["limits"], out["advanced_resources"] = EX.project_limits(db, owner, p, limits), True
    return out


@router.patch("/projects/{project_id}")
def update_project(project_id: str, body: ProjectPatch, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    p = A.project_for(db, user, project_id, "rename" if body.name is not None else "edit_settings")
    if body.name is not None and body.settings is not None:
        A.project_for(db, user, project_id, "edit_settings")
    if body.name is not None:
        p.name = body.name.strip()
    if body.settings is not None:
        current = p.settings_version or 1
        if body.settings_version is not None and body.settings_version != current:
            by = db.get(User, p.settings_updated_by) if p.settings_updated_by else None
            who = "you (in another window)" if by is not None and by.id == user.id else (by.name if by else "someone")
            raise HTTPException(409, {"message": f"The set-up was changed by {who} since you loaded it: reload it to "
                                                 "see the change, then make yours again.",
                                      "settings_version": current, "changed_by": by.name if by else None,
                                      "changed_at": S.ts(p.updated_at)})
        p.settings = _settings(body.settings, p.settings)
        p.settings_version, p.settings_updated_by = current + 1, user.id
    db.commit()
    return S.project(p)


@router.delete("/projects/{project_id}")
def delete_project(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = A.project_for(db, user, project_id, "delete_project")
    n = remove_project(db, p)
    audit(db, user.id, "project.deleted", p.id, name=p.name, files=n)
    db.commit()
    return {"ok": True, "deleted_files": n}


def remove_project(db: Session, p: Project) -> int:
    """Delete a project's files (storage and rows), then the project (its members go with it); the number of files.
    Not committed."""
    files = db.query(StoredFile).filter(StoredFile.project_id == p.id).all()
    for f in files:
        delete_file(db, f)
    db.flush()                                           # file rows first, then the project
    db.delete(p)
    return len(files)


def write_project_files(db: Session, zf: zipfile.ZipFile, p: Project, prefix: str = "") -> int:
    """A project's ready files into ``zf`` under ``prefix`` (inputs/ and results/); the number of files. Files of the
    same name (a project's fits all write <seed>_model.json): the newest keeps the plain name, older ones get a
    prefix of their id, and index.csv says which run made each file (its date and status)."""
    files = db.query(StoredFile).filter(StoredFile.project_id == p.id, StoredFile.status == "ready") \
        .order_by(StoredFile.created_at.desc(), StoredFile.id).all()
    storage = get_storage()
    used, rows, renamed = set(), [], False
    for f in files:
        arc = f"{'results' if f.kind == 'result' else 'inputs'}/{f.name}"
        while arc in used:
            arc = arc.replace("/", f"/{f.id[:6]}_", 1)
            renamed = True
        used.add(arc)
        rows.append((arc, f))
        with storage.open(f.key) as src, zf.open(prefix + arc, "w", force_zip64=True) as dst:
            while True:
                chunk = src.read(1024 * 1024)
                if not chunk:
                    break
                dst.write(chunk)
    if renamed:                                          # older files of the same name: which run made each
        zf.writestr(prefix + "index.csv", _files_index(db, rows))
    return len(files)


def _files_index(db: Session, rows: list) -> str:
    """index.csv of a project zip with older files of the same name (their names get an id prefix): every file with
    the run (job) that made it, the run's kind, start and status, the file's date, and whether it is the newest of its
    name."""
    import csv
    import io
    from ..models import Job
    jobs = {j.id: j for j in db.query(Job).filter(Job.id.in_({f.job_id for _, f in rows if f.job_id})).all()}
    seen, out = set(), io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["path", "file", "run", "run_kind", "run_created", "run_status", "file_created", "newest_of_its_name"])
    for arc, f in rows:                                  # newest first: the first of a name is the current one
        j = jobs.get(f.job_id) if f.job_id else None
        newest = f.name not in seen
        seen.add(f.name)
        w.writerow([arc, f.name, f.job_id or "", j.kind if j else "",
                    j.created_at.isoformat(timespec="seconds") if j and j.created_at else "", j.status if j else "",
                    f.created_at.isoformat(timespec="seconds") if f.created_at else "", "yes" if newest else "no"])
    return out.getvalue()


@router.get("/projects/{project_id}/archive")
def project_archive(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """All ready files of a project as one zip (inputs/ and results/). Files of the same name (a project's fits all
    write <seed>_model.json): the newest keeps the plain name, older ones get a prefix of their id."""
    p = A.project_for(db, user, project_id, "export")
    if p.assignment_id:
        from .classes import log_staff_view
        log_staff_view(db, user, p, "download")
    fd, path = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        write_project_files(db, zf, p)
    safe = re.sub(r"_+", "_", "".join(c if c.isalnum() or c in "._-" else "_" for c in p.name)).strip("_") or "project"
    return FileResponse(path, media_type="application/zip", filename=f"{safe}.zip",
                        background=BackgroundTask(os.remove, path))


# -- files ----------------------------------------------------------------------------------------------------
class UploadIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    size: int = Field(..., gt=0)
    content_type: str = "application/octet-stream"
    parts: bool = False                 # send it in parts (large files; resumable): see the storage module
    purpose: Optional[str] = None       # "wannier_import": the plan's import size limit instead of the upload one


@router.post("/projects/{project_id}/files", status_code=201)
def start_upload(project_id: str, body: UploadIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Step 1: reserve the file (limits are checked here) and get an upload link. Step 2: upload, then
    ``POST /files/{id}/complete``."""
    p = A.project_for(db, user, project_id, "upload")
    check_upload(db, user, body.size, body.purpose, project=p)
    fid = new_id()
    name = os.path.basename(body.name.replace("\\", "/"))
    f = StoredFile(id=fid, owner_id=user.id, project_id=p.id, kind="input", name=name,
                   key=object_key(user.id, p.id, fid, name), size=body.size, content_type=body.content_type,
                   status="pending")
    db.add(f)
    db.commit()
    if body.parts:
        get_storage().begin_parts(f.key, body.content_type)
        return {"file": S.file(f), "upload": _parts_info(f)}
    link = get_storage().upload_link(f.key, body.size, body.content_type)
    return {"file": S.file(f), "upload": link}


def _parts_info(f: StoredFile) -> dict:
    return {"method": "parts", "part_size": ST.PART_SIZE, "count": ST.part_count(f.size),
            "received": {str(n): b for n, b in sorted(get_storage().parts(f.key).items())}}


def _pending(db, user, file_id) -> StoredFile:
    f = A.file_for(db, user, file_id, "upload")
    if f.owner_id != user.id:                            # a file being uploaded: only its uploader sends it
        raise HTTPException(403, "Only the member who started this upload can send it.")
    if f.status != "pending":
        raise HTTPException(409, "The file is already complete.")
    return f


@router.get("/files/{file_id}/parts")
def upload_parts(file_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A large upload's parts: the part size, how many, and those that arrived ({number: bytes}) - to resume."""
    return _parts_info(_pending(db, user, file_id))


@router.post("/files/{file_id}/parts/{n}")
def upload_part_link(file_id: str, n: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The upload link of part ``n`` (1-based) of a large upload."""
    f = _pending(db, user, file_id)
    count = ST.part_count(f.size)
    if not 1 <= n <= count:
        raise HTTPException(422, f"This file has parts 1 to {count}.")
    return get_storage().part_link(f.key, n, ST.part_bytes(f.size, n), f.content_type)


@router.put("/uploads/{token}")
async def local_upload(token: str, request: Request):
    """Upload target of the local storage backend (S3 uploads go to S3 directly)."""
    storage = get_storage()
    if not isinstance(storage, LocalStorage):
        raise HTTPException(404, "Not available with this storage backend.")
    try:
        key, max_bytes, part = storage.read_upload_token_part(token)
    except StorageError as exc:
        raise HTTPException(403, str(exc)) from None
    # local backend only (development / single server): written straight to disk; S3 uploads bypass the API
    path = storage.part_path(key, part) if part else storage.path(key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp, size = path + ".part", 0
    try:
        with open(tmp, "wb") as fh:
            async for chunk in request.stream():
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(413, "The upload is larger than declared.")
                fh.write(chunk)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return {"ok": True, "size": size}


@router.post("/files/{file_id}/complete")
def complete_upload(file_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    f = A.file_for(db, user, file_id, "upload")
    if f.owner_id != user.id and f.status != "ready":
        raise HTTPException(403, "Only the member who started this upload can complete it.")
    if f.status == "ready":
        return S.file(f, user_limits(user))
    storage = get_storage()
    got = storage.parts(f.key) if storage.size(f.key) is None else {}
    if got:                                              # an upload in parts: every part there, of its size, then joined
        count = ST.part_count(f.size)
        missing = [n for n in range(1, count + 1) if got.get(n) != ST.part_bytes(f.size, n)]
        if missing:
            raise HTTPException(409, {"message": f"{len(missing)} of {count} parts are missing or incomplete.",
                                      "missing": missing[:50]})
        storage.finish_parts(f.key, count)
    actual = storage.size(f.key)
    if actual is None:
        raise HTTPException(409, "The file has not been uploaded yet.")
    if actual > f.size:
        delete_file(db, f)
        db.commit()
        raise HTTPException(413, "The uploaded file is larger than declared; it was removed.")
    f.size, f.status = actual, "ready"
    audit(db, user.id, "file.uploaded", f.id, name=f.name, size=actual)
    db.commit()
    return S.file(f, user_limits(user))


@router.get("/files/{file_id}")
def get_file(file_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    f = A.file_for(db, user, file_id, "view")
    p = db.get(Project, f.project_id) if f.project_id else None       # retention: the plan of whose storage it is
    return S.file(f, user_limits(db.get(User, p.owner_id if p is not None else f.owner_id)))


@router.get("/files/{file_id}/download")
def download_file(file_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    f = A.file_for(db, user, file_id, "download")
    if f.status != "ready":
        raise HTTPException(409, "The file is not ready.")
    storage = get_storage()
    url = storage.download_link(f.key, f.name)
    if url:
        return RedirectResponse(url, status_code=307)
    fh = storage.open(f.key)

    def body():
        with fh:
            while True:
                chunk = fh.read(1024 * 1024)
                if not chunk:
                    return
                yield chunk

    safe = f.name.replace('"', "")
    return StreamingResponse(body(), media_type=f.content_type,
                             headers={"Content-Disposition": f'attachment; filename="{safe}"',
                                      "Content-Length": str(f.size)})


@router.delete("/files/{file_id}")
def remove_file(file_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    f = db.get(StoredFile, file_id)
    f = A.file_for(db, user, file_id, "delete_result" if f is not None and f.kind == "result" else "delete_input")
    audit(db, user.id, "file.deleted", f.id, name=f.name, size=f.size)
    delete_file(db, f)
    db.commit()
    return {"ok": True}
