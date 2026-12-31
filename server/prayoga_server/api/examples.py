# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Illustrative projects: the list, one example with its guide, and "open" (a project of the user's own with copies of
the example's files and its fit set-up filled in; for a DFT illustrative project, its finished run), and for DFT ones
"try this" (a new DFT project with the recipe changed). See prayoga_server/examples.py."""
from __future__ import annotations

from typing import Optional

import os

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import access as A
from .. import examples as EX
from ..auth import current_user
from ..db import get_db
from ..entitlements import require, user_limits
from ..models import Project, StoredFile, User, audit, new_id
from ..quotas import check_account, check_upload
from ..storage import get_storage, object_key
from . import serialize as S

router = APIRouter(tags=["examples"])


def _example(example_id: str, db: Session, user: User) -> dict:
    ex = EX.get_example(example_id)
    if ex is None or not EX.can_access(db, user, example_id):      # an example the user may not open is not shown
        raise HTTPException(404, "Illustrative project not found.")
    return ex


def _public(db: Session, ex: dict, **kw) -> dict:
    return {**EX.public(ex, **kw), "advanced": EX.access(db, ex["id"])["advanced"]}


def _own_copy(db: Session, user: User, example_id: str):
    rows = db.query(Project).filter(Project.owner_id == user.id).order_by(Project.created_at.desc()).all()
    return next((p for p in rows if isinstance(p.settings, dict) and p.settings.get("example") == example_id), None)


@router.get("/examples")
def list_examples(user: User = Depends(current_user), db: Session = Depends(get_db)):
    mine = {}
    for p in db.query(Project).filter(Project.owner_id == user.id).all():
        ex_id = (p.settings or {}).get("example") if isinstance(p.settings, dict) else None
        if ex_id and ex_id not in mine:
            mine[ex_id] = p.id
    return [{**_public(db, e), "project_id": mine.get(e["id"])} for e in EX.visible(db, user)]


@router.get("/examples/{example_id}")
def get_example(example_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ex = _example(example_id, db, user)
    own = _own_copy(db, user, example_id)
    return {**_public(db, ex, with_guide=True), "project_id": own.id if own else None}


def _store(db: Session, user: User, project: Project, path: str) -> StoredFile:
    with EX.unpacked(path) as (path, name):          # a file kept gzipped in the example folder is stored unpacked
        return _store_file(db, user, project, path, name)


def _store_file(db: Session, user: User, project: Project, path: str, name: str) -> StoredFile:
    size = os.path.getsize(path)
    check_upload(db, user, size)
    fid = new_id()
    f = StoredFile(id=fid, owner_id=user.id, project_id=project.id, kind="input", name=name,
                   key=object_key(user.id, project.id, fid, name), size=size,
                   content_type="application/octet-stream", status="ready")
    get_storage().put_file(f.key, path, f.content_type)
    db.add(f)
    return f


@router.post("/examples/{example_id}/open")
def open_example(example_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The user's project of this example: the existing one (with any DFT file that has expired put back), or a new
    one with copies of the files and the set-up of the example."""
    ex = _example(example_id, db, user)
    check_account(user)
    if ex.get("product") == "dft":
        return _open_dft(ex, db, user)
    if ex.get("product") == "negf":
        return _open_negf(ex, db, user)
    if ex.get("product") == "properties":
        return _open_properties(ex, db, user)
    if ex.get("product") == "wannier":
        return _open_wannier(ex, db, user)
    require(user_limits(user), "skfitter.enabled")
    paths = EX.file_paths(ex)
    p = _own_copy(db, user, example_id)
    if p is not None:
        st = dict(p.settings or {})
        mem = dict(st.get("skfitter") or {})
        files = dict(mem.get("files") or {})
        restored = False
        for role, path in paths.items():
            f = db.get(StoredFile, files.get(role, ""))
            if f is None or f.status != "ready":
                files[role] = _store(db, user, p, path).id
                restored = True
        from ..products import skfitter as K
        legacy = K.has_legacy(mem.get("overrides"))
        if legacy:                                 # opened before the SKFitter 1.1 swap: the example's fixed values
            mem["overrides"] = EX.overrides(ex)    # on the new parameter names, and the table built again
            for k in ("model_job", "table", "table_sig"):
                mem.pop(k, None)
        if restored:                               # the DFT data must be read again from the restored files
            mem.update(files=files)
            for k in ("dft_job", "model_job", "fit_job", "props_job", "export", "table", "table_sig"):
                mem.pop(k, None)
        if restored or legacy:
            st["skfitter"] = mem
            p.settings = st
            audit(db, user.id, "example.restored" if restored else "example.converted", p.id, example=example_id)
            db.commit()
        return S.project(p)
    p = A.new_project(db, user, product="skfitter", name=ex["name"], settings={"example": example_id})
    db.flush()
    ids = {role: _store(db, user, p, path).id for role, path in paths.items()}
    p.settings = {"example": example_id, "skfitter": EX.memory(ex, ids)}
    audit(db, user.id, "example.opened", p.id, example=example_id)
    db.commit()
    return S.project(p)


# == DFT illustrative projects ======================================================================================
def _submit_example_run(db: Session, user: User, project: Project, run: Optional[int] = None) -> str:
    from .jobs import JobIn, submit_job
    params = {"example": project.settings["example"]}
    if run is not None:
        params["run"] = run
    job = submit_job(JobIn(kind="dft.example", project_id=project.id, params=params), user, db)
    return job["id"]


def _job_ok(db: Session, job) -> bool:
    files = ((job.result or {}).get("qe_files") or {}).values() if job is not None else []
    return job is not None and (job.status in ("queued", "running") or (
        job.status == "succeeded" and all((f := db.get(StoredFile, fid)) is not None and f.status == "ready"
                                          for fid in files)))


def _extra_runs(db: Session, user: User, project: Project, ex: dict, mem: dict) -> bool:
    """A defect project's other runs (the host reference, element references, other charge states): each a
    dft.example job of its own, submitted again when it failed or its files expired. True when any was submitted."""
    from ..models import Job
    extra = list(mem.get("extra_jobs") or [])
    n = len(ex.get("runs") or [])
    changed = False
    for i in range(n):
        job = db.get(Job, extra[i]) if i < len(extra) and extra[i] else None
        if not _job_ok(db, job):
            jid = _submit_example_run(db, user, project, i)
            if i < len(extra):
                extra[i] = jid
            else:
                extra.append(jid)
            changed = True
    mem["extra_jobs"] = extra[:n]
    return changed


def _open_dft(ex: dict, db: Session, user: User):
    """The user's DFT project of this example: the run is a dft.example job that copies the finished run in (again if
    it failed or its files expired)."""
    from ..models import Job
    require(user_limits(user), "dft.enabled")
    p = _own_copy(db, user, ex["id"])
    if p is not None:
        mem = dict((p.settings or {}).get("dft") or {})
        job = db.get(Job, mem.get("job") or "")
        changed = False
        if not _job_ok(db, job):
            mem["job"] = _submit_example_run(db, user, p)
            changed = True
        if ex.get("runs"):
            changed = _extra_runs(db, user, p, ex, mem) or changed
        if changed:
            p.settings = {**p.settings, "dft": mem}
            audit(db, user.id, "example.restored", p.id, example=ex["id"])
            db.commit()
        return S.project(p)
    p = A.new_project(db, user, product="dft", name=ex["name"], settings={"example": ex["id"]})
    db.flush()
    recipe = EX.dft_recipe(ex)
    db.commit()
    mem = {"seed": ex["seed"], "qe": {"recipe": recipe, "template": None}}
    if ex.get("runs"):                         # the other runs first: the defect run (last) is the one on screen
        _extra_runs(db, user, db.get(Project, p.id), ex, mem)
    job_id = _submit_example_run(db, user, p)
    p = db.get(Project, p.id)
    mem["job"] = job_id
    p.settings = {"example": ex["id"], "dft": mem}
    audit(db, user.id, "example.opened", p.id, example=ex["id"])
    db.commit()
    return S.project(p)


# == NEGF illustrative projects =====================================================================================
def _negf_model(db: Session, user: User, project: Project, ex: dict) -> tuple:
    """(stored model file, its summary) - a copy of the example's model file in the project."""
    from prayoga_negf.jobs import model_summary
    from prayoga_tb import load_model
    path = EX.negf_model_path(ex)
    f = _store(db, user, project, path)
    with EX.unpacked(path) as (p, _):
        summary = model_summary(load_model(p))
    return f, summary


def _negf_settings(ex: dict, f: StoredFile, summary: dict, change: dict | None = None) -> dict:
    mem = EX.negf_memory(ex, change)
    mem.update(model_file=f.id, summary=summary, source={"kind": "example", "name": ex["name"], "example": ex["id"]})
    return mem


def _open_negf(ex: dict, db: Session, user: User):
    """The user's NEGF project of this example: the model file copied in, its summary and the settings filled in
    (again, with the example's settings, if the model file has expired)."""
    require(user_limits(user), "negf.enabled")
    p = _own_copy(db, user, ex["id"])
    if p is not None:
        mem = dict((p.settings or {}).get("negf") or {})
        f = db.get(StoredFile, mem.get("model_file") or "")
        if f is None or f.status != "ready":
            f, summary = _negf_model(db, user, p, ex)
            p.settings = {**p.settings, "negf": _negf_settings(ex, f, summary)}
            audit(db, user.id, "example.restored", p.id, example=ex["id"])
            db.commit()
        return S.project(p)
    p = A.new_project(db, user, product="negf", name=ex["name"], settings={"example": ex["id"]})
    db.flush()
    f, summary = _negf_model(db, user, p, ex)
    p.settings = {"example": ex["id"], "negf": _negf_settings(ex, f, summary)}
    audit(db, user.id, "example.opened", p.id, example=ex["id"])
    db.commit()
    return S.project(p)


def _try_negf(ex: dict, t: dict, db: Session, user: User):
    """"Try this" for an NEGF example: a new NEGF project with the example's settings changed, ready to run."""
    from ..quotas import check_new_project
    require(user_limits(user), "negf.enabled")
    check_new_project(db, user)
    p = A.new_project(db, user, product="negf", name=f"{ex['name']}: {t['title']}"[:120], settings={})
    db.flush()
    f, summary = _negf_model(db, user, p, ex)
    mem = _negf_settings(ex, f, summary, t.get("change") or {})
    mem["from_example"] = {"id": ex["id"], "try": t["id"], "title": t["title"], "about": t.get("about", "")}
    p.settings = {"negf": mem}
    audit(db, user.id, "example.try", ex["id"], variation=t["id"])
    db.commit()
    return S.project(p)


# == Properties illustrative projects ===============================================================================
def _properties_model(db: Session, user: User, project: Project, ex: dict, change: dict | None = None) -> tuple:
    """(stored model file, its summary): the example's model (with a "try this" change) written into the project."""
    import json
    import tempfile
    from prayoga_negf.jobs import model_summary
    try:
        model, name = EX.properties_model(ex, change)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    with tempfile.TemporaryDirectory(prefix="prayoga-props-ex-") as tmp:
        path = os.path.join(tmp, name)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(model.to_dict(), fh)
        f = _store_file(db, user, project, path, name)
    return f, model_summary(model)


def _properties_settings(ex: dict, f: StoredFile, summary: dict, change: dict | None = None) -> dict:
    mem = EX.properties_memory(ex, change)
    mem.update(model_file=f.id, summary=summary)
    return mem


def _open_properties(ex: dict, db: Session, user: User):
    """The user's Properties project of this example: the model in, its summary and the calculations filled in
    (again, if the model file has expired)."""
    require(user_limits(user), "properties.enabled")
    p = _own_copy(db, user, ex["id"])
    if p is not None:
        mem = dict((p.settings or {}).get("properties") or {})
        f = db.get(StoredFile, mem.get("model_file") or "")
        if f is None or f.status != "ready":
            f, summary = _properties_model(db, user, p, ex)
            p.settings = {**p.settings, "properties": _properties_settings(ex, f, summary)}
            audit(db, user.id, "example.restored", p.id, example=ex["id"])
            db.commit()
        return S.project(p)
    p = A.new_project(db, user, product="properties", name=ex["name"], settings={"example": ex["id"]})
    db.flush()
    f, summary = _properties_model(db, user, p, ex)
    p.settings = {"example": ex["id"], "properties": _properties_settings(ex, f, summary)}
    audit(db, user.id, "example.opened", p.id, example=ex["id"])
    db.commit()
    return S.project(p)


def _try_properties(ex: dict, t: dict, db: Session, user: User):
    """"Try this" for a Properties example: a new Properties project with the model (parameters, modifiers) or the
    calculations changed; it keeps the example's Advanced resources (settings.continued_from)."""
    from ..quotas import check_new_project
    require(user_limits(user), "properties.enabled")
    check_new_project(db, user)
    p = A.new_project(db, user, product="properties", name=f"{ex['name']}: {t['title']}"[:120],
                settings={"continued_from": ex["id"]})
    db.flush()
    f, summary = _properties_model(db, user, p, ex, t.get("change") or {})
    mem = _properties_settings(ex, f, summary, t.get("change") or {})
    mem["from_example"] = {"id": ex["id"], "try": t["id"], "title": t["title"], "about": t.get("about", "")}
    p.settings = {"continued_from": ex["id"], "properties": mem}
    audit(db, user.id, "example.try", ex["id"], variation=t["id"])
    db.commit()
    return S.project(p)


# == Wannier illustrative projects ==================================================================================
def _wannier_jobs(db: Session, user: User, project: Project, ex: dict, run: bool = True) -> dict:
    """The DFT run of the example copied in (wannier.dft_example) and, unless run=False, its Wannier run (wannier.example)."""
    from .jobs import JobIn, submit_job
    dft = submit_job(JobIn(kind="wannier.dft_example", project_id=project.id, params={"example": ex["id"]}), user, db)
    out = {"dft_run": dft["id"]}
    if run:
        w = submit_job(JobIn(kind="wannier.example", project_id=project.id,
                             params={"example": ex["id"], "dft_run": dft["id"]}), user, db)
        out["job"] = w["id"]
    return out


def _open_wannier(ex: dict, db: Session, user: User):
    """The user's Wannier project of this example: its DFT run and its finished Wannier run copied in (again if a
    copy failed or its files expired), the recipe's settings filled in."""
    from ..models import Job
    require(user_limits(user), "wannier.enabled")
    p = _own_copy(db, user, ex["id"])
    if p is not None:
        mem = dict((p.settings or {}).get("wannier") or {})
        ok = True
        for key, field in (("dft_run", "qe_files"), ("job", "files")):
            job = db.get(Job, mem.get(key) or "")
            fids = list(((job.result or {}).get(field) or {}).values()) if job is not None else []
            ok = ok and job is not None and (job.status in ("queued", "running") or (
                job.status == "succeeded" and all((f := db.get(StoredFile, fid)) is not None and f.status == "ready"
                                                  for fid in fids)))
        if not ok:
            mem.update(_wannier_jobs(db, user, p, ex))
            p = db.get(Project, p.id)
            p.settings = {**p.settings, "wannier": mem}
            audit(db, user.id, "example.restored", p.id, example=ex["id"])
            db.commit()
        return S.project(p)
    p = A.new_project(db, user, product="wannier", name=ex["name"], settings={"example": ex["id"]})
    db.commit()
    jobs = _wannier_jobs(db, user, p, ex)
    p = db.get(Project, p.id)
    p.settings = {"example": ex["id"], "wannier": {**EX.wannier_memory(ex), **jobs}}
    audit(db, user.id, "example.opened", p.id, example=ex["id"])
    db.commit()
    return S.project(p)


def _try_wannier(ex: dict, t: dict, db: Session, user: User):
    """"Try this": a new Wannier project with the example's recipe changed and its own copy of the example's DFT
    run (with the kept charge density: no new SCF), ready to check and run."""
    from ..quotas import check_new_project
    require(user_limits(user), "wannier.enabled")
    check_new_project(db, user)
    mem = EX.wannier_memory(ex, t.get("change") or {})
    mem["seed"] = f"{mem['seed']}_{t['id']}"[:40].replace("-", "_")
    mem["from_example"] = {"id": ex["id"], "try": t["id"], "title": t["title"], "about": t.get("about", "")}
    p = A.new_project(db, user, product="wannier", name=f"{ex['name']}: {t['title']}"[:120], settings={"wannier": mem})
    db.commit()
    jobs = _wannier_jobs(db, user, p, ex, run=False)
    p = db.get(Project, p.id)
    p.settings = {"wannier": {**mem, **jobs}}
    audit(db, user.id, "example.try", ex["id"], variation=t["id"])
    db.commit()
    return S.project(p)


@router.post("/examples/{example_id}/try/{try_id}", status_code=201)
def try_example(example_id: str, try_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """"Try this": a new DFT project with the example's recipe changed, ready to check and run (Run: Advanced plan)."""
    from ..products import dft as KQ
    from ..quotas import check_new_project
    ex = _example(example_id, db, user)
    if ex.get("product") not in ("dft", "negf", "properties", "wannier"):
        raise HTTPException(404, "Only DFT, NEGF, Properties and Wannier illustrative projects have \"try this\".")
    t = next((t for t in ex.get("tries", []) if t.get("id") == try_id), None)
    if t is None:
        raise HTTPException(404, "No such variation.")
    check_account(user)
    if ex.get("product") == "negf":
        return _try_negf(ex, t, db, user)
    if ex.get("product") == "properties":
        return _try_properties(ex, t, db, user)
    if ex.get("product") == "wannier":
        return _try_wannier(ex, t, db, user)
    require(user_limits(user), "dft.enabled")
    check_new_project(db, user)
    try:
        recipe, notes = EX.apply_try(EX.dft_recipe(ex), t.get("change") or {}, KQ.get_library())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    recipe["name"] = f"{recipe.get('name') or ex['name']} - {t['title']}"[:120]
    p = A.new_project(db, user, product="dft", name=f"{ex['name']}: {t['title']}"[:120],
                settings={"dft": {"seed": f"{ex['seed']}_{try_id}"[:60],
                                  "qe": {"recipe": recipe, "template": None, "changed": True},
                                  "from_example": {"id": ex["id"], "try": try_id, "title": t["title"],
                                                   "about": t.get("about", ""), "notes": notes}}})
    audit(db, user.id, "example.try", ex["id"], variation=try_id)
    db.commit()
    return S.project(p)
