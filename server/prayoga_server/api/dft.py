# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The DFT module: what its web page needs before it submits a ``dft.qe`` job - whether Quantum ESPRESSO is available,
the ready-made recipes, the pseudopotential choices per element, a check of a recipe (issues, size, the inputs it
makes), importing pw.x inputs made with other tools, and the QE queue - and the user's finished runs, for SKFitter
("Import from a DFT project") and for "Use in SKFitter" (a new SKFitter project from a run)."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import access as A
from ..auth import current_user
from .. import config as CFG
from ..config import get_settings
from ..db import get_db
from ..entitlements import REGISTRY, require, user_limits
from ..models import Job, Project, User, audit
from ..products import dft as KQ

router = APIRouter(prefix="/dft", tags=["dft"])
IMPORT_MAX_CHARS = 1_000_000
STRUCTURE_MAX_CHARS = 2_000_000                # a structure file (CIF, POSCAR, XSF) read into a recipe
STRUCTURE_VIEW_MAX_ATOMS = 500


def _limits(user: User) -> dict:
    limits = user_limits(user)
    require(limits, "dft.enabled")
    return limits


@router.get("")
def status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Whether this user can run Quantum ESPRESSO here, their QE limits, the ready-made recipes, the library."""
    import prayoga_dft.qe as Q
    limits = _limits(user)
    s = get_settings()
    lib = KQ.get_library()
    mine = [{"id": j.id, "status": j.status, "position": KQ.queue_position(db, j), "project_id": j.project_id}
            for j in KQ._active_query(db).filter(Job.owner_id == user.id).order_by(Job.created_at).all()]
    return {
        "available": bool(s.qe_available),
        "allowed": bool(limits.get("dft.qe_run")),
        "limits": {k: {"value": limits.get(k), "label": REGISTRY[k].label, "unit": REGISTRY[k].unit}
                   for k in REGISTRY if k.startswith("dft.") and k != "dft.enabled"},
        "templates": Q.list_templates(),
        "library": {"files": len(lib), "elements": lib.elements(), "sources": sorted(lib.sources)},
        "libraries": [{**d, "elements": len(d["elements"])} for d in lib.libraries()],
        "protocols": [{"id": k, "label": v["label"], "about": v["about"],
                       "library": lib.default_library(v["accuracy"])} for k, v in Q.PROTOCOLS.items()],
        "nprocs": CFG.qe_processes(s)[0],                  # the processes a run will get (QE_NPROCS within QE_CPUS)
        "budget": KQ.qe_budget(db, user, limits),
        "queue": KQ.queue_status(db),
        "queues": KQ.queue_loads(db),                      # each queue's load, next to the Run section's Queue
        "queue_choice": KQ.queue_choice_allowed(user, limits),
        "my_jobs": mine,
    }


@router.get("/templates/{template_id}")
def template(template_id: str, user: User = Depends(current_user)):
    import prayoga_dft.qe as Q
    _limits(user)
    try:
        recipe = Q.load_template(template_id)
    except KeyError:
        raise HTTPException(404, "No such ready-made recipe.") from None
    return {"id": template_id, "recipe": recipe, "yaml": Q.dump_recipe(recipe)}


def _project_lib(db: Session, user: User, project_id: Optional[str]):
    """The library with the project's own UPF files (a DFT project of this user), and their problems."""
    if not project_id:
        return KQ.get_library(), {}, {}
    p = A.project_for(db, user, project_id, "view")
    if p.product != "dft":
        raise HTTPException(422, "Pseudopotential files belong to DFT projects.")
    return KQ.project_library(db, p)


@router.get("/pseudos")
def pseudos(elements: str, spin: str = "none", library: Optional[str] = None, project_id: Optional[str] = None,
            user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The pseudopotential choices per element, recommended first (``library``: that library's file first), and the
    cutoffs of the recommended set (the table the page prefills; the user's own choice is then checked like any
    recipe). With ``project_id``, the project's own UPF files are among the choices."""
    import prayoga_dft.qe as Q
    _limits(user)
    if spin not in Q.SPIN_MODES:
        raise HTTPException(422, f"spin is one of {', '.join(Q.SPIN_MODES)}")
    els = [e.strip().capitalize() for e in elements.split(",") if e.strip()][:20]
    lib, _, _ = _project_lib(db, user, project_id)
    if library and library not in lib.sources:
        raise HTTPException(422, f"No library {library!r} on this server.")
    table = {e: [o.to_dict() for o in lib.options(e, spin, library)] for e in els}
    chosen = [opts[0]["file"] for opts in table.values() if opts]
    ew, er = lib.cutoffs_for(chosen)
    return {"spin": spin, "options": table, "missing": [e for e, opts in table.items() if not opts],
            "recommended_cutoffs": {"ecutwfc": ew, "ecutrho": er}}


class RecipeIn(BaseModel):
    recipe: Optional[dict] = None
    template: Optional[str] = None
    project_id: Optional[str] = None            # check: with the project's own UPF files
    from_run: Optional[str] = None              # check: a run from that run's SCF - does the recipe still match it?
    scf: Optional[str] = None                   # with from_run: "reuse" (default) or "continue"
    queue: Optional[str] = None                 # the Run section's Queue: auto | main | small


@router.post("/check")
def check(body: RecipeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Everything the page shows before Run: the issues (errors / warnings / notes, against this user's plan and the
    server's library), the size estimate, the files SKFitter will get, and the three inputs."""
    import prayoga_dft.qe as Q
    limits = _limits(user)
    try:
        recipe, _ = KQ.load_request_recipe(body.model_dump(exclude={"project_id", "from_run", "scf"}))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    lib, _, problems = _project_lib(db, user, body.project_id)
    issues = Q.check_recipe(recipe, pseudos=lib, limits=KQ.recipe_limits(limits))
    norm, _ = Q.normalize(recipe)
    base = KQ.get_library()
    for sp in norm.get("species", []):
        if sp.get("pseudo") in problems and sp["pseudo"] not in base:      # (a clash: the library's file is used)
            issues.insert(0, Q.Issue("error", "pseudo.user_file", f"species.{sp['label']}.pseudo",
                                     f"your file {sp['pseudo']} cannot be used: {problems[sp['pseudo']]}"))
    ok = not Q.errors(issues)
    out = {"ok": ok, "issues": [i.to_dict() for i in issues], "estimate": None, "expected_outputs": None,
           "inputs": None, "allowed": bool(limits.get("dft.qe_run")), "yaml": Q.dump_recipe(recipe)}
    if body.from_run:                  # the page's "From this SCF": the recipe as edited (a form, the YAML tab, a file)
        from ..products.dft import scf_source   # against that run's SCF - the same test the run itself makes
        mode = body.scf if body.scf in ("reuse", "continue") else "reuse"
        try:
            scf_source(db, user, body.from_run, recipe, mode)
            out["scf_from"] = {"ok": True, "job_id": body.from_run, "mode": mode}
        except ValueError as exc:
            out["scf_from"] = {"ok": False, "job_id": body.from_run, "mode": mode, "message": str(exc)}
    valid = not [i for i in Q.errors(issues) if not i.code.startswith("limit.")]    # limits aside: a valid recipe
    ev = None
    if valid and body.project_id:                      # a magnet's moment for ph.x's time: an earlier run's SCF
        project = A.project_for(db, user, body.project_id, "view")
        ev = KQ.phonon_evidence(db, project, recipe) if project.product == "dft" else None
    forced = None
    if body.queue not in (None, "auto"):               # a chosen queue: only for who may choose (else Automatic)
        if body.queue not in KQ.QUEUE_CHOICES:
            raise HTTPException(422, f"queue: one of {', '.join(KQ.QUEUE_CHOICES)}")
        if KQ.queue_choice_allowed(user, limits):
            forced = KQ.QUEUE_CHOICES[body.queue]
    lane = KQ.qe_lane(recipe, lib, limits, evidence=ev, queue=forced) if valid else None   # the worker, the time
    factor = 1.0
    if lane is not None:
        out["lane"] = {k: lane[k] for k in ("queue", "label", "nprocs", "seconds", "parts", "pools")}
        out["lane"]["chosen"] = forced is not None
        cal = KQ.time_calibration(db, lane["queue"])       # this server's own runs on that queue
        if cal:
            factor = cal["factor"]
            out["lane"]["calibration"] = cal
            out["lane"]["seconds_model"] = lane["seconds"]
            if lane["seconds"]:
                out["lane"]["seconds"] = round(lane["seconds"] * factor, 1)
        if lane.get("refused"):
            issues.append(Q.Issue("error", "queue.small_memory", "queue", lane["refused"]))
            out["issues"].append(issues[-1].to_dict())
            ok = out["ok"] = False
    plan = lane["phonons"] if lane else None
    if plan is not None:                       # phonons (P3): the time, the parts of whole q-points (D2), the plan (D7)
        qnote = next((i for i in issues if i.code in ("phonons.qmesh", "phonons.supercell") and i.level == "note"), None)
        if qnote is not None:                  # one line on the phonons: the q-mesh with the time and the parts
            issues.remove(qnote)
            out["issues"] = [i.to_dict() for i in issues]
        extra = KQ.phonon_issues(plan, limits, qnote.message if qnote is not None else "")
        if plan["parts"] and limits.get("dft.qe_run") and limits.get("dft.phonons"):
            total = (sum(plan["seconds_items"]) if plan.get("method") == "finite_displacement" else
                     (plan["seconds"] or 0) + (plan["seconds_rest"] or 0) * len(plan["parts"]))
            left = KQ.qe_budget(db, user, limits)["left"] * 3600
            if total > left:
                extra.append(Q.Issue("warning", "phonons.hours_left", "phonons",
                                     f"the phonons may take about {_hours(total)} in all; you have {_hours(left)} of "
                                     "Quantum ESPRESSO time left this month (a part that is refused stops the rest)"))
        out["issues"] += [i.to_dict() for i in extra]
        out["phonons"] = plan
        ok = out["ok"] = ok and not any(i.level == "error" for i in extra)
    if ok:
        out["estimate"] = Q.estimate_size(recipe, lib)
        out["issues"] += [i.to_dict() for i in _resource_warnings(db, user, limits, out["estimate"],
                                                                   nprocs=lane["nprocs"] if lane else None,
                                                                   factor=factor)]
        out["expected_outputs"] = list(Q.expected_outputs(recipe))
        out["inputs"] = Q.render_inputs(recipe, prefix="prayoga", outdir="./qe_scratch", pseudo_dir="./qe_pseudo",
                                        pseudos=lib)
    return out


def memory_mb(text: str) -> Optional[float]:
    """'6g' / '6000m' / '6GB' -> MB (None if empty or not readable)."""
    import re
    m = re.match(r"^\s*([0-9.]+)\s*([kmgt]?)i?b?\s*$", str(text or "").lower())
    if not m:
        return None
    return float(m.group(1)) * {"k": 1 / 1024, "m": 1, "g": 1024, "t": 1024 * 1024, "": 1 / (1024 * 1024)}[m.group(2)]


def _hours(seconds: float) -> str:
    return f"{seconds / 60:.0f} min" if seconds < 5400 else f"{seconds / 3600:.1f} h"


def _resource_warnings(db: Session, user: User, limits: dict, est: dict, nprocs: Optional[int] = None,
                       factor: float = 1.0) -> list:
    """Warnings when the estimate of a run is near the plan's job time limit, the hours left this month, or the QE
    worker's memory (all rough: the estimate is within about a factor 1.5; ``factor``: the queue's calibration)."""
    import prayoga_dft.qe as Q
    s = get_settings()
    out = []
    nprocs = nprocs or CFG.qe_processes(s)[0]              # the lane's (qe_lane), else the main worker's
    secs = Q.rough_seconds(est or {}, nprocs)
    secs = secs * factor if secs else secs
    limit = float(limits.get("platform.job_time_limit_s") or 0)
    advice = "a coarser k-mesh (protocol Fast or a larger k-spacing), lower cutoffs, fewer points on the band path"
    if secs and limit and secs > 0.8 * limit:
        out.append(Q.Issue("warning", "time.job_limit", "estimate", f"the run may take about {_hours(secs)} on "
                           f"{nprocs} processes, near or over your plan's job limit of {_hours(limit)}, where "
                           f"it would be stopped: {advice}"))
    if secs and limits.get("dft.qe_run"):
        left = KQ.qe_budget(db, user, limits)["left"] * 3600
        if secs > left:
            out.append(Q.Issue("warning", "time.hours_left", "estimate", f"the run may take about {_hours(secs)}; you "
                               f"have {_hours(left)} of Quantum ESPRESSO time left this month"))
    mem = memory_mb(s.qe_memory)
    need = Q.memory_need(est or {}, nprocs)
    if mem and need and need["total_mb"] > 0.9 * mem:
        p = need["parts"]
        diag = {"david": "Davidson", "rmm-davidson": "RMM-DIIS", "cg": "cg", "ppcg": "PPCG",
                "paro": "ParO"}.get(p["diagonaliser"], p["diagonaliser"])
        out.append(Q.Issue("warning", "memory.worker", "estimate",
                           f"the SCF may need about {need['total_mb'] / 1024:.0f} GB on {nprocs} MPI processes "
                           f"({diag}; arrays ~{need['arrays_mb'] / 1024:.0f} GB, the largest part the "
                           f"{need['largest_work']} ~{need['largest_work_mb'] / 1024:.0f} GB; each process "
                           f"~{need['processes_mb'] / nprocs / 1024:.2f} GB of its own); the Quantum ESPRESSO worker "
                           f"has {mem / 1024:.0f} GB (QE_MEMORY) and would be stopped when out of memory. Lower it "
                           f"with: {Q.memory_need_advice(need)}"))
    return out


class ProtocolIn(BaseModel):
    recipe: Optional[dict] = None
    template: Optional[str] = None
    protocol: str = "balanced"
    library: Optional[str] = None


@router.post("/protocol")
def protocol(body: ProtocolIn, user: User = Depends(current_user)):
    """A recipe with a protocol (fast / balanced / precise) and a library applied: pseudopotentials, cutoffs, SCF
    k-mesh, smearing, SCF accuracy; with notes (an element the library lacks, spin-orbit files)."""
    import prayoga_dft.qe as Q
    import prayoga_dft.qe_library as L
    _limits(user)
    try:
        recipe, _ = KQ.load_request_recipe({"recipe": body.recipe, "template": body.template})
        out, notes = L.apply_protocol(recipe, KQ.get_library(), body.protocol, body.library)
    except ValueError as exc:
        raise HTTPException(422, str(exc)[:1].upper() + str(exc)[1:]) from None
    return {"recipe": out, "yaml": Q.dump_recipe(out), "notes": notes}


@router.get("/projects/{project_id}/pseudos")
def project_pseudos(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The project's own UPF files: what each is (element, type, relativistic, functional, valence, orbitals), or why
    it cannot be used."""
    _limits(user)
    lib, by_name, problems = _project_lib(db, user, project_id)
    out = []
    for name, f in by_name.items():
        info = lib.get(name) if name not in problems else None
        row = {"file_id": f.id, "name": name, "size": f.size, "problem": problems.get(name)}
        if info is not None:
            wf = info.get("wavefunctions") or []
            row.update(element=info.get("element"), pseudo_type=info.get("pseudo_type"),
                       relativistic=info.get("relativistic"), functional=info.get("functional"),
                       z_valence=info.get("z_valence"), orbitals=" ".join(w.get("label", "") for w in wf if w.get("label")),
                       ecutwfc=float(info.get("wfc_cutoff") or 0) or None)
        out.append(row)
    return out


class StructureFileIn(BaseModel):
    text: str
    filename: str = ""
    cell: str = "primitive"                    # primitive | conventional | as_given
    scale: float = 1.0
    vacuum: Optional[float] = None             # Å: the cell length along the vacuum of a 2D layer
    spin: str = "none"
    source: str = ""                           # where it came from, for the recipe's description (e.g. "COD 9008565")
    protocol: Optional[str] = "balanced"       # fast | balanced | precise (None: the library's recommended files only)
    library: Optional[str] = None              # a library (source) of the server; default: the protocol's


@router.post("/structure/read")
def structure_read(body: StructureFileIn, user: User = Depends(current_user)):
    """A structure file (CIF, POSCAR / CONTCAR, XSF) as a complete recipe: the chosen cell, the standard band path, the
    library's pseudopotentials and cutoffs, the k-mesh; with what the page shows about it (``info``)."""
    import prayoga_dft.qe as Q
    import prayoga_dft.qe_structure as QS
    _limits(user)
    if len(body.text) > STRUCTURE_MAX_CHARS:
        raise HTTPException(422, f"The file is too large for a structure ({len(body.text) / 1e6:.1f} MB; at most "
                                 f"{STRUCTURE_MAX_CHARS / 1e6:g} MB).")
    if body.spin not in Q.SPIN_MODES:
        raise HTTPException(422, f"spin is one of {', '.join(Q.SPIN_MODES)}")
    try:
        lib = KQ.get_library()
        if body.protocol is not None and body.protocol not in Q.PROTOCOLS:
            raise HTTPException(422, f"protocol is one of {', '.join(Q.PROTOCOLS)}")
        if body.library and body.library not in lib.sources:
            raise HTTPException(422, f"No library {body.library!r} on this server.")
        recipe, info = QS.recipe_from_structure(body.text, body.filename[:200], cell=body.cell, scale=body.scale,
                                                vacuum=body.vacuum, library=lib, spin=body.spin,
                                                source=body.source[:120] or None,
                                                protocol=body.protocol if lib.libraries() else None,
                                                library_name=body.library)
    except QS.StructureError as exc:
        raise HTTPException(422, f"{body.filename or 'The file'}: {exc}") from None
    return {"recipe": recipe, "yaml": Q.dump_recipe(recipe), "info": info}


@router.post("/structure/view")
def structure_view(body: RecipeIn, user: User = Depends(current_user)):
    """The 3D view of a recipe's structure (before or after a run): lattice, space group, sites, neighbour shells and
    bonds, in the form of SKFitter's lattice view; over STRUCTURE_VIEW_MAX_ATOMS atoms without shells and bonds."""
    import prayoga_dft.qe_structure as QS
    import skfitter.structure as SS
    from ..products import skfitter as K
    limits = _limits(user)
    try:
        recipe, _ = KQ.load_request_recipe(body.model_dump(exclude={"project_id"}))
        meta = QS.structure_meta(recipe)
    except (ValueError, QS.StructureError) as exc:
        raise HTTPException(422, str(exc)) from None
    big = len(meta["sites"]) > STRUCTURE_VIEW_MAX_ATOMS            # a large cell: atoms only, no neighbour shells
    out = SS.structure_view(meta, max_shells=0 if big else 6)
    out["limit"] = None
    out["limits"] = {k: limits.get(k) for k in K.VIEW_LIMITS}
    return out


class ParseIn(BaseModel):
    text: str
    fmt: Optional[str] = None                  # "yaml" | "json" | None (guessed)


@router.post("/parse")
def parse(body: ParseIn, user: User = Depends(current_user)):
    """A recipe file's text (YAML or JSON, as uploaded or edited on the page) -> the recipe, and it as YAML."""
    import prayoga_dft.qe as Q
    _limits(user)
    if len(body.text) > KQ.RECIPE_MAX_BYTES:
        raise HTTPException(422, "This recipe is too large.")
    if body.fmt not in (None, "yaml", "json"):
        raise HTTPException(422, "fmt is yaml or json")
    try:
        recipe = Q.load_recipe(body.text, body.fmt)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return {"recipe": recipe, "yaml": Q.dump_recipe(recipe)}


class ImportIn(BaseModel):
    scf: str
    bands: Optional[str] = None
    name: str = ""


@router.post("/import")
def import_inputs(body: ImportIn, user: User = Depends(current_user)):
    """A recipe from pw.x inputs made with another tool (Materials Cloud's input generator, BURAI, PWgui, ASE, ...):
    the SCF input, and the bands input for the k-path. What a recipe cannot hold is listed, not carried over."""
    import prayoga_dft.qe as Q
    _limits(user)
    if len(body.scf) + len(body.bands or "") > IMPORT_MAX_CHARS:
        raise HTTPException(422, "These inputs are too large.")
    try:
        recipe, issues = Q.recipe_from_pw_inputs(body.scf, body.bands, name=body.name[:120])
    except (ValueError, KeyError, IndexError) as exc:
        raise HTTPException(422, f"Could not read the pw.x input: {exc}") from None
    return {"recipe": recipe, "yaml": Q.dump_recipe(recipe), "issues": [i.to_dict() for i in issues]}


@router.get("/queue")
def queue(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The QE queue: jobs running and waiting (all users), and where this user's jobs are."""
    _limits(user)
    mine = KQ._active_query(db).filter(Job.owner_id == user.id).order_by(Job.created_at).all()
    return {**KQ.queue_status(db),
            "my_jobs": [{"id": j.id, "status": j.status, "position": KQ.queue_position(db, j)} for j in mine]}


# == finished runs, for SKFitter ===================================================================================
def _runs(db: Session, user: User) -> list:
    out = []
    projects = A.visible_projects(db, user).filter(Project.product == "dft") \
        .order_by(Project.updated_at.desc()).all()
    for pr in projects:
        jobs = db.query(Job).filter(Job.project_id == pr.id, Job.kind.in_(KQ.RESULT_KINDS), Job.status == "succeeded") \
            .order_by(Job.created_at.desc()).all()
        out += [item for item in (KQ.run_item(pr, j) for j in jobs) if item is not None]
    return out


@router.get("/runs")
def runs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The finished runs of the user's DFT projects (newest project first), with what SKFitter needs to know."""
    require(user_limits(user), "dft.enabled")
    return _runs(db, user)


def own_run(db: Session, user: User, job_id: str) -> Job:
    job = db.get(Job, job_id)
    if job is None or not A.can(db, user, job, "view") or job.kind not in KQ.RESULT_KINDS or job.status != "succeeded":
        raise HTTPException(404, "DFT run not found.")
    return job


class ToSkfitterIn(BaseModel):
    name: Optional[str] = None


@router.post("/runs/{job_id}/to_skfitter", status_code=201)
def to_skfitter(job_id: str, body: ToSkfitterIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """"Use in SKFitter": a new SKFitter project holding copies of the run's files, set up to read them."""
    from ..api import serialize as S
    from ..quotas import check_new_project
    limits = user_limits(user)
    require(limits, "skfitter.enabled")
    job = own_run(db, user, job_id)
    source = db.get(Project, job.project_id) if job.project_id else None
    check_new_project(db, user)
    seed = (job.result or {}).get("seed") or "qe"
    name = (body.name or f"{source.name if source else seed} (from DFT)").strip()[:120] or seed
    project = A.new_project(db, user, product="skfitter", name=name, settings={})
    db.flush()
    try:
        files = KQ.copy_run_files(db, user, job, project)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    project.settings = {"skfitter": {"code": files["code"], "files": files["files"], "seed": files["seed"],
                                     "dft_source": "upload", "auto_read": True,
                                     "imported_from": {"project_id": job.project_id, "job_id": job.id}}}
    audit(db, user.id, "project.created", project.id, name=project.name, from_dft_run=job.id)
    db.commit()
    return S.project(project)


# == results (G-4): a project's runs, the density of states, comparing runs ========================================
RUNS_MAX = 100
COMPARE_MAX = 3


def _run_recipe(job: Job) -> Optional[dict]:
    import prayoga_dft.qe as Q
    p = job.params or {}
    if isinstance(p.get("recipe"), dict):
        return p["recipe"]
    try:
        return Q.load_template(str(p.get("template")))
    except (KeyError, ValueError, OSError):
        return None


def _seconds(job: Job) -> Optional[float]:
    if job.started_at is None:
        return None
    from ..models import utcnow
    return round(((job.finished_at or utcnow()) - job.started_at).total_seconds(), 1)


def _history_item(job: Job) -> dict:
    import prayoga_dft.qe_results as QR
    r = job.result or {}
    qe = r.get("qe") or {}
    recipe = _run_recipe(job)
    try:
        d = QR.digest(recipe, qe) if recipe else {}
    except Exception:  # noqa: BLE001  (an old or broken recipe: the run is still listed)
        d = {}
    files = r.get("qe_files") or {}
    return {"job_id": job.id, "status": job.status, "seed": r.get("seed") or (job.params or {}).get("seed"),
            "name": d.get("name") or (recipe or {}).get("name"), "template": (job.params or {}).get("template"),
            "created_at": job.created_at.isoformat() if job.created_at else None,
            "wall_seconds": _seconds(job), "error": (job.error or "")[:300],
            "settings": {k: d.get(k) for k in ("protocol", "library", "cutoffs", "kmesh", "spin", "hubbard",
                                               "moments", "dos")},
            "gap_eV": qe.get("gap_eV"), "fermi_energy_eV": qe.get("fermi_energy_eV"), "seconds": qe.get("seconds"),
            "has_dos": bool(files.get("qe_dos.json")), "has_bands": bool(files.get("qe_bands.xml")),
            "has_spin": bool(files.get("qe_spin_texture.json")), "has_phonons": bool(files.get("qe_phonons.json")),
            "phonon_part": ({k: (r.get("phonon_part") or {}).get(k) for k in ("index", "start_q", "last_q", "final")}
                            | {"parts": len((r.get("phonon_part") or {}).get("parts") or [])})
            if r.get("phonon_part") else None, "phonons_stopped": r.get("phonons_stopped"),
            "provenance_file": files.get("provenance.json"), "zip_file": files.get("qe_run.zip")}


@router.get("/projects/{project_id}/runs")
def project_runs(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The Quantum ESPRESSO runs of a DFT project, newest first: status, the main settings, the results, files."""
    limits = _limits(user)
    p = A.project_for(db, user, project_id, "view")
    if p.product != "dft":
        raise HTTPException(422, "Runs belong to DFT projects.")
    jobs = db.query(Job).filter(Job.project_id == p.id, Job.kind.in_(KQ.RESULT_KINDS)) \
        .order_by(Job.created_at.desc()).limit(RUNS_MAX).all()
    out = [_history_item(j) for j in jobs]
    kept = _kept_scf(db, [j for j in jobs if j.kind in KQ.QE_KINDS])
    by_id = {j.id: j for j in jobs}
    for item in out:
        st = kept.get(item["job_id"])
        item["scf_kept"] = st is not None
        item["scf_converged"] = st.get("converged") if st is not None else None
        item["scf_accuracy_Ry"] = st.get("accuracy_Ry") if st is not None else None
        item["scf_missing"] = None if st is not None else _scf_missing(db, by_id[item["job_id"]], limits)
    return out


def _scf_missing(db: Session, job: Job, limits: dict) -> Optional[str]:
    """Why a run offers no "From this SCF" / "Continue this SCF": its SCF (charge density) is not kept. None for a
    run still queued or running."""
    from ..models import ACTIVE_JOB_STATUSES, StoredFile
    if job.status in ACTIVE_JOB_STATUSES:
        return None
    params, res = job.params or {}, job.result or {}
    if job.kind not in KQ.QE_KINDS:
        return ("an illustrative project's run keeps no charge density: run the SCF again (Duplicate, then Run "
                "Quantum ESPRESSO)")
    sf = params.get("scf_from") or {}
    if sf and params.get("scf") != "continue":
        return (f"this run used the SCF of {sf.get('seed') or sf.get('job_id')} and has none of its own: start from "
                "that run, if its SCF is still kept")
    fid = (res.get("qe_files") or {}).get("qe_density.zip")
    if fid and db.get(StoredFile, fid) is None:
        days = limits.get("dft.density_retention_days")
        return ("its charge density has expired" + (f" (kept {days} days)" if days else "")
                + ": run the SCF again")
    if job.status != "succeeded":
        return "its SCF did not finish: run the SCF again"
    return "no charge density was kept for this run: run the SCF again"


def _kept_scf(db: Session, jobs: list) -> dict:
    """{job id: SCF state} of the runs whose SCF (charge density and SCF output) is still kept: a new run can start from
    it (from_run). A finished run's SCF converged; a failed run's may have stopped unconverged (pw.x keeps the density
    then too): its SCF output says (KQ.scf_state, cached per file)."""
    from ..models import StoredFile
    if not jobs:
        return {}
    ready = {}
    for f in db.query(StoredFile).filter(StoredFile.job_id.in_([j.id for j in jobs]), StoredFile.status == "ready").all():
        ready.setdefault(f.job_id, {})[f.name] = f
    out = {}
    for j in jobs:
        names = ready.get(j.id, {})
        scf = next((f for n, f in names.items() if n.endswith("_qe_scf.out")), None)
        if scf is None or not any(n.endswith(KQ.DENSITY_SUFFIX) for n in names):
            continue
        out[j.id] = {"converged": True, "accuracy_Ry": None} if j.status == "succeeded" else _scf_state_of(scf.id, scf.key)
    return out


_SCF_STATES: dict = {}


def _scf_state_of(file_id: str, key: str) -> dict:
    """KQ.scf_state of a stored SCF output (read once per file: stored files do not change)."""
    from ..storage import get_storage
    if file_id not in _SCF_STATES:
        try:
            _SCF_STATES[file_id] = KQ.scf_state(get_storage().get_bytes(key).decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001 - an unreadable output: not known
            return {"converged": None, "accuracy_Ry": None}
        if len(_SCF_STATES) > 2000:
            _SCF_STATES.pop(next(iter(_SCF_STATES)))
    return _SCF_STATES[file_id]


def _result_file(db: Session, user: User, job: Job, name: str):
    from ..models import StoredFile
    fid = ((job.result or {}).get("qe_files") or {}).get(name)
    f = db.get(StoredFile, fid) if fid else None
    if f is None or not A.can(db, user, f, "view") or f.status != "ready":
        return None
    return f


@router.get("/runs/{job_id}/dos")
def run_dos(job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The density of states of a run (energies in eV; total and per element / orbital; spin up and down)."""
    import json
    from ..storage import get_storage
    _limits(user)
    job = own_run(db, user, job_id)
    f = _result_file(db, user, job, "qe_dos.json")
    if f is None:
        raise HTTPException(404, "This run has no density of states: switch \"Density of states\" on and run again.")
    return json.loads(get_storage().get_bytes(f.key))


@router.get("/runs/{job_id}/phonons")
def run_phonons(job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The phonons of a run (prayoga_dft.qe_phonons: the dispersion in cm-1 with the path's labels, the DOS, the
    frequencies at Gamma, epsilon_inf and the Born charges when computed)."""
    import json
    from ..storage import get_storage
    _limits(user)
    job = own_run(db, user, job_id)
    f = _result_file(db, user, job, "qe_phonons.json")
    if f is None:
        pp = (job.result or {}).get("phonon_part") or {}
        raise HTTPException(404, f"This run is part {pp['index']} of {len(pp['parts'])} of the phonons: the last part "
                                 "has them." if pp and not pp.get("final") else
                            "This run has no phonons: add the phonons block and run again.")
    return json.loads(get_storage().get_bytes(f.key))


@router.get("/runs/{job_id}/spin_texture")
def run_spin_texture(job_id: str, emin: float = -6.0, emax: float = 6.0, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    """A run's spin texture (bands.x lsigma; qe_spin_texture.json): sigma along the Cartesian axes of the cell,
    absolute energies (eV) and the Fermi energy, the degenerate pairs. Only the bands that come within [emin, emax]
    eV of the Fermi energy somewhere on the path are sent (a display window: band_index keeps the pw.x numbers)."""
    import json
    import prayoga_dft.qe_results as QR
    from ..storage import get_storage
    _limits(user)
    if not -50.0 <= emin < emax <= 50.0:
        raise HTTPException(422, "The window is emin < emax, within -50 ... 50 eV of the Fermi energy.")
    job = own_run(db, user, job_id)
    f = _result_file(db, user, job, "qe_spin_texture.json")
    if f is None:
        raise HTTPException(404, "This run has no spin texture: switch \"Spin texture\" on (spin-orbit or non-collinear "
                                 "spins) and run again.")
    tex = json.loads(get_storage().get_bytes(f.key))
    try:
        QR.check_spin_texture(tex)
    except QR.SpinTextureError as exc:
        raise HTTPException(422, str(exc)) from None
    tex = QR.upgrade_spin_texture(tex)                   # version 1 held s = sigma / 2
    ef = tex.get("fermi_eV") or 0.0
    e = tex["energies_eV"]
    keep = [j for j in range(len(tex["band_index"]))
            if any(ef + emin <= row[j] <= ef + emax for row in e)]
    pick = lambda rows: [[row[j] for j in keep] for row in rows]  # noqa: E731
    out = {k: v for k, v in tex.items() if k not in ("energies_eV", "sx", "sy", "sz", "band_index", "pairs")}
    kept = {tex["band_index"][j] for j in keep}
    pairs = dict(tex.get("pairs") or {})
    pairs["by_k"] = [[pr for pr in row if pr[0] in kept or pr[1] in kept] for row in pairs.get("by_k") or []]
    out.update(band_index=[tex["band_index"][j] for j in keep], energies_eV=pick(e), sx=pick(tex["sx"]),
               sy=pick(tex["sy"]), sz=pick(tex["sz"]), pairs=pairs, window_eV=[emin, emax],
               bands_total=len(tex["band_index"]))
    return out


class CompareIn(BaseModel):
    job_ids: list[str]
    emin: float = -6.0
    emax: float = 6.0


@router.post("/compare")
def compare(body: CompareIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Two or three runs side by side: their bands (E - E_F, along each run's own path, stretched to the first run's
    length) and the settings that differ."""
    import os
    import tempfile
    import prayoga_dft.qe_results as QR
    from ..storage import get_storage
    _limits(user)
    ids = list(dict.fromkeys(body.job_ids))
    if not 2 <= len(ids) <= COMPARE_MAX:
        raise HTTPException(422, f"Choose 2 to {COMPARE_MAX} runs to compare.")
    if not body.emin < body.emax:
        raise HTTPException(422, "emin must be below emax.")
    runs, digests = [], []
    for jid in ids:
        job = own_run(db, user, jid)
        recipe = _run_recipe(job)
        qe = (job.result or {}).get("qe") or {}
        f = _result_file(db, user, job, "qe_bands.xml")
        if f is None or recipe is None:
            raise HTTPException(422, f"Run {jid} has no band structure to compare.")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "qe_bands.xml")
            get_storage().download_to(f.key, path)
            try:
                b = QR.read_bands_xml(path, recipe)
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(422, f"Run {jid}: its band structure could not be read ({exc}).") from None
        ef = qe.get("fermi_energy_eV") or 0.0
        lo, hi = body.emin - 2.0, body.emax + 2.0

        def window(eig):                                        # E - E_F, the bands that come near the window
            cols = list(zip(*eig)) if eig else []
            return [[round(e - ef, 4) for e in col] for col in cols if min(col) - ef <= hi and max(col) - ef >= lo]
        item = {"job_id": jid, "seed": (job.result or {}).get("seed"), "name": recipe.get("name"),
                "fermi_eV": ef, "x": b["x"], "ticks": b["ticks"], "lsda": b["lsda"]}
        if b["lsda"]:
            item["up"], item["down"] = window(b["up"]), window(b["down"])
        else:
            item["bands"] = window(b["energies"])
        runs.append(item)
        digests.append(QR.digest(recipe, qe))
    length = runs[0]["x"][-1] or 1.0
    same_path = all([t[1] for t in r["ticks"]] == [t[1] for t in runs[0]["ticks"]] for r in runs)
    for r in runs:                                              # one axis: each path stretched to the first one's
        scale = length / (r["x"][-1] or 1.0)
        r["x"] = [round(v * scale, 6) for v in r["x"]]
        r["ticks"] = [[round(t[0] * scale, 6), t[1]] for t in r["ticks"]]
    return {"runs": runs, "rows": QR.compare_rows(digests), "same_path": same_path,
            "note": "" if same_path else "The runs have different k-paths: each is stretched to the first one's length."}


# == structure databases (G-1b): COD, OPTIMADE providers, the Materials Project =====================================
def _db_project(db: Session, user: User, project_id: Optional[str], manage: bool = False) -> Optional[Project]:
    """The DFT project whose Materials Project key a request may use: its owner's key is used and set by the owner
    only (``manage``: setting / removing it). Another member's searches use the site's key (the project is viewed,
    its key is not used: it is the owner's account); someone who is not a member gets 404."""
    if not project_id:
        return None
    p = A.project_for(db, user, project_id, "read_secrets" if manage else "view")
    if p.product != "dft":
        raise HTTPException(422, "Materials Project keys belong to DFT projects.")
    return p if manage or A.allows(A.role_of(db, user, p), "read_secrets") else None


def _mp_key(db: Session, project: Optional[Project]) -> tuple:
    """(the Materials Project API key to use, whose: "project" | "site" | None): the project's own first."""
    from .. import vault
    if project is not None:
        key = vault.get(db, vault.MP_KEY, project.id)
        if key:
            return key, "project"
    key = vault.get(db, vault.MP_KEY)
    return (key, "site") if key else (None, None)


def _db_error(exc) -> HTTPException:
    return HTTPException(exc.status, str(exc)[:1].upper() + str(exc)[1:] + ".")


@router.get("/databases")
def databases(project_id: Optional[str] = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The structure databases this user can search (for this project): the Materials Project only with a key."""
    from .. import structure_db as SDB
    from .. import vault
    _limits(user)
    project = _db_project(db, user, project_id)
    on = set(get_settings().structure_databases)
    _, whose = _mp_key(db, project)
    project_key = vault.info(db, vault.MP_KEY, project.id) if project is not None else {"stored": False}
    return {
        "databases": [
            {"id": "cod", "name": SDB.DATABASES["cod"], "available": "cod" in on,
             "about": "Experimental crystal structures (open access), as published."},
            {"id": "optimade", "name": SDB.DATABASES["optimade"], "available": "optimade" in on and bool(SDB.optimade_providers()),
             "providers": list(SDB.optimade_providers()) if "optimade" in on else [],
             "about": "Computed structures from open databases that speak OPTIMADE."},
            {"id": "mp", "name": SDB.DATABASES["mp"], "enabled": "mp" in on, "available": "mp" in on and whose is not None,
             "key": whose, "about": "Computed structures with stability and band gaps (needs an API key)."},
        ],
        "project_key": {k: v for k, v in project_key.items() if k != "updated_by"},
    }


class DbSearchIn(BaseModel):
    database: str                               # cod | optimade | mp
    provider: Optional[str] = None              # OPTIMADE: the provider's name
    project_id: Optional[str] = None            # the Materials Project: whose key (the project's own, else the site's)
    kind: str = "formula"                       # formula | elements | id | text (COD: a mineral or compound name)
    value: str
    only: bool = True                           # elements: only these elements (else: at least these)


def _db_on(database: str) -> None:
    from .. import structure_db as SDB
    if database not in SDB.DATABASES:
        raise HTTPException(422, f"database is one of {', '.join(SDB.DATABASES)}")
    if database not in get_settings().structure_databases:
        raise HTTPException(403, f"The {SDB.DATABASES[database]} is not offered on this server.")


@router.post("/databases/search")
def database_search(body: DbSearchIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Search a structure database (on the server; cached); rows to choose from."""
    from .. import structure_db as SDB
    _limits(user)
    _db_on(body.database)
    try:
        SDB._check_kind(body.database, body.kind)
        if body.database == "cod":
            out = SDB.cod_search(user.id, body.kind, body.value[:200], body.only)
        elif body.database == "optimade":
            out = SDB.optimade_search(user.id, body.provider, body.kind, body.value[:200], body.only)
        else:
            key, _ = _mp_key(db, _db_project(db, user, body.project_id))
            if key is None:
                raise HTTPException(403, "The Materials Project needs an API key: the admin's, or your own for this "
                                         "project.")
            out = SDB.mp_search(user.id, key, body.kind, body.value[:200], body.only)
    except SDB.DbError as exc:
        raise _db_error(exc) from None
    return {"database": body.database, "provider": body.provider, **out}


class DbFetchIn(BaseModel):
    database: str
    provider: Optional[str] = None
    project_id: Optional[str] = None
    id: str


@router.post("/databases/fetch")
def database_fetch(body: DbFetchIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """One entry of a structure database as a structure file ({filename, text, source}): the page reads it like an
    opened file (POST /dft/structure/read)."""
    from .. import structure_db as SDB
    _limits(user)
    _db_on(body.database)
    entry = body.id.strip()[:120]
    try:
        if body.database == "cod":
            out = SDB.cod_fetch(user.id, entry)
        elif body.database == "optimade":
            out = SDB.optimade_fetch(user.id, body.provider, entry)
        else:
            key, _ = _mp_key(db, _db_project(db, user, body.project_id))
            if key is None:
                raise HTTPException(403, "The Materials Project needs an API key: the admin's, or your own for this "
                                         "project.")
            out = SDB.mp_fetch(user.id, key, entry)
    except SDB.DbError as exc:
        raise _db_error(exc) from None
    if len(out["text"]) > STRUCTURE_MAX_CHARS:
        raise HTTPException(422, "The structure is too large for a calculation here.")
    return out


class KeyIn(BaseModel):
    key: str


@router.put("/projects/{project_id}/mp_key")
def set_project_mp_key(project_id: str, body: KeyIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A user's own Materials Project API key for one DFT project: checked with the Materials Project, then stored
    encrypted; it is never sent back."""
    from .. import structure_db as SDB
    from .. import vault
    _limits(user)
    _db_on("mp")
    project = _db_project(db, user, project_id, manage=True)
    key = body.key.strip()
    if not key or len(key) > vault.MAX_LENGTH or any(c.isspace() for c in key):
        raise HTTPException(422, "Paste the API key from your Materials Project dashboard (one word, no spaces).")
    try:
        SDB.mp_test_key(key)
    except SDB.DbError as exc:
        raise _db_error(exc) from None
    vault.put(db, vault.MP_KEY, key, project.id, user.id)
    audit(db, user.id, "dft.mp_key_set", project.id)
    db.commit()
    return {k: v for k, v in vault.info(db, vault.MP_KEY, project.id).items() if k != "updated_by"}


@router.delete("/projects/{project_id}/mp_key")
def remove_project_mp_key(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from .. import vault
    _limits(user)
    project = _db_project(db, user, project_id, manage=True)
    removed = vault.remove(db, vault.MP_KEY, project.id)
    if removed:
        audit(db, user.id, "dft.mp_key_removed", project.id)
    db.commit()
    return {"stored": False, "removed": removed}


# == changing a recipe's physics (G-3): moments, magnetic orders, supercell, DFT+U, the band path's special points =====
EDIT_MAX_ATOMS = 400


class EditIn(BaseModel):
    recipe: dict
    moments: Optional[list] = None              # moments: per atom a number or {m, theta, phi} (None: 0)
    elements: Optional[list] = None             # orders: the elements that carry moments (default: the usual ones)
    magnitude: float = 0.5                      # orders: the starting magnetisation of each moment
    matrix: Optional[list] = None               # supercell: [n1, n2, n3] or a 3 x 3 matrix of whole numbers


def _edit(body: EditIn, fn):
    import prayoga_dft.qe as Q
    import prayoga_dft.qe_edit as E
    atoms = (body.recipe.get("structure") or {}).get("atoms") or []
    if len(atoms) > EDIT_MAX_ATOMS:
        raise HTTPException(422, f"At most {EDIT_MAX_ATOMS} atoms here.")
    try:
        return fn(E, Q)
    except (E.EditError, Q.RecipeError, ValueError) as exc:
        raise HTTPException(422, str(exc)[:1].upper() + str(exc)[1:]) from None


@router.post("/edit/moments")
def edit_moments(body: EditIn, user: User = Depends(current_user)):
    """The recipe with a starting magnetisation per atom (species split by moment); without ``moments``, the moments
    as they are."""
    _limits(user)

    def run(E, Q):
        if body.moments is None:
            return {"moments": E.site_moments(body.recipe)}
        out, notes = E.set_site_moments(body.recipe, body.moments)
        return {"recipe": out, "notes": notes, "moments": E.site_moments(out)}
    return _edit(body, run)


@router.post("/edit/orders")
def edit_orders(body: EditIn, user: User = Depends(current_user)):
    """The ferromagnetic and the distinct antiferromagnetic orders of the cell's magnetic atoms."""
    _limits(user)
    elements = [str(e).strip().capitalize() for e in (body.elements or []) if str(e).strip()][:10] or None
    return _edit(body, lambda E, Q: E.magnetic_orders(body.recipe, elements, body.magnitude))


@router.post("/edit/supercell")
def edit_supercell(body: EditIn, user: User = Depends(current_user)):
    _limits(user)
    if body.matrix is None:
        raise HTTPException(422, "Give the supercell: [n1, n2, n3] or a 3 x 3 matrix.")

    def run(E, Q):
        out, notes = E.supercell(body.recipe, body.matrix)
        return {"recipe": out, "notes": notes}
    return _edit(body, run)


@router.post("/edit/hubbard")
def edit_hubbard(body: EditIn, user: User = Depends(current_user)):
    """Per species of a d / f element: its DFT+U manifold, the recipe's U and a suggested one."""
    _limits(user)
    return _edit(body, lambda E, Q: {"species": E.hubbard_suggestions(body.recipe)})


@router.post("/edit/hubbard_v")
def edit_hubbard_v(body: EditIn, user: User = Depends(current_user)):
    """DFT+U+V: per V rule of the recipe the atom pairs it gives in this structure (both directions), their distances
    and what is wrong (no pair, beyond QE's 3x3x3 supercell) - the V table's live column; and the recipe's issues
    about hubbard."""
    _limits(user)

    def run(E, Q):
        from prayoga_dft.hubbard_v import rule_summary
        n, issues = Q.normalize(body.recipe)
        bad = [i for i in issues if i.level == "error" and i.where.startswith("hubbard")]
        rules = rule_summary(n) if not bad and n.get("hubbard") else []
        return {"rules": rules, "issues": [{"level": i.level, "where": i.where, "message": i.message} for i in bad]}
    return _edit(body, run)


@router.post("/edit/kpoints")
def edit_kpoints(body: EditIn, user: User = Depends(current_user)):
    """The special points of the recipe's cell and its standard path (the band-path editor's choices)."""
    _limits(user)
    return _edit(body, lambda E, Q: E.kpoint_choices(body.recipe))


# == defects (D-1): the host's sites and empty places, supercells, the defect supercell recipe =========================
class DefectIn(BaseModel):
    recipe: dict
    min_distance: float = 10.0                  # sites: periodic images of the defect at least this far apart (Å)
    matrix: Optional[list] = None               # build: the supercell ([n1, n2, n3] or 3 x 3)
    operations: Optional[list] = None           # build: [{kind, site | atom | position, element}]
    relax: Optional[dict] = None                # build: the relaxation ({} for the defaults; None: no relaxation)
    project_id: Optional[str] = None            # build: the project's own pseudopotentials count as the library
    spin: Optional[dict] = None                 # build (D-2): collinear spins on the defect ({on, start, moment})
    distort: Optional[dict] = None              # build (D-2): break the symmetry ({amplitude, seed}; with relax)
    like: Optional[dict] = None                 # reference: the defect supercell whose run settings the host copies
    charge: Optional[int] = None                # build / charge (D-3): the charge state (tot_charge; + = fewer electrons)
    metal: Optional[bool] = None                # build: the host is a metal (its own smearing); None: from its elements
    element: Optional[str] = None               # element (D-3): the element whose reference recipe to make


def _defects(body: DefectIn, fn):
    import prayoga_dft.qe_defects as D
    atoms = (body.recipe.get("structure") or {}).get("atoms") or []
    if len(atoms) > EDIT_MAX_ATOMS:
        raise HTTPException(422, f"At most {EDIT_MAX_ATOMS} atoms here.")
    try:
        return fn(D)
    except (D.DefectError, ValueError) as exc:
        raise HTTPException(422, str(exc)[:1].upper() + str(exc)[1:]) from None


@router.post("/defects/sites")
def defect_sites(body: DefectIn, user: User = Depends(current_user)):
    """The host's atoms by symmetry class, its empty places (interstitial sites) and the supercells for a defect
    (the smallest with the periodic images at least ``min_distance`` apart, within the plan's atoms)."""
    limits = _limits(user)
    if not 4.0 <= body.min_distance <= 30.0:
        raise HTTPException(422, "The distance between periodic images is 4 ... 30 Å.")
    max_atoms = int(limits.get("dft.max_atoms") or 128)

    def run(D):
        return {"sites": D.host_sites(body.recipe), "interstitials": D.interstitial_sites(body.recipe),
                "supercells": D.supercell_options(body.recipe, body.min_distance, max(max_atoms, 2))}
    return _defects(body, run)


@router.post("/defects/build")
def defect_build(body: DefectIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The defect supercell recipe: the host repeated by ``matrix``, the ``operations`` applied (vacancy,
    substitution, antisite, interstitial; several: a complex), new elements with the library's pseudopotentials,
    optionally the relaxation; with notes and the defect's description."""
    _limits(user)
    if body.matrix is None or not body.operations:
        raise HTTPException(422, "Give the supercell and at least one defect.")
    lib = _project_lib(db, user, body.project_id)[0]

    def run(D):
        recipe, notes, info = D.make_defect(body.recipe, body.matrix, body.operations, library=lib, relax=body.relax,
                                            spin=body.spin, distort=body.distort, metal=body.metal)
        if body.charge:
            import prayoga_dft.qe_formation as F
            recipe, more = F.with_charge(recipe, body.charge, library=lib, relax=body.relax is not None or None)
            notes, info = notes + more, recipe["defect"]
        return {"recipe": recipe, "notes": notes, "defect": info}
    return _defects(body, run)


@router.post("/defects/reference")
def defect_reference(body: DefectIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The host reference of a defect (D-2): the perfect supercell ``matrix`` of the host ``recipe``, with the run
    settings of the defect supercell ``like`` (cutoffs, k-meshes, smearing, band path) - the host's band edges in
    the same cell for the defect's levels. ``recipe`` may instead be the defect supercell itself (made by the
    builder: it carries its host's recipe and supercell)."""
    _limits(user)
    is_defect = isinstance(body.recipe.get("defect"), dict)
    if body.matrix is None and not is_defect:
        raise HTTPException(422, "Give the supercell.")
    lib = _project_lib(db, user, body.project_id)[0]

    def run(D):
        if is_defect and body.matrix is None:
            recipe, notes, info = D.host_reference_for(body.recipe, library=lib)
        else:
            recipe, notes, info = D.make_host_reference(body.recipe, body.matrix, library=lib, like=body.like)
        return {"recipe": recipe, "notes": notes, "defect": info}
    return _defects(body, run)


DEFECT_RUN_KINDS = KQ.QE_KINDS + (KQ.EXAMPLE_KIND,)   # the runs a defect's levels and formation energy are made of
_STATES_CACHE: dict = {}                         # job id -> states read again from an older run's files
_STATES_CACHE_MAX = 32


def _states(db: Session, user: User, job: Job) -> Optional[dict]:
    """A run's defect states; those of an older version (before the far atoms' alignment) are read again from the
    run's own files (bands, projections, SCF output) - once per server process."""
    import json
    import os
    import tempfile
    import prayoga_dft.qe_defect_states as DS
    from ..storage import get_storage
    f = _result_file(db, user, job, "qe_defect_states.json")
    if f is None:
        return None
    st = json.loads(get_storage().get_bytes(f.key))
    if int(st.get("version") or 1) >= DS.VERSION:
        return st
    if job.id in _STATES_CACHE:
        return _STATES_CACHE[job.id]
    recipe = (job.result or {}).get("relaxed_recipe") or _run_recipe(job)
    files = {n: _result_file(db, user, job, n) for n in ("qe_bands.xml", "qe_projwfc_up", "qe_projwfc_down",
                                                          "qe_scf.out")}
    if recipe is None or files["qe_bands.xml"] is None or files["qe_projwfc_up"] is None:
        return st
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for n, sf in files.items():
                if sf is not None:
                    get_storage().download_to(sf.key, os.path.join(tmp, n))
            new = DS.defect_states(tmp, recipe, summary=(job.result or {}).get("qe") or {})
    except (DS.StatesError, ValueError, OSError, KeyError, IndexError):
        return st
    if len(_STATES_CACHE) >= _STATES_CACHE_MAX:
        _STATES_CACHE.pop(next(iter(_STATES_CACHE)))
    _STATES_CACHE[job.id] = new
    return new


def _host_candidates(db: Session, user: User, job: Job, states: dict) -> list:
    """The project's finished host references of the same host and supercell, newest first."""
    jobs = db.query(Job).filter(Job.project_id == job.project_id, Job.status == "succeeded",
                                Job.kind.in_(DEFECT_RUN_KINDS)).order_by(Job.created_at.desc()).limit(RUNS_MAX).all()
    out = []
    for j in jobs:
        ds = ((j.result or {}).get("qe") or {}).get("defect_states") or {}
        r = _run_recipe(j) or {}
        info = r.get("defect") if isinstance(r.get("defect"), dict) else {}
        if not ds.get("reference") or not info.get("reference"):
            continue
        if info.get("supercell") != states.get("supercell") or (states.get("host") and info.get("host") !=
                                                                 states.get("host")):
            continue
        out.append({"job_id": j.id, "name": r.get("name"), "created_at": j.created_at.isoformat()
                    if j.created_at else None})
    return out


@router.get("/runs/{job_id}/defect_levels")
def run_defect_levels(job_id: str, host: Optional[str] = None, window: float = 2.0,
                      user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A defect supercell run's levels (D-2): the localised states near the gap with their occupation, spin,
    localisation and orbital character, against the host's band edges - of the host reference run ``host``, or of
    the project's newest host reference of the same supercell, or else (or with host=none) the defect cell's own
    bulk-like bands - and
    the moments on the defect. Energies in eV from the host's valence top."""
    import prayoga_dft.qe_defect_states as DS
    _limits(user)
    if not 0.5 <= window <= 6.0:
        raise HTTPException(422, "The window is 0.5 ... 6 eV.")
    job = own_run(db, user, job_id)
    st = _states(db, user, job)
    if st is None:
        raise HTTPException(404, "This run has no defect levels: run a defect supercell made in the Defects tab.")
    if st.get("reference"):
        raise HTTPException(422, "This run is a host reference: open the defect's run to see its levels.")
    cands = _host_candidates(db, user, job, st)
    host_id = None if host == "none" else host or (cands[0]["job_id"] if cands else None)
    host_st = None
    if host_id:
        hj = own_run(db, user, host_id)
        host_st = _states(db, user, hj)
        if host_st is None:
            raise HTTPException(422, "The host run has no states: run the host reference made in the Defects tab.")
    try:
        out = DS.align_levels(st, host_st, window_eV=window)
    except DS.StatesError as exc:
        raise HTTPException(422, str(exc)[:1].upper() + str(exc)[1:]) from None
    out["host_job"] = host_id
    out["host_candidates"] = cands
    return out


# == formation energies and charge states (D-3) ===================================================================
def _formation(fn):
    import prayoga_dft.qe_defects as D
    import prayoga_dft.qe_formation as F
    try:
        return fn(F)
    except (F.FormationError, D.DefectError, ValueError) as exc:
        raise HTTPException(422, str(exc)[:1].upper() + str(exc)[1:]) from None


@router.post("/defects/charge")
def defect_charge(body: DefectIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The defect supercell ``recipe`` in charge state ``charge`` (tot_charge; spins for an odd number of electrons;
    relaxed unless ``relax`` is false - {} or omitted: relaxed)."""
    _limits(user)
    if body.charge is None:
        raise HTTPException(422, "Give the charge state.")
    lib = _project_lib(db, user, body.project_id)[0]

    def run(F):
        recipe, notes = F.with_charge(body.recipe, body.charge, library=lib,
                                      relax=False if body.relax is not None and body.relax.get("off") else True)
        return {"recipe": recipe, "notes": notes, "defect": recipe["defect"]}
    return _formation(run)


@router.post("/defects/element")
def defect_element(body: DefectIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The reference recipe of ``element`` (its standard state: a crystal, or a molecule in a box) for its chemical
    potential, with the run settings of the defect supercell ``recipe``."""
    _limits(user)
    if not body.element:
        raise HTTPException(422, "Give the element.")
    lib = _project_lib(db, user, body.project_id)[0]

    def run(F):
        el = body.element.strip().capitalize()
        recipe, notes = F.element_reference(el, library=lib, like=body.recipe if body.recipe else None)
        return {"recipe": recipe, "notes": notes}
    return _formation(run)


def _energy(db: Session, user: User, job: Job) -> Optional[float]:
    """A run's SCF total energy (eV): its summary's, or read from its qe_scf.out (runs before D-3)."""
    import prayoga_dft.qe_formation as F
    from ..storage import get_storage
    e = ((job.result or {}).get("qe") or {}).get("total_energy_eV")
    if e is not None:
        return float(e)
    f = _result_file(db, user, job, "qe_scf.out")
    if f is None:
        return None
    return F.total_energy_eV(get_storage().get_bytes(f.key).decode("utf-8", "replace"))


def _final_recipe(job: Job) -> Optional[dict]:
    return (job.result or {}).get("relaxed_recipe") or _run_recipe(job)


def _formation_setup(db: Session, user: User, job: Job) -> dict:
    """The project's runs a defect's formation energy is made of: its charge states, the host references, the
    element references (runs of one element), and what the defect needs."""
    import prayoga_dft.qe as Q
    import prayoga_dft.qe_defects as D
    import prayoga_dft.qe_formation as F
    recipe = _final_recipe(job) or {}
    info = recipe.get("defect") if isinstance(recipe.get("defect"), dict) else None
    if not info or info.get("reference"):
        raise HTTPException(422, "Formation energies are for defect supercells made in the Defects tab.")
    jobs = db.query(Job).filter(Job.project_id == job.project_id, Job.status == "succeeded",
                                Job.kind.in_(DEFECT_RUN_KINDS)).order_by(Job.created_at.desc()).limit(RUNS_MAX).all()
    charges, hosts, elements = [], [], {}
    for j in jobs:
        r = _final_recipe(j) or {}
        di = r.get("defect") if isinstance(r.get("defect"), dict) else None
        try:
            comp = F.composition(r)
        except Exception:  # noqa: BLE001  (an old or broken recipe: not offered)
            continue
        item = {"job_id": j.id, "name": r.get("name"), "created_at": j.created_at.isoformat() if j.created_at else None,
                "atoms": sum(comp.values())}
        if di and not di.get("reference"):
            if di.get("label") == info.get("label") and di.get("supercell") == info.get("supercell") \
                    and di.get("host") == info.get("host"):
                q = di.get("charge")
                if q is None:
                    q = int(round(float(((r.get("extra") or {}).get("system") or {}).get("tot_charge", 0) or 0)))
                charges.append(dict(item, q=int(q)))
        elif di and di.get("reference"):
            if di.get("supercell") == info.get("supercell") and di.get("host") == info.get("host"):
                hosts.append(item)
        elif len(comp) == 1 and not di:
            el = next(iter(comp))
            elements.setdefault(el, []).append(item)
    host_comp = {}
    hr = info.get("host_recipe")
    if isinstance(hr, dict):
        try:
            host_comp = F.composition(hr)
        except Exception:  # noqa: BLE001
            host_comp = {}
    added = sorted({o.get("element") for o in info.get("operations") or [] if o.get("element")} - set(host_comp))
    norm, _ = Q.normalize(recipe)
    cell, frac = None, None
    try:
        import prayoga_dft.qe_edit as E
        cell, frac = E._cell_and_frac(norm)
        dims = "2D" if D._vacuum(cell, frac) else "3D"
    except Exception:  # noqa: BLE001
        dims = "3D"
    return {"label": info.get("label"), "host": info.get("host"), "supercell": info.get("supercell"),
            "charges": charges, "hosts": hosts, "elements": elements,
            "needed": sorted(set(host_comp) | set(added)) or sorted(F.composition(recipe)),
            "host_composition": host_comp, "impurities": added, "dimensionality": dims}


@router.get("/runs/{job_id}/formation_setup")
def formation_setup(job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """What a defect run's formation energy can be made of in its project (charge states, host references, element
    references)."""
    _limits(user)
    job = own_run(db, user, job_id)
    return _formation_setup(db, user, job)


class FormationIn(BaseModel):
    job_ids: list[str]                          # the defect's charge-state runs (one per charge)
    host_job: Optional[str] = None              # the host reference (default: the project's newest)
    references: dict[str, str] = {}             # element -> its reference run
    epsilon: Optional[float] = None             # the static dielectric constant (for charged states)
    rich: Optional[str] = None                  # a host of two elements: this element at its reference
    delta: dict[str, float] = {}                # element -> mu - mu_ref (<= 0; impurities, other elements)


@router.post("/defects/formation")
def defect_formation(body: FormationIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The formation energy of a defect against the Fermi level (D-3): its charge-state runs against the host
    reference, the chemical potentials from the element references, the image-charge correction of the charged
    states (the point charge in the periodic cell, screened by ``epsilon``, and the potential alignment on the far
    atoms), and the transition levels."""
    import numpy as np
    import prayoga_dft.qe as Q
    _limits(user)
    if not 1 <= len(body.job_ids) <= 9:
        raise HTTPException(422, "Choose 1 to 9 charge-state runs.")
    if body.epsilon is not None and not 1.0 <= body.epsilon <= 1000.0:
        raise HTTPException(422, "The dielectric constant is 1 ... 1000.")
    jobs = [own_run(db, user, j) for j in dict.fromkeys(body.job_ids)]
    setup = _formation_setup(db, user, jobs[0])
    host_id = body.host_job or (setup["hosts"][0]["job_id"] if setup["hosts"] else None)
    if not host_id:
        raise HTTPException(422, "No host reference of this supercell in the project: make and run it (Defects tab).")
    hjob = own_run(db, user, host_id)
    host_st = _states(db, user, hjob)
    if host_st is None or not host_st.get("reference"):
        raise HTTPException(422, "The host run is not a host reference.")
    e_host = _energy(db, user, hjob)
    he = dict(host_st.get("edges") or {})
    if e_host is None:
        raise HTTPException(422, "The host reference has no total energy.")
    if he.get("vbm_eV") is None or not he.get("gap_eV") or he["gap_eV"] <= 0:      # a metal: E_F is the reference
        he = {"vbm_eV": host_st.get("fermi_eV") or 0.0, "gap_eV": 0.0}
    warn = []

    def run(F):
        hrec = _final_recipe(hjob)
        hcomp = F.composition(hrec)
        hinfo = hrec.get("defect") or {}
        cells = int(hinfo.get("cells") or 1)
        prim = {el: n // cells for el, n in hcomp.items()}
        if any(n % cells for n in hcomp.values()):
            raise F.FormationError("the host reference's atoms are not a whole number of host cells")
        e_cell = e_host / cells
        hnorm, _ = Q.normalize(hrec)
        files = {s["element"]: s["pseudo"] for s in hnorm["species"]}
        cut = hnorm["cutoffs"]["ecutwfc"]
        refs, ref_rows = {}, []
        for el, jid in body.references.items():
            rj = own_run(db, user, jid)
            rr = _final_recipe(rj)
            comp = F.composition(rr)
            if set(comp) != {el}:
                raise F.FormationError(f"the run chosen for {el} is not of {el} alone")
            e = _energy(db, user, rj)
            if e is None:
                raise F.FormationError(f"the {el} reference run has no total energy")
            rn, _ = Q.normalize(rr)
            if el in files and rn["species"][0]["pseudo"] != files[el]:
                warn.append(f"{el}: its reference uses {rn['species'][0]['pseudo']}, the host {files[el]} - the "
                            "energies are not comparable")
            if abs(rn["cutoffs"]["ecutwfc"] - cut) > 1e-6:
                warn.append(f"{el}: its reference's cutoff is {rn['cutoffs']['ecutwfc']:g} Ry, the host's {cut:g} Ry")
            refs[el] = e / comp[el]
            ref_rows.append({"element": el, "job_id": jid, "name": rr.get("name"),
                             "energy_per_atom_eV": round(e / comp[el], 5)})
        delta = dict(body.delta)
        for el in setup["impurities"]:
            delta.setdefault(el, 0.0)
        changed = set()
        for j in jobs:
            comp = F.composition(_final_recipe(j))
            changed |= {el for el in set(comp) | set(hcomp) if comp.get(el, 0) != hcomp.get(el, 0)}
        if changed:
            chem = F.chemical_potentials(prim, e_cell, refs, rich=body.rich, delta=delta)
        else:                                      # the same atoms as the host (a charge state of it): no mu needed
            chem = {"mu": {}, "formation_enthalpy_eV": None, "warnings": []}
        warn.extend(chem["warnings"])
        mu = {el: v["mu"] for el, v in chem["mu"].items()}
        far_h = (host_st.get("far") or {}).get("elements") or {}
        charges = []
        for j in jobs:
            rec = _final_recipe(j)
            info = rec.get("defect") or {}
            if info.get("label") != setup["label"] or info.get("supercell") != setup["supercell"]:
                raise F.FormationError(f"{rec.get('name')}: another defect or supercell than {setup['label']}")
            q = info.get("charge")
            if q is None:
                q = int(round(float(((rec.get("extra") or {}).get("system") or {}).get("tot_charge", 0) or 0)))
            e = _energy(db, user, j)
            if e is None:
                raise F.FormationError(f"{rec.get('name')}: no total energy")
            n2, _ = Q.normalize(rec)
            if abs(n2["cutoffs"]["ecutwfc"] - cut) > 1e-6:
                warn.append(f"{rec.get('name')}: cutoff {n2['cutoffs']['ecutwfc']:g} Ry, the host's {cut:g} Ry")
            item = {"q": int(q), "energy_eV": e, "composition": F.composition(rec), "label": info.get("label"),
                    "job_id": j.id, "name": rec.get("name")}
            st = _states(db, user, j) if q else None
            per = ((st or {}).get("far") or {}).get("per_atom") or []
            if q and per and far_h:
                import prayoga_dft.qe_edit as E
                cell, frac = E._cell_and_frac(n2)
                cart = frac @ cell
                item["far"] = [(cart[p["atom"] - 1], far_h[p["element"]]["energy_eV"] - p["energy_eV"])
                               for p in per if p["element"] in far_h and p["atom"] <= len(cart)]
                item["cell"] = cell
                item["centre"] = np.asarray(info.get("center") or [0.5, 0.5, 0.5], float) @ cell
                item["min_image"] = float(info.get("image_distance_A") or min(np.linalg.norm(cell, axis=1)))
            charges.append(item)
        res = F.formation_energies(charges, {"energy_eV": e_host, "composition": hcomp, "vbm_eV": he["vbm_eV"],
                                             "gap_eV": he["gap_eV"]}, mu, epsilon=body.epsilon,
                                   dims=setup["dimensionality"])
        names = {c["job_id"]: c["name"] for c in charges}
        for r in res["charges"]:
            r["name"] = names.get(r["job_id"])
        res["warnings"] = warn + res["warnings"]
        res.update({"label": setup["label"], "host_job": host_id, "chemical_potentials": chem["mu"],
                    "formation_enthalpy_eV": chem["formation_enthalpy_eV"], "references": ref_rows,
                    "host_cell": prim, "rich": body.rich})
        return res
    return _formation(run)


# == surfaces and adsorbates (D-4) ===============================================================================
class SurfaceIn(BaseModel):
    recipe: dict
    miller: Optional[list] = None               # options / build: (h k l) of the conventional cell
    layers: int = 6                             # atomic layers
    vacuum: float = 20.0                        # Å
    termination: int = 0                        # build: an index of the options' terminations
    symmetric: bool = False                     # the two faces made alike (perhaps not stoichiometric)
    supercell: Optional[list] = None            # build: the in-plane supercell ([n1, n2] or 2 x 2)
    fix: str = "bottom"                         # build: the layers held fixed: bottom | middle | none
    fixed_layers: Optional[int] = None          # build: how many (default half)
    relax: Optional[dict] = None                # build / adsorbate: the relaxation ({} for the defaults; None: none)
    dipole: Optional[bool] = None               # build: the dipole correction (None: when the faces differ)
    adsorbates: Optional[list] = None           # adsorbate: [{species, site | position, height}]
    height: Optional[float] = None              # sites: the height of the places above the top layer (Å)
    kind: Optional[str] = None                  # reference: bulk | clean | molecule
    species: Optional[str] = None               # reference (molecule): a molecule or an element
    project_id: Optional[str] = None


def _surfaces(body: SurfaceIn, fn):
    import prayoga_dft.qe_surfaces as S
    atoms = (body.recipe.get("structure") or {}).get("atoms") or []
    if len(atoms) > EDIT_MAX_ATOMS:
        raise HTTPException(422, f"At most {EDIT_MAX_ATOMS} atoms here.")
    try:
        return fn(S)
    except (S.SurfaceError, ValueError) as exc:
        raise HTTPException(422, str(exc)[:1].upper() + str(exc)[1:]) from None


@router.post("/surfaces/options")
def surface_options(body: SurfaceIn, user: User = Depends(current_user)):
    """The terminations of a bulk crystal's (h k l) surface: what each exposes on top and at the bottom, whether
    the faces are alike, stoichiometric, polar; the in-plane cell."""
    _limits(user)
    if body.miller is None:
        raise HTTPException(422, "Give the Miller index (h k l).")
    return _surfaces(body, lambda S: S.surface_options(body.recipe, body.miller, body.layers, body.symmetric,
                                                       body.vacuum))


@router.post("/surfaces/build")
def surface_build(body: SurfaceIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The slab recipe of a bulk crystal's (h k l) surface (layers, vacuum, termination, in-plane supercell, fixed
    layers, relaxation, dipole correction), with notes and the surface's description."""
    _limits(user)
    if body.miller is None:
        raise HTTPException(422, "Give the Miller index (h k l).")
    lib = _project_lib(db, user, body.project_id)[0]

    def run(S):
        recipe, notes, info = S.make_slab(body.recipe, body.miller, layers=body.layers, vacuum=body.vacuum,
                                          termination=body.termination, symmetric=body.symmetric,
                                          supercell=body.supercell, fix=body.fix, fixed_layers=body.fixed_layers,
                                          relax=body.relax, dipole=body.dipole, library=lib)
        return {"recipe": recipe, "notes": notes, "surface": info}
    return _surfaces(body, run)


@router.post("/surfaces/sites")
def surface_sites(body: SurfaceIn, user: User = Depends(current_user)):
    """The adsorption sites of a clean slab's top face: on-top, bridge, fcc and hcp hollows (with their heights)."""
    _limits(user)
    return _surfaces(body, lambda S: S.adsorption_sites(body.recipe, body.height))


@router.post("/surfaces/adsorbate")
def surface_adsorbate(body: SurfaceIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A clean slab with adsorbates (atoms or small molecules at its sites), relaxed with the slab's fixed layers."""
    _limits(user)
    if not body.adsorbates:
        raise HTTPException(422, "Give at least one adsorbate.")
    lib = _project_lib(db, user, body.project_id)[0]

    def run(S):
        recipe, notes, info = S.make_adsorbate(body.recipe, body.adsorbates, library=lib,
                                               relax=body.relax if body.relax is not None else True)
        return {"recipe": recipe, "notes": notes, "surface": info}
    return _surfaces(body, run)


@router.post("/surfaces/reference")
def surface_reference(body: SurfaceIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A reference of a surface run: kind bulk (the oriented bulk of a clean slab: its surface energy), clean (the
    clean slab with an adsorbate run's settings) or molecule (a gas-phase molecule, or an element's reference, with
    the run's cutoffs and pseudopotentials)."""
    _limits(user)
    lib = _project_lib(db, user, body.project_id)[0]
    kind = (body.kind or "").lower()

    def run(S):
        if kind == "bulk":
            recipe, notes, info = S.make_bulk_reference(body.recipe, library=lib)
        elif kind == "clean":
            recipe, notes, info = S.clean_reference_for(body.recipe, library=lib)
        elif kind == "molecule":
            if not body.species:
                raise S.SurfaceError("give the molecule or element")
            recipe, notes = S.molecule_reference(body.species, library=lib, like=body.recipe)
            info = recipe.get("surface")
        else:
            raise S.SurfaceError("kind: bulk, clean or molecule")
        return {"recipe": recipe, "notes": notes, "surface": info}
    return _surfaces(body, run)


def _surface_of(job: Job) -> dict:
    r = _final_recipe(job) or {}
    return r.get("surface") if isinstance(r.get("surface"), dict) else {}


@router.get("/runs/{job_id}/work_function")
def run_work_function(job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A slab run's planar-averaged potential and work function (pp.x after the SCF; D-4)."""
    import json
    from ..storage import get_storage
    _limits(user)
    job = own_run(db, user, job_id)
    f = _result_file(db, user, job, "qe_potential.json")
    if f is None:
        raise HTTPException(404, "This run has no potential profile: run a slab made in the Surfaces tab.")
    out = json.loads(get_storage().get_bytes(f.key).decode("utf-8"))
    info = _surface_of(job)
    out["surface"] = {k: info.get(k) for k in ("kind", "label", "host", "miller", "layers", "adsorbate_label",
                                               "coverage_ML", "dipole")}
    return out


def _surface_setup(db: Session, user: User, job: Job) -> dict:
    """The project's runs a surface run's energies are made of: oriented bulk references, clean slabs, slabs with
    adsorbates, gas molecules and element references."""
    import prayoga_dft.qe_formation as F
    info = _surface_of(job)
    if not info:
        raise HTTPException(422, "Surface and adsorption energies are for slabs made in the Surfaces tab.")
    jobs = db.query(Job).filter(Job.project_id == job.project_id, Job.status == "succeeded",
                                Job.kind.in_(DEFECT_RUN_KINDS)).order_by(Job.created_at.desc()).limit(RUNS_MAX).all()
    out = {"bulk": [], "clean": [], "adsorbate": [], "molecules": {}, "elements": {}}
    same = lambda a: (a.get("host") == info.get("host") and a.get("label") == info.get("label")  # noqa: E731
                      and a.get("supercell") == info.get("supercell"))
    for j in jobs:
        r = _final_recipe(j) or {}
        si = r.get("surface") if isinstance(r.get("surface"), dict) else {}
        try:
            comp = F.composition(r)
        except Exception:  # noqa: BLE001  (an old or broken recipe: not offered)
            continue
        item = {"job_id": j.id, "name": r.get("name"), "created_at": j.created_at.isoformat() if j.created_at else None,
                "atoms": sum(comp.values())}
        kind = si.get("kind")
        if kind == "bulk" and same(si):
            out["bulk"].append(item)
        elif kind == "slab" and same(si):
            out["clean"].append(dict(item, layers=si.get("layers"), reference=bool(si.get("reference"))))
        elif kind == "adsorbate" and same(si):
            out["adsorbate"].append(dict(item, adsorbates=[a.get("species") for a in si.get("adsorbates") or []],
                                         label=si.get("adsorbate_label")))
        elif kind == "molecule":
            out["molecules"].setdefault(si.get("species"), []).append(item)
        elif not si and not r.get("defect") and len(comp) == 1:
            out["elements"].setdefault(next(iter(comp)), []).append(item)
    out["kind"] = info.get("kind")
    out["needed"] = sorted({a.get("species") for a in info.get("adsorbates") or []})
    return out


@router.get("/runs/{job_id}/surface_setup")
def surface_setup(job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """What a slab run's surface energy or adsorption energy can be made of in its project."""
    _limits(user)
    return _surface_setup(db, user, own_run(db, user, job_id))


class SurfaceEnergyIn(BaseModel):
    slab_job: str
    bulk_job: Optional[str] = None              # the oriented bulk reference (default: the project's newest)


@router.post("/surfaces/energy")
def surface_energy(body: SurfaceEnergyIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The surface energy of a clean stoichiometric slab against its oriented bulk reference (D-4): of the
    unrelaxed faces and with the relaxation (only the top face relaxed when the bottom layers are held fixed)."""
    import prayoga_dft.qe_formation as F
    import prayoga_dft.qe_surfaces as S
    _limits(user)
    job = own_run(db, user, body.slab_job)
    info = _surface_of(job)
    if info.get("kind") != "slab":
        raise HTTPException(422, "The surface energy is of a clean slab made in the Surfaces tab.")
    setup = _surface_setup(db, user, job)
    bulk_id = body.bulk_job or (setup["bulk"][0]["job_id"] if setup["bulk"] else None)
    if not bulk_id:
        raise HTTPException(422, "No oriented bulk reference of this slab in the project: make and run it "
                                 "(Surfaces tab).")
    bjob = own_run(db, user, bulk_id)
    e_s, e_b = _energy(db, user, job), _energy(db, user, bjob)
    if e_s is None or e_b is None:
        raise HTTPException(422, "A run has no total energy.")
    relax = ((job.result or {}).get("qe") or {}).get("relax") or {}
    rec = _final_recipe(job) or {}
    relaxed = bool(relax)
    both = relaxed and info.get("fix") in ("middle", "none") and bool(info.get("symmetric"))
    try:
        res = S.surface_energy({"energy_eV": e_s, "composition": F.composition(rec), "area_A2": info["area_A2"],
                                "energy_change_eV": relax.get("energy_change_eV") or 0.0, "both_relaxed": both},
                               {"energy_eV": e_b, "composition": F.composition(_final_recipe(bjob))})
    except S.SurfaceError as exc:
        raise HTTPException(422, str(exc)[:1].upper() + str(exc)[1:]) from None
    warn = []
    n_s, n_b = KQ._Q().normalize(rec)[0], KQ._Q().normalize(_final_recipe(bjob))[0]
    if abs(n_s["cutoffs"]["ecutwfc"] - n_b["cutoffs"]["ecutwfc"]) > 1e-6:
        warn.append("the slab and the bulk reference have different cutoffs: the energies are not comparable")
    if relaxed and not both and info.get("fix") == "middle":
        warn.append("the faces differ: the surface energy is their average")
    return dict(res, slab_job=job.id, bulk_job=bulk_id, label=info.get("label"), host=info.get("host"),
                warnings=warn)


class AdsorptionIn(BaseModel):
    job_id: str                                 # the slab with adsorbates
    clean_job: Optional[str] = None             # the clean slab (default: the project's newest clean reference)
    references: dict[str, str] = {}             # species (molecule or element) -> its reference run


@router.post("/surfaces/adsorption")
def adsorption_energy(body: AdsorptionIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The adsorption energy per adsorbate (D-4): E(slab + adsorbates) - E(clean slab) - the gas references (a
    molecule's run; an element's reference per atom, e.g. 1/2 O2), and the change of the work function."""
    import prayoga_dft.qe_formation as F
    import prayoga_dft.qe_surfaces as S
    _limits(user)
    job = own_run(db, user, body.job_id)
    info = _surface_of(job)
    if info.get("kind") != "adsorbate":
        raise HTTPException(422, "The adsorption energy is of a slab with adsorbates made in the Surfaces tab.")
    setup = _surface_setup(db, user, job)
    clean_id = body.clean_job or next((c["job_id"] for c in setup["clean"] if c.get("reference")), None) or \
        (setup["clean"][0]["job_id"] if setup["clean"] else None)
    if not clean_id:
        raise HTTPException(422, "No clean slab of this surface in the project: make and run its clean reference.")
    cjob = own_run(db, user, clean_id)
    species = [a.get("species") for a in info.get("adsorbates") or []]
    refs, rows = {}, []
    for sp in sorted(set(species)):
        jid = body.references.get(sp) or next((m["job_id"] for m in setup["molecules"].get(sp, [])), None) or \
            next((m["job_id"] for m in setup["elements"].get(sp, [])), None)
        if not jid:
            raise HTTPException(422, f"No reference run for {sp}: make and run it (Surfaces tab, references).")
        rj = own_run(db, user, jid)
        e = _energy(db, user, rj)
        if e is None:
            raise HTTPException(422, f"The {sp} reference has no total energy.")
        comp = F.composition(_final_recipe(rj))
        si = _surface_of(rj)
        if si.get("kind") == "molecule":
            refs[sp] = e
        elif set(comp) == {sp}:
            refs[sp] = e / comp[sp]
        else:
            raise HTTPException(422, f"The run chosen for {sp} is neither the molecule nor the element.")
        rows.append({"species": sp, "job_id": jid, "name": (_final_recipe(rj) or {}).get("name"),
                     "energy_eV": round(refs[sp], 6)})
    e_ads, e_clean = _energy(db, user, job), _energy(db, user, cjob)
    if e_ads is None or e_clean is None:
        raise HTTPException(422, "A run has no total energy.")
    try:
        res = S.adsorption_energy({"energy_eV": e_ads, "composition": F.composition(_final_recipe(job))},
                                  {"energy_eV": e_clean, "composition": F.composition(_final_recipe(cjob))},
                                  species, refs)
    except S.SurfaceError as exc:
        raise HTTPException(422, str(exc)[:1].upper() + str(exc)[1:]) from None
    wf_a = ((job.result or {}).get("qe") or {}).get("surface") or {}
    wf_c = ((cjob.result or {}).get("qe") or {}).get("surface") or {}
    if wf_a.get("work_function_eV") is not None and wf_c.get("work_function_eV") is not None:
        res["work_function_change_eV"] = round(wf_a["work_function_eV"] - wf_c["work_function_eV"], 4)
    warn = []
    na, nc = KQ._Q().normalize(_final_recipe(job))[0], KQ._Q().normalize(_final_recipe(cjob))[0]
    if abs(na["cutoffs"]["ecutwfc"] - nc["cutoffs"]["ecutwfc"]) > 1e-6:
        warn.append("the slab with adsorbates and the clean slab have different cutoffs")
    if na["scf"]["kmesh"] != nc["scf"]["kmesh"]:
        warn.append("the slab with adsorbates and the clean slab have different k-meshes")
    return dict(res, job_id=job.id, clean_job=clean_id, reference_runs=rows, label=info.get("adsorbate_label"),
                coverage_ML=info.get("coverage_ML"), sites=[a.get("kind") for a in info.get("adsorbates") or []],
                warnings=warn)
