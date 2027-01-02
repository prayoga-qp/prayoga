# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Wannier functions (sub-module of Tight Binding): what the web steps need around the ``wannier.*`` jobs - whether
this server runs Wannier90 and the user's limits, a check of a recipe (with the bands of the DFT run it starts from),
windows suggested from that run's orbital projections, and the finished runs: their report (spreads, centres, decay
of the hoppings, band errors), the band plot (model against DFT along the path) and the list of the user's Wannier
models (for NEGF Transport and Properties). The run's files, the zip among them, download with /files/{id}/download.
"""
from __future__ import annotations

import json
import os
import tempfile
from typing import Any, Dict, Optional

import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import access as A
from .. import examples as EX
from ..auth import current_user
from ..config import get_settings
from ..db import get_db
from ..entitlements import REGISTRY, LimitError, require, user_limits
from ..models import Job, Project, StoredFile, User
from ..products import wannier as KW
from ..storage import get_storage

router = APIRouter(prefix="/wannier", tags=["wannier"])
WIN_PREVIEW_MAX = 200_000
RUNS_MAX = 100
# Wannier90's hybrids span these orbitals (user guide, table 3.2); the families of the DFT projections
# (the same table as prayoga_wannier.projectability.HYBRID_SPAN; the engine is imported only when used)
HYBRID_SPAN = {"sp": ["s", "px"], "sp2": ["s", "px", "py"], "sp3": ["s", "p"], "sp3d": ["s", "p", "dz2"],
               "sp3d2": ["s", "p", "dz2", "dx2-y2"]}


def _limits(db: Session, user: User, project_id: Optional[str] = None) -> dict:
    project = A.project_for(db, user, project_id, "view") if project_id else None   # another's: 404
    limits = EX.project_limits(db, user, project, user_limits(user))
    try:
        require(limits, "wannier.enabled")
    except LimitError as exc:
        raise HTTPException(403, str(exc)) from None
    return limits


def wannier90_found() -> bool:
    """Whether the Quantum ESPRESSO worker can run wannier90.x. With ``qe_bin_dir`` (one process runs everything, as
    the cloud dev stack) the file is looked for there. Otherwise the jobs run in the QE worker's own image, which ships
    wannier90.x (server/Dockerfile checks it at build), not in this API process: it is not looked for on this PATH
    (the server image has no QE), where it would never be found and the web page would refuse every run."""
    s = get_settings()
    if s.qe_bin_dir:
        return os.path.isfile(os.path.join(s.qe_bin_dir, "wannier90.x"))
    return True


@router.get("")
def status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Whether this server runs Wannier90 (and route A, Quantum ESPRESSO first), the user's Wannier limits, their
    Quantum ESPRESSO hours and their Wannier jobs queued or running."""
    from ..models import ACTIVE_JOB_STATUSES
    from ..products import dft as KQ
    limits = _limits(db, user)
    s = get_settings()
    mine = db.query(Job).filter(Job.owner_id == user.id, Job.kind.in_(KW.KINDS_ON_QE),
                                Job.status.in_(ACTIVE_JOB_STATUSES)).order_by(Job.created_at).all()
    return {
        "available": bool(s.qe_available) and wannier90_found(),
        "qe_available": bool(s.qe_available),
        "route_a_allowed": bool(limits.get("wannier.qe_run")) and bool(limits.get("dft.qe_run")),
        "limits": {k: {"value": limits.get(k), "label": REGISTRY[k].label, "unit": REGISTRY[k].unit}
                   for k in REGISTRY if k.startswith("wannier.") and k != "wannier.enabled"},
        "density_retention_days": limits.get("dft.density_retention_days"),
        "budget": KQ.qe_budget(db, user, limits),
        "queue": KQ.queue_status(db),
        "my_jobs": [{"id": j.id, "kind": j.kind, "status": j.status, "position": KQ.queue_position(db, j),
                     "project_id": j.project_id} for j in mine],
        "queues": KQ.queue_loads(db),                      # the Run step's Queue (as the DFT page's)
        "queue_choice": KQ.queue_choice_allowed(user, limits),
    }


# == the DFT run a recipe starts from: its cached bands and projections ============================================
def _dft_job(db: Session, user: User, job_id: str) -> Job:
    from ..products import dft as KQ
    job = db.get(Job, str(job_id))
    if job is None or not A.can(db, user, job, "view") or job.kind not in KQ.RESULT_KINDS or job.status != "succeeded":
        raise HTTPException(404, "DFT run not found.")
    return job


def _dft_arrays(db: Session, user: User, job: Job) -> dict:
    """The DFT run's bands (E - E_F, eV) and projections from its cache file (the one SKFitter reads)."""
    cache = ((job.result or {}).get("dft") or {}).get("cache_file")
    f = db.get(StoredFile, cache) if cache else None
    if f is None or not A.can(db, user, f, "view") or f.status != "ready":
        raise HTTPException(422, "This DFT run's band data is no longer kept.")
    with tempfile.TemporaryDirectory(prefix="prayoga-wannier-") as tmp:
        path = os.path.join(tmp, "dft_cache.npz")
        get_storage().download_to(f.key, path)
        with np.load(path, allow_pickle=False) as z:     # closed before the folder goes (Windows keeps open files)
            meta = json.loads(str(z["meta"]))
            out = {"meta": meta, "E": {"up": np.asarray(z["E_up"], float)},
                   "P": {k: np.asarray(z[f"P_{k}"], float) for k in ("up", "down") if f"P_{k}" in z.files}}
            if "E_down" in z.files:
                out["E"]["down"] = np.asarray(z["E_down"], float)
    return out


def _projectability(arr: dict, spin: str, projections: dict) -> np.ndarray:
    """(nk, nb): the weight of each band state on the chosen orbitals (summed over the sites of each element)."""
    meta = arr["meta"]
    if spin not in arr["P"] or not meta.get("orbital_names"):
        raise HTTPException(422, "This DFT run has no orbital projections (projwfc.x): the windows cannot be suggested.")
    P = arr["P"][spin]
    names, fam = list(meta["orbital_names"]), dict(meta.get("family_cols") or {})
    sym = [s["symbol"] for s in meta["sites"]]

    def cols(name: str) -> list:
        out = []
        for part in HYBRID_SPAN.get(name, [name]):
            if part in fam:
                out += fam[part]
            elif part in names:
                out.append(names.index(part))
            elif part[:1] in fam:                          # only families resolved (spin-orbit runs): the whole l
                out += fam[part[:1]]
            else:
                raise HTTPException(422, f"'{name}': no such orbital in the DFT run's projections")
        return out
    W = np.zeros(P.shape[:2])
    for el, orbs in projections.items():
        if el == "expert":
            raise HTTPException(422, "Windows are suggested for projections by element (not expert lines).")
        sites = [i for i, s in enumerate(sym) if s == el]
        if not sites:
            raise HTTPException(422, f"{el}: no such element in the DFT run")
        c = sorted(set(sum((cols(str(o)) for o in orbs), [])))
        W += P[:, :, sites][:, :, :, c].sum(axis=(2, 3))
    return np.clip(W, 0.0, 1.0)


def _structure_of(qrec) -> dict:
    from prayoga_wannier.runner import qe_structure
    try:
        return qe_structure(qrec)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(422, f"The Quantum ESPRESSO recipe's structure could not be read: {exc}") from None


class CheckIn(BaseModel):
    recipe: Dict[str, Any]
    dft_run: Optional[str] = None
    project_id: Optional[str] = None
    queue: Optional[str] = None                 # the Run step's Queue: auto | main | small


@router.post("/check")
def check(body: CheckIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The issues of a Wannier recipe (errors first), the number of Wannier functions, bands and k-points, and the
    .win it would write. With a DFT run (``dft_run``, or ``source.dft_run``) the structure is that run's and the
    window rules are applied on its bands (spin up and down for a collinear run)."""
    import prayoga_wannier as W
    from prayoga_wannier.recipe import resolve_num_wann
    from prayoga_wannier.runner import qe_path
    from prayoga_wannier.win import write_win
    limits = _limits(db, user, body.project_id)
    if len(json.dumps(body.recipe)) > KW.RECIPE_MAX_BYTES:
        raise HTTPException(422, "The recipe is too large.")
    raw = dict(body.recipe)
    if body.dft_run and not raw.get("source"):
        raw["source"] = {"dft_run": body.dft_run}
    try:
        rec = W.load_recipe(raw)
        norm, _ = W.normalize(rec)
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from None
    job_id = body.dft_run or (norm.get("source") or {}).get("dft_run")
    qrec, bands, efermi = None, [], 0.0
    if job_id:
        job = _dft_job(db, user, job_id)
        try:
            qrec = KW.dft_run_info(db, user, job.id)["recipe"]
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        arr = _dft_arrays(db, user, job)
        efermi = float(arr["meta"].get("efermi") or 0.0)
        bands = [{"energies": arr["E"][k] + efermi, "efermi": efermi} for k in ("up", "down") if k in arr["E"]]
    else:
        src = (norm.get("source") or {}).get("qe_recipe")
        if src is not None:
            import prayoga_dft.qe as Q
            try:
                qrec = Q.load_template(src) if isinstance(src, str) else Q.load_recipe(src)
            except (KeyError, ValueError, TypeError) as exc:
                raise HTTPException(422, f"source.qe_recipe: {exc}") from None
    rec = KW.with_dft_spin(rec, qrec)
    norm, _ = W.normalize(rec)
    st = _structure_of(qrec) if qrec is not None else None
    lim = KW.wannier_limits(limits)
    issues = W.check_recipe(rec, structure=st, bands=bands[0] if bands else None, limits=lim)
    if norm.get("postw90") and qrec is not None:          # .sHu / .sIu / .uHu need norm-conserving pseudopotentials
        from prayoga_wannier.runner import postw90_pseudo_issues
        from ..products import dft as KQ
        issues = postw90_pseudo_issues(norm, qrec, KQ.get_library()) + issues
    for b in bands[1:]:
        issues += [i for i in W.check_recipe(rec, structure=st, bands=b, limits=lim) if i.level == "error"
                   and i.to_dict() not in [j.to_dict() for j in issues]]
    out = {"issues": [i.to_dict() for i in issues], "ok": not any(i.level == "error" for i in issues),
           "num_wann": None, "num_bands": None, "kpoints": int(np.prod(norm["mesh"])) if norm.get("mesh") else None,
           "efermi_eV": efermi if job_id else None, "dft_run": job_id, "win": None,
           "yaml": W.dump_recipe(body.recipe)}
    if qrec is not None and out["ok"]:                     # where it runs and how long: the queue, the steps
        from ..products import dft as KQ
        forced = None
        if body.queue not in (None, "auto"):
            if body.queue not in KQ.QUEUE_CHOICES:
                raise HTTPException(422, f"queue: one of {', '.join(KQ.QUEUE_CHOICES)}")
            if KQ.queue_choice_allowed(user, limits):
                forced = KQ.QUEUE_CHOICES[body.queue]
        lane = KW.wannier_lane(rec, qrec, KQ.get_library(), from_run=bool(job_id), queue=forced)
        out["lane"] = {k: lane.get(k) for k in ("queue", "label", "nprocs", "seconds", "steps", "pools", "memory_mb")}
        out["lane"]["chosen"] = forced is not None
        cal = KQ.time_calibration(db, lane["queue"], kinds=("wannier.qe",))
        if cal and lane.get("seconds"):
            out["lane"].update(calibration=cal, seconds_model=lane["seconds"],
                               seconds=round(lane["seconds"] * cal["factor"], 1))
        if lane.get("refused"):
            out["issues"].append({"level": "error", "code": "queue.small_memory", "where": "queue",
                                  "message": lane["refused"]})
            out["ok"] = False
    if st is not None:
        nw = resolve_num_wann(norm, st["species"])
        out["num_wann"] = nw
        out["num_bands"] = norm["num_bands"] if norm.get("num_bands") is not None else nw
        if out["ok"]:
            try:
                win = write_win(norm, st, efermi=efermi, path=qe_path(qrec), num_wann=nw)
                out["win"] = win[:WIN_PREVIEW_MAX]
            except Exception as exc:  # noqa: BLE001
                out["issues"].append({"level": "warning", "code": "win.preview", "where": "",
                                      "message": f"the .win could not be written: {exc}"})
    return out


class ParseIn(BaseModel):
    text: str
    fmt: Optional[str] = None                  # "yaml" | "json" | None (guessed)
    dft_run: Optional[str] = None              # the DFT run chosen on the page: the source when the text has none


@router.post("/parse")
def parse(body: ParseIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A Wannier recipe file's text (YAML or JSON, as uploaded or edited on the page) -> the recipe, and it as YAML.
    The page runs from one of the user's DFT runs: a recipe whose source is not a DFT run (a Quantum ESPRESSO recipe,
    a ready-made one, or none) takes ``dft_run`` as its source, and the notes say so."""
    import prayoga_wannier as W
    _limits(db, user)
    if len(body.text) > KW.RECIPE_MAX_BYTES:
        raise HTTPException(422, "The recipe is too large.")
    if body.fmt not in (None, "yaml", "json"):
        raise HTTPException(422, "fmt is yaml or json")
    try:
        recipe = W.load_recipe(body.text, body.fmt)
    except Exception as exc:  # noqa: BLE001 - YAML / JSON syntax errors of any kind
        raise HTTPException(422, f"Not a readable recipe: {exc}") from None
    if not isinstance(recipe, dict):
        raise HTTPException(422, "A Wannier recipe is a mapping (key: value).")
    notes = []
    src = recipe.get("source")
    if not (isinstance(src, dict) and src.get("dft_run")) and body.dft_run:
        if src:
            notes.append(f"source: {', '.join(src) if isinstance(src, dict) else src} is replaced by the DFT run chosen "
                         "in step 1 (this page runs from one of your DFT runs).")
        recipe["source"] = {"dft_run": body.dft_run}
    return {"recipe": recipe, "yaml": W.dump_recipe(recipe), "notes": notes}


class WindowsIn(BaseModel):
    dft_run: str
    projections: Dict[str, Any]
    project_id: Optional[str] = None


@router.post("/windows")
def windows(body: WindowsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Windows suggested from the DFT run's bands and how much each state is made of the chosen orbitals: the outer
    window spans the states with projectability above 0.1, the frozen window stops below the first state under 0.9.
    Also the projectability itself along the path (for the page's band plot)."""
    import prayoga_wannier as W
    _limits(db, user, body.project_id)
    job = _dft_job(db, user, body.dft_run)
    arr = _dft_arrays(db, user, job)
    projections = {str(k): (v if isinstance(v, list) else [v]) for k, v in body.projections.items()}
    r = job.result or {}
    out = {"dft_run": job.id, "efermi_eV": arr["meta"].get("efermi"), "channels": {},
           "x": r.get("x"), "ticks": r.get("ticks"), "tick_labels": r.get("tick_labels")}
    sugg = []
    for spin in ("up", "down"):
        if spin not in arr["E"] or (spin == "down" and "down" not in arr["P"]):
            continue
        E, Pw = arr["E"][spin], _projectability(arr, spin, projections)
        s = W.suggest_windows(E, Pw, 0.0)
        out["channels"][spin] = {"windows": s, "projectability": np.round(Pw.T, 3).tolist(),
                                 "energies": np.round(E.T, 4).tolist(),
                                 "count": float(np.round(Pw.sum(axis=1).mean(), 2))}
        if s:
            sugg.append(s)
    if not sugg:
        out["windows"] = None
        out["message"] = "No band of the DFT run carries these orbitals (projectability above 0.1)."
        return out
    # both spin channels: the outer window covering both, the frozen one inside both
    w = {"outer": [min(s["outer"][0] for s in sugg), max(s["outer"][1] for s in sugg)]}
    fr = [s["frozen"] for s in sugg if "frozen" in s]
    if len(fr) == len(sugg):
        w["frozen"] = [max(f[0] for f in fr), min(f[1] for f in fr)]
        if w["frozen"][1] <= w["frozen"][0]:
            del w["frozen"]
    out["windows"] = w
    return out


# == finished runs ===================================================================================================
def _own_job(db: Session, user: User, job_id: str) -> Job:
    job = db.get(Job, str(job_id))
    if job is None or not A.can(db, user, job, "view") or not job.kind.startswith("wannier."):
        raise HTTPException(404, "Wannier run not found.")
    return job


def _json_file(db: Session, user: User, fid: Optional[str]) -> Optional[dict]:
    f = db.get(StoredFile, fid) if fid else None
    if f is None or not A.can(db, user, f, "view") or f.status != "ready":
        return None
    return json.loads(get_storage().get_bytes(f.key))


def _item(job: Job, project: Optional[Project] = None) -> dict:
    r = job.result or {}
    q = r.get("quality") or {}
    first = (r.get("seeds") or [None])[0]
    qs = q.get(first) or {}
    return {"job_id": job.id, "kind": job.kind, "status": job.status, "route": r.get("route"),
            "seed": r.get("seed"), "spin": r.get("spin"), "num_wann": r.get("num_wann") or r.get("num_orbitals"),
            "project_id": job.project_id, "project_name": project.name if project else None,
            "created_at": job.created_at.isoformat() if job.created_at else None,
            "error": (job.error or "")[:300] or None,
            "omega": {s: (v.get("spreads") or {}).get("Total") for s, v in q.items()} or None,
            "band_error_max": (qs.get("band_error_path") or qs.get("band_error_mesh") or {}).get("max"),
            "converged": r.get("converged"), "warnings": len(r.get("warnings") or []),
            "model_file": r.get("model_file"), "bands_file": r.get("bands_file"),
            "zip_file": (r.get("files") or {}).get("wannier_run.zip"), "dft_run": r.get("dft_run"),
            "restarted_from": r.get("restarted_from"), "from_run": r.get("from_run"),
            "efermi_eV": r.get("efermi_eV"),
            "imported": ({"sources": [{"name": s.get("name"), "sha256": s.get("sha256"), "bytes": s.get("bytes")}
                                      for s in (r["imported"].get("sources") or [])],
                          "date": r["imported"].get("date"), "warnings": r["imported"].get("warnings") or [],
                          "band_max_meV": (r["imported"].get("band_check") or {}).get("max_meV"),
                          "override": bool(r["imported"].get("override"))} if r.get("imported") else None)}


IMPORT_PROJECT = "Imported Wannier runs"
EXPORT_TTL_S = 900                       # an export link works this long (the download itself may take longer)


@router.get("/import/server-files")
def import_server_files(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Administrators: the zips in the server's import folder (local installs; PRAYOGA_IMPORT_DIR), to import without
    uploading. Others: an empty list."""
    _limits(db, user)
    if not user.is_admin:
        return {"enabled": False, "files": []}
    return {"enabled": bool(get_settings().import_dir), "files": KW.import_dir_files()}


@router.post("/runs/{job_id}/export-link")
def export_link(job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A short-lived link to the one-file "Export for another server" of a finished run: the browser downloads it
    straight to disk (no copy in the page's memory); the server streams the zip while it makes it, nothing is stored."""
    import time
    import jwt
    _limits(db, user)
    job = _finished(db, user, job_id)
    r = job.result or {}
    if not (r.get("files") or {}).get("wannier_run.zip") or not (r.get("postw90") or {}).get("file"):
        raise HTTPException(422, "This run has no postw90 files to export (they come with the recipe's postw90: "
                                 "keep_files; Results: \"Files for postw90\" makes them for a finished run).")
    token = jwt.encode({"typ": "wannier-export", "job": job.id, "uid": user.id, "exp": int(time.time()) + EXPORT_TTL_S},
                       get_settings().secret_key, algorithm="HS256")
    return {"url": f"/api/wannier/export/{token}", "filename": f"{r.get('seed') or 'wannier'}_wannier_export.zip"}


@router.get("/export/{token}")
def export_download(token: str, db: Session = Depends(get_db)):
    """The export itself (the link of export-link): the run zip's files, the DFT run's recipe and SCF output, the
    postw90 zip stored as it is, export.json."""
    import datetime
    import jwt
    from fastapi.responses import StreamingResponse
    from starlette.background import BackgroundTask
    from prayoga_wannier import importer as IM
    from .. import __version__
    try:
        data = jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(403, "This export link is not valid any more: ask for a new one.") from None
    job = db.get(Job, str(data.get("job"))) if data.get("typ") == "wannier-export" else None
    holder = db.get(User, data.get("uid")) if isinstance(data.get("uid"), int) else None
    if job is None or not A.can(db, holder, job, "export") or job.status != "succeeded":
        raise HTTPException(404, "Run not found.")
    r, p = job.result or {}, job.params or {}
    st = get_storage()

    def ready(fid):
        f = db.get(StoredFile, fid) if fid else None
        return f if f is not None and A.can(db, holder, f, "download") and f.status == "ready" else None
    run_zip, p90 = ready((r.get("files") or {}).get("wannier_run.zip")), ready((r.get("postw90") or {}).get("file"))
    if run_zip is None or p90 is None:
        raise HTTPException(404, "The run's zip or its postw90 files are no longer kept.")
    fd, tmp = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    st.download_to(run_zip.key, tmp)
    rec = p.get("recipe") or {}
    qe = (p.get("_dft") or {}).get("recipe") or (rec.get("source") or {}).get("qe_recipe")
    extra = {}
    scf = ready((((p.get("_dft") or {}).get("files")) or {}).get("qe_scf.out"))
    if scf is not None and (scf.size or 0) < 50_000_000:
        extra["qe_scf.out"] = st.get_bytes(scf.key)
    seed = r.get("seed") or "wannier"
    info = {"seed": seed, "job": job.id, "exported": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
            .isoformat(), "prayoga_server": __version__, "postw90_bytes": int(p90.size or 0)}
    fh = st.open(p90.key)

    def body():
        try:
            yield from IM.export_stream(run_zip=tmp, postw90=fh, postw90_name=p90.name, qe_recipe=qe, extra=extra,
                                        info=info)
        finally:
            fh.close()
    return StreamingResponse(body(), media_type="application/zip", background=BackgroundTask(os.remove, tmp),
                             headers={"Content-Disposition": f'attachment; filename="{seed}_wannier_export.zip"'})


@router.post("/import/project")
def import_project(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The Wannier project imports go to (made the first time): upload the files there, then a wannier.import job."""
    from ..models import audit
    from ..quotas import check_new_project
    limits = _limits(db, user)
    require(limits, "wannier.import")              # a LimitError: the app's handler answers 403 with the limit
    p = db.query(Project).filter(Project.owner_id == user.id, Project.product == "wannier",
                                 Project.name == IMPORT_PROJECT).order_by(Project.created_at).first()
    if p is None:
        check_new_project(db, user)
        p = A.new_project(db, user, name=IMPORT_PROJECT, product="wannier", settings={"imports": True})
        db.flush()
        audit(db, user.id, "project.created", p.id, name=p.name, imports=True)
        db.commit()
    return {"id": p.id, "name": p.name, "product": p.product}


@router.get("/runs")
def runs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The user's finished Wannier models, newest first (NEGF Transport and Properties pick their model here)."""
    _limits(db, user)
    jobs = db.query(Job).filter(Job.project_id.in_(A.visible_project_ids(db, user)), Job.kind.like("wannier.%"),
                                Job.status == "succeeded").order_by(Job.created_at.desc()).limit(RUNS_MAX).all()
    projects = {p.id: p for p in A.visible_projects(db, user).all()}
    return [_item(j, projects.get(j.project_id)) for j in jobs if (j.result or {}).get("model_file")]


@router.get("/projects/{project_id}/runs")
def project_runs(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A Wannier project's runs (all states), newest first."""
    _limits(db, user)
    p = A.project_for(db, user, project_id, "view")
    if p.product != "wannier":
        raise HTTPException(422, "Runs belong to Wannier projects.")
    jobs = db.query(Job).filter(Job.project_id == p.id, Job.kind.like("wannier.%")) \
        .order_by(Job.created_at.desc()).limit(RUNS_MAX).all()
    return [_item(j, p) for j in jobs]


def _finished(db: Session, user: User, job_id: str) -> Job:
    job = _own_job(db, user, job_id)
    if job.status != "succeeded":
        raise HTTPException(422, f"This run has not finished (it is {job.status}).")
    return job


def _structure_from_wout(db: Session, user: User, fid: Optional[str]) -> Optional[dict]:
    """{lattice, species, cart} (Å) of a run from its .wout (for the centres in the lattice view)."""
    f = db.get(StoredFile, fid) if fid else None
    if f is None or not A.can(db, user, f, "view") or f.status != "ready" or (f.size or 0) > 50_000_000:
        return None
    from prayoga_tb.wannier90 import parse_wout
    try:
        g = parse_wout(get_storage().get_bytes(f.key).decode("utf-8", "replace"))
    except (ValueError, KeyError):
        return None
    return {"lattice": np.asarray(g["lattice"], float).round(6).tolist(), "species": list(g["species"]),
            "cart": np.asarray(g["cart"], float).round(6).tolist()}


@router.get("/runs/{job_id}/report")
def report(job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The quality report of each spin channel: spreads (each function, Ω and its parts, Å²), the centres (Å) and
    their distance to the nearest atom, the decay of the hoppings (largest |H(R)| against |R|), the band errors,
    convergence and the warnings."""
    _limits(db, user)
    job = _finished(db, user, job_id)
    r = job.result or {}
    s = _json_file(db, user, r.get("summary_file"))
    if s is None:
        raise HTTPException(404, "This run has no report (a model-only run, or its files are no longer kept).")
    channels = {}
    for seed in s.get("seeds") or []:
        q = (s.get("quality") or {}).get(seed) or {}
        w = (s.get("wout") or {}).get(seed) or {}
        bohr = 0.529177210903 if w.get("length_unit") == "Bohr" else 1.0
        loc = q.get("locality") or {}
        def thin(rows, keys, n=400):                   # the iteration histories, at most n points each
            step = max(1, len(rows) // n)
            out = [[r.get(k) for k in keys] for r in rows[::step]]
            if rows and (len(rows) - 1) % step:
                out.append([rows[-1].get(k) for k in keys])
            return out
        channels[seed] = {
            "history": {name: [[x[0], x[1] * bohr ** 2 if x[1] is not None else None]
                               for x in thin(w.get(name) or [], ("iter", key))]          # Å²
                        for name, key in (("disentanglement", "omega_i"), ("localisation", "omega"))},
            "structure": _structure_from_wout(db, user, (r.get("files") or {}).get(f"{seed}.wout")),
            "spreads": q.get("spreads"),
            "centres": [[c * bohr for c in f.get("centre", [])] for f in w.get("wannier", [])],
            "centre_offsets": q.get("centre_offsets"), "shortest_bond": q.get("shortest_bond"),
            "decay": {"distance": loc.get("distance"), "max_hopping": loc.get("max_hopping"),
                      "cutoff": loc.get("cutoff"), "range_for_cutoff": loc.get("range_for_cutoff"),
                      "edge_hopping": loc.get("edge_hopping")},
            "imag_fraction": loc.get("imag_fraction"),
            "band_error_path": q.get("band_error_path"), "band_error_mesh": q.get("band_error_mesh"),
            "spin_degeneracy": q.get("spin_degeneracy"),
            "converged": q.get("converged"), "warnings": q.get("warnings"), "thresholds": q.get("thresholds")}
    return {**_item(job), "wannier90_version": s.get("wannier90_version"), "times_s": s.get("times_s"),
            "total_s": s.get("total_s"), "notes": r.get("notes") or [], "all_warnings": r.get("warnings") or [],
            "issues": s.get("issues") or [], "channels": channels, "files": r.get("files") or {},
            "density_reused": r.get("density_reused"), "versions": r.get("versions") or s.get("versions"),
            "postw90": r.get("postw90"), "postw90_of": r.get("postw90_of")}


@router.get("/runs/{job_id}/bands")
def bands(job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The band plot: the model's bands along the DFT run's path next to the DFT bands (E - E_F, eV; per band a
    list along the path; x in 1/Å with the path's ticks). Route A and its restarts; route B has no DFT path."""
    _limits(db, user)
    job = _finished(db, user, job_id)
    r = job.result or {}
    p = _json_file(db, user, r.get("bands_file"))
    if p is None:
        raise HTTPException(404, "This run has no band plot (route B gives no DFT path: the report has the band error "
                                 "on the mesh).")
    return p


class ContinueIn(BaseModel):
    target: str                                    # "negf" | "properties"
    name: Optional[str] = None


@router.post("/runs/{job_id}/continue", status_code=201)
def continue_with_model(job_id: str, body: ContinueIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """"Use in NEGF Transport" / "Continue in Properties": a new project of that module whose model is a copy of the
    run's model file (a ``negf.model`` / ``properties.model`` job is queued)."""
    from ..models import audit
    from ..quotas import check_new_project
    from . import serialize as S
    from .jobs import JobIn, submit_job
    if body.target not in ("negf", "properties"):
        raise HTTPException(422, "target: negf or properties")
    _limits(db, user)
    try:
        require(user_limits(user), f"{body.target}.enabled")
    except LimitError as exc:
        raise HTTPException(403, str(exc)) from None
    job = _finished(db, user, job_id)
    r = job.result or {}
    if not r.get("model_file"):
        raise HTTPException(422, "This run has no model file.")
    source = db.get(Project, job.project_id) if job.project_id else None
    try:
        check_new_project(db, user)
    except LimitError as exc:
        raise HTTPException(403, str(exc)) from None
    what = "transport" if body.target == "negf" else "properties"
    name = (body.name or f"{source.name if source else r.get('seed') or 'Wannier'} - {what}").strip()[:120]
    p = A.new_project(db, user, product=body.target, name=name, settings={})
    audit(db, user.id, "project.created", p.id, name=p.name, from_wannier_run=job.id)
    db.commit()
    model = submit_job(JobIn(kind=f"{body.target}.model", project_id=p.id,
                             params={"model_file": r["model_file"], "copy": True, "wannier_run": job.id}), user, db)
    mem: Dict[str, Any] = {"model_job": model["id"],
                           "source": {"kind": "wannier", "name": r.get("seed") or "wannier", "spin": r.get("spin") or "none"},
                           "wannier_run": job.id}
    if body.target == "properties":
        mem.update(family="electronic", calculator="electronic.bands")
    p = db.get(Project, p.id)
    p.settings = {body.target: mem}
    db.commit()
    return S.project(p)
