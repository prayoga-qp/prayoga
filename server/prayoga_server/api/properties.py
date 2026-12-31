# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Properties: the calculators (for the generated form), and whether a model qualifies for them and what they cost
against the plan (``POST /properties/check`` loads the model; fast - no k-space work)."""
from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import access as A
from .. import examples as EX
from ..auth import current_user
from ..db import get_db
from ..entitlements import LimitError, require, user_limits
from ..models import Project, StoredFile, User
from ..products import properties as PR

router = APIRouter(prefix="/properties", tags=["properties"])
LIMIT_KEYS = ("properties.enabled", "properties.electronic.enabled", "properties.geometric.enabled",
              "properties.max_kpoints", "properties.max_matrix", "properties.max_sweep_points")


def _limits(db: Session, user: User, project_id: str | None = None) -> dict:
    project = A.project_for(db, user, project_id, "view") if project_id else None   # another's: 404
    limits = EX.project_limits(db, user, project, user_limits(user))
    try:
        require(limits, "properties.enabled")
    except LimitError as exc:
        raise HTTPException(403, str(exc)) from None
    return limits


@router.get("/registry")
def registry(project_id: str | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Families and calculators with their inputs, requirements, formulas and engines, which engines can be used here
    (``engines``: {id: {ok, title, version, message}}), and the plan's Properties limits (a family switched off in the
    plan is marked ``allowed: false``)."""
    limits = _limits(db, user, project_id)
    reg = PR._P().registry()
    if isinstance(reg.get("engines"), dict):
        reg["engines"]["postw90"] = PR.postw90_status()    # on the QE worker, not in this process
    for f in reg["families"]:
        f["allowed"] = bool(limits.get(f"properties.{f['id']}.enabled"))
    reg["limits"] = {k: limits.get(k) for k in LIMIT_KEYS}
    return reg


@router.get("/fits")
def fits(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The saved SKFitter fits a model can be built from (as NEGF Transport's list; ``properties.model`` takes the
    same parameters)."""
    _limits(db, user)
    from .negf import list_fits
    return list_fits(db, user)


@router.get("/textbook")
def textbook(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The textbook models of the Model step's "Textbook model" source: {name: {title, about, params: {name: {label,
    default, unit, min, max, kind}}}} (prayoga_tb.textbook.CATALOGUE)."""
    _limits(db, user)
    from prayoga_tb import textbook as T
    return T.CATALOGUE


class CalcIn(BaseModel):
    calculator: str
    inputs: Dict[str, Any] = {}
    engine: str = "native"


class CheckIn(BaseModel):
    model_file: str
    project_id: str | None = None
    calculations: List[CalcIn] = []


def _load(db: Session, user: User, file_id: str):
    """The model of one of the user's model files (model_files: uploads have the upload limit, models made or imported
    on the server none; a read that would not fit in memory is refused with the numbers; read once, then cached)."""
    from .. import model_files
    f = db.get(StoredFile, file_id)
    if f is None or not A.can(db, user, f, "view") or f.status != "ready":
        raise HTTPException(404, "Model file not found.")
    return model_files.load(f), f.name


@router.post("/check")
def check(body: CheckIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The model in a few numbers, every calculator's issues for it (an "error" issue: it does not qualify), and for
    the given calculations their inputs and cost against the plan."""
    limits = _limits(db, user, body.project_id)
    model, name = _load(db, user, body.model_file)
    P = PR._P()
    from prayoga_negf.jobs import model_summary
    out = {"model": model_summary(model), "name": name, "eligible": P.eligible(model), "calculations": []}
    for c in body.calculations:
        try:
            calc = P.get(c.calculator)
            inputs = calc.check(model, c.inputs)
            PR._check_sweeps(calc.id, inputs, limits)
            engine = PR.check_engine(calc, c.engine)
            v = PR.check_cost(model, calc.id, inputs, limits, engine)
            v["inputs"] = inputs
            v["engine"] = engine
            if not limits.get(f"properties.{calc.family}.enabled"):
                v["refused"] = f"{P.FAMILIES[calc.family]} is not included in your plan."
                v["limit"] = f"properties.{calc.family}.enabled"
        except LimitError as exc:
            v = {"calculator": c.calculator, "refused": str(exc), "limit": exc.key, "issues": [], "cost": None}
        except ValueError as exc:
            v = {"calculator": c.calculator, "refused": str(exc), "issues": [], "cost": None}
        out["calculations"].append(v)
    return out


class ContinueIn(BaseModel):
    fit_job: str


def continue_memory(ex: dict | None, item: dict, model_job: str) -> dict:
    """project.settings.properties of a Properties project made from a fit (the web fills in the defaults): the model
    job, where the model comes from and, for a fit of an illustrative project, the calculations it continues with."""
    mem: Dict[str, Any] = {"model_job": model_job, "family": "geometric", "calculator": "geometric.berry_curvature",
                           "source": {"kind": "fit", "fit_job": item["fit_job"], "project_name": item["project_name"],
                                      "seed": item["seed"]}}
    preset = (ex or {}).get("properties_continue")
    if preset:
        calcs = [{"calculator": c["calculator"], "inputs": dict(c.get("inputs") or {})} for c in preset["calculations"]]
        first = PR._P().get(calcs[0]["calculator"])
        mem.update(family=first.family, calculator=first.id,
                   inputs={c["calculator"]: c["inputs"] for c in reversed(calcs)},
                   preset={"kind": "continue", "example": ex["id"], "name": ex["name"], "what": preset["what"],
                           "calculations": calcs, "counterpart": EX.properties_counterpart(ex["id"]),
                           **({"modifiers": list(preset["modifiers"])} if preset.get("modifiers") else {})})
    return mem


@router.post("/continue")
def continue_from_fit(body: ContinueIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A new Properties project whose model is built from one of the user's fits (a ``properties.model`` job is
    queued). A fit made in the user's copy of an illustrative project continues that example: its suggested
    calculations are filled in and the project keeps the example's Advanced resources (``settings.continued_from``)."""
    from ..models import Job, audit
    from ..quotas import check_new_project
    from .jobs import JobIn, submit_job
    from .negf import FIT_KINDS, _fit_item
    from . import serialize as S
    _limits(db, user)
    job = db.get(Job, body.fit_job)
    source = db.get(Project, job.project_id) if job is not None and job.project_id else None
    if job is None or source is None or not A.can(db, user, source, "view") or job.kind not in FIT_KINDS \
            or job.status != "succeeded":
        raise HTTPException(404, "Fit not found among your saved fits.")
    item = _fit_item(source, job)
    if item is None:
        raise HTTPException(422, "This fit has no saved parameters to build a model from.")
    ex_id = EX.project_example(source)
    ex = EX.get_example(ex_id) if ex_id and source.product == "skfitter" else None
    if ex is not None and (ex.get("product", "skfitter") != "skfitter" or not EX.can_access(db, user, ex_id)):
        ex = None
    try:
        check_new_project(db, user)
    except LimitError as exc:
        raise HTTPException(403, str(exc)) from None
    p = A.new_project(db, user, product="properties", name=f"{source.name} - properties"[:120],
                settings={"continued_from": ex["id"]} if ex else {})
    audit(db, user.id, "project.created", p.id, name=p.name, continued_from=ex["id"] if ex else None)
    db.commit()
    model = submit_job(JobIn(kind="properties.model", project_id=p.id, params=item["model_params"]), user, db)
    p = db.get(Project, p.id)
    p.settings = {**(p.settings or {}), "properties": continue_memory(ex, item, model["id"])}
    db.commit()
    return S.project(p)


# == Properties recipes (prayoga-properties-recipe): check, run (one job per run of same-family calculations, queued
# one after the other), the runs of a project grouped by recipe, and the recipe of a project's finished runs ==========
class RecipeIn(BaseModel):
    project_id: str
    recipe: Any                                   # the recipe: YAML / JSON text, or an object
    model_file: str | None = None                 # the model chosen in the Model step (source model / project)
    only: list[int | str] | None = None           # run: these calculations only (1-based numbers or calculator ids;
    #                                               None: all). The others are "skipped by choice".


def _project(db: Session, user: User, project_id: str, action: str = "view") -> Project:
    p = db.get(Project, project_id)
    if p is None or not A.can(db, user, p, action) or p.product != "properties":
        raise HTTPException(404, "Project not found.")
    return p


def _sha256_of(db: Session, user: User, file_id: str) -> str:
    from .. import model_files
    f = db.get(StoredFile, file_id)
    if f is None or not A.can(db, user, f, "view") or f.status != "ready":
        raise HTTPException(404, "Model file not found.")
    return model_files.sha256(f)


def _recipe_model(db: Session, user: User, src: dict, model_file: str | None) -> tuple:
    """(model file id, warnings) the recipe runs on: a Wannier run's / a model job's model, or the project's model
    (source model / project)."""
    from ..models import Job
    warnings = []
    if src.get("modifiers"):
        raise ValueError("source.modifiers: apply them in the Model step (Modify model), then run the recipe on the "
                         "modified model")
    jid = src.get("wannier_run") or src.get("model_job")
    if jid:
        job = db.get(Job, str(jid))
        fid = (job.result or {}).get("model_file") if job is not None and A.can(db, user, job, "view") \
            and job.status == "succeeded" else None
        if not fid:
            raise ValueError(f"source: {'wannier_run' if src.get('wannier_run') else 'model_job'} {jid} is not a "
                             f"finished run of yours with a model")
        if model_file and model_file != fid:
            warnings.append("The recipe names another model than the one chosen in the Model step: the recipe's is "
                            "used.")
        return fid, warnings
    if not model_file:
        raise ValueError("Choose the model first (Model step).")
    if src.get("model"):
        warnings.append(f"source.model ({src['model']}) names a file on another computer: the project's model is "
                        f"used.")
    if src.get("textbook"):
        warnings.append(f"source.textbook ({src['textbook']['name']}): the project's model is used - make it from "
                        f"that textbook model in the Model step.")
    return model_file, warnings


def _recipe_parts(P, norm: dict, selected=None) -> list:
    """[{family, calculations}] - runs of same-family calculations (of the selected ones: 0-based indices; None: all),
    at most MAX_CALCULATIONS per job."""
    from prayoga_properties.recipe import family_groups
    keep = None if selected is None else set(selected)
    runs: list = []
    for fam, calcs in family_groups(norm):
        items = [{"calculator": c["calculator"], "inputs": c["inputs"], "engine": c["engine"], "index": i,
                  **({"note": c["note"]} if "note" in c else {}), **({"check": c["check"]} if c.get("check") else {})}
                 for i, c in calcs if keep is None or i in keep]
        if not items:
            continue
        if runs and runs[-1][0] == fam:                 # a left-out calculation between two runs of one family
            runs[-1][1].extend(items)
        else:
            runs.append((fam, items))
    parts = []
    for fam, items in runs:
        for k in range(0, len(items), PR.MAX_CALCULATIONS):
            parts.append({"family": fam, "calculations": items[k:k + PR.MAX_CALCULATIONS]})
    return parts


def _recipe_progress(db: Session, user: User, project_id: str) -> dict:
    """What of each recipe has run in a project: {(sha256, model file): {name, count, done: {index: [checks]},
    runs: [recipe ids], skipped_checks: {index: number of checks}}} from the succeeded parts of its recipe runs. The
    same recipe (same SHA-256) on the same model is one recipe, however many runs it took."""
    out: dict = {}
    for rid, g in _recipe_groups(db, user, project_id).items():
        meta = g["meta"]
        fid = meta.get("model_file") or (g["jobs"][-1].params or {}).get("model_file")
        rec = out.setdefault((meta["sha256"], fid), {"name": meta.get("name"), "count": meta["count"], "done": {},
                                                     "runs": [], "skipped_checks": {}})
        rec["runs"].append(rid)
        for sk in meta.get("skipped") or []:
            rec["skipped_checks"][sk["index"]] = sk.get("checks", 0)
        for j in g["jobs"]:
            if j.status != "succeeded":
                continue
            by_index = {((r.get("recipe") or {}).get("index")): r.get("checks") or []
                        for r in ((j.result or {}).get("results") or [])}
            for c in (j.params or {}).get("calculations") or []:
                if isinstance(c.get("index"), int):
                    rec["done"][c["index"]] = by_index.get(c["index"], [])        # the newest run counts
    return out


def _progress_view(sha: str, fid, rec: dict) -> dict:
    done = sorted(rec["done"])
    checks = [c for cs in rec["done"].values() for c in cs]
    return {"sha256": sha, "model_file": fid, "name": rec["name"], "count": rec["count"], "done": done,
            "remaining": [i for i in range(rec["count"]) if i not in rec["done"]],
            "complete": len(done) == rec["count"], "runs": rec["runs"][::-1],
            "checks": {"passed": sum(1 for c in checks if c.get("passed")),
                       "failed": sum(1 for c in checks if not c.get("passed")),
                       "not_run": sum(n for i, n in rec["skipped_checks"].items() if i not in rec["done"])}}


def _recipe_check(db: Session, user: User, body: RecipeIn) -> dict:
    from prayoga_properties import recipe as R
    limits = _limits(db, user, body.project_id)
    _project(db, user, body.project_id)
    try:
        raw = R.load_recipe(body.recipe if isinstance(body.recipe, dict) else str(body.recipe))
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "issues": [{"level": "error", "code": "recipe.parse", "where": "",
                                         "message": f"not a readable recipe: {exc}"}], "recipe": None}
    issues = R.check_recipe(raw, engine_check=PR.engine_usable)
    out = {"ok": False, "issues": [i.to_dict() for i in issues], "recipe": None, "warnings": []}
    if R.errors(issues):
        return out
    norm = R.normalize(raw)
    fid, warnings = _recipe_model(db, user, norm["source"], body.model_file)
    model, name = _load(db, user, fid)
    sha = _sha256_of(db, user, fid)
    issues = R.check_recipe(norm, model=model, model_sha256=sha, engine_check=PR.engine_usable)
    P = PR._P()
    verdicts = []
    for i, c in enumerate(norm["calculations"]):
        calc = P.get(c["calculator"])
        try:
            PR._check_sweeps(calc.id, c["inputs"], limits)
            engine = PR.check_engine(calc, c["engine"])
            v = PR.check_cost(model, calc.id, c["inputs"], limits, engine)
            if not limits.get(f"properties.{calc.family}.enabled"):
                v["refused"] = f"{P.FAMILIES[calc.family]} is not included in your plan."
                v["limit"] = f"properties.{calc.family}.enabled"
        except LimitError as exc:
            v = {"calculator": calc.id, "refused": str(exc), "limit": exc.key, "issues": [], "cost": None}
        except ValueError as exc:
            v = {"calculator": calc.id, "refused": str(exc), "issues": [], "cost": None}
        verdicts.append({**v, "index": i})
    parts = _recipe_parts(P, norm)
    from prayoga_negf.jobs import model_summary
    rsha = R.recipe_sha256(norm)
    prog = _recipe_progress(db, user, body.project_id).get((rsha, fid))
    done = sorted(prog["done"]) if prog else []
    runnable = [v["index"] for v in verdicts if not v.get("refused")]
    out.update(issues=[i.to_dict() for i in issues], recipe=norm, model_file=fid, model_name=name,
               model=model_summary(model), model_sha256=sha, warnings=warnings, calculations=verdicts,
               parts=[{"family": p["family"], "calculations": [c["index"] for c in p["calculations"]]} for p in parts],
               ok=not R.errors(issues) and not any(v.get("refused") for v in verdicts),
               # choosing calculations: those that can run here, those this recipe has run in the project already
               # (same SHA-256, same model), the default choice (runnable, not yet run) and whether any can run
               sha256=rsha, runnable=runnable, done=done,
               default_selection=[i for i in runnable if i not in done],
               can_run=not R.errors(issues) and bool(runnable),
               progress=_progress_view(rsha, fid, prog) if prog else None)
    out["_parts"] = parts
    return out


@router.post("/recipe/check")
def recipe_check(body: RecipeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A recipe checked against the project's model and the plan: its issues (errors first), the full recipe (inputs
    and engines written out), every calculation's cost and verdict, and the jobs it becomes (``parts``)."""
    out = _recipe_check(db, user, body)
    out.pop("_parts", None)
    return out


@router.post("/recipe/run", status_code=201)
def recipe_run(body: RecipeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Queue a recipe (all its calculations, or those ``only`` chooses): its first part now; each later part when the
    one before has succeeded (one job per run of same-family calculations, sharing the recipe's id). The calculations
    left out are recorded as skipped by choice; running them later from the same recipe, on the same model, in the
    same project completes that recipe (/recipe/recipes)."""
    from prayoga_properties import recipe as R
    from ..models import new_id
    from ..products import JOB_KINDS
    from . import serialize as S
    from .jobs import queue_job
    chk = _recipe_check(db, user, body)
    norm = chk.get("recipe")
    try:
        selected = R.select_calculations(norm, body.only) if norm is not None else None
    except ValueError as exc:
        raise HTTPException(422, f"The recipe cannot run: {exc}")
    refused = [v for v in chk.get("calculations") or [] if v.get("refused")]
    errs = [i["message"] for i in chk["issues"] if i["level"] == "error"] + \
        [f"{v['index'] + 1}. {v['calculator']}: {v['refused']}" for v in refused
         if selected is None or v["index"] in selected]
    if errs:
        raise HTTPException(422, "The recipe cannot run: " + "; ".join(errs[:5]) +
                            ("" if body.only is not None or not refused else
                             " - choose the calculations that can run here (only), the others are skipped"))
    P = PR._P()
    parts = _recipe_parts(P, norm, selected)
    why = {v["index"]: v["refused"] for v in refused}
    skipped = [{**sk, "reason": "skipped by choice" + (f" (cannot run here: {why[sk['index']]})"
                                                       if sk["index"] in why else "")}
               for sk in R.skipped_calculations(norm, selected)]
    meta = {"id": new_id()[:16], "name": norm.get("name"), "sha256": R.recipe_sha256(norm),
            "count": len(norm["calculations"]), "part": 1, "parts": len(parts), "remaining": parts[1:],
            "model_file": chk["model_file"], "selected": selected, "skipped": skipped}
    project = _project(db, user, body.project_id, "run")
    job = queue_job(db, user, JOB_KINDS[f"properties.{parts[0]['family']}"], project,
                    {"model_file": chk["model_file"], "calculations": parts[0]["calculations"], "recipe": meta})
    return {"recipe_id": meta["id"], "parts": len(parts), "job": S.job(job), "warnings": chk["warnings"],
            "issues": [i for i in chk["issues"] if i["level"] != "error"], "selected": selected, "skipped": skipped}


STALL_GRACE_S = 120              # a finished part whose next part is not queued after this long: the chain stalled


def _recipe_state(jobs: list, parts: int, now=None) -> tuple:
    """(status, reason, first part not done) of a recipe run from its jobs (several attempts of a part: the newest
    counts). A finished part with no next part queued after STALL_GRACE_S (e.g. the worker restarted between parts)
    is "stopped" too, and can be resumed."""
    from ..db import utcnow
    latest: dict = {}
    for j in jobs:
        latest[int(((j.params or {}).get("recipe") or {}).get("part") or 1)] = j     # jobs come oldest first
    done = {k for k, j in latest.items() if j.status == "succeeded"}
    first = next((k for k in range(1, parts + 1) if k not in done), None)
    if first is None:
        return "succeeded", None, None
    active = [j.status for j in latest.values() if j.status in ("queued", "running")]
    if active:
        return ("running" if "running" in active or done else "queued"), None, first
    last = latest[max(latest)]
    if last.status in ("failed", "cancelled"):
        return last.status, (last.error or f"Part {max(latest)} {last.status}.")[:500], first
    stopped = (last.result or {}).get("recipe_stopped")
    if stopped:
        return "stopped", stopped, first
    now = now or utcnow()
    fin = last.finished_at
    if fin is not None and fin.tzinfo is not None:
        fin = fin.replace(tzinfo=None)
    if fin is None or (now - fin).total_seconds() < STALL_GRACE_S:
        return "running", None, first
    return "stopped", (f"Part {first} was never queued after part {max(latest)} finished (the worker may have "
                       f"restarted between parts): Resume continues from part {first}."), first


def _recipe_groups(db: Session, user: User, project_id: str) -> dict:
    from ..models import Job
    groups: dict = {}
    if not project_id:
        return groups
    _project(db, user, project_id)                       # the project's runs, whoever started them: its members'
    for j in db.query(Job).filter(Job.project_id == project_id,
                                  Job.kind.in_(list(PR.FAMILY_KINDS))).order_by(Job.created_at).all():
        meta = (j.params or {}).get("recipe")
        if meta:
            groups.setdefault(meta["id"], {"meta": meta, "jobs": []})["jobs"].append(j)
    return groups


@router.get("/recipe/runs")
def recipe_runs(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The project's recipe runs, newest first: {recipe_id, name, sha256, parts, status (queued, running, succeeded,
    failed, cancelled, stopped), stopped (the reason), resumable, resume_from, jobs, selected, skipped (skipped by
    choice: not failed), checks {passed, failed, not_run}, recipe (the recipe over all its runs in the project:
    done, remaining, complete)}."""
    from . import serialize as S
    _limits(db, user, project_id)
    _project(db, user, project_id)
    out = []
    progress = _recipe_progress(db, user, project_id)
    for rid, g in _recipe_groups(db, user, project_id).items():
        meta, jobs = g["meta"], g["jobs"]
        fid = meta.get("model_file") or (jobs[-1].params or {}).get("model_file")
        prog = progress.get((meta["sha256"], fid))
        status, why, first = _recipe_state(jobs, meta["parts"])
        checks = [c for j in jobs if j.status == "succeeded"
                  for r in ((j.result or {}).get("results") or []) for c in r.get("checks") or []]
        out.append({"recipe_id": rid, "name": meta.get("name"), "sha256": meta["sha256"], "parts": meta["parts"],
                    "count": meta["count"], "status": status, "stopped": why,
                    "resumable": status in ("stopped", "failed", "cancelled"), "resume_from": first,
                    "jobs": [S.job(j) for j in jobs],
                    "selected": meta.get("selected") or list(range(meta["count"])),
                    "skipped": meta.get("skipped") or [],
                    "checks": {"passed": sum(1 for c in checks if c.get("passed")),
                               "failed": sum(1 for c in checks if not c.get("passed")),
                               "not_run": sum(sk.get("checks", 0) for sk in meta.get("skipped") or [])},
                    "recipe": {k: v for k, v in _progress_view(meta["sha256"], fid, prog).items()
                               if k in ("done", "remaining", "complete", "count")} if prog else None,
                    "created_at": S.ts(jobs[0].created_at)})
    return out[::-1]


@router.get("/recipe/recipes")
def recipe_recipes(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The recipes run in the project, one entry per recipe (same SHA-256) and model however many runs it took:
    {sha256, model_file, name, count, done, remaining (0-based indices), complete, runs (recipe ids, newest first),
    checks {passed, failed, not_run}} - a recipe is complete once every calculation has succeeded in some run."""
    _limits(db, user, project_id)
    _project(db, user, project_id)
    return [_progress_view(sha, fid, rec) for (sha, fid), rec in _recipe_progress(db, user, project_id).items()]


class ResumeIn(BaseModel):
    project_id: str
    recipe_id: str


@router.post("/recipe/resume", status_code=201)
def recipe_resume(body: ResumeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Continue a stopped (or failed / cancelled) recipe run from its first part not yet done: that part is queued
    again with the same calculations; the later parts follow as before."""
    from ..products import JOB_KINDS
    from . import serialize as S
    from .jobs import queue_job
    _limits(db, user, body.project_id)
    project = _project(db, user, body.project_id, "run")
    g = _recipe_groups(db, user, body.project_id).get(body.recipe_id)
    if g is None:
        raise HTTPException(404, "Recipe run not found.")
    meta, jobs = g["meta"], g["jobs"]
    status, _why, first = _recipe_state(jobs, meta["parts"])
    if status not in ("stopped", "failed", "cancelled"):
        raise HTTPException(409, f"This recipe run is {status}: nothing to resume.")
    by_part = {}
    for j in jobs:
        by_part[int(((j.params or {}).get("recipe") or {}).get("part") or 1)] = j
    if first in by_part:                                   # the part ran (failed, cancelled): its own calculations
        src = by_part[first].params
        calcs, rest = src["calculations"], (src.get("recipe") or {}).get("remaining") or []
        family = by_part[first].kind.split(".", 1)[1]
    else:                                                  # never queued: the part before carries it
        prev = (by_part[first - 1].params.get("recipe") or {}).get("remaining") or []
        if not prev:
            raise HTTPException(409, "The recipe's later parts are not recorded: run the recipe again.")
        calcs, rest, family = prev[0]["calculations"], prev[1:], prev[0]["family"]
    model_file = jobs[-1].params["model_file"]
    params = {"model_file": model_file, "calculations": [{k: v for k, v in c.items()} for c in calcs],
              "recipe": {**meta, "part": first, "remaining": rest}}
    job = queue_job(db, user, JOB_KINDS[f"properties.{family}"], project, params)
    return {"recipe_id": body.recipe_id, "part": first, "job": S.job(job)}


@router.get("/recipe/export")
def recipe_export(project_id: str, recipe_id: str | None = None, fmt: str = "yaml",
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The recipe that reproduces the project's finished calculations (all of them, in order; or one recipe run's):
    inputs and engines as they ran, source = the model's run or job with its SHA-256."""
    from fastapi.responses import PlainTextResponse
    from prayoga_properties import recipe as R
    from ..models import Job
    _limits(db, user, project_id)
    project = _project(db, user, project_id)
    jobs = [j for j in db.query(Job).filter(Job.project_id == project_id,
                                            Job.kind.in_(list(PR.FAMILY_KINDS)), Job.status == "succeeded")
            .order_by(Job.created_at).all()
            if recipe_id is None or ((j.params or {}).get("recipe") or {}).get("id") == recipe_id]
    if not jobs:
        raise HTTPException(404, "No finished calculations to export.")
    fids = {(j.params or {}).get("model_file") for j in jobs}
    if len(fids) != 1:
        raise HTTPException(422, "These calculations ran on different models: export one recipe run "
                                 "(recipe_id) instead.")
    fid = fids.pop()
    f = db.get(StoredFile, fid)
    src: dict = {"project": "current"}
    mj = db.get(Job, f.job_id) if f is not None and f.job_id else None
    if mj is not None and mj.kind.startswith("wannier."):
        src = {"wannier_run": mj.id}
    elif mj is not None and (mj.kind.endswith(".model") or mj.kind.endswith(".modify")):
        src = {"model_job": mj.id}
    src["model_sha256"] = _sha256_of(db, user, fid)
    results = [r for j in jobs for r in ((j.result or {}).get("results") or [])]
    rec = R.export_recipe(results, source=src, name=None if recipe_id is None else None)
    if "name" not in rec:
        rec = R.normalize({**rec, "name": project.name})
    text = R.dump_recipe(rec, "json" if fmt == "json" else "yaml")
    return PlainTextResponse(text, media_type="application/json" if fmt == "json" else "application/yaml",
                             headers={"Content-Disposition": f'attachment; filename="properties_recipe.'
                                                             f'{"json" if fmt == "json" else "yaml"}"'})
