# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""DFT: first-principles calculations on the server - band structures of a material, to look at on their own or to use
in SKFitter (Quantum Materials). One module for several DFT codes: each run names its ``code``; today Quantum ESPRESSO
(``dft.qe``), later possibly others (a ``dft.<code>`` job kind, a queue and a plan switch ``dft.<code>_run`` each).

``dft.qe``  runs a Quantum ESPRESSO recipe (prayoga_dft.qe: a ready-made one by ``template``, or the user's ``recipe``)
            with prayoga_dft.qe_run: pw.x SCF -> pw.x bands -> projwfc.x. The result: SKFitter's files of the run (the
            same roles as uploaded Quantum ESPRESSO files), the run as a zip (inputs, outputs, recipe, density of
            states), a summary (``qe``: Fermi energy, gap, time per step, ...), and the DFT data read as SKFitter's
            ``skfitter.dft`` job reads it (``dft``, ``meta``, ...), so the band plot and the lattice view are SKFitter's.

QE jobs go to a queue of their own ("qe"), served by one worker that runs one job at a time for all users
(deploy/docker-compose.yml: worker-qe); each user may have ``dft.max_active`` QE jobs queued or running, and
``dft.qe_hours_month`` hours of them a month (wall time, started to finished, in the current UTC month; a job is
refused once they are used up). The pseudopotential library is the folders in settings.qe_pseudo_dirs
(prayoga_dft.qe_library.PseudoLibrary).

Each run also keeps, besides SKFitter's files: its density of states when the recipe asks for one
(``<seed>_qe_dos.json``; GET /dft/runs/{job}/dos), and a provenance record (``<seed>_provenance.json``: the recipe,
the pseudopotential files with md5 and the libraries' citations, Quantum ESPRESSO's version, processes, the time of
each step, who ran it and when, the results); both are in the run's zip as well.

Until October 2026 these runs were part of SKFitter ("Generate Quantum ESPRESSO data", job ``skfitter.qe``, limits
``skfitter.qe_*``): the limits are renamed here (entitlements.rename moves plan values and user overrides), and
``skfitter.qe`` stays registered so that old jobs keep their name and a job queued during an update still runs.
"""
from __future__ import annotations

import copy
import json
import os
import re
import threading
import zipfile
from typing import Optional

from .. import access as A
from ..entitlements import LimitError, LimitSpec, raise_default, register, rename, require
from . import JobKind, register_job

register(
    LimitSpec("dft.enabled", "DFT calculations (prepare and check)", "bool", False, {"base": True, "advanced": True},
              help="The DFT module: prepare and check calculations, look at their results."),
    LimitSpec("dft.qe_run", "DFT: run Quantum ESPRESSO", "bool", False, {"base": False, "advanced": True},
              help="Run Quantum ESPRESSO on the server (band structures; data for Tight Binding)."),
    LimitSpec("dft.max_atoms", "DFT: atoms in the cell", "int", 2, {"base": 2, "advanced": 128}, unit="atoms",
              help="Atoms in the cell of a run (a defect supercell: 128 for the Advanced plan since D-1)."),
    LimitSpec("dft.max_kpoints_scf", "DFT: SCF k-points", "int", 400, {"base": 400, "advanced": 20_000},
              unit="k-points", help="n1 x n2 x n3 of the SCF k-mesh (before symmetry)."),
    LimitSpec("dft.max_kpoints_bands", "DFT: k-points on the band path", "int", 200, {"base": 200, "advanced": 2000},
              unit="k-points"),
    LimitSpec("dft.max_bands", "DFT: bands", "int", 50, {"base": 50, "advanced": 1000}, unit="bands",
              help="Bands of the band-structure run (spinor bands with spin-orbit coupling)."),
    LimitSpec("dft.max_active", "DFT jobs queued or running at once", "int", 1, {"base": 1, "advanced": 1},
              unit="jobs"),
    LimitSpec("dft.qe_hours_month", "DFT (Quantum ESPRESSO): hours a month", "float", 0,
              {"base": 0, "advanced": 20}, unit="h",
              help="Wall time of the user's Quantum ESPRESSO runs in a calendar month (UTC), started to finished. "
                   "A run is refused once the hours are used up."),
    LimitSpec("dft.qe_max_ecutwfc", "DFT (Quantum ESPRESSO): wavefunction cutoff", "int", 40,
              {"base": 40, "advanced": 120}, unit="Ry", help="ecutwfc"),
    LimitSpec("dft.qe_max_ecutrho", "DFT (Quantum ESPRESSO): charge-density cutoff", "int", 320,
              {"base": 320, "advanced": 1200}, unit="Ry", help="ecutrho"),
    LimitSpec("dft.phonons", "DFT: phonons", "bool", False, {"base": False, "advanced": True},
              help="Phonons of a run (the recipe's phonons block: ph.x, q2r.x and matdyn.x after the SCF). A q-mesh "
                   "too long for one job runs as parts of whole q-points, one job after another."),
    LimitSpec("dft.phonon_max_supercell_atoms", "DFT: phonons by finite displacements - atoms in the supercell",
              "int", 0, {"base": 0, "advanced": 128}, unit="atoms",
              help="The largest supercell of a finite-displacement phonon run (phonopy): each displaced supercell is "
                   "an SCF of this many atoms (decision D7, 20 Dec 2026)."),
    LimitSpec("dft.phonon_max_displacements", "DFT: phonons by finite displacements - displaced supercells", "int",
              0, {"base": 0, "advanced": 24}, unit="supercells",
              help="The most displaced supercells (SCFs) of one finite-displacement phonon run; they run as parts of "
                   "whole supercells, one job after another, when they do not fit in one job."),
    LimitSpec("dft.queue_choice", "DFT: choose the queue (main or small)", "bool", False,
              {"base": False, "advanced": True},
              help="The Run section's Queue choice: Automatic (the small queue for a short run, QE_SMALL_MINUTES), "
                   "Main or Small. Without it the choice is not shown and Automatic applies. Site admins have it too; "
                   "QE_QUEUE_CHOICE=false switches it off for everyone. Small is refused when the run's memory "
                   "estimate is over QE_SMALL_MEMORY; no choice changes any other limit."),
    LimitSpec("dft.density_retention_days", "DFT: charge densities kept for", "int", 30,
              {"base": 30, "advanced": 30}, unit="days",
              help="Each run keeps its charge density (pw.x's save folder without the wavefunctions, a few MB), so "
                   "a Wannier run from it needs no new SCF. Kept this long (at most as long as the run's results), "
                   "and counted in the storage."),
)
raise_default("dft.max_atoms", "advanced", 40, 128)     # D-1 (defect supercells): an Advanced plan still at 40 moves
for _old, _new in (("skfitter.qe_run", "dft.qe_run"), ("skfitter.qe_max_atoms", "dft.max_atoms"),
                   ("skfitter.qe_max_kpoints_scf", "dft.max_kpoints_scf"),
                   ("skfitter.qe_max_kpoints_bands", "dft.max_kpoints_bands"), ("skfitter.qe_max_bands", "dft.max_bands"),
                   ("skfitter.qe_max_active", "dft.max_active"), ("skfitter.qe_max_ecutwfc", "dft.qe_max_ecutwfc"),
                   ("skfitter.qe_max_ecutrho", "dft.qe_max_ecutrho")):
    rename(_old, _new)

# recipe limit (prayoga_dft.qe.check_recipe) -> plan limit
LIMIT_KEYS = {"max_atoms": "dft.max_atoms", "max_ecutwfc": "dft.qe_max_ecutwfc", "max_ecutrho": "dft.qe_max_ecutrho",
              "max_kpoints_scf": "dft.max_kpoints_scf", "max_kpoints_bands": "dft.max_kpoints_bands",
              "max_bands": "dft.max_bands", "phonons": "dft.phonons"}
QE_KIND = "dft.qe"
LEGACY_QE_KIND = "skfitter.qe"                   # the same run when it was part of SKFitter (before October 2026)
QE_KINDS = (QE_KIND, LEGACY_QE_KIND)          # Quantum ESPRESSO runs of the DFT module
HOURS_KINDS = QE_KINDS + ("wannier.qe", "wannier.postw90")   # the hours a month count these (a Wannier run's DFT
#                                                                   steps too)
DENSITY_SUFFIX = "_qe_density.zip"             # a run's charge density (kept dft.density_retention_days)
EXAMPLE_KIND = "dft.example"                     # a DFT illustrative project's finished run, copied into the project
WANNIER_DFT_KIND = "wannier.dft_example"         # the DFT run of a Wannier illustrative project, in its Wannier project
RESULT_KINDS = QE_KINDS + (EXAMPLE_KIND, WANNIER_DFT_KIND)   # jobs whose result is a DFT run (runs list, compare, DOS)
QE_QUEUE = "qe"
QE_SMALL_QUEUE = "qe-small"                        # short runs, when a small QE worker runs (route_qe)
QE_QUEUES = (QE_QUEUE, QE_SMALL_QUEUE)
RECIPE_MAX_BYTES = 200_000
ROLE_FILES = {"qe_xml": "qe_bands.xml", "qe_bands_in": "qe_bands.in", "qe_scf": "qe_scf.out",
              "qe_projwfc": "qe_projwfc_up", "qe_projwfc_down": "qe_projwfc_down"}
RUN_FILES = ("scf.in", "qe_bands.in", "projwfc.in", "qe_scf.out", "bands.out", "projwfc.out", "qe_run.json",
             "qe_bands.xml", "dos_nscf.in", "dos_projwfc.in", "dos_nscf.out", "dos_projwfc.out", "qe_dos.json",
             "relax.in", "relax.out", "qe_relaxed.yaml", "qe_defect_states.json", "moments_projwfc.in",
             "moments_projwfc.out", "potential_pp.in", "potential_pp.out", "qe_potential.json",
             "spin_bands.in", "spin_bands.out", "qe_spin", "qe_spin.1", "qe_spin.2", "qe_spin.3", "qe_spin_texture.json",
             "ph.in", "ph.out", "q2r.in", "q2r.out", "matdyn.in", "matdyn.out", "matdyn_dos.in", "matdyn_dos.out",
             "qe_phonons.json", "qe_projwfc_up", "qe_projwfc_down")
PH_PART_FILE = "_qe_ph_dyn_part{index}.zip"        # a part of a phonon run: the dynamical matrices so far
FD_PART_FILE = "_qe_fd_forces_part{index}.zip"     # a part of a finite-displacement run: the supercells' forces so far


def _Q():
    import prayoga_dft.qe as Q                      # the recipe format and checks (Qt-free core, shared with the CLI)
    return Q


def recipe_limits(limits: dict) -> dict:
    """The plan's DFT limits in the form prayoga_dft.qe.check_recipe takes, and the QE build's natx (qe_natx)."""
    from ..config import get_settings
    out = {name: limits.get(key) for name, key in LIMIT_KEYS.items()}
    out["qe_natx"] = int(getattr(get_settings(), "qe_natx", 0) or 0) or None
    return out


# == the pseudopotential library (re-read when its folders change) ==============================================
_LIB = {"sig": None, "lib": None}
_LIB_LOCK = threading.Lock()


def _signature(folders) -> tuple:
    sig = []
    for f in folders:
        try:
            for e in os.scandir(f):
                if e.is_file():
                    st = e.stat()
                    sig.append((f, e.name, st.st_size, int(st.st_mtime)))
            src = os.path.join(f, "sources")
            if os.path.isdir(src):
                for e in os.scandir(src):
                    st = e.stat()
                    sig.append((src, e.name, st.st_size, int(st.st_mtime)))
        except OSError:
            sig.append((f, None))
    return tuple(sorted(sig, key=str))


def get_library():
    from prayoga_dft.qe_library import PseudoLibrary
    from ..config import get_settings
    folders = list(get_settings().qe_pseudo_dirs)
    sig = (tuple(folders), _signature(folders))
    with _LIB_LOCK:
        if _LIB["sig"] != sig:
            _LIB["lib"], _LIB["sig"] = PseudoLibrary(folders), sig
        return _LIB["lib"]


# == a project's own pseudopotentials ===============================================================================
def project_upf_files(db, project) -> list:
    """The UPF files uploaded to a DFT project (ready input files with a usable pseudopotential name)."""
    if project is None:
        return []
    from ..models import StoredFile
    Q = _Q()
    rows = db.query(StoredFile).filter(StoredFile.project_id == project.id, StoredFile.kind == "input",
                                       StoredFile.status == "ready").order_by(StoredFile.created_at).all()
    return [f for f in rows if Q._SAFE_PSEUDO.match(f.name)]


def _upf_cache_path(f) -> str:
    from ..config import get_settings
    return os.path.join(get_settings().work_dir, "upf-cache", f.id, f.name)


def project_library(db, project):
    """(the server's library with the project's own UPF files added, {file name: StoredFile},
    {file name: why it cannot be used}). Files are read from a local cache (downloaded once per file)."""
    import prayoga_dft.qe_library as L
    from ..storage import get_storage
    base = get_library()
    files = project_upf_files(db, project)
    if not files:
        return base, {}, {}
    paths, problems, by_name = [], {}, {}
    for f in files:
        if f.name in by_name:
            problems[f.name] = "uploaded twice: delete one of the files"
            continue
        by_name[f.name] = f
        if f.size > L.USER_FILE_MAX_BYTES:
            problems[f.name] = f"{f.size / 1e6:.1f} MB: at most {L.USER_FILE_MAX_BYTES // (1024 * 1024)} MB"
            continue
        path = _upf_cache_path(f)
        if not os.path.isfile(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            try:
                get_storage().download_to(f.key, path + ".part")
                os.replace(path + ".part", path)
            except Exception as exc:  # noqa: BLE001
                problems[f.name] = f"could not be read from storage ({type(exc).__name__})"
                continue
        paths.append(path)
    lib = base.extended(paths)
    problems.update(getattr(lib, "user_problems", {}))
    return lib, by_name, problems


def prepare_qe(db, user, project, params: dict) -> dict:
    """The project's own UPF files the recipe names: {"pseudo_files": {name: file id}} (the worker fetches them) and,
    for check_qe only, where they are on this server (``_user_pseudo_paths``). Whatever the request said about them
    is replaced."""
    params = {k: v for k, v in params.items() if k not in ("pseudo_files", "_user_pseudo_paths", "scf_from",
                                                           "phonon_part", "magnetic")}
    if params.get("queue") == "auto":
        params.pop("queue")
    if params.get("queue") is not None and not params.get("phonon_continue"):   # Main / Small: who may choose
        from ..entitlements import LimitError, user_limits
        if not queue_choice_allowed(user, user_limits(user)):
            raise LimitError("Choosing the queue is not included in your plan (or not offered on this server): "
                             "leave Queue on Automatic.", "dft.queue_choice", False, True)
    if params.get("phonon_continue"):                  # the next part of a phonon run: that run's recipe and settings
        earlier, part = phonon_continuation(db, user, str(params["phonon_continue"]))
        params = {**{k: v for k, v in earlier.items() if k in CHAIN_KEYS}, "phonon_continue": str(params["phonon_continue"]),
                  "phonon_part": part}
    try:
        recipe, _ = load_request_recipe(params)
    except ValueError:
        return params                                  # check_qe says what is wrong
    Q = _Q()
    norm, _ = Q.normalize(recipe)
    if params.get("from_run"):                         # the bands etc. from an earlier run's SCF (its density)
        mode = params.get("scf") if params.get("scf") in SCF_MODES else "reuse"
        params["scf_from"] = scf_source(db, user, str(params["from_run"]), recipe, mode)
    if not params.get("phonon_continue"):              # moment (ph.x's time), SCF gap (LO-TO); later parts: the first's
        ev = phonon_evidence(db, project, recipe)
        if ev:
            params["magnetic"] = ev
    base = get_library()
    wanted = {s["pseudo"] for s in norm.get("species", []) if s.get("pseudo") and s["pseudo"] not in base}
    if not wanted or project is None:
        return params
    lib, by_name, problems = project_library(db, project)
    for name in sorted(wanted):
        if name in problems:
            raise ValueError(f"Your pseudopotential {name} cannot be used: {problems[name]}.")
    found = {n: by_name[n] for n in wanted if n in by_name and n in lib}
    if found:
        params["pseudo_files"] = {n: f.id for n, f in found.items()}
        params["_user_pseudo_paths"] = [lib.path(n) for n in found]
    return params


# == phonons (P3): the size, the parts of a long q-mesh, the chain of jobs ==========================================
CHAIN_KEYS = ("recipe", "template", "seed", "from_run", "scf", "magnetic", "queue")   # what the next part of a phonon run keeps
EVIDENCE_RUNS = 50                                     # the newest finished runs of a project looked at


def _job_recipe(job) -> Optional[dict]:
    p = job.params or {}
    if isinstance(p.get("recipe"), dict):
        return p["recipe"]
    try:
        return _Q().load_template(str(p.get("template")))
    except (KeyError, ValueError, OSError, TypeError):
        return None


def magnetic_evidence(db, project, recipe: dict) -> Optional[dict]:
    """A magnet's moment for ph.x's time (qe_phonons.time_factor): the newest finished run of the project with the
    same structure (qe_phonons.same_structure: the cell within 2 %) whose SCF recorded its absolute magnetisation -
    per magnetic atom. {"moment", "run", "name"}, or None (no project, not a magnet, no phonons, no such run)."""
    import prayoga_dft.qe_phonons as PH
    from ..models import Job
    Q = _Q()
    norm, _ = Q.normalize(recipe)
    if project is None or not norm.get("phonons") or not PH.magnetic(norm):
        return None
    jobs = db.query(Job).filter(Job.project_id == project.id, Job.kind.in_(RESULT_KINDS),
                                Job.status == "succeeded").order_by(Job.created_at.desc()).limit(EVIDENCE_RUNS).all()
    for job in jobs:
        qe = (job.result or {}).get("qe") or {}
        if qe.get("absolute_magnetization") is None:
            continue
        other = _job_recipe(job)
        try:
            on = Q.normalize(other)[0] if other is not None else None
            same = on is not None and PH.same_structure(norm, on)
        except Exception:  # noqa: BLE001  (an old or broken recipe: not this structure)
            same = False
        if same and PH.magnetic_atoms(on):
            return {"moment": round(float(qe["absolute_magnetization"]) / PH.magnetic_atoms(on), 4), "run": job.id,
                    "name": qe.get("recipe") or on.get("name")}
    return None


def gap_evidence(db, project, recipe: dict) -> Optional[dict]:
    """An SCF gap for the LO-TO term of a smeared run (qe_phonopy.nac_plan): the newest finished run of the project
    with the same structure (qe_phonons.same_structure) whose result recorded a gap (gap_eV from the bands, else the SCF mesh's scf_edges).
    {"gap_eV", "run", "name"}, or None (no project, fixed occupations, not finite displacements, no such run)."""
    import prayoga_dft.qe_phonons as PH
    from ..models import Job
    Q = _Q()
    norm, _ = Q.normalize(recipe)
    ph = norm.get("phonons") or {}
    if project is None or ph.get("method") != "finite_displacement" or norm["occupations"]["kind"] == "fixed":
        return None
    jobs = db.query(Job).filter(Job.project_id == project.id, Job.kind.in_(RESULT_KINDS),
                                Job.status == "succeeded").order_by(Job.created_at.desc()).limit(EVIDENCE_RUNS).all()
    for job in jobs:
        qe = (job.result or {}).get("qe") or {}
        edges = qe.get("scf_edges") or {}
        gap = qe.get("gap_eV") if qe.get("gap_eV") is not None else (
            edges.get("gap_eV") if not edges.get("band_overlap") else 0.0)
        if gap is None:
            continue
        other = _job_recipe(job)
        try:
            on = Q.normalize(other)[0] if other is not None else None
            same = on is not None and PH.same_structure(norm, on)
        except Exception:  # noqa: BLE001  (an old or broken recipe: not this structure)
            same = False
        if same:
            return {"gap_eV": round(float(gap), 4), "run": job.id, "name": qe.get("recipe") or on.get("name")}
    return None


def phonon_evidence(db, project, recipe: dict) -> Optional[dict]:
    """What earlier runs of the same structure tell the phonons' Check: magnetic_evidence's moment (ph.x's time) and
    gap_evidence's gap under "gap" (the LO-TO term of a smeared insulator); None when neither is known."""
    ev = dict(magnetic_evidence(db, project, recipe) or {})
    gap = gap_evidence(db, project, recipe)
    if gap:
        ev["gap"] = gap
    return ev or None


def phonon_plan(recipe: dict, lib, limits: dict, nprocs: Optional[int] = None,
                evidence: Optional[dict] = None) -> Optional[dict]:
    """The phonons of a recipe as this server would run them (None without a phonons block): the q-mesh, its
    q-points after symmetry, the perturbations, the rough seconds of ph.x and of the rest of a run (SCF, bands, ...)
    on the QE worker's processes, and the parts of whole q-points that fit the plan's job time limit (decision D2:
    each part a job with its own SCF; None when one q-point does not fit). ``evidence``: magnetic_evidence (a magnet's
    moment for ph.x's time; without it the upper bound)."""
    import math
    import prayoga_dft.qe_phonons as PH
    from ..config import get_settings, qe_processes
    Q = _Q()
    norm, _ = Q.normalize(recipe)
    if not norm.get("phonons"):
        return None
    n = nprocs or qe_processes(get_settings())[0]
    if norm["phonons"]["method"] == "finite_displacement":
        return fd_plan(recipe, norm, lib, limits, n, evidence)
    est = PH.estimate(norm, lib)
    per_q = PH.seconds_per_q(norm, recipe, lib, nprocs=n, evidence=evidence)   # k-points(q) x modes(q): ph.x's order
    ph_s = sum(per_q) if per_q else None
    factor = PH.time_factor(norm, evidence)                # x1.75 for a moment of 2 or more (or unknown)
    try:
        rest_s = Q.rough_seconds(Q.estimate_size(recipe, lib), n)
    except Exception:  # noqa: BLE001  (no estimate: the parts follow from ph.x's time alone)
        rest_s = None
    limit = float(limits.get("platform.job_time_limit_s") or 0)
    nq = est["q_irreducible"]
    if per_q and len(per_q) != nq:                         # (the counts disagree: the mean per q)
        per_q = ph_s / nq if nq else None
    budget = 0.8 * limit - (rest_s or 0) if limit else math.inf
    parts = PH.parts(nq, per_q, budget) if budget > 0 else None
    return {"qmesh": est["qmesh"], "q_irreducible": nq, "perturbations": est["perturbations"],
            "dielectric": est["dielectric"], "seconds": ph_s, "seconds_rest": rest_s, "nprocs": n,
            "seconds_per_q": [round(t, 2) for t in per_q] if isinstance(per_q, list) else None,
            "seconds_post": round(PH.post_seconds(norm), 1),
            "time_limit_s": limit or None, "parts": [list(p) for p in parts] if parts else None,
            "relax": bool(norm.get("relax")), "time_factor": factor}


FD_POST_S = 10.0                                   # phonopy after the last supercell: force constants, path, DOS


def fd_plan(recipe: dict, norm: dict, lib, limits: dict, n: int, evidence: Optional[dict] = None) -> dict:
    """phonon_plan for finite displacements (P4): the supercell, the displaced supercells and the rough seconds of
    one (prayoga_dft.qe_phonopy.estimate), the cell's own run (with ph.x at Gamma when the LO-TO term comes from DFPT)
    and phonopy; the parts of whole supercells - items 1..N are the supercells, item N + 1 the cell and phonopy, each
    part's within 80 % of the job time limit (D2). ``evidence``: phonon_evidence (its "gap": the LO-TO term's)."""
    import math
    import prayoga_dft.qe_phonons as PH
    import prayoga_dft.qe_phonopy as FD
    Q = _Q()
    choice = FD.supercell_choice(norm) or {}
    from ..config import get_settings
    est = FD.estimate(norm, recipe, lib, nprocs=n, memory_cap_mb=_memory_mb(get_settings().qe_memory)) or {}
    nd = est.get("displacements") or 0
    nac = FD.nac_plan(norm, lib, gap=(evidence or {}).get("gap"))
    labels = FD.labelled_points(norm)
    smaller = None
    if choice and not choice.get("given") and choice["smallest"] != choice["matrix"]:   # the one to offer instead
        sm = FD.estimate(norm, recipe, lib, nprocs=n, matrix=choice["smallest"]) or {}
        exact = FD.exact_points(choice["smallest"], labels)
        smaller = {"matrix": choice["smallest"], "description": FD.describe_matrix(norm, choice["smallest"]),
                   "atoms": sm.get("atoms"), "memory_mb": (sm.get("memory") or {}).get("total_mb"),
                   "exact": exact, "interpolated": [lab for lab, _ in labels if lab not in exact]}
    cell = copy.deepcopy(Q.load_recipe(recipe))
    if nac["mode"] == "dfpt":
        cell["phonons"] = {"method": "dfpt", "qmesh": [1, 1, 1], "dielectric": True, "dos": False}
    else:
        cell.pop("phonons", None)
    try:
        rest_s = Q.rough_seconds(Q.estimate_size(cell, lib), n)
        if nac["mode"] == "dfpt":
            cn, _ = Q.normalize(cell)
            rest_s = (rest_s or 0) + (PH.seconds(cn, cell, lib, nprocs=n) or 0)
    except Exception:  # noqa: BLE001
        rest_s = None
    each = est.get("seconds_each")
    items = ([each] * nd + [(rest_s or 0) + FD_POST_S]) if each else None
    limit = float(limits.get("platform.job_time_limit_s") or 0)
    budget = 0.8 * limit if limit else math.inf
    parts = PH.parts(nd + 1, items, budget) if items and nd else None
    return {"method": "finite_displacement", "supercell": est.get("matrix"), "supercell_atoms": est.get("atoms"),
            "displacements": nd, "kmesh": est.get("kmesh"), "nac": nac, "items": nd + 1 if nd else None,
            "q_irreducible": None, "qmesh": None, "perturbations": None, "dielectric": nac["mode"] != "off",
            "seconds": each * nd if each else None, "seconds_each": each, "seconds_rest": rest_s,
            "seconds_post": FD_POST_S, "seconds_items": [round(t, 2) for t in items] if items else None,
            "nprocs": n, "time_limit_s": limit or None, "parts": [list(p) for p in parts] if parts else None,
            "relax": bool(norm.get("relax")), "time_factor": None,
            "description": FD.describe_matrix(norm, est["matrix"]) if est.get("matrix") else None,
            "memory_mb": (est.get("memory") or {}).get("total_mb"),
            "memory_arrays_mb": (est.get("memory") or {}).get("arrays_mb"), "smaller": smaller,
            "pools": est.get("pools") or 1}


def _dur(seconds) -> str:
    """A rough time as the page writes it (web lib/qe roughFromSeconds): 10 s steps below 90 s, then minutes, then
    hours with one decimal."""
    if not seconds:
        return "?"
    if seconds < 90:
        return f"{max(10, round(seconds / 10) * 10)} s"
    return f"{round(seconds / 60)} min" if seconds < 5400 else f"{seconds / 3600:.1f} h"


def phonon_issues(plan: dict, limits: dict, qmesh_note: str = "") -> list:
    """What the checks say about a recipe's phonons on this plan: the plan switch (D7), a q-point that does not fit
    in one job, a relaxation with more than one part, and one note with the q-mesh (``qmesh_note``: the recipe
    check's own line, merged in), the time and the parts."""
    Q = _Q()
    out = []
    if not limits.get("dft.phonons"):
        out.append(Q.Issue("error", "limit.phonons", "phonons", "phonons are on the Advanced plan (dft.phonons): "
                           "ask for access, or remove the phonons block"))
        return out
    if plan.get("method") == "finite_displacement":
        return fd_issues(plan, limits, qmesh_note)
    parts = plan["parts"]
    if parts is None:
        out.append(Q.Issue("error", "phonons.time", "phonons",
                           f"one q-point (about {_dur((plan['seconds'] or 0) / max(1, plan['q_irreducible'] or 1))}) "
                           f"with the SCF and the rest of the run (about {_dur(plan['seconds_rest'])}) does not fit in "
                           f"one job (your plan's limit {_dur(plan['time_limit_s'])}): a smaller cell, lower cutoffs or a "
                           "coarser k-mesh"))
        return out
    if len(parts) > 1 and plan["relax"]:
        out.append(Q.Issue("error", "phonons.relax_parts", "phonons",
                           f"the phonons run in {len(parts)} parts, each with its own SCF: it cannot relax first (each "
                           "part would relax on its own) - run the relaxation, then the phonons from its relaxed recipe "
                           "(Continue from the relaxed structure)"))
        return out
    when = (f"in {len(parts)} jobs one after another (q-points "
            + ", ".join(f"{a}-{b}" if a != b else f"{a}" for a, b in parts)
            + "), each with its own SCF; the last adds q2r.x, matdyn.x and the bands" if len(parts) > 1
            else "in this run, after the SCF")
    head = qmesh_note or (f"{plan['q_irreducible']} q-point(s), at most {plan['perturbations']} perturbations")
    out.append(Q.Issue("note", "phonons.parts", "phonons",
                       f"{head}; about {_dur(plan['seconds'])} of ph.x on {plan['nprocs']} process"
                       f"{'es' if plan['nprocs'] != 1 else ''}"
                       + (f" ({plan['lane']}, every part; rough)" if plan.get("lane") and len(parts) > 1 else
                          f" ({plan['lane']}; rough)" if plan.get("lane") else " (rough)") + f", {when}"
                       + (f"; {plan['time_factor']['note']}" if (plan.get("time_factor") or {}).get("note") else "")))
    return out


def fd_issues(plan: dict, limits: dict, note: str = "") -> list:
    """phonon_issues for finite displacements: the plan's supercell atoms and displacements (D7), a supercell that does
    not fit in one job, and one note - the recipe check's supercell line (``note``), the time and the parts."""
    Q = _Q()
    out = []
    atoms, nd = plan.get("supercell_atoms") or 0, plan.get("displacements") or 0
    amax, dmax = int(limits.get("dft.phonon_max_supercell_atoms") or 0), int(limits.get("dft.phonon_max_displacements") or 0)
    if atoms > amax:
        out.append(Q.Issue("error", "limit.phonon_supercell", "phonons.supercell", f"the supercell has {atoms} atoms; "
                           f"your plan allows {amax} (dft.phonon_max_supercell_atoms): a smaller supercell "
                           "(phonons.supercell or supercell_min_length), or ask for more"))
    if nd > dmax:
        out.append(Q.Issue("error", "limit.phonon_displacements", "phonons", f"{nd} displaced supercells; your plan "
                           f"allows {dmax} (dft.phonon_max_displacements): a more symmetric cell, or ask for more"))
    if out:
        return out
    mem, cap = plan.get("memory_mb"), plan.get("memory_cap_mb")
    sm = plan.get("smaller") or {}
    offer = ""
    if sm.get("atoms"):
        offer = (f"; the smaller supercell {sm['description']} ({sm['atoms']} atoms, about "
                 f"{(sm.get('memory_mb') or 0) / 1024:.1f} GB) would need less (phonons.supercell: {sm['matrix']}), "
                 f"with {', '.join(sm['interpolated']) or 'no labelled point'} interpolated")
    if mem and cap and mem > cap:
        out.append(Q.Issue("error", "phonons.memory", "phonons.supercell",
                           f"each displaced supercell's SCF needs about {mem / 1024:.1f} GB on {plan['nprocs']} "
                           f"processes (rough), more than the Quantum ESPRESSO worker's {cap / 1024:.1f} GB "
                           f"({plan.get('memory_setting') or 'QE_MEMORY'}){offer}; or fewer processes, or more memory "
                           "for the worker"))
        return out
    parts = plan["parts"]
    if parts is None:
        out.append(Q.Issue("error", "phonons.time", "phonons",
                           f"one displaced supercell (about {_dur(plan.get('seconds_each'))}) or the cell's own run "
                           f"(about {_dur(plan.get('seconds_rest'))}) does not fit in one job (your plan's limit "
                           f"{_dur(plan['time_limit_s'])}): a smaller supercell, lower cutoffs or a coarser k-mesh"))
        return out
    nd1 = plan["items"]

    def span(a, b):
        sc = f"supercells {a}-{min(b, nd1 - 1)}" if a < min(b, nd1 - 1) else f"supercell {a}" if a <= nd1 - 1 else ""
        return " and ".join(x for x in (sc, "the cell" if b == nd1 else "") if x)
    when = (f"in {len(parts)} jobs one after another ({'; '.join(span(a, b) for a, b in parts)})" if len(parts) > 1
            else "in this run, then the cell's own run")
    head = note or f"{plan['displacements']} displaced supercell(s) of {plan['supercell_atoms']} atoms"
    lane = f" ({plan['lane']}{', every part' if len(parts) > 1 else ''}; rough)" if plan.get("lane") else " (rough)"
    small = plan.get("small_memory") or {}
    why_main = ""
    if small.get("need_mb"):                             # the small queue would have taken it, but for its memory
        why_main = (f"; the supercells need about {small['need_mb'] / 1024:.1f} GB on {small['nprocs']} processes, more "
                    f"than the small queue's {small['cap_mb'] / 1024:.1f} GB (QE_SMALL_MEMORY): the main queue"
                    + (offer.replace("would need less", "would fit the small queue") if offer and sm.get("memory_mb")
                       and sm["memory_mb"] * 1.2 <= small["cap_mb"] else ""))
    out.append(Q.Issue("note", "phonons.parts", "phonons",
                       f"{head}; about {_dur(plan['seconds'])} of pw.x for the supercells on {plan['nprocs']} process"
                       f"{'es' if plan['nprocs'] != 1 else ''}"
                       + (f" ({plan['pools']} k-point pools)" if (plan.get("pools") or 1) > 1 else "")
                       + (f" and about {mem / 1024:.1f} GB" if mem else "") + f"{lane}, {when}{why_main}"))
    return out


def phonon_continuation(db, user, job_id: str) -> tuple:
    """(the earlier part's params, the next part) for the next job of a phonon run in parts: the earlier part must be
    the user's own finished, not-last part of a phonon run whose dynamical matrices are kept."""
    from ..models import Job, StoredFile
    job = db.get(Job, job_id)
    if job is None or job.owner_id != user.id or job.kind not in QE_KINDS:
        raise ValueError(f"No phonon run {job_id} of yours to continue.")
    pp = (job.result or {}).get("phonon_part")
    if job.status != "succeeded" or not isinstance(pp, dict) or pp.get("final"):
        raise ValueError(f"Run {job_id} is not a finished part of a phonon run with parts still to run.")
    dyn = db.get(StoredFile, pp.get("dyn_file") or "")
    if dyn is None or dyn.status != "ready":
        raise ValueError(f"The dynamical matrices of run {job_id} are not kept any more: run the phonons again.")
    parts, i = pp["parts"], int(pp["index"]) + 1
    a, b = parts[i - 1]
    nxt = {"index": i, "parts": parts, "start_q": a, "last_q": b, "final": i == len(parts), "dyn_file": dyn.id,
           "from_job": job.id}
    if pp.get("queue"):                                # the lane of the first part: every part goes there
        nxt["queue"] = pp["queue"]
    return dict(job.params or {}), nxt


def _check_part(pp, plan: dict) -> dict:
    """A later part (prepare_qe made it from the earlier part) checked against the recipe's q-points."""
    ok = (isinstance(pp, dict) and isinstance(pp.get("parts"), list) and pp["parts"]
          and all(isinstance(x, list) and len(x) == 2 and all(isinstance(v, int) for v in x) for x in pp["parts"])
          and isinstance(pp.get("index"), int) and 2 <= pp["index"] <= len(pp["parts"])
          and isinstance(pp.get("dyn_file"), str))
    if not ok or pp["parts"][-1][1] != (plan.get("items") or plan["q_irreducible"]) or pp["parts"][0][0] != 1 \
            or [pp["start_q"], pp["last_q"]] != pp["parts"][pp["index"] - 1]:
        raise ValueError("phonon_continue: the parts of that phonon run do not fit this recipe's q-points")
    out = {"index": pp["index"], "parts": pp["parts"], "start_q": pp["start_q"], "last_q": pp["last_q"],
           "final": pp["index"] == len(pp["parts"]), "dyn_file": pp["dyn_file"], "from_job": str(pp.get("from_job"))}
    if pp.get("queue") in (QE_SMALL_QUEUE, QE_QUEUE):
        out["queue"] = pp["queue"]
    return out


def after_qe(factory, job_id: str, status: str) -> None:
    """A finished part of a phonon run that is not the last: queue the next part (as its owner, with the limits of
    now). When it cannot be queued, the finished part's result says why (``phonons_stopped``)."""
    from ..models import Job, Project, User
    with factory() as s:
        job = s.get(Job, job_id)
        pp = (job.result or {}).get("phonon_part") if job is not None else None
        if status != "succeeded" or not isinstance(pp, dict) or pp.get("final"):
            return
        params = {k: v for k, v in (job.params or {}).items() if k in CHAIN_KEYS}
        params["phonon_continue"] = job.id
        user = s.get(User, job.owner_id)
        project = s.get(Project, job.project_id) if job.project_id else None
        from ..api.jobs import queue_job
        from . import JOB_KINDS
        try:
            if project is not None and not A.allows(A.role_of(s, user, project), "run"):
                raise ValueError("whoever started the phonons may no longer run jobs in this project")
            queue_job(s, user, JOB_KINDS[QE_KIND], project, params)
        except Exception as exc:  # noqa: BLE001  (limits of now, hours, the queue: the chain stops, the reason is kept)
            s.rollback()
            job = s.get(Job, job_id)
            why = getattr(exc, "detail", None) or str(exc)
            job.result = {**(job.result or {}), "phonons_stopped":
                          f"Part {int(pp['index']) + 1} of {len(pp['parts'])} of the phonons was not queued: {why}"}
            s.commit()


# == a run from an earlier run's SCF ================================================================================
CONTROL_FREE = ("tstress", "tprnfor", "disk_io")   # &CONTROL settings a continued SCF may change (D1, 20 Dec 2026)


def scf_signature(recipe: dict, mode: str = "reuse") -> dict:
    """What decides a run's SCF (its charge density): the structure, the species (pseudopotentials, starting moments,
    angles), the cutoffs, spin, DFT+U, the occupations and the expert system settings. The bands, DOS and projections
    settings, the electrons' thresholds and the SCF k-mesh are not part of it (the density comes from the earlier run;
    its mesh is what it was)."""
    Q = _Q()
    n, _ = Q.normalize(recipe)
    sig = {k: n.get(k) for k in ("structure", "species", "cutoffs", "spin", "hubbard", "occupations")} \
        | {"extra.system": (n.get("extra") or {}).get("system")}
    if mode == "continue":            # the SCF runs again: an electric field, a dipole or a gate would change it too
        sig["extra.control"] = {k: v for k, v in ((n.get("extra") or {}).get("control") or {}).items()
                                if k not in CONTROL_FREE}
    return json.loads(json.dumps(sig, default=str))


def _differences(a: dict, b: dict, where: str = "") -> list:
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            out += _differences(a.get(k), b.get(k), f"{where}.{k}" if where else str(k))
        return out
    if isinstance(a, float) or isinstance(b, float):
        try:
            return [] if abs(float(a) - float(b)) <= 1e-8 * max(1.0, abs(float(a))) else [where]
        except (TypeError, ValueError):
            pass
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += _differences(x, y, f"{where}[{i}]")
        return out
    return [] if a == b else [where]


def scf_state(text: str) -> dict:
    """How far a pw.x SCF got, from its output: {"converged": True / False / None (not said), "accuracy_Ry": the last
    estimated SCF accuracy, "iterations", "conv_thr_Ry"}. pw.x 7.5 stops an SCF that reaches electron_maxstep with
    "convergence NOT achieved" and still writes its charge density (and JOB DONE): that density is kept, and
    starting from it is allowed, but it is not a converged SCF."""
    acc = re.findall(r"estimated scf accuracy\s*<\s*([-+0-9.EeDd]+)\s*Ry", text)
    thr = re.search(r"convergence threshold\s*=\s*([-+0-9.EeDd]+)", text)
    num = lambda v: float(v.replace("D", "E").replace("d", "e"))  # noqa: E731
    converged = True if re.search(r"convergence has been achieved", text) else \
        False if re.search(r"convergence NOT achieved|stopped by user request", text, re.I) else None
    return {"converged": converged, "accuracy_Ry": num(acc[-1]) if acc else None, "iterations": len(acc),
            "conv_thr_Ry": num(thr.group(1)) if thr else None}


SCF_MODES = ("reuse", "continue")     # a run from an earlier SCF (from_run): its density as it is (no SCF; the
                                      # default), or the SCF run again from it (P2, startingpot 'file')


def scf_note(state: dict) -> str:
    """"" for a converged SCF, else a sentence for the log and the warnings."""
    if not state or state.get("converged") is not False:
        return ""
    acc, thr = state.get("accuracy_Ry"), state.get("conv_thr_Ry")
    if state.get("accepted_Ry") is not None:          # the convergence ladder accepted it
        return (f"its SCF was accepted at {state['accepted_Ry']:.2e} Ry by the convergence ladder (target "
                + (f"{thr:.2e} Ry" if thr is not None else "?") + f"; median accuracy over its stalled iterations "
                + (f"{acc:.2e} Ry" if acc is not None else "?") + f" after {state.get('iterations') or '?'} "
                "iterations), not converged to its conv_thr")
    return ("its SCF did not converge: it stopped after " + str(state.get("iterations") or "?") + " iterations at an "
            "estimated accuracy of " + (f"{acc:.1e} Ry" if acc is not None else "?")
            + (f" (target {thr:.0e} Ry)" if thr is not None else "")
            + " - usually fine for band energies when below about 1e-5 Ry, but not a converged SCF")


def scf_source(db, user, job_id: str, recipe: dict, mode: str = "reuse") -> dict:
    """The earlier run whose SCF a new run starts from: {"job_id", "density_file", "scf_out_file", "seed"} - its kept
    charge density and SCF output (a finished run keeps them; a failed one whose SCF had finished too). Refuses a run
    that is not the user's, has no density (any more), or whose SCF settings differ from ``recipe``'s. mode
    "continue" (P2): the SCF runs again from that density - conv_thr and the electrons' settings, nbnd, the SCF k-mesh
    and tstress / tprnfor may change; the rest must match (and an electric field, dipole or gate too)."""
    from ..models import Job, StoredFile
    job = db.get(Job, job_id)
    if job is None or not A.can(db, user, job, "view") or job.kind not in QE_KINDS:
        raise ValueError(f"No run {job_id} of yours to start from.")
    res = job.result or {}
    seed = res.get("seed") or (job.params or {}).get("seed") or ""
    files = dict(res.get("qe_files") or {})
    for f in db.query(StoredFile).filter(StoredFile.job_id == job.id, StoredFile.status == "ready").all():
        if f.name.endswith(DENSITY_SUFFIX):
            files.setdefault("qe_density.zip", f.id)
        elif f.name.endswith("_qe_scf.out"):
            files.setdefault("qe_scf.out", f.id)
    dens = db.get(StoredFile, files.get("qe_density.zip") or "")
    scf = db.get(StoredFile, files.get("qe_scf.out") or "")
    if dens is None or dens.status != "ready" or scf is None or scf.status != "ready":
        raise ValueError(f"Run {job_id} has no kept SCF (charge density and SCF output): it did not get that far, or "
                         "its density has expired - run the SCF again.")
    earlier = res.get("relaxed_recipe") or (job.params or {}).get("recipe") or {}
    if (job.params or {}).get("template") and not earlier:
        earlier = _Q().load_template(job.params["template"])
    if earlier.get("relax") and not res.get("relaxed_recipe"):
        raise ValueError(f"Run {job_id} relaxed the atoms but its relaxed structure is not kept.")
    diff = _differences(scf_signature(earlier, mode), scf_signature(recipe, mode))
    if diff:
        raise ValueError("This recipe's SCF differs from run " + job_id + "'s (" + ", ".join(diff[:6])
                         + (", ..." if len(diff) > 6 else "") + "): " + (
                             "to continue its SCF only conv_thr and the electrons' settings, the bands, the SCF k-mesh "
                             "and tstress / tprnfor may change - the structure, pseudopotentials, cutoffs, spin, U, "
                             "occupations and the expert system settings stay." if mode == "continue" else
                             "only the bands, DOS and projections settings may change for a run from an earlier SCF."))
    out = {"job_id": job.id, "seed": seed, "density_file": dens.id, "scf_out_file": scf.id}
    lad = ((res.get("qe") or {}).get("scf_convergence") or {}) if isinstance(res.get("qe"), dict) else {}
    if job.status == "succeeded" and lad.get("stopped") in ("stall", "max_iterations"):
        # an SCF the convergence ladder accepted at a looser level: said so, and a continue finishes it
        out.update(converged=False, accuracy_Ry=lad.get("median_Ry"), conv_thr_Ry=lad.get("target_Ry"),
                   iterations=lad.get("iterations"), accepted_Ry=lad.get("accepted_Ry"))
    if job.status != "succeeded":                      # a failed run's SCF: did it converge?
        from ..storage import get_storage
        try:
            st = scf_state(get_storage().get_bytes(scf.key).decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001
            st = {}
        if st.get("converged") is False:
            out.update(converged=False, accuracy_Ry=st.get("accuracy_Ry"), conv_thr_Ry=st.get("conv_thr_Ry"),
                       iterations=st.get("iterations"))
    return out


# == checks ======================================================================================================
def seedname(seed) -> str:
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(seed or "").strip()).strip("._-")
    if not s:
        raise ValueError("Give a seedname (letters, digits, _ . -): the result files are called <seedname>_qe_bands.xml, ...")
    return s[:60]


def load_request_recipe(params: dict) -> tuple:
    """(recipe dict, template id or None) from a request: {"template": id} or {"recipe": {...}}."""
    Q = _Q()
    template, recipe = params.get("template"), params.get("recipe")
    if (template is None) == (recipe is None):
        raise ValueError("give either a ready-made recipe (template) or your own recipe")
    if template is not None:
        try:
            return Q.load_template(str(template)), str(template)
        except KeyError:
            raise ValueError(f"no ready-made recipe '{template}'") from None
    if not isinstance(recipe, dict):
        raise ValueError("recipe must be an object (the recipe file read as YAML / JSON)")
    if len(json.dumps(recipe)) > RECIPE_MAX_BYTES:
        raise ValueError("the recipe is too large")
    return Q.load_recipe(recipe), None


def raise_for_issues(issues) -> None:
    """A plan limit first (LimitError, so the page can offer 'Request access'), else the recipe's errors."""
    errs = [i for i in issues if i.level == "error"]
    if not errs:
        return
    for i in errs:
        if i.code.startswith("limit."):
            key = LIMIT_KEYS.get(i.code[len("limit."):], "dft.qe_run")
            raise LimitError(i.message, key)
    raise ValueError("The recipe has errors: " + "; ".join(f"{i.where}: {i.message}" for i in errs[:8])
                     + (f" (+{len(errs) - 8} more)" if len(errs) > 8 else ""))


def check_qe(params: dict, limits: dict) -> dict:
    require(limits, "dft.enabled")
    require(limits, "dft.qe_run")
    if not isinstance(params, dict):
        raise ValueError("params must be an object")
    unknown = set(params) - {"recipe", "template", "seed", "pseudo_files", "_user_pseudo_paths", "from_run", "scf_from",
                             "scf", "phonon_continue", "phonon_part", "magnetic", "queue", "time_estimate"}
    if unknown:
        raise ValueError(f"unknown field(s): {', '.join(sorted(unknown))}")
    recipe, template = load_request_recipe(params)
    lib = get_library()
    if not len(lib):
        raise ValueError("This server has no pseudopotential library yet - ask the administrator.")
    pseudo_files = params.get("pseudo_files") or {}
    if pseudo_files:                                   # the project's own files (prepare_qe found them)
        lib = lib.extended(params.get("_user_pseudo_paths") or [])
    Q = _Q()
    raise_for_issues(Q.check_recipe(recipe, pseudos=lib, limits=recipe_limits(limits)))
    out = {"recipe": recipe, "template": template, "seed": seedname(params.get("seed") or template or "qe"),
           "code": "qe"}
    reuse = bool(params.get("from_run")) and params.get("scf") != "continue"
    ev = params.get("magnetic") if isinstance(params.get("magnetic"), dict) else None   # prepare_qe's
    forced = chosen_queue(params)                      # the Run section's Queue (prepare_qe checked who may choose)
    lane = qe_lane(recipe, lib, limits, scf_reuse=reuse, evidence=ev, queue=forced) \
        if forced or Q.normalize(recipe)[0].get("phonons") else None
    if lane is not None and lane.get("refused"):
        raise ValueError(lane["refused"][0].upper() + lane["refused"][1:])
    est_lane = lane
    if est_lane is None:                               # the time it is queued with, for the calibration
        try:
            est_lane = qe_lane(recipe, lib, limits, scf_reuse=reuse)
        except Exception:  # noqa: BLE001  (no estimate: nothing recorded)
            est_lane = None
    if est_lane and est_lane.get("seconds") and not (est_lane.get("parts") or 0) > 1:     # one job: the whole run
        out["time_estimate"] = {"seconds": est_lane["seconds"], "queue": est_lane["queue"],
                                "nprocs": est_lane["nprocs"]}
    if forced:
        out["queue"] = params["queue"]
    plan = lane["phonons"] if lane else None
    if plan is None and (params.get("phonon_continue") or params.get("phonon_part")):
        raise ValueError("phonon_continue: this recipe has no phonons")
    if plan is not None:                               # phonons (P3): the plan, the time, the parts (D2, D7)
        raise_for_issues(phonon_issues(plan, limits))
        if ev:
            out["magnetic"] = {k: ev[k] for k in ("moment", "run", "name") if k in ev}
        if params.get("from_run") and params.get("scf") != "continue":
            raise ValueError("Phonons need the SCF's wavefunctions: continue the earlier run's SCF (Continue this "
                             "SCF), not its charge density as it is.")
        if params.get("phonon_continue"):              # a later part: as prepare_qe found it (the first part's lane)
            out["phonon_part"] = _check_part(params.get("phonon_part"), plan)
            out["phonon_continue"] = str(params["phonon_continue"])
        elif len(plan["parts"]) > 1:                   # every part on the lane chosen for all of them (qe_lane)
            a, b = plan["parts"][0]
            out["phonon_part"] = {"index": 1, "parts": plan["parts"], "start_q": a, "last_q": b, "final": False,
                                  "queue": lane["queue"]}
        else:
            out["phonon_lane"] = lane["queue"]
    if pseudo_files:
        out["pseudo_files"] = {str(k): str(v) for k, v in pseudo_files.items()}
    mode = params.get("scf")
    if mode is not None and mode not in SCF_MODES:
        raise ValueError(f"scf: one of {', '.join(SCF_MODES)} (a run from an earlier SCF: its density as it is, or the "
                         "SCF run again from it)")
    if mode is not None and not params.get("from_run"):
        raise ValueError("scf: only with from_run (the run whose SCF this one starts from)")
    if params.get("from_run"):
        sf = params.get("scf_from")
        if not isinstance(sf, dict) or not sf.get("density_file"):
            raise ValueError("from_run: the earlier run's SCF was not found")
        if Q.normalize(recipe)[0].get("relax"):
            raise ValueError("A run from an earlier SCF cannot relax the atoms: start from that run's relaxed recipe.")
        out["from_run"] = str(params["from_run"])
        if mode == "continue":                         # the SCF again, from that density (P2)
            out["scf"] = "continue"
        out["scf_from"] = {k: str(sf[k]) for k in ("job_id", "seed", "density_file", "scf_out_file")}
        if sf.get("converged") is False:               # an SCF that stopped unconverged (scf_source)
            out["scf_from"]["converged"] = False
            for k in ("accuracy_Ry", "conv_thr_Ry", "accepted_Ry"):        # accepted_Ry: the convergence ladder
                if isinstance(sf.get(k), (int, float)):
                    out["scf_from"][k] = float(sf[k])
            if isinstance(sf.get("iterations"), int):
                out["scf_from"]["iterations"] = sf["iterations"]
    return out


def check_legacy(params: dict, limits: dict) -> dict:
    raise ValueError("Quantum ESPRESSO runs have moved to the DFT module: create a DFT project, run it there, and "
                     "use \"Import from a DFT project\" in the Slater-Koster fit's DFT step (Tight Binding).")


def _active_query(db):
    from ..models import ACTIVE_JOB_STATUSES, Job
    return db.query(Job).filter(Job.queue.in_(QE_QUEUES), Job.status.in_(ACTIVE_JOB_STATUSES))


LANES = {QE_SMALL_QUEUE: "small queue", QE_QUEUE: "main queue"}
QUEUE_CHOICES = {"auto": None, "main": QE_QUEUE, "small": QE_SMALL_QUEUE}   # the Run section's Queue (params "queue")
# the Check's time, calibrated on this server (1.0.1): each QE run records the estimate it was queued with
# (params["time_estimate"]); the Check scales its estimate by the median of actual / estimated over the last
# CALIBRATION_RUNS finished runs of that queue - at least CALIBRATION_MIN of them, each estimated at CALIBRATION_MIN_S
# or more (shorter runs are mostly start-up) - the factor kept within CALIBRATION_RANGE.
CALIBRATION_RUNS = 20
CALIBRATION_MIN = 3
CALIBRATION_MIN_S = 60.0
CALIBRATION_RANGE = (0.2, 5.0)


def time_calibration(db, queue: str, kinds=("dft.qe",)) -> Optional[dict]:
    """{"factor", "runs", "queue"} for the Check's time on ``queue`` (QE_QUEUE / QE_SMALL_QUEUE), or None with fewer
    than CALIBRATION_MIN runs to go by."""
    import statistics
    from ..models import Job
    rows = (db.query(Job.params, Job.queue, Job.started_at, Job.finished_at)
            .filter(Job.kind.in_(list(kinds)), Job.status == "succeeded", Job.started_at.isnot(None),
                    Job.finished_at.isnot(None)).order_by(Job.finished_at.desc()).limit(10 * CALIBRATION_RUNS).all())
    ratios = []
    for params, job_queue, started, finished in rows:
        te = (params or {}).get("time_estimate") if isinstance(params, dict) else None
        if not isinstance(te, dict) or not isinstance(te.get("seconds"), (int, float)):
            continue
        ran_on = job_queue if job_queue in LANES else te.get("queue")
        if ran_on != queue or te["seconds"] < CALIBRATION_MIN_S:
            continue
        ratios.append((finished - started).total_seconds() / float(te["seconds"]))
        if len(ratios) == CALIBRATION_RUNS:
            break
    if len(ratios) < CALIBRATION_MIN:
        return None
    lo, hi = CALIBRATION_RANGE
    return {"factor": round(min(hi, max(lo, statistics.median(ratios))), 2), "runs": len(ratios), "queue": queue}


def queue_choice_allowed(user, limits: dict) -> bool:
    """Whether the user may choose the queue: a small QE worker runs here (QE_SMALL_MINUTES > 0), the site allows it
    (QE_QUEUE_CHOICE) and the plan has dft.queue_choice, or the user is a site admin."""
    from ..config import get_settings
    s = get_settings()
    if not s.qe_queue_choice or s.qe_small_minutes <= 0:
        return False
    return bool(limits.get("dft.queue_choice")) or bool(getattr(user, "is_admin", False))


def chosen_queue(params: dict) -> Optional[str]:
    """The queue the request chose ("qe" / "qe-small"), or None for Automatic. ValueError for an unknown choice."""
    c = params.get("queue")
    if c is None:
        return None
    if c not in QUEUE_CHOICES:
        raise ValueError(f"queue: one of {', '.join(QUEUE_CHOICES)}")
    return QUEUE_CHOICES[c]


def queue_record(params: dict, queue: Optional[str]) -> dict:
    """The run card's line: the queue the run went to and whether it was chosen."""
    q = queue if queue in LANES else QE_QUEUE
    return {"queue": q, "label": LANES[q], "chosen": params.get("queue") in ("main", "small")}


def qe_lane(recipe: dict, lib, limits: dict, *, scf_reuse: bool = False, evidence: Optional[dict] = None,
            queue: Optional[str] = None) -> dict:
    """Where a run goes and what it gets, as route_qe sends it: {"queue": "qe-small" | "qe", "label": "small queue" |
    "main queue", "nprocs", "seconds" (rough, the whole run - every part of a phonon run), "phonons" (phonon_plan on
    that lane's processes, or None)}. The small worker (qe_small_minutes > 0) takes a run whose rough time on its
    qe_small_nprocs processes is at most qe_small_minutes - for a phonon run in parts, every part (each with its own
    SCF and its share of ph.x) - and whose memory fits its cap; everything else goes to the main worker
    (qe_processes: QE_NPROCS within QE_CPUS). ``scf_reuse``: a run from an earlier SCF's density as it is (no SCF).
    ``evidence``: magnetic_evidence for the phonons' time. ``queue``: a queue the user chose (the Run section's Queue):
    that lane, whatever the time; the small queue with "refused" (the reason) when the memory estimate is over
    QE_SMALL_MEMORY."""
    from ..config import get_settings, qe_processes
    s = get_settings()
    Q = _Q()
    try:
        est = Q.estimate_size(recipe, lib)             # its work includes a relaxation's
    except Exception:  # noqa: BLE001  (no estimate: the main worker, time unknown)
        est = {}
    work = est.get("work") or 0
    if scf_reuse:
        work -= (est.get("work_scf") or 0) + (est.get("work_relax") or 0)
    try:                                               # the pw.x / ph.x steps the run has (their k-point pools)
        norm = Q.normalize(recipe)[0]
    except Exception:  # noqa: BLE001
        norm = {}
    steps = ({"bands"} | ({"scf"} if not scf_reuse else set()) | ({"relax"} if norm.get("relax") else set())
             | ({"dos"} if norm.get("dos") else set())
             | ({"phonons"} if (norm.get("phonons") or {}).get("method", "dfpt") == "dfpt" and norm.get("phonons")
                else set()))

    def on(n: int, queue: str) -> dict:
        base = Q.rough_seconds({"work": work, "projwfc_seconds": est.get("projwfc_seconds")}, n) if work > 0 else None
        plan = phonon_plan(recipe, lib, limits, nprocs=n, evidence=evidence)
        parts = per_part = None
        if plan is not None and plan.get("method") == "finite_displacement" and plan["parts"]:
            items = plan["seconds_items"]                   # the supercells, then the cell's run and phonopy
            per_part = [sum(items[a - 1:b]) for a, b in plan["parts"]]
            parts = len(plan["parts"])
        elif plan is not None and plan["parts"] and plan["q_irreducible"] and plan["seconds"]:
            nq = plan["q_irreducible"]
            pq = plan.get("seconds_per_q")
            per_part = [(base or 0) + (sum(pq[a - 1:b]) if pq else plan["seconds"] * (b - a + 1) / nq)
                        for a, b in plan["parts"]]
            per_part[-1] += plan.get("seconds_post") or 0          # q2r.x and matdyn.x (path, DOS) in the last part
            parts = len(plan["parts"])
        total = (sum(per_part) if per_part else
                 (base or 0) + ((plan or {}).get("seconds") or 0) if base or plan else None)
        if plan is not None:
            plan["lane"] = LANES[queue]
            if plan.get("method") == "finite_displacement":   # the worker's memory, for fd_issues
                cap = _memory_mb(s.qe_small_memory if queue == QE_SMALL_QUEUE else s.qe_memory)
                plan["memory_cap_mb"] = cap
                plan["memory_setting"] = "QE_SMALL_MEMORY" if queue == QE_SMALL_QUEUE else "QE_MEMORY"
        cap = _memory_mb(s.qe_small_memory if queue == QE_SMALL_QUEUE else s.qe_memory)
        pools = {st: k for st, k in Q.step_pools(est, n, cap).items() if k > 1 and st in steps} if est else {}
        if plan and plan.get("method") == "finite_displacement" and (plan.get("pools") or 1) > 1:
            pools["supercells"] = plan["pools"]          # the displaced supercells' pw.x (supercell_pools)
        return {"queue": queue, "label": LANES[queue], "nprocs": n, "seconds": round(total, 1) if total else None,
                "longest_job_s": max(per_part) if per_part else total, "parts": parts, "phonons": plan,
                "pools": pools}

    if queue == QE_QUEUE or (queue == QE_SMALL_QUEUE and s.qe_small_minutes <= 0):
        return on(qe_processes(s)[0], QE_QUEUE)
    if s.qe_small_minutes > 0:
        n = max(1, int(s.qe_small_nprocs))
        small = on(n, QE_SMALL_QUEUE)
        fits = bool(small["longest_job_s"]) and small["longest_job_s"] <= 60 * s.qe_small_minutes
        if small["phonons"] is not None and not small["phonons"]["parts"]:
            fits = False
        # memory: all processes together (prayoga_dft.qe.memory_need, with each process's own share), with a
        # margin of 1.2; without the parts (an old estimate) the per-process estimate x processes x 1.5
        cap = _memory_mb(s.qe_small_memory)
        need = Q.memory_need(est, n) if est else None
        need_mb = None
        if cap and need and need["total_mb"] * 1.2 > cap:
            fits, need_mb = False, need["total_mb"]
        if cap and not need and est.get("memory_mb") and est["memory_mb"] * n * 1.5 > cap:
            fits, need_mb = False, est["memory_mb"] * n
        fd_mem = (small["phonons"] or {}).get("memory_mb") if (small["phonons"] or {}).get("method") == \
            "finite_displacement" else None
        fd_over = bool(cap and fd_mem and fd_mem * 1.2 > cap)     # the displaced supercells' SCF (finite displacements)
        if queue == QE_SMALL_QUEUE:                    # chosen: the small queue unless its memory is too small
            if need_mb or fd_over:
                mb = fd_mem if fd_over else need_mb
                small["refused"] = (f"the small queue cannot take this run: it needs about {mb / 1024:.1f} GB "
                                    f"(with a margin of 1.2), more than the small queue's {cap / 1024:.1f} GB "
                                    "(QE_SMALL_MEMORY). Choose Main or Automatic.")
            return small
        if fits and not fd_over:
            return small
        main = on(qe_processes(s)[0], QE_QUEUE)
        if fd_over and main["phonons"] is not None:            # the Check says why it is not the small queue
            main["phonons"]["small_memory"] = {"need_mb": fd_mem, "cap_mb": cap, "nprocs": n}
        return main
    return on(qe_processes(s)[0], QE_QUEUE)


def route_qe(params: dict) -> Optional[str]:
    """"qe-small" for a run the small worker takes (qe_lane), else None (the main QE worker). The parts of a phonon
    run all go where the first went (its phonon_part keeps the queue); a queue the user chose (check_qe's "queue")
    is kept. A rough estimate (within about a factor 1.5):
    a run sent to the small worker that turns out longer still finishes, only more slowly."""
    from ..config import get_settings
    lane = (params.get("phonon_part") or {}).get("queue") or params.get("phonon_lane") or QUEUE_CHOICES.get(
        params.get("queue"))                           # phonons' lane, else the queue the user chose
    if lane in (QE_SMALL_QUEUE, QE_QUEUE):            # phonons: the lane check_qe chose with the plan's time limit
        return QE_SMALL_QUEUE if lane == QE_SMALL_QUEUE and get_settings().qe_small_minutes > 0 else None
    if get_settings().qe_small_minutes <= 0:
        return None
    try:
        lib = get_library()                            # the bands come from the pseudopotentials when nbnd is not set
        if params.get("pseudo_files"):
            lib = lib.extended(params.get("_user_pseudo_paths") or [])
        lane = qe_lane(params["recipe"], lib, {},
                       scf_reuse=bool(params.get("scf_from")) and params.get("scf") != "continue")
    except Exception:  # noqa: BLE001  (no estimate: the main worker)
        return None
    return QE_SMALL_QUEUE if lane["queue"] == QE_SMALL_QUEUE else None


def _memory_mb(text) -> Optional[float]:
    """MB of a docker memory size ("6g", "6000m", "512k"); None when not given or not readable."""
    m = re.match(r"^\s*([0-9.]+)\s*([kmgt]?)i?b?\s*$", str(text or "").lower())
    if not m:
        return None
    return float(m.group(1)) * {"k": 1 / 1024, "m": 1, "g": 1024, "t": 1024 * 1024, "": 1 / (1024 * 1024)}[m.group(2)]


def qe_hours_used(db, user, now=None) -> float:
    """Hours of the user's Quantum ESPRESSO runs in the current UTC month: wall time from start to finish (to now for
    a running job), the part of it in this month."""
    from ..models import Job, utcnow
    from ..quotas import month_start
    now = now or utcnow()
    start = month_start(now)
    rows = db.query(Job.started_at, Job.finished_at).filter(
        Job.owner_id == user.id, Job.kind.in_(HOURS_KINDS), Job.started_at.isnot(None),
        (Job.finished_at.is_(None)) | (Job.finished_at >= start)).all()
    secs = 0.0
    for a, b in rows:
        b = b or now
        secs += max(0.0, (min(b, now) - max(a, start)).total_seconds())
    return secs / 3600.0


def qe_budget(db, user, limits: dict, now=None) -> dict:
    hours = float(limits.get("dft.qe_hours_month") or 0)
    used = qe_hours_used(db, user, now)
    return {"hours": hours, "used": round(used, 3), "left": round(max(0.0, hours - used), 3)}


def _hm(hours: float) -> str:
    m = int(round(hours * 60))
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


def admit_qe(db, user, limits: dict) -> None:
    from ..config import get_settings
    from ..models import Job
    s = get_settings()
    if not s.qe_available:
        raise ValueError("Quantum ESPRESSO is not installed on this server yet.")
    from ..workdirs import full_message
    full = full_message()                               # the work folder at its cap (PRAYOGA_WORK_MAX_GB)
    if full:
        raise ValueError(full)
    b = qe_budget(db, user, limits)
    if b["used"] >= b["hours"]:
        if b["hours"] <= 0:
            msg = "Your plan has no Quantum ESPRESSO hours."
        else:
            msg = (f"You have used your Quantum ESPRESSO time for this month: {_hm(b['used'])} of "
                   f"{b['hours']:g} h, 0 min left. It starts again on the 1st (UTC), or ask for more.")
        raise LimitError(msg, "dft.qe_hours_month", b["hours"], b["used"])
    mine = _active_query(db).filter(Job.owner_id == user.id).count()
    allowed = int(limits.get("dft.max_active") or 1)
    if mine >= allowed:
        raise LimitError(f"You already have {mine} Quantum ESPRESSO job{'s' if mine > 1 else ''} queued or running "
                         f"(your plan allows {allowed} at a time): wait for it to finish, or cancel it.",
                         "dft.max_active", allowed, mine + 1)
    waiting = _active_query(db).filter(Job.status == "queued").count()
    if waiting >= s.qe_max_queue:
        raise ValueError(f"The Quantum ESPRESSO queue is full ({waiting} jobs waiting). Please try again later.")


def queue_position(db, job) -> Optional[int]:
    """1 for the next queued QE job, 2 for the one after, ...; None when the job is not waiting."""
    from ..models import Job
    if job.status != "queued":
        return None
    ahead = _active_query(db).filter(Job.queue == job.queue, Job.status == "queued",
                                     Job.created_at < job.created_at).count()
    return ahead + 1


def queue_status(db) -> dict:
    q = _active_query(db)
    return {"running": q.filter_by(status="running").count(), "queued": q.filter_by(status="queued").count()}


def queue_loads(db) -> dict:
    """Each QE queue's load for the Run section's Queue: {"main": {"running", "queued"}, "small": {...} or None (no
    small worker here)}."""
    from ..config import get_settings
    from ..models import ACTIVE_JOB_STATUSES, Job

    def one(queue: str) -> dict:
        q = db.query(Job).filter(Job.queue == queue, Job.status.in_(ACTIVE_JOB_STATUSES))
        return {"running": q.filter_by(status="running").count(), "queued": q.filter_by(status="queued").count()}
    return {"main": one(QE_QUEUE), "small": one(QE_SMALL_QUEUE) if get_settings().qe_small_minutes > 0 else None}


# == the job =====================================================================================================
def _child_cpu() -> float:
    try:
        import resource
        r = resource.getrusage(resource.RUSAGE_CHILDREN)
        return float(r.ru_utime + r.ru_stime)
    except (ImportError, OSError):                 # pragma: no cover - Windows
        return 0.0


def run_qe(ctx, params: dict, limits: dict) -> dict:
    import prayoga_dft.qe_run as R
    from ..config import get_settings
    from ..jobs import JobCancelled
    Q = _Q()
    s = get_settings()
    recipe, seed = params["recipe"], params["seed"]
    lib = get_library()
    if params.get("pseudo_files"):                     # the project's own UPF files, fetched like any input file
        lib = lib.extended([ctx.input_path(fid) for fid in params["pseudo_files"].values()])
        bad = {n: w for n, w in getattr(lib, "user_problems", {}).items() if n in params["pseudo_files"]}
        if bad:
            raise ValueError("Your pseudopotential " + "; ".join(f"{n}: {w}" for n, w in bad.items()))
    ctx.check()
    margin = min(120.0, max(20.0, 0.05 * ctx.time_limit_s))       # time left to save the files after the run
    budget = max(30.0, ctx.time_limit_s - ctx.elapsed() - margin)
    programs = None
    if s.qe_bin_dir:
        programs = {p: [os.path.join(s.qe_bin_dir, p)] for p in ("pw.x", "projwfc.x", "pp.x", "bands.x", "ph.x",
                                                                   "q2r.x", "matdyn.x")}
    work = os.path.join(ctx.workdir, "qe")
    scf_from = None
    if params.get("scf_from"):                         # the bands etc. from an earlier run's charge density
        sf = params["scf_from"]
        scf_from = {"density_zip": ctx.input_path(sf["density_file"]), "scf_out": ctx.input_path(sf["scf_out_file"]),
                    "job_id": sf["job_id"], "seed": sf.get("seed")}
        if params.get("scf") == "continue":
            ctx.log(f"SCF continued from run {sf['job_id']} ({sf.get('seed')}): it starts from that run's charge "
                    "density and converges again with this recipe's settings")
            if sf.get("converged") is False:
                ctx.log("note: that run's SCF had not converged - this run finishes it")
        else:
            ctx.log(f"SCF from run {sf['job_id']} ({sf.get('seed')}): its charge density, no SCF in this run")
            if sf.get("converged") is False:
                ctx.log("note: " + scf_note({**sf, "converged": False}))
    pp = params.get("phonon_part")
    part = None
    fd = (Q.normalize(recipe)[0].get("phonons") or {}).get("method") == "finite_displacement"
    if pp and fd:                                      # finite displacements (P4): supercells start_q..last_q
        part = {"start": pp["start_q"], "last": pp["last_q"], "final": pp["final"]}
        if pp.get("dyn_file"):
            part["forces_zip"] = ctx.input_path(pp["dyn_file"])
        ctx.log(f"phonons: part {pp['index']} of {len(pp['parts'])} (displaced supercells {pp['start_q']}-"
                f"{pp['last_q']}{' - the last is the cell' if pp['final'] else ''})")
    elif pp:                                           # a part of a phonon run in parts (D2)
        part = {"start_q": pp["start_q"], "last_q": pp["last_q"], "final": pp["final"]}
        if pp.get("dyn_file"):
            part["dyn_zip"] = ctx.input_path(pp["dyn_file"])
        ctx.log(f"phonons: part {pp['index']} of {len(pp['parts'])} (q-points {pp['start_q']}-{pp['last_q']})"
                + (", then q2r.x, matdyn.x and the rest of the run" if pp["final"] else ""))
    from ..config import qe_processes
    nprocs, fewer = qe_processes(s)
    if fewer:
        ctx.log(fewer)
    ctx.progress(0.0, "Quantum ESPRESSO: starting", force=True)
    cpu0 = _child_cpu()
    try:
        mem_name = "QE_SMALL_MEMORY" if route_qe(params) == QE_SMALL_QUEUE else "QE_MEMORY"   # the guard's message
        if fd:                                         # the displaced supercells, then (last part) cell and phonopy
            import prayoga_dft.qe_phonopy_run as FR
            try:
                res = FR.run_part(recipe, work, lib, part=part, nprocs=nprocs, programs=programs, timeout_s=budget,
                                  progress=lambda f, m: ctx.progress(0.9 * f, m), log=ctx.log,
                                  cancelled=ctx.cancelled, limits=recipe_limits(limits),
                                  prefix=re.sub(r"[^A-Za-z0-9_\-]", "_", seed)[:40], keep_pdos=True, keep_density=True,
                                  memory_limit_name=mem_name)
            except FR.FDError as exc:
                raise ValueError(f"Phonons (finite displacements): {exc}") from exc
        else:
            res = R.run_recipe(recipe, work, lib, nprocs=nprocs, programs=programs, timeout_s=budget,
                               progress=lambda f, m: ctx.progress(0.9 * f, m), log=ctx.log, cancelled=ctx.cancelled,
                               limits=recipe_limits(limits), prefix=re.sub(r"[^A-Za-z0-9_\-]", "_", seed)[:40],
                               keep_pdos=True, keep_density=scf_from is None or params.get("scf") == "continue",
                               scf_from=scf_from, scf_mode=params.get("scf") or "reuse", phonon_part=part,
                               memory_limit_name=mem_name)
    except R.Cancelled as exc:
        kept = save_failure(ctx, work, seed, recipe, re.sub(r"[^A-Za-z0-9_\-]", "_", seed)[:40])
        if kept:                                       # a long run cancelled: its outputs, first attempts too
            ctx.log(f"the cancelled run's files are kept in the project: {', '.join(kept)}")
        raise JobCancelled("Cancelled by the user.") from exc
    except R.QERunError as exc:
        if exc.tail:
            ctx.log(f"--- last lines of the {R.STEP_NAMES.get(exc.step, exc.step)} ---\n{exc.tail}")
        kept = save_failure(ctx, work, seed, recipe, re.sub(r"[^A-Za-z0-9_\-]", "_", seed)[:40])
        raise ValueError(f"Quantum ESPRESSO, {exc}" + (f" (kept in the project: {', '.join(kept)})" if kept else "")) \
            from exc
    except Q.RecipeError as exc:
        raise ValueError(str(exc)) from exc
    finally:
        ctx.extra_cpu_seconds += max(0.0, _child_cpu() - cpu0)
    ctx.check()
    if pp and not pp["final"]:                         # a part of the phonons: its matrices (forces) only
        return save_phonon_part(ctx, params, recipe, seed, res, fd=fd)

    ctx.progress(0.9, "saving the results", force=True)
    prov = _provenance(ctx, params, recipe, lib, res.summary, {})
    prov_path = os.path.join(ctx.workdir, f"{seed}_provenance.json")
    bundle = os.path.join(ctx.workdir, f"{seed}_qe_run.zip")
    pdos_dir = os.path.join(res.workdir, R.PDOS_DIR)
    pdos = sorted(os.listdir(pdos_dir)) if os.path.isdir(pdos_dir) else []

    def write_bundle(prov_file):
        with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as z:   # inputs, outputs, DOS and the run's summary
            for name in RUN_FILES:
                p = os.path.join(res.workdir, name)
                if os.path.isfile(p):
                    z.write(p, name)
            for name in pdos:
                z.write(os.path.join(pdos_dir, name), f"pdos/{name}")
            for name, arc in run_extra_files(seed).items():   # the run's other files: matrices, density, matdyn's
                p = res.files.get(name)
                if p and os.path.isfile(p):
                    z.write(p, arc)
            z.writestr("recipe.yaml", Q.dump_recipe(recipe))
            z.write(prov_file, "provenance.json")
    return save_and_read(ctx, params, recipe, seed, res.files, res.summary, provenance=prov, provenance_path=prov_path,
                         bundle_path=bundle, write_bundle=write_bundle, pdos_files=len(pdos))


def save_phonon_part(ctx, params: dict, recipe: dict, seed: str, res, fd: bool = False) -> dict:
    """The result of a part of a phonon run that is not the last: the dynamical matrices so far (this part's and the
    earlier ones') as <seed>_qe_ph_dyn_part<n>.zip - for finite displacements the supercells' forces so far,
    <seed>_qe_fd_forces_part<n>.zip -, for the next part (after_qe queues it)."""
    import prayoga_dft.qe_run as R
    pp = params["phonon_part"]
    if fd:
        import prayoga_dft.qe_phonopy_run as FR
        fid = ctx.save_file(seed + FD_PART_FILE.format(index=pp["index"]), res.files[FR.FORCES_ZIP], "application/zip")
        n = len(pp["parts"])
        ctx.progress(1.0, f"part {pp['index']} of {n} done: the next part is queued", force=True)
        return {"seed": seed, "code": "qe", "qe": {"recipe": recipe.get("name"), "template": params.get("template"),
                                                   "seconds": res.summary.get("seconds"),
                                                   "phonons": res.summary.get("phonons")},
                "qe_files": {FR.FORCES_ZIP: fid}, "phonon_part": {**pp, "dyn_file": fid}, "warnings": [],
                "message": f"Phonons: part {pp['index']} of {n} (displaced supercells {pp['start_q']}-{pp['last_q']}) "
                           "done"}
    fid = ctx.save_file(seed + PH_PART_FILE.format(index=pp["index"]), res.files[R.PH_DYN_ZIP], "application/zip")
    summary = res.summary
    qe = {k: summary.get(k) for k in SUMMARY_KEYS}
    qe.update(recipe=recipe.get("name"), template=params.get("template"), queue=queue_record(params, route_qe(params)))
    n = len(pp["parts"])
    ctx.progress(1.0, f"part {pp['index']} of {n} done: the next part is queued", force=True)
    return {"seed": seed, "code": "qe", "qe": qe, "qe_files": {"qe_ph_dyn.zip": fid},
            "phonon_part": {**pp, "dyn_file": fid},
            "warnings": [f"Quantum ESPRESSO: {w}" for w in summary.get("warnings") or []],
            "message": f"Phonons: part {pp['index']} of {n} (q-points {pp['start_q']}-{pp['last_q']}) done"}


def run_extra_files(seed: str) -> dict:
    """{result file name (prayoga_dft.qe_run): name in the project and in the run's zip} for the files a run makes
    beyond RUN_FILES: ph.x's matrices with the force constants, the charge density, matdyn.x's own outputs."""
    import prayoga_dft.qe_run as R
    import prayoga_dft.qe_phonopy_run as FR
    out = {R.PH_DYN_ZIP: f"{seed}_{R.PH_DYN_ZIP}", R.DENSITY_FILE: f"{seed}{DENSITY_SUFFIX}",
           FR.PHONOPY_FILE: f"{seed}_{FR.PHONOPY_FILE}", FR.FORCES_ZIP: f"{seed}_{FR.FORCES_ZIP}"}
    out.update({"matdyn" + ext: f"{seed}{ext}" for ext in R.PH_RAW})
    return out


FAILED_SUFFIX = "_qe_failed.zip"               # a failed run's inputs, outputs and CRASH files


# the result files a failed run's zip keeps too (results/...): a run that fails at its last step - reading the
# results, a late optional program - does not lose hours of bands and projections
KEEP_ON_FAILURE = ("qe_bands.xml", "qe_projwfc_up", "qe_projwfc_down", "qe_spin", "qe_spin.1", "qe_spin.2", "qe_spin.3",
                   "qe_spin_texture.json", "qe_dos.json", "qe_relaxed.yaml")


def save_failure(ctx, work: str, seed: str, recipe: dict, prefix: str) -> list:
    """What a failed run leaves for finding out why, saved in the project before the work folder goes: the inputs,
    the programs' outputs and error streams and Quantum ESPRESSO's CRASH file(s) as <seed>_qe_failed.zip, and - when
    the SCF had finished - its charge density (<seed>_qe_density.zip, as a finished run keeps it). The names saved."""
    import prayoga_dft.qe_run as R
    Q = _Q()
    kept = []
    if not os.path.isdir(work):
        return kept
    try:
        path = os.path.join(ctx.workdir, f"{seed}{FAILED_SUFFIX}")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            dirs = [(work, ""), (os.path.join(work, R.OUTDIR[2:]), "qe_scratch/")]
            dirs += [(os.path.join(work, x), x + "/") for x in sorted(os.listdir(work))   # finite displacements' runs
                     if (x.startswith("disp_") or x == "cell") and os.path.isdir(os.path.join(work, x))]
            for d, sub in dirs:
                if not os.path.isdir(d):
                    continue
                for name in sorted(os.listdir(d)):
                    p = os.path.join(d, name)
                    if os.path.isfile(p) and (name.startswith("CRASH") or               # *.1: a first attempt's
                                              name.endswith((".in", ".out", ".err", ".out.1", ".err.1")) or
                                              name.startswith("qe_bands.in")) and os.path.getsize(p) < 50_000_000:
                        z.write(p, sub + name)
                    elif not sub and name in KEEP_ON_FAILURE and os.path.isfile(p) and os.path.getsize(p) < 500_000_000:
                        z.write(p, "results/" + name)      # what the steps that finished made: a late failure keeps it
            z.writestr("recipe.yaml", Q.dump_recipe(recipe))
            z.writestr("log.txt", ctx.log_text())
        kept.append(os.path.basename(path))
        ctx.save_file(os.path.basename(path), path, "application/zip")
    except Exception as exc:  # noqa: BLE001 - keeping the files must not hide the run's own error
        ctx.log(f"the failed run's files could not be kept: {type(exc).__name__}: {exc}")
    try:
        dens = R.save_density(work, prefix)
        if dens is None and os.path.isfile(os.path.join(work, R.DENSITY_FILE)):     # kept by the runner when it
            dens = os.path.join(work, R.DENSITY_FILE)                              # stopped the SCF (time, cancel)
        scf_out = os.path.join(work, R.STEPS[0][3])
        scf_text = R._read(scf_out) if os.path.isfile(scf_out) else ""
        # a finished SCF (converged or not), or one stopped through pw.x's soft exit (the convergence ladder, the
        # time limit): pw.x wrote its density before stopping
        if dens and ("JOB DONE" in scf_text or re.search(r"stopped by user request", scf_text, re.I)):
            ctx.save_file(f"{seed}{DENSITY_SUFFIX}", dens, "application/zip")
            ctx.save_file(f"{seed}_qe_scf.out", scf_out, "text/plain")       # with the density: a later run's SCF
            kept += [f"{seed}{DENSITY_SUFFIX}", f"{seed}_qe_scf.out"]
    except Exception as exc:  # noqa: BLE001
        ctx.log(f"the SCF's charge density could not be kept: {type(exc).__name__}: {exc}")
    if kept:
        ctx.log("kept in the project: " + ", ".join(kept))
    return kept


SUMMARY_KEYS = ("qe_version", "fermi_energy_eV", "fermi_source", "gap_eV", "kpoints_path", "bands", "electrons", "lsda",
                "noncolin", "spinorbit", "seconds", "steps", "warnings", "nprocs", "dos", "gap_direct", "band_overlap",
                "vbm_point", "cbm_point", "total_magnetization", "absolute_magnetization", "site_moments", "relax",
                "defect_states", "total_energy_eV", "surface", "scf_from", "spin_texture", "phonons",
                "scf_convergence")


BAND_WINDOW_EV = (-6.0, 6.0)                       # the figures' energy range around E_F (as the compare view)
DOS_WINDOW_EV = (-8.0, 6.0)                        # (as the DOS view)


def figure_views(files: dict, recipe: dict, summary: dict, seed: str) -> list:
    """The plots of a DFT run's result as figure views [(stem, view)] (prayoga_core.figures): the band structure
    (spin up and down for a spin-polarised run), the density of states per element (when the run has one; spin down
    drawn below zero), the spin texture <sigma_z> along the path (when it has one; states in degenerate pairs grey) and
    a slab's planar-averaged potential with the Fermi and vacuum levels.
    Energies from E_F. The interactive analyses across runs (compare, defect levels and formation energies, spin maps)
    are not part of a run's figures."""
    import numpy as np
    import prayoga_dft.qe_results as QR
    ef = summary.get("fermi_energy_eV") or 0.0
    views = []
    xml = files.get("qe_bands.xml")
    if xml and os.path.isfile(xml):
        b = QR.read_bands_xml(xml, recipe)
        rel = lambda E: (np.asarray(E, float) - ef).round(5).tolist()      # noqa: E731
        sets = ([{"name": "spin up", "energies": rel(b["up"]), "color": "#2a78d6", "linestyle": "-"},
                 {"name": "spin down", "energies": rel(b["down"]), "color": "#d64545", "linestyle": "--"}]
                if b.get("lsda") else [{"name": None, "energies": rel(b["energies"]), "color": "#2e213e"}])
        gap = summary.get("gap_eV")
        views.append((f"{seed}_1_band_structure", {
            "type": "bands", "title": f"Band structure - {recipe.get('name') or seed}", "x": b["x"],
            "ticks": b.get("ticks") or [], "y_label": "E − E_F (eV)", "window": list(BAND_WINDOW_EV), "sets": sets,
            **({"note": f"gap along the path {gap:.3f} eV"} if gap else {})}))
    dos_path = files.get("qe_dos.json")
    if dos_path and os.path.isfile(dos_path):
        with open(dos_path, encoding="utf-8") as fh:
            d = json.load(fh)
        e = np.asarray(d["energies"], float) - (d.get("fermi_eV") if d.get("fermi_eV") is not None else ef)
        keep = (e >= DOS_WINDOW_EV[0]) & (e <= DOS_WINDOW_EV[1])
        series = []

        def col(src, k):
            v = src.get(k)
            return np.zeros(len(e)) if v is None else np.asarray(v, float)

        def add(name, src):
            if d.get("spin"):
                series.append({"name": f"{name} up", "values": col(src, "up")[keep].tolist()})
                series.append({"name": f"{name} down", "values": (-col(src, "down"))[keep].tolist()})
            else:
                series.append({"name": name, "values": col(src, "dos")[keep].tolist()})
        add("Total", d["total"])
        for el in dict.fromkeys(p["element"] for p in d.get("projected") or []):
            parts = [p for p in d["projected"] if p["element"] == el]
            add(el, {k: np.sum([col(p, k) for p in parts], axis=0)
                     for k in (("up", "down") if d.get("spin") else ("dos",))})
        views.append((f"{seed}_2_density_of_states", {
            "type": "curve", "title": "Density of states", "x": {"label": "E − E_F (eV)", "values": e[keep].tolist()},
            "series": series, "y_label": "DOS (states/eV/cell)" + (", spin down below zero" if d.get("spin") else ""),
            "marker_x": 0.0}))
    tex_path = files.get("qe_spin_texture.json")
    if tex_path and os.path.isfile(tex_path):
        with open(tex_path, encoding="utf-8") as fh:
            t = json.load(fh)
        if t.get("layout") == "path":
            E = np.asarray(t["energies_eV"], float) - (t.get("fermi_eV") if t.get("fermi_eV") is not None else ef)
            sz = np.asarray(t["sz"], float)
            for k, pairs in enumerate((t.get("pairs") or {}).get("by_k") or []):
                for pair in pairs:                       # a degenerate pair: no spin of its own (grey)
                    for n in pair:
                        sz[k, n - 1] = np.nan
            inside = (E.max(axis=0) >= BAND_WINDOW_EV[0]) & (E.min(axis=0) <= BAND_WINDOW_EV[1])
            views.append((f"{seed}_3_spin_texture_sz", {
                "type": "bands", "title": "Spin texture: <σz> along the path", "x": t["x"], "ticks": t.get("ticks") or [],
                "y_label": "E − E_F (eV)", "window": list(BAND_WINDOW_EV), "sets": [],
                "colors": {"energies": E[:, inside].tolist(),
                           "values": np.where(np.isfinite(sz), sz, None)[:, inside].tolist(),
                           "label": "<σz>", "vmin": -1, "vmax": 1}}))
    pot = files.get("qe_potential.json")
    if pot and os.path.isfile(pot):                      # a slab: the planar-averaged potential and the vacuum levels
        with open(pot, encoding="utf-8") as fh:
            w = json.load(fh)
        p, f = w["profile"], w.get("work_function") or {}
        lines = [{"name": "planar average", "x": p["z_A"], "y": p["v_eV"]},
                 {"name": "Fermi level", "x": [0, p["c_A"]], "y": [f.get("fermi_eV"), f.get("fermi_eV")]}]
        for side in ("top", "bottom"):
            pl = (f.get("plateaus") or {}).get(side)
            if pl:
                lines.append({"name": f"vacuum, {side}", "x": [pl["from_A"], pl["to_A"]],
                              "y": [pl["level_eV"], pl["level_eV"]]})
        views.append((f"{seed}_4_potential", {"type": "lines", "title": "Planar-averaged potential",
                                              "lines": lines, "x_label": "z along the normal (Å)",
                                              "y_label": "Potential (eV)"}))
    ph = files.get("qe_phonons.json")
    if ph and os.path.isfile(ph):                        # phonons (P3): the dispersion and the DOS, in cm-1
        with open(ph, encoding="utf-8") as fh:
            r = json.load(fh)
        disp = r.get("dispersion") or {}
        if disp.get("branches"):
            br = np.asarray(disp["branches"], float)     # (branches, points)
            lo, hi = float(min(0.0, br.min())), float(br.max())
            xs, rows = disp["x"], br.T.round(3).tolist()       # a jump (K|U): two points at one x - the figure
                                                                 # breaks the curves there (prayoga_core.figures)
            views.append((f"{seed}_5_phonon_dispersion", {
                "type": "bands", "title": f"Phonon dispersion - {recipe.get('name') or seed}", "x": xs,
                "ticks": [[t["x"], t["label"]] for t in disp.get("ticks") or []], "y_label": "Frequency (cm⁻¹)",
                "window": [lo - 0.05 * (hi - lo), hi * 1.05],
                "sets": [{"name": None, "energies": rows, "color": "#2e213e"}]}))
        dos = r.get("dos") or {}
        if dos.get("frequencies_cm1"):
            views.append((f"{seed}_6_phonon_dos", {
                "type": "curve", "title": "Phonon density of states",
                "x": {"label": "Frequency (cm⁻¹)", "values": dos["frequencies_cm1"]},
                "series": [{"name": "Total", "values": dos["total"]}], "y_label": "DOS (states/cm⁻¹/cell)"}))
    return views


def save_figures(ctx, files: dict, recipe: dict, summary: dict, seed: str) -> Optional[str]:
    """Draw the run's figures (figure_views) and save them as <seed>_dft_figures.zip; None without any. Never a reason
    to fail the run."""
    from prayoga_core.figures import footer
    from .. import figures as FIG
    try:
        foot = footer(calculation="Quantum ESPRESSO run", recipe=recipe.get("name"), project=FIG.project_name(ctx),
                      run=ctx.job_id, extra=[f"QE {summary['qe_version']}"] if summary.get("qe_version") else [])
        views = figure_views(files, recipe, summary, seed)
        paths, _ = FIG.render_views(ctx, [v for _, v in views], os.path.join(ctx.workdir, "figures"),
                                    [st for st, _ in views], foot)
        return FIG.save_zip(ctx, paths, f"{seed}_dft_figures.zip", folder=seed)
    except Exception as exc:  # noqa: BLE001
        ctx.log(f"(the run's figures were not drawn: {exc})")
        return None


FIGURE_FILES = ("qe_bands.xml", "qe_dos.json", "qe_spin_texture.json", "qe_potential.json", "qe_phonons.json")   # what figure_views reads


def make_figures(ctx, job) -> Optional[str]:
    """The figures of a run from before the figures, drawn from its stored files (save_figures)."""
    r, params = job.result or {}, job.params or {}
    stored = r.get("qe_files") or {}
    files = {name: ctx.input_path(stored[name]) for name in FIGURE_FILES if stored.get(name)}
    recipe = params.get("recipe") if isinstance(params.get("recipe"), dict) else {}
    seed = r.get("seed") or params.get("seed") or "dft"
    return save_figures(ctx, files, recipe, dict(r.get("qe") or {}), seed)


def figures_possible(job) -> bool:
    stored = (job.result or {}).get("qe_files") or {}
    return any(stored.get(name) for name in FIGURE_FILES)


def _register_figure_maker():
    from .. import figures as FIG
    FIG.register_maker((QE_KIND, LEGACY_QE_KIND, EXAMPLE_KIND), make_figures, figures_possible)


_register_figure_maker()


def save_and_read(ctx, params: dict, recipe: dict, seed: str, files: dict, summary: dict, *, provenance: dict,
                  provenance_path: str, bundle_path: str, write_bundle=None, pdos_files: int = 0) -> dict:
    """The result of a run (a QE run, or an illustrative project's finished run): its files saved in the project
    (SKFitter's QE files, the density of states, the provenance record - with the saved files' ids - and the run zip,
    written by ``write_bundle(provenance file)`` or already at ``bundle_path``), then the DFT data read as SKFitter's
    ``skfitter.dft`` job reads it. ``files``: {file name: local path}."""
    from . import skfitter as K
    import prayoga_dft.qe_run as R
    qe_files, roles = {}, {}
    for role, name in ROLE_FILES.items():
        path = files.get(name)
        if path:
            fid = ctx.save_file(f"{seed}_{name}", path, "application/xml" if name.endswith(".xml") else "text/plain")
            qe_files[name], roles[role] = fid, fid
    dos_path = files.get(R.DOS_FILE)
    if dos_path:
        qe_files["qe_dos.json"] = ctx.save_file(f"{seed}_qe_dos.json", dos_path, "application/json")
    states = files.get(R.DEFECT_FILE)
    if states:                                     # a defect supercell's levels and moments (D-2)
        qe_files[R.DEFECT_FILE] = ctx.save_file(f"{seed}_{R.DEFECT_FILE}", states, "application/json")
    pot = files.get(R.POTENTIAL_FILE)
    if pot:                                        # a slab's potential profile and work function (D-4)
        qe_files[R.POTENTIAL_FILE] = ctx.save_file(f"{seed}_{R.POTENTIAL_FILE}", pot, "application/json")
    spin = files.get(R.SPIN_FILE)
    if spin:                                       # the spin texture (bands.x lsigma) and bands.x's sigma files
        try:
            with open(spin, encoding="utf-8") as fh:
                tex = json.load(fh)
            tex["job_id"] = getattr(ctx, "job_id", None)
            with open(spin, "w", encoding="utf-8") as fh:
                json.dump(tex, fh, separators=(",", ":"))
        except (OSError, ValueError):
            pass
        qe_files[R.SPIN_FILE] = ctx.save_file(f"{seed}_{R.SPIN_FILE}", spin, "application/json")
        for name in R.SPIN_RAW:
            if files.get(name):
                qe_files[name] = ctx.save_file(f"{seed}_{name}", files[name], "text/plain")
    import prayoga_dft.qe_phonopy_run as FR
    for name in (R.PH_FILE, R.PH_DYN_ZIP, FR.PHONOPY_FILE, FR.FORCES_ZIP):   # phonons: the result, ph.x's matrices
        if files.get(name):                        # and force constants; phonopy's file and the supercells' forces
            qe_files[name] = ctx.save_file(f"{seed}_{name}", files[name],
                                           "application/json" if name.endswith(".json") else
                                           "application/x-yaml" if name.endswith(".yaml") else "application/zip")
    for ext in R.PH_RAW:                           # matdyn.x's <seed>.freq / .freq.gp / .phdos (plotted elsewhere)
        if files.get("matdyn" + ext):
            qe_files["matdyn" + ext] = ctx.save_file(f"{seed}{ext}", files["matdyn" + ext], "text/plain")
    relaxed = files.get(R.RELAXED_FILE)
    if relaxed:                                    # the recipe with the relaxed structure (and without relax)
        qe_files[R.RELAXED_FILE] = ctx.save_file(f"{seed}_{R.RELAXED_FILE}", relaxed, "application/x-yaml")
    dens = files.get(R.DENSITY_FILE)
    if dens:                                       # for a later nscf (Wannier90) without a new SCF
        qe_files["qe_density.zip"] = ctx.save_file(f"{seed}{DENSITY_SUFFIX}", dens, "application/zip")
    provenance = dict(provenance, files=dict(qe_files))
    with open(provenance_path, "w", encoding="utf-8") as fh:
        json.dump(provenance, fh, indent=1)
    qe_files["provenance.json"] = ctx.save_file(f"{seed}_provenance.json", provenance_path, "application/json")

    ctx.progress(0.93, "reading the DFT data (eigenvalues and orbital projections)", force=True)
    dft_in = K.normalize_dft({"code": "espresso", "files": roles}, need_cache=False)
    project_dir = K.materialize(ctx, dft_in)
    dft = K._load_dft(project_dir, "espresso", ctx.log)
    ctx.check()
    out = K._dft_summary(dft)
    out["seed"] = seed
    out["code"] = "qe"
    cache_path = os.path.join(project_dir, K.CACHE_NAME)
    out["dft"] = dict(dft_in, cache_file=ctx.save_file(f"{seed}_{K.CACHE_NAME}", cache_path, "application/octet-stream"))
    if write_bundle is not None:                   # the run's zip: every file it made, SKFitter's read of it too
        write_bundle(provenance_path)
        if os.path.isfile(cache_path):
            with zipfile.ZipFile(bundle_path, "a", zipfile.ZIP_DEFLATED) as z:
                z.write(cache_path, f"{seed}_{K.CACHE_NAME}")
    if os.path.isfile(bundle_path):
        qe_files["qe_run.zip"] = ctx.save_file(f"{seed}_qe_run.zip", bundle_path, "application/zip")
    out["qe"] = {k: summary.get(k) for k in SUMMARY_KEYS}
    for key in ("hubbard_v", "hubbard_moments"):         # DFT+U(+V): the V pairs written and pw.x's table; the
        if summary.get(key):                             # moments on the Hubbard projectors
            out["qe"][key] = summary[key]
    out["qe"]["recipe"] = recipe.get("name")
    out["qe"]["template"] = params.get("template")
    out["qe"]["pdos_files"] = pdos_files
    out["qe"]["queue"] = queue_record(params, route_qe(params))
    if summary.get("density_prefix"):
        out["qe"]["density_prefix"] = summary["density_prefix"]
    if relaxed:                                    # the run's structure for its views; "continue from it"
        with open(relaxed, encoding="utf-8") as fh:
            out["relaxed_recipe"] = _Q().load_recipe(fh.read())
    out["qe_files"] = qe_files
    if params.get("phonon_part"):                  # the last part of a phonon run in parts
        out["phonon_part"] = dict(params["phonon_part"])
    out["figures_file"] = save_figures(ctx, files, recipe, summary, seed)
    out["warnings"] = list(out.get("warnings", [])) + [f"Quantum ESPRESSO: {w}" for w in summary.get("warnings") or []]
    sf = params.get("scf_from") or {}
    if sf.get("converged") is False and params.get("scf") == "continue":   # this run finished that SCF
        if isinstance(out.get("qe"), dict) and isinstance(out["qe"].get("scf_from"), dict):
            out["qe"]["scf_from"].update({k: sf[k] for k in ("converged", "accuracy_Ry", "iterations") if k in sf})
    elif sf.get("converged") is False:                 # bands from an SCF that stopped unconverged: said with the run
        out["warnings"].append(f"Started from run {sf.get('seed') or sf.get('job_id')}'s SCF; "
                               + scf_note({**sf, "converged": False}))
        if isinstance(out.get("qe"), dict) and isinstance(out["qe"].get("scf_from"), dict):
            out["qe"]["scf_from"].update({k: sf[k] for k in ("converged", "accuracy_Ry", "conv_thr_Ry", "iterations",
                                                             "accepted_Ry") if k in sf})
    ctx.progress(1.0, "done", force=True)
    return out


def _provenance(ctx, params: dict, recipe: dict, lib, summary: dict, files: dict) -> dict:
    import prayoga_dft.qe_results as QR
    from ..models import Job, User
    user, job = {}, {"id": ctx.job_id, "kind": QE_KIND, "project_id": ctx.project_id}
    with ctx.factory() as s:
        u = s.get(User, ctx.owner_id)
        if u is not None:
            user = {"id": u.id, "name": u.name}            # names only: a provenance record leaves the server
        j = s.get(Job, ctx.job_id)
        if j is not None:
            job.update({"created": _iso(j.created_at), "started": _iso(j.started_at)})
    job.update({"seed": params.get("seed"), "template": params.get("template"),
                "own_pseudopotentials": sorted(params.get("pseudo_files") or {})})
    return QR.provenance(recipe, lib, summary, files=files, user=user, job=job)


def _iso(t) -> Optional[str]:
    return t.replace(microsecond=0).isoformat() + "Z" if t is not None else None


# == a run's files in an SKFitter project =========================================================================
def run_item(project, job) -> Optional[dict]:
    """A finished DFT run as SKFitter's "Import from a DFT project" lists it; None if it has no DFT data."""
    r = job.result or {}
    roles = (r.get("dft") or {}).get("files") or {}
    if job.status != "succeeded" or not roles.get("qe_xml"):
        return None
    qe, meta = r.get("qe") or {}, r.get("meta") or {}
    return {"project_id": project.id, "project_name": project.name, "job_id": job.id, "code": r.get("code", "qe"),
            "seed": r.get("seed"), "recipe": qe.get("recipe"), "template": qe.get("template"),
            "formula": meta.get("formula"), "spacegroup": meta.get("spacegroup"), "gap_eV": qe.get("gap_eV"),
            "fermi_energy_eV": qe.get("fermi_energy_eV"), "kpoints": meta.get("nk"), "bands": meta.get("nbands"),
            "soc": meta.get("soc"), "magnetic": meta.get("magnetic"), "has_projection": meta.get("has_projection"),
            "roles": sorted(roles), "created_at": job.created_at.isoformat() if job.created_at else None}


def copy_run_files(db, user, job, project) -> dict:
    """Copy the SKFitter files of a DFT run (the roles of uploaded Quantum ESPRESSO files) into ``project``:
    {"code": "espresso", "files": {role: new file id}, "seed": ...}. The copies (file kind "copy") belong to the
    SKFitter project, so deleting the DFT project later leaves them alone; they count against storage like uploads
    and are kept as long as results."""
    from ..models import StoredFile, new_id
    from ..quotas import check_upload
    from ..storage import get_storage, object_key
    roles = ((job.result or {}).get("dft") or {}).get("files") or {}
    if job.status != "succeeded" or not roles.get("qe_xml"):
        raise ValueError("This DFT run has no band-structure data to import.")
    storage = get_storage()
    sources = {}
    for role, fid in roles.items():
        f = db.get(StoredFile, fid)
        if f is None or not A.can(db, user, f, "view") or f.status != "ready":
            raise ValueError(f"A file of this DFT run is missing ({role}); run it again.")
        sources[role] = f
    out = {}
    for role, f in sources.items():
        check_upload(db, user, max(1, int(f.size or 0)))    # counts the copies made so far (flushed below)
        data = storage.get_bytes(f.key)
        fid = new_id()
        key = object_key(user.id, project.id, fid, f.name)
        storage.put_bytes(key, data, f.content_type)
        db.add(StoredFile(id=fid, owner_id=user.id, project_id=project.id, kind="copy", name=f.name, key=key,
                          size=len(data), content_type=f.content_type, status="ready"))
        db.flush()
        out[role] = fid
    return {"code": "espresso", "files": out, "seed": (job.result or {}).get("seed") or "qe"}


# == an illustrative project's finished run =========================================================================
def prepare_example(db, user, project, params: dict) -> dict:
    """The example a dft.example job copies: only the user's own project of that DFT illustrative project."""
    from .. import examples as EX
    ex_id = str(params.get("example") or "")
    ex = EX.get_example(ex_id)
    if ex is None or ex.get("product") not in ("dft", "wannier") or not EX.can_access(db, user, ex_id):
        raise ValueError("No such DFT illustrative project.")
    if project is None or (EX.project_example(project) != ex_id and EX.wannier_try_of(project) != ex_id):
        raise ValueError("This job belongs to the project of the illustrative project.")
    run = params.get("run")
    out = {"example": ex_id, "seed": EX.dft_seed(ex, run), "recipe": EX.dft_recipe(ex, run)}
    if run is not None:
        out["run"] = int(run)
    return out


def check_example(params: dict, limits: dict) -> dict:
    require(limits, "dft.enabled")
    if set(params) - {"example", "seed", "recipe", "run"} or not params.get("example"):
        raise ValueError("an illustrative project's run takes {example[, run]}")
    if params.get("run") is not None and (not isinstance(params["run"], int) or params["run"] < 0):
        raise ValueError("run is the number of one of the illustrative project's runs")
    return params


def run_example(ctx, params: dict, limits: dict) -> dict:
    """Copy a DFT illustrative project's finished run into the project and read it as after a real run."""
    import shutil
    from .. import examples as EX
    ex = EX.get_example(params["example"])
    if ex is None:
        raise ValueError("This illustrative project is no longer on the server.")
    ctx.progress(0.1, "copying the run's files", force=True)
    work = os.path.join(ctx.workdir, "run")
    os.makedirs(work, exist_ok=True)
    files = {}
    run_no = params.get("run")
    for name, src in EX.dft_files(ex, run_no).items():
        with EX.unpacked(src) as (path, _):
            dst = os.path.join(work, name)
            shutil.copyfile(path, dst)
            files[name] = dst
    run = EX.dft_run(ex, run_no)
    summary = dict(run.get("qe") or {})
    prov = {}
    if "provenance.json" in files:
        with open(files.pop("provenance.json"), encoding="utf-8") as fh:
            prov = json.load(fh)
    prov["illustrative_project"] = {"id": ex["id"], "name": ex["name"],
                                    "note": "a copy of the run made for this illustrative project"}
    return save_and_read(ctx, params, params["recipe"], params["seed"], files, summary, provenance=prov,
                         provenance_path=os.path.join(ctx.workdir, f"{params['seed']}_provenance.json"),
                         bundle_path=files.get("qe_run.zip", os.path.join(work, "-")),
                         pdos_files=int(summary.get("pdos_files") or 0))


register_job(JobKind(EXAMPLE_KIND, "dft", "DFT: illustrative project (a finished run)", check_example, run_example,
                     needs_project=True, prepare=prepare_example))
register_job(JobKind(QE_KIND, "dft", "DFT: Quantum ESPRESSO band structure", check_qe, run_qe,
                     needs_project=True, queue=QE_QUEUE, admit=admit_qe, prepare=prepare_qe,
                     route=route_qe, after=after_qe))
register_job(JobKind(LEGACY_QE_KIND, "skfitter", "Slater-Koster: generate Quantum ESPRESSO data (now the DFT module)",
                     check_legacy, run_qe, needs_project=True, queue=QE_QUEUE, admit=admit_qe))
