# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Wannier functions (sub-module of Tight Binding): Wannier-function tight-binding models with Wannier90, run by the
engine prayoga_wannier (docs/WANNIER.md) on the Quantum ESPRESSO worker (queue "qe": wannier90.x and pw2wannier90.x
come with the worker's Quantum ESPRESSO).

``wannier.qe``       route A: a Wannier recipe whose DFT part is a Quantum ESPRESSO recipe (``source.qe_recipe``, or a
                     ready-made one by ``template``) or one of the user's finished DFT runs (``dft_run``: its recipe, and
                     its kept charge density so no new SCF is needed - when the density has expired, the run's recipe
                     is run again and the result says so). nscf on the full mesh, pw2wannier90.x, wannier90.x.
``wannier.w90``      route B: wannier90.x on the user's uploaded .win, .amn, .mmn, .eig (gzip-compressed; the headers are
                     checked against the .win before anything runs); spin collinear with a second set of files.
``wannier.restart``  more localisation iterations of a finished run from its .chk (no DFT steps).
``wannier.model``    route C, or a run's model made again: a model file (prayoga-tb-model) from a finished run's files
                     with another hopping cut-off or range, or from uploaded Wannier90 output (_hr.dat with .wout or
                     .win + _centres.xyz); no programs.

The QE time of ``wannier.qe`` counts against ``dft.qe_hours_month`` (dft.HOURS_KINDS) and every job of the first three
kinds against ``wannier.max_active`` / the DFT module's one-at-a-time rule; route B needs only the Wannier switch
(Base plan: teaching-sized systems), route A also ``wannier.qe_run`` and ``dft.qe_run``.

Each run's result: the summary (spreads, convergence, the quality report per spin channel, warnings, times), the model
file id (``model_file``) and the files (``files``: the .win, .wout, _hr.dat, _wsvec.dat, _tb.dat, _centres.xyz,
_band.dat, .chk, wannier_summary.json, and the run as a zip).
"""
from __future__ import annotations

import json
import os
import zipfile
from typing import Optional

from .. import access as A
from ..entitlements import LimitError, LimitSpec, register, require
from . import JobKind, register_job

register(
    LimitSpec("wannier.enabled", "Wannier functions (Tight Binding)", "bool", False, {"base": True, "advanced": True},
              help="The Wannier sub-module of Tight Binding: Wannier90 on your own interface files (route B), models "
                   "from Wannier90 output (route C), restarts."),
    LimitSpec("wannier.qe_run", "Wannier functions: from DFT on the server", "bool", False,
              {"base": False, "advanced": True},
              help="Route A: Quantum ESPRESSO's nscf, pw2wannier90.x and wannier90.x on the server, from a DFT run or "
                   "a recipe. Its Quantum ESPRESSO time counts in the DFT hours."),
    LimitSpec("wannier.max_wann", "Wannier functions per run (with spin)", "int", 16, {"base": 16, "advanced": 200},
              unit="functions"),
    LimitSpec("wannier.max_bands", "Wannier functions: bands used", "int", 40, {"base": 40, "advanced": 1000},
              unit="bands", help="num_bands plus exclude_bands (the bands of the nscf)."),
    LimitSpec("wannier.max_kpoints", "Wannier functions: points of the k-mesh", "int", 400,
              {"base": 400, "advanced": 4096}, unit="k-points",
              help="n1 x n2 x n3 of the uniform mesh (graphene's 18 x 18 x 1 = 324; silicon 7 x 7 x 7 = 343)."),
    LimitSpec("wannier.max_upload_mb", "Wannier functions: interface files per run", "int", 100,
              {"base": 100, "advanced": 2000}, unit="MB", help="The .amn, .mmn and .eig of route B (gzip-compressed)."),
    LimitSpec("wannier.max_iterations", "Wannier functions: iterations", "int", 5000, {"base": 5000, "advanced": 20000},
              unit="iterations", help="Disentanglement plus localisation (seconds each for the illustrative projects)."),
    LimitSpec("wannier.max_active", "Wannier jobs queued or running at once", "int", 1, {"base": 1, "advanced": 1},
              unit="jobs"),
    LimitSpec("wannier.postw90_warn_mb", "Wannier functions: postw90 files, size that warns", "int", 2000,
              {"base": 2000, "advanced": 2000}, unit="MB",
              help="A recipe with postw90.keep_files whose files (.mmn, .spn, .sHu, .sIu, .uHu, .chk) are estimated "
                   "above this gets a warning before it runs (it still runs: the files count in the storage)."),
    LimitSpec("wannier.import", "Wannier functions: import a run made elsewhere", "bool", False,
              {"base": False, "advanced": True},
              help="Upload a finished Wannier run (its export, or the run zip and the postw90 zip) from another server "
                   "or a laptop; Properties then uses it as a run made here (route w90, symmetrisation, spin currents)."),
    LimitSpec("wannier.max_import_mb", "Wannier functions: largest import file", "int", 2048,
              {"base": 2048, "advanced": 8192}, unit="MB",
              help="The size of one uploaded file of an import (sent in parts); it counts in the total storage."),
)

QE_QUEUE = "qe"
KINDS_ON_QE = ("wannier.qe", "wannier.w90", "wannier.restart", "wannier.postw90")
LIMIT_KEYS = ("wannier.max_kpoints", "wannier.max_wann", "wannier.max_bands", "wannier.max_iterations",
              "wannier.postw90_warn_mb")
RECIPE_MAX_BYTES = 400_000
KEEP_SUFFIXES = (".win", ".wout", "_hr.dat", "_wsvec.dat", "_tb.dat", "_centres.xyz", "_band.dat", ".chk", ".eig",
                 "_spin_subspace.npz")
BINARY_SUFFIXES = (".chk", ".npz")
BANDS_NAME = "wannier_bands.json"            # the band plot (prayoga_wannier.bands)
ZIP_EXTRA = (".pw2wan", "_pw2wan.out", "_w90.log", "_pp.log", ".nnkp")


def _engine():
    import prayoga_wannier as W
    return W


def _issue_text(issues) -> str:
    errs = [i for i in issues if i.level == "error"]
    return "; ".join(f"{i.where}: {i.message}" for i in errs[:8]) + (f" (+{len(errs) - 8} more)" if len(errs) > 8 else "")


def raise_for_issues(issues) -> None:
    """A plan limit first (LimitError: the page offers "Request access"), else the recipe's errors."""
    errs = [i for i in issues if i.level == "error"]
    if not errs:
        return
    for i in errs:
        if i.code.startswith("limit."):
            raise LimitError(i.message, "wannier." + i.code[len("limit."):])
    raise ValueError("The Wannier recipe has errors: " + _issue_text(issues))


def wannier_limits(limits: dict) -> dict:
    return {k: limits.get(k) for k in LIMIT_KEYS}


# == the DFT run a recipe starts from ================================================================================
def dft_run_info(db, user, job_id: str) -> dict:
    """What a Wannier run needs of one of the user's finished DFT runs: its recipe, Fermi energy, and the ids of its
    bands XML, SCF output and (if still kept) charge density."""
    from ..models import Job, StoredFile
    from . import dft as KQ
    job = db.get(Job, str(job_id))
    if job is None or not A.can(db, user, job, "view") or job.kind not in KQ.RESULT_KINDS or job.status != "succeeded":
        raise ValueError("DFT run not found (it must be one of your finished Quantum ESPRESSO runs).")
    r = job.result or {}
    files = r.get("qe_files") or {}
    recipe = r.get("relaxed_recipe") or (job.params or {}).get("recipe")    # a relaxed run: its final cell and atoms
    if recipe is None and (job.params or {}).get("template"):
        import prayoga_dft.qe as Q
        recipe = Q.load_template(str(job.params["template"]))
    if recipe is None:
        raise ValueError("The DFT run has no recipe.")

    def ready(name):
        fid = files.get(name)
        f = db.get(StoredFile, fid) if fid else None
        return f.id if f is not None and A.can(db, user, f, "view") and f.status == "ready" else None
    xml, scf = ready("qe_bands.xml"), ready("qe_scf.out")
    if not xml:
        raise ValueError("The DFT run's band structure (qe_bands.xml) is no longer kept.")
    out = {"job_id": job.id, "recipe": recipe, "seed": r.get("seed"),
           "efermi": (r.get("qe") or {}).get("fermi_energy_eV"), "prefix": (r.get("qe") or {}).get("density_prefix"),
           "files": {"qe_bands.xml": xml, "qe_scf.out": scf, "qe_density.zip": ready("qe_density.zip")}}
    sf = (job.params or {}).get("scf_from") or {}
    if not out["files"]["qe_density.zip"] and sf.get("density_file"):
        # a run from an earlier run's SCF (from_run) keeps no density of its own: the density it started from is the
        # same SCF (the server checked that its settings match), so the Wannier run starts from it too
        def own(fid):
            f = db.get(StoredFile, str(fid)) if fid else None
            return f.id if f is not None and A.can(db, user, f, "view") and f.status == "ready" else None
        dens, scf_src = own(sf.get("density_file")), own(sf.get("scf_out_file"))
        if dens:
            out["files"]["qe_density.zip"] = dens
            out["files"]["qe_scf.out"] = scf_src or scf
            out["prefix"] = None                               # read from the density itself
            out["density_from"] = {k: sf.get(k) for k in ("job_id", "seed", "converged", "accuracy_Ry") if k in sf}
    return out


# == wannier.qe (route A) ===========================================================================================
def _load_recipe(params: dict) -> dict:
    W = _engine()
    rec = params.get("recipe")
    if not isinstance(rec, dict):
        raise ValueError("recipe must be an object (the Wannier recipe read as YAML / JSON)")
    if len(json.dumps(rec)) > RECIPE_MAX_BYTES:
        raise ValueError("the recipe is too large")
    return W.load_recipe(rec)


def prepare_qe(db, user, project, params: dict) -> dict:
    """A recipe that starts from a DFT run (params dft_run, or source.dft_run): the run's recipe and files, looked up
    here (the user's own run) - whatever the request said about them is replaced. A queue chosen (Main / Small, as
    the DFT page's): only for who may choose (dft.queue_choice)."""
    from . import dft as KQ
    params = {k: v for k, v in params.items() if not k.startswith("_")}
    if params.get("queue") == "auto":
        params.pop("queue")
    if params.get("queue") is not None:
        from ..entitlements import LimitError, user_limits
        if not KQ.queue_choice_allowed(user, user_limits(user)):
            raise LimitError("Choosing the queue is not included in your plan (or not offered on this server): "
                             "leave Queue on Automatic.", "dft.queue_choice", False, True)
    if params.get("dft_run") and isinstance(params.get("recipe"), dict) and not params["recipe"].get("source"):
        params["recipe"] = dict(params["recipe"], source={"dft_run": params["dft_run"]})
    try:
        rec = _load_recipe(params)
    except (ValueError, TypeError):
        return params
    job_id = params.get("dft_run") or (rec.get("source") or {}).get("dft_run")
    if job_id:
        params["_dft"] = dft_run_info(db, user, job_id)
    return params


def _qe_recipe_of(rec: dict, params: dict):
    import prayoga_dft.qe as Q
    if params.get("_dft"):
        return params["_dft"]["recipe"]
    src = (rec.get("source") or {}).get("qe_recipe")
    if src is None and params.get("template"):
        src = str(params["template"])
    if isinstance(src, str):
        try:
            return Q.load_template(src)
        except KeyError:
            raise ValueError(f"no ready-made recipe '{src}'") from None
    if not isinstance(src, dict):
        raise ValueError("route A needs a DFT run (dft_run) or a Quantum ESPRESSO recipe (source.qe_recipe)")
    return Q.load_recipe(src)


def with_dft_spin(rec: dict, qrec) -> dict:
    """The recipe with the spin of the DFT run it starts from, when it gives none: a collinear (nspin = 2) run makes
    two channels, a non-collinear or spin-orbit run spinor Wannier functions."""
    if rec.get("spin") or qrec is None:
        return rec
    import prayoga_dft.qe as Q
    try:
        qspin = Q.normalize(qrec)[0].get("spin")
    except Exception:  # noqa: BLE001  (the checks report a bad QE recipe)
        return rec
    spin = {"collinear": "collinear", "noncollinear": "spinor", "soc": "spinor"}.get(qspin)
    return dict(rec, spin=spin) if spin else rec


def check_qe(params: dict, limits: dict) -> dict:
    from . import dft as KQ
    W = _engine()
    require(limits, "wannier.enabled")
    require(limits, "wannier.qe_run")
    require(limits, "dft.qe_run")
    if not isinstance(params, dict):
        raise ValueError("params must be an object")
    unknown = set(params) - {"recipe", "dft_run", "template", "_dft", "queue", "time_estimate"}
    if unknown:
        raise ValueError(f"unknown field(s): {', '.join(sorted(unknown))}")
    rec = _load_recipe(params)
    qrec = _qe_recipe_of(rec, params)
    rec = with_dft_spin(rec, qrec)
    import prayoga_dft.qe as Q
    if not params.get("_dft"):                              # a new DFT run: the DFT module's checks and limits
        KQ.raise_for_issues(Q.check_recipe(qrec, pseudos=KQ.get_library(), limits=KQ.recipe_limits(limits)))
    from prayoga_wannier.runner import qe_structure
    st = qe_structure(qrec)
    norm, _ = W.normalize(rec)
    from prayoga_wannier.runner import postw90_pseudo_issues
    raise_for_issues(W.check_recipe(rec, structure=st, limits=wannier_limits(limits))
                     + postw90_pseudo_issues(norm, qrec, KQ.get_library()))
    out = {"recipe": rec, "qe_recipe": qrec, "seed": norm["seed"]}
    if params.get("_dft"):
        out["_dft"] = params["_dft"]
        out["dft_run"] = params["_dft"]["job_id"]
    forced = KQ.chosen_queue(params)
    lane = wannier_lane(rec, qrec, KQ.get_library(), from_run=_density_kept(params), queue=forced)
    if lane.get("refused"):
        raise ValueError(lane["refused"][0].upper() + lane["refused"][1:])
    if forced:
        out["queue"] = params["queue"]
    if lane.get("seconds"):                            # the time it is queued with (the Check's calibration)
        out["time_estimate"] = {"seconds": lane["seconds"], "queue": lane["queue"], "nprocs": lane["nprocs"]}
    return out


# == where a route-A run goes (1.0.1): the DFT page's queues and their Automatic rule ==============================
P2W_FACTOR = 0.5            # pw2wannier90.x against the nscf (rough: overlaps and projections of the same states)
W90_SECONDS = 30.0          # wannier90.x itself (the disentanglement and localisation of a route-A run: seconds)


def wannier_lane(rec: dict, qrec: dict, lib, *, from_run: bool, queue: Optional[str] = None) -> dict:
    """Where a route-A run goes and what it gets, as the DFT module's qe_lane for a QE run: {"queue", "label",
    "nprocs", "seconds" (rough, the whole run), "steps" {dft (none when it starts from a kept DFT run), nscf,
    pw2wannier90, wannier90}, "pools" (the nscf's k-point pools), "memory_mb" (the nscf's)}. The nscf runs on the full
    mesh with num_bands + exclude_bands bands: prayoga_dft.qe.nscf_work. Automatic: the small queue when the run fits
    QE_SMALL_MINUTES on its processes and its memory QE_SMALL_MEMORY (margin 1.2), else the main one. ``queue``: a
    queue the user chose; the small one with "refused" (the reason) when the memory is over QE_SMALL_MEMORY."""
    import copy
    import math
    import prayoga_dft.qe as Q
    from prayoga_wannier.runner import qe_structure, resolve_num_wann
    from . import dft as KQ
    from ..config import get_settings, qe_processes
    s = get_settings()
    W = _engine()
    norm, _ = W.normalize(rec)
    try:
        nw = resolve_num_wann(norm, qe_structure(qrec)["species"])
    except Exception:  # noqa: BLE001  (the checks report it)
        nw = None
    nb = ((norm.get("num_bands") or nw or 0) + len(norm.get("exclude_bands") or [])) or None
    mesh = [int(x) for x in norm.get("mesh") or []]
    nk = math.prod(mesh) if mesh else None
    try:
        est = Q.estimate_size(qrec, lib)
    except Exception:  # noqa: BLE001
        est = {}
    est_nscf = {}
    if nk and nb:                                      # the nscf's own size: its mesh and bands
        qn = copy.deepcopy(qrec)
        qn.setdefault("scf", {})
        qn["scf"]["kmesh"], qn["scf"]["nbnd"] = mesh, nb
        try:
            est_nscf = Q.estimate_size(qn, lib)
        except Exception:  # noqa: BLE001
            est_nscf = {}

    def on(n: int, q: str) -> dict:
        w = Q.nscf_work(est, nk, nb) if nk and nb else None
        nscf = Q.rough_seconds({"work": w}, n) if w else None
        steps = {"dft": None if from_run else Q.rough_seconds(est, n), "nscf": nscf,
                 "pw2wannier90": P2W_FACTOR * nscf if nscf else None, "wannier90": W90_SECONDS}
        cap = KQ._memory_mb(s.qe_small_memory if q == KQ.QE_SMALL_QUEUE else s.qe_memory)
        pools = Q.kpoint_pools(nk, n, est_nscf or None, cap)
        need = Q.memory_with_pools(est_nscf, n, pools) if est_nscf else None
        return {"queue": q, "label": KQ.LANES[q], "nprocs": n,
                "seconds": round(sum(v for v in steps.values() if v), 1) if nscf else None,
                "steps": {k: round(v, 1) for k, v in steps.items() if v}, "pools": pools,
                "memory_mb": need["total_mb"] if need else None}

    main_n = qe_processes(s)[0]
    if queue == KQ.QE_QUEUE or s.qe_small_minutes <= 0:
        return on(main_n, KQ.QE_QUEUE)
    small = on(max(1, int(s.qe_small_nprocs)), KQ.QE_SMALL_QUEUE)
    cap = KQ._memory_mb(s.qe_small_memory)
    over = bool(cap and small["memory_mb"] and small["memory_mb"] * 1.2 > cap)
    if queue == KQ.QE_SMALL_QUEUE:
        if over:
            small["refused"] = (f"the small queue cannot take this run: its nscf needs about "
                                f"{small['memory_mb'] / 1024:.1f} GB (with a margin of 1.2), more than the small "
                                f"queue's {cap / 1024:.1f} GB (QE_SMALL_MEMORY). Choose Main or Automatic.")
        return small
    if small["seconds"] and small["seconds"] <= 60 * s.qe_small_minutes and not over:
        return small
    return on(main_n, KQ.QE_QUEUE)


def _density_kept(params: dict) -> bool:
    """The run starts from a DFT run's kept density (no DFT part to run)."""
    d = params.get("_dft") or {}
    return bool((d.get("files") or {}).get("qe_density.zip"))


def route_wannier(params: dict) -> Optional[str]:
    """"qe-small" for a route-A run the small worker takes (the queue chosen, else wannier_lane's Automatic rule),
    else None (the main QE worker)."""
    from . import dft as KQ
    from ..config import get_settings
    if get_settings().qe_small_minutes <= 0:
        return None
    chosen = KQ.QUEUE_CHOICES.get(params.get("queue"))
    if chosen:
        return KQ.QE_SMALL_QUEUE if chosen == KQ.QE_SMALL_QUEUE else None
    try:
        rec = _load_recipe(params)
        lane = wannier_lane(rec, params.get("qe_recipe") or _qe_recipe_of(rec, params), KQ.get_library(),
                            from_run=_density_kept(params))
    except Exception:  # noqa: BLE001  (no estimate: the main worker)
        return None
    return KQ.QE_SMALL_QUEUE if lane["queue"] == KQ.QE_SMALL_QUEUE else None


def admit(db, user, limits: dict) -> None:
    """The DFT module's rules (Quantum ESPRESSO installed, hours left, the queue not full) and one Wannier job at a
    time per user (wannier.max_active)."""
    from ..models import ACTIVE_JOB_STATUSES, Job
    from . import dft as KQ
    KQ.admit_qe(db, user, limits)
    mine = db.query(Job).filter(Job.owner_id == user.id, Job.kind.in_(KINDS_ON_QE),
                                Job.status.in_(ACTIVE_JOB_STATUSES)).count()
    allowed = int(limits.get("wannier.max_active") or 1)
    if mine >= allowed:
        raise LimitError(f"You already have {mine} Wannier job{'s' if mine > 1 else ''} queued or running (your plan "
                         f"allows {allowed} at a time).", "wannier.max_active", allowed, mine + 1)


def admit_files(db, user, limits: dict) -> None:
    """Route B and restarts: wannier90.x only - no Quantum ESPRESSO hours, but the QE worker's queue."""
    from ..config import get_settings
    from ..models import ACTIVE_JOB_STATUSES, Job
    if not get_settings().qe_available:
        raise ValueError("Wannier90 runs on the Quantum ESPRESSO worker, which this server does not have yet.")
    mine = db.query(Job).filter(Job.owner_id == user.id, Job.kind.in_(KINDS_ON_QE),
                                Job.status.in_(ACTIVE_JOB_STATUSES)).count()
    allowed = int(limits.get("wannier.max_active") or 1)
    if mine >= allowed:
        raise LimitError(f"You already have {mine} Wannier job{'s' if mine > 1 else ''} queued or running (your plan "
                         f"allows {allowed} at a time).", "wannier.max_active", allowed, mine + 1)


def _programs():
    from ..config import get_settings
    s = get_settings()
    if not s.qe_bin_dir:
        return None
    return {p: [os.path.join(s.qe_bin_dir, p)] for p in ("pw.x", "projwfc.x", "pw2wannier90.x", "wannier90.x",
                                                         "postw90.x")}


def _budget(ctx) -> float:
    margin = min(120.0, max(20.0, 0.05 * ctx.time_limit_s))
    return max(30.0, ctx.time_limit_s - ctx.elapsed() - margin)


def _run_engine(ctx, fn):
    """Run the engine; its errors as the job's error (cancel as cancel, the last lines into the log)."""
    from ..jobs import JobCancelled
    from . import dft as KQ
    W = _engine()
    from prayoga_wannier.recipe import RecipeError
    import prayoga_dft.qe_run as QR
    cpu0 = KQ._child_cpu()
    try:
        return fn()
    except (W.Cancelled, QR.Cancelled) as exc:
        raise JobCancelled("Cancelled by the user.") from exc
    except (W.WannierRunError, QR.QERunError) as exc:
        if exc.tail:
            ctx.log(f"--- last lines ---\n{exc.tail}")
        raise ValueError(str(exc)) from exc
    except RecipeError as exc:
        raise ValueError("The Wannier recipe has errors: " + str(exc)) from exc
    finally:
        ctx.extra_cpu_seconds += max(0.0, KQ._child_cpu() - cpu0)


def run_qe(ctx, params: dict, limits: dict) -> dict:
    from ..config import get_settings
    from . import dft as KQ
    W = _engine()
    s = get_settings()
    lib = KQ.get_library()
    work = os.path.join(ctx.workdir, "wannier")
    dft_run, notes = None, []
    d = params.get("_dft")
    if d:
        if d["files"].get("qe_density.zip"):
            dft_run = {"density_zip": ctx.input_path(d["files"]["qe_density.zip"]),
                       "qe_bands_xml": ctx.input_path(d["files"]["qe_bands.xml"]),
                       "qe_scf_out": ctx.input_path(d["files"]["qe_scf.out"]) if d["files"].get("qe_scf.out") else None,
                       "efermi": d.get("efermi"), "prefix": d.get("prefix")}
            if d.get("density_from"):
                src = d["density_from"]
                notes.append(f"The DFT run started from run {src.get('seed') or src.get('job_id')}'s SCF and kept no "
                             "density of its own: that run's charge density is used (the same SCF)."
                             + (" That SCF had stopped unconverged." if src.get("converged") is False else ""))
        else:
            notes.append("The DFT run's charge density is no longer kept: its recipe was run again (SCF, bands, "
                         "projections) before the Wannier steps.")
    from ..config import qe_processes
    nprocs, fewer = qe_processes(s)
    if fewer:
        ctx.log(fewer)
    ctx.progress(0.0, "Wannier90: starting", force=True)
    ctx.check()
    res = _run_engine(ctx, lambda: W.run(params["recipe"], work, library=lib, qe_recipe=params["qe_recipe"],
                                         nprocs=nprocs, programs=_programs(),
                                         timeout_s=_budget(ctx), progress=lambda f, m: ctx.progress(0.95 * f, m),
                                         log=ctx.log, cancelled=ctx.cancelled, limits=wannier_limits(limits),
                                         dft_run=dft_run))
    return _save(ctx, res, params, notes, extra={"dft_run": params.get("dft_run"), "density_reused": bool(dft_run)})


def _save(ctx, res, params: dict, notes: list, extra: Optional[dict] = None) -> dict:
    """The run's files saved in the project, the run as a zip, and the job's result."""
    ctx.progress(0.96, "saving the results", force=True)
    seed = res.summary["seed"]
    files = {}
    for name, path in sorted(res.files.items()):
        if name in ("model", "summary", "bands") or not os.path.isfile(path):
            continue
        if name.endswith(KEEP_SUFFIXES):
            files[name] = ctx.save_file(name, path, "application/octet-stream" if name.endswith(BINARY_SUFFIXES)
                                        else "text/plain")
    model_fid = ctx.save_file(f"{seed}_model.json", res.files["model"], "application/json")
    summary_fid = ctx.save_file("wannier_summary.json", res.files["summary"], "application/json")
    bands_fid = None
    if res.files.get("bands") and os.path.isfile(res.files["bands"]):
        bands_fid = files[BANDS_NAME] = ctx.save_file(BANDS_NAME, res.files["bands"], "application/json")
    bundle = os.path.join(ctx.workdir, f"{seed}_wannier_run.zip")
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as z:
        for fn in sorted(os.listdir(res.workdir)):
            p = os.path.join(res.workdir, fn)
            if os.path.isfile(p) and (fn.endswith(KEEP_SUFFIXES + ZIP_EXTRA) or fn in (f"{seed}_model.json",
                                                                                     "wannier_summary.json",
                                                                                     BANDS_NAME)):
                z.write(p, fn)
        dft = os.path.join(res.workdir, "dft")
        if os.path.isdir(dft):
            for fn in sorted(os.listdir(dft)):
                p = os.path.join(dft, fn)
                if os.path.isfile(p) and (fn.endswith((".in", ".out")) or fn in ("qe_run.json",)):
                    z.write(p, f"dft/{fn}")
        z.writestr("recipe.json", json.dumps(params.get("recipe") or {}, indent=1))
    files["wannier_run.zip"] = ctx.save_file(f"{seed}_wannier_run.zip", bundle, "application/zip")
    s = res.summary
    p90 = None
    if res.files.get("postw90_zip") and os.path.isfile(res.files["postw90_zip"]):   # large: a download of its own
        ctx.progress(0.98, "saving the postw90 files", force=True)
        name = os.path.basename(res.files["postw90_zip"])
        files[name] = ctx.save_file(name, res.files["postw90_zip"], "application/zip")
        p90 = {**(s.get("postw90") or {}), "file": files[name]}
    out = {"seed": seed, "route": s.get("route"), "spin": s.get("spin"), "seeds": s.get("seeds"),
           "efermi_eV": s.get("efermi_eV"), "num_wann": s.get("num_wann"), "spin_matrices": bool(s.get("spin_matrices")), "disentanglement": s.get("disentanglement"),
           "wannier90_version": s.get("wannier90_version"), "model_file": model_fid, "summary_file": summary_fid, "bands_file": bands_fid,
           "files": files, "times_s": s.get("times_s"), "total_s": s.get("total_s"),
           "warnings": list(s.get("warnings") or []) + notes, "notes": notes,
           "quality": {k: compact_quality(v) for k, v in (s.get("quality") or {}).items()},
           "converged": {k: {"localisation": w.get("converged"), "disentanglement": w.get("dis_converged")}
                         for k, w in (s.get("wout") or {}).items()},
           "versions": s.get("versions"), "postw90": p90}
    if p90 and (s.get("versions") or {}).get("postw90_mismatch"):
        out["warnings"].append(s["versions"]["postw90_mismatch"])
    out.update({k: v for k, v in (extra or {}).items() if v is not None})
    out["figures_file"] = save_figures(ctx, res, params)
    ctx.progress(1.0, "done", force=True)
    return out


def figure_views(summary: dict, bands: Optional[dict]) -> list:
    """The plots of a Wannier run's result step as figure views [(stem, view)] (prayoga_core.figures), per spin
    channel: the model against the DFT bands (the frozen window shaded; route B: the mesh states on the path), the
    convergence of the spreads, the decay of the hoppings. (The centres in the cell are a 3D view: not drawn.)"""
    import numpy as np
    views = []
    seeds = list(summary.get("seeds") or [])
    for seed in seeds:
        tag = f"{summary.get('seed') or seed}" + (f"_{seed.rsplit('_', 1)[-1]}" if len(seeds) > 1 else "")
        spin = f" (spin {(bands or {}).get('channels', {}).get(seed)})" if len(seeds) > 1 and bands else ""
        if bands and (bands.get("model") or {}).get(seed) is not None:
            d = bands.get("dft") or {}
            ch = (bands.get("channels") or {}).get(seed)
            dft = (d.get("down") if ch == "down" else d.get("up")) if d.get("lsda") else d.get("energies")
            T = lambda b: np.asarray(b or [], float).T.tolist()            # noqa: E731 - band-major -> k-major
            v = {"type": "bands", "title": f"Wannier model vs DFT{spin}", "x": d.get("x") or [],
                 "ticks": d.get("ticks") or [], "y_label": "E − E_F (eV)",
                 "sets": ([{"name": "DFT", "energies": T(dft), "color": "#2e213e", "linestyle": "-"}] if dft else [])
                 + [{"name": "Wannier model", "energies": T(bands["model"][seed]), "color": "#eb6834",
                     "linestyle": "--"}]}
            pts = (d.get("points") or {}).get(seed)
            if pts and pts.get("x"):
                v["points"] = {"name": "DFT (mesh k-points)",
                               "x": [x for x, es in zip(pts["x"], pts["energies"]) for _ in es],
                               "y": [e for es in pts["energies"] for e in es]}
            m = np.asarray(bands["model"][seed] or [[0.0]], float)
            v["window"] = [float(np.nanmin(m)) - 1.0, float(np.nanmax(m)) + 1.0]      # as the page: the model's range
            frozen = (bands.get("windows") or {}).get("frozen")
            if frozen:
                v["shade"], v["shade_label"] = frozen, "frozen window"
            views.append((f"{tag}_1_bands", v))
        w = (summary.get("wout") or {}).get(seed) or {}
        bohr2 = 0.529177210903 ** 2 if w.get("length_unit") == "Bohr" else 1.0
        lines = []
        for name, key, label in (("disentanglement", "omega_i", "Ω_I, disentanglement"),
                                 ("localisation", "omega", "Ω, localisation")):
            rows = [r for r in (w.get(name) or []) if r.get(key) is not None]
            if rows:
                lines.append({"name": label, "x": [r["iter"] for r in rows], "y": [r[key] * bohr2 for r in rows]})
        if lines:
            views.append((f"{tag}_2_convergence", {"type": "lines", "title": f"Convergence{spin}", "lines": lines,
                                                   "x_label": "iteration", "y_label": "spread (Å²)"}))
        loc = (((summary.get("quality") or {}).get(seed) or {}).get("locality")) or {}
        if loc.get("distance"):
            views.append((f"{tag}_3_decay", {
                "type": "curve", "title": f"Decay of the hoppings{spin}",
                "x": {"label": "|R| (Å)", "values": loc["distance"]},
                "series": [{"name": "largest |H_mn(R)|", "values": [max(h * 1000, 1e-4) for h in loc["max_hopping"]],
                            "markers": True}],
                "y_label": "max |H_mn(R)| (meV)", "y_log": True,
                "hlines": [{"y": (loc.get("cutoff") or 0.001) * 1000, "label": "hopping cutoff"}]}))
    return views


def make_figures(ctx, job) -> Optional[str]:
    """The figures of a run from before the figures, drawn from its stored summary and band file (save_figures)."""
    import types
    r, params = job.result or {}, job.params or {}
    with open(ctx.input_path(r["summary_file"]), encoding="utf-8") as fh:
        summary = json.load(fh)
    bands = ctx.input_path(r["bands_file"]) if r.get("bands_file") else None
    seed = summary.get("seed") or r.get("seed") or "wannier"
    sha = summary.get("model_sha256") or (r.get("imported") or {}).get("model_sha256")
    rec = params.get("recipe") if isinstance(params.get("recipe"), dict) else r.get("recipe")
    return save_figures(ctx, types.SimpleNamespace(
        summary=dict(summary, seed=seed, seeds=summary.get("seeds") or r.get("seeds") or [], model_sha256=sha),
        files={"bands": bands}), {"recipe": rec if isinstance(rec, dict) else None})


def figures_possible(job) -> bool:
    return bool((job.result or {}).get("summary_file"))


def save_figures(ctx, res, params: dict) -> Optional[str]:
    """Draw the run's figures (figure_views) and save them as <seed>_wannier_figures.zip; None without any. Never a
    reason to fail the run."""
    from prayoga_core.figures import footer
    from .. import figures as FIG
    try:
        s = res.summary
        bands = None
        if res.files.get("bands") and os.path.isfile(res.files["bands"]):
            with open(res.files["bands"], encoding="utf-8") as fh:
                bands = json.load(fh)
        rec = params.get("recipe") or {}
        foot = footer(calculation="Wannier functions", recipe=rec.get("name") if isinstance(rec, dict) else None,
                      model=s.get("model_sha256"), project=FIG.project_name(ctx), run=ctx.job_id)
        views = figure_views(s, bands)
        paths, _ = FIG.render_views(ctx, [v for _, v in views], os.path.join(ctx.workdir, "figures"),
                                    [st for st, _ in views], foot)
        return FIG.save_zip(ctx, paths, f"{s['seed']}_wannier_figures.zip", folder=s["seed"])
    except Exception as exc:  # noqa: BLE001
        ctx.log(f"(the run's figures were not drawn: {exc})")
        return None


def compact_quality(q: dict) -> dict:
    """The quality report without its long arrays (the full one is in wannier_summary.json)."""
    loc = q.get("locality") or {}
    return {"spreads": q.get("spreads"), "band_error_path": q.get("band_error_path"),
            "band_error_mesh": q.get("band_error_mesh"), "spin_degeneracy": q.get("spin_degeneracy"),
            "centre_offsets": q.get("centre_offsets"),
            "shortest_bond": q.get("shortest_bond"), "converged": q.get("converged"),
            "locality": {k: loc.get(k) for k in ("range_for_cutoff", "cutoff", "edge_hopping", "imag_fraction", "n_R",
                                                 "num_wann")},
            "warnings": q.get("warnings")}


# == wannier.w90 (route B) ==========================================================================================
FILE_ROLES = ("win", "amn", "mmn", "eig")
OPTIONAL_ROLES = ("spn",)                                  # spinors: pw2wannier90's spin matrix elements


def _own_file(db, user, fid):
    from ..models import StoredFile
    f = db.get(StoredFile, str(fid)) if fid else None
    if f is None or not A.can(db, user, f, "view") or f.status != "ready":
        raise ValueError("file not found")
    return f


def prepare_files(db, user, project, params: dict) -> dict:
    """The upload sizes (the plan's wannier.max_upload_mb) and the .win's text (checked in check_files)."""
    from ..storage import get_storage
    params = {k: v for k, v in params.items() if not k.startswith("_")}
    total = 0
    for group in ("files", "files_dn"):
        g = params.get(group)
        if not g:
            continue
        if not isinstance(g, dict) or set(g) - set(FILE_ROLES) - set(OPTIONAL_ROLES):
            raise ValueError(f"{group}: an object with win, amn, mmn, eig (file ids), and spn for spinors")
        for role in FILE_ROLES + tuple(r for r in OPTIONAL_ROLES if g.get(r)):
            if role not in g:
                raise ValueError(f"{group}: the .{role} file is missing")
            f = _own_file(db, user, g[role])
            total += int(f.size or 0)
            if role == "win":
                if f.size > 2_000_000:
                    raise ValueError("the .win file is larger than 2 MB")
                params.setdefault("_win", {})[group] = get_storage().get_bytes(f.key).decode("utf-8", "replace")
    params["_upload_mb"] = round(total / (1024 * 1024), 3)
    return params


def check_files(params: dict, limits: dict) -> dict:
    from prayoga_wannier.win import parse_win_keywords
    require(limits, "wannier.enabled")
    unknown = set(params) - {"files", "files_dn", "efermi", "seed", "spin", "_win", "_upload_mb"}
    if unknown:
        raise ValueError(f"unknown field(s): {', '.join(sorted(unknown))}")
    spin = params.get("spin", "none")
    if spin not in ("none", "collinear", "spinor"):
        raise ValueError("spin: none, collinear or spinor")
    if not params.get("files") or (spin == "collinear") != bool(params.get("files_dn")):
        raise ValueError("files: {win, amn, mmn, eig}; a collinear run also files_dn (the spin-down channel)")
    if any((params.get(g) or {}).get("spn") for g in ("files", "files_dn")) and spin != "spinor":
        raise ValueError("files.spn: the spin matrix elements are for spinor Wannier functions (spin: spinor)")
    cap = limits.get("wannier.max_upload_mb")
    if cap is not None and float(params.get("_upload_mb") or 0) > float(cap):
        raise LimitError(f"The interface files are {params['_upload_mb']:.0f} MB; your plan allows {cap} MB per run.",
                         "wannier.max_upload_mb", cap, params["_upload_mb"])
    try:
        efermi = float(params.get("efermi") or 0.0)
    except (TypeError, ValueError):
        raise ValueError("efermi: the Fermi energy of your run in eV") from None
    seed = str(params.get("seed") or "wannier")
    from prayoga_wannier.recipe import _SAFE_SEED
    if not _SAFE_SEED.match(seed):
        raise ValueError("seed: letters, digits, _ and - only")
    for group, text in (params.get("_win") or {}).items():
        kw = parse_win_keywords(text)
        try:
            nw = int(kw["num_wann"])
            nb = int(kw.get("num_bands", nw))
            nk = 1
            for x in kw["mp_grid"].replace(",", " ").split()[:3]:
                nk *= int(x)
        except (KeyError, ValueError):
            raise ValueError(f"{group}: the .win needs num_wann and mp_grid") from None
        for key, value in (("wannier.max_wann", nw), ("wannier.max_bands", nb), ("wannier.max_kpoints", nk)):
            if limits.get(key) is not None and value > limits[key]:
                raise LimitError(f"{key.split('.')[1].replace('max_', '')} = {value} is above your plan's limit of "
                                 f"{limits[key]}", key, limits[key], value)
    return {"files": dict(params["files"]), "files_dn": dict(params.get("files_dn") or {}) or None, "spin": spin,
            "efermi": efermi, "seed": seed, "_upload_mb": params.get("_upload_mb")}


def run_files(ctx, params: dict, limits: dict) -> dict:
    W = _engine()
    work = os.path.join(ctx.workdir, "wannier")

    def get(group):
        g = params.get(group)
        if not g:
            return None, None
        with open(ctx.input_path(g["win"]), encoding="utf-8", errors="replace") as fh:
            win = fh.read()
        return win, {k: ctx.input_path(g[k]) for k in ("amn", "mmn", "eig", "spn") if g.get(k)}
    win, files = get("files")
    win_dn, files_dn = get("files_dn")
    ctx.check()
    res = _run_engine(ctx, lambda: W.run_files(win, files, work, seed=params["seed"], efermi=params["efermi"],
                                               spin=params["spin"], interface_dn=files_dn, win_text_dn=win_dn,
                                               timeout_s=_budget(ctx), progress=lambda f, m: ctx.progress(0.95 * f, m),
                                               log=ctx.log, cancelled=ctx.cancelled, programs=_programs(),
                                               keep_interface=False))
    return _save(ctx, res, params, [])


# == wannier.restart ================================================================================================
def own_wannier_job(db, user, job_id) -> "object":
    from ..models import Job
    job = db.get(Job, str(job_id)) if job_id else None
    if job is None or not A.can(db, user, job, "view") or not job.kind.startswith("wannier.") or job.status != "succeeded":
        raise ValueError("Wannier run not found (it must be one of your finished Wannier runs).")
    return job


def prepare_restart(db, user, project, params: dict) -> dict:
    params = {k: v for k, v in params.items() if not k.startswith("_")}
    job = own_wannier_job(db, user, params.get("job"))
    r = job.result or {}
    if not any(n.endswith(".chk") for n in (r.get("files") or {})):
        raise ValueError("That run has no .chk file to restart from.")
    params["_run"] = {"job_id": job.id, "files": r.get("files"), "seed": r.get("seed"), "seeds": r.get("seeds"),
                      "spin": r.get("spin"), "efermi": r.get("efermi_eV"), "route": r.get("route"),
                      "summary_file": r.get("summary_file"), "recipe": (job.params or {}).get("recipe"),
                      "dft_run": r.get("dft_run")}
    return params


def check_restart(params: dict, limits: dict) -> dict:
    require(limits, "wannier.enabled")
    unknown = set(params) - {"job", "localise", "_run"}
    if unknown:
        raise ValueError(f"unknown field(s): {', '.join(sorted(unknown))}")
    n = params.get("localise", 500)
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        raise ValueError("localise: the number of iterations (a whole number >= 1)")
    cap = limits.get("wannier.max_iterations")
    if cap is not None and n > cap:
        raise LimitError(f"{n} iterations is above your plan's limit of {cap}", "wannier.max_iterations", cap, n)
    if not params.get("_run"):
        raise ValueError("job: the finished Wannier run to restart")
    return {"job": params["_run"]["job_id"], "localise": n, "_run": params["_run"]}


def run_restart(ctx, params: dict, limits: dict) -> dict:
    W = _engine()
    run = params["_run"]
    work = os.path.join(ctx.workdir, "wannier")
    os.makedirs(work, exist_ok=True)
    import shutil
    for name, fid in (run["files"] or {}).items():
        if name.endswith((".chk", ".win", ".wout", "_hr.dat", "_wsvec.dat", "_centres.xyz", "_tb.dat", ".eig",
                          "_spin_subspace.npz")) or \
                name == BANDS_NAME:
            shutil.copyfile(ctx.input_path(fid), os.path.join(work, name))
    shutil.copyfile(ctx.input_path(run["summary_file"]), os.path.join(work, "wannier_summary.json"))
    ctx.check()
    res = _run_engine(ctx, lambda: W.restart(work, more_iterations={"localise": params["localise"]},
                                             timeout_s=_budget(ctx), progress=lambda f, m: ctx.progress(0.95 * f, m),
                                             log=ctx.log, cancelled=ctx.cancelled, programs=_programs()))
    return _save(ctx, res, {"recipe": run.get("recipe")}, [],
                 extra={"restarted_from": run["job_id"], "dft_run": run.get("dft_run")})


# == wannier.postw90: the postw90 / WannierBerri files of a finished route-A run =====================================
POSTW90_OPTIONS = ("spin", "shc_ryoo", "uhu")


def _route_a_origin(db, user, job) -> tuple:
    """(the wannier.qe job a run comes from, the localisation iterations its restarts added)."""
    extra, seen = 0, 0
    while job.kind == "wannier.restart" and seen < 50:
        extra += int((job.params or {}).get("localise") or 0)
        job = own_wannier_job(db, user, (job.result or {}).get("restarted_from"))
        seen += 1
    if job.kind != "wannier.qe" or (job.result or {}).get("route") != "A" or not (job.params or {}).get("recipe"):
        raise ValueError("postw90 files are made from a run from DFT (route A, a wannier.qe run or its restarts).")
    return job, extra


def prepare_postw90(db, user, project, params: dict) -> dict:
    """The run's recipe with postw90 added, run again from its DFT run: a new nscf gives the Bloch states new phases,
    so the old .chk would not fit new overlaps - the Wannierisation is redone and its own .chk kept (a restart's
    iterations are added to the localisation)."""
    params = {k: v for k, v in params.items() if not k.startswith("_")}
    job = own_wannier_job(db, user, params.get("job"))
    origin, extra = _route_a_origin(db, user, job)
    rec = dict(origin.params["recipe"])
    its = dict(rec.get("iterations") or {})
    if extra:
        its["localise"] = int(its.get("localise", 200)) + extra
        rec["iterations"] = its
    rec["postw90"] = {"keep_files": True, **{k: params.get(k) for k in POSTW90_OPTIONS if k in params}}
    out = prepare_qe(db, user, project, {"recipe": rec})
    r = job.result or {}
    out["_postw90_of"] = {"job_id": job.id, "origin": origin.id, "localise_added": extra, "seed": r.get("seed"),
                          "omega": {k: (v or {}).get("spreads", {}).get("Total")
                                    for k, v in (r.get("quality") or {}).items()},
                          "options": {k: params.get(k) for k in POSTW90_OPTIONS if k in params}}
    return out


def check_postw90(params: dict, limits: dict) -> dict:
    of = params.get("_postw90_of")
    if not of:
        raise ValueError("job: the finished Wannier run (from DFT) whose postw90 files to make")
    for k, v in (of.get("options") or {}).items():
        if not isinstance(v, bool):
            raise ValueError(f"{k}: true or false")
    out = check_qe({k: v for k, v in params.items() if k != "_postw90_of"}, limits)
    out["_postw90_of"] = of
    return out


def run_postw90(ctx, params: dict, limits: dict) -> dict:
    of = params["_postw90_of"]
    out = run_qe(ctx, {k: v for k, v in params.items() if k != "_postw90_of"}, limits)
    after = {k: (v or {}).get("spreads", {}).get("Total") for k, v in (out.get("quality") or {}).items()}
    out["postw90_of"] = {"job_id": of["job_id"], "origin": of["origin"], "localise_added": of["localise_added"],
                         "omega_before": of.get("omega"), "omega_after": after}
    note = ("The postw90 files come with a new Wannierisation (a new nscf changes the Bloch states' phases, so the "
            "earlier .chk would not fit): use this run's model and .chk with them.")
    before = [x for x in (of.get("omega") or {}).values() if x]
    if before and after and all(after.values()):
        d = max(abs(a - b) for a, b in zip(after.values(), before))
        note += f" Its total spread differs from the earlier run's by {d:.3g} Å²."
    out["notes"] = list(out.get("notes") or []) + [note]
    out["warnings"] = list(out.get("warnings") or []) + [note]
    return out


# == wannier.model (route C, or a model made again) ===================================================================
def prepare_model(db, user, project, params: dict) -> dict:
    params = {k: v for k, v in params.items() if not k.startswith("_")}
    if params.get("job"):
        job = own_wannier_job(db, user, params["job"])
        r = job.result or {}
        params["_run"] = {"job_id": job.id, "files": r.get("files"), "seeds": r.get("seeds"), "spin": r.get("spin"),
                          "efermi": r.get("efermi_eV"), "seed": r.get("seed"), "model_file": r.get("model_file")}
    else:
        for k in ("hr", "hr_dn", "wout", "win", "centres", "wsvec", "wsvec_dn", "tb", "tb_dn"):
            if params.get(k):
                f = _own_file(db, user, params[k])
                if f.size > 200 * 1024 * 1024:
                    raise ValueError(f"the {k} file is larger than 200 MB")
    return params


def check_model(params: dict, limits: dict) -> dict:
    require(limits, "wannier.enabled")
    allowed = {"job", "_run", "hr", "hr_dn", "wout", "win", "centres", "wsvec", "wsvec_dn", "tb", "tb_dn", "spin",
               "efermi", "hop_cutoff", "max_range", "seed"}
    unknown = set(params) - allowed
    if unknown:
        raise ValueError(f"unknown field(s): {', '.join(sorted(unknown))}")
    out = {k: params[k] for k in allowed if k in params}
    try:
        out["hop_cutoff"] = float(params.get("hop_cutoff", 0.0))
        out["max_range"] = None if params.get("max_range") in (None, "") else float(params["max_range"])
        out["efermi"] = None if params.get("efermi") in (None, "") else float(params["efermi"])
    except (TypeError, ValueError):
        raise ValueError("hop_cutoff (eV), max_range (Å) and efermi (eV) are numbers") from None
    if out["hop_cutoff"] < 0 or (out["max_range"] is not None and out["max_range"] <= 0):
        raise ValueError("hop_cutoff >= 0 and max_range > 0")
    if not params.get("_run"):
        if not params.get("hr") or not (params.get("wout") or (params.get("win") and params.get("centres"))):
            raise ValueError("give a finished Wannier run (job), or the _hr.dat with the .wout (or the .win and the "
                             "_centres.xyz)")
        if params.get("spin", "none") not in ("none", "collinear", "spinor"):
            raise ValueError("spin: none, collinear or spinor")
        if params.get("spin") == "collinear" and not params.get("hr_dn"):
            raise ValueError("a collinear model needs the spin-down _hr.dat (hr_dn)")
    return out


def _matrices_from_run_model(ctx, run: dict, model) -> list:
    """The spin and position matrices of the run's own model, for a model made again without the files they come
    from (an illustrative project packed without its .chk or _tb.dat: the "lean" Fe examples). They belong to the
    Wannier functions, not to the hoppings, so a hopping cut-off leaves them as they are. Returns the names taken."""
    from prayoga_tb.model import TBModel
    want = [n for n in ("spin", "position") if not model.matrices.get(n)]
    if not want or not run.get("model_file"):
        return []
    try:
        old = TBModel.load(ctx.input_path(run["model_file"]))
    except Exception:  # noqa: BLE001  (no matrices to carry over: the model stands without them)
        return []
    if old.n_sites != model.n_sites or [old.norbs(i) for i in range(old.n_sites)] != \
            [model.norbs(i) for i in range(model.n_sites)]:
        return []
    taken = [n for n in want if old.matrices.get(n)]
    for n in taken:
        model.matrices[n] = old.matrices[n]
    if taken:
        ctx.log(f"[model] {', '.join(taken)} matrices taken from the run's own model (their source files are not kept)")
    return taken


def run_model(ctx, params: dict, limits: dict) -> dict:
    from prayoga_tb.wannier90 import from_wannier

    def text(fid):
        if not fid:
            return None
        with open(ctx.input_path(fid), encoding="utf-8", errors="replace") as fh:
            return fh.read()
    run = params.get("_run")
    kw = {"hop_cutoff": params["hop_cutoff"], "max_range": params.get("max_range")}
    if run:
        f = run["files"] or {}
        seeds, spin = run["seeds"], run["spin"]
        get = lambda s, suf: text(f.get(s + suf))  # noqa: E731
        efermi = params["efermi"] if params.get("efermi") is not None else run["efermi"]
        if spin == "collinear":
            tb, tb_dn = get(seeds[0], "_tb.dat"), get(seeds[1], "_tb.dat")
            model = from_wannier(get(seeds[0], "_hr.dat"), hr_dn=get(seeds[1], "_hr.dat"), wout=get(seeds[0], ".wout"),
                                 wsvec=get(seeds[0], "_wsvec.dat"), wsvec_dn=get(seeds[1], "_wsvec.dat"),
                                 spin="collinear", efermi=efermi, log=ctx.log, tb=tb if tb_dn else None,
                                 tb_dn=tb_dn if tb else None, **kw)
        else:
            hr = get(seeds[0], "_hr.dat")
            model = from_wannier(hr, wout=get(seeds[0], ".wout"), wsvec=get(seeds[0], "_wsvec.dat"),
                                 spin=spin or "none", efermi=efermi, log=ctx.log, tb=get(seeds[0], "_tb.dat"),
                                 spin_hr=_saved_spin(ctx, f, seeds[0], hr) if spin == "spinor" else None, **kw)
        seed = run["seed"]
        source = {"from_run": run["job_id"]}
        kept = _matrices_from_run_model(ctx, run, model)
        if kept:
            source["matrices_from_run_model"] = kept
    else:
        efermi = params.get("efermi") or 0.0
        model = from_wannier(text(params["hr"]), hr_dn=text(params.get("hr_dn")), wout=text(params.get("wout")),
                             win=text(params.get("win")), centres=text(params.get("centres")),
                             wsvec=text(params.get("wsvec")), wsvec_dn=text(params.get("wsvec_dn")),
                             tb=text(params.get("tb")), tb_dn=text(params.get("tb_dn")),
                             spin=params.get("spin", "none"), efermi=efermi, log=ctx.log, **kw)
        seed = str(params.get("seed") or "wannier")
        source = {"from_files": True}
    ctx.check()
    path = os.path.join(ctx.workdir, f"{seed}_model.json")
    model.save(path)
    fid = ctx.save_file(f"{seed}_model.json", path, "application/json")
    n_orb = sum(model.norbs(i) for i in range(model.n_sites))
    ctx.progress(1.0, "done", force=True)
    return {"seed": seed, "route": "C" if not run else "model", "model_file": fid, "efermi_eV": efermi,
            "num_orbitals": n_orb, "sites": model.n_sites, "n_hoppings": model.n_hoppings,
            "hop_cutoff": params["hop_cutoff"], "max_range": params.get("max_range"), **source}


def _saved_spin(ctx, files: dict, seed: str, hr_text: str):
    """sigma(R) of a finished spinor run from its .chk and saved subspace spin (None when the run has neither)."""
    chk, sub = files.get(seed + ".chk"), files.get(seed + "_spin_subspace.npz")
    if not (chk and sub):
        return None
    from prayoga_tb.wannier90 import parse_hr
    from prayoga_wannier.spin import spin_R_from_files
    _, Rs, _, _ = parse_hr(hr_text)
    return spin_R_from_files(ctx.input_path(chk), Rs, subspace_path=ctx.input_path(sub))


# == wannier.example: an illustrative project's finished run =========================================================
def prepare_example(db, user, project, params: dict) -> dict:
    """Only in the user's own copy of that Wannier illustrative project; dft_run: the copy's DFT run (dft.example)."""
    from .. import examples as EX
    ex_id = str(params.get("example") or "")
    ex = EX.get_example(ex_id)
    if ex is None or ex.get("product") != "wannier" or not EX.can_access(db, user, ex_id):
        raise ValueError("No such Wannier illustrative project.")
    if project is None or EX.project_example(project) != ex_id:
        raise ValueError("This job belongs to the project of the illustrative project.")
    return {"example": ex_id, "dft_run": params.get("dft_run")}


def check_example(params: dict, limits: dict) -> dict:
    require(limits, "wannier.enabled")
    if set(params) - {"example", "dft_run"} or not params.get("example"):
        raise ValueError("an illustrative project's run takes {example, dft_run}")
    return params


def run_example(ctx, params: dict, limits: dict) -> dict:
    """Copy a Wannier illustrative project's finished run into the project; its result is that of a route-A run."""
    import shutil
    from .. import examples as EX
    W = _engine()
    ex = EX.get_example(params["example"])
    if ex is None:
        raise ValueError("This illustrative project is no longer on the server.")
    ctx.progress(0.1, "copying the run's files", force=True)
    work = os.path.join(ctx.workdir, "wannier")
    os.makedirs(work, exist_ok=True)
    files = {}
    for name, src in EX.wannier_files(ex).items():
        with EX.unpacked(src) as (path, _):
            dst = os.path.join(work, name)
            shutil.copyfile(path, dst)
            files[name] = dst
    summary = EX.wannier_summary(ex)
    seed = summary.get("seed") or ex["seed"]
    files["model"] = files[f"{seed}_model.json"]
    files["summary"] = files["wannier_summary.json"]
    if "wannier_bands.json" in files:
        files["bands"] = files["wannier_bands.json"]
    res = W.WannierResult(work, files, summary)
    note = f"A copy of the run made for the illustrative project \"{ex['name']}\"."
    return _save(ctx, res, {"recipe": EX.wannier_recipe(ex)}, [],
                 extra={"dft_run": params.get("dft_run"), "density_reused": True, "example": ex["id"], "notes": [note]})


FIGURE_KINDS = ("wannier.qe", "wannier.w90", "wannier.restart", "wannier.import", "wannier.example")


def _register_figure_maker():
    from .. import figures as FIG
    FIG.register_maker(FIGURE_KINDS, make_figures, figures_possible)


_register_figure_maker()
register_job(JobKind("wannier.qe", "wannier", "Wannier90 from DFT (route A)", check_qe, run_qe, needs_project=True,
                     queue=QE_QUEUE, admit=admit, prepare=prepare_qe, route=route_wannier))
register_job(JobKind("wannier.w90", "wannier", "Wannier90 on your files (route B)", check_files, run_files,
                     needs_project=True, queue=QE_QUEUE, admit=admit_files, prepare=prepare_files))
register_job(JobKind("wannier.restart", "wannier", "Wannier90: more iterations (restart)", check_restart, run_restart,
                     needs_project=True, queue=QE_QUEUE, admit=admit_files, prepare=prepare_restart))
register_job(JobKind("wannier.postw90", "wannier", "Wannier90: files for postw90 / WannierBerri", check_postw90,
                     run_postw90, needs_project=True, queue=QE_QUEUE, admit=admit, prepare=prepare_postw90))
register_job(JobKind("wannier.model", "wannier", "Wannier model from files", check_model, run_model, needs_project=True,
                     prepare=prepare_model))
# == wannier.import: a finished run made elsewhere (prayoga_wannier.importer) ======================================
IMPORT_MAX_FILES = 2


def import_dir_files() -> list:
    """The zips in the server's import folder (settings.import_dir; local installs): [{name, bytes, modified}]."""
    import datetime
    from ..config import get_settings
    d = get_settings().import_dir
    if not d or not os.path.isdir(d):
        return []
    out = []
    for name in sorted(os.listdir(d)):
        p = os.path.join(d, name)
        if name.lower().endswith(".zip") and os.path.isfile(p):
            st = os.stat(p)
            out.append({"name": name, "bytes": st.st_size, "modified": datetime.datetime.fromtimestamp(
                st.st_mtime, datetime.timezone.utc).replace(microsecond=0).isoformat()})
    return out


def import_dir_path(name: str) -> str:
    """The path of a file in the import folder (its name only: no folders, nothing outside it)."""
    from ..config import get_settings
    d = get_settings().import_dir
    if not d or not os.path.isdir(d):
        raise ValueError("server_files: this server has no import folder (PRAYOGA_IMPORT_DIR)")
    if not isinstance(name, str) or os.path.basename(name) != name or name in ("", ".", ".."):
        raise ValueError("server_files: file names in the import folder only")
    root = os.path.realpath(d)
    p = os.path.realpath(os.path.join(root, name))
    if os.path.dirname(p) != root or not os.path.isfile(p):
        raise ValueError(f"server_files: {name} is not in the import folder")
    return p


def prepare_import(db, user, project, params: dict) -> dict:
    """The uploaded files (the owner's, ready), or files of the server's import folder (administrators), and who
    asks: an override of the band check is for administrators."""
    params = {k: v for k, v in (params or {}).items() if not k.startswith("_")}
    if params.get("server_files") is not None:
        if not user.is_admin:
            raise ValueError("server_files: only an administrator imports from the server's folder")
        names = params["server_files"]
        if params.get("files") or not isinstance(names, list) or not 1 <= len(names) <= IMPORT_MAX_FILES:
            raise ValueError("server_files: one or two file names of the import folder (and no uploaded files)")
        for n in names:
            import_dir_path(n)
        params["_sizes_mb"] = []
        params["_override_by"] = (user.name or f"user {user.id}") if params.get("override") else None   # no e-mail
        return params
    ids = params.get("files")
    if not isinstance(ids, list) or not 1 <= len(ids) <= IMPORT_MAX_FILES:
        raise ValueError("files: the export zip, or the run zip and the postw90 zip (file ids)")
    sizes = [int(_own_file(db, user, fid).size or 0) for fid in ids]
    if params.get("override") and not user.is_admin:
        raise ValueError("override: only an administrator can import a run whose bands differ from its model")
    params["_sizes_mb"] = [round(s / (1024 * 1024), 3) for s in sizes]
    params["_override_by"] = (user.name or f"user {user.id}") if params.get("override") else None   # no e-mail
    return params


def check_import(params: dict, limits: dict) -> dict:
    require(limits, "wannier.import")
    unknown = set(params) - {"files", "server_files", "efermi", "seed", "override", "_sizes_mb", "_override_by"}
    if unknown:
        raise ValueError(f"unknown field(s): {', '.join(sorted(unknown))}")
    cap = limits.get("wannier.max_import_mb")
    for mb in params.get("_sizes_mb") or []:
        if cap is not None and float(mb) > float(cap):
            raise LimitError(f"This import file is {mb:.0f} MB; your plan allows {cap} MB.", "wannier.max_import_mb",
                             cap, mb)
    efermi = params.get("efermi")
    if efermi not in (None, ""):
        try:
            efermi = float(efermi)
        except (TypeError, ValueError):
            raise ValueError("efermi: the Fermi energy of the run in eV") from None
    else:
        efermi = None
    seed = params.get("seed") or None
    if seed is not None:
        from prayoga_wannier.recipe import _SAFE_SEED
        if not _SAFE_SEED.match(str(seed)):
            raise ValueError("seed: letters, digits, _ and - only")
    if params.get("server_files"):
        return {"server_files": [str(n) for n in params["server_files"]], "efermi": efermi, "seed": seed,
                "override": bool(params.get("override")), "_sizes_mb": [], "_override_by": params.get("_override_by")}
    if not params.get("files"):
        raise ValueError("files: the export zip, or the run zip and the postw90 zip (file ids)")
    return {"files": [str(f) for f in params["files"]], "efermi": efermi, "seed": seed,
            "override": bool(params.get("override")), "_sizes_mb": params.get("_sizes_mb"),
            "_override_by": params.get("_override_by")}


def run_import(ctx, params: dict, limits: dict) -> dict:
    import datetime
    from prayoga_wannier import importer as IM
    if params.get("server_files"):                  # read in place from the import folder (nothing uploaded)
        paths = [import_dir_path(n) for n in params["server_files"]]
    else:
        ctx.progress(0.02, "downloading the files", force=True)
        paths = [ctx.input_path(fid) for fid in params["files"]]
    ctx.check()
    ctx.progress(0.3, "reading and checking the run", force=True)
    rep = IM.inspect(paths, workdir=os.path.join(ctx.workdir, "import"), efermi=params.get("efermi"),
                     seed=params.get("seed"), override=bool(params.get("override")))
    try:
        for line in IM.report_lines(rep):
            ctx.log(line)
        if rep["verdict"] == "refuse":
            ctx.save_file("import.json", json.dumps(IM.public(rep), indent=1, default=str).encode(),
                          "application/json")
            raise ValueError("Not imported: " + "; ".join(rep["errors"]))
        ctx.check()
        ctx.progress(0.6, "keeping the postw90 files and the model", force=True)
        kept = IM.materialise(rep, os.path.join(ctx.workdir, "kept"))
    finally:
        IM.close(rep)
    seed = rep["seed"]
    files = {}
    p90_name = os.path.basename(kept["postw90_zip"])
    files[p90_name] = ctx.save_file(p90_name, kept["postw90_zip"], "application/zip")
    model_name = f"{seed}_model.json" + (".gz" if kept["model"].endswith(".gz") else "")
    model_fid = ctx.save_file(model_name, kept["model"], "application/json")
    for name in ("wannier_summary.json", "recipe.json", "qe_recipe.json", "qe_scf.out", "wannier_bands.json",
                 "import.json"):
        if kept.get(name):
            files[name] = ctx.save_file(name, kept[name], "application/json" if name.endswith(".json") else "text/plain")
    summary = {}
    try:
        with open(kept["wannier_summary.json"], encoding="utf-8") as fh:
            summary = json.load(fh)
    except (OSError, KeyError, ValueError):
        pass
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
    imported = {"sources": rep["sources"], "date": now, "from": "server folder" if params.get("server_files") else "upload", "model_sha256": rep["model_sha256"],
                "band_check": rep.get("band_check"), "verdict": rep["verdict"], "override": bool(params.get("override")),
                "override_by": params.get("_override_by"), "efermi_source": rep.get("efermi_source"),
                "warnings": list(rep["warnings"]), "wannier90_version": rep.get("wannier90_version")}
    import types
    figs = save_figures(ctx, types.SimpleNamespace(            # the plots of the imported run, as for a run made here
        summary=dict(summary, seed=seed, seeds=summary.get("seeds") or rep["seeds"], model_sha256=rep["model_sha256"]),
        files={"bands": kept.get("wannier_bands.json")}), {"recipe": rep.get("recipe")}) if summary else None
    ctx.progress(1.0, "done", force=True)
    return {"seed": seed, "route": "imported", "spin": rep["spin"], "seeds": rep["seeds"], "efermi_eV": rep["efermi"],
            "figures_file": figs,
            "num_wann": rep["num_wann"], "model_file": model_fid, "summary_file": files.get("wannier_summary.json"),
            "bands_file": files.get("wannier_bands.json"), "files": files,
            "postw90": {**rep["postw90"], "file": files[p90_name]}, "warnings": list(rep["warnings"]),
            "notes": list(rep["notes"]), "imported": imported, "recipe": rep.get("recipe"),
            "qe_recipe": rep.get("qe_recipe"), "scf_out": files.get("qe_scf.out"),
            "wannier90_version": rep.get("wannier90_version"),
            "quality": {k: compact_quality(v) for k, v in (summary.get("quality") or {}).items()}}


register_job(JobKind("wannier.import", "wannier", "Wannier functions: import a run made elsewhere", check_import,
                     run_import, needs_project=True, prepare=prepare_import))
register_job(JobKind("wannier.example", "wannier", "Wannier functions: illustrative project (a finished run)",
                     check_example, run_example, needs_project=True, prepare=prepare_example))


def _dft_example_kind():
    """The DFT run of a Wannier illustrative project (the DFT module's dft.example job, in the Wannier project)."""
    from . import dft as KQ
    return JobKind(KQ.WANNIER_DFT_KIND, "wannier", "Wannier functions: the illustrative project's DFT run",
                   KQ.check_example, KQ.run_example, needs_project=True, prepare=KQ.prepare_example)


register_job(_dft_example_kind())
