# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""NEGF Transport: the fits a model can come from, the device drawing, and whether this server can run NEGF jobs."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import access as A
from .. import examples as EX
from ..auth import current_user
from ..db import get_db
from ..entitlements import LimitError, require, user_limits
from ..models import Job, Project, StoredFile, User
from ..products import negf as NG

router = APIRouter(prefix="/negf", tags=["negf"])
FIT_KINDS = ("skfitter.fit", "skfitter.load")


def _limits(db: Session, user: User, project_id: str | None = None) -> dict:
    project = A.project_for(db, user, project_id, "view") if project_id else None   # another's: 404
    limits = EX.project_limits(db, user, project, user_limits(user))
    try:
        require(limits, "negf.enabled")
    except LimitError as exc:
        raise HTTPException(403, str(exc)) from None
    return limits


@router.get("/status")
def status(user: User = Depends(current_user)):
    """Kwant on this server: installed or not, and the solver it uses (MUMPS, or SciPy's slower fallback)."""
    return NG.kwant_status()


def _fit_item(project: Project, job: Job) -> Dict[str, Any] | None:
    p, r = job.params or {}, job.result or {}
    if not r.get("param_file") or not p.get("dft"):
        return None
    info = r.get("info") or {}
    return {
        "project_id": project.id, "project_name": project.name, "fit_job": job.id, "kind": job.kind,
        "seed": r.get("seed") or p.get("seed"), "rmse_meV": r.get("rmse_meV"),
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "info": {k: info.get(k) for k in ("total_dim", "base_dim", "soc", "magnetic", "n_neighbors", "spacegroup")},
        "non_orthogonal": r.get("non_orthogonal"),
        # the model file the fit saved (from Dec 2026: the same file, so the same model_sha256, wherever it is used),
        # or for an older fit the model rebuilt from its parameter file
        "model_params": ({"model_file": r["model_file"], "copy": True} if r.get("model_file") else
                         {"dft": p["dft"], "elements": p.get("elements"), "cfg": r.get("cfg") or p.get("cfg"),
                          "seed": r.get("seed") or p.get("seed"), "param_file": r["param_file"],
                          "source_project": project.id}),
        "model_sha256": r.get("model_sha256"),
    }


@router.get("/fits")
def fits(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The saved fits of the user's SKFitter projects (the fit each project shows, then its other finished fits),
    each with the parameters of the ``negf.model`` job that turns it into an SK model."""
    _limits(db, user)
    return list_fits(db, user)


def list_fits(db: Session, user: User) -> list:
    out = []
    projects = A.visible_projects(db, user).filter(Project.product == "skfitter") \
        .order_by(Project.created_at.desc()).all()
    for pr in projects:
        shown = ((pr.settings or {}).get("skfitter") or {}).get("fit_job")
        jobs = db.query(Job).filter(Job.project_id == pr.id, Job.kind.in_(FIT_KINDS), Job.status == "succeeded") \
            .order_by(Job.created_at.desc()).limit(10).all()
        jobs.sort(key=lambda j: j.id != shown)                  # the project's current fit first
        for j in jobs:
            item = _fit_item(pr, j)
            if item:
                item["current"] = j.id == shown
                out.append(item)
    return out


class DeviceIn(BaseModel):
    model_file: str
    spec: Dict[str, Any] = {}
    project_id: str | None = None


@router.post("/device")
def device(body: DeviceIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The device of a spec drawn from the model: atom positions by region, the size in orbitals and whether the
    plan allows it. Fast (no Kwant): the workspace calls it while the device is being set up."""
    limits = _limits(db, user, body.project_id)
    f = db.get(StoredFile, body.model_file)
    if f is None or not A.can(db, user, f, "view") or f.status != "ready":
        raise HTTPException(404, "Model file not found.")
    from .. import model_files                       # the upload limit for uploads only; memory; cached
    N = NG._N()
    model = model_files.load(f, "an SK model file or a tight-binding model file")
    g = N.device_geometry(model, body.spec, max_sites=int(limits.get("negf.view_max_sites") or 2000))
    if not g["errors"]:
        g["limit_orbitals"] = limits.get("negf.max_device_orbitals")
        g["within_limit"] = g["limit_orbitals"] is None or g["orbitals"] <= g["limit_orbitals"]
    g["model"] = N.model_summary(model)
    return g
