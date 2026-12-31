# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""A copy of a project, for any product (assignments A2): a student's copy of an assignment's template, and a
submitted snapshot of a student's copy.

- The new project has the source's product, set-up and name (or the one given), and a new owner.
- Files are copied in storage (new ids and keys under the new owner). ``with_results=False`` (a student's starting
  copy): the uploaded files and the files copied in from other projects (kinds "input" and "copy"), no jobs and no
  results. ``with_results=True`` (a snapshot): every ready file and every finished job (succeeded, failed or
  cancelled), with the job's parameters, results, log and times; running or queued jobs are left out.
- Ids are remapped: wherever the set-up (and, with results, a job's parameters or results) holds the id of a file,
  a job or the project itself that was copied, the copy holds the new id. In the set-up, ids of files, jobs or
  projects that exist but were not copied (results of the template's runs; things of other projects) are taken out
  - the key of a dict, or the item of a list - so the copy never points at something its owner cannot open; the
  workspaces then start from the inputs again, as for a new project. The report lists what was taken out.
- The records of an illustrative project's copy (``example``, ``continued_from``, ``<product>.from_example``) are not
  carried over, and the copy has no ``example_id``: a teacher's template made from an illustrative project is the
  teacher's material, so the students' copies and snapshots are not copies of that example (they are not hidden by
  the illustrative-project block of classes, A4).

Nothing here checks who may copy: the callers (assignments, A3) do, with access.py.
"""
from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass, field
from typing import Optional

from sqlalchemy.orm import Session

from . import access as A
from .db import utcnow
from .models import Job, Project, StoredFile, new_id

ID = re.compile(r"^[0-9a-f]{32}$")
INPUT_KINDS = ("input", "copy")
FINISHED = ("succeeded", "failed", "cancelled")
DROP = object()


@dataclass
class CopyReport:
    files: int = 0
    bytes: int = 0
    jobs: int = 0
    dropped: list = field(default_factory=list)          # [(where, kind of thing, old id)] taken out of the set-up
    skipped_jobs: int = 0                                 # running / queued (snapshot) - not copied
    keys: list = field(default_factory=list)              # the stored objects written

    def as_dict(self) -> dict:
        return {"files": self.files, "bytes": self.bytes, "jobs": self.jobs, "skipped_jobs": self.skipped_jobs,
                "dropped": [{"at": w, "kind": k} for w, k, _ in self.dropped]}


def plan_copy(db: Session, src: Project, with_results: bool) -> tuple:
    """(files, jobs) of ``src`` that a copy takes."""
    q = db.query(StoredFile).filter(StoredFile.project_id == src.id, StoredFile.status == "ready")
    if not with_results:
        q = q.filter(StoredFile.kind.in_(INPUT_KINDS))
    files = q.order_by(StoredFile.created_at, StoredFile.id).all()
    jobs = db.query(Job).filter(Job.project_id == src.id, Job.status.in_(FINISHED)) \
        .order_by(Job.created_at, Job.id).all() if with_results else []
    return files, jobs


def copy_bytes(db: Session, files: list) -> int:
    return sum(int(f.size or 0) for f in files)


def _known_ids(db: Session, ids: set) -> dict:
    """{id: "file" | "job" | "project"} of the ids that exist in the database."""
    if not ids:
        return {}
    out = {}
    for model, kind in ((StoredFile, "file"), (Job, "job"), (Project, "project")):
        for (i,) in db.query(model.id).filter(model.id.in_(list(ids))).all():
            out[i] = kind
    return out


def _ids_in(value, found: set) -> None:
    if isinstance(value, str):
        if ID.match(value):
            found.add(value)
    elif isinstance(value, dict):
        for k, v in value.items():
            _ids_in(k, found)
            _ids_in(v, found)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _ids_in(v, found)


def remap(value, mapping: dict, gone: dict, report: Optional[CopyReport], where: str = ""):
    """``value`` with every id in ``mapping`` replaced; an id in ``gone`` ({id: kind}) is taken out (its dict entry or
    list item) and noted in ``report``. Other strings stay."""
    if isinstance(value, str):
        if value in mapping:
            return mapping[value]
        if value in gone:
            if report is not None:
                report.dropped.append((where or "(top)", gone[value], value))
            return DROP
        return value
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            nk = remap(k, mapping, gone, report, f"{where}.{k}" if where else str(k)) if isinstance(k, str) else k
            if nk is DROP:
                continue
            nv = remap(v, mapping, gone, report, f"{where}.{k}" if where else str(k))
            if nv is DROP:
                continue
            out[nk] = nv
        return out
    if isinstance(value, list):
        out = [remap(v, mapping, gone, report, f"{where}[{i}]") for i, v in enumerate(value)]
        return [v for v in out if v is not DROP]
    return value


def copy_project(db: Session, src: Project, owner, *, name: Optional[str] = None, with_results: bool = False,
                 assignment_id: Optional[str] = None, frozen: bool = False, storage=None) -> tuple:
    """(the new project, its CopyReport). Flushed, not committed. The stored objects are written as it goes; if a copy
    fails they are deleted again before the error goes on (the caller rolls back the rows). ``report.keys`` lists the
    objects written, for a caller whose commit fails."""
    from .storage import get_storage, object_key
    storage = storage or get_storage()
    files, jobs = plan_copy(db, src, with_results)
    report = CopyReport()
    p = A.new_project(db, owner, product=src.product, name=(name or src.name)[:120], settings={},
                      assignment_id=assignment_id, frozen_at=utcnow() if frozen else None)
    mapping = {src.id: p.id}
    for f in files:
        mapping[f.id] = new_id()
    for j in jobs:
        mapping[j.id] = new_id()
    found: set = set()
    _ids_in(src.settings or {}, found)
    for j in jobs:
        _ids_in(j.params or {}, found)
        _ids_in(j.result or {}, found)
    gone = {i: k for i, k in _known_ids(db, found - set(mapping)).items()}
    for j in jobs:                                    # jobs first: a result file names its job
        db.add(Job(id=mapping[j.id], owner_id=j.owner_id,                 # who ran it (history; quotas skip snapshots)
                   project_id=p.id, product=j.product, kind=j.kind,
                   params=remap(j.params or {}, mapping, {}, None), status=j.status, progress=j.progress,
                   message=j.message, metric=j.metric, result=remap(j.result, mapping, {}, None) if j.result else None,
                   error=j.error, log=j.log, queue=j.queue, time_limit_s=j.time_limit_s, cpu_seconds=j.cpu_seconds,
                   created_at=j.created_at, started_at=j.started_at, finished_at=j.finished_at))
        report.jobs += 1
    if with_results:
        report.skipped_jobs = db.query(Job).filter(Job.project_id == src.id, Job.status.notin_(FINISHED)).count()
    db.flush()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for f in files:
                fid = mapping[f.id]
                key = object_key(owner.id, p.id, fid, f.name)
                path = os.path.join(tmp, fid)
                storage.download_to(f.key, path)
                storage.put_file(key, path, f.content_type)
                report.keys.append(key)
                os.remove(path)
                db.add(StoredFile(id=fid, owner_id=owner.id, project_id=p.id,
                                  job_id=mapping.get(f.job_id) if f.job_id else None, kind=f.kind, name=f.name,
                                  key=key, size=f.size, content_type=f.content_type, status="ready",
                                  created_at=f.created_at if frozen else utcnow()))
                report.files += 1
                report.bytes += int(f.size or 0)
    except Exception:
        delete_objects(report.keys, storage)
        raise
    p.settings = remap(without_example_records(src.settings), mapping, gone, report)
    p.example_id = None
    db.flush()
    return p, report


def without_example_records(settings) -> dict:
    """``settings`` without the records that make a project a copy of an illustrative project (models.example_of)."""
    out = dict(settings or {})
    out.pop("example", None)
    out.pop("continued_from", None)
    for k, v in list(out.items()):
        if isinstance(v, dict) and "from_example" in v:
            out[k] = {kk: vv for kk, vv in v.items() if kk != "from_example"}
    return out


def delete_objects(keys: list, storage=None) -> None:
    """Delete stored objects of a copy that did not go through (best effort: a missing object is no error)."""
    from .storage import get_storage
    storage = storage or get_storage()
    for key in keys:
        try:
            storage.delete(key)
        except Exception:  # noqa: BLE001 - an orphan object is reported by the storage check, not fatal here
            pass
