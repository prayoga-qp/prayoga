# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Quantum Materials (SKFitter): the desktop's forms, and the plots drawn from the cached DFT data."""
from __future__ import annotations

import os
import tempfile
from functools import lru_cache
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import access as A
from .. import examples as EX
from ..auth import current_user
from ..db import get_db
from ..entitlements import LimitError, require, user_limits
from ..models import Job, Project, StoredFile, User
from ..products import skfitter as K
from ..storage import get_storage

router = APIRouter(prefix="/skfitter", tags=["skfitter"])
DFT_KINDS = ("skfitter.dft", "skfitter.qe", "dft.qe", "dft.example")   # jobs whose result is DFT data (bands, ...)
PARAM_FILE_MAX = 5 * 1024 * 1024


@lru_cache(maxsize=1)
def _forms() -> dict:
    return K.forms()


@router.get("/forms")
def forms(user: User = Depends(current_user)):
    """DFT codes and their files, orbital choices and presets, the default set-up and optimiser settings."""
    return _forms()


def _own_file(db: Session, user: User, file_id: str, max_bytes: Optional[int] = None) -> StoredFile:
    f = db.get(StoredFile, file_id)
    if f is None or not A.can(db, user, f, "view") or f.status != "ready":
        raise HTTPException(404, "File not found.")
    if max_bytes is not None and (f.size or 0) > max_bytes:
        raise HTTPException(422, f"'{f.name}' is too large ({f.size / 1e6:.1f} MB).")
    return f


def _dft(db: Session, user: User, job_id: str) -> dict:
    """The DFT data read by one of the user's ``skfitter.dft`` jobs, or made by a DFT run (``dft.qe``; the DFT module
    shows its bands and lattice with these views too). Kept in memory for the next plots."""
    job = db.get(Job, job_id)
    if job is None or not A.can(db, user, job, "view") or job.kind not in DFT_KINDS:
        raise HTTPException(404, "DFT data not found - read the DFT files first.")
    require(user_limits(user), "dft.enabled" if job.product == "dft" else "skfitter.enabled")
    if job.status != "succeeded" or not job.result:
        raise HTTPException(409, "The DFT data is not ready yet.")
    result = job.result
    cache = _own_file(db, user, result["dft"]["cache_file"])

    def load():
        with tempfile.TemporaryDirectory(prefix="prayoga-dft-") as tmp:
            path = os.path.join(tmp, "dft_cache.npz")
            get_storage().download_to(cache.key, path)
            return K.dft_from_cache(path, result)
    return K.cached_dft(cache.id, load)


class BandsIn(BaseModel):
    job_id: str
    color_by: str = "family"
    atoms: str = "All"
    orbital: str = "s"
    emin: float = -6.0
    emax: float = 6.0
    spin_view: str = "side"


@router.post("/bands")
def bands(body: BandsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The desktop's DFT band plot (coloured by orbital family, element or one orbital), as line segments."""
    if body.color_by not in ("family", "element", "orbital", "none"):
        raise HTTPException(422, "color_by: family, element, orbital or none")
    if body.spin_view not in ("side", "overlay", "up", "down"):
        raise HTTPException(422, "spin_view: side, overlay, up or down")
    if not body.emin < body.emax:
        raise HTTPException(422, "E min must be below E max.")
    dft = _dft(db, user, body.job_id)
    return K.band_view(dft, body.color_by, body.atoms, body.orbital, (body.emin, body.emax), body.spin_view)


def _job_limits(db: Session, user: User, job_id: str) -> dict:
    """The limits for work in the project of one of the user's jobs (an example may run with Advanced resources)."""
    job = db.get(Job, job_id)
    project = db.get(Project, job.project_id) if job is not None and job.project_id else None
    return EX.project_limits(db, user, project)


class SetupIn(BaseModel):
    job_id: str
    cfg: Dict[str, Any]
    opts: Optional[Dict[str, Any]] = None


@router.post("/setup")
def setup(body: SetupIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The live part of the set-up screen: orbital conflicts, basis size, the fitted band window (and its plot), and
    the optimiser settings checked against the plan."""
    dft = _dft(db, user, body.job_id)
    cfg = K.normalize_cfg(body.cfg, dft["meta"]["elements"], len(dft["meta"]["sites"]))
    out = K.setup_view(dft, cfg)
    out["limit"], out["opts_error"] = None, ""
    limits = _job_limits(db, user, body.job_id)
    out["size_limit"] = K.check_material_or_none(dft["meta"], limits, cfg)
    if body.opts is not None:
        try:
            K.check_spin_weight(cfg, K.check_fit_options(body.opts, limits))
        except LimitError as exc:
            out["limit"] = exc.as_dict()
        except ValueError as exc:
            out["opts_error"] = str(exc)
    return out


class CharacterIn(BaseModel):
    job_id: str
    cfg: Dict[str, Any]
    point: Optional[str] = None                  # a high-symmetry point of the DFT path (its label)
    k: Optional[List[float]] = None              # or a k-point (fractional): the nearest path k-point is used


@router.post("/character")
def character(body: CharacterIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Orbital character (DFT projections by element and orbital family) of the bands selected for the fit, at a
    high-symmetry point or at the path k-point nearest to a given k."""
    if body.k is not None and (len(body.k) != 3 or not all(abs(float(c)) < 100 for c in body.k)):
        raise HTTPException(422, "k: three fractional coordinates (kx, ky, kz)")
    dft = _dft(db, user, body.job_id)
    cfg = K.normalize_cfg(body.cfg, dft["meta"]["elements"], len(dft["meta"]["sites"]))
    return K.character_view(dft, cfg, body.point, body.k)


class ParamFileIn(BaseModel):
    file_id: str
    model_job_id: Optional[str] = None       # the built model: a fit saved by the old engine is converted on it


def _model_fitter(db: Session, user: User, job_id: str, workdir: str):
    """The fitter of one of the user's built models (``skfitter.model`` job), rebuilt in ``workdir`` from its DFT
    files and DFT cache - for converting a saved fit with the old engine's parameter names."""
    job = db.get(Job, job_id)
    if job is None or not A.can(db, user, job, "view") or job.kind != "skfitter.model" or job.status != "succeeded":
        return None
    p = job.params or {}
    dft = p.get("dft") or {}
    J = K._J()
    names = {**J.PROJECT_FILES[dft.get("code", "vasp")], **K.EXTRA_FILES.get(dft.get("code", "vasp"), {})}
    wanted = {names[r]: fid for r, fid in (dft.get("files") or {}).items() if r in names}
    if dft.get("cache_file"):
        wanted[K.CACHE_NAME] = dft["cache_file"]
    project_dir = os.path.join(workdir, "project")
    os.makedirs(project_dir, exist_ok=True)
    for name, fid in wanted.items():
        dst = os.path.join(project_dir, name)
        get_storage().download_to(_own_file(db, user, fid).key, dst)
        if name != K.CACHE_NAME:
            os.utime(dst, ns=(K.FILE_TIME_NS, K.FILE_TIME_NS))
    return K.fitter_from_files(project_dir, p.get("cfg") or (job.result or {}).get("cfg"))


@router.post("/paramfile")
def param_file(body: ParamFileIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The parameters stored in a saved fit file (for "Starting values from a saved fit"). A fit saved by PRAYOGA's
    old engine is converted to the model's parameter names when ``model_job_id`` names the built model."""
    f = _own_file(db, user, body.file_id, PARAM_FILE_MAX)
    with tempfile.TemporaryDirectory(prefix="prayoga-params-") as tmp:
        path = os.path.join(tmp, os.path.basename(f.name) or "params.txt")
        get_storage().download_to(f.key, path)
        fitter_of = (lambda: _model_fitter(db, user, body.model_job_id, tmp)) if body.model_job_id else None
        model = db.get(Job, body.model_job_id) if body.model_job_id else None
        cfg = ((model.params or {}).get("cfg") or {}) if model is not None and A.can(db, user, model, "view") else {}
        try:            # per-shell / class models: SKFitter's shell_start_from_decay / class_start fill from the file
            return K.read_param_file(path, fitter_of, model_cfg=cfg)
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            return {"ok": False, "error": f"Could not convert the saved fit to this model: {exc}"}


# -- starting values from published parameter sets ----------------------------------------------------------------
def _coverage(d: dict, elements: list) -> dict:
    """Which of ``elements`` a set has values for (on-site; integrals for the DFTB / NRL kinds)."""
    have = set(d.get("elements") or [])
    return {"covered": [e for e in elements if e in have], "missing": [e for e in elements if e not in have]}


def _model_job(db: Session, user: User, job_id: str) -> Job:
    job = db.get(Job, job_id)
    if job is None or not A.can(db, user, job, "view") or job.kind != "skfitter.model":
        raise HTTPException(404, "Model not found - press “Build model” first.")
    if job.status != "succeeded" or not job.result:
        raise HTTPException(409, "The model is not built yet.")
    if not job.result.get("env"):
        raise HTTPException(409, "This model was built before parameter sets were available - press “Build model” again.")
    return job


def _start_values(SP, PS, data: dict, res: dict) -> dict:
    """skfitter.params.starting_values for a built model (``res``: the skfitter.model job's result)."""
    nist = PS.get("nist")
    return SP.starting_values(data, res["env"], res["param_keys"], res.get("initial") or {},
                              res.get("bounds") or {}, nist_atoms=(nist or {}).get("atoms"))


def model_coverage(cov: dict) -> dict:
    """{groups: {group: [taken from the set, of]}, taken, total, percent} of a starting_values coverage."""
    groups = {str(g): [int(v[0]), int(v[1])] for g, v in (cov or {}).items()}
    taken, total = sum(v[0] for v in groups.values()), sum(v[1] for v in groups.values())
    return {"groups": groups, "taken": taken, "total": total,
            "percent": round(100.0 * taken / total, 1) if total else 0.0}


@router.get("/paramsets")
def param_sets(elements: str = "", model_job_id: str = "", user: User = Depends(current_user),
               db: Session = Depends(get_db)):
    """The parameter sets a fit can start from (enabled ones), with how many of the model's elements each covers.
    With ``model_job_id`` (a built model) also ``model_coverage``: how many of the model's parameters (on SKFitter's
    element-pair names) each set gives - the same numbers /startvalues reports when the set is chosen."""
    from .. import paramsets as PS
    import skfitter.params as SP
    els = [e for e in elements.split(",") if e]
    res = _model_job(db, user, model_job_id).result if model_job_id else None
    out = []
    for d in PS.all_sets(enabled_only=True):
        row = {**SP.summary(d), "coverage": _coverage(d, els)}
        if res is not None:
            try:
                row["model_coverage"] = model_coverage(_start_values(SP, PS, d, res)["coverage"])
            except (SP.ParamSetError, KeyError, ValueError) as exc:
                row["model_coverage"] = {"groups": {}, "taken": 0, "total": len(res["param_keys"]), "percent": 0.0,
                                         "error": str(exc)}
        out.append(row)
    return out


class StartValuesIn(BaseModel):
    model_job_id: str
    set_id: str


@router.post("/startvalues")
def start_values(body: StartValuesIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Starting values and bounds for a built model from a parameter set: {initial, bounds, source, shift, notes,
    coverage, citation}; parameters the set has nothing for keep the defaults of the model."""
    from .. import paramsets as PS
    import skfitter.params as SP
    require(user_limits(user), "skfitter.enabled")
    res = _model_job(db, user, body.model_job_id).result
    data = PS.get(body.set_id)
    if data is None or not data.get("enabled", True):
        raise HTTPException(404, "Parameter set not found.")
    try:
        out = _start_values(SP, PS, data, res)
    except (SP.ParamSetError, KeyError, ValueError) as exc:
        raise HTTPException(422, f"The set cannot be applied to this model: {exc}") from None
    out["model_coverage"] = model_coverage(out.get("coverage"))
    return out


# -- the lattice views: structure (step 1), neighbours (step 2), parameters on the lattice (step 3) ------------------
def _view_limits(limits: dict) -> dict:
    return {k: limits.get(k) for k in K.VIEW_LIMITS}


class StructureIn(BaseModel):
    job_id: str


@router.post("/structure")
def structure(body: StructureIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The cell of the DFT data: lattice, a b c α β γ, space group, sites, element colours, shells and bonds. Over the
    plan's atom limit the numbers are returned without the bonds and ``limit`` says why (the view is not drawn)."""
    import skfitter.structure as S
    dft = _dft(db, user, body.job_id)
    limits = _job_limits(db, user, body.job_id)
    require(limits, "skfitter.structure_view")
    meta = dft["meta"]
    out = S.structure_view(meta, max_shells=int(limits.get("skfitter.max_shells") or 1))
    out["limit"] = K.check_material_or_none(meta, limits)
    if out["limit"]:
        out["bonds"] = []
    out["limits"] = _view_limits(limits)
    return out


class NeighboursIn(BaseModel):
    job_id: str
    cfg: Dict[str, Any]


@router.post("/neighbours")
def neighbours(body: NeighboursIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The bonds a set-up's neighbour shells include (the fitter's neighbour list), per site and shell, with the
    hopping integrals each bond brings in. Over a plan limit: only ``limit``."""
    import skfitter.structure as S
    dft = _dft(db, user, body.job_id)
    limits = _job_limits(db, user, body.job_id)
    require(limits, "skfitter.structure_view")
    meta = dft["meta"]
    cfg = K.normalize_cfg(body.cfg, meta["elements"], len(meta["sites"]))
    lim = K.check_material_or_none(meta, limits, cfg)
    if lim:
        return {"limit": lim, "limits": _view_limits(limits)}
    out = S.neighbour_view(meta, cfg)
    out["limit"], out["limits"] = None, _view_limits(limits)
    return out


class ParamMapIn(BaseModel):
    job_id: str          # the skfitter.dft job
    fit_job_id: str      # a skfitter.fit or skfitter.load job


@router.post("/parammap")
def param_map(body: ParamMapIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The fitted parameters on the lattice: on-site energies, λ and Δ per site; V0, η and V(r) per bond."""
    import skfitter.structure as S
    dft = _dft(db, user, body.job_id)
    limits = _job_limits(db, user, body.job_id)
    require(limits, "skfitter.structure_view")
    fit = db.get(Job, body.fit_job_id)
    if fit is None or not A.can(db, user, fit, "view") or fit.kind not in ("skfitter.fit", "skfitter.load"):
        raise HTTPException(404, "Fit not found.")
    if fit.status != "succeeded" or not fit.result:
        raise HTTPException(409, "The fit is not finished.")
    meta = dft["meta"]
    cfg = K.normalize_cfg((fit.result or {}).get("cfg") or (fit.params or {}).get("cfg") or {}, meta["elements"],
                          len(meta["sites"]))
    lim = K.check_material_or_none(meta, limits, cfg)
    if lim:
        return {"limit": lim, "limits": _view_limits(limits)}
    out = S.param_map(meta, cfg, fit.result.get("params") or {})
    out["limit"], out["limits"] = None, _view_limits(limits)
    return out


class ImportDftIn(BaseModel):
    project_id: str
    job_id: str


@router.post("/import_dft")
def import_dft(body: ImportDftIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """"Import from a DFT project": copies of a DFT run's files in this SKFitter project, as uploaded Quantum ESPRESSO
    files - {"code": "espresso", "files": {role: file id}, "seed"}; the page then reads them (``skfitter.dft``)."""
    from ..products import dft as KD
    from .dft import own_run
    require(user_limits(user), "skfitter.enabled")
    project = db.get(Project, body.project_id)
    if project is None or not A.can(db, user, project, "upload") or project.product != "skfitter":
        raise HTTPException(404, "Project not found.")
    job = own_run(db, user, body.job_id)
    try:
        out = KD.copy_run_files(db, user, job, project)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return out


# -- SKFitter recipes (prayoga-skfitter-recipe): check one against this project's DFT run, and the recipe of a fit ----
class RecipeCheckIn(BaseModel):
    dft_job_id: str                              # the project's DFT data (the skfitter.dft job of step 1)
    recipe: Any                                  # YAML / JSON text or an object; with toml: a skfitter.toml's text
    toml: bool = False


RECIPE_MAX_BYTES = 2 * 1024 * 1024


def _as_project_source(rec: dict, code: str, notes: list) -> dict:
    """A recipe that names DFT files (one made on the command line, a skfitter.toml) runs here on this project's DFT
    run: its source becomes {project: true} (the off-path weights and the spin texture kept)."""
    src = rec.get("source")
    if not isinstance(src, dict) or src.get("project") or not src.get("files"):
        return rec
    new: Dict[str, Any] = {"project": True, "code": src.get("code", "espresso")}
    if isinstance(src.get("extra"), dict):
        new["extra"] = {k: src["extra"][k] for k in ("weight", "holdout", "seed") if k in src["extra"]}
    if src.get("spin"):
        new["spin"] = True
    names = ", ".join(f"{k}: {v}" for k, v in src["files"].items())
    notes.append(f"The recipe names DFT files ({names}); this project's DFT run is used instead.")
    return {**rec, "source": new}


@router.post("/recipes/check")
def recipe_check(body: RecipeCheckIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Check an SKFitter recipe (or a skfitter.toml, converted: [dft] is not used) against this project's DFT run and
    the plan: {ok, issues (errors first), notes, recipe (normalized), text (as YAML), sha256, setup {cfg, opts, start,
    seed}} - the set-up the web form shows and the fit job runs (``skfitter.fit`` with ``recipe``)."""
    import json as _json
    from ..entitlements import at_most
    from prayoga_sk import recipe as R
    if len(body.recipe if isinstance(body.recipe, str) else _json.dumps(body.recipe, default=str)) > RECIPE_MAX_BYTES:
        raise HTTPException(422, "The recipe is too large.")
    dft = _dft(db, user, body.dft_job_id)
    meta = dft["meta"]
    djob = db.get(Job, body.dft_job_id)
    code = ((djob.result or {}).get("dft") or {}).get("code") or ((djob.params or {}).get("dft") or {}).get("code")
    roles = ((djob.result or {}).get("dft") or {}).get("files") or {}
    notes: list = []
    try:
        if body.toml:
            rec, notes = R.from_toml(str(body.recipe), keep_dft=False)
        else:
            rec = R.load_recipe(body.recipe)
    except Exception as exc:  # noqa: BLE001 - YAML, JSON and TOML errors alike
        return {"ok": False, "issues": [{"level": "error", "code": "recipe.read", "where": "",
                                         "message": f"cannot read the recipe: {exc}"}], "notes": notes,
                "recipe": None, "text": None, "sha256": None, "setup": None}
    rec = _as_project_source(rec, code, notes)
    if isinstance(rec.get("source"), dict) and rec["source"].get("project") and code and "code" not in rec["source"]:
        rec = {**rec, "source": {**rec["source"], "code": code}}
    issues = R.check_recipe(rec, elements=meta["elements"], n_sites=len(meta["sites"]),
                            project_files={r: True for r, f in roles.items() if f})
    out_issues = [i.to_dict() for i in issues]
    src_code = (rec.get("source") or {}).get("code") if isinstance(rec.get("source"), dict) else None
    if code and src_code and src_code != code:
        out_issues.insert(0, {"level": "error", "code": "source.code", "where": "source.code",
                              "message": f"the recipe is for {src_code} data; this project's DFT run is {code}"})
    norm = setup = None
    if not any(i["level"] == "error" for i in out_issues):
        norm = R.normalize(rec)
        cfg, opts = R.engine_setup(norm, meta["elements"], len(meta["sites"]))
        limits = _job_limits(db, user, body.dft_job_id)
        try:
            K.check_material(meta, limits, cfg)
            at_most(limits, "skfitter.max_shells", cfg["n_neighbors"])
            opts = K.check_fit_options(opts, limits)
        except LimitError as exc:
            out_issues.insert(0, {"level": "error", "code": "limit", "where": "fit" if "ls" in str(exc) else "model",
                                  "message": str(exc), "limit": exc.as_dict()})
        except ValueError as exc:
            out_issues.insert(0, {"level": "error", "code": "recipe.setup", "where": "model", "message": str(exc)})
        setup = {"cfg": cfg, "opts": opts, "start": norm["start"], "seed": norm["seed"]}
    ok = not any(i["level"] == "error" for i in out_issues)
    return {"ok": ok, "issues": out_issues, "notes": notes, "recipe": norm,
            "text": R.dump_recipe(norm) if norm else None, "sha256": R.recipe_sha256(norm) if norm else None,
            "setup": setup if ok else None}


FIX_WIDTH = 2.1e-6                  # a fixed parameter's bounds (SKFitter's +-1e-6 around the value)


@router.get("/fits/{job_id}/recipe")
def fit_recipe(job_id: str, fmt: str = "yaml", checks: bool = True, user: User = Depends(current_user),
               db: Session = Depends(get_db)):
    """The SKFitter recipe of one of the user's finished fits: the set-up as run, its bounds (fixed parameters as
    fix), the fitted parameters embedded as start.parameters with their SHA-256 (a run of the recipe starts where this
    fit ended), the fitted model's SHA-256 and - ``checks`` - the run recipe's checks (validation ones kept as they
    are, regression ones with this fit's numbers) plus regression checks of this fit's own errors. source is
    this project's DFT run ({project: true}). {recipe, text, filename}."""
    import datetime as _dt
    import json as _json

    from prayoga_sk import recipe as R

    from .. import __version__
    if fmt not in ("yaml", "json"):
        raise HTTPException(422, "fmt: yaml or json")
    job = db.get(Job, job_id)
    if job is None or not A.can(db, user, job, "view") or job.kind not in ("skfitter.fit", "skfitter.load") \
            or job.status != "succeeded" or not job.result:
        raise HTTPException(404, "Fit not found among your finished fits.")
    require(user_limits(user), "skfitter.enabled")
    p, r = job.params or {}, job.result
    if not r.get("param_file"):
        raise HTTPException(422, "This fit has no saved parameters.")
    f = _own_file(db, user, r["param_file"], PARAM_FILE_MAX)
    with tempfile.TemporaryDirectory(prefix="prayoga-recipe-") as tmp:
        path = os.path.join(tmp, os.path.basename(f.name) or "fit.json")
        get_storage().download_to(f.key, path)
        try:
            params_obj = R.read_parameter_file(path)
        except (ValueError, UnicodeDecodeError, _json.JSONDecodeError):
            sk = K._J().get_skfitter()
            values, _, settings = sk.SKFitter.read_param_file(path)
            params_obj = {"parameters": {k: float(v) for k, v in values.items()}, "settings": settings or {}}
    project = db.get(Project, job.project_id) if job.project_id else None
    mem = ((project.settings or {}).get("skfitter") or {}) if project is not None else {}
    recipe = p.get("recipe") or {}
    bounds, fix = {}, {}
    for row in r.get("rows") or []:
        lo, hi = float(row["lo"]), float(row["hi"])
        if hi - lo <= FIX_WIDTH:
            fix[row["key"]] = round((lo + hi) / 2, 9)
        else:
            bounds[row["key"]] = [lo, hi]
    code = (p.get("dft") or {}).get("code", "espresso")
    when = job.finished_at.date().isoformat() if job.finished_at else _dt.datetime.now(_dt.timezone.utc).date().isoformat()
    name = recipe.get("name") or (project.name if project is not None else "SKFitter fit")
    src_text = f"{name}: fit of {when} (PRAYOGA {__version__}, SKFitter {(r.get('engine') or {}).get('version', '?')})"
    rec = R.from_setup(r.get("cfg") or p.get("cfg") or {}, p.get("opts") or {}, name=name,
                       description=recipe.get("description"), seed=r.get("seed") or p.get("seed"),
                       source={"project": True, "code": code},
                       start_set=(recipe.get("start") or {}).get("set") or mem.get("start_set") or "default",
                       bounds=bounds, fix=fix, parameters=params_obj,
                       checks=R.export_checks(recipe.get("checks"), r["report_data"], src_text)
                       if checks and r.get("report_data") else (recipe.get("checks") or None))
    if r.get("model_sha256"):
        rec["model_sha256"] = r["model_sha256"]
    norm = R.normalize(rec)
    seed = norm["seed"]
    return {"recipe": norm, "text": R.dump_recipe(norm, fmt), "filename": f"{seed}_skfitter_recipe.{fmt}"}
