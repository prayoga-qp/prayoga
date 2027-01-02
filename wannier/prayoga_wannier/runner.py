# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Running a Wannierisation: route A (a Quantum ESPRESSO recipe: scf, bands and projections as the DFT module runs
them, then the nscf on the full mesh, wannier90.x -pp, pw2wannier90.x, wannier90.x) and route B (the user's .win,
.amn, .mmn, .eig: wannier90.x only), with progress, cancel, a time limit and clear messages - as prayoga_dft.qe_run
does for the DFT module.

    result = run(recipe, "/scratch/job77", library=PseudoLibrary(["/srv/pseudo"]), nprocs=4,
                 progress=lambda frac, msg: ..., log=print, cancelled=lambda: False, timeout_s=3600)
    result.files      # {"si_hr.dat": path, "si_wsvec.dat": ..., "si.wout": ..., "si_centres.xyz": ..., model, report}
    result.summary    # spreads, centres, convergence, band errors, warnings, versions, time per step
    model = result.model()

    result = run_files(win, {"amn": ..., "mmn": ..., "eig": ...}, "/scratch/job78")       # route B
    result = restart(previous_workdir, more_iterations={"localise": 1000})                  # from the .chk

Layout of the work folder: dft/ (the QE recipe's run, scratch kept for the nscf), the Wannier files in the top
folder (<seed>.win, .nnkp, .amn, .mmn, .eig, .chk, .wout, _hr.dat, _wsvec.dat, _tb.dat, _centres.xyz, _band.dat),
<seed>_model.json (the common model), wannier_summary.json. The large interface files and pw.x's scratch are removed
at the end unless keep_interface / keep_scratch.
"""
from __future__ import annotations

import functools
import json
import math
import re
import os
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Callable, Mapping, Optional

import numpy as np

from prayoga_tb.model import TBModel
from prayoga_tb.wannier90 import from_wannier, parse_hr, parse_wout

from . import files as F
from .bands import BANDS_FILE, band_plot, dft_path_bands, load_band_plot, write_band_plot
from . import qe as QI
from .quality import quality_report
from .recipe import RecipeError, check_recipe, errors, normalize, postw90_estimate, resolve_num_wann
from .win import parse_win_keywords, write_win

HARTREE_EV = 27.211386245988
BOHR_ANGSTROM = 0.529177210903
STEP_NAMES = {"dft": "DFT run (scf, bands, projections)", "nscf": "uniform k-mesh (pw.x nscf)",
              "pp": "Wannier90 set-up (wannier90.x -pp)", "pw2wan": "overlaps and projections (pw2wannier90.x)",
              "w90": "Wannierisation (wannier90.x)", "model": "model and quality report",
              "projwfc": "projectability (projwfc.x)", "pd": "projectability disentanglement"}
SUMMARY_FORMAT = "prayoga-wannier-summary"                 # wannier_summary.json (issue 38: written in the new spelling)
INTERFACE_SUFFIXES = (".amn", ".mmn", ".eig", ".spn", ".nnkp")


class Cancelled(Exception):
    """The run was cancelled."""


class WannierRunError(RuntimeError):
    """A step failed: .step, .reason (one line), .hint (what to change), .tail (last output lines)."""

    def __init__(self, step: str, reason: str, hint: str = "", tail: str = ""):
        self.step, self.reason, self.hint, self.tail = step, reason, hint, tail
        super().__init__(f"{STEP_NAMES.get(step, step)}: {reason}" + (f" - {hint}" if hint else ""))

    def to_dict(self) -> dict:
        return {"step": self.step, "reason": self.reason, "hint": self.hint, "tail": self.tail}


@dataclass
class WannierResult:
    workdir: str
    files: dict
    summary: dict
    issues: list = field(default_factory=list)

    def model(self) -> TBModel:
        return TBModel.load(self.files["model"])


def _tail(path: str, n: int = 25) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return "".join(fh.readlines()[-n:])
    except OSError:
        return ""


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


@functools.lru_cache(maxsize=16)
def _links_mpi(path: str) -> bool:
    """Whether a program is linked against an MPI library (ldd lists libmpi): a serial build started under mpirun
    would run N independent copies that overwrite each other's files."""
    try:
        out = subprocess.run(["ldd", path], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return bool(re.search(r"libmpi", out))


def wannier90_parallel(cmd: list) -> bool:
    """Run wannier90.x under the MPI launcher? WANNIER90_MPI=1 / 0 forces it; by default (auto) when the binary is an
    MPI build. Wannier90 3.x parallelises the disentanglement and the localisation over k-points - on a QE worker
    with many cores the serial run was most of a route-A job's time (iron, 10^3: 13-17 min per spin channel)."""
    mode = os.environ.get("WANNIER90_MPI", "auto").strip().lower()
    if mode in ("1", "true", "yes", "on"):
        return True
    if mode in ("0", "false", "no", "off"):
        return False
    path = shutil.which(cmd[-1]) if cmd else None
    return bool(path) and _links_mpi(os.path.realpath(path))


class _Runner:
    """Runs one program after another in the work folder: progress, cancel, time limit, stop (process group)."""

    @property
    def w90_mpi(self) -> bool:
        """wannier90.x (not its -pp step) under the launcher: an MPI build and more than one process."""
        if not hasattr(self, "_w90_mpi"):
            self._w90_mpi = bool(self.launcher) and wannier90_parallel(self.programs.get("wannier90.x") or [])
            self.log(f"[w90] wannier90.x {'with ' + ' '.join(self.launcher) if self._w90_mpi else 'on one process'}")
        return self._w90_mpi

    def __init__(self, workdir, *, launcher, programs, env, progress, log, cancelled, deadline, poll_s):
        self.workdir, self.launcher, self.programs = workdir, launcher, programs
        self.env, self.progress, self.log, self.cancelled = env, progress, log, cancelled
        self.deadline, self.poll_s = deadline, poll_s
        self.times: dict = {}
        self.notes: list = []             # for the run's warnings (e.g. wannier90.x run again on one process)

    def run(self, step: str, prog: str, args: list, out_name: str, *, frac0: float, frac1: float,
            mpi: bool = True, watch=None, exit_file: Optional[str] = None, label: str = "") -> float:
        try:
            return self._run_once(step, prog, args, out_name, frac0=frac0, frac1=frac1, mpi=mpi, watch=watch,
                                  exit_file=exit_file, label=label)
        except WannierRunError as exc:
            # wannier90.x under MPI that crashed (not one that reported an error in its .wout, which the serial run
            # would report too): once more on one process, so that a bad parallel build costs time, not the run
            if not (step == "w90" and mpi and self.launcher and "stopped with exit code" in str(exc)):
                raise
            note = (f"{label or prog}: wannier90.x stopped under {' '.join(self.launcher)} ({exc.reason}); ran it "
                    "again on one process")
            self.log(f"[{step}] {note}")
            self.notes.append(note)
            for fn in (f"{label}.werr", f"{label}.wout"):
                p = os.path.join(self.workdir, fn)
                if label and os.path.exists(p):
                    os.replace(p, p + ".mpi_failed")
            if watch is not None and hasattr(watch, "pos"):    # read the new .wout from its start
                watch.pos, watch.buf = 0, ""
            return self._run_once(step, prog, args, out_name, frac0=frac0, frac1=frac1, mpi=False, watch=watch,
                                  exit_file=exit_file, label=label)

    def _run_once(self, step: str, prog: str, args: list, out_name: str, *, frac0: float, frac1: float,
                  mpi: bool = True, watch=None, exit_file: Optional[str] = None, label: str = "") -> float:
        from prayoga_dft.qe_run import _start, _stop          # the DFT module's process handling
        cmd = (self.launcher if mpi else []) + self.programs[prog] + list(args)
        self.log(f"[{step}] {' '.join(cmd)}")
        out_path = os.path.join(self.workdir, out_name)
        self.progress(frac0, f"{label or STEP_NAMES.get(step, step)}: starting")
        t0 = time.monotonic()
        with open(out_path, "w", encoding="utf-8") as out, open(out_path + ".err", "w", encoding="utf-8") as err:
            try:
                proc = _start(cmd, self.workdir, out, err, self.env)
            except FileNotFoundError as exc:
                raise WannierRunError(step, f"{cmd[0]} not found", f"install {prog} and put it on PATH (Quantum "
                                      "ESPRESSO and Wannier90 from conda-forge: conda install -c conda-forge qe)") from exc
            reason, sent, last = None, None, None
            while proc.poll() is None:
                time.sleep(self.poll_s)
                if watch is not None:
                    f, msg = watch.update()
                    if msg != last:
                        self.progress(frac0 + (frac1 - frac0) * f, f"{label}: {msg}" if label else msg)
                        last = msg
                if reason is None:
                    if self.cancelled():
                        reason = "cancelled"
                    elif self.deadline and time.monotonic() > self.deadline:
                        reason = "time"
                    if reason:
                        self.log(f"[{step}] stopping ({reason})")
                        if exit_file:                      # pw.x stops cleanly when <prefix>.EXIT appears
                            open(os.path.join(self.workdir, exit_file), "w").close()
                            sent = time.monotonic()
                        else:
                            _stop(proc, 5.0)
                elif sent and time.monotonic() - sent > 30:
                    _stop(proc, 5.0)
        secs = time.monotonic() - t0
        self.times[f"{step}{'_' + label if label else ''}"] = round(secs, 2)
        if reason == "cancelled":
            raise Cancelled()
        if reason == "time":
            raise WannierRunError(step, "the time limit was reached", "use a coarser mesh or fewer bands, or a "
                                  "plan with a longer time per job", _tail(out_path))
        werr = os.path.join(self.workdir, label + ".werr") if prog == "wannier90.x" and label else None
        failed = proc.returncode != 0 or (werr is not None and os.path.exists(werr)
                                          and "Exiting" in _read(werr) and "-pp" not in args)
        if failed:                                         # wannier90.x exits with 0 even after an error: .werr
            msg = F.wout_error(os.path.join(self.workdir, label + ".wout")) if werr else None
            tail = _tail(out_path + ".err") + _tail(out_path)
            if werr:                                       # wannier90.x writes its message to .werr / .wout
                for fn, n in ((os.path.join(self.workdir, label + ".wout"), 20), (werr, 25)):   # .werr first
                    part = _tail(fn, n)
                    if part.strip():
                        tail = f"--- {os.path.basename(fn)} ---\n{part}" + tail
            raise WannierRunError(step, msg or f"{prog} stopped with exit code {proc.returncode}",
                                  "see the output below", tail)
        self.progress(frac1, f"{label or STEP_NAMES.get(step, step)}: done in {secs:.0f} s")
        return secs


def _setup(workdir, nprocs, launcher, programs, env, progress, log, cancelled, timeout_s, poll_s):
    from prayoga_dft.qe_run import MPI_ENV, default_launcher
    shown = [0.0]
    user = progress or (lambda f, m: None)

    def prog(frac, msg):
        shown[0] = max(shown[0], min(1.0, frac))
        user(shown[0], msg)
    launch = default_launcher(nprocs) if launcher is None else list(launcher)
    progs = {"pw.x": ["pw.x"], "projwfc.x": ["projwfc.x"], "pw2wannier90.x": ["pw2wannier90.x"],
             "wannier90.x": ["wannier90.x"]}
    progs.update(programs or {})
    run_env = dict(os.environ if env is None else env)
    run_env.setdefault("OMP_NUM_THREADS", "1")
    if launch:
        for k, v in MPI_ENV.items():
            run_env.setdefault(k, v)
    deadline = time.monotonic() + timeout_s if timeout_s else None
    return _Runner(workdir, launcher=launch, programs=progs, env=run_env, progress=prog, log=log or (lambda s: None),
                   cancelled=cancelled or (lambda: False), deadline=deadline, poll_s=poll_s), prog, deadline


class _NscfWatch:
    """pw.x's nscf on the full mesh: "uniform k-mesh: k-point n of N" from its output (the DFT module's reader)."""

    def __init__(self, path):
        import prayoga_dft.qe_run as QR
        self.w = QR._Watch(path, "bands", 1e-9)

    def update(self) -> tuple:
        f, msg = self.w.update()
        return f, msg.replace("bands:", f"{STEP_NAMES['nscf']}:", 1)


def nscf_pools(qrec, mesh, nbnd: int, nprocs: int, library=None) -> int:
    """pw.x's k-point pools (-nk, 1.0.1) for the nscf on the full mesh: prayoga_dft.qe.kpoint_pools with the nscf's own
    size (the mesh's points, nbnd bands) within this container's memory limit; 1 when not known."""
    import copy
    import math
    import prayoga_dft.qe as Q
    import prayoga_dft.qe_run as QR
    if nprocs < 2 or qrec is None:
        return 1
    qn = copy.deepcopy(qrec)
    qn.setdefault("scf", {})
    qn["scf"]["kmesh"], qn["scf"]["nbnd"] = [int(x) for x in mesh], int(nbnd)
    try:
        est = Q.estimate_size(qn, library)
    except Exception:  # noqa: BLE001  (no estimate: the k-points alone)
        est = None
    return Q.kpoint_pools(math.prod(int(x) for x in mesh), nprocs, est, QR.container_memory_limit_mb())


def _run_nscf(R, dft_dir, pools: int = 1) -> list:
    """The nscf, with its k-point progress. When the Davidson diagonalisation fails ("too many bands are not
    converged", common with many empty bands on a mesh without symmetry), it runs once more with diagonalization =
    'cg', as the DFT module does for its band step; returns the notes for the run's warnings."""
    import prayoga_dft.qe_run as QR
    out = os.path.join(dft_dir, "wannier_nscf.out")
    inp = os.path.join(dft_dir, "wannier_nscf.in")
    nk = ["-nk", str(int(pools))] if pools > 1 and R.launcher else []
    if nk:
        R.log(f"[nscf] {pools} k-point pools (pw.x -nk {pools})")
    try:
        R.run("nscf", "pw.x", nk + ["-in", "wannier_nscf.in"], "wannier_nscf.out", frac0=0.35, frac1=0.6,
              exit_file="pwscf.EXIT", watch=_NscfWatch(out))
        return []
    except WannierRunError as exc:
        if "time limit" in str(exc):
            raise
        text = _read(out) + "\n" + _read(out + ".err") + "\n" + _read(os.path.join(dft_dir, "CRASH"))
        if not (re.search(QR.DIAG_FAILED, text, re.I) and QR._use_cg(inp)):
            raise
    why = QR.qe_error_message(text) or "not converged"
    note = (f"{STEP_NAMES['nscf']}: the Davidson diagonalisation failed ({why}); ran it again with "
            "diagonalization = 'cg' (slower, more robust)")
    R.log(f"[nscf] {note}")
    for p in (os.path.join(dft_dir, "CRASH"), os.path.join(dft_dir, "pwscf.EXIT")):
        if os.path.exists(p):
            os.remove(p)
    R.run("nscf", "pw.x", nk + ["-in", "wannier_nscf.in"], "wannier_nscf.out", frac0=0.35, frac1=0.6,
          exit_file="pwscf.EXIT", watch=_NscfWatch(out))
    return [note]


# == structure and bands of a QE run ===============================================================================
def qe_structure(qe_recipe) -> dict:
    """{lattice Å, species (elements), labels (QE species labels), frac, cart} of a QE recipe."""
    import prayoga_dft.qe as Q
    norm, _ = Q.normalize(qe_recipe)
    cell = Q.cell_vectors(norm["structure"]["lattice"])
    cart = Q.cartesian_positions(norm)
    labels = [a["species"] for a in norm["structure"]["atoms"]]
    species = [Q.element_of(lab) or lab for lab in labels]
    frac = np.asarray(cart) @ np.linalg.inv(cell)
    return {"lattice": np.asarray(cell), "species": species, "labels": labels, "frac": frac, "cart": np.asarray(cart)}


def _w90_label(label, i: int) -> str:
    """A path label Wannier90 reads (list-directed input: no quotes, slashes or spaces): Γ -> G, K' -> Kp."""
    t = (label or "").replace("Γ", "G").replace("'", "p")
    t = re.sub(r"[^A-Za-z0-9_]", "", t.replace("\\Gamma", "G").replace("GAMMA", "G"))[:8]
    return t or f"K{i}"


def qe_path(qe_recipe) -> Optional[list]:
    """The recipe's band path as Wannier90 kpoint_path segments (crystal_b paths only; else None)."""
    import prayoga_dft.qe as Q
    norm, _ = Q.normalize(qe_recipe)
    path = norm["bands"]["path"]
    if path["units"] != "crystal_b":
        return None
    pts = path["points"]
    segs = []
    for i in range(len(pts) - 1):
        if pts[i]["n"] <= 1:                               # a jump in the path
            continue
        a, b = _w90_label(pts[i]["label"], i), _w90_label(pts[i + 1]["label"], i + 1)
        segs.append((a, list(pts[i]["k"]), b, list(pts[i + 1]["k"])))
    return segs or None


def qe_path_points(qe_recipe) -> Optional[list]:
    """The recipe's band path as the model keeps it (source.kpath_points, as SKFitter models do): [[label, k_frac],
    ..., None (a jump), ...] in the DFT cell (crystal_b paths only; else None). Properties draws "auto" bands on it."""
    import prayoga_dft.qe as Q
    norm, _ = Q.normalize(qe_recipe)
    path = norm["bands"]["path"]
    if path["units"] != "crystal_b":
        return None
    pts = path["points"]
    out = []
    for i, p in enumerate(pts):
        lab = str(p["label"] or f"K{i}")
        out.append(["Γ" if lab.upper() in ("G", "GAMMA", "\\GAMMA") else lab, [float(x) for x in p["k"]]])
        if p["n"] <= 1 and i < len(pts) - 1:
            out.append(None)
    return out if len(out) > 1 else None


def win_path_points(win_text: str) -> Optional[list]:
    """The kpoint_path block of a .win as [[label, k_frac], ..., None, ...] (G read as Γ); None without one."""
    from prayoga_tb.wannier90 import _block
    rows = [r.split() for r in (_block(win_text, "kpoint_path") or []) if r]
    out, last = [], None
    for r in rows:
        if len(r) < 8:
            continue
        a, ka, b, kb = r[0], [float(x) for x in r[1:4]], r[4], [float(x) for x in r[5:8]]
        if last is None or last[0] != a or not np.allclose(last[1], ka, atol=1e-6):
            if out:
                out.append(None)
            out.append([a, ka])
        out.append([b, kb])
        last = (b, kb)
    for p in out:
        if p is not None and p[0].upper() in ("G", "GAMMA"):
            p[0] = "Γ"
    return out if len(out) > 1 else None


def projections_of(workdir: str, seed: str) -> Optional[list]:
    """What each Wannier function of a seed was projected on: the .nnkp's list (wannier90.x -pp), else the .win's
    projections block expanded as Wannier90 does (prayoga_tb.w90_projections); None when neither says."""
    from prayoga_tb import w90_projections as WP
    for suffix, read in ((".nnkp", WP.from_nnkp), (".win", WP.from_win)):
        text = _read(os.path.join(workdir, seed + suffix))
        if text:
            try:
                out = read(text)
            except Exception:  # noqa: BLE001 - names are extra
                out = None
            if out:
                return out
    return None


def read_path_bands(xml_path: str, lattice) -> dict:
    """The DFT bands along the path from pw.x's XML: {"k_frac", "energies" (or "up" / "down"), eV absolute}."""
    root = ET.parse(xml_path).getroot()
    alat = float(root.find("output/atomic_structure").get("alat")) * BOHR_ANGSTROM
    bs = root.find("output/band_structure")
    lsda = (bs.findtext("lsda") or "false").strip().lower() == "true"
    ks = bs.findall("ks_energies")
    kc = np.array([[float(x) for x in k.find("k_point").text.split()] for k in ks]) * 2 * math.pi / alat
    B = 2 * math.pi * np.linalg.inv(np.asarray(lattice, float)).T
    kf = kc @ np.linalg.inv(B)
    eig = np.array([[float(x) * HARTREE_EV for x in k.find("eigenvalues").text.split()] for k in ks])
    if lsda:
        nb = eig.shape[1] // 2
        return {"k_frac": kf, "up": eig[:, :nb], "down": eig[:, nb:], "lsda": True}
    return {"k_frac": kf, "energies": eig, "lsda": False}


def _channel(bands: Mapping, seed: str, base: str) -> Optional[dict]:
    if bands is None:
        return None
    if bands.get("lsda"):
        key = "up" if seed == f"{base}_up" else "down"
        return {"k_frac": bands["k_frac"], "energies": bands[key]}
    return {"k_frac": bands["k_frac"], "energies": bands["energies"]}


# == route A ======================================================================================================
def run(recipe, workdir: str, *, library=None, qe_recipe=None, nprocs: int = 1, launcher: Optional[list] = None,
        programs: Optional[dict] = None, timeout_s: Optional[float] = None, progress: Optional[Callable] = None,
        log: Optional[Callable] = None, cancelled: Optional[Callable] = None, limits: Optional[dict] = None,
        env: Optional[dict] = None, keep_interface: bool = False, keep_scratch: bool = False,
        hop_cutoff: float = 0.0, max_range: Optional[float] = None, poll_s: float = 0.5,
        dft_run: Optional[Mapping] = None) -> WannierResult:
    """Route A: the recipe's source.qe_recipe (or qe_recipe=...) is run as the DFT module runs it, then Wannierised.
    dft_run: a finished run of that recipe instead - {"density_zip": its qe_density.zip, "qe_bands_xml": its bands
    XML, "qe_scf_out": its SCF output, "efermi": eV (optional)}: no new SCF, only the nscf onwards.
    Raises RecipeError, Cancelled or WannierRunError (or the QE runner's QERunError for the DFT steps)."""
    import prayoga_dft.qe as Q
    import prayoga_dft.qe_run as QR
    norm, issues = normalize(recipe)
    qrec = qe_recipe if qe_recipe is not None else norm["source"].get("qe_recipe")
    if qrec is None:
        raise RecipeError([*errors(issues)] or [F.Issue("error", "source", "source",
                                                        "route A needs source.qe_recipe (a Quantum ESPRESSO recipe)")])
    if isinstance(qrec, str):                              # a ready-made recipe by its id
        qrec = Q.load_template(qrec)
    st = qe_structure(qrec)
    qnorm, _ = Q.normalize(qrec)
    if (norm["spin"] == "collinear") != (qnorm["spin"] == "collinear"):
        raise RecipeError([F.Issue("error", "spin.mismatch", "spin", f"the Wannier recipe says spin {norm['spin']}, "
                                   f"the QE recipe {qnorm['spin']}: collinear needs a collinear (nspin = 2) run")])
    if (norm["spin"] == "spinor") != (qnorm["spin"] in ("noncollinear", "soc")):
        raise RecipeError([F.Issue("error", "spin.mismatch", "spin", f"the Wannier recipe says spin {norm['spin']}, "
                                   f"the QE recipe {qnorm['spin']}: spinor Wannier functions need a non-collinear or "
                                   "spin-orbit run, and such a run needs spin: spinor")])
    issues = check_recipe(recipe, structure=st, limits=limits) + postw90_pseudo_issues(norm, qrec, library)
    if errors(issues):
        raise RecipeError(issues)

    if dft_run is not None:              # a density this QE cannot read (or convert): say so now, not after the nscf
        import prayoga_dft.qe_run as QR
        why = QR.density_readable(dft_run["density_zip"], (programs or {}).get("pw.x"))
        if why:
            raise ValueError(why)
    workdir = os.path.abspath(workdir)
    if os.path.isdir(workdir) and os.listdir(workdir):
        raise ValueError(f"the work folder {workdir} is not empty: use a new or empty folder")
    os.makedirs(workdir, exist_ok=True)
    R, prog, deadline = _setup(workdir, nprocs, launcher, programs, env, progress, log, cancelled, timeout_s, poll_s)
    t_start = time.monotonic()

    # 1. the DFT steps: a finished run's kept files (dft_run), or the recipe run as the DFT module runs it (its
    #    scratch kept for the nscf)
    dft_dir = os.path.join(workdir, "dft")
    if dft_run is not None:
        prog(0.0, "DFT run: using its kept charge density (no new SCF)")
        efermi = _from_dft_run(qrec, dft_dir, library, dft_run, pw=R.programs["pw.x"], log=R.log)
        dres_summary = {"from_dft_run": True, "fermi_energy_eV": efermi, "prefix": dft_run.get("prefix")}
        prog(0.35, "DFT run: ready")
    else:
        left = (deadline - time.monotonic()) if deadline else None
        dres = QR.run_recipe(qrec, dft_dir, library, nprocs=nprocs, launcher=launcher,
                             programs={k: v for k, v in (programs or {}).items() if k in ("pw.x", "projwfc.x")},
                             timeout_s=left, progress=lambda f, m: prog(0.35 * f, m), log=R.log,
                             cancelled=R.cancelled, keep_scratch=True, prefix="pwscf", env=env)
        dres_summary = dres.summary
        efermi = dres.summary.get("fermi_energy_eV")
        if efermi is None:
            efermi = QR.inspect_outputs(dft_dir, qrec).get("fermi_energy_eV") or 0.0
    path_bands = read_path_bands(os.path.join(dft_dir, "qe_bands.xml"), st["lattice"])
    nw = resolve_num_wann(norm, st["species"])
    nb = norm["num_bands"] if norm["num_bands"] is not None else nw
    chan = path_bands if not path_bands.get("lsda") else {"energies": path_bands["up"], "k_frac": path_bands["k_frac"]}
    issues = check_recipe(recipe, structure=st, limits=limits,
                          bands={"energies": chan["energies"], "efermi": efermi})
    if path_bands.get("lsda"):
        issues += [i for i in check_recipe(recipe, structure=st, limits=limits,
                                           bands={"energies": path_bands["down"], "efermi": efermi})
                   if i.level == "error" and i not in issues]
    if errors(issues):
        raise RecipeError(issues)

    # 2. the nscf on the full mesh, in the DFT run's folder (same prefix and scratch)
    scf_in = _read(os.path.join(dft_dir, "scf.in"))
    nbnd = nb + len(norm["exclude_bands"])
    with open(os.path.join(dft_dir, "wannier_nscf.in"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(QI.nscf_input(scf_in, norm["mesh"], nbnd))
    R.workdir = dft_dir
    run_notes = _run_nscf(R, dft_dir, nscf_pools(qrec, norm["mesh"], nbnd, nprocs, library))
    qset = QI.scf_settings(scf_in)
    pd = (norm["windows"] or {}).get("projectability") if nb > nw else None
    if pd:                                                 # the projectability of every state on the mesh
        with open(os.path.join(dft_dir, "wannier_projwfc.in"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(QI.projwfc_input(qset["prefix"], qset["outdir"]))
        R.run("projwfc", "projwfc.x", ["-in", "wannier_projwfc.in"], "wannier_projwfc.out", frac0=0.6, frac1=0.62,
              mpi=False)
    R.workdir = workdir
    outdir = os.path.relpath(os.path.join(dft_dir, qset["outdir"]), workdir)

    # 3. per seed: -pp, pw2wannier90, wannier90
    seeds = QI.seeds_for(norm["seed"], norm["spin"])
    path = qe_path(qrec)
    pd_info: dict = {}
    span = 0.38 / len(seeds)
    for n, seed in enumerate(seeds):
        f0 = 0.6 + n * span
        with open(os.path.join(workdir, seed + ".win"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(write_win(norm, st, efermi=efermi, path=path, num_wann=nw))
        R.run("pp", "wannier90.x", ["-pp", seed], f"{seed}_pp.log", frac0=f0, frac1=f0 + 0.02 * span, mpi=False,
              label=seed)
        spin_comp = {"up": "up", "dn": "down"}.get(seed.rsplit("_", 1)[-1]) if norm["spin"] == "collinear" else None
        with open(os.path.join(workdir, seed + ".pw2wan"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(QI.pw2wannier90_input(seed, qset["prefix"], outdir, spin_component=spin_comp,
                                           write_spn=norm["spin"] == "spinor", scdm=norm.get("scdm"),
                                           efermi=efermi, **_pw2wan_postw90(norm)))
        _run_pw2wan(R, seed, frac0=f0 + 0.02 * span, frac1=f0 + 0.6 * span, p90=norm.get("postw90"))
        if pd:
            prog(f0 + 0.6 * span, f"{seed}: {STEP_NAMES['pd']}")
            pd_info[seed] = _projectability_disentangle(workdir, dft_dir, seed, norm, st, efermi, nw, nb,
                                                        spin_comp, R)
            with open(os.path.join(workdir, seed + ".win"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(write_win(norm, st, efermi=efermi, path=path, num_wann=nw, subspace=True))
        watch = F.WoutWatch(os.path.join(workdir, seed + ".wout"),
                            norm["iterations"]["disentangle"] if (norm["windows"] and nb > nw and not pd) else 0,
                            norm["iterations"]["localise"])
        R.run("w90", "wannier90.x", [seed], f"{seed}_w90.log", frac0=f0 + 0.6 * span, frac1=f0 + span,
              mpi=R.w90_mpi, watch=watch, label=seed)

    prog(0.98, f"{STEP_NAMES['model']}: building")
    mesh_bands = {}
    for s in seeds:                                        # the DFT states on the mesh (before any rotation)
        e = os.path.join(workdir, s + (DFT_EIG if pd else ".eig"))
        if os.path.exists(e):
            mesh_bands[s] = _eig_on_mesh(e, {"mp_grid": " ".join(map(str, norm["mesh"]))})
    extra = {"route": "A", "dft": {"summary": _jsonable(dres_summary), "folder": "dft"},
             "run_notes": run_notes + R.notes}
    rep_norm = norm
    if pd:
        extra["disentanglement"] = {"method": "projectability", **pd, "seeds": pd_info}
        lo = min(float(np.min(m["energies"])) for m in mesh_bands.values()) - efermi - 0.01 if mesh_bands else -50.0
        fz = (norm["windows"] or {}).get("frozen") or [lo, 0.0]   # judged up to E_F (or in the frozen window)
        rep_norm = dict(norm, windows={**norm["windows"], "frozen": fz})
    elif norm.get("scdm"):
        extra["disentanglement"] = {"method": "scdm", **norm["scdm"]}
    res = _finish(workdir, rep_norm, seeds, st, efermi, path_bands=path_bands, mesh_bands=mesh_bands or None,
                  hop_cutoff=hop_cutoff, kpath_points=qe_path_points(qrec),
                  max_range=max_range, times=R.times, t_start=t_start, issues=issues, extra=extra)
    try:                                                   # the band plot: the model along the DFT path
        dft_plot = dft_path_bands(os.path.join(dft_dir, "qe_bands.xml"), qrec, st["lattice"])
        res.files["bands"] = write_band_plot(workdir, band_plot(workdir, seeds, norm["spin"], efermi, dft_plot,
                                                                windows=norm.get("windows"), hop_cutoff=hop_cutoff,
                                                                max_range=max_range))
    except Exception as exc:  # noqa: BLE001  (the plot is extra: the run stands without it)
        R.log(f"band plot not written: {exc}")
    res.summary["versions"] = run_versions(R, workdir, seeds, dft_dir=dft_dir)
    if norm.get("postw90"):                                # the files for postw90.x / WannierBerri, in their own zip
        prog(0.99, "postw90 files: packing")
        res.summary["postw90"] = postw90_bundle(workdir, norm, seeds, res.summary["versions"],
                                                estimate=postw90_estimate(norm, nw, nb, st["lattice"]),
                                                efermi=efermi)
        res.files["postw90_zip"] = os.path.join(workdir, res.summary["postw90"]["zip"])
    _write_summary(res)
    if not keep_interface:
        _drop_interface(workdir, seeds)
    if not keep_scratch:
        shutil.rmtree(os.path.join(dft_dir, QR.OUTDIR[2:]), ignore_errors=True)
        shutil.rmtree(os.path.join(dft_dir, QR.PSEUDO_DIR[2:]), ignore_errors=True)
    prog(1.0, "done")
    return res


DFT_EIG = "_dft.eig"                                       # the .eig before projectability disentanglement


# == postw90 / WannierBerri files =================================================================================
POSTW90_SUFFIXES = (".win", ".nnkp", ".chk", ".eig", ".mmn", ".spn", ".sHu", ".sIu", ".uHu")
POSTW90_ZIP = "{seed}_postw90_files.zip"


def postw90_pseudo_issues(norm, qe_recipe, library) -> list:
    """pw2wannier90.x writes the .sHu, .sIu (postw90.shc_ryoo) and .uHu (postw90.uhu) only for norm-conserving
    pseudopotentials ("not yet implemented with USPP", QE 7.5): an error before any QE time is spent."""
    p = norm.get("postw90") or {}
    if not (p.get("shc_ryoo") or p.get("uhu")) or library is None or qe_recipe is None:
        return []
    import prayoga_dft.qe as Q
    try:
        species = Q.normalize(qe_recipe)[0]["species"]
    except Exception:  # noqa: BLE001  (the QE recipe's own checks report it)
        return []
    bad = []
    for sp in species:
        try:
            kind = str((library.get(sp["pseudo"]) or {}).get("pseudo_type") or "")
        except Exception:  # noqa: BLE001  (a missing pseudopotential is reported by the QE checks)
            continue
        if kind and kind.upper() not in ("NC", "SL", "NORM-CONSERVING"):
            bad.append(f"{sp['pseudo']} ({kind})")
    if not bad:
        return []
    what = " and ".join(x for x, on in ((".sHu / .sIu (shc_ryoo)", p.get("shc_ryoo")), (".uHu (uhu)", p.get("uhu"))) if on)
    return [F.Issue("error", "postw90.pseudo", "postw90", f"pw2wannier90.x writes the {what} only with "
                    f"norm-conserving pseudopotentials; this run uses {', '.join(bad)}: choose norm-conserving ones "
                    "(e.g. PseudoDojo) or leave those out (the Qiao spin Hall conductivity of postw90.x needs only the .spn)")]


def _pw2wan_postw90(norm) -> dict:
    """pw2wannier90.x's extra outputs for postw90: the .spn unformatted (Wannier90 3.1's default), .sHu / .sIu
    (Ryoo's spin Hall conductivity), .uHu - all unformatted."""
    p = norm.get("postw90") or {}
    return {"spn_formatted": not p.get("spin"), "write_shu": bool(p.get("shc_ryoo")),
            "write_siu": bool(p.get("shc_ryoo")), "write_uhu": bool(p.get("uhu"))}


def _run_pw2wan(R, seed, *, frac0, frac1, p90=None, inp=None, out=None):
    """pw2wannier90.x for one seed; a pw2wannier90 too old for the .sHu / .sIu (they came with QE 7.0) says so."""
    try:
        R.run("pw2wan", "pw2wannier90.x", ["-in", inp or seed + ".pw2wan"], out or f"{seed}_pw2wan.out",
              frac0=frac0, frac1=frac1, label=seed)
    except WannierRunError as exc:
        text = (exc.tail + _read(os.path.join(R.workdir, out or f"{seed}_pw2wan.out"))).lower()
        if "not yet implemented with uspp" in text:
            raise WannierRunError("pw2wan", "pw2wannier90.x writes the .sHu, .sIu and .uHu only with "
                                  "norm-conserving pseudopotentials", "use norm-conserving pseudopotentials (e.g. "
                                  "PseudoDojo) for postw90.shc_ryoo / uhu, or leave those out", exc.tail) from None
        if (p90 or {}).get("shc_ryoo") and "namelist" in text:
            raise WannierRunError("pw2wan", "this pw2wannier90.x cannot write the .sHu / .sIu",
                                  "they need pw2wannier90 of Quantum ESPRESSO 7.0 or newer; or leave out "
                                  "postw90.shc_ryoo (the Qiao spin Hall conductivity needs only the .spn)",
                                  exc.tail) from None
        raise


def _program_path(R, prog: str) -> Optional[str]:
    cmd = (R.programs.get(prog) or [prog])[-1]
    p = cmd if os.path.isabs(cmd) else shutil.which(cmd)
    return os.path.realpath(p) if p and os.path.exists(p) else None


def _binary_id(path: Optional[str], version_args: Optional[list] = None) -> Optional[dict]:
    """{path, sha256, mpi, version} of a program (None when not found)."""
    if not path:
        return None
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    out = {"path": path, "sha256": h.hexdigest(), "mpi": _links_mpi(path)}
    if version_args:
        try:
            txt = subprocess.run([path, *version_args], capture_output=True, text=True, timeout=20,
                                 stdin=subprocess.DEVNULL)
            m = re.search(r"(\d+\.\d+(?:\.\d+)?)", txt.stdout + txt.stderr)
            out["version"] = m.group(1) if m else None
        except (OSError, subprocess.SubprocessError):
            out["version"] = None
    return out


def run_versions(R, workdir, seeds, *, dft_dir: Optional[str] = None) -> dict:
    """The programs of a run: Quantum ESPRESSO (pw.x's and pw2wannier90.x's own banner), Wannier90 (the .wout), and
    the wannier90.x / postw90.x binaries (sha256: postw90.x must be the same build as the wannier90.x that wrote
    the .chk - the checkpoint is unformatted Fortran, specific to the compiler)."""
    def banner(path, prog):
        m = re.search(rf"Program\s+{prog}\s+v\.\s*([0-9][0-9A-Za-z.]*)", _read(path)) if path else None
        return m.group(1) if m else None
    out = {"pw.x": banner(os.path.join(dft_dir, "wannier_nscf.out"), "PWSCF") if dft_dir else None,
           "pw2wannier90.x": banner(os.path.join(workdir, f"{seeds[0]}_pw2wan.out"), "PW2WANNIER"),
           "wannier90": F.parse_wout_summary(_read(os.path.join(workdir, seeds[0] + ".wout"))).get("version")}
    w90 = _program_path(R, "wannier90.x")
    out["wannier90.x"] = _binary_id(w90)
    p90 = _program_path(R, "postw90.x") or (os.path.join(os.path.dirname(w90), "postw90.x")
                                           if w90 and os.path.exists(os.path.join(os.path.dirname(w90), "postw90.x"))
                                           else None)
    out["postw90.x"] = _binary_id(p90, ["-v"])
    if out["postw90.x"] and out["postw90.x"].get("version") and out["wannier90"] \
            and out["postw90.x"]["version"] != out["wannier90"]:
        out["postw90_mismatch"] = (f"postw90.x on this server is {out['postw90.x']['version']}, the .chk was written by "
                                   f"Wannier90 {out['wannier90']}: use a postw90.x of the same build")
    return out


def postw90_bundle(workdir, norm, seeds, versions: Mapping, *, estimate: Optional[Mapping] = None,
                   efermi: Optional[float] = None) -> dict:
    """<seed>_postw90_files.zip: per seed the .win, .nnkp, .chk, .eig, .mmn and, as asked, .spn, .sHu, .sIu, .uHu
    (never .amn or UNK), with a README of the versions and the postw90 keywords that match the files. Returns
    what the summary records: each file's size, the zip's, the estimate before the run, the formats."""
    p = norm.get("postw90") or {}
    want = {".win", ".nnkp", ".chk", ".eig", ".mmn"} | ({".spn"} if p.get("spin") else set()) \
        | ({".sHu", ".sIu"} if p.get("shc_ryoo") else set()) | ({".uHu"} if p.get("uhu") else set())
    import zipfile
    name = POSTW90_ZIP.format(seed=norm["seed"])
    files, missing = {}, []
    for s in seeds:
        for suf in POSTW90_SUFFIXES:
            if suf not in want:
                continue
            path = os.path.join(workdir, s + suf)
            if os.path.exists(path):
                files[s + suf] = os.path.getsize(path)
            else:
                missing.append(s + suf)
    spn_text = None                                        # formatted (text) or not: postw90's spn_formatted
    spn = os.path.join(workdir, seeds[0] + ".spn")
    if p.get("spin") and os.path.exists(spn):
        with open(spn, "rb") as fh:
            head = fh.read(64)
        spn_text = bool(head) and all(32 <= b < 127 or b in (9, 10, 13) for b in head)
    readme = _postw90_readme(norm, seeds, versions, files, spn_text, efermi)
    with zipfile.ZipFile(os.path.join(workdir, name), "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for fn in files:
            z.write(os.path.join(workdir, fn), fn)
        z.writestr("README.txt", readme)
    info = {"zip": name, "zip_bytes": os.path.getsize(os.path.join(workdir, name)), "files": files,
            "total_bytes": int(sum(files.values())), "missing": missing, "flags": dict(p),
            "spn_formatted": spn_text, "estimate": dict(estimate) if estimate else None,
            "wannier90": versions.get("wannier90"), "wannier90_x_sha256": (versions.get("wannier90.x") or {}).get("sha256")}
    return info


def _postw90_readme(norm, seeds, versions, files, spn_text, efermi=None) -> str:
    p = norm.get("postw90") or {}
    w90x = versions.get("wannier90.x") or {}
    ef = f"{efermi:.6f}" if efermi is not None else "<E_F in eV: wannier_summary.json efermi_eV>"
    lines = [f"postw90 / WannierBerri files of the Wannier run '{norm['seed']}' (PRAYOGA)", "",
             f"Quantum ESPRESSO: pw.x {versions.get('pw.x') or '?'}, pw2wannier90.x {versions.get('pw2wannier90.x') or '?'}",
             f"Wannier90: {versions.get('wannier90') or '?'} (wannier90.x sha256 {w90x.get('sha256') or '?'}"
             f"{', MPI build' if w90x.get('mpi') else ''})", "",
             "The .chk is an unformatted Fortran file: read it with postw90.x of the SAME Wannier90 build (same "
             "version and compiler) as the wannier90.x above - on the server that is the postw90.x next to it.",
             "", "Files: " + ", ".join(f"{k} ({v / 1e6:.1f} MB)" for k, v in files.items()), "",
             "postw90.x: add to <seed>.win (it keeps the keywords the run used), e.g. the anomalous Hall conductivity:",
             "  berry = true", "  berry_task = ahc", "  berry_kmesh = 10 10 10", f"  fermi_energy = {ef}"]
    if p.get("spin"):
        lines += ["", "Spin (.spn): " + ("spn_formatted = true" if spn_text else "spn_formatted = false (the default)")
                  + ". postw90.x: spin_moment = true with spin_kmesh = n n n; berry_task = shc (Qiao et al. 2018, the "
                  "method of Wannier90 3.1.0)."]
    if p.get("shc_ryoo"):
        lines += ["", "Ryoo et al. (2019) spin current (.sHu, .sIu, unformatted): Wannier90 3.1.0's postw90.x does not "
                  "have this method (only Qiao's); WannierBerri reads them: Wannier90data.from_w90_files(seedname, "
                  "files=['chk', 'eig', 'mmn', 'spn', 'shu', 'siu']) and System_w90(w90data=..., SHCryoo=True)."]
    if p.get("uhu"):
        lines += ["", "Orbital moment / gyrotropic (.uHu, unformatted): postw90.x (uHu_formatted = false, the "
                  "default; e.g. berry_task = morb) and WannierBerri (files=[..., 'uhu'], morb=True)."]
    if len(seeds) > 1:
        lines += ["", f"Collinear run: one set per spin channel ({', '.join(seeds)}); run postw90.x on each."]
    lines += ["", "Run: postw90.x <seed>   (mpirun -np N postw90.x <seed> for an MPI build)",
              "WannierBerri: Wannier90data.from_w90_files(seedname='<seed>', files=['chk', 'eig', 'mmn', 'spn', ...])"]
    return "\n".join(lines) + "\n"


def postw90_files(workdir: str, flags: Mapping, *, nprocs: int = 1, launcher: Optional[list] = None,
                  programs: Optional[dict] = None, timeout_s: Optional[float] = None, progress=None, log=None,
                  cancelled=None, env=None, poll_s: float = 0.5) -> WannierResult:
    """The postw90 files of a finished route-A run whose folder still has pw.x's save folder (run with
    keep_scratch): wannier90.x -pp (the .nnkp) and pw2wannier90.x again on the same wavefunctions, so the run's .chk
    still fits the new .mmn / .spn. Without the save folder a new nscf would change the Bloch states' phases and
    the .chk would no longer fit: run the Wannierisation again with postw90 in the recipe (the server's
    wannier.postw90 job does that)."""
    workdir = os.path.abspath(workdir)
    with open(os.path.join(workdir, "wannier_summary.json"), encoding="utf-8") as fh:
        old = json.load(fh)
    seeds, seed = old["seeds"], old["seed"]
    if old.get("route") != "A":
        raise WannierRunError("pw2wan", "postw90 files are made from a route-A run (from DFT)",
                              "route B starts from your own interface files")
    if (old.get("disentanglement") or {}).get("method") == "projectability":
        raise WannierRunError("pw2wan", "this run used projectability disentanglement: its .chk belongs to the "
                              "rotated interface files", "run it again with postw90 in the recipe")
    dft_dir = os.path.join(workdir, "dft")
    scf_in = _read(os.path.join(dft_dir, "scf.in"))
    qset = QI.scf_settings(scf_in)
    save = os.path.join(dft_dir, qset["outdir"], qset["prefix"] + ".save")
    if not scf_in or not os.path.isdir(save):
        raise WannierRunError("pw2wan", "the run's pw.x save folder is not kept (a new nscf would not fit its .chk)",
                              "run the Wannierisation again with postw90 in the recipe")
    norm = {"seed": seed, "spin": old["spin"], "postw90": {"keep_files": True, **{k: bool(flags.get(k)) for k in
                                                                                  ("spin", "shc_ryoo", "uhu")}},
            "mesh": None}
    if norm["postw90"]["spin"] and old["spin"] != "spinor":
        raise WannierRunError("pw2wan", "the .spn is for spinor runs", "leave out spin")
    R, prog, _ = _setup(workdir, nprocs, launcher, programs, env, progress, log, cancelled, timeout_s, poll_s)
    outdir = os.path.relpath(os.path.join(dft_dir, qset["outdir"]), workdir)
    for n, s in enumerate(seeds):
        for suf in (".chk", ".wout", ".win"):
            if not os.path.exists(os.path.join(workdir, s + suf)):
                raise WannierRunError("pw2wan", f"{s}{suf} is missing", "the finished run's folder is needed")
        wout = os.path.join(workdir, s + ".wout")
        shutil.copyfile(wout, wout + ".keep")              # -pp writes a .wout of its own
        try:
            R.run("pp", "wannier90.x", ["-pp", s], f"{s}_pp.log", frac0=n / len(seeds), frac1=(n + 0.1) / len(seeds),
                  mpi=False, label=s)
        finally:
            shutil.move(wout + ".keep", wout)
        comp = {"up": "up", "dn": "down"}.get(s.rsplit("_", 1)[-1]) if old["spin"] == "collinear" else None
        with open(os.path.join(workdir, s + ".postw90.pw2wan"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(QI.pw2wannier90_input(s, qset["prefix"], outdir, spin_component=comp,
                                           write_spn=old["spin"] == "spinor", write_amn=False,
                                           **_pw2wan_postw90(norm)))
        _run_pw2wan(R, s, frac0=(n + 0.1) / len(seeds), frac1=(n + 0.95) / len(seeds), p90=norm["postw90"],
                    inp=s + ".postw90.pw2wan", out=f"{s}_postw90_pw2wan.out")
    shutil.copyfile(os.path.join(workdir, f"{seeds[0]}_postw90_pw2wan.out"),
                    os.path.join(workdir, f"{seeds[0]}_pw2wan.out"))
    versions = run_versions(R, workdir, seeds, dft_dir=dft_dir)
    info = postw90_bundle(workdir, norm, seeds, versions, efermi=old.get("efermi_eV"))
    old["postw90"], old["versions"] = info, versions
    with open(os.path.join(workdir, "wannier_summary.json"), "w", encoding="utf-8") as fh:
        json.dump(_jsonable(old), fh, indent=1)
    prog(1.0, "done")
    files = {"postw90_zip": os.path.join(workdir, info["zip"]), "summary": os.path.join(workdir, "wannier_summary.json")}
    return WannierResult(workdir, files, old)


def _projectability_disentangle(workdir, dft_dir, seed, norm, st, efermi, nw, nb, spin_comp, R) -> dict:
    """Projectability disentanglement of one seed (prayoga_wannier.disentangle): the states' weight on the
    projections' orbitals from projwfc.x, the subspace found here, the interface files rotated into it (the original
    .eig kept as <seed>_dft.eig). Returns what the summary records."""
    from . import disentangle as DS
    from . import projectability as PJ
    from .kmesh import full_mesh
    pd = norm["windows"]["projectability"]
    base = os.path.join(dft_dir, QI.PROJ_NAME)
    path = base + (".projwfc_down" if spin_comp == "down" and os.path.exists(base + ".projwfc_down")
                   else ".projwfc_up")
    kpt = np.asarray(full_mesh(norm["mesh"]), float)
    try:
        pj = PJ.read_filproj(path)
        half = None if spin_comp is None or path.endswith("_down") else (1 if spin_comp == "down" else 0)
        p = PJ.projectability(pj, st["species"], norm["projections"], nk=len(kpt), half=half,
                              exclude_bands=norm["exclude_bands"])[:, :nb]
        stem = os.path.join(workdir, seed)
        I = DS.read_interface(stem, kpt_frac=kpt, spn=norm["spin"] == "spinor")
        if p.shape != I["eig"].shape:
            raise ValueError(f"projwfc.x gave {p.shape[0]} x {p.shape[1]} states, the .eig {I['eig'].shape}")
        w = norm["windows"]
        rel = lambda key: [efermi + x for x in w[key]] if key in w else None  # noqa: E731
        frozen, keep = DS.state_masks(I["eig"], p, p_min=pd["min"], p_max=pd["max"], outer=rel("outer"),
                                      frozen=rel("frozen"))
        lat = np.asarray(st["lattice"], float)
        D = DS.disentangle(I, nw, frozen=frozen, keep=keep, recip=2 * np.pi * np.linalg.inv(lat).T,
                           iterations=max(1, norm["iterations"]["disentangle"]))
    except (OSError, ValueError) as exc:
        raise WannierRunError("pd", str(exc),
                              "lower projectability.min, raise .max, or add bands (num_bands)") from None
    shutil.copyfile(stem + ".eig", stem + DFT_EIG)
    DS.write_rotated(stem, DS.rotate(I, D))
    R.log(f"[pd] {seed}: Omega_I {D['omega_i']:.6f} Å² after {D['iterations']} iterations"
          f"{'' if D['converged'] else ' (not converged)'}; frozen states per k {min(D['frozen'])}-{max(D['frozen'])}")
    return {"omega_i_A2": round(D["omega_i"], 8), "iterations": D["iterations"], "converged": D["converged"],
            "frozen_per_k": [min(D["frozen"]), max(D["frozen"])], "kept_per_k": [int(keep.sum(1).min()),
                                                                                int(keep.sum(1).max())]}


def _from_dft_run(qrec, dft_dir: str, library, dft_run: Mapping, *, pw=None,
                  log: Optional[Callable] = None) -> float:
    """The folder of a finished DFT run, as run_recipe leaves it with keep_scratch: scf.in (rendered again from the
    recipe with the run's prefix), the pseudopotentials, the charge density, the bands XML and the SCF output. The
    Fermi energy of the run."""
    import prayoga_dft.qe as Q
    import prayoga_dft.qe_run as QR
    os.makedirs(dft_dir, exist_ok=True)
    prefix = QR.restore_density(dft_run["density_zip"], dft_dir, pw=pw, log=log)   # in the format pw.x reads
    if dft_run.get("prefix") and dft_run["prefix"] != prefix:
        raise ValueError(f"the charge density was made with prefix {prefix!r}, the run says {dft_run['prefix']!r}")
    inputs = Q.render_inputs(qrec, prefix=prefix, outdir=QR.OUTDIR, pseudo_dir=QR.PSEUDO_DIR, pseudos=library)
    with open(os.path.join(dft_dir, "scf.in"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(inputs["scf.in"])
    pdir = os.path.join(dft_dir, QR.PSEUDO_DIR[2:])
    os.makedirs(pdir, exist_ok=True)
    norm, _ = Q.normalize(qrec)
    for sp in norm["species"]:
        shutil.copyfile(library.get(sp["pseudo"])["path"], os.path.join(pdir, sp["pseudo"]))
    shutil.copyfile(dft_run["qe_bands_xml"], os.path.join(dft_dir, "qe_bands.xml"))
    if dft_run.get("qe_scf_out"):
        shutil.copyfile(dft_run["qe_scf_out"], os.path.join(dft_dir, "qe_scf.out"))
    ef = dft_run.get("efermi")
    if ef is None and dft_run.get("qe_scf_out"):
        ef, _ = QR._fermi(_read(dft_run["qe_scf_out"]))
    if ef is None:
        raise ValueError("the DFT run's Fermi energy is not known")
    return float(ef)


# == route B ======================================================================================================
REQUIRED_OUTPUT = {"write_hr": "true", "write_tb": "true", "write_xyz": "true", "translate_home_cell": "false"}


def prepare_win(win_text: str) -> str:
    """The user's .win with the outputs the model needs switched on (write_hr, write_tb - the position matrices -,
    write_xyz; translate_home_cell off);
    their other settings are kept as they are."""
    kw = parse_win_keywords(win_text)
    lines = [ln for ln in win_text.splitlines()
             if not any(ln.split("!")[0].split("#")[0].strip().lower().replace(" ", "").startswith(k + s)
                        for k in REQUIRED_OUTPUT for s in ("=", ":"))]
    add = [f"{k} = {v}" for k, v in REQUIRED_OUTPUT.items()]
    if "use_ws_distance" not in kw:
        add.append("use_ws_distance = true")
    return "! outputs for the model, added by prayoga_wannier\n" + "\n".join(add) + "\n\n" + "\n".join(lines) + "\n"


def run_files(win_text: str, interface: Mapping, workdir: str, *, seed: str = "wannier", efermi: float = 0.0,
              spin: str = "none", interface_dn: Optional[Mapping] = None, win_text_dn: Optional[str] = None,
              timeout_s: Optional[float] = None, progress=None, log=None, cancelled=None, programs=None, env=None,
              hop_cutoff: float = 0.0, max_range: Optional[float] = None, keep_interface: bool = True,
              poll_s: float = 0.5) -> WannierResult:
    """Route B: wannier90.x on the user's interface files ({'amn', 'mmn', 'eig'} paths, gzipped or not; for spinors
    optionally 'spn', pw2wannier90's spin matrix elements, so the model gets sigma(R); with spin='collinear' also
    interface_dn and win_text_dn for the second channel). efermi: the Fermi energy of their run (eV), so the model
    has E_F = 0."""
    seeds = [f"{seed}_up", f"{seed}_dn"] if spin == "collinear" else [seed]
    sources = [(seeds[0], win_text, interface)] + ([(seeds[1], win_text_dn or win_text, interface_dn)]
                                                   if spin == "collinear" else [])
    issues = []
    for s, w, files in sources:
        if files is None:
            raise ValueError("a collinear run needs the interface files of both channels")
        issues += [F.Issue(i.level, i.code, f"{s}.{i.where}", i.message) for i in F.check_interface(w, files)]
    if errors(issues):
        raise RecipeError(issues)
    workdir = os.path.abspath(workdir)
    os.makedirs(workdir, exist_ok=True)
    R, prog, _ = _setup(workdir, 1, [], programs, env, progress, log, cancelled, timeout_s, poll_s)
    t_start = time.monotonic()
    for n, (s, w, files) in enumerate(sources):
        with open(os.path.join(workdir, s + ".win"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(prepare_win(w))
        for kind, path in files.items():                   # unpacked into the folder under the seed's name
            if path and kind == "spn":                     # formatted or unformatted: copied as bytes
                with F.open_bytes(path) as src, open(os.path.join(workdir, f"{s}.spn"), "wb") as dst:
                    shutil.copyfileobj(src, dst)
            elif path:
                with F.open_text(path) as src, open(os.path.join(workdir, f"{s}.{kind}"), "w", encoding="utf-8") as dst:
                    shutil.copyfileobj(src, dst)
        kw = parse_win_keywords(w)
        nw, nb = int(kw["num_wann"]), int(kw.get("num_bands", kw["num_wann"]))
        watch = F.WoutWatch(os.path.join(workdir, s + ".wout"), int(kw.get("dis_num_iter", 200)) if nb > nw else 0,
                            int(kw.get("num_iter", 100)))
        f0 = n / len(sources)
        R.run("w90", "wannier90.x", [s], f"{s}_w90.log", frac0=0.9 * f0, frac1=0.9 * (f0 + 1 / len(sources)),
              mpi=R.w90_mpi, watch=watch, label=s)
    geo = parse_wout(_read(os.path.join(workdir, seeds[0] + ".wout")))
    st = {"lattice": geo["lattice"], "cart": geo["cart"], "species": geo["species"]}
    mesh_bands = {}
    for s in seeds:
        eig = os.path.join(workdir, s + ".eig")
        if os.path.exists(eig):
            mesh_bands[s] = _eig_on_mesh(eig, parse_win_keywords(_read(os.path.join(workdir, s + ".win"))))
    kw = parse_win_keywords(win_text)
    windows = None
    if "dis_froz_max" in kw:                               # Wannier90's default dis_froz_min is dis_win_min
        lo = kw.get("dis_froz_min", kw.get("dis_win_min"))
        windows = {"frozen": [(float(lo) - efermi) if lo is not None else -1e9, float(kw["dis_froz_max"]) - efermi]}
    pseudo_norm = {"seed": seed, "spin": spin, "windows": windows}
    res = _finish(workdir, pseudo_norm, seeds, st, efermi, path_bands=None, mesh_bands=mesh_bands or None,
                  hop_cutoff=hop_cutoff, max_range=max_range, times=R.times, t_start=t_start, issues=issues,
                  extra={"route": "B", "run_notes": R.notes})
    res.summary["versions"] = run_versions(R, workdir, seeds)
    _write_summary(res)
    try:                                                   # the band plot: a path from the .win or the structure
        from .bands import files_band_plot
        res.files["bands"] = write_band_plot(workdir, files_band_plot(
            workdir, seeds, spin, efermi, win_text=win_text, mesh_bands=mesh_bands, model=res.model(),
            windows=windows, hop_cutoff=hop_cutoff, max_range=max_range))
    except Exception as exc:  # noqa: BLE001  (the plot is extra: the run stands without it)
        R.log(f"band plot not written: {exc}")
    if not keep_interface:
        _drop_interface(workdir, seeds)
    prog(1.0, "done")
    return res


def _eig_on_mesh(path: str, kw: Mapping) -> dict:
    """The .eig on the mesh (k in kmesh.pl order, as the .win's kpoints block)."""
    from .kmesh import full_mesh
    mp = [int(x) for x in kw["mp_grid"].replace(",", " ").split()]
    data = np.loadtxt(path)
    nb, nk = int(data[:, 0].max()), int(data[:, 1].max())
    E = np.zeros((nk, nb))
    E[data[:, 1].astype(int) - 1, data[:, 0].astype(int) - 1] = data[:, 2]
    return {"k_frac": full_mesh(mp), "energies": E}


# == after Wannier90: the model, the report, the summary =============================================================
def _finish(workdir, norm, seeds, st, efermi, *, path_bands, mesh_bands, hop_cutoff, max_range, times, t_start,
            issues, extra, kpath_points=None) -> WannierResult:
    files, reports, wouts = {}, {}, {}
    for s in seeds:
        for suffix in (".win", ".wout", "_hr.dat", "_wsvec.dat", "_tb.dat", "_centres.xyz", "_band.dat", ".chk", ".eig"):
            p = os.path.join(workdir, s + suffix)
            if os.path.exists(p):
                files[s + suffix] = p
        wout = _read(os.path.join(workdir, s + ".wout"))
        if s + "_hr.dat" not in files:
            raise WannierRunError("w90", "wannier90.x wrote no _hr.dat", "see the .wout",
                                  _tail(os.path.join(workdir, s + ".wout")))
        wouts[s] = F.parse_wout_summary(wout)
    hr = {s: _read(files[s + "_hr.dat"]) for s in seeds}
    ws = {s: _read(files[s + "_wsvec.dat"]) if s + "_wsvec.dat" in files else None for s in seeds}
    tbs = {s: _read(files[s + "_tb.dat"]) if s + "_tb.dat" in files else None for s in seeds}   # r(R), W4d
    if norm["spin"] == "collinear" and not all(tbs.values()):
        tbs = {s: None for s in seeds}
    spin = norm["spin"]
    common = dict(efermi=efermi, hop_cutoff=hop_cutoff, max_range=max_range)
    src = {"program": "wannier90", "version": wouts[seeds[0]].get("version"), "route": extra.get("route"),
           "seed": norm["seed"]}
    kpath_points = kpath_points or win_path_points(_read(files.get(seeds[0] + ".win", "")))
    if kpath_points:                                     # the DFT run's path: Properties' "auto" bands follow it
        src["kpath_points"] = kpath_points
    proj = projections_of(workdir, seeds[0])             # the functions' names and l (spin channels: the same list)
    common["projections"] = proj
    spin_hr = None
    if spin == "collinear":
        model = from_wannier(hr[seeds[0]], hr_dn=hr[seeds[1]], wout=_read(files[seeds[0] + ".wout"]),
                             wsvec=ws[seeds[0]], wsvec_dn=ws[seeds[1]], spin="collinear", source=src,
                             tb=tbs[seeds[0]], tb_dn=tbs[seeds[1]], **common)
    else:
        spin_hr, spin_note = (_spin_operator(workdir, seeds[0], hr[seeds[0]], files) if spin == "spinor"
                              else (None, None))
        if spin_note:
            issues = list(issues) + [F.Issue("warning", "spin.no_matrices", "spin", spin_note)]
        model = from_wannier(hr[seeds[0]], wout=_read(files[seeds[0] + ".wout"]), wsvec=ws[seeds[0]],
                             spin="spinor" if spin == "spinor" else "none", source=src, spin_hr=spin_hr,
                             tb=tbs[seeds[0]], **common)
    model_path = os.path.join(workdir, f"{norm['seed']}_model.json")
    model.save(model_path)
    files["model"] = model_path
    from prayoga_tb.io import model_file_sha256
    model_hash = model_file_sha256(model_path)           # the canonical hash a Properties recipe and an import check
    for s in seeds:
        ch = from_wannier(hr[s], wout=_read(files[s + ".wout"]), wsvec=ws[s],
                          spin="spinor" if spin == "spinor" else "none", **common) if spin == "collinear" else model
        reports[s] = quality_report(ch, hr_text=hr[s], wout_summary=wouts[s], structure=st, efermi=efermi,
                                    windows=norm.get("windows"), dft_path=_channel(path_bands, s, norm["seed"]),
                                    dft_mesh=(mesh_bands or {}).get(s), wsvec_text=ws[s], spinor=spin == "spinor")
    summary = {"format": SUMMARY_FORMAT, "version": 1, **extra, "seed": norm["seed"], "spin": spin,
               "seeds": seeds, "efermi_eV": efermi, "wannier90_version": wouts[seeds[0]].get("version"),
               "num_wann": len(wouts[seeds[0]].get("wannier", [])), "spin_matrices": spin_hr is not None,
               "model_sha256": model_hash,
               "wout": wouts, "quality": reports, "times_s": dict(times),
               "total_s": round(time.monotonic() - t_start, 2),
               "warnings": list(extra.get("run_notes") or [])
               + [f"{s}: {w['message']}" for s in seeds for w in reports[s]["warnings"]],
               "issues": [i.to_dict() for i in issues if i.level != "error"]}
    files["summary"] = os.path.join(workdir, "wannier_summary.json")
    res = WannierResult(workdir, files, summary, list(issues))
    _write_summary(res)
    return res


def _write_summary(res) -> None:
    with open(res.files["summary"], "w", encoding="utf-8") as fh:
        json.dump(_jsonable(res.summary), fh, indent=1)


SPIN_SUBSPACE = "_spin_subspace.npz"


def _spin_operator(workdir, seed, hr_text, files):
    """sigma(R) of a spinor run on the _hr.dat's R vectors, from the .chk and the .spn (whose subspace part is saved
    as <seed>_spin_subspace.npz, so a restart rebuilds sigma without the .spn) or from that saved file. Returns
    (sigma or None, a note when it could not be made)."""
    from .spin import spin_R_from_files
    chk, spn = os.path.join(workdir, seed + ".chk"), os.path.join(workdir, seed + ".spn")
    sub = os.path.join(workdir, seed + SPIN_SUBSPACE)
    if not os.path.exists(chk) or not (os.path.exists(spn) or os.path.exists(sub)):
        return None, ("no spin matrices (the run has no .spn): a Zeeman field treats the spinor Wannier functions as "
                      "pure spin up / spin down")
    try:
        _, Rs, _, _ = parse_hr(hr_text)
        sig = spin_R_from_files(chk, Rs, spn_path=spn if os.path.exists(spn) else None, subspace_path=sub,
                                save_subspace=sub if os.path.exists(spn) else None)
    except Exception as exc:  # noqa: BLE001  (the model stands without them)
        return None, f"the spin matrices could not be made ({exc}); a Zeeman field treats the functions as pure spin"
    if os.path.exists(sub):
        files[seed + SPIN_SUBSPACE] = sub
    return sig, None


def _drop_interface(workdir, seeds):
    """The large interface files go; the .eig stays (small, and a restart with disentanglement needs it)."""
    for s in seeds:
        for suf in INTERFACE_SUFFIXES:
            if suf == ".eig":
                continue
            p = os.path.join(workdir, s + suf)
            if os.path.exists(p):
                os.remove(p)


def _jsonable(x):
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, np.ndarray):
        return _jsonable(x.tolist())
    if isinstance(x, (np.floating,)):
        return float(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.bool_,)):
        return bool(x)
    return x


# == restart =======================================================================================================
def restart(workdir: str, *, more_iterations: Optional[Mapping] = None, timeout_s: Optional[float] = None,
            progress=None, log=None, cancelled=None, programs=None, env=None, poll_s: float = 0.5,
            hop_cutoff: float = 0.0, max_range: Optional[float] = None) -> WannierResult:
    """More localisation iterations from the saved .chk (restart = wannierise): no DFT steps, no interface files
    needed. more_iterations: {"localise": n} sets num_iter of the new run."""
    workdir = os.path.abspath(workdir)
    with open(os.path.join(workdir, "wannier_summary.json"), encoding="utf-8") as fh:
        old = json.load(fh)
    seeds = old["seeds"]
    R, prog, _ = _setup(workdir, 1, [], programs, env, progress, log, cancelled, timeout_s, poll_s)
    t_start = time.monotonic()
    n_iter = int((more_iterations or {}).get("localise", 200))
    for n, s in enumerate(seeds):
        if not os.path.exists(os.path.join(workdir, s + ".chk")):
            raise WannierRunError("w90", f"no {s}.chk to restart from", "run the Wannierisation again")
        win = _read(os.path.join(workdir, s + ".win"))
        lines = [ln for ln in win.splitlines()
                 if not ln.split("!")[0].strip().lower().replace(" ", "").startswith(("restart=", "num_iter="))]
        with open(os.path.join(workdir, s + ".win"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(f"restart = wannierise\nnum_iter = {n_iter}\n" + "\n".join(lines) + "\n")
        shutil.copyfile(os.path.join(workdir, s + ".wout"), os.path.join(workdir, s + ".before_restart.wout"))
        watch = F.WoutWatch(os.path.join(workdir, s + ".wout"), 0, n_iter, from_end=True)   # wannier90 appends
        R.run("w90", "wannier90.x", [s], f"{s}_restart.log", frac0=n / len(seeds), frac1=(n + 1) / len(seeds) * 0.95,
              mpi=R.w90_mpi, watch=watch, label=s)
    geo = parse_wout(_read(os.path.join(workdir, seeds[0] + ".wout")))
    st = {"lattice": geo["lattice"], "cart": geo["cart"], "species": geo["species"]}
    norm = {"seed": old["seed"], "spin": old["spin"], "windows": None}
    res = _finish(workdir, norm, seeds, st, old["efermi_eV"], path_bands=None, mesh_bands=None,
                  hop_cutoff=hop_cutoff, max_range=max_range, times=R.times, t_start=t_start, issues=[],
                  extra={"route": old.get("route"), "restarted": True, "run_notes": R.notes})
    res.summary["versions"] = {**(old.get("versions") or {}), **{k: v for k, v in run_versions(R, workdir, seeds).items()
                                                               if k in ("wannier90", "wannier90.x", "postw90.x",
                                                                        "postw90_mismatch")}}
    _write_summary(res)
    prev = load_band_plot(os.path.join(workdir, BANDS_FILE))
    if prev is not None:                                   # the band plot again: the new model on the same path
        try:
            res.files["bands"] = write_band_plot(workdir, band_plot(workdir, seeds, old["spin"], old["efermi_eV"],
                                                                    prev["dft"], windows=prev.get("windows"),
                                                                    hop_cutoff=hop_cutoff, max_range=max_range))
        except Exception as exc:  # noqa: BLE001
            R.log(f"band plot not written: {exc}")
    prog(1.0, "done")
    return res
