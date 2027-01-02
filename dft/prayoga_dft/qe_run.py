# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Run a Quantum ESPRESSO recipe (prayoga_dft.qe) and hand SKFitter its files: pw.x SCF -> pw.x bands along the k-path
-> projwfc.x, in one work folder, with progress, cancel, a time limit and clear error messages.

    lib = PseudoLibrary(["/srv/pseudo"])
    result = run_recipe(recipe, "/scratch/job42", lib, nprocs=4,
                        progress=lambda frac, msg: ..., log=print, cancelled=lambda: False, timeout_s=3600)
    result.files      # {"qe_bands.xml": path, "qe_bands.in": ..., "qe_scf.out": ..., "qe_projwfc_up": ...}
    result.summary    # Fermi energy, bands, k-points, gap along the path, time per step, QE version, warnings

A recipe with a ``relax`` field first relaxes the atoms (pw.x 'relax', BFGS, the cell fixed; some atoms may be held
fixed); the SCF, bands and DOS inputs are then written again with the relaxed positions, which are in
result.summary["relax"] (steps, energies, forces, the displacement of each atom) and in qe_relaxed.yaml (the recipe
with the relaxed structure, without the relaxation).

A recipe with a ``dos`` field adds two steps after the projections: pw.x nscf on a uniform k-mesh and projwfc.x on it;
their density of states (total, per element and orbital) is read into qe_dos.json (result.files["qe_dos.json"]).

The work folder afterwards holds the three inputs, the program outputs and SKFitter's files; the scratch data of
pw.x (wavefunctions, <outdir>) and the copied pseudopotentials are removed unless keep_scratch=True.
Cancelling or running out of time first asks the programs to stop (a <prefix>.EXIT file, which pw.x checks), then
stops the process group; a stopped SCF's charge density is kept as qe_density.zip. A recipe with `convergence` (the
convergence ladder, prayoga_dft.qe_ladder) has a stalled SCF stopped the same way and accepted at the tightest
looser level its last iterations meet (summary["scf_convergence"], a warning). No Qt, no pymatgen; verify_with_skfitter() (optional) loads the result as SKFitter does.

Command line (e.g. in WSL with Quantum ESPRESSO installed):
    python -m prayoga_dft.qe_run graphene_quick --library ~/qe/pseudo ~/qe_2d/pseudo --out ~/qe_runs/graphene_quick --np 4
"""
from __future__ import annotations

import argparse
import copy
import glob
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Mapping, Callable, Optional

import numpy as np

import prayoga_dft.qe as Q
import prayoga_dft.qe_ladder as LADDER

HARTREE_EV = 27.211386245988
RY_EV = HARTREE_EV / 2
RELAX_STEP = ("relax", "pw.x", Q.RELAX_INPUT, "relax.out")                 # with the recipe's relax field, first
RELAXED_FILE = "qe_relaxed.yaml"            # the recipe with the relaxed positions (and without the relaxation)
STEPS = (("scf", "pw.x", "scf.in", "qe_scf.out"),
         ("bands", "pw.x", "qe_bands.in", "bands.out"),
         ("projwfc", "projwfc.x", "projwfc.in", "projwfc.out"))
MOMENTS_STEP = ("moments", "projwfc.x", "moments_projwfc.in", "moments_projwfc.out")   # spin-polarised defects (D-2)
MOMENTS_FILPROJ = "qe_momproj"             # its projections and DOS files (removed after the run)
MOMENTS_FILPDOS = "qe_mompdos"
POTENTIAL_STEP = ("potential", "pp.x", "potential_pp.in", "potential_pp.out")   # slabs (D-4): the work function
POTENTIAL_FILE = "qe_potential.json"       # the planar average of the potential and the vacuum levels
POTENTIAL_CUBE = "qe_potential.cube"       # pp.x's files (removed after reading)
POTENTIAL_FILPLOT = "qe_potential.filplot"
# spin texture (recipe field spin_texture): bands.x with lsigma(1:3) right after the pw.x bands run - before the DOS
# nscf, which writes its own wavefunctions over the bands run's in the scratch folder
SPIN_STEP = ("spin", "bands.x", "spin_bands.in", "spin_bands.out")
SPIN_FILBAND = "qe_spin"                   # bands.x's files: qe_spin (energies), qe_spin.1-3 (<sigma_x,y,z>), qe_spin.gnu
SPIN_FILE = "qe_spin_texture.json"         # the texture read from them (prayoga_dft.qe_results.spin_texture)
SPIN_RAW = ("qe_spin.1", "qe_spin.2", "qe_spin.3")
# phonons by DFPT (recipe field phonons, P3): ph.x right after the SCF - it needs the SCF's wavefunctions, which the
# bands run overwrites - then q2r.x and matdyn.x (the dispersion along the path; the phonon DOS with phonons.dos)
PH_STEPS = (("phonons", "ph.x", "ph.in", "ph.out"),)
PH_FINAL_STEPS = (("q2r", "q2r.x", "q2r.in", "q2r.out"), ("matdyn", "matdyn.x", "matdyn.in", "matdyn.out"))
PH_DOS_STEP = ("matdyn_dos", "matdyn.x", "matdyn_dos.in", "matdyn_dos.out")
PH_FILE = "qe_phonons.json"               # = qe_phonons.RESULT_FILE
PH_DYN_ZIP = "qe_ph_dyn.zip"              # = qe_phonons.DYN_ZIP: a part's dynamical matrices
PH_RAW = (".freq", ".freq.gp", ".phdos")  # matdyn.x's files <prefix><ext>, kept as "matdyn<ext>" in the result
DOS_STEPS = (("dos", "pw.x", "dos_nscf.in", "dos_nscf.out"),               # with the recipe's dos field
             ("dos_projwfc", "projwfc.x", "dos_projwfc.in", "dos_projwfc.out"))
STEP_NAMES = {"relax": "relaxation of the atoms (pw.x relax)", "scf": "self-consistent run (pw.x)", "bands": "bands along the k-path (pw.x)",
              "projwfc": "orbital projections (projwfc.x)", "dos": "density of states: k-mesh (pw.x nscf)",
              "dos_projwfc": "density of states (projwfc.x)",
              "moments": "moments per atom (projwfc.x on the SCF)",
              "potential": "electrostatic potential (pp.x): the work function",
              "spin": "spin texture (bands.x lsigma)",
              "phonons": "phonons (ph.x, DFPT)", "q2r": "force constants (q2r.x)",
              "matdyn": "phonon dispersion (matdyn.x)", "matdyn_dos": "phonon density of states (matdyn.x)"}
DEFECT_FILE = "qe_defect_states.json"      # a defect supercell's states: levels, localisation, moments (D-2)
DOS_FILE = "qe_dos.json"                   # the density of states read from projwfc.x's files (prayoga_dft.qe_results)
PDOS_DIR = "qe_pdos"                      # projwfc.x's density-of-states files, kept with keep_pdos=True
OUTDIR = "./qe_scratch"                    # pw.x's scratch data (removed after the run unless keep_scratch)
PSEUDO_DIR = "./qe_pseudo"                 # the job's copies of its pseudopotentials (removed likewise)
FILPROJ = "qe_proj"
DENSITY_FILE = "qe_density.zip"            # keep_density: <prefix>.save without the wavefunctions


def save_density(workdir: str, prefix: str) -> Optional[str]:
    """Zip <outdir>/<prefix>.save without its wavefunctions (wfc*.dat) into <workdir>/qe_density.zip, the files inside
    under '<prefix>.save/'. None when there is no charge density (the run did not get that far)."""
    import zipfile
    save = os.path.join(workdir, OUTDIR[2:], prefix + ".save")
    if not os.path.isfile(os.path.join(save, "charge-density.dat")) and \
            not os.path.isfile(os.path.join(save, "charge-density.hdf5")):
        return None
    out = os.path.join(workdir, DENSITY_FILE)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(os.listdir(save)):
            path = os.path.join(save, name)
            if os.path.isfile(path) and not re.match(r"wfc(up|dw)?\d+\.(dat|hdf5)$|atomic_proj\.xml$", name):
                z.write(path, f"{prefix}.save/{name}")
    return out


def density_prefix(zip_path: str) -> str:
    """The prefix a qe_density.zip was made with (its one '<prefix>.save/' folder)."""
    import zipfile
    with zipfile.ZipFile(zip_path) as z:
        tops = {n.split("/", 1)[0] for n in z.namelist()}
    if len(tops) != 1 or not next(iter(tops)).endswith(".save"):
        raise ValueError("not a charge-density archive of a Quantum ESPRESSO run")
    return next(iter(tops))[:-len(".save")]


def restore_density(zip_path: str, workdir: str, *, log: Optional[Callable] = None, pw=None) -> str:
    """Unpack a qe_density.zip into <workdir>/qe_scratch (pw.x's outdir of the runner); the prefix it was made with.
    The density is converted to the format the local pw.x reads (charge-density.dat without HDF5, .hdf5 with it;
    prayoga_dft.qe_density), so a density from a QE built the other way still works; qe_density.DensityFormatError
    (a ValueError, with what to do) when it cannot be."""
    import zipfile
    from prayoga_dft import qe_density as QD
    dest = os.path.join(workdir, OUTDIR[2:])
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        tops = {n.split("/", 1)[0] for n in names}
        if len(tops) != 1 or not next(iter(tops)).endswith(".save") or any(".." in n or n.startswith("/") for n in names):
            raise ValueError("not a charge-density archive of a Quantum ESPRESSO run")
        z.extractall(dest)
    prefix = next(iter(tops))[:-len(".save")]
    QD.match_local(os.path.join(dest, prefix + ".save"), pw=pw, log=log)
    return prefix


DENSITY_READ = "The initial density is read from file"   # pw.x 7.x, an SCF with startingpot = 'file'
SCF_MODES = ("reuse", "continue")         # a run from an earlier SCF: its density as it is, or the SCF run again from it
_STARTINGPOT = re.compile(r"^\s*startingpot\s*=.*\n", re.M | re.I)


_STARTING_CHARGE = re.compile(r"^\s*starting_charge\(\d+\)\s*=.*\n", re.M | re.I)


def start_from_density(scf_in: str) -> str:
    """An SCF input that starts from the charge density in its outdir (pw.x startingpot = 'file'): any startingpot of
    the recipe's replaced, the starting charges (for atomic charges only) left out."""
    text = _STARTING_CHARGE.sub("", _STARTINGPOT.sub("", scf_in))
    m = re.search(r"^&ELECTRONS[^\n]*\n", text, re.M | re.I)
    if not m:
        raise ValueError("the SCF input has no &ELECTRONS namelist")
    return text[:m.end()] + "  startingpot = 'file'\n" + text[m.end():]


def density_readable(zip_path: str, pw=None) -> Optional[str]:
    """Before a run that starts from an earlier SCF: None when the local QE can read (or convert) the density in
    ``zip_path``, else the message for the user (no conversion possible here: h5py missing)."""
    from prayoga_dft import qe_density as QD
    have, want = QD.zip_format(zip_path), QD.local_format(pw)
    if have is None or want is None or have == want:
        return None
    try:
        QD._h5py()
    except QD.DensityFormatError as exc:
        return QD.refusal(have, want, str(exc))
    return None


def _ours(name: str, prefix: str) -> bool:
    """Files and folders a run writes (a work folder holding anything else is refused)."""
    return (name in Q.INPUT_FILES or name in Q.DOS_INPUT_FILES or name in Q.SKFITTER_FILES
            or name in ("qe_projwfc_down", "qe_run.json", DOS_FILE, DENSITY_FILE, "qe_scratch", "qe_pseudo", PDOS_DIR,
                        "CRASH", Q.RELAX_INPUT, RELAXED_FILE, DEFECT_FILE, SPIN_FILE, SPIN_STEP[2], SPIN_FILBAND,
                        SPIN_FILBAND + ".gnu", PH_FILE, PH_DYN_ZIP, PH_STEPS[0][2], PH_FINAL_STEPS[0][2],
                        PH_FINAL_STEPS[1][2], PH_DOS_STEP[2], "_ph0") + SPIN_RAW
            or name.startswith("matdyn.")
            or name.startswith((MOMENTS_FILPROJ + ".", MOMENTS_FILPDOS + "."))
            or name.endswith((".out", ".out.err"))
            or name.startswith((FILPROJ + ".", prefix + ".", Q.DOS_FILPDOS + ".", "qe_dosproj.")))


class Cancelled(Exception):
    """The run was cancelled (cancelled() returned True)."""


class QERunError(RuntimeError):
    """A step failed: .step, .reason (one line for the user), .hint (what to change), .tail (last output lines)."""

    def __init__(self, step: str, reason: str, hint: str = "", tail: str = ""):
        self.step, self.reason, self.hint, self.tail = step, reason, hint, tail
        super().__init__(f"{STEP_NAMES.get(step, step)}: {reason}" + (f" - {hint}" if hint else ""))

    def to_dict(self) -> dict:
        return {"step": self.step, "reason": self.reason, "hint": self.hint, "tail": self.tail}


@dataclass
class RunResult:
    workdir: str
    files: dict
    summary: dict
    issues: list = field(default_factory=list)


# ================================================================================================ errors
# Open MPI's report when one process of a running program called MPI_Abort (Quantum ESPRESSO's error routine does,
# on the process that hit the error): the program started - this is not an MPI start-up problem
ABORTED = r"MPI_ABORT|calling \"?abort\"?|MPI_Abort was invoked"

_HINTS = (
    (r"buffer overflow detected", "a known fault of Ubuntu's own quantum-espresso package (apt): install Quantum "
                                  "ESPRESSO from conda-forge"),
    (r"cholesky|S matrix not positive definite|problems computing cholesky",
     "the diagonalisation failed: try extra.electrons.diagonalization = 'cg', a smaller mixing_beta, or check for "
     "atoms that are too close"),
    (r"convergence NOT achieved", "the SCF did not converge: lower electrons.mixing_beta (e.g. 0.1), raise "
                                  "extra.electrons.electron_maxstep, or use more smearing for a metal"),
    (r"not enough memory|cannot allocate|allocation failed|out of memory|oom-kill",
     "out of memory: fewer k-points, a lower cutoff, fewer bands, or more memory"),
    (r"file .* not found|error reading pseudo|readpp", "a pseudopotential file could not be read"),
    (r"too many bands are not converged", "the diagonalisation did not converge: try extra.electrons.diagonalization "
                                          "= 'cg' (the server tries it by itself once), or fewer empty bands"),
    (r"nbnd.*too (large|many)|too many bands for", "too many bands for the basis: lower nbnd"),
    (r"wrong number of electrons|tot_magnetization", "occupations and the number of electrons do not fit: use "
                                                    "smearing or set tot_magnetization"),
    (ABORTED, "one pw.x process stopped with an error of Quantum ESPRESSO and MPI stopped the others (the message "
              "is in that process's CRASH file, not in the output): most often the diagonalisation (try "
              "extra.electrons.diagonalization = 'cg'), an ecutrho too low for PAW files (8-12 x ecutwfc), or an SCF "
              "converged too loosely (conv_thr 1e-8 or tighter) before the bands run"),
    (r"mpirun was unable|\bORTE\b|\bPRTE\b|prterun|not enough slots",
     "MPI could not start the processes: use fewer processes (nprocs)"),
)


def qe_error_message(text: str) -> str:
    """The message of pw.x's error box ('%%%%... Error in routine X (n): message %%%%...'), else ''. Quantum
    ESPRESSO's other boxes - citation requests and news (vdW-DF: "Please cite ...", "vdW-DF NEWS"), whose every line
    is framed by '%' - are not errors and are skipped; a box naming "Error in routine" wins over any other."""
    other = ""
    for m in re.finditer(r"%{20,}[ \t]*\n(.*?)\n[ \t]*%{20,}", text, flags=re.S):
        lines = [ln.strip() for ln in m.group(1).splitlines() if ln.strip()]
        if not lines:
            continue
        if any("Error in routine" in ln for ln in lines):
            return " ".join(ln.strip("% ").strip() for ln in lines if ln.strip("% ").strip())
        if all(ln.startswith("%") for ln in lines):        # a framed citation / information box
            continue
        other = other or " ".join(lines)
    return other


# ================================================================================================ memory
# What a pw.x run needs beyond Quantum ESPRESSO's own estimate ("Estimated total dynamical RAM > X", a lower bound of
# its arrays): every MPI process also holds the program, MPI's buffers, FFT plans and tables. Measured on the 292-atom
# twisted bilayer (22 Nov 2026, 24 processes, PAW, vdW-DF): "1401 MiB given to the printing process from OS" against
# 655 MB of QE's own per-process arrays - about 750 MB per process more. A small cell's processes need far less, so
# the allowance is scaled with the arrays (prayoga_dft.qe.process_overhead_mb: 150 MB + 1.05 x QE's per-process
# arrays, at most 750 MB; graphene on 2 processes ~200 MB each). The guard stops a run only when even a third of that
# is more than the memory there is, and warns above the full amount.
MPI_PROCESS_OVERHEAD_MB = 750.0            # the most (the measured value); process_overhead() for a run
GUARD_OVERHEAD_MB = 250.0
GUARD_SHARE = 1 / 3                         # the stop's share of the allowance
OOM_KILLED = r"exited on signal 9|signal 9 \(Killed\)|\bKilled\b|oom-kill|Out of memory: Killed"

_DIAG_NAMES = {"david": "Davidson", "cg": "conjugate gradients (cg)", "ppcg": "PPCG", "paro": "ParO",
               "rmm-davidson": "RMM-DIIS with Davidson"}


def _size_mb(value: str, unit: str) -> float:
    return float(value) * {"GB": 1024.0, "MB": 1.0, "KB": 1 / 1024.0}.get(unit.upper(), 1.0)


def qe_memory_report(text: str) -> dict:
    """What pw.x printed about memory: {nprocs, estimate_total_mb (its "Estimated total dynamical RAM", a lower
    bound), estimate_max_per_process_mb, estimate_static_per_process_mb, available_start_mb (on the node, when it
    started), available_last_mb (its last real-time report), from_os_mb (per process, last report),
    diagonalization (david | cg | ppcg | paro | rmm-davidson), augmentation (PAW / ultrasoft files: augmentation
    charges on the dense grid), augmentation_mb (QE's "addusdens" per process), iteration (the last SCF iteration
    started), killed (a process killed by signal 9)}. Missing values are None."""
    def last(pat, conv=float):
        found = re.findall(pat, text)
        return conv(found[-1]) if found else None

    rep = {"nprocs": last(r"running on\s+(\d+)\s+processors", int) or (1 if "Serial version" in text else None)}
    for key, pat in (("estimate_total_mb", r"Estimated total dynamical RAM\s*>\s*([0-9.]+)\s*([KMG]B)"),
                     ("estimate_max_per_process_mb", r"Estimated max dynamical RAM per process\s*>\s*([0-9.]+)\s*([KMG]B)"),
                     ("estimate_static_per_process_mb",
                      r"Estimated static dynamical RAM per process\s*>\s*([0-9.]+)\s*([KMG]B)"),
                     ("augmentation_mb", r"Dynamical RAM for\s+addusdens:\s*([0-9.]+)\s*([KMG]B)")):
        found = re.findall(pat, text)
        rep[key] = _size_mb(*found[-1]) if found else None
    rep["available_start_mb"] = last(r"(\d+)\s*MiB available memory on the printing compute node when the environment starts")
    rep["available_last_mb"] = last(r"(\d+)\s*MiB available memory on the node where the printing process lives")
    rep["from_os_mb"] = last(r"(\d+)\s*MiB given to the printing process from OS")
    diag = None
    for pat, name in ((r"Davidson diagonalization", "david"), (r"CG style diagonalization", "cg"),
                      (r"PPCG style diagonalization", "ppcg"), (r"ParO style diagonalization", "paro"),
                      (r"RMM-DIIS", "rmm-davidson")):
        if re.search(pat, text):
            diag = name
    rep["diagonalization"] = diag
    rep["augmentation"] = bool(re.search(r"Pseudo is (Projector augmented-wave|Ultrasoft)", text))
    rep["iteration"] = last(r"iteration #\s*(\d+)", int)
    rep["killed"] = bool(re.search(OOM_KILLED, text))
    return rep


def container_memory_limit_mb() -> Optional[float]:
    """This container's memory limit (cgroup v2 memory.max, v1 memory.limit_in_bytes), None without one."""
    for path in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            with open(path, "r", encoding="ascii") as fh:
                v = fh.read().strip()
        except OSError:
            continue
        if v and v != "max":
            try:
                b = int(v)
            except ValueError:
                continue
            if b < 1 << 60:                                 # cgroup v1's "no limit" is a huge number
                return b / 2 ** 20
    return None


def _read_text(path: str) -> Optional[str]:
    try:
        with open(path, "r", encoding="ascii", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def machine_memory() -> dict:
    """The memory this process sees (MB; None where unknown): ``available_mb`` - /proc/meminfo's MemAvailable (free
    memory plus what the page cache can give back; inside a container without a limit, the host's); ``cgroup_max_mb``
    - the container's limit (cgroup v2 memory.max, v1 memory.limit_in_bytes; None for "max"); ``cgroup_used_mb`` - its
    use now (memory.current / memory.usage_in_bytes); ``cgroup_free_mb`` - the limit less that use."""
    out = {"available_mb": None, "cgroup_max_mb": container_memory_limit_mb(), "cgroup_used_mb": None,
           "cgroup_free_mb": None}
    m = re.search(r"^MemAvailable:\s+(\d+)\s*kB", _read_text("/proc/meminfo") or "", re.M)
    if m:
        out["available_mb"] = round(int(m.group(1)) / 1024, 1)
    for path in ("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory/memory.usage_in_bytes"):
        v = (_read_text(path) or "").strip()
        if v.isdigit():
            out["cgroup_used_mb"] = round(int(v) / 2 ** 20, 1)
            break
    if out["cgroup_max_mb"] and out["cgroup_used_mb"] is not None:
        out["cgroup_free_mb"] = round(out["cgroup_max_mb"] - out["cgroup_used_mb"], 1)
    return out


def memory_figures(machine: Optional[Mapping], rep: Optional[Mapping] = None) -> str:
    """One log line with every figure the guard could use (MB as GB)."""
    def gb(v):
        return "unknown" if v is None else f"{v / 1024:.1f} GB"
    m = machine or {}
    line = (f"memory: MemAvailable {gb(m.get('available_mb'))} (/proc/meminfo), container limit "
            f"{gb(m.get('cgroup_max_mb')) if m.get('cgroup_max_mb') else 'none'} (cgroup), container use "
            f"{gb(m.get('cgroup_used_mb'))}")
    if rep and rep.get("available_start_mb"):
        line += f"; pw.x reported {gb(rep['available_start_mb'])} available when it started"
    return line


def memory_budget_mb(rep: Mapping, limit_mb: Optional[float], machine: Optional[Mapping] = None,
                     limit_name: str = "QE_MEMORY") -> tuple:
    """(memory a run can use (MB), what sets it): the smallest of the Quantum ESPRESSO worker's limit, what is left
    of the container's cgroup limit, and the memory available on the machine - /proc/meminfo's MemAvailable read by
    the runner (``machine``, machine_memory()) when known, else the figure pw.x printed when it started (which can
    count the page cache as used - QE 7.5's c_getMemAvail is sysinfo's freeram + bufferram: a CI runner just after an
    image build showed 0.4 GB of 16 GB); (None, "") when none."""
    m = machine or {}
    opts = []
    if limit_mb:
        opts.append((float(limit_mb), f"the Quantum ESPRESSO worker's limit ({limit_mb / 1024:.1f} GB, {limit_name})"))
    if m.get("cgroup_free_mb") is not None and m.get("cgroup_max_mb") and m["cgroup_max_mb"] != limit_mb:
        opts.append((float(m["cgroup_free_mb"]), f"what is left of the container's memory limit "
                                                 f"({m['cgroup_free_mb'] / 1024:.1f} GB)"))
    if m.get("available_mb"):
        opts.append((float(m["available_mb"]), f"the memory available on the machine ({m['available_mb'] / 1024:.1f} "
                                               "GB, MemAvailable)"))
    elif rep.get("available_start_mb"):
        opts.append((float(rep["available_start_mb"]), f"the memory available on the machine when pw.x started "
                                                       f"({rep['available_start_mb'] / 1024:.1f} GB)"))
    return min(opts) if opts else (None, "")


def process_overhead(rep: Mapping) -> float:
    """A pw.x process's own memory besides QE's arrays (MB), scaled with its arrays (prayoga_dft.qe.process_overhead_mb):
    pw.x's static per-process estimate, else its max per process, else its total / processes."""
    n = int(rep.get("nprocs") or 1)
    per = rep.get("estimate_static_per_process_mb") or rep.get("estimate_max_per_process_mb")
    if per is None and rep.get("estimate_total_mb"):
        per = float(rep["estimate_total_mb"]) / n
    return Q.process_overhead_mb(per)


def memory_need_mb(rep: Mapping, overhead_mb: Optional[float] = None) -> Optional[float]:
    """QE's own total estimate plus the per-process overhead x processes (``overhead_mb``, default process_overhead)."""
    if not rep.get("estimate_total_mb"):
        return None
    if overhead_mb is None:
        overhead_mb = process_overhead(rep)
    return float(rep["estimate_total_mb"]) + overhead_mb * int(rep.get("nprocs") or 1)


def memory_check(rep: Mapping, limit_mb: Optional[float], machine: Optional[Mapping] = None,
                 limit_name: str = "QE_MEMORY") -> dict:
    """The memory guard's verdict on a pw.x start-up (qe_memory_report): stop when pw.x's own estimate plus a third
    of the per-process allowance (process_overhead) is more than the budget (memory_budget_mb), warn when its estimate
    plus the whole allowance is. {stop, warn, need_mb, need_low_mb, budget_mb, overhead_mb, message}."""
    budget, why = memory_budget_mb(rep, limit_mb, machine, limit_name)
    over = process_overhead(rep) if rep.get("estimate_total_mb") else None
    need = memory_need_mb(rep, over)
    low = memory_need_mb(rep, over * GUARD_SHARE) if over is not None else None
    out = {"stop": False, "warn": False, "need_mb": need, "need_low_mb": low, "budget_mb": budget,
           "overhead_mb": round(over, 1) if over is not None else None, "message": ""}
    if not budget or need is None:
        return out
    n = int(rep.get("nprocs") or 1)
    est = float(rep["estimate_total_mb"])
    if low > budget:
        out["stop"] = True
        out["message"] = (f"pw.x's own estimate is {est / 1024:.1f} GB on {n} processes (at least; about "
                          f"{need / 1024:.1f} GB with each process's own memory), more than {why}")
    elif need > budget:
        out["warn"] = True
        out["message"] = (f"memory may run short: pw.x estimates {est / 1024:.1f} GB on {n} processes, about "
                          f"{need / 1024:.1f} GB with each process's own memory, near or above {why}")
    return out


def memory_advice(rep: Mapping, diag: Optional[str] = None, nprocs: Optional[int] = None) -> str:
    """What to change when a pw.x run does not fit its memory, from what it printed (qe_memory_report)."""
    n = nprocs or rep.get("nprocs")
    d = diag or rep.get("diagonalization") or "david"
    tips = []
    aug, per = rep.get("augmentation_mb"), rep.get("estimate_max_per_process_mb")
    if rep.get("augmentation") and aug and per and aug > 0.4 * per:
        tips.append(f"real-space augmentation (extra.electrons.tqr = true): with PAW / ultrasoft files pw.x builds the "
                    f"augmentation charges on the dense grid ({aug:.0f} MB per process here, growing with atoms x "
                    "grid); tqr avoids that array")
    if d in ("david", "rmm-davidson"):
        tips.append("a diagonaliser with a smaller work space: extra.electrons.diagonalization = 'ppcg' or 'paro' "
                    "(or 'cg', slowest) instead of Davidson, or diago_david_ndim = 2")
    if n and n > 1:
        tips.append(f"fewer MPI processes than {n} (QE_NPROCS): each process carries its own copy of the program, "
                    f"MPI buffers and tables (~{process_overhead(rep) / 1024:.2f} GB each here; up to "
                    f"{MPI_PROCESS_OVERHEAD_MB / 1024:.2f} GB, measured on a 292-atom cell)")
    tips.append("a lower ecutrho, fewer bands (nbnd) or fewer k-points")
    tips.append("more memory for the Quantum ESPRESSO worker: QE_MEMORY in deploy/.env (WORKER_MEMORY is the other "
                "worker's), at most a few GB below the Docker / WSL memory")
    return "out of memory - to lower it: " + "; ".join(tips)


def memory_story(rep: Mapping, limit_mb: Optional[float]) -> str:
    """One line on the run's memory: processes, diagonaliser, QE's estimate, what was available."""
    bits = []
    if rep.get("nprocs"):
        bits.append(f"{rep['nprocs']} MPI processes")
    if rep.get("diagonalization"):
        bits.append(_DIAG_NAMES.get(rep["diagonalization"], rep["diagonalization"]))
    if rep.get("estimate_total_mb"):
        need = memory_need_mb(rep)
        bits.append(f"pw.x's own estimate {rep['estimate_total_mb'] / 1024:.1f} GB in total (at least; "
                    f"{(rep.get('estimate_max_per_process_mb') or 0) / 1024:.2f} GB per process), about "
                    f"{need / 1024:.0f} GB with the processes' own memory")
    budget, why = memory_budget_mb(rep, limit_mb)
    if budget:
        bits.append(f"{why.split(' (')[0]}: {budget / 1024:.1f} GB")
    if rep.get("iteration"):
        bits.append(f"stopped in SCF iteration {rep['iteration']}")
    return "; ".join(bits)


def explain(text: str) -> str:
    started = program_started(text)
    if started and re.search(OOM_KILLED, text):              # a process killed by the system: memory, not MPI
        return memory_advice(qe_memory_report(text))
    for pat, hint in _HINTS:
        if started and pat.startswith(r"mpirun was unable"):  # mpirun's report of a process that died later: not a
            continue                                           # start-up problem
        if re.search(pat, text, flags=re.I):
            if pat == r"convergence NOT achieved":
                return scf_convergence_hint(text) or hint
            return hint
    return ""


NEARLY_FACTOR = 10.0           # an SCF stopped within this factor of conv_thr, still improving, is "nearly converged"


def scf_convergence(text: str) -> dict:
    """pw.x's SCF history in an output: {"accuracy": [estimated scf accuracy (Ry) per iteration], "conv_thr",
    "iterations" (where it stopped, if it did not converge), "trend": "falling" | "stalled" | "oscillating" | None}."""
    acc = [float(x.replace("D", "E").replace("d", "e"))
           for x in re.findall(r"estimated scf accuracy\s*<\s*([-+0-9.eEdD]+)", text)]
    acc = [a for a in acc if a > 0]
    m = re.search(r"convergence threshold\s*=\s*([-+0-9.eEdD]+)", text)
    conv = float(m.group(1).replace("D", "E").replace("d", "e")) if m else None
    n = re.search(r"convergence NOT achieved after\s+(\d+)\s+iterations", text)
    trend = None
    if len(acc) >= 6:
        last, prev = acc[-1], acc[-6:-1]
        if last <= min(prev) and last < 0.5 * max(prev):
            trend = "falling"
        else:
            ups = sum(b > a for a, b in zip(acc[-9:-1], acc[-8:]))      # rises among the last 8 steps
            trend = "oscillating" if ups >= 3 else "stalled"
    return {"accuracy": acc, "conv_thr": conv, "iterations": int(n.group(1)) if n else None, "trend": trend}


def scf_convergence_hint(text: str) -> str:
    """The advice for an SCF that stopped unconverged, from where its estimated accuracy ended and how it got there:
    nearly converged and still improving -> more iterations (or a restart); oscillating or stalled -> the mixing."""
    h = scf_convergence(text)
    acc, conv = h["accuracy"], h["conv_thr"]
    if not acc or not conv or h["trend"] is None:
        return ""
    steps = f" after {h['iterations']} iterations" if h["iterations"] else ""
    where = f"estimated accuracy {acc[-1]:.2g} Ry against conv_thr {conv:.2g} Ry{steps}"
    if h["trend"] == "falling" and acc[-1] <= NEARLY_FACTOR * conv:
        return (f"the SCF is nearly converged ({where}, still falling): raise extra.electrons.electron_maxstep or "
                "restart from the saved density")
    if h["trend"] == "falling":
        return (f"the SCF was still converging, slowly ({where}): raise extra.electrons.electron_maxstep; a smaller "
                "electrons.mixing_beta (e.g. 0.1) or, for a metal, more smearing may speed it up")
    return (f"the SCF {'oscillates' if h['trend'] == 'oscillating' else 'stalled'} ({where}): lower "
            "electrons.mixing_beta (e.g. 0.1), use more smearing for a metal, or try extra.electrons.mixing_mode = "
            "'local-TF' for an inhomogeneous cell (surfaces, defects)")


LADDER_MORE = ("or, if it was still improving, more iterations (convergence.max_iterations, a longer convergence.stall "
               "window) or a looser level (convergence.accept)")


def ladder_failure_hint(text: str) -> str:
    """The advice when the convergence ladder accepted no level. The mixing first (in a stack test, mixing_beta 0.2 -> 0.1
    lowered a magnetic run's floor ~25 x); the iterations are convergence.max_iterations - the recipe check refuses
    extra.electrons.electron_maxstep with `convergence`, so the plain SCF advice must not name it."""
    hint = (scf_convergence_hint(text) or explain("convergence NOT achieved")).replace(
        "extra.electrons.electron_maxstep", "convergence.max_iterations")
    return hint if "convergence.max_iterations" in hint else f"{hint}; {LADDER_MORE}"


def _crash_text(workdir: str) -> str:
    """Quantum ESPRESSO's CRASH file(s) - in the work folder, or where a process wrote it (the scratch folder)."""
    texts = [_read(os.path.join(d, "CRASH")) for d in (workdir, os.path.join(workdir, OUTDIR[2:]))]
    return "\n".join(t for t in texts if t)


def _tail(path: str, n: int = 25) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return "\n".join(fh.read().replace("\x00", "").splitlines()[-n:])
    except OSError:
        return ""


def _read(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read().replace("\x00", "")
    except OSError:
        return ""


# ================================================================================================ progress
class _Watch:
    """Reads a program's output as it grows and turns it into (fraction of the step, message)."""

    def __init__(self, path: str, step: str, conv_thr: float, relax_steps: int = 10, force_thr: float = 1e-3):
        self.path, self.step, self.conv = path, step, conv_thr
        self.relax_steps, self.force_thr = max(1, int(relax_steps or 10)), force_thr
        self.bfgs = 0
        self.force = None
        self.pos = 0
        self.buf = ""
        self.iter = 0
        self.acc0 = None
        self.acc = None
        self.acc_iter = 0                        # the iteration that accuracy belongs to (the progress message)
        self.accs = []
        self.nks = None
        self.kpt = 0
        self.memory_text = ""                    # pw.x's start-up lines about memory (qe_memory_report reads them)
        self.ph_total = 0                        # ph.x: the perturbations of the run (progress); qpts / reps counted
        self.qpts = 0
        self.reps = 0

    def update(self) -> tuple:
        try:
            with open(self.path, "r", encoding="utf-8", errors="replace") as fh:
                fh.seek(self.pos)
                new = fh.read()
                self.pos = fh.tell()
        except OSError:
            new = ""
        if new:
            text = self.buf + new
            cut = text.rfind("\n")
            lines, self.buf = (text[:cut], text[cut + 1:]) if cut >= 0 else ("", text)
            if self.iter == 0:                   # before the first SCF iteration: processes, memory estimate
                self.memory_text += "\n".join(ln for ln in lines.splitlines()
                                              if re.search(r"running on|available memory|dynamical RAM|Pseudo is",
                                                           ln))
                self.memory_text += "\n"
            for m in re.finditer(r"number of k points=\s*(\d+)", lines):
                self.nks = int(m.group(1))
            # in the order printed: the accuracy belongs to the iteration whose header came before it (a chunk may
            # end with the next iteration's header, which must not relabel the last accuracy)
            for m in re.finditer(r"iteration #\s*(\d+)|estimated scf accuracy\s*<\s*([-+0-9.eEdD]+)", lines):
                if m.group(1) is not None:
                    self.iter = int(m.group(1))
                    continue
                a = float(m.group(2).replace("D", "E").replace("d", "e"))
                if a > 0:
                    self.acc = a
                    self.acc_iter = self.iter
                    self.accs.append(a)                  # the SCF's history (the convergence ladder)
                    if self.acc0 is None:
                        self.acc0 = max(a, self.conv * 10)
            self.qpts += len(re.findall(r"Calculation of q\s*=", lines))
            self.reps += len(re.findall(r"Convergence has been achieved", lines))
            for m in re.finditer(r"Computing kpt #:\s*(\d+)", lines):
                self.kpt = int(m.group(1))
            for m in re.finditer(r"number of bfgs steps\s*=\s*(\d+)", lines):
                self.bfgs = int(m.group(1))
            for m in re.finditer(r"Total force\s*=\s*([0-9.]+(?:[eEdD][-+]?\d+)?)", lines):
                self.force = float(m.group(1).replace("D", "E").replace("d", "e"))
        if self.step == "relax":
            f = min(0.97, (self.bfgs + 0.5) / (self.relax_steps + 1))
            msg = f"relaxation: step {self.bfgs + 1}"
            if self.force is not None:
                msg += f", total force {self.force:.4f} Ry/bohr (each atom's below {self.force_thr:g})"
            elif self.acc is not None:
                msg += f", SCF accuracy {self.acc:.1e} Ry"
            return max(0.02, f), msg
        if self.step == "scf":
            if self.acc is None:
                return 0.02, "SCF: starting" + (f" ({self.nks} k-points)" if self.nks else "")
            span = math.log10(self.acc0) - math.log10(self.conv)
            f = (math.log10(self.acc0) - math.log10(max(self.acc, 1e-300))) / span if span > 0 else 0.0
            return min(0.98, max(0.05, f)), f"SCF iteration {self.acc_iter or self.iter}: accuracy {self.acc:.1e} Ry " \
                                            f"(target {self.conv:.0e})"
        if self.step == "phonons":
            if self.reps:
                total = max(self.ph_total or 0, self.reps)
                return min(0.99, max(0.02, self.reps / total)), \
                    f"phonons: q-point {max(1, self.qpts)}, perturbation {self.reps} of about {total}"
            return 0.02, "phonons: starting (ph.x)"
        if self.step == "bands":
            if self.nks and self.kpt:
                return min(0.99, max(0.02, self.kpt / self.nks)), f"bands: k-point {min(self.kpt, self.nks)} of {self.nks}"
            return 0.02, "bands: starting"
        return 0.5, "projections"


# ================================================================================================ running
def default_launcher(nprocs: int) -> list:
    """['mpirun', '-np', N] when more than one process is asked for and mpirun exists, else []."""
    if nprocs > 1 and shutil.which("mpirun"):
        return ["mpirun", "-np", str(nprocs)]
    return []


# Open MPI settings for containers and CI machines, used unless the environment sets them: more processes than
# detected slots (Open MPI 4: OMPI_MCA_rmaps_base_oversubscribe; Open MPI 5 starts processes through PRRTE, which
# reads PRTE_MCA_rmaps_default_mapping_policy instead), and running as root inside a container is allowed.
MPI_ENV = {
    "OMPI_MCA_rmaps_base_oversubscribe": "true",
    "PRTE_MCA_rmaps_default_mapping_policy": ":oversubscribe",
    "OMPI_ALLOW_RUN_AS_ROOT": "1",
    "OMPI_ALLOW_RUN_AS_ROOT_CONFIRM": "1",
}
_STARTED = re.compile(r"Program\s+\w+\s+v\.", re.I)          # the banner of pw.x / projwfc.x


def program_started(text: str) -> bool:
    """True if a Quantum ESPRESSO program printed its banner (so MPI did start it)."""
    return bool(_STARTED.search(text))


def mpi_message(text: str, n: int = 3) -> str:
    """The first meaningful lines of what mpirun printed when it could not start the processes."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not set(ln.strip()) <= set("-=*%")]
    return " ".join(lines[:n])[:400]


def _start(cmd, cwd, out, err, env):
    kw = {}
    if os.name == "posix":
        kw["start_new_session"] = True                     # its own process group: stop mpirun and its children
    else:                                                  # pragma: no cover - Windows
        kw["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    return subprocess.Popen(cmd, cwd=cwd, stdout=out, stderr=err, stdin=subprocess.DEVNULL, env=env, **kw)


def _stop(proc, grace_s: float):
    """Terminate the process group, then kill it."""
    if proc.poll() is not None:
        return
    try:
        if os.name == "posix":
            os.killpg(proc.pid, signal.SIGTERM)
        else:                                              # pragma: no cover
            proc.terminate()
        proc.wait(timeout=grace_s)
    except (subprocess.TimeoutExpired, ProcessLookupError, PermissionError):
        pass
    if proc.poll() is None:
        try:
            if os.name == "posix":
                os.killpg(proc.pid, signal.SIGKILL)
            else:                                          # pragma: no cover
                proc.kill()
        except (ProcessLookupError, PermissionError):
            pass
        proc.wait()


LIMITS_FILE = os.path.join("share", "doc", "prayoga", "qe-limits.json")   # beside bin/: server/Dockerfile writes it


def compiled_limits(pw_cmd=None) -> dict:
    """The QE build's compiled limits that server/Dockerfile records in <prefix>/share/doc/prayoga/qe-limits.json
    ({"natx": ..., "ntypx": ..., "npk": ..., "source": ...}; Modules/parameters.f90), found from pw.x (the command, or
    on PATH); {} without the file (a QE built elsewhere: qe.QE_NATX or PRAYOGA_QE_NATX is assumed)."""
    import shutil
    exe = (pw_cmd[-1] if isinstance(pw_cmd, (list, tuple)) and pw_cmd else pw_cmd) or shutil.which("pw.x")
    if not exe:
        return {}
    exe = shutil.which(exe) or exe
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(exe))), LIMITS_FILE)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}



def dos_failed_warning(why: str) -> str:
    """The warning of a run whose DOS projections failed (the step after the SCF, the bands and the band projections:
    those are kept, the run succeeds without the DOS). projwfc.x's "d_matrix: D_S ... not orthogonal" on the DOS
    k-mesh stopped hexagonal runs of Dec 2026: cells written as rounded ibrav 0 vectors, and a ferromagnetic
    hexagonal cell even as ibrav 4."""
    hint = (" A cell written as rounded ibrav 0 vectors is a known cause: write it with its ibrav (the Check warns)."
            if "d_matrix" in why or "not orthogonal" in why else "")
    return (f"density of states: projwfc.x on the DOS k-mesh failed ({why}); the run kept the SCF, the bands and "
            f"the band projections and has no DOS.{hint}")

def run_recipe(recipe, workdir: str, library, *, nprocs: int = 1, launcher: Optional[list] = None,
               programs: Optional[dict] = None, timeout_s: Optional[float] = None,
               progress: Optional[Callable] = None, log: Optional[Callable] = None,
               cancelled: Optional[Callable] = None, keep_scratch: bool = False, keep_pdos: bool = False,
               keep_density: bool = False, scf_from: Optional[dict] = None, scf_mode: str = "reuse",
               phonon_part: Optional[dict] = None, scf_only: bool = False,
               prefix: str = "pwscf",
               limits: Optional[dict] = None, env: Optional[dict] = None, poll_s: float = 0.5,
               stop_grace_s: float = 30.0, crash_grace_s: float = 15.0, stall_s: float = 1200.0,
               memory_limit_mb: Optional[float] = None, memory_guard: bool = True,
               memory_limit_name: str = "QE_MEMORY", pools="auto") -> RunResult:
    """Check the recipe, write the inputs into `workdir` and run the three steps. Raises prayoga_dft.qe.RecipeError
    (the recipe has errors), Cancelled, or QERunError (a step failed or the time ran out).

    library   a prayoga_dft.qe_library.PseudoLibrary (or anything with get(name) -> info with 'path')
    launcher  the MPI launcher ['mpirun', '-np', '4']; default: default_launcher(nprocs)
    programs  {'pw.x': [...], 'projwfc.x': [...]} commands (default: the names, found on PATH)
    keep_pdos keep projwfc.x's density-of-states files (total and per atom / orbital) in <workdir>/qe_pdos
    keep_density  zip pw.x's save folder without the wavefunctions (the charge density and data-file-schema.xml: what
              an nscf of the same structure needs, e.g. for Wannier90) into <workdir>/qe_density.zip
    scf_from  {"density_zip": a qe_density.zip of an earlier run, "scf_out": its qe_scf.out}: no relaxation and no
              SCF - the bands, projections and DOS run from that run's charge density (the recipe must describe the
              same SCF: structure, pseudopotentials, cutoffs, spin, U; the caller checks it); its prefix is used
    phonon_part  a part of a phonon job split by q-points (P3, decision D2): {"start_q", "last_q", "final": bool,
              "dyn_zip": the qe_ph_dyn.zip of the earlier parts (the final part)}. A part that is not the final one
              runs the SCF and ph.x on its q-points only and returns their dynamical matrices (qe_ph_dyn.zip); the
              final part adds the earlier ones, then q2r.x, matdyn.x and the rest of the run. None: the whole q-mesh in
              this run.
    scf_only  the SCF alone (no bands, projections or DOS) - a displaced supercell of a finite-displacement phonon
              job (P4): its forces (pw.x's, tprnfor) go to summary["forces_eV_A"], its energy to summary["energy_eV"]
    scf_mode  with scf_from: "reuse" (above) or "continue" - the SCF runs again, starting from that density
              (startingpot = 'file'): e.g. to tighten conv_thr, on another k-mesh or with more bands, or to finish an
              SCF that stopped unconverged; then everything a run does after its SCF (and keep_density keeps the new
              density). scf_out is not used then
    crash_grace_s  a program that wrote Quantum ESPRESSO's CRASH file but still runs (one MPI process stopped with an
              error, the others wait for it) is stopped after this long
    stall_s   a program whose output has not grown for this long - or 10 x its longest pause so far, or half the
              step's estimated time, if longer - is stopped as stalled
    memory_limit_mb  the memory the run may use (default: this container's cgroup limit, if any)
    memory_limit_name  the setting that sets that limit, for the guard's message (QE_MEMORY; the small QE worker's
              QE_SMALL_MEMORY)
    pools     k-point pools (-nk; with MPI only): "auto" (default) - each pw.x / ph.x step by its own k-points within
              the memory limit (prayoga_dft.qe.step_pools); {step: n}; or one number for every pw.x step (a displaced
              supercell's SCF: qe_phonopy.supercell_pools). The choice is in summary["pools"]
    memory_guard  stop a pw.x step right after its start-up when its own memory estimate plus a small per-process
              allowance (GUARD_OVERHEAD_MB) is more than the limit or than the memory available when it started -
              it would be killed later anyway - and warn when the estimate with the measured per-process overhead
              (MPI_PROCESS_OVERHEAD_MB) is (PRAYOGA_QE_MEMORY_GUARD=0 switches the stop off)
    """
    user_progress = progress or (lambda f, m: None)
    shown = [0.0]

    def progress(frac, msg):                                # never goes backwards
        shown[0] = max(shown[0], min(1.0, frac))
        user_progress(shown[0], msg)
    log = log or (lambda s: None)
    cancelled = cancelled or (lambda: False)
    t_start = time.monotonic()
    deadline = t_start + timeout_s if timeout_s else None

    built = compiled_limits((programs or {}).get("pw.x"))
    if built.get("natx"):                                   # the QE build's own natx: the HUBBARD card's limit
        limits = dict(limits or {})
        limits["qe_natx"] = min(int(limits.get("qe_natx") or built["natx"]), int(built["natx"]))
    issues = Q.check_recipe(recipe, pseudos=library, limits=limits)
    if Q.errors(issues):
        raise Q.RecipeError(issues)
    for i in issues:
        if i.level == "warning":
            log(f"[recipe] warning: {i.where}: {i.message}")
    norm, _ = Q.normalize(recipe)
    phonons = bool(norm.get("phonons"))
    part = dict(phonon_part or {})
    final = part.get("final", True)
    if part and not phonons:
        raise ValueError("phonon_part without a phonons block in the recipe")
    if scf_only and (phonons or norm.get("relax") or scf_from):
        raise ValueError("scf_only: an SCF on its own - no phonons, relaxation or earlier SCF")
    if scf_mode not in SCF_MODES:
        raise ValueError(f"scf_mode {scf_mode!r}: one of {', '.join(SCF_MODES)}")
    continuing = bool(scf_from) and scf_mode == "continue"
    if phonons and scf_from and not continuing:
        raise ValueError("phonons need the SCF's wavefunctions: continue the earlier run's SCF (scf continue) or run "
                         "the SCF here, not its density as it is")
    if scf_from:                                            # the earlier run's prefix: pw.x finds <prefix>.save
        if norm.get("relax"):
            raise ValueError("a run from an earlier SCF cannot relax the atoms: use that run's relaxed recipe")
        prefix = density_prefix(scf_from["density_zip"])
        why = density_readable(scf_from["density_zip"], (programs or {}).get("pw.x"))
        if why:
            raise ValueError(why)
    inputs = Q.render_inputs(recipe, prefix=prefix, outdir=OUTDIR, pseudo_dir=PSEUDO_DIR, pseudos=library,
                             limits=limits)
    workdir = os.path.abspath(workdir)
    if os.path.isdir(workdir):
        foreign = [n for n in os.listdir(workdir) if not _ours(n, prefix)]
        if foreign:
            raise ValueError(f"the work folder {workdir} holds other files ({', '.join(sorted(foreign)[:5])}): "
                             "use a new or empty folder")
    os.makedirs(workdir, exist_ok=True)
    pdir = os.path.join(workdir, PSEUDO_DIR[2:])
    os.makedirs(pdir, exist_ok=True)
    for s in norm["species"]:                               # the job's own copies: pw.x sees only these files
        info = library.get(s["pseudo"])
        dst = os.path.join(pdir, s["pseudo"])
        if not os.path.exists(dst):
            shutil.copyfile(info["path"], dst)
    if continuing:                                         # the SCF starts from the restored density
        inputs["scf.in"] = start_from_density(inputs["scf.in"])
    if phonons:                                            # ph.x (its q-points), q2r.x and matdyn.x (P3)
        from . import qe_phonons as PH
        ph_inputs = PH.render(norm, prefix=prefix, outdir=OUTDIR, start_q=part.get("start_q"), last_q=part.get("last_q"))
        if not final:
            ph_inputs = {PH.PH_INPUT: ph_inputs[PH.PH_INPUT]}
        inputs.update(ph_inputs)
    if wants_moments(norm) and (not scf_from or continuing):   # Lowdin moments per atom on the SCF's k-mesh
        inputs[MOMENTS_STEP[2]] = moments_input(inputs["projwfc.in"])
    if wants_potential(norm):                              # a slab: the potential's planar average (D-4)
        inputs[POTENTIAL_STEP[2]] = potential_input(prefix)
    if norm.get("spin_texture") is not None:               # <sigma_x,y,z> of every state along the path
        inputs[SPIN_STEP[2]] = spin_input(prefix)
    for name, text in inputs.items():
        with open(os.path.join(workdir, name), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    for stale in ("qe_bands.xml", "qe_projwfc_up", "qe_projwfc_down", DOS_FILE, RELAXED_FILE, DEFECT_FILE,
                  POTENTIAL_FILE, POTENTIAL_CUBE, POTENTIAL_FILPLOT, f"{prefix}.EXIT", SPIN_FILE, SPIN_FILBAND,
                  SPIN_FILBAND + ".gnu") + SPIN_RAW:
        p = os.path.join(workdir, stale)
        if os.path.exists(p):
            os.remove(p)
    if scf_from:                                            # the earlier SCF: its density and its output
        shutil.rmtree(os.path.join(workdir, OUTDIR[2:], prefix + ".save"), ignore_errors=True)
        restore_density(scf_from["density_zip"], workdir, log=log, pw=(programs or {}).get("pw.x"))
        if continuing:
            log(f"[scf] continued from an earlier run's charge density (prefix {prefix}, startingpot 'file')")
        else:
            shutil.copyfile(scf_from["scf_out"], os.path.join(workdir, STEPS[0][3]))
            log(f"[scf] from an earlier run's charge density (prefix {prefix}): no SCF here")

    est = Q.estimate_size(recipe, library)               # the progress bar's split, from the run-time model
    nb = est["bands"] or 10
    w_scf = Q.SCF_ITERATIONS * (est["kpoints_scf_irr"] or math.ceil((est["kpoints_scf"] or 100) / 2)) \
        * (est["bands_scf"] or nb)
    w_bands = Q.BANDS_FACTOR * (est["kpoints_bands"] or 100) * nb
    relaxing = Q.RELAX_INPUT in inputs
    ph_steps = ()
    if phonons:
        ph_steps = PH_STEPS + ((PH_FINAL_STEPS + ((PH_DOS_STEP,) if PH_DOS_STEP[2] in inputs else ())) if final else ())
    main = STEPS[:1] + ((MOMENTS_STEP,) if MOMENTS_STEP[2] in inputs else ()) + \
        ((POTENTIAL_STEP,) if POTENTIAL_STEP[2] in inputs else ()) + ph_steps + STEPS[1:2] + \
        ((SPIN_STEP,) if SPIN_STEP[2] in inputs else ()) + STEPS[2:]          # bands.x right after the bands run
    steps = ((RELAX_STEP,) if relaxing else ()) + main + (DOS_STEPS if "dos_nscf.in" in inputs else ())
    if phonons and not final:                              # a part of the phonon job: the SCF and its q-points
        steps = tuple(st for st in steps if st[0] in ("relax", "scf", "moments", "phonons"))
    if scf_from and not continuing:
        steps = tuple(st for st in steps if st[0] not in ("relax", "scf", "moments"))
    if scf_only:
        steps = tuple(st for st in steps if st[0] == "scf")
    w_dos = Q.BANDS_FACTOR * (est.get("kpoints_dos_irr") or est.get("kpoints_dos") or 0) * nb \
        if "dos_nscf.in" in inputs else 0.0
    w_relax = (Q.RELAX_SCF_ITERATIONS * (est.get("relax_steps") or 10) * w_scf / Q.SCF_ITERATIONS) if relaxing else 0.0
    if est.get("work_scf"):                        # the model's own split (FFT and orthogonalisation work per step)
        w_scf, w_bands = est["work_scf"], est["work_bands"]
        w_dos = est["work_dos"] if "dos_nscf.in" in inputs else 0.0
        w_relax = (est.get("work_relax") or 0.0) if relaxing else 0.0
    ph_total = 0
    w_ph = 0.0
    if phonons:                                            # perturbations of this run's q-points (all, or its part's)
        ph_est = PH.estimate(norm, library)
        nq = ph_est["q_irreducible"] or 1
        lo, hi = part.get("start_q") or 1, part.get("last_q") or nq
        n_here = max(1, min(hi, nq) - lo + 1)
        ph_total = 3 * ph_est["atoms"] * n_here + (3 if ph_est["dielectric"] and lo == 1 else 0)
        qw = PH.q_work(norm) or []
        units = sum(x["k_points"] * x["modes"] for x in qw[lo - 1:min(hi, nq)])
        nk_scf = est.get("kpoints_scf_irr") or 1
        w_ph = PH.PH_WORK_FACTOR * units * w_scf / nk_scf if units else w_scf * 3 * ph_est["atoms"] * n_here
    if phonons and not final:
        w_bands = w_dos = 0.0
    w_all = w_scf + w_bands + w_dos + w_relax + w_ph
    weights = {"scf": 0.92 * w_scf / w_all, "bands": 0.92 * w_bands / w_all, "dos": 0.92 * w_dos / w_all,
               "relax": 0.92 * w_relax / w_all, "phonons": 0.92 * w_ph / w_all, "q2r": 0.0, "matdyn": 0.0,
               "matdyn_dos": 0.0}
    weights["projwfc"] = 0.08 if not w_dos else 0.05
    weights["dos_projwfc"] = 0.03 if w_dos else 0.0
    weights["moments"] = 0.0
    weights["potential"] = 0.0
    weights["spin"] = 0.0
    start_of, acc = {}, 0.0
    for step, *_ in steps:
        start_of[step] = acc
        acc += weights[step]

    total_est = Q.rough_seconds(est, nprocs) or 0.0
    step_estimate = {k: 0.5 * total_est * w / 0.92 for k, w in weights.items()}
    launch = default_launcher(nprocs) if launcher is None else list(launcher)
    progs = {"pw.x": ["pw.x"], "projwfc.x": ["projwfc.x"], "pp.x": ["pp.x"], "bands.x": ["bands.x"], "ph.x": ["ph.x"],
             "q2r.x": ["q2r.x"], "matdyn.x": ["matdyn.x"]}
    progs.update(programs or {})
    run_env = dict(os.environ if env is None else env)
    run_env.setdefault("OMP_NUM_THREADS", "1")
    if launch:
        for k, v in MPI_ENV.items():
            run_env.setdefault(k, v)
    summary = {"steps": {}, "nprocs": nprocs, "launcher": launch, "warnings": [], "recipe": norm["name"]}
    mem_limit = memory_limit_mb if memory_limit_mb is not None else container_memory_limit_mb()
    if isinstance(pools, str):                             # "auto": each step by its own k-points
        step_pools = Q.step_pools(est, nprocs, mem_limit) if launch else {}
    elif isinstance(pools, Mapping):
        step_pools = {k: int(v) for k, v in pools.items()}
    else:
        step_pools = {st: int(pools) for st in ("relax", "scf", "bands", "dos")} if int(pools or 1) > 1 else {}
    summary["pools"] = {st: n for st, n in step_pools.items() if n > 1 and st in {x[0] for x in steps}}
    if summary["pools"]:
        log("[pools] k-point pools (-nk): " + ", ".join(f"{st} {n}" for st, n in summary["pools"].items()))
    machine = machine_memory()                             # MemAvailable, the cgroup's limit and use: logged, and the
    summary["memory_machine"] = machine                    # guard's budget with pw.x's own figure
    guard_on = memory_guard and os.environ.get("PRAYOGA_QE_MEMORY_GUARD", "1").strip().lower() not in ("0", "off",
                                                                                                         "false", "no")
    spin_done = False
    if scf_from:
        summary["scf_from"] = {k: v for k, v in scf_from.items() if k not in ("density_zip", "scf_out")} \
            | {"mode": scf_mode}
    ladder = norm.get("convergence")                    # the SCF convergence ladder (qe_ladder), or None
    conv = {"scf": float(norm["scf"]["conv_thr"] or norm["electrons"]["conv_thr"]),
            "bands": float(norm["bands"]["conv_thr"] or norm["electrons"]["conv_thr"])}
    conv["dos"] = conv["bands"]
    conv["relax"] = conv["scf"]
    relax_norm = norm.get("relax") or {}

    def run_once(step, prog, cmd, out_path, err_path):
        t0 = time.monotonic()
        watch = _Watch(out_path, step, conv.get(step, 1e-9), est.get("relax_steps") or 10,
                       relax_norm.get("forc_conv_thr") or 1e-3)
        watch.ph_total = ph_total
        with open(out_path, "w", encoding="utf-8") as out, open(err_path, "w", encoding="utf-8") as err:
            try:
                proc = _start(cmd, workdir, out, err, run_env)
            except FileNotFoundError as exc:
                raise QERunError(step, f"{cmd[0]} not found", "install Quantum ESPRESSO (pw.x, projwfc.x) and "
                                 "put it on PATH, e.g. conda install -c conda-forge qe") from exc
            stop_reason = None
            stop_sent = None
            last_msg = None
            crash = os.path.join(workdir, "CRASH")
            crash_seen = None
            last_pos, last_growth, longest = 0, time.monotonic(), 0.0
            mem_checked = prog != "pw.x"
            while proc.poll() is None:
                time.sleep(poll_s)
                frac, msg = watch.update()
                if not mem_checked and "dynamical RAM" in watch.memory_text and "Estimated total" in watch.memory_text:
                    mem_checked = True
                    mrep = qe_memory_report(watch.memory_text)
                    log(f"[{step}] {memory_figures(machine, mrep)}")
                    verdict = memory_check(mrep, mem_limit, machine, memory_limit_name)
                    summary.setdefault("memory_checks", {})[step] = verdict
                    if verdict["stop"] and guard_on:
                        log(f"[{step}] {verdict['message']}: stopping it")
                        stop_reason = "memory"
                        _stop(proc, 5.0)
                        break
                    if verdict["warn"]:
                        summary["warnings"].append(f"{STEP_NAMES[step]}: {verdict['message']}")
                        log(f"[{step}] {verdict['message']}")
                if msg != last_msg:
                    progress(start_of[step] + weights[step] * frac, msg)
                    last_msg = msg
                now = time.monotonic()
                if watch.pos != last_pos:
                    longest = max(longest, now - last_growth)
                    last_pos, last_growth = watch.pos, now
                if stop_reason is None and os.path.exists(crash):
                    crash_seen = crash_seen or now
                    if now - crash_seen > crash_grace_s:      # one process stopped with an error; the rest wait
                        log(f"[{step}] {prog} wrote CRASH but did not stop in {crash_grace_s:g} s: stopping it")
                        stop_reason = "crashed"
                        _stop(proc, 5.0)
                        break
                if stop_reason is None and now - last_growth > max(stall_s, 10 * longest, step_estimate.get(step, 0),
                                                                    _quiet_allowance(step, summary)):
                    log(f"[{step}] {prog} wrote nothing for {now - last_growth:.0f} s: stopping it")
                    stop_reason = "stalled"
                    _stop(proc, 5.0)
                    break
                if stop_reason is None:
                    if cancelled():
                        stop_reason = "cancelled"
                    elif deadline and time.monotonic() > deadline:
                        stop_reason = "time"
                    elif ladder and step == "scf" and LADDER.stalled(watch.accs, ladder["stall"]["iterations"],
                                                                    ladder["stall"]["factor"]):
                        stop_reason = "ladder"
                        log(f"[{step}] the SCF stalled: the best accuracy of the last "
                            f"{ladder['stall']['iterations']} iterations is not {ladder['stall']['factor']:g} x "
                            f"better than before ({min(watch.accs[-ladder['stall']['iterations']:]):.1e} Ry)")
                    if stop_reason:
                        log(f"[{step}] stopping ({stop_reason}): asking {prog} to stop")
                        for d in (workdir, os.path.join(workdir, OUTDIR[2:])):
                            if os.path.isdir(d):
                                open(os.path.join(d, f"{prefix}.EXIT"), "w").close()
                        stop_sent = time.monotonic()
                elif time.monotonic() - stop_sent > stop_grace_s:
                    log(f"[{step}] {prog} did not stop in {stop_grace_s:g} s: stopping it")
                    _stop(proc, 5.0)
            watch.update()
        return proc.returncode, time.monotonic() - t0, stop_reason

    if phonons and part.get("dyn_zip"):                   # the earlier parts' dynamical matrices (final part)
        n_dyn = _unpack_dyn(part["dyn_zip"], workdir, prefix)
        log(f"[phonons] {n_dyn} dynamical matrices from the earlier parts")
    ph_result = {}
    for step, prog, inp, outname in steps:
        out_path = os.path.join(workdir, outname)
        err_path = out_path + ".err"
        nk = step_pools.get(step, 1) if prog in ("pw.x", "ph.x") and launch else 1
        cmd = launch + progs[prog] + (["-nk", str(nk)] if nk > 1 else []) + ["-in", inp]
        # projwfc.x runs serially unless asked otherwise: it is quick, and its parallel reading is fussy
        if step in ("projwfc", "dos_projwfc", "moments", "potential", "spin", "q2r", "matdyn", "matdyn_dos") \
                and launcher is None:
            cmd = progs[prog] + ["-in", inp]
        log(f"[{step}] {' '.join(cmd)}")
        progress(start_of[step], f"{STEP_NAMES[step]}: starting")
        if os.path.exists(os.path.join(workdir, "CRASH")):
            os.remove(os.path.join(workdir, "CRASH"))
        rc, secs, stop_reason = run_once(step, prog, cmd, out_path, err_path)
        if (rc != 0 and stop_reason is None and launch and cmd[:len(launch)] == launch
                and not program_started(_read(out_path))):
            why = mpi_message(_read(err_path) + "\n" + _read(out_path)) or f"exit code {rc}"
            note = (f"MPI could not start {nprocs} processes ({why}); Quantum ESPRESSO ran with 1 process "
                    "(slower). Check the MPI installation (mpirun -np 2 hostname).")
            log(f"[{step}] {note}")
            summary["warnings"].append(note)
            summary["mpi_fallback"] = why
            launch = []
            summary["nprocs"], summary["launcher"] = 1, []
            cmd = progs[prog] + ["-in", inp]
            log(f"[{step}] {' '.join(cmd)}")
            rc, secs2, stop_reason = run_once(step, prog, cmd, out_path, err_path)
            secs += secs2
        crash_text = _crash_text(workdir)
        failed_text = _read(out_path) + "\n" + _read(err_path) + "\n" + crash_text
        aborted = (rc != 0 and step in ("bands", "dos") and not qe_error_message(failed_text)
                   and re.search(ABORTED, failed_text, re.I))
        if ((rc != 0 or stop_reason in ("crashed", "stalled")) and stop_reason not in ("cancelled", "time")
                and prog == "pw.x" and (stop_reason == "stalled" or aborted or re.search(DIAG_FAILED, failed_text, re.I))
                and not _has_diagonalization(os.path.join(workdir, inp))):
            why = ("it stopped making progress" if stop_reason == "stalled" else
                   "one MPI process stopped with an error (no message in the output; most often the Davidson "
                   "diagonalisation)" if aborted else
                   f"the Davidson diagonalisation failed: {qe_error_message(failed_text) or 'S matrix not positive definite'}")
            first_out = _read(out_path)
            first = attempt_excerpt(first_out, _read(err_path), crash_text)
            log(f"[{step}] first attempt ({secs / 60:.1f} min): {why}" + (f" - {first}" if first else ""))
            skip = cg_retry_refused(first_out, secs, deadline - time.monotonic() if deadline else None)
            if skip:
                note = f"{STEP_NAMES[step]}: {why}; not run again with diagonalization = 'cg': {skip}"
                log(f"[{step}] {note}")
                summary["warnings"].append(note)
            elif _use_cg(os.path.join(workdir, inp)):
                kept = keep_attempt(workdir, out_path, err_path)   # the first attempt's evidence: *.1
                note = (f"{STEP_NAMES[step]}: {why}; ran it again with diagonalization = 'cg' (slower, more robust)"
                        + (f"; the first attempt's files kept as {', '.join(os.path.basename(k) for k in kept)}"
                           if kept else ""))
                log(f"[{step}] {note}")
                summary["warnings"].append(note)
                for p in (os.path.join(workdir, f"{prefix}.EXIT"),):
                    if os.path.exists(p):
                        os.remove(p)
                rc, secs2, stop_reason = run_once(step, prog, cmd, out_path, err_path)
                secs += secs2
                crash_text = _crash_text(workdir)
        summary["steps"][step] = {"seconds": round(secs, 1), "returncode": rc}
        if stop_reason == "stalled" and step in ("moments", "potential", "spin"):    # optional: the run goes on
            summary["warnings"].append(f"{STEP_NAMES[step]}: {prog} stopped making progress and was stopped; the run "
                                       "went on without it")
            log(f"[{step}] stalled: going on without it")
            continue
        if stop_reason == "stalled":
            _cleanup(workdir, prefix, keep_scratch=False)
            raise QERunError(step, f"{prog} stopped making progress (no output for a long time) and was stopped",
                             "often one MPI process failed while the others wait: run it again, or with fewer "
                             "processes", _tail(out_path))
        if stop_reason == "crashed" and rc == 0:
            rc = 1
        if stop_reason in ("cancelled", "time") and step == "scf":
            save_density(workdir, prefix)                  # a stopped SCF's density: a later run can continue it
        if stop_reason == "cancelled":
            _cleanup(workdir, prefix, keep_scratch=False)
            raise Cancelled(f"cancelled during the {STEP_NAMES[step]}")
        if stop_reason == "memory":
            _cleanup(workdir, prefix, keep_scratch=False)
            mem = qe_memory_report(_read(out_path))
            summary["memory"] = {**mem, "limit_mb": mem_limit}
            raise QERunError(step, f"stopped before running out of memory: {summary['memory_checks'][step]['message']}",
                             memory_advice(mem, nprocs=summary["nprocs"]), _tail(out_path))
        if stop_reason == "time":
            _cleanup(workdir, prefix, keep_scratch=False)
            raise QERunError(step, f"the time limit ({timeout_s:g} s) ran out",
                             "a smaller k-mesh, cutoff or number of bands, or a plan with more time")
        text = _read(out_path) + "\n" + _read(err_path) + ("\n" + crash_text if crash_text else "")
        accepted = None
        if step == "scf" and ladder:
            accepted = _ladder_decision(workdir, prefix, out_path, text, rc, stop_reason, ladder, conv["scf"], summary,
                                        log, lambda o, e, c: run_once("scf", "pw.x", c, o, e),
                                        launch + progs["pw.x"] + (["-nk", str(step_pools["scf"])]
                                                                  if launch and step_pools.get("scf", 1) > 1 else []))
            if accepted:
                rc = 0
                text = _read(out_path)
                if accepted.get("finishing_pass"):          # its output holds the Fermi energy, the moments
                    text += "\n" + _read(os.path.join(workdir, FINISH_OUTPUT))
        if rc != 0 and step == "moments":                 # optional: the run goes on without the Lowdin moments
            why = qe_error_message(text) or f"exit code {rc}"
            summary["warnings"].append(f"moments per atom: projwfc.x on the SCF failed ({why}); the defect's "
                                       "moments are estimated from the band path")
            log(f"[{step}] failed (exit code {rc}): going on")
            continue
        if rc != 0 and step == "dos_projwfc":           # the DOS projections: the run keeps what it has without the DOS
            why = qe_error_message(text) or f"exit code {rc}"
            summary["warnings"].append(dos_failed_warning(why))
            log(f"[{step}] failed (exit code {rc}): the run goes on without the DOS")
            continue
        if step == "spin":                               # optional: the run goes on without the spin texture
            text_ok = rc == 0 and all(os.path.isfile(os.path.join(workdir, n)) for n in SPIN_RAW)
            if text_ok:
                spin_done = True
            else:
                why = (qe_error_message(text) or f"exit code {rc}") if rc != 0 else "bands.x wrote no qe_spin.1-3"
                summary["warnings"].append(f"spin texture: bands.x failed ({why}); the run went on without it")
                log(f"[{step}] {why}: going on")
            continue
        if step == "potential":                          # optional: the run goes on without the work function
            why = None if rc == 0 else (qe_error_message(text) or f"exit code {rc}")
            if why is None:
                try:
                    pot = read_potential(workdir, recipe)
                except Exception as exc:  # noqa: BLE001 - the cube or the vacuum could not be read
                    why = str(exc)
                else:
                    with open(os.path.join(workdir, POTENTIAL_FILE), "w", encoding="utf-8") as fh:
                        json.dump(pot, fh, separators=(",", ":"))
                    summary["surface"] = {k: pot["work_function"].get(k) for k in
                                          ("work_function_eV", "work_function_top_eV", "work_function_bottom_eV",
                                           "vacuum_top_eV", "vacuum_bottom_eV", "fermi_eV", "step_eV")}
                    summary["warnings"].extend(pot["work_function"].get("warnings") or [])
            for name in (POTENTIAL_CUBE, POTENTIAL_FILPLOT):
                if os.path.exists(os.path.join(workdir, name)):
                    os.remove(os.path.join(workdir, name))
            if why:
                summary["warnings"].append(f"work function: not read ({why})")
                log(f"[{step}] {why}: going on")
            continue
        if rc != 0:
            box = qe_error_message(text)
            tail = _tail(out_path) + ("\n" + _tail(err_path, 10) if os.path.getsize(err_path) else "")
            if crash_text:                           # the failing process's own message (all of it, up to a limit)
                tail += "\n--- CRASH ---\n" + crash_text[-4000:]
            mem = qe_memory_report(text)
            if not box and (rc in (137, -9) or mem["killed"]) and prog == "pw.x":
                story = memory_story(mem, mem_limit)
                summary["memory"] = {**mem, "limit_mb": mem_limit}
                raise QERunError(step, "a pw.x process was killed by the system (signal 9): out of memory"
                                 + (f" ({story})" if story else ""), memory_advice(mem, nprocs=summary["nprocs"]), tail)
            reason = box or (f"stopped by the system (signal {-rc})" if rc < 0 else
                             "killed - probably out of memory" if rc in (137, -9) else f"exit code {rc}")
            hint = (memory_advice(mem, nprocs=summary["nprocs"]) if rc in (137, -9) else explain(text))
            raise QERunError(step, reason, hint, tail)
        if step in ("relax", "scf", "bands", "dos") and not accepted:
            if "JOB DONE" not in text and re.search(r"stopped by user request|Maximum CPU time exceeded", text, re.I):
                raise QERunError(step, "pw.x stopped before the end", "", _tail(out_path))
        if step == "relax":
            if re.search(r"convergence NOT achieved", text):
                raise QERunError(step, "an SCF of the relaxation did not converge",
                                 explain(text) or explain("convergence NOT achieved"), _tail(out_path))
            relaxed, info = relaxed_recipe(recipe, text)
            summary["relax"] = info
            summary["steps"][step]["bfgs_steps"] = info["bfgs_steps"]
            if not info["converged"]:
                summary["warnings"].append(
                    f"relaxation: not converged in {info['bfgs_steps']} steps (total force "
                    f"{info['total_force_Ry_bohr']} Ry/bohr): the run went on from the last positions; relax again "
                    "from them (more steps), or check the structure")
            again = Q.render_inputs(relaxed, prefix=prefix, outdir=OUTDIR, pseudo_dir=PSEUDO_DIR, pseudos=library,
                                    limits=limits)
            for name in ("scf.in", "qe_bands.in", "dos_nscf.in"):
                if name in again:
                    with open(os.path.join(workdir, name), "w", encoding="utf-8", newline="\n") as fh:
                        fh.write(again[name])
            with open(os.path.join(workdir, RELAXED_FILE), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(Q.dump_recipe(relaxed))
            recipe = relaxed
            log(f"[relax] {info['bfgs_steps']} steps, energy {info['energy_change_eV']:+.4f} eV, largest move "
                f"{info['max_displacement_A']:.3f} Angstrom" + (f", volume {info['cell']['volume_change_pct']:+.2f} %, "
                f"a {info['cell']['initial']['a']:.4f} -> {info['cell']['final']['a']:.4f} Angstrom, P "
                f"{info['cell']['pressure_kbar']} kbar" if info.get("cell") else ""))
        if step == "scf":
            m = re.search(r"convergence has been achieved in\s+(\d+)\s+iterations", text)
            if accepted:
                m = re.match(r"(\d+)", str(accepted["iterations"]))
            if not m:
                raise QERunError(step, qe_error_message(text) or "the SCF did not converge",
                                 explain(text) or explain("convergence NOT achieved"), _tail(out_path))
            summary["steps"][step]["iterations"] = int(m.group(1))
            if continuing:                                 # did pw.x start from the earlier density? (P2)
                read = DENSITY_READ in text
                summary["scf_from"].update(density_read=read, iterations=int(m.group(1)))
                if read:
                    log(f"[scf] started from the earlier charge density: converged in {m.group(1)} iterations")
                else:
                    msg = ("the continued SCF did not say it read the earlier charge density (pw.x's \"The initial "
                           "density is read from file\" is missing): it may have started from atomic densities - "
                           "the result is still a converged SCF, only not a continued one")
                    summary["warnings"].append(msg)
                    log(f"[scf] warning: {msg}")
            v = re.search(r"Program PWSCF v\.?\s*([0-9][0-9.]*\w*)", text)
            summary["qe_version"] = v.group(1) if v else None
            if scf_only:                                   # a displaced supercell: its forces and energy (P4)
                f = read_forces(text, len(norm["structure"]["atoms"]))
                if f is None:
                    raise QERunError(step, "pw.x printed no forces", "the SCF needs tprnfor (extra.control)",
                                     _tail(out_path))
                summary["forces_eV_A"] = f
                e = re.findall(r"^!\s+total energy\s*=\s*(" + _NUM + r")\s*Ry", text, re.M)
                summary["energy_eV"] = float(e[-1]) * RY_EV if e else None
            try:                                           # metal or not on the SCF's mesh (ph.x's time, P3 / P4)
                edges = scf_edges(text)
            except Exception:  # noqa: BLE001  (an unreadable band list: the run goes on)
                edges = None
            if edges:
                summary["scf_edges"] = edges
            summary.update(magnetization(text))            # the moment, in every part of a run (ph.x's time)
            if (norm.get("hubbard") or {}).get("v"):      # DFT+U+V: pw.x's own neighbour table = the pairs written
                from .hubbard_v import compare_with_run, read_v_table, v_pairs
                bad = compare_with_run(norm, text)
                summary["hubbard_v"] = {"pairs": len(v_pairs(norm)), "pw_table": len(read_v_table(text)),
                                        "mismatch": bad}
                if bad:
                    raise QERunError(step, "pw.x's Hubbard V table is not the recipe's: " + "; ".join(bad[:5]),
                                     "report it with the recipe: the V lines PRAYOGA wrote do not match what pw.x "
                                     "read (prayoga_dft.hubbard_v)", _tail(out_path))
        if step == "phonons":
            if "JOB DONE" not in text and re.search(r"Maximum CPU time exceeded|stopped by user", text, re.I):
                raise QERunError(step, "ph.x stopped before the end (its time ran out)",
                                 "split the q-points over more parts (a plan with more time), or a smaller q-mesh",
                                 _tail(out_path))
            if re.search(r"No convergence has been achieved", text):
                raise QERunError(step, "a linear-response (DFPT) step did not converge",
                                 "lower phonons.alpha_mix (e.g. 0.3) or tighten the SCF (conv_thr)", _tail(out_path))
            mine = sorted(fn for fn in os.listdir(workdir) if re.fullmatch(re.escape(prefix) + r"\.dyn\d+", fn))
            if not [fn for fn in mine if fn != f"{prefix}.dyn0"]:
                raise QERunError(step, "ph.x wrote no dynamical matrices", explain(text), _tail(out_path))
            summary["phonons"] = {"q_done": [int(fn[len(prefix) + 4:]) for fn in mine if fn != f"{prefix}.dyn0"],
                                  "part": {k: part.get(k) for k in ("start_q", "last_q")} if part else None}
            g = os.path.join(workdir, f"{prefix}.dyn1")
            if os.path.isfile(g):
                ph_result["gamma"] = PH.read_gamma(_read(g))
        if step == "q2r":
            if not os.path.isfile(os.path.join(workdir, f"{prefix}.fc")):
                raise QERunError(step, "q2r.x wrote no force constants", explain(text) or
                                 "a q-point's dynamical matrix may be missing (an earlier part)", _tail(out_path))
        if step == "matdyn":
            gp = os.path.join(workdir, f"{prefix}.freq.gp")
            if not os.path.isfile(gp):
                raise QERunError(step, "matdyn.x wrote no dispersion", explain(text), _tail(out_path))
            ph_result["dispersion"] = PH.read_dispersion(_read(gp), PH.path_points(norm)[0])
        if step == "matdyn_dos":
            fd = os.path.join(workdir, f"{prefix}.phdos")
            if os.path.isfile(fd):
                ph_result["dos"] = PH.read_dos(_read(fd))
            else:
                summary["warnings"].append("phonon DOS: matdyn.x wrote none; the run went on without it")
        if step == "bands":
            nc = re.findall(r"c_bands:\s+(\d+)\s+eigenvalues not converged", text)
            if nc:
                summary["warnings"].append(f"bands: pw.x reported {sum(int(x) for x in nc)} eigenvalues not fully "
                                           "converged (usually among the highest empty bands; harmless unless "
                                           "they lie in the fitted window - then raise bands.nbnd)")
            src = os.path.join(workdir, OUTDIR[2:], f"{prefix}.save", "data-file-schema.xml")
            if not os.path.isfile(src):
                raise QERunError(step, "pw.x wrote no XML data file", "", _tail(out_path))
            shutil.copyfile(src, os.path.join(workdir, "qe_bands.xml"))
        if step == "projwfc":
            up = os.path.join(workdir, f"{FILPROJ}.projwfc_up")
            if not os.path.isfile(up):
                raise QERunError(step, "projwfc.x wrote no projections", "check that every pseudopotential has "
                                 "atomic wavefunctions", _tail(out_path))
            shutil.copyfile(up, os.path.join(workdir, "qe_projwfc_up"))
            dn = os.path.join(workdir, f"{FILPROJ}.projwfc_down")
            if os.path.isfile(dn):
                shutil.copyfile(dn, os.path.join(workdir, "qe_projwfc_down"))
        if step == "dos_projwfc":
            import prayoga_dft.qe_results as QR
            if not os.path.isfile(os.path.join(workdir, f"{Q.DOS_FILPDOS}.pdos_tot")):
                summary["warnings"].append(dos_failed_warning("projwfc.x wrote no density of states"))
                log(f"[{step}] no density of states: the run goes on without it")
                progress(start_of[step] + weights[step], f"{STEP_NAMES[step]}: none")
                continue
            ef, _src = scf_fermi(workdir)
            dos = QR.read_pdos(workdir, Q.DOS_FILPDOS, fermi_eV=ef, groups=_dos_groups(recipe))
            dos["fermi_nscf_eV"] = _fermi(_read(os.path.join(workdir, "dos_nscf.out")))[0]
            dos["kmesh"] = Q.dos_kmesh(norm)
            dos["degauss_Ry"] = norm["dos"]["degauss"]
            with open(os.path.join(workdir, DOS_FILE), "w", encoding="utf-8") as fh:
                json.dump(dos, fh, separators=(",", ":"))
            summary["dos"] = dict(QR.dos_summary(dos), kmesh=dos["kmesh"], degauss_Ry=dos["degauss_Ry"])
        progress(start_of[step] + weights[step], f"{STEP_NAMES[step]}: done in {secs:.0f} s")
        log(f"[{step}] done in {secs:.1f} s")

    if scf_only:                                           # the SCF and its forces: no bands
        summary["seconds"] = round(time.monotonic() - t_start, 1)
        _cleanup(workdir, prefix, keep_scratch, keep_pdos)
        with open(os.path.join(workdir, "qe_run.json"), "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=1)
        progress(1.0, "done (the SCF and its forces)")
        return RunResult(workdir=workdir, files={STEPS[0][3]: os.path.join(workdir, STEPS[0][3])}, summary=summary,
                         issues=[i.to_dict() for i in issues])
    if phonons and not final:                              # a part: its q-points' dynamical matrices only
        zp = os.path.join(workdir, PH_DYN_ZIP)
        _pack_dyn(workdir, prefix, zp, part.get("dyn_zip"))
        summary["seconds"] = round(time.monotonic() - t_start, 1)
        _cleanup(workdir, prefix, keep_scratch, keep_pdos)
        with open(os.path.join(workdir, "qe_run.json"), "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=1)
        progress(1.0, "done (a part of the phonons)")
        return RunResult(workdir=workdir, files={PH_DYN_ZIP: zp}, summary=summary,
                         issues=[i.to_dict() for i in issues])
    ph_files = {}
    if phonons:                                            # the whole q-mesh is done: the phonons' own result
        ph_est = PH.estimate(norm, library)
        res = {"format": PH.FORMAT_RESULT, "version": 1, "qmesh": ph_est["qmesh"],
               "q_irreducible": ph_est["q_irreducible"], "asr": norm["phonons"]["asr"],
               "dielectric": ph_est["dielectric"], **ph_result}
        res["gamma"] = PH.gamma_after_asr(res.get("gamma"), res.get("dispersion") or {})   # Gamma with the sum rule
        res["imaginary"] = PH.imaginary_modes(res.get("dispersion") or {})
        if res["imaginary"]:
            summary["warnings"].append(
                f"phonons: imaginary modes away from Gamma (down to {res['imaginary']['min_cm1']} cm-1): the structure "
                "may not be at its minimum (relax it with tighter forces) or may be unstable")
        with open(os.path.join(workdir, PH_FILE), "w", encoding="utf-8") as fh:
            json.dump(res, fh, separators=(",", ":"))
        ph_files[PH_FILE] = os.path.join(workdir, PH_FILE)
        zp = os.path.join(workdir, PH_DYN_ZIP)
        _pack_dyn(workdir, prefix, zp, None, with_fc=True)
        ph_files[PH_DYN_ZIP] = zp
        for ext in PH_RAW:                                 # matdyn.x's own files (people plot from them elsewhere)
            p = os.path.join(workdir, prefix + ext)
            if os.path.isfile(p):
                ph_files["matdyn" + ext] = p
        summary["phonons"] = dict(summary.get("phonons") or {}, **PH.summarize(res))
    expected = Q.expected_outputs(recipe)
    files = {name: os.path.join(workdir, name) for name in expected}
    files.update(ph_files)
    if os.path.isfile(os.path.join(workdir, DOS_FILE)):
        files[DOS_FILE] = os.path.join(workdir, DOS_FILE)
    if os.path.isfile(os.path.join(workdir, RELAXED_FILE)):
        files[RELAXED_FILE] = os.path.join(workdir, RELAXED_FILE)
    if os.path.isfile(os.path.join(workdir, POTENTIAL_FILE)):
        files[POTENTIAL_FILE] = os.path.join(workdir, POTENTIAL_FILE)
    missing = [n for n, p in files.items() if not os.path.isfile(p) or os.path.getsize(p) == 0]
    if missing:
        raise QERunError("projwfc", "missing result files: " + ", ".join(missing))
    summary.update(inspect_outputs(workdir, recipe, summary.get("scf_convergence")))
    if spin_done:                                          # the spin texture, with the run's Fermi energy
        import prayoga_dft.qe_results as QR
        try:
            tex = QR.spin_texture(workdir, recipe, fermi_eV=summary.get("fermi_energy_eV"),
                                  fermi_source=summary.get("fermi_source") or "", qe_version=summary.get("qe_version"),
                                  pair_tol_meV=norm["spin_texture"]["pair_tol_meV"], seed=prefix)
        except (QR.SpinTextureError, ValueError, OSError, KeyError, IndexError) as exc:
            summary["warnings"].append(f"spin texture: not read ({exc})")
        else:
            with open(os.path.join(workdir, SPIN_FILE), "w", encoding="utf-8") as fh:
                json.dump(tex, fh, separators=(",", ":"))
            files[SPIN_FILE] = os.path.join(workdir, SPIN_FILE)
            for n in SPIN_RAW:
                files[n] = os.path.join(workdir, n)
            summary["spin_texture"] = QR.spin_summary(tex)
    if summary.get("problems"):
        raise QERunError("bands", "; ".join(summary["problems"]))
    if norm.get("defect"):                                 # a defect supercell: its levels and moments (D-2)
        import prayoga_dft.qe_defect_states as DS
        try:
            states = DS.defect_states(workdir, recipe, summary=summary)
        except (DS.StatesError, ValueError, OSError, KeyError, IndexError) as exc:
            summary["warnings"].append(f"defect levels: not read ({exc})")
        else:
            with open(os.path.join(workdir, DEFECT_FILE), "w", encoding="utf-8") as fh:
                json.dump(states, fh, separators=(",", ":"))
            files[DEFECT_FILE] = os.path.join(workdir, DEFECT_FILE)
            summary["defect_states"] = DS.summary_of(states)
    summary["seconds"] = round(time.monotonic() - t_start, 1)
    if keep_density:                                       # before the scratch goes: what a later nscf needs
        dens = save_density(workdir, prefix)
        if dens:
            files[DENSITY_FILE] = dens
            summary["density_prefix"] = prefix
    _cleanup(workdir, prefix, keep_scratch, keep_pdos)
    with open(os.path.join(workdir, "qe_run.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=1)
    progress(1.0, "done")
    return RunResult(workdir=workdir, files=files, summary=summary, issues=[i.to_dict() for i in issues])


_POSITIONS = re.compile(r"ATOMIC_POSITIONS\s*[({]?\s*(\w+)\s*[)}]?[ \t]*\n((?:[ \t]*[A-Z][A-Za-z0-9_\-]*(?:[ \t]+[-+0-9.EeDd]+){3}"
                        r"(?:[ \t]+[01]){0,3}[ \t]*\n)+)")


# pw.x 'vc-relax' prints the cell after each step: CELL_PARAMETERS (alat= 10.2), (angstrom) or (bohr), three rows
_CELL = re.compile(r"CELL_PARAMETERS\s*[({]\s*(alat\s*=\s*[-+0-9.EeDd]+|angstrom|bohr|alat)\s*[)}][ \t]*\n"
                   r"((?:[ \t]*[-+0-9.EeDd]+[ \t]+[-+0-9.EeDd]+[ \t]+[-+0-9.EeDd]+[ \t]*\n){3})", re.I)


def final_cell(text: str, alat_bohr: Optional[float] = None) -> Optional[np.ndarray]:
    """The last cell pw.x printed (vc-relax), as three vectors in Angstrom; None when it printed none."""
    blocks = list(_CELL.finditer(text))
    if not blocks:
        return None
    unit = blocks[-1].group(1).lower().replace(" ", "")
    v = np.array([[float(x.replace("D", "E").replace("d", "e")) for x in row.split()]
                  for row in blocks[-1].group(2).strip().splitlines()], float)
    if unit.startswith("alat"):
        a = float(unit.split("=")[1].replace("d", "e")) if "=" in unit else alat_bohr
        if not a:
            m = re.search(r"lattice parameter \(alat\)\s*=\s*([0-9.]+)\s*a\.u\.", text)
            a = float(m.group(1)) if m else None
        if not a:
            raise QERunError("relax", "pw.x printed the cell in alat units but no lattice parameter")
        return v * a * Q.BOHR_ANGSTROM
    return v * Q.BOHR_ANGSTROM if unit == "bohr" else v


def _cell_info(cell) -> dict:
    """a, b, c (Angstrom), alpha, beta, gamma (degrees) and the volume (Angstrom^3) of three lattice vectors."""
    a, b, c = (float(np.linalg.norm(v)) for v in cell)
    ang = lambda u, w: float(np.degrees(np.arccos(np.clip(np.dot(u, w) / np.linalg.norm(u) / np.linalg.norm(w), -1, 1))))  # noqa: E731
    return {"a": round(a, 6), "b": round(b, 6), "c": round(c, 6), "alpha": round(ang(cell[1], cell[2]), 4),
            "beta": round(ang(cell[0], cell[2]), 4), "gamma": round(ang(cell[0], cell[1]), 4),
            "volume_A3": round(abs(float(np.linalg.det(cell))), 6)}


def relaxed_recipe(recipe, text: str) -> tuple:
    """(the recipe with the final positions of pw.x 'relax' output `text` and without the relax field, what the page
    shows of the relaxation): steps, converged, energies (eV), the last total force, each atom's displacement
    (Angstrom, nearest periodic image), the atoms held fixed."""
    blocks = list(_POSITIONS.finditer(text))
    r0 = Q.load_recipe(recipe)
    norm0, _ = Q.normalize(r0)
    nat = len(norm0["structure"]["atoms"])
    if not blocks:
        raise QERunError("relax", "pw.x wrote no atomic positions", "", text[-3000:])
    units = blocks[-1].group(1).lower()
    atoms = []
    for line in blocks[-1].group(2).strip().splitlines():
        w = line.split()
        atoms.append([w[0]] + [float(x.replace("D", "E").replace("d", "e")) for x in w[1:4]])
    if len(atoms) != nat or [a[0] for a in atoms] != [a["species"] for a in norm0["structure"]["atoms"]]:
        raise QERunError("relax", f"pw.x's final positions ({len(atoms)} atoms) do not match the recipe ({nat})")
    out = copy.deepcopy(dict(r0))
    out.pop("relax", None)
    units = units if units in Q.POSITION_UNITS else "crystal"
    fixed = Q.relax_fixed_atoms(norm0)
    if units == norm0["structure"]["positions"]:        # fixed atoms keep their coordinates exactly (pw.x rounds)
        for i in fixed:
            atoms[i][1:] = list(norm0["structure"]["atoms"][i]["position"])
    cell_rel = (norm0.get("relax") or {}).get("cell")
    cell0 = np.asarray(Q.cell_vectors(norm0["structure"]["lattice"]), float)
    new_cell = final_cell(text) if cell_rel else None
    if cell_rel and new_cell is None:
        raise QERunError("relax", "the cell relaxation (vc-relax) printed no final cell (CELL_PARAMETERS)")
    if new_cell is not None:
        if units in ("alat", "bohr", "angstrom") and units != "crystal":     # positions in the new cell's crystal units
            cart = np.array([a[1:] for a in atoms], float)
            if units == "alat":                            # pw.x keeps the first alat for the whole vc-relax
                hdr = [m.group(1) for m in _CELL.finditer(text)][-1].replace(" ", "")
                m = re.search(r"lattice parameter \(alat\)\s*=\s*([0-9.]+)\s*a\.u\.", text)
                alat_b = float(hdr.split("=")[1].replace("d", "e")) if "=" in hdr else (float(m.group(1)) if m else None)
                if not alat_b:
                    raise QERunError("relax", "pw.x printed positions in alat units but no lattice parameter")
                cart = cart * alat_b * Q.BOHR_ANGSTROM
            elif units == "bohr":
                cart = cart * Q.BOHR_ANGSTROM
            frac = cart @ np.linalg.inv(new_cell)
            atoms = [[a[0]] + list(map(float, f)) for a, f in zip(atoms, frac)]
            units = "crystal"
        out["structure"] = dict(out["structure"], lattice={"ibrav": 0, "vectors": [[round(float(x), 10) for x in v]
                                                                                     for v in new_cell]})
    out["structure"] = dict(out["structure"], positions=units,
                            atoms=[[a[0]] + [round(x, 12) for x in a[1:]] for a in atoms])
    norm1, _ = Q.normalize(out)
    cell = Q.cell_vectors(norm1["structure"]["lattice"])
    c0 = Q.cartesian_positions(norm0)
    f0, f1 = c0 @ np.linalg.inv(cell0), Q.cartesian_positions(norm1) @ np.linalg.inv(cell)
    d = f1 - f0                                       # the atoms' moves within the cell (crystal), in the new cell
    d -= np.round(d)
    disp = np.linalg.norm(d @ cell, axis=1)
    energies = [float(e) for e in re.findall(r"^!\s+total energy\s+=\s+(-?[0-9.]+)\s+Ry", text, re.M)]
    forces = re.findall(r"Total force\s*=\s*([0-9.]+(?:[eEdD][-+]?\d+)?)", text)
    m = re.search(r"bfgs converged in\s+(\d+)\s+scf cycles and\s+(\d+)\s+bfgs steps", text)
    steps = re.findall(r"number of bfgs steps\s*=\s*(\d+)", text)
    order = np.argsort(-disp)
    info = {"converged": bool(m), "bfgs_steps": int(m.group(2)) if m else (int(steps[-1]) if steps else 0),
            "scf_cycles": int(m.group(1)) if m else len(energies),
            "energy_start_eV": round(energies[0] * RY_EV, 6) if energies else None,
            "energy_final_eV": round(energies[-1] * RY_EV, 6) if energies else None,
            "energy_change_eV": round((energies[-1] - energies[0]) * RY_EV, 6) if energies else 0.0,
            "total_force_Ry_bohr": float(forces[-1].replace("D", "E").replace("d", "e")) if forces else None,
            "forc_conv_thr": norm0["relax"]["forc_conv_thr"] if norm0.get("relax") else None,
            "atoms": nat, "fixed_atoms": len(fixed),
            "max_displacement_A": round(float(disp.max()) if nat else 0.0, 5),
            "displacements": [{"atom": int(i) + 1, "species": atoms[i][0], "d_A": round(float(disp[i]), 5)}
                              for i in order[:24]],
            "all_displacements_A": [round(float(x), 5) for x in disp]}
    if new_cell is not None:
        i0, i1 = _cell_info(cell0), _cell_info(new_cell)
        p = re.findall(r"total\s+stress\s*\(Ry/bohr\*\*3\)\s*\(kbar\)\s*P\s*=\s*([-+0-9.EeDd]+)", text)
        info["cell"] = {"cell_dofree": cell_rel["cell_dofree"], "press_target_kbar": cell_rel["press"],
                        "press_conv_thr_kbar": cell_rel["press_conv_thr"], "initial": i0, "final": i1,
                        "volume_change_pct": round(100 * (i1["volume_A3"] / i0["volume_A3"] - 1), 4),
                        "length_change_pct": {k: round(100 * (i1[k] / i0[k] - 1), 4) for k in ("a", "b", "c")},
                        "pressure_kbar": float(p[-1].replace("D", "E").replace("d", "e")) if p else None,
                        "lattice_A": [[round(float(x), 8) for x in v] for v in new_cell]}
    return out, info


def wants_potential(norm) -> bool:
    """A slab (with or without adsorbates, made by the surface builder): pp.x writes the electrostatic potential
    after the SCF, for the vacuum levels and the work function."""
    info = norm.get("surface") or {}
    return info.get("kind") in ("slab", "adsorbate")


# bands.x (spin texture) reads every k-point's wavefunctions and prints nothing until the end: its quiet time grows
# with the bands run (EuMn2Bi2, 109 k-points x 200 spinor bands: over 20 min after a 13.7 h bands run); it may be
# quiet for this fraction of the bands run's own time before it counts as stalled
SPIN_QUIET_FRACTION = 0.25


def _quiet_allowance(step: str, summary: dict) -> float:
    """Seconds a step may print nothing before it is stopped as stalled, beyond the general rule: bands.x (spin) a
    fraction of the bands run's time (it reads all of that run's wavefunctions without a word)."""
    if step != "spin":
        return 0.0
    return SPIN_QUIET_FRACTION * float((summary.get("steps", {}).get("bands") or {}).get("seconds") or 0.0)


def spin_input(prefix: str) -> str:
    """bands.x: <sigma_x>, <sigma_y>, <sigma_z> of every state of the bands run (qe_spin.1-3). No symmetry analysis
    (lsym: it fails for magnetic and low-symmetry cells and is not needed), no band reordering by overlaps."""
    return (f"&BANDS\n  prefix = '{prefix}'\n  outdir = '{OUTDIR}'\n  filband = '{SPIN_FILBAND}'\n"
            "  lsigma(1) = .true.\n  lsigma(2) = .true.\n  lsigma(3) = .true.\n  lsym = .false.\n"
            "  no_overlap = .true.\n/\n")


def potential_input(prefix: str) -> str:
    """pp.x: the bare plus Hartree potential (plot_num 11, Ry) on the FFT grid, as a cube file."""
    return (f"&INPUTPP\n  prefix = '{prefix}'\n  outdir = '{OUTDIR}'\n  filplot = '{POTENTIAL_FILPLOT}'\n"
            f"  plot_num = 11\n/\n&PLOT\n  nfile = 1\n  filepp(1) = '{POTENTIAL_FILPLOT}'\n  weight(1) = 1.0\n"
            f"  iflag = 3\n  output_format = 6\n  fileout = '{POTENTIAL_CUBE}'\n/\n")


def read_potential(workdir: str, recipe) -> dict:
    """The planar average of pp.x's potential, the vacuum levels and the work function (the Fermi energy of the
    SCF; the slab's extent from the recipe's - relaxed - positions)."""
    import prayoga_dft.qe_surfaces as QSF
    norm, _ = Q.normalize(recipe)
    cell = np.asarray(Q.cell_vectors(norm["structure"]["lattice"]), float)
    frac = np.asarray(Q.cartesian_positions(norm), float) @ np.linalg.inv(cell)
    zf = frac[:, 2] % 1.0
    with open(os.path.join(workdir, POTENTIAL_CUBE), "r", encoding="utf-8", errors="replace") as fh:
        prof = QSF.potential_profile(fh.read())
    ef, _src = scf_fermi(workdir)
    if ef is None:
        raise ValueError("no Fermi energy in qe_scf.out")
    info = norm.get("surface") or {}
    wf = QSF.work_function(prof, ef, [float(zf.min()), float(zf.max())], info.get("dipole"))
    return {"profile": QSF.profile_summary(prof), "work_function": wf,
            "slab_z": [round(float(zf.min()), 6), round(float(zf.max()), 6)], "kind": info.get("kind")}


def wants_moments(norm) -> bool:
    """A spin-polarised (collinear) defect supercell: projwfc.x runs on the SCF too, for the moment of each atom."""
    info = norm.get("defect") or {}
    return bool(info) and not info.get("reference") and norm.get("spin") == "collinear"


def moments_input(projwfc_in: str) -> str:
    """The projwfc.x input on the SCF's data (before the bands run replaces it): the run's own, with its own
    file names."""
    text = re.sub(r"filproj\s*=\s*'[^']*'", f"filproj = '{MOMENTS_FILPROJ}'", projwfc_in)
    text = re.sub(r"\s*filpdos\s*=\s*'[^']*'", "", text)
    return text.replace("&PROJWFC\n", f"&PROJWFC\n  filpdos = '{MOMENTS_FILPDOS}'\n", 1)


def _dos_groups(recipe) -> Optional[dict]:
    """The atom groups of a defect supercell's DOS: the defect's atoms and its neighbour shells."""
    try:
        norm, _ = Q.normalize(recipe)
    except (ValueError, KeyError, TypeError):
        return None
    info = norm.get("defect") or {}
    if not info or info.get("reference"):
        return None
    import prayoga_dft.qe_defect_states as DS
    reg = DS.defect_region(norm)
    out = {"defect": reg["defect"], "shell 1": reg["shell1"], "shell 2": reg["shell2"]}
    return {k: v for k, v in out.items() if v} or None


def _pack_dyn(workdir: str, prefix: str, zip_path: str, earlier: Optional[str] = None, with_fc: bool = False) -> int:
    """The run's dynamical matrices (prefix.dyn0, prefix.dynN; with_fc also prefix.fc) into a zip, the earlier parts'
    zip first (their files, unless this run wrote the same name). The number of files written."""
    import zipfile
    names = sorted(fn for fn in os.listdir(workdir)
                   if re.fullmatch(re.escape(prefix) + r"\.dyn\d+", fn) or (with_fc and fn == f"{prefix}.fc"))
    n = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        if earlier and os.path.isfile(earlier):
            with zipfile.ZipFile(earlier) as old:
                for info in old.infolist():
                    if info.filename not in names and re.fullmatch(r"[\w.\-]+\.dyn\d+", info.filename):
                        zf.writestr(info.filename, old.read(info.filename))
                        n += 1
        for fn in names:
            zf.write(os.path.join(workdir, fn), fn)
            n += 1
    return n


def _unpack_dyn(zip_path: str, workdir: str, prefix: str) -> int:
    """An earlier part's dynamical matrices into the work folder (only prefix.dynN names; nothing else is written)."""
    import zipfile
    n = 0
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if re.fullmatch(re.escape(prefix) + r"\.dyn\d+", info.filename) and info.file_size < 64 * 2 ** 20:
                with open(os.path.join(workdir, info.filename), "wb") as fh:
                    fh.write(zf.read(info.filename))
                n += 1
    if not n:
        raise ValueError(f"phonon_part: {os.path.basename(zip_path)} holds no {prefix}.dynN files")
    return n


FINISH_INPUT = "scf_finish.in"              # the convergence ladder's finishing pass (one iteration from the density)
FINISH_OUTPUT = "qe_scf_finish.out"
_MAXSTEP = re.compile(r"^\s*electron_maxstep\s*=.*\n", re.M | re.I)


def save_complete(workdir: str, prefix: str) -> bool:
    """True when pw.x's save folder holds what the later steps read: the charge density and a data file with the
    band structure (the Fermi energy) - which a soft exit may not have written."""
    save = os.path.join(workdir, OUTDIR[2:], prefix + ".save")
    dens = any(os.path.isfile(os.path.join(save, f)) for f in ("charge-density.dat", "charge-density.hdf5"))
    xml = _read(os.path.join(save, "data-file-schema.xml"))
    return dens and "<band_structure" in xml


def finish_input(scf_in: str) -> str:
    """The finishing pass's input: the SCF from the saved density (startingpot 'file') for one iteration, so pw.x
    writes a complete save at the accuracy the ladder accepted."""
    text = start_from_density(_MAXSTEP.sub("", scf_in))
    m = re.search(r"^&ELECTRONS[^\n]*\n", text, re.M | re.I)
    return text[:m.end()] + "  electron_maxstep = 1\n" + text[m.end():]


def _ladder_decision(workdir, prefix, out_path, text, rc, stop_reason, ladder, conv_thr, summary, log, run, pw_cmd):
    """The convergence ladder after the SCF step: None when pw.x converged by itself (the record kept) - else the
    accepted record, or QERunError when no level is met. A stall stop's save is completed by a finishing pass when
    the soft exit left it incomplete."""
    hist = LADDER.history(_read(out_path))
    for d in (workdir, os.path.join(workdir, OUTDIR[2:])):           # the soft exit's file: not for the next steps
        p = os.path.join(d, f"{prefix}.EXIT")
        if os.path.exists(p):
            os.remove(p)
    if re.search(r"convergence has been achieved", text) and stop_reason != "ladder":
        summary["scf_convergence"] = LADDER.converged_record(hist, ladder, conv_thr)
        return None
    if stop_reason not in ("ladder", None):
        return None
    if stop_reason is None and rc != 0:
        return None
    stopped = "stall" if stop_reason == "ladder" else "max_iterations"
    rec = LADDER.decide(hist, ladder, conv_thr, stopped)
    summary["scf_convergence"] = rec
    if rec["accepted_Ry"] is None:
        raise QERunError("scf", LADDER.failed_text(rec), ladder_failure_hint(text), _tail(out_path))
    if not save_complete(workdir, prefix):
        scf_in = _read(os.path.join(workdir, "scf.in"))
        with open(os.path.join(workdir, FINISH_INPUT), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(finish_input(scf_in))
        log("[scf] the soft exit left no complete save: one more iteration from the saved density (finishing pass)")
        fo = os.path.join(workdir, FINISH_OUTPUT)
        rc2, secs2, why2 = run(fo, fo + ".err", pw_cmd + ["-in", FINISH_INPUT])
        rec["finishing_pass"] = {"seconds": round(secs2, 1), "returncode": rc2}
        if rc2 != 0 or why2 or not save_complete(workdir, prefix):
            raise QERunError("scf", "the convergence ladder accepted the SCF, but its finishing pass (one iteration "
                             "from the saved density) did not write a complete save", explain(_read(fo)), _tail(fo))
    msg = LADDER.warning(rec)
    summary["warnings"].append(msg)
    log(f"[scf] {msg}")
    return rec


def _cleanup(workdir: str, prefix: str, keep_scratch: bool, keep_pdos: bool = False):
    for name in (f"{prefix}.EXIT",):
        p = os.path.join(workdir, name)
        if os.path.exists(p):
            os.remove(p)
    if keep_scratch:
        return
    shutil.rmtree(os.path.join(workdir, OUTDIR[2:]), ignore_errors=True)
    shutil.rmtree(os.path.join(workdir, PSEUDO_DIR[2:]), ignore_errors=True)
    pdos = os.path.join(workdir, PDOS_DIR)
    shutil.rmtree(pdos, ignore_errors=True)
    ours = (f"{prefix}.", FILPROJ + ".", Q.DOS_FILPDOS + ".", "qe_dosproj.")
    for fn in os.listdir(workdir):                         # projwfc.x's other outputs (per-atom pdos files)
        if keep_pdos and ".pdos_" in fn and fn.startswith(ours):           # DOS files -> qe_pdos/
            os.makedirs(pdos, exist_ok=True)
            os.replace(os.path.join(workdir, fn), os.path.join(pdos, fn))
        elif fn.startswith((FILPROJ + ".", "qe_dosproj.", f"{prefix}.pdos", Q.DOS_FILPDOS + ".pdos",
                            MOMENTS_FILPROJ + ".", MOMENTS_FILPDOS + ".")):
            os.remove(os.path.join(workdir, fn))


# ================================================================================================ checking results
def _fermi(text: str):
    num = r"([-+]?\d+\.\d*(?:[eEdD][-+]?\d+)?)"
    best = None
    for pat, src in ((rf"the Fermi energy is\s+{num}\s*ev", "Fermi energy"),
                     (rf"the spin up/dw Fermi energies are\s+{num}\s+{num}", "Fermi energies (up/down)"),
                     (rf"highest occupied, lowest unoccupied level \(ev\):\s+{num}\s+{num}", "highest occupied level"),
                     (rf"highest occupied level \(ev\):\s+{num}", "highest occupied level")):
        for m in re.finditer(pat, text, flags=re.I):
            vals = [float(g.replace("D", "E").replace("d", "e")) for g in m.groups()]
            v = sum(vals) / len(vals) if "up/dw" in pat else vals[0]
            if best is None or m.start() > best[0]:
                best = (m.start(), v, src)
    return (best[1], best[2]) if best else (None, None)


def scf_fermi(workdir: str, ladder: Optional[Mapping] = None):
    """(Fermi energy in eV, where it came from) of the run in ``workdir``: the SCF output's line, else - for an SCF that
    pw.x stopped unconverged (it then prints no Fermi energy, but writes it into its XML) - the XML: the bands run's
    qe_bands.xml, else the SCF's data-file-schema.xml kept with the density. ``ladder``: the run's scf_convergence
    record - an SCF the convergence ladder stopped and accepted is said to be that, not "stopped unconverged"."""
    why = "an SCF stopped unconverged"
    if ladder and ladder.get("stopped") in ("stall", "max_iterations") and ladder.get("accepted_Ry") is not None:
        why = f"stopped by the convergence ladder (accepted at {LADDER.sci(ladder['accepted_Ry'])} Ry)"
    ef, src = _fermi(_read(os.path.join(workdir, "qe_scf.out")))
    if ef is not None:
        return ef, src
    paths = [os.path.join(workdir, "qe_bands.xml")] + sorted(glob.glob(os.path.join(workdir, OUTDIR, "*.save",
                                                                                     "data-file-schema.xml")))
    for p in paths:
        try:
            bs = ET.parse(p).getroot().find("output/band_structure")
        except (OSError, ET.ParseError):
            continue
        for tag, what in (("fermi_energy", "Fermi energy"), ("highestOccupiedLevel", "highest occupied level")):
            v = bs.findtext(tag) if bs is not None else None
            if v:
                return float(v) * HARTREE_EV, f"{what} (from {os.path.basename(p)}: the SCF output has none - {why})"
    return None, None


def inspect_outputs(workdir: str, recipe=None, ladder: Optional[Mapping] = None) -> dict:
    """What the result files say (no SKFitter needed): k-points, bands, electrons, spins, Fermi energy, the gap along
    the path; 'problems' lists contradictions (with the recipe, or between the files)."""
    out = {"problems": []}
    root = ET.parse(os.path.join(workdir, "qe_bands.xml")).getroot()
    bs = root.find("output/band_structure")
    ks = bs.findall("ks_energies")
    eig = [[float(x) * HARTREE_EV for x in k.find("eigenvalues").text.split()] for k in ks]
    flag = lambda tag: (bs.findtext(tag) or "false").strip().lower() == "true"
    lsda, noncolin = flag("lsda"), flag("noncolin")
    nelec = float(bs.findtext("nelec") or 0)
    nb_total = len(eig[0]) if eig else 0
    nb = nb_total // 2 if lsda else nb_total
    ef, src = scf_fermi(workdir, ladder)
    out.update({"kpoints_path": len(ks), "bands": nb, "electrons": nelec, "lsda": lsda, "noncolin": noncolin,
                "spinorbit": flag("spinorbit"), "fermi_energy_eV": ef, "fermi_source": src})
    if ef is None:
        out["problems"].append("no Fermi energy in qe_scf.out")
    if recipe is not None:
        norm, _ = Q.normalize(recipe)
        want_k = Q.path_kpoints(norm)
        if want_k and len(ks) != want_k:
            out["problems"].append(f"the bands run has {len(ks)} k-points, the recipe's path {want_k}")
        if norm["bands"]["nbnd"] is not None and nb != norm["bands"]["nbnd"]:
            out["problems"].append(f"the bands run has {nb} bands, the recipe asked for {norm['bands']['nbnd']}")
    nocc = int(round(nelec)) if noncolin else int(round(nelec / 2))
    if eig and not lsda and 0 < nocc < nb:
        v = [e[nocc - 1] for e in eig]
        c = [e[nocc] for e in eig]
        iv = max(range(len(v)), key=lambda i: v[i])
        ic = min(range(len(c)), key=lambda i: c[i])
        gap = c[ic] - v[iv]
        out.update({"gap_eV": round(gap, 6) if gap > 0 else 0.0, "vbm_point": iv + 1, "cbm_point": ic + 1,
                    "band_overlap": gap <= 0, "gap_direct": gap > 0 and v[ic] >= v[iv] - DIRECT_TOL_EV})
    elif eig and lsda and ef is not None:                  # both spins: the states below and above E_F
        g = fermi_gap([e[:nb] for e in eig] + [e[nb:] for e in eig], ef, len(eig))
        if g:
            out.update(g)
    out.update(magnetization(_read(os.path.join(workdir, "qe_scf.out"))))
    hm = hubbard_moments(_read(os.path.join(workdir, "qe_scf.out")), norm)
    if hm:
        out["hubbard_moments"] = hm
    etot = re.findall(r"^!\s+total energy\s+=\s+(-?[0-9.]+)\s+Ry", _read(os.path.join(workdir, "qe_scf.out")), re.M)
    if etot:                                               # the SCF's total energy (formation energies, D-3)
        out["total_energy_eV"] = round(float(etot[-1]) * RY_EV, 6)
    # projections: header 'nstates nks nbnd' must fit the bands run
    for name in ("qe_projwfc_up", "qe_projwfc_down"):
        p = os.path.join(workdir, name)
        if not os.path.isfile(p):
            continue
        head = _projwfc_head(p)
        if head is None:
            out["problems"].append(f"{name} is not a projwfc.x projections file")
            continue
        nstates, nks_p, nb_p = head
        out.setdefault("projected_states", nstates)
        if nks_p != len(ks) or nb_p != nb:
            out["problems"].append(f"{name} has {nks_p} k-points x {nb_p} bands, the bands run {len(ks)} x {nb}")
    if not os.path.isfile(os.path.join(workdir, "qe_projwfc_up")):
        out["problems"].append("no qe_projwfc_up")
    return out


DIRECT_TOL_EV = 1e-3          # a gap is direct when the valence top at the conduction minimum's k is this close


DIAG_FAILED = (r"cdiaghg|rdiaghg|S matrix not positive definite|problems computing cholesky"
               r"|too many bands are not converged")


CG_SLOWDOWN = 4.0         # cg against Davidson, per SCF (fd_nio_uv on the stack: ~18 min an iteration, cg 72-242 min)


def _has_diagonalization(path) -> bool:
    try:
        with open(path, encoding="utf-8") as fh:
            return bool(re.search(r"^\s*diagonalization\s*=", fh.read(), re.I | re.M))
    except OSError:
        return True


def attempt_excerpt(out_text: str, err_text: str, crash_text: str = "", lines: int = 6) -> str:
    """What a failed attempt said: QE's error message, else the last lines of its error output or CRASH file."""
    msg = qe_error_message((out_text or "") + "\n" + (err_text or "") + "\n" + (crash_text or ""))
    if msg:
        return msg
    for t in (crash_text, err_text):
        tail = [ln.strip() for ln in (t or "").splitlines() if ln.strip()][-lines:]
        if tail:
            return " | ".join(tail)[:600]
    return ""


def keep_attempt(workdir: str, *paths) -> list:
    """Move a failed attempt's files (and the CRASH file) to <name>.1 before a retry overwrites them; the new paths."""
    kept = []
    for p in list(paths) + [os.path.join(workdir, "CRASH")]:
        if p and os.path.exists(p):
            os.replace(p, p + ".1")
            kept.append(p + ".1")
    return kept


def cg_retry_refused(first_out: str, first_s: float, left_s: Optional[float]) -> str:
    """Why a failed pw.x step is not run again with cg ("" to run it): its SCF had converged (the failure came after
    it - forces, stress, writing - not from the diagonaliser), or cg's likely time (CG_SLOWDOWN x the first attempt's)
    is more than 1.5 x what the job has left."""
    if re.search(r"convergence has been achieved", first_out or "", re.I):
        return ("its SCF had converged, so the failure came after it (forces, stress or writing the data), not from "
                "the diagonalisation")
    if left_s is not None and first_s * CG_SLOWDOWN > max(left_s, 0.0) * 1.5:
        return (f"cg would take about {first_s * CG_SLOWDOWN / 3600:.1f} h ({CG_SLOWDOWN:g} x the first attempt's "
                f"{first_s / 3600:.1f} h) and the job has {max(left_s, 0.0) / 3600:.1f} h left")
    return ""


def _use_cg(path: str) -> bool:
    """Switch a pw.x input to diagonalization = 'cg' (once): False if it already says how to diagonalise."""
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    if re.search(r"^\s*diagonalization\s*=", text, re.I | re.M):
        return False
    new, n = re.subn(r"(&ELECTRONS[^\n]*\n)", r"\1  diagonalization = 'cg'\n", text, count=1, flags=re.I)
    if not n:
        return False
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new)
    return True


def fermi_gap(eig, ef: float, nk: int):
    """The gap at E_F along the path from eigenvalues per k-point (rows: k-points; for two spins the spin-up rows,
    then the spin-down rows, nk each): the highest state at or below E_F, the lowest above it. A band that crosses
    E_F makes it a metal (gap 0)."""
    if not eig or not eig[0]:
        return None
    nb = len(eig[0])
    for s in range(len(eig) // nk):
        rows = eig[s * nk:(s + 1) * nk]
        for b in range(nb):
            col = [r[b] for r in rows]
            if min(col) < ef < max(col):
                return {"gap_eV": 0.0, "band_overlap": True, "gap_direct": False}
    v = [(e, i % nk) for i, r in enumerate(eig) for e in r if e <= ef]
    c = [(e, i % nk) for i, r in enumerate(eig) for e in r if e > ef]
    if not v or not c:
        return None
    ev, iv = max(v)
    ec, ic = min(c)
    top_at_cbm = max((e for e, i in v if i == ic), default=None)       # a path passes Gamma more than once
    return {"gap_eV": round(ec - ev, 6), "vbm_point": iv + 1, "cbm_point": ic + 1, "band_overlap": False,
            "gap_direct": top_at_cbm is not None and top_at_cbm >= ev - DIRECT_TOL_EV}


RY_BOHR_EV_A = RY_EV / Q.BOHR_ANGSTROM                        # a force in Ry/bohr, in eV/Angstrom


def read_forces(text: str, nat: int) -> Optional[list]:
    """The forces on the atoms (eV/Angstrom, cartesian) of pw.x's last force block (tprnfor): the first ``nat`` lines
    after "Forces acting on atoms" - the totals; pw.x then prints their parts (verbosity high). None without one."""
    starts = [m.end() for m in re.finditer(r"Forces acting on atoms[^\n]*\n", text)]
    if not starts:
        return None
    out = []
    pat = re.compile(r"\s*atom\s+\d+\s+type\s+\d+\s+force\s*=\s*(" + _NUM + r")\s+(" + _NUM + r")\s+(" + _NUM + r")")
    for line in text[starts[-1]:].splitlines():
        if not line.strip():
            if out:
                break
            continue
        m = pat.match(line)
        if not m:                                         # the totals end where pw.x's other lines begin
            break
        out.append([float(m.group(i).replace("D", "E").replace("d", "e")) * RY_BOHR_EV_A for i in (1, 2, 3)])
    return out if len(out) == nat else None


def scf_edges(text: str) -> Optional[dict]:
    """The gap on the SCF's own k-mesh from pw.x's output (verbosity high prints every k-point's bands): {"gap_eV",
    "band_overlap", "kpoints"} - a band crossing the Fermi level is a metal - or None without the bands or a Fermi
    level. With fixed occupations pw.x's highest occupied / lowest unoccupied levels."""
    m = re.search(r"highest occupied, lowest unoccupied level \(ev\):\s*(" + _NUM + r")\s+(" + _NUM + r")", text)
    if m:
        gap = float(m.group(2)) - float(m.group(1))
        return {"gap_eV": round(max(gap, 0.0), 6), "band_overlap": gap <= 0, "kpoints": None}
    f = re.findall(r"the Fermi energy is\s+(" + _NUM + r")\s*ev", text)
    ups = re.findall(r"the spin up/dw Fermi energies are\s+(" + _NUM + r")\s+(" + _NUM + r")", text)
    if not f and not ups:
        return None
    last = text[text.rfind("End of self-consistent calculation"):] if "End of self-consistent calculation" in text \
        else text
    blocks = re.findall(r"k =[^\n]*bands \(ev\):\s*\n(.*?)(?=\n\s*occupation numbers|\n\s*\n\s*(?:k =|-+ SPIN|the "
                        r"Fermi|the spin|highest|\Z))", last, re.S)
    eig = [[float(x) for x in re.findall(_NUM, b.replace("-", " -"))] for b in blocks]
    eig = [e for e in eig if e]
    if not eig or len({len(e) for e in eig}) != 1:
        return None
    if ups:                                              # two Fermi levels (a fixed magnetisation): leave it unread
        return None
    ef = float(f[-1])
    lsda = "SPIN UP" in last and "SPIN DOWN" in last
    nk = len(eig) // 2 if lsda else len(eig)
    g = fermi_gap(eig, ef, nk) if nk else None
    if not g:
        return None
    return {"gap_eV": g["gap_eV"], "band_overlap": g["band_overlap"], "kpoints": nk}


_NUM = r"[-+]?\d+\.?\d*(?:[eEdD][-+]?\d+)?"


def magnetization(text: str) -> dict:
    """pw.x's magnetisation at the end of the SCF: total and absolute (Bohr magnetons per cell; the length of the
    vector for non-collinear spins) and the moment per site (pw.x >= 7: 'atom 1 (R=...) charge= ... magn= ...',
    older: 'atom: 1 charge: ... magn: ...'; the z component for non-collinear spins). {} without spin."""
    out = {}
    tot = re.findall(rf"total magnetization\s*=\s*((?:{_NUM}\s+)+)Bohr mag/cell", text)
    if tot:
        v = [float(x.replace("d", "e").replace("D", "e")) for x in tot[-1].split()]
        out["total_magnetization"] = round(v[0] if len(v) == 1 else math.sqrt(sum(x * x for x in v)), 4)
        if len(v) == 3:
            out["total_magnetization_vector"] = v
    ab = re.findall(rf"absolute magnetization\s*=\s*({_NUM})\s*Bohr mag/cell", text)
    if ab:
        out["absolute_magnetization"] = float(ab[-1])
    blocks = [m.end() for m in re.finditer(r"Magnetic moment per site", text)]
    if blocks:
        sites = []
        for line in text[blocks[-1]:].splitlines()[1:]:
            m = re.search(rf"atom\s*:?\s*(\d+).*?magn\s*[=:]\s*((?:{_NUM}\s*){{1,3}})", line)
            if not m:
                if sites:
                    break
                continue
            vals = [float(x) for x in m.group(2).split()]
            sites.append(round(vals[-1], 4))
        if sites:
            out["site_moments"] = sites
    return out


HUBBARD_MOMENT_DEFINITION = ("Tr[n(up)] - Tr[n(down)] of the atom's Hubbard occupation matrix, on the recipe's "
                             "Hubbard projectors ({projector}), as pw.x prints it (\"Atomic magnetic moment for atom\"). "
                             "site_moments are pw.x's sphere-integrated moments (radius R); papers on DFT+U(+V) "
                             "usually quote this projected one")


def hubbard_moments(text: str, norm=None) -> Optional[dict]:
    """The moment of every Hubbard atom from the occupation matrices pw.x prints during the SCF (the last block of
    each atom: "Tr[ns(  1)] (up, down, total) = ..." and "Atomic magnetic moment for atom   1 = ..."; collinear
    runs): {"definition", "projector", "atoms": [{"atom" (1-based), "label", "up", "down", "total", "moment"}]}, or
    None when the run has no Hubbard term or pw.x printed no such block."""
    last = {}
    for m in re.finditer(rf"Tr\[ns\(\s*(\d+)\)\]\s*\(up, down, total\)\s*=\s*({_NUM})\s+({_NUM})\s+({_NUM})"
                         rf"(?:\s*\n\s*Atomic magnetic moment for atom\s+\d+\s*=\s*({_NUM}))?", text):
        up, dn, tot = (float(m.group(k)) for k in (2, 3, 4))
        last[int(m.group(1))] = {"atom": int(m.group(1)), "up": up, "down": dn, "total": tot,
                                 "moment": round(float(m.group(5)) if m.group(5) else up - dn, 5)}
    if not last:
        return None
    norm = norm or {}
    atoms = ((norm.get("structure") or {}).get("atoms")) or []
    projector = (norm.get("hubbard") or {}).get("projector") or "atomic"
    rows = []
    for i in sorted(last):
        row = dict(last[i])
        if 0 < i <= len(atoms):
            a = atoms[i - 1]
            row["label"] = a.get("species") if isinstance(a, dict) else a[0]
        rows.append(row)
    return {"definition": HUBBARD_MOMENT_DEFINITION.format(projector=projector), "projector": projector,
            "atoms": rows}


def _projwfc_head(path: str):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        lines = [fh.readline() for _ in range(400)]
    for i in range(len(lines) - 1):
        t = lines[i].split()
        if len(t) == 3 and all(x.isdigit() for x in t):
            u = lines[i + 1].replace(".", "").split()
            if len(u) == 2 and all(x.upper() in ("T", "F", "TRUE", "FALSE") for x in u):
                return tuple(int(x) for x in t)
    return None


def verify_with_skfitter(workdir: str, log=None) -> dict:
    """Load the files exactly as SKFitter's DFT step does (skfitter.workflow.prepare_project; needs the full science
    stack). Returns {nk, nbands, efermi, has_projection, orbital_names, labels}."""
    import tempfile
    import skfitter.workflow as J
    src = {"qe_xml": os.path.join(workdir, "qe_bands.xml"), "qe_bands_in": os.path.join(workdir, "qe_bands.in"),
           "qe_scf": os.path.join(workdir, "qe_scf.out"), "qe_projwfc": os.path.join(workdir, "qe_projwfc_up")}
    project = tempfile.mkdtemp(prefix="prayoga_qe_verify_")
    try:
        dft = J.prepare_project(project, "espresso", src, lambda *a: None, log or (lambda *a: None))
        m = dft["meta"]
        E = dft["E"]["up"]
        return {"nk": int(E.shape[0]), "nbands": int(E.shape[1]), "efermi": m.get("efermi"),
                "has_projection": bool(m.get("has_projection")), "orbital_names": list(m.get("orbital_names") or []),
                "labels": [s.get("label") for s in m.get("segments", [])] if m.get("segments") else None}
    finally:
        shutil.rmtree(project, ignore_errors=True)


# ================================================================================================ command line
def main(argv=None) -> int:
    try:                                                   # σ, Å, ... on a Windows console (cp1252)
        from prayoga_tb.console import utf8_stdio
        utf8_stdio()
    except ImportError:
        pass
    from prayoga_dft.qe_library import PseudoLibrary
    ap = argparse.ArgumentParser(prog="python -m prayoga_dft.qe_run",
                                 description="Run a Quantum ESPRESSO recipe and make SKFitter's files.")
    ap.add_argument("recipe", help="a recipe file (.yaml / .json) or a ready-made recipe: "
                    + ", ".join(t["id"] for t in Q.list_templates()))
    ap.add_argument("--library", nargs="+", required=True, help="folder(s) with the pseudopotential files")
    ap.add_argument("--out", help="work folder (default: ./qe_<recipe>)")
    ap.add_argument("--np", type=int, default=1, help="MPI processes (default 1)")
    ap.add_argument("--timeout", type=float, help="time limit in seconds")
    ap.add_argument("--qe-bin", help="folder with pw.x and projwfc.x (default: found on PATH)")
    ap.add_argument("--keep-scratch", action="store_true", help="keep pw.x's scratch data (wavefunctions)")
    ap.add_argument("--check-only", action="store_true", help="only check the recipe and write the inputs")
    ap.add_argument("--skfitter", action="store_true", help="also load the result as SKFitter does (needs pymatgen)")
    ap.add_argument("--zip", action="store_true", help="also pack SKFitter's files into <out>_skfitter.zip")
    a = ap.parse_args(argv)
    is_file = os.path.isfile(a.recipe)
    recipe = Q.load_recipe(a.recipe) if is_file else Q.load_template(a.recipe)
    rid = os.path.splitext(os.path.basename(a.recipe))[0] if is_file else a.recipe
    out = a.out or f"qe_{rid}"
    lib = PseudoLibrary(a.library)
    for w in lib.warnings:
        print(f"library: {w}")
    issues = Q.check_recipe(recipe, pseudos=lib)
    for i in issues:
        print(f"{i.level:7s} {i.where}: {i.message}")
    if Q.errors(issues):
        print("\nthe recipe has errors - nothing was run")
        return 2
    est = Q.estimate_size(recipe, lib)
    irr = f" ({est['kpoints_scf_irr']} after symmetry)" if est.get("kpoints_scf_irr") else " (before symmetry)"
    rough = Q.rough_seconds(est, a.np)
    print(f"\nsize: {est['atoms']} atoms, ~{est['plane_waves']} plane waves, FFT {est['fft_grid']}, "
          f"{est['kpoints_scf']} SCF k-points{irr}, {est['kpoints_bands']} on the path, "
          f"{est['bands']} bands, ~{est['memory_mb']:.0f} MB per process group"
          + (f"; rough time on {a.np} process(es): {rough / 60:.1f} min" if rough else ""))
    need = Q.memory_need(est, a.np)
    if need:
        print(f"memory of the SCF on {a.np} process(es): ~{need['total_mb'] / 1024:.1f} GB (arrays "
              f"{need['arrays_mb'] / 1024:.1f} GB, largest part: {need['largest_work']}); if that is too much: "
              f"{Q.memory_need_advice(need)}")
    if a.check_only:
        os.makedirs(out, exist_ok=True)
        for name, text in Q.render_inputs(recipe, outdir=OUTDIR, pseudo_dir=PSEUDO_DIR, pseudos=lib).items():
            with open(os.path.join(out, name), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        print(f"inputs written to {out}")
        return 0

    last = [None]

    def show(frac, msg):
        if msg != last[0]:
            print(f"[{time.strftime('%H:%M:%S')}] {100 * frac:5.1f} %  {msg}", flush=True)
            last[0] = msg
    try:
        programs = None
        if a.qe_bin:
            programs = {p: [os.path.join(os.path.expanduser(a.qe_bin), p)] for p in ("pw.x", "projwfc.x")}
        res = run_recipe(recipe, out, lib, nprocs=a.np, timeout_s=a.timeout, keep_scratch=a.keep_scratch,
                         programs=programs,
                         prefix=re.sub(r"[^A-Za-z0-9_\-]", "_", rid)[:40] or "pwscf", progress=show,
                         log=lambda s: print(s, flush=True))
    except QERunError as exc:
        print(f"\nFAILED - {exc}\n\n{exc.tail}")
        return 1
    except KeyboardInterrupt:
        print("\ninterrupted")
        return 130
    s = res.summary
    print(f"\nQuantum ESPRESSO {s.get('qe_version')}: {s['kpoints_path']} k-points x {s['bands']} bands, "
          f"{s['electrons']:g} electrons, {s['fermi_source']} {s['fermi_energy_eV']:.4f} eV"
          + (f", gap along the path {s['gap_eV']:.4f} eV" if s.get("gap_eV") else "")
          + f"; {s['seconds']:.0f} s")
    for w in s["warnings"]:
        print(f"warning: {w}")
    print("SKFitter files: " + ", ".join(res.files))
    if a.skfitter:
        v = verify_with_skfitter(res.workdir)
        print(f"SKFitter reads them: {v['nk']} k-points x {v['nbands']} bands, E_F {v['efermi']}, projections "
              f"{'yes' if v['has_projection'] else 'NO'}")
    if a.zip:
        import zipfile
        zpath = os.path.abspath(out.rstrip("/\\") + "_skfitter.zip")
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            for name, p in res.files.items():
                z.write(p, name)
            z.write(os.path.join(res.workdir, "qe_run.json"), "qe_run.json")
        print(f"zip: {zpath}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
