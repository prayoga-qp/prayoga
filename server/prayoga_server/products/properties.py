# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Properties: physical properties of any common tight-binding model (``prayoga_properties``, phase M3b).

One job kind per family of calculators:

  ``properties.electronic``  bands with weights, DOS / PDOS, band edges, effective masses, model comparison
  ``properties.geometric``   Berry curvature, spin Berry curvature, Wilson loops, Chern numbers, AHC, SHC
  ``properties.model``       the project's model (a fit, Wannier90 files, a model file: NEGF's negf.model job)
  ``properties.modify``      the model with modifiers (NEGF's negf.modify job)

A job takes ``{"model_file": <file id>, "calculations": [{"calculator": "<family>.<name>", "inputs": {...},
"engine": "native"}, ...]}`` (``engine``: optional, one of the calculator's engines - "wannierberri" for the Berry
curvature, spin Berry curvature, AHC and SHC - that can be used here; with it, ``prepare_calculations`` adds
``_w90``, the postw90 files of the model's Wannier run, for WannierBerri's w90 route)
(up to MAX_CALCULATIONS of one family; they share one Bloch kernel, so H(R) is gathered once and eigenstates are
reused). ``electronic.compare`` names its other models by file id in ``inputs.models``. The inputs are checked when
the job is queued; the model's requirements and the cost (k-points, orbitals, sweep points) against the plan when it
runs (the API process does not load the model at submission - ``POST /api/properties/check`` does that for the form).

The limits ``skfitter.properties`` and ``skfitter.max_property_kpoints`` are now ``properties.geometric.enabled`` and
``properties.max_kpoints`` (SKFitter's step 4 uses them too, until it retires); an admin's settings move with them.
"""
from __future__ import annotations

import io
import os
import shutil
import zipfile
from typing import Optional

from .. import access as A
from .. import figures as FIG
from ..entitlements import LimitSpec, at_most, register, rename, require
from . import JobKind, register_job
from ..model_files import read_model

register(
    LimitSpec("properties.enabled", "Properties", "bool", False, {"base": True, "advanced": True},
              help="Physical properties of tight-binding models (Slater-Koster fits, Wannier90, uploaded)."),
    LimitSpec("properties.electronic.enabled", "Properties: electronic structure", "bool", False,
              {"base": True, "advanced": True}, help="Bands with weights, DOS, band edges, effective masses, comparison."),
    LimitSpec("properties.geometric.enabled", "Properties: Berry phase and topology", "bool", False,
              {"base": False, "advanced": True},
              help="Berry curvature, spin Berry curvature, Wilson loops, Chern numbers, AHC, SHC (also the Slater-Koster fit's "
                   "property step and its Wannier90 / WannierBerri export)."),
    LimitSpec("properties.optical.enabled", "Properties: optics", "bool", False, {"base": False, "advanced": True},
              help="Optical conductivity (postw90.x on a Wannier run's own files, on the Quantum ESPRESSO worker)."),
    LimitSpec("properties.boltzmann.enabled", "Properties: Boltzmann transport", "bool", False,
              {"base": False, "advanced": True},
              help="Conductivity, Seebeck and thermal coefficients (postw90.x's BoltzWann on a Wannier run's own files)."),
    LimitSpec("properties.max_kpoints", "Properties: k-points per calculation", "int", 10_000,
              {"base": 64_000, "advanced": 2_000_000}, unit="k-points",
              help="k-mesh (or path) size of one calculation, times the shifted meshes of a temperature scan."),
    LimitSpec("properties.max_matrix", "Properties: model size", "int", 48, {"base": 48, "advanced": 400},
              unit="orbitals", help="Orbitals per cell, with spin."),
    LimitSpec("properties.max_sweep_points", "Properties: points of an energy or temperature sweep", "int", 401,
              {"base": 401, "advanced": 5001}, unit="points"),
)
rename("skfitter.properties", "properties.geometric.enabled")
rename("skfitter.max_property_kpoints", "properties.max_kpoints")

FAMILY_KINDS = {"properties.electronic": "electronic", "properties.geometric": "geometric",
                "properties.optical": "optical", "properties.boltzmann": "boltzmann"}
MAX_CALCULATIONS = 8
CONTENT_TYPES = {".csv": "text/csv", ".json": "application/json"}


def _P():
    import prayoga_properties as P                  # numpy / scipy only
    return P


def check_calculations(family: str, params: dict, limits: dict) -> dict:
    """The job's calculations with their inputs checked and filled (no model needed)."""
    require(limits, "properties.enabled")
    require(limits, f"properties.{family}.enabled")
    if not isinstance(params, dict) or set(params) - {"model_file", "calculations", "_w90", "recipe"}:
        raise ValueError("params: {model_file, calculations, recipe}")
    if not isinstance(params.get("model_file"), str) or not params["model_file"]:
        raise ValueError("Choose the model first.")
    calcs = params.get("calculations")
    if not isinstance(calcs, list) or not calcs:
        raise ValueError("calculations: a list of at least one {calculator, inputs}")
    if len(calcs) > MAX_CALCULATIONS:
        raise ValueError(f"At most {MAX_CALCULATIONS} calculations per job.")
    P = _P()
    out = []
    for n, c in enumerate(calcs):
        if not isinstance(c, dict) or set(c) - CALC_KEYS:
            raise ValueError(f"calculation {n + 1}: {{calculator, inputs, engine}}")
        try:
            calc = P.get(str(c.get("calculator")))
        except ValueError as exc:
            raise ValueError(f"calculation {n + 1}: {exc}") from None
        if calc.family != family:
            raise ValueError(f"calculation {n + 1}: {calc.id} is not a {family} property")
        try:
            inputs = calc.check(None, c.get("inputs") or {})
        except ValueError as exc:
            raise ValueError(f"{calc.title}: {exc}") from None
        _check_sweeps(calc.id, inputs, limits)
        engine = check_engine(calc, c.get("engine"))
        item = {"calculator": calc.id, "inputs": inputs, **({"engine": engine} if engine != "native" else {})}
        if c.get("check") is not None:
            from prayoga_properties.recipe import checks_of
            item["check"] = checks_of(c["check"])
        if c.get("note") is not None:
            item["note"] = str(c["note"])[:2000]
        if c.get("index") is not None:
            if not isinstance(c["index"], int) or isinstance(c["index"], bool) or c["index"] < 0:
                raise ValueError(f"calculation {n + 1}: index: a whole number from 0")
            item["index"] = c["index"]
        out.append(item)
    w90 = params.get("_w90") if any(c.get("engine") in ("wannierberri", "postw90") for c in out) else None
    recipe = check_recipe_meta(params["recipe"]) if params.get("recipe") is not None else None
    return {"model_file": params["model_file"], "calculations": out, **({"_w90": w90} if w90 else {}),
            **({"recipe": recipe} if recipe else {})}


CALC_KEYS = {"calculator", "inputs", "engine", "index", "note", "check"}
RECIPE_KEYS = {"id", "name", "sha256", "count", "part", "parts", "remaining", "model_file", "selected", "skipped"}
MAX_RECIPE_PARTS = 50


def check_recipe_meta(meta) -> dict:
    """The recipe part a job belongs to (a Properties recipe queues one job per run of same-family calculations, one
    after the other): {id, name, sha256, count, part, parts, remaining: [{family, calculations}] after this one} and,
    for a run of chosen calculations, selected (their 0-based indices in the recipe) and skipped ([{index, calculator,
    reason, checks}]: "skipped by choice" or why it could not run here); model_file: the model the recipe runs on."""
    import re as _re
    if not isinstance(meta, dict) or set(meta) - RECIPE_KEYS:
        raise ValueError(f"recipe: {{{', '.join(sorted(RECIPE_KEYS))}}}")
    if not isinstance(meta.get("id"), str) or not _re.fullmatch(r"[A-Za-z0-9_-]{1,64}", meta["id"]):
        raise ValueError("recipe.id: 1-64 letters, digits, _ or -")
    if not isinstance(meta.get("sha256"), str) or not _re.fullmatch(r"[0-9a-f]{64}", meta["sha256"]):
        raise ValueError("recipe.sha256: 64 hexadecimal digits")
    for k in ("count", "part", "parts"):
        if not isinstance(meta.get(k), int) or isinstance(meta.get(k), bool) or meta[k] < 1:
            raise ValueError(f"recipe.{k}: a whole number from 1")
    if meta["parts"] > MAX_RECIPE_PARTS or meta["part"] > meta["parts"]:
        raise ValueError(f"recipe: at most {MAX_RECIPE_PARTS} parts, part ≤ parts")
    rest = meta.get("remaining") or []
    if not isinstance(rest, list) or len(rest) != meta["parts"] - meta["part"] or not all(
            isinstance(r, dict) and r.get("family") in {k.split(".")[1] for k in FAMILY_KINDS}
            and isinstance(r.get("calculations"), list) and r["calculations"] for r in rest):
        raise ValueError("recipe.remaining: the later parts [{family, calculations}]")
    name = meta.get("name")
    out = {"id": meta["id"], "name": str(name)[:200] if name else None, "sha256": meta["sha256"],
           "count": meta["count"], "part": meta["part"], "parts": meta["parts"], "remaining": rest}
    n = meta["count"]

    def _index(i):
        return isinstance(i, int) and not isinstance(i, bool) and 0 <= i < n
    if "selected" in meta:
        sel = meta["selected"]
        if not isinstance(sel, list) or not sel or not all(_index(i) for i in sel) or len(set(sel)) != len(sel):
            raise ValueError("recipe.selected: the chosen calculations' indices (0 to count - 1, each once)")
        out["selected"] = sorted(sel)
    if "skipped" in meta:
        sk = meta["skipped"]
        if not isinstance(sk, list) or not all(
                isinstance(x, dict) and set(x) <= {"index", "calculator", "reason", "checks"} and _index(x.get("index"))
                and isinstance(x.get("calculator"), str) and isinstance(x.get("reason", ""), str)
                and isinstance(x.get("checks", 0), int) for x in sk):
            raise ValueError("recipe.skipped: [{index, calculator, reason, checks}]")
        if {x["index"] for x in sk} & set(out.get("selected") or []):
            raise ValueError("recipe.skipped: a calculation is both selected and skipped")
        out["skipped"] = [{"index": x["index"], "calculator": x["calculator"][:100],
                           "reason": str(x.get("reason") or "skipped by choice")[:500],
                           "checks": int(x.get("checks") or 0)} for x in sk]
    if "model_file" in meta:
        if not isinstance(meta["model_file"], str) or not _re.fullmatch(r"[A-Za-z0-9_-]{1,64}", meta["model_file"]):
            raise ValueError("recipe.model_file: a file id")
        out["model_file"] = meta["model_file"]
    return out


def after_calculations(factory, job_id: str, status: str) -> None:
    """A finished part of a Properties recipe: queue the next part (as its owner, with the limits of now). When it
    cannot be queued, the finished job's result says why (``recipe_stopped``); a failed or cancelled part stops the
    recipe."""
    from ..models import Job, Project, User
    from . import JOB_KINDS
    with factory() as s:
        job = s.get(Job, job_id)
        meta = (job.params or {}).get("recipe") if job is not None else None
        if not meta or status != "succeeded" or not meta.get("remaining"):
            return
        nxt, rest = meta["remaining"][0], meta["remaining"][1:]
        params = {"model_file": job.params["model_file"], "calculations": nxt["calculations"],
                  "recipe": {**meta, "part": int(meta["part"]) + 1, "remaining": rest}}
        user = s.get(User, job.owner_id)
        project = s.get(Project, job.project_id) if job.project_id else None
        from ..api.jobs import queue_job
        try:
            if project is not None and not A.allows(A.role_of(s, user, project), "run"):
                raise ValueError("whoever started the recipe may no longer run jobs in this project")
            queue_job(s, user, JOB_KINDS[f"properties.{nxt['family']}"], project, params)
        except Exception as exc:  # noqa: BLE001  (limits of now, the queue: the recipe stops, the reason is kept)
            s.rollback()
            job = s.get(Job, job_id)
            why = getattr(exc, "detail", None) or str(exc)
            job.result = {**(job.result or {}),
                          "recipe_stopped": f"Part {int(meta['part']) + 1} of the recipe was not queued: {why}"}
            s.commit()


QE_QUEUE = "qe"                  # postw90.x runs where the Wannier runs were made: the Quantum ESPRESSO worker


def postw90_status() -> dict:
    """The postw90 engine as this server offers it: on the QE worker (next to the wannier90.x that made the runs),
    not in the API process."""
    from ..config import get_settings
    if get_settings().qe_available:
        return {"ok": True, "title": "postw90.x (Wannier90)", "version": "Wannier90 postw90.x (QE worker)",
                "message": ""}
    return {"ok": False, "title": "postw90.x (Wannier90)", "version": None,
            "message": "postw90.x runs on the Quantum ESPRESSO worker, which this server does not have."}


def check_engine(calc, engine) -> str:
    """The engine of a calculation ("native" when not given): one of the calculator's, usable here."""
    engine = calc.engines[0] if engine in (None, "") or (engine == "native" and "native" not in calc.engines) \
        else engine
    if not isinstance(engine, str) or engine not in calc.engines:
        raise ValueError(f"{calc.title}: engine {engine!r} is not available (engines: {', '.join(calc.engines)})")
    try:
        engine_usable(engine)
    except ValueError as exc:
        raise ValueError(f"{calc.title}: {exc}") from None
    return engine


def engine_usable(engine: str) -> None:
    """ValueError when this server cannot run ``engine``: postw90.x as the QE worker offers it (postw90_status, not
    looked for in this process), the others as this process finds them (engines.check)."""
    if engine == "native":
        return
    if engine == "postw90":
        st = postw90_status()
        if not st["ok"]:
            raise ValueError(st["message"])
        return
    from prayoga_properties import engines
    engines.check(engine)


SWEEPS = ("geometric.ahc", "geometric.shc")       # each point of these is a Fermi-sea sum (a DOS grid is free)


def _check_sweeps(calc_id: str, inputs: dict, limits: dict) -> None:
    if calc_id not in SWEEPS:
        return
    if isinstance(inputs.get("energies"), dict) and inputs.get("mode", "efermi") == "efermi":
        at_most(limits, "properties.max_sweep_points", int(inputs["energies"]["n"]) + 1, "Fermi energies")
    if inputs.get("mode") == "temperature" and inputs.get("temperatures"):
        at_most(limits, "properties.max_sweep_points", len(inputs["temperatures"]), "Temperatures")


def check_cost(model, calc_id: str, inputs: dict, limits: dict, engine: str = "native") -> dict:
    """Requirements and the cost of one calculation on this model against the plan: {issues, cost, within, refused}
    (refused: the reason when it cannot run)."""
    P = _P()
    calc = P.get(calc_id)
    issues = [i.to_dict() for i in calc.issues(model)]
    out = {"calculator": calc_id, "issues": issues, "refused": None, "cost": None}
    errors = [i for i in issues if i["level"] == "error"]
    if errors:
        out["refused"] = errors[0]["message"]
        return out
    try:
        cost = calc.cost(model, calc.check(model, inputs))
        if engine != "native":
            from prayoga_properties import engines
            cost = engines.adjust_cost(engine, calc_id, cost)
    except ValueError as exc:
        out["refused"] = str(exc)
        return out
    out["cost"] = cost.to_dict()
    for key, value, what in (("properties.max_kpoints", cost.kpoints, "k-points"),
                             ("properties.max_matrix", cost.matrix, "Model size")):
        allowed = limits.get(key)
        if allowed is not None and value > allowed:
            out["refused"] = f"{what}: {value} needed, your plan allows {allowed}."
            out["limit"] = key
    return out


# == WannierBerri's w90 route: the postw90 files of the model's Wannier run ==========================================
WB_CACHE_KEEP = 4                                  # built WannierBerri systems kept per worker (save_npz folders)


def prepare_calculations(db, user, project, params: dict) -> dict:
    """With a WannierBerri calculation: the postw90 files of the Wannier run the project's model comes from
    (``_w90``; nothing when it has none), found through the model file's job."""
    if not isinstance(params, dict):
        return params
    params = {k: v for k, v in params.items() if not str(k).startswith("_")}
    calcs = params.get("calculations")

    def external(c):                                     # named, or the calculator's only engines (postw90)
        if not isinstance(c, dict):
            return False
        if c.get("engine") in ("wannierberri", "postw90"):
            return True
        try:
            return "native" not in _P().get(str(c.get("calculator"))).engines and not c.get("engine")
        except ValueError:
            return False
    if isinstance(calcs, list) and any(external(c) for c in calcs):
        info = wannier_files_of(db, user, params.get("model_file"))
        if info:
            params["_w90"] = info
    return params


def wannier_files_of(db, user, model_file) -> dict | None:
    """{file, job, seed, efermi, spin, ryoo, run_model_file, use_ws_distance, symmetry} of the Wannier run behind
    this model file, {"unusable": why} when the model is not the run's own (modified or made again), None without a
    run or postw90 files."""
    from ..models import Job, StoredFile
    f = db.get(StoredFile, str(model_file)) if model_file else None
    if f is None or not A.can(db, user, f, "view") or not f.job_id:
        return None
    job, why = db.get(Job, f.job_id), None
    for _ in range(8):                            # model / modify jobs back to the Wannier run
        if job is None or not A.can(db, user, job, "view"):
            return None
        p = job.params or {}
        if job.kind in ("wannier.qe", "wannier.restart", "wannier.postw90", "wannier.w90", "wannier.example",
                        "wannier.import"):
            break
        if job.kind == "wannier.model":
            why = why or "the model was made again from the run's files (hopping cut-off), not the run's own"
            job = db.get(Job, ((p.get("_run") or {}).get("job_id")) or "")
        elif job.kind.endswith(".modify"):
            why = why or "the model carries modifiers (fields, strain, ...): the run's files describe the unmodified one"
            src = db.get(StoredFile, str(p.get("model_file") or ""))
            job = db.get(Job, src.job_id) if src is not None and src.job_id else None
        elif job.kind.endswith(".model") and p.get("wannier_run"):
            job = db.get(Job, str(p["wannier_run"]))
        else:
            return None
    else:
        return None
    if job is None or job.status != "succeeded":
        return None
    r = job.result or {}
    p90 = r.get("postw90") or {}
    if not p90.get("file"):
        return None
    names = set(p90.get("files") or {})
    seed = r.get("seed") or ""
    out = {"file": p90["file"], "job": job.id, "seed": seed, "efermi": r.get("efermi_eV"),
           "spin": f"{seed}.spn" in names, "ryoo": {f"{seed}.sHu", f"{seed}.sIu"} <= names,
           "run_model_file": r.get("model_file"), "bytes": int(p90.get("total_bytes") or 0)}
    rec = (job.params or {}).get("recipe") or {}
    out["use_ws_distance"] = bool((rec.get("options") or {}).get("use_ws_distance", True))
    if r.get("spin") == "collinear":                # two spinless channels: postw90's DOS / Boltzmann take them
        out.update(collinear=True, spin=False, seeds=[f"{seed}_up", f"{seed}_dn"])
    elif r.get("spin") != "spinor" and out["spin"]:
        out["spin"] = False
    if why:
        out["unusable"] = why
    sym = _symmetry_of(job)
    if sym:
        out["symmetry"] = sym
    scf = (((job.params or {}).get("_dft") or {}).get("files") or {}).get("qe_scf.out") or r.get("scf_out")
    imp = r.get("imported")
    if imp:                                        # a run made elsewhere: where from, and what its check said
        out["imported"] = {"sources": [{"name": s.get("name"), "sha256": s.get("sha256")} for s in imp.get("sources") or []],
                           "date": imp.get("date"), "warnings": list(imp.get("warnings") or []),
                           "override": bool(imp.get("override"))}
    if scf:
        out["scf_out"] = scf                       # the DFT run's output: its converged moments (the worker reads them)
    return out


def _symmetry_of(job) -> dict | None:
    """What WannierBerri's real-space symmetrisation needs, from the run's recipes (its projections and its DFT run's
    structure and starting magnetic moments)."""
    from prayoga_properties.engines.wannierberri import symmetry_from_recipes
    p = job.params or {}
    if job.kind == "wannier.import":                # the recipes came with the imported files
        r = job.result or {}
        rec = r.get("recipe") or {}
        return symmetry_from_recipes(rec, r.get("qe_recipe") or (rec.get("source") or {}).get("qe_recipe"))
    rec = p.get("recipe") or {}
    return symmetry_from_recipes(rec, (p.get("_dft") or {}).get("recipe") or (rec.get("source") or {}).get("qe_recipe"))


def _wb_cache(ctx, file_id: str) -> str:
    """<work root>/wb_cache/<postw90 zip id>: the built system (save_npz), kept for the next job on this worker; the
    oldest beyond WB_CACHE_KEEP are removed. An unreadable cache rebuilt by the engine is kept aside as
    <id>.stale-<time> (one per id, not counted) until its id is removed."""
    import shutil
    import time
    root = os.path.join(os.path.dirname(os.path.abspath(ctx.workdir)), "wb_cache")
    os.makedirs(root, exist_ok=True)
    path = os.path.join(root, file_id)
    if os.path.isdir(path):
        os.utime(path)
    olds = sorted((d for d in os.listdir(root) if d != file_id and ".part-" not in d and ".stale-" not in d),
                  key=lambda d: os.path.getmtime(os.path.join(root, d)), reverse=True)
    for d in olds[WB_CACHE_KEEP - 1:]:
        shutil.rmtree(os.path.join(root, d), ignore_errors=True)
    for d in os.listdir(root):                   # an unreadable cache kept aside (<id>.stale-<time>) goes with its id
        base = d.split(".stale-")[0]
        if ".stale-" in d and base != file_id and base not in os.listdir(root):
            shutil.rmtree(os.path.join(root, d), ignore_errors=True)
    for d in os.listdir(root):                   # half-built folders of jobs that died
        full = os.path.join(root, d)
        if ".part-" in d and time.time() - os.path.getmtime(full) > 86400:
            shutil.rmtree(full, ignore_errors=True)
    return path


def _setup_postw90() -> None:
    """The QE worker's postw90.x (qe_bin_dir, else the PATH) and, for an MPI build, its launcher on qe_processes."""
    from prayoga_properties.engines import postw90 as P9
    from ..config import get_settings, qe_processes
    s = get_settings()
    if s.qe_bin_dir:
        P9.PROGRAM = os.path.join(s.qe_bin_dir, "postw90.x")
    prog = P9.program()
    try:
        from prayoga_wannier.runner import _links_mpi
        from prayoga_dft.qe_run import MPI_ENV, default_launcher
        nprocs, _ = qe_processes(s)
        if prog and nprocs > 1 and _links_mpi(os.path.realpath(shutil.which(prog) or prog)):
            P9.LAUNCHER, P9.ENV = default_launcher(nprocs), dict(MPI_ENV)
    except Exception:  # noqa: BLE001  (one process then)
        P9.LAUNCHER, P9.ENV = None, {}
    from prayoga_properties import engines
    engines.status(refresh="postw90")            # postw90.x only: WannierBerri's status is not looked up again


def route_calculations(params: dict):
    """A job with a postw90 calculation goes to the QE worker's queue (postw90.x of the run's own Wannier90 build);
    route() sees the checked params, where every calculation names its engine."""
    calcs = (params or {}).get("calculations") or []
    return QE_QUEUE if any(isinstance(c, dict) and c.get("engine") == "postw90" for c in calcs) else None


def wannier_files_for_run(ctx, params: dict, model_path: str, need_files: bool = False) -> dict | None:
    """The w90 dict P.run takes ({zip, seed, efermi, spin, ryoo, cache, symmetry, unusable, ...}): the zip downloaded
    when its WannierBerri system is not cached, and always when need_files (postw90.x reads the files themselves);
    unusable when the project's model is not byte for byte the run's."""
    info = params.get("_w90")
    if not info:
        return None
    w90 = {k: v for k, v in info.items() if k not in ("run_model_file", "bytes", "scf_out", "imported")}
    if info.get("scf_out") and isinstance(w90.get("symmetry"), dict) and w90["symmetry"].get("magmom"):
        try:                                       # the converged moments, to check the starting ones against
            from prayoga_properties.engines.wannierberri import final_moments
            with open(ctx.input_path(info["scf_out"]), encoding="utf-8", errors="replace") as fh:
                fm = final_moments(fh.read(), len(w90["symmetry"]["magmom"]))
            if fm:
                w90["symmetry"] = {**w90["symmetry"], "final_moments": fm}
        except (OSError, ValueError):
            pass
    if not w90.get("unusable"):
        try:
            with open(ctx.input_path(info["run_model_file"]), "rb") as a, open(model_path, "rb") as b:
                same = a.read() == b.read()
        except (OSError, ValueError, KeyError, TypeError):
            same = False
        if not same:
            w90["unusable"] = "the project's model is not the Wannier run's own model (changed or made again)"
    if w90.get("unusable"):
        return w90
    if w90.get("collinear") and not need_files:     # WannierBerri takes no collinear run (it falls back to tb)
        return w90
    w90["cache"] = _wb_cache(ctx, info["file"])
    from prayoga_properties.engines.wannierberri import cache_ready    # an old cache (no FFT grid kept) is rebuilt
    if need_files or not cache_ready(w90["cache"]):
        ctx.progress(0.01, f"downloading the postw90 files ({info.get('bytes', 0) / 1e9:.1f} GB)", force=True)
        w90["zip"] = ctx.input_path(info["file"])
    return w90


def note_imported(r: dict, imp: dict | None) -> dict:
    """A result made on route w90 from an imported Wannier run says so (the files' names, sha256, date) and carries
    the import's warnings (a band difference of 1-50 meV, an administrator's override) - in every such result."""
    if imp and (r.get("engine_info") or {}).get("route") == "w90":
        names = ", ".join(s["name"] for s in imp.get("sources") or [] if s.get("name"))
        sha = ", ".join((s.get("sha256") or "")[:12] + "…" for s in imp.get("sources") or [])
        r["notes"] = list(r.get("notes") or []) + [
            f"route w90 from an imported Wannier run ({names}; sha256 {sha}; imported {imp.get('date')})"]
        r["warnings"] = list(r.get("warnings") or []) + [f"imported Wannier run: {w}" for w in imp.get("warnings") or []]
        r["imported_run"] = imp
    return r


def run_calculations(ctx, params: dict, limits: dict) -> dict:
    from prayoga_properties.core.runner import Cancelled
    from prayoga_properties.services.bloch import Kernel
    P = _P()
    ctx.check()
    ctx.progress(0.0, "reading the model", force=True)
    path = ctx.input_path(params["model_file"])
    try:
        model = read_model(path)                     # a MemoryError: a message with the size and the memory needed
    except (OSError, ValueError, KeyError) as exc:
        raise ValueError(f"'{os.path.basename(path)}' is not a model file: {exc}") from None
    calcs = params["calculations"]
    for c in calcs:                                  # every calculation qualifies before any runs
        v = check_cost(model, c["calculator"], c["inputs"], limits, c.get("engine", "native"))
        if v["refused"]:
            if v.get("limit"):
                at_most(limits, v["limit"], v["cost"]["kpoints" if v["limit"].endswith("kpoints") else "matrix"])
            raise ValueError(f"{P.get(c['calculator']).title}: {v['refused']}")
    need_files = any(c.get("engine") == "postw90" for c in calcs)     # postw90.x reads the run's files, not the cache
    w90 = wannier_files_for_run(ctx, params, path, need_files=need_files) \
        if any(c.get("engine") in ("wannierberri", "postw90") for c in calcs) else None
    if need_files:
        _setup_postw90()
    kernel = Kernel(model)
    from .. import figures as FIG
    from prayoga_properties.core.runner import figure_footer
    project = FIG.project_name(ctx)
    results, files, buf, fig_paths = [], {}, io.BytesIO(), []
    out_dir = os.path.join(ctx.workdir, "properties")
    n = len(calcs)

    def cancelled():
        return ctx.cancelled() or ctx.elapsed() > ctx.time_limit_s
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for i, c in enumerate(calcs):
            inputs = dict(c["inputs"])
            title = P.get(c["calculator"]).title
            if c["calculator"] == "electronic.compare":
                inputs["models"] = [ctx.input_path(fid) for fid in inputs.get("models") or []]

            def progress(f, msg="", i=i, title=title):
                ctx.progress(0.02 + 0.95 * (i + f) / n, f"{title}: {msg}" if msg else title)
            try:
                r = P.run(model, c["calculator"], inputs, engine=c.get("engine", "native"), kernel=kernel,
                          progress=progress, cancelled=cancelled, log=ctx.log, w90=w90)
            except Cancelled:
                ctx.check()
                raise ValueError("Stopped.") from None
            except MemoryError:
                raise ValueError(f"{title}: the worker ran out of memory ({kernel.D} orbitals, {len(kernel.R)} cells "
                                 "in the model). Use a smaller k-mesh or fewer energies, or ask the administrator "
                                 "for a worker with more memory.") from None
            if c["calculator"] == "electronic.compare":
                r["inputs"]["models"] = c["inputs"].get("models") or []          # file ids, not worker paths
            note_imported(r, (params.get("_w90") or {}).get("imported"))
            meta = params.get("recipe")
            if meta:                                     # a part of a Properties recipe (export_recipe reads it back)
                r["recipe"] = {"id": meta["id"], "sha256": meta["sha256"], "name": meta.get("name"),
                               "index": c.get("index", i), "count": meta["count"],
                               **({"note": c["note"]} if c.get("note") is not None else {}),
                               **({"check": c["check"]} if c.get("check") else {})}
            if c.get("check"):
                from prayoga_properties.recipe import evaluate_check
                r["checks"] = [evaluate_check(ch, r) for ch in c["check"]]
            stem = f"{i + 1}_{c['calculator'].replace('.', '_')}"
            try:                                         # one PNG + SVG per plotted view, named as its CSV
                saved = P.save_result(r, out_dir, stem, figures=True,
                                      footer=figure_footer(r, project=project, run=ctx.job_id))
            except Exception as exc:  # noqa: BLE001 - the figures are extra: the data stand without them
                ctx.log(f"{title}: the figures could not be drawn: {type(exc).__name__}: {exc}")
                saved = P.save_result(r, out_dir, stem)
            fig_paths += saved.get("figures") or []
            r_files = {}
            for p in [saved["json"]] + saved["csv"]:
                name = os.path.basename(p)
                zf.write(p, f"properties/{name}")
                r_files[name] = ctx.save_file(name, p, CONTENT_TYPES.get(os.path.splitext(name)[1],
                                                                       "application/octet-stream"))
            r["files"] = r_files
            files.update(r_files)
            results.append(r)
            ctx.check()
    files["zip"] = ctx.save_file("properties.zip", buf.getvalue(), "application/zip")
    fig_zip = FIG.save_zip(ctx, fig_paths, "properties_figures.zip", folder="properties")
    if fig_zip:
        files["figures_zip"] = fig_zip
    ctx.progress(1.0, "done", force=True)
    return {"results": results, "files": files, "export_file": files["zip"], "figures_file": fig_zip,
            "kernel": {"orbitals": kernel.D, "cells": int(len(kernel.R)), "diagonalised": int(kernel.n_diagonalised)}}


# == the model of a Properties project: the same jobs as NEGF Transport's model step (a fit, Wannier90 files or a
# model file; and the modifiers), run under this product's own switch
def _negf():
    from . import negf as NG
    return NG


def check_model(params: dict, limits: dict) -> dict:
    """NEGF's model sources (a fit, Wannier90 files, a model file) and Properties' own: ``{"textbook": {"name",
    "params"}}`` - a model of ``prayoga_tb.textbook.CATALOGUE`` with its parameters."""
    require(limits, "properties.enabled")
    if isinstance(params, dict) and "textbook" in params:
        from prayoga_tb import textbook as T
        t = params["textbook"]
        if set(params) != {"textbook"} or not isinstance(t, dict) or set(t) - {"name", "params"}:
            raise ValueError('textbook: {"name": ..., "params": {...}}')
        return {"textbook": {"name": str(t.get("name")), "params": T.check(str(t.get("name")), t.get("params"))}}
    return _negf().check_model(params, {**limits, "negf.enabled": True})


def run_model(ctx, params: dict, limits: dict) -> dict:
    if "textbook" in params:
        import json
        from prayoga_tb import textbook as T
        ctx.check()
        t = params["textbook"]
        model = T.build(t["name"], t["params"])
        fid = ctx.save_file(f"{t['name']}_model.json", json.dumps(model.to_dict()).encode(), "application/json")
        ctx.progress(1.0, "done", force=True)
        return {"model_file": fid, "seed": t["name"], "summary": _negf()._N().model_summary(model), "textbook": t}
    return _negf().run_model(ctx, params, limits)


def check_modify(params: dict, limits: dict) -> dict:
    require(limits, "properties.enabled")
    return _negf().check_modify(params, {**limits, "negf.enabled": True})


def run_modify(ctx, params: dict, limits: dict) -> dict:
    return _negf().run_modify(ctx, params, limits)


register_job(JobKind("properties.model", "properties", "Properties: model", check_model, run_model,
                     needs_project=True))
register_job(JobKind("properties.modify", "properties", "Properties: modify the model", check_modify, run_modify,
                     needs_project=True))
def make_figures(ctx, job) -> Optional[str]:
    """The figures of a run from before the figures: drawn from the views kept in its result (the same names and
    footer as a run draws them now: <n>_<calculator>_<view>.png / .svg in properties_figures.zip)."""
    from prayoga_properties.core.runner import figure_footer, save_figures
    project = FIG.project_name(ctx)
    out_dir = os.path.join(ctx.workdir, "properties")
    paths = []
    for i, r in enumerate((job.result or {}).get("results") or []):
        stem = f"{i + 1}_{r['calculator']['id'].replace('.', '_')}"
        try:
            paths += save_figures(r, out_dir, stem, footer=figure_footer(r, project=project, run=ctx.job_id))
        except Exception as exc:  # noqa: BLE001 - one calculation's figures do not stop the others'
            ctx.log(f"{stem}: the figures could not be drawn: {type(exc).__name__}: {exc}")
    return FIG.save_zip(ctx, paths, "properties_figures.zip", folder="properties")


def figures_possible(job) -> bool:
    from prayoga_core.figures import plotted
    return any(plotted(v) for r in (job.result or {}).get("results") or [] for v in r.get("views") or [])


FIG.register_maker(FAMILY_KINDS, make_figures, figures_possible)

for _kind, _family in FAMILY_KINDS.items():
    register_job(JobKind(_kind, "properties", f"Properties: {_family}",
                         lambda params, limits, _f=_family: check_calculations(_f, params, limits),
                         run_calculations, needs_project=True, prepare=prepare_calculations,
                         route=route_calculations,
                         after=lambda factory, job_id, status: after_calculations(factory, job_id, status)))
