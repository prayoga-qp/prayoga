# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""postw90.x as an engine: the AHC and the SHC (Qiao's spin current) of a Wannier run's own files, by Wannier90's
postw90.x - the reference code, run on the same files as WannierBerri's w90 route.

    with Postw90Session(w90, check=ctx.check) as s:
        sigma = s.ahc(nk, energies, kT=0.02)                # (n_E, 3) S/cm: σ_yz, σ_zx, σ_xy
        t = s.shc(nk, energies, [(0, 1, 2)], kT=0.02)       # {(α, β, s): (n_E,)} (ħ/e) S/cm

The files: ``w90`` as WannierBerri's route takes it ({zip or dir, seed, efermi}); the .chk must come from the same
Wannier90 build as this postw90.x (the server: the Quantum ESPRESSO worker, where the run was made - so the jobs go
to its queue). The program: ``PROGRAM`` (set by the server from its qe_bin_dir), else $PRAYOGA_POSTW90, else postw90.x
on the PATH; ``LAUNCHER`` (e.g. ["mpirun", "-np", "4"]) for an MPI build.

What it computes, against the native inputs:
* the mesh: berry_kmesh = the asked mesh; no adaptive refinement (the result says so when it was asked);
* the Fermi energies: absolute (the model's E_F added); kT > 0 as for WannierBerri - T = 0 on a grid of spacing
  kT/100 (fermi_energy_min/max/step), convolved with -df/dE here;
* the Kubo smearing of postw90's SHC: fixed (kubo_adpt_smr = false) at ETA eV, so that it is close to T = 0 and the
  same at every k (its default, adaptive, depends on the mesh); there is no degeneracy threshold in postw90;
* SHC: one postw90.x run per (current α, field β, spin s) component.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time

import numpy as np

NAME = "postw90"
PROGRAM = None                  # set by the server (its QE bin dir); else $PRAYOGA_POSTW90 or postw90.x on the PATH
LAUNCHER = None                 # e.g. ["mpirun", "-np", "4"] for an MPI build
ENV: dict = {}                  # extra environment of the runs (the launcher's settings)


def _real(x) -> str:
    """A real keyword value for postw90.x: the shortest text that reads back as the same double (repr: 0.01, 1e-09),
    never a fixed number of decimals (issue 39: 1e-9 written as 0)."""
    x = float(x)
    if not np.isfinite(x):
        raise ValueError(f"postw90: not a finite number: {x!r}")
    return repr(x)
ETA = 1e-4                      # eV: postw90's fixed Kubo smearing for the SHC
FILES = ("chk", "eig", "mmn", "spn", "win", "nnkp")
# keywords of the run's .win that postw90 tasks use: replaced by ours
DROP = re.compile(r"^\s*(berry\w*|fermi_energy\w*|shc_\w+|kubo_\w+|kpath\w*|kslice\w*|spin_moment|spin_kmesh|"
                  r"spn_formatted|dos\w*|boltzwann\w*|geninterp\w*|gyrotropic\w*|spin_decomp|sc_\w+|"
                  r"transl_inv|uhu_formatted|spin_axis_\w+|boltz_\w+|smr_type|adpt_smr\w*|smr_fixed_en_width|"
                  r"kmesh|kmesh_spacing|num_elec_per_state)\s*[=:\s]", re.I)


def program() -> str | None:
    p = PROGRAM or os.environ.get("PRAYOGA_POSTW90") or shutil.which("postw90.x")
    return p if p and (os.path.isfile(p) or shutil.which(p)) else None


def status() -> dict:
    p = program()
    if not p:
        return {"ok": False, "version": None, "message": "postw90.x is not installed here (it runs on the Quantum "
                                                          "ESPRESSO worker, next to the wannier90.x that made the run)."}
    return {"ok": True, "version": "Wannier90 postw90.x", "program": p, "message": ""}


def task_lines(task: str, nk, energies, *, spin_formatted: bool = False, shc=None, adpt=None) -> list:
    """The keywords appended to the run's .win for one postw90.x run (``adpt``: (berry_curv_adpt_kmesh,
    berry_curv_adpt_kmesh_thresh in Å²) for the AHC's adaptive refinement, n > 1)."""
    E = np.asarray(energies, float)
    lines = ["berry = true", f"berry_task = {task}", "berry_kmesh = " + " ".join(str(int(n)) for n in nk),
             f"fermi_energy_min = {_real(E[0])}", f"fermi_energy_max = {_real(E[-1])}",
             f"fermi_energy_step = {_real((E[-1] - E[0]) / (len(E) - 1))}"]
    if task == "ahc" and adpt and int(adpt[0]) > 1:
        lines += [f"berry_curv_adpt_kmesh = {int(adpt[0])}", f"berry_curv_adpt_kmesh_thresh = {_real(float(adpt[1]))}"]
    if task == "eval_shc":
        a, b, s = shc
        lines += ["shc_freq_scan = false", f"shc_alpha = {a + 1}", f"shc_beta = {b + 1}", f"shc_gamma = {s + 1}",
                  "kubo_adpt_smr = false", f"kubo_smr_fixed_en_width = {_real(ETA)}",
                  f"spn_formatted = {'true' if spin_formatted else 'false'}"]
    return lines


def edit_win(text: str, lines: list) -> str:
    """The run's .win without the keywords of postw90 tasks, with ``lines``; its blocks are kept, except one that
    ``lines`` brings again (e.g. kpoint_path)."""
    ours = {ln.strip().lower().replace(" ", "")[5:] for ln in lines if ln.strip().lower().startswith("begin")}
    keep, block = [], None
    for raw in text.splitlines():
        low = raw.strip().lower()
        if low.startswith("begin"):
            block = low.replace(" ", "")[5:]
        drop = (block is None and DROP.match(raw)) or (block is not None and block in ours)
        if not drop:
            keep.append(raw)
        if low.startswith("end"):
            block = None
    return "\n".join(keep) + "\n\n" + "\n".join(lines) + "\n"


_NO_E = re.compile(r"^([-+]?(?:\d+\.?\d*|\.\d+))([-+]\d{3})$")


def fortran_float(text: str) -> float:
    """A number printed by postw90.x; a field of asterisks (Fortran's overflow of a fixed-width field: the value did
    not fit) is NaN."""
    t = text.strip()
    if t and set(t) <= {"*"}:
        return float("nan")
    t = t.replace("D", "E").replace("d", "e")
    m = _NO_E.match(t)              # Fortran drops the E of a three-digit exponent: -0.50552404-100 = -0.505...e-100
    return float(f"{m.group(1)}e{m.group(2)}" if m else t)


def read_scan(path: str, columns: int) -> tuple:
    """(energies, values (n_E, columns)) of a postw90 Fermi-scan file (seed-ahc-fermiscan.dat: E, x, y, z;
    seed-shc-fermiscan.dat: No., E, value). A value postw90.x could not print (a field of asterisks) is NaN;
    overflowed_energies() lists where."""
    rows = [[fortran_float(x) for x in ln.split()] for ln in open(path)
            if ln.strip() and not ln.lstrip().startswith("#")]
    a = np.array(rows, float)
    if columns == 3:                                       # AHC: E, σx, σy, σz
        return a[:, 0], a[:, 1:4]
    return a[:, 1], a[:, 2:3]


def w90_path(points, dk: float, recip) -> dict:
    """Wannier90's kpath for a Properties path (``kspace.path`` points: [(label, k_frac), ..., None (a jump), ...]):
    the segments (A, kA, B, kB), kpath_num_points (the first segment's length / dk) and the points exactly as
    Wannier90 3.1 makes them (k_path_get_points: n_i = nint(n_1 L_i / L_1) per segment, the start of each, the end of
    the last; a jump adds no length): {segments, n_first, frac, x, ticks, pieces}."""
    recip = np.asarray(recip, float)
    pieces_pts, cur = [], []
    for item in points:
        if item is None:
            if cur:
                pieces_pts.append(cur)
            cur = []
        else:
            cur.append((str(item[0]), np.asarray(item[1], float)))
    if cur:
        pieces_pts.append(cur)
    segments, jump_before = [], []
    for pc in pieces_pts:
        for n, ((a, ka), (b, kb)) in enumerate(zip(pc[:-1], pc[1:])):
            segments.append((a, ka, b, kb))
            jump_before.append(n == 0 and len(segments) > 1)
    if not segments:
        raise ValueError("the path has no segment")
    lens = [float(np.linalg.norm((kb - ka) @ recip)) for _, ka, _, kb in segments]
    n_first = max(1, int(round(lens[0] / float(dk))))
    npts = [n_first] + [max(1, int(round(n_first * L / lens[0]))) if lens[0] > 0 else 1 for L in lens[1:]]
    frac, x, ticks, pieces, x0, start = [], [], [], [], 0.0, 0
    for i, ((a, ka, b, kb), L, n) in enumerate(zip(segments, lens, npts)):
        if i == 0:
            ticks.append((0.0, a))
        elif jump_before[i]:
            ticks[-1] = (ticks[-1][0], f"{ticks[-1][1]}|{a}")
            pieces.append((start, len(frac)))
            start = len(frac)
        for j in range(n):
            frac.append(ka + (kb - ka) * j / n)
            x.append(x0 + L * j / n)
        x0 += L
        ticks.append((x0, b))
    frac.append(segments[-1][3])
    x.append(x0)
    pieces.append((start, len(frac)))
    return {"segments": segments, "n_first": n_first, "frac": np.array(frac), "x": np.array(x), "ticks": ticks,
            "pieces": pieces}


def slice_points(n: int, k3: float = 0.0):
    """Wannier90's kslice for the Properties k-plane map (kspace.plane: reduced (k1, k2) in [-1/2, 1/2), k3 fixed):
    corner, b1, b2, the 2D mesh (n, n) - Wannier90 makes (n+1)² points, i1 fast - and the indices of the n² of them
    on the map's grid, with their reduced coordinates."""
    corner, b1, b2 = np.array([-0.5, -0.5, float(k3)]), np.array([1.0, 0, 0]), np.array([0, 1.0, 0])
    i1, i2 = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="xy")
    i1, i2 = i1.ravel(), i2.ravel()                                   # i1 fast
    frac = corner[None, :] + (i1 / n)[:, None] * b1[None, :] + (i2 / n)[:, None] * b2[None, :]
    keep = np.where((i1 < n) & (i2 < n))[0]
    return {"corner": corner, "b1": b1, "b2": b2, "n": n, "frac_all": frac, "keep": keep, "frac": frac[keep]}


class Postw90Session:
    """The run's files unpacked once in a temporary folder; one postw90.x run per task (cancellable between polls)."""

    def __init__(self, w90: dict, check=None, log=None, timeout_s: float | None = None, fixed: list | None = None):
        st = status()
        if not st["ok"]:
            raise ValueError(st["message"])
        self.prog = st["program"]
        self.w90, self.seed = dict(w90), w90["seed"]
        self.check = check or (lambda: None)
        self.log = log or (lambda *a, **k: None)
        self.timeout_s = timeout_s
        self.fixed = list(fixed or [])                 # lines every run gets (a spin channel: num_elec_per_state = 1)
        self.efermi = float(w90.get("efermi") or 0.0)
        if not (w90.get("dir") or w90.get("zip")):
            raise ValueError("postw90: the run's postw90 files were not given (no zip or folder)")
        self.dir = tempfile.mkdtemp(prefix="prayoga-p90-")
        self.runs = 0
        src = w90.get("dir")
        if src:
            for x in FILES:
                f = os.path.join(src, f"{self.seed}.{x}")
                if os.path.exists(f):
                    dst = os.path.join(self.dir, os.path.basename(f))
                    try:
                        os.symlink(os.path.abspath(f), dst)
                    except OSError:                    # Windows without the symlink privilege: a copy
                        shutil.copyfile(f, dst)
        else:
            import zipfile
            with zipfile.ZipFile(w90["zip"]) as z:
                z.extractall(self.dir, [n for n in z.namelist() if n.split(".")[-1].lower() in FILES])
        have = {x for x in FILES if os.path.exists(self._f(x))}
        if not {"chk", "eig", "mmn", "win"} <= have:
            raise ValueError(f"postw90: the run's files lack the {', '.join(sorted({'chk', 'eig', 'mmn', 'win'} - have))}")
        self.has_spin = "spn" in have
        self.spin_formatted = False
        if self.has_spin:
            with open(self._f("spn"), "rb") as fh:
                head = fh.read(64)
            self.spin_formatted = bool(head) and all(32 <= b < 127 or b in (9, 10, 13) for b in head)
        self.win = open(self._f("win"), encoding="utf-8", errors="replace").read()

    def _f(self, ext):
        return os.path.join(self.dir, f"{self.seed}.{ext}")

    def _run(self, lines: list, out_name):
        """One postw90.x run with ``lines`` added to the run's .win; ``out_name``: the output file (or a list of them,
        the first required); returns its path (or the list of paths)."""
        names = [out_name] if isinstance(out_name, str) else list(out_name)
        with open(self._f("win"), "w", encoding="utf-8") as fh:
            fh.write(edit_win(self.win, self.fixed + list(lines)))
        outs = [os.path.join(self.dir, n) for n in names]
        for o in outs:
            if os.path.exists(o):
                os.remove(o)
        out = outs[0]
        cmd = list(LAUNCHER or []) + [self.prog, self.seed]
        t0 = time.time()
        with open(os.path.join(self.dir, "postw90.log"), "w") as log:
            env = {**os.environ, "OMP_NUM_THREADS": os.environ.get("OMP_NUM_THREADS", "1"), **ENV}
            p = subprocess.Popen(cmd, cwd=self.dir, stdout=log, stderr=subprocess.STDOUT, env=env)
            try:
                while p.poll() is None:
                    time.sleep(0.5)
                    self.check()
                    if self.timeout_s and time.time() - t0 > self.timeout_s:
                        raise TimeoutError("postw90.x took longer than the time left")
            except BaseException:
                p.kill()
                p.wait()
                raise
        self.runs += 1
        wpout = self._f("wpout")
        tail = open(wpout, errors="replace").read()[-3000:] if os.path.exists(wpout) else ""
        if p.returncode != 0 or "All done" not in tail or not os.path.exists(out):
            msg = [ln.strip() for ln in tail.splitlines() if "Error" in ln or "error" in ln]
            raise ValueError(f"postw90.x failed ({msg[-1] if msg else f'exit code {p.returncode}'})")
        return out if isinstance(out_name, str) else outs

    def _grid(self, energies, kT):
        from .wannierberri import fine_grid
        E = np.asarray(energies, float)
        fine = fine_grid(E, kT) if kT > 0 else E.copy()
        if len(fine) == 1:
            fine = np.array([fine[0], fine[0] + 0.01])
        return fine

    def _smooth(self, E_run, vals, kT, energies):
        from .wannierberri import fermi_smooth
        if kT > 0:
            return fermi_smooth(E_run, vals, kT, np.asarray(energies, float))
        return np.stack([np.interp(energies, E_run, vals[:, c]) for c in range(vals.shape[1])], axis=1)

    def _note_overflow(self, E_run, vals):
        bad = ~np.isfinite(vals).all(axis=1)
        if bad.any():
            self.overflow = sorted(set(getattr(self, "overflow", [])) | {round(float(e), 4) for e in E_run[bad]})

    def ahc(self, nk, energies, *, kT=0.0, adpt=None) -> np.ndarray:
        """(n_E, 3) S/cm: σ_yz, σ_zx, σ_xy at the asked energies (relative to the model's E_F). A value postw90.x could
        not print (asterisks) is NaN; ``self.overflow`` lists those energies (relative to E_F)."""
        fine = self._grid(energies, kT)
        out = self._run(task_lines("ahc", nk, fine + self.efermi, adpt=adpt), f"{self.seed}-ahc-fermiscan.dat")
        E_run, vals = read_scan(out, 3)
        self._note_overflow(E_run - self.efermi, vals)
        return self._smooth(E_run - self.efermi, vals, kT, energies)

    def shc(self, nk, energies, components, *, kT=0.0) -> dict:
        """{(α, β, s): (n_E,)} (ħ/e) S/cm, Qiao's spin current (postw90 3.1 has no other)."""
        if not self.has_spin:
            raise ValueError("postw90: the run kept no .spn (recipe postw90: spin)")
        fine = self._grid(energies, kT)
        res = {}
        for comp in components:
            out = self._run(task_lines("eval_shc", nk, fine + self.efermi, spin_formatted=self.spin_formatted,
                                       shc=comp), f"{self.seed}-shc-fermiscan.dat")
            E_run, vals = read_scan(out, 1)
            self._note_overflow(E_run - self.efermi, vals)
            res[tuple(comp)] = self._smooth(E_run - self.efermi, vals, kT, energies)[:, 0]
        return res

    # -- kpath: bands, Berry curvature, spin Berry curvature along a path ------------------------------------------
    def _kpath_lines(self, segments, n_first):
        return ["kpath = true", f"kpath_num_points = {int(n_first)}", "kpath_bands_colour = none",
                "begin kpoint_path"] + [f"{a} {' '.join(f'{x:.10f}' for x in ka)}  {b} {' '.join(f'{x:.10f}' for x in kb)}"
                                        for a, ka, b, kb in segments] + ["end kpoint_path"]

    def bands_path(self, segments, n_first) -> np.ndarray:
        """Band energies (n_k, num_wann) relative to the model's E_F on Wannier90's path points (``w90_path``)."""
        out = self._run(self._kpath_lines(segments, n_first) + ["kpath_task = bands"], f"{self.seed}-bands.dat")
        blocks, cur = [], []
        for ln in open(out):
            t = ln.split()
            if not t:
                if cur:
                    blocks.append(cur)
                cur = []
                continue
            cur.append(fortran_float(t[1]))
        if cur:
            blocks.append(cur)
        return np.array(blocks, float).T - self.efermi

    def curv_path(self, segments, n_first, efermi: float = 0.0) -> np.ndarray:
        """The Berry curvature of the states below efermi (relative to the model's E_F), (n_k, 3) [Ω_x, Ω_y, Ω_z] in
        Å² with the native sign (postw90 writes -Ω)."""
        out = self._run(self._kpath_lines(segments, n_first)
                        + ["kpath_task = curv", "berry_curv_unit = ang2", f"fermi_energy = {_real(efermi + self.efermi)}"],
                        f"{self.seed}-curv.dat")
        a = np.array([[fortran_float(x) for x in ln.split()] for ln in open(out) if ln.strip()], float)
        return -a[:, 1:4]

    def shc_path(self, segments, n_first, components, efermi: float = 0.0) -> dict:
        """{(α, β, s): (n_k,)} the spin Berry curvature of the states below efermi along the path (Å², Pauli σ;
        Qiao's spin current, fixed Kubo smearing ETA)."""
        if not self.has_spin:
            raise ValueError("postw90: the run kept no .spn (recipe postw90: spin)")
        res = {}
        for a, b, c in components:
            out = self._run(self._kpath_lines(segments, n_first)
                            + ["kpath_task = shc", "berry_curv_unit = ang2", f"fermi_energy = {_real(efermi + self.efermi)}",
                               "kubo_adpt_smr = false", f"kubo_smr_fixed_en_width = {_real(ETA)}", "shc_freq_scan = false",
                               f"shc_alpha = {a + 1}", f"shc_beta = {b + 1}", f"shc_gamma = {c + 1}",
                               f"spn_formatted = {'true' if self.spin_formatted else 'false'}"],
                            f"{self.seed}-shc.dat")
            res[(a, b, c)] = np.array([fortran_float(ln.split()[1]) for ln in open(out) if ln.strip()], float)
        return res

    # -- kslice: Fermi lines (bands), Berry curvature, spin Berry curvature on a plane ------------------------------
    def _kslice_lines(self, task, corner, b1, b2, n1, n2):
        v = lambda x: " ".join(f"{float(y):.10f}" for y in x)   # noqa: E731
        return ["kslice = true", f"kslice_task = {task}", f"kslice_corner = {v(corner)}", f"kslice_b1 = {v(b1)}",
                f"kslice_b2 = {v(b2)}", f"kslice_2dkmesh = {int(n1)} {int(n2)}"]

    def kslice_bands(self, corner, b1, b2, n1, n2, efermi: float = 0.0) -> np.ndarray:
        """Band energies ((n1+1)(n2+1), num_wann) relative to the model's E_F on Wannier90's slice points (i1 fast)."""
        out = self._run(self._kslice_lines("fermi_lines", corner, b1, b2, n1, n2)
                        + [f"fermi_energy = {_real(efermi + self.efermi)}"], f"{self.seed}-kslice-bands.dat")
        e = np.array([fortran_float(ln) for ln in open(out) if ln.strip()], float)
        return e.reshape((n1 + 1) * (n2 + 1), -1) - self.efermi

    def kslice_curv(self, corner, b1, b2, n1, n2, efermi: float = 0.0) -> np.ndarray:
        """Berry curvature of the states below efermi on the slice points, ((n1+1)(n2+1), 3) Å², native sign."""
        out = self._run(self._kslice_lines("curv", corner, b1, b2, n1, n2)
                        + ["berry_curv_unit = ang2", f"fermi_energy = {_real(efermi + self.efermi)}"],
                        f"{self.seed}-kslice-curv.dat")
        a = np.array([[fortran_float(x) for x in ln.split()] for ln in open(out) if ln.strip()], float)
        return -a[:, :3]

    def kslice_shc(self, corner, b1, b2, n1, n2, components, efermi: float = 0.0) -> dict:
        """{(α, β, s): ((n1+1)(n2+1),)} spin Berry curvature of the states below efermi on the slice points."""
        if not self.has_spin:
            raise ValueError("postw90: the run kept no .spn (recipe postw90: spin)")
        res = {}
        for a, b, c in components:
            out = self._run(self._kslice_lines("shc", corner, b1, b2, n1, n2)
                            + ["berry_curv_unit = ang2", f"fermi_energy = {_real(efermi + self.efermi)}",
                               "kubo_adpt_smr = false", f"kubo_smr_fixed_en_width = {_real(ETA)}", "shc_freq_scan = false",
                               f"shc_alpha = {a + 1}", f"shc_beta = {b + 1}", f"shc_gamma = {c + 1}",
                               f"spn_formatted = {'true' if self.spin_formatted else 'false'}"],
                            f"{self.seed}-kslice-shc.dat")
            res[(a, b, c)] = np.array([fortran_float(ln) for ln in open(out) if ln.strip()], float)
        return res

    # -- dos, kubo, boltzwann -------------------------------------------------------------------------------------
    def dos(self, nk, energies, *, smearing: float | None = None) -> np.ndarray:
        """DOS (n_E,) states/eV/cell at the energies (relative to E_F; uniform grid) on the mesh nk; ``smearing``:
        a Gaussian of standard deviation σ (eV; Wannier90's width is √2 σ: its Gaussian is exp(-x²)/√π), or None for
        postw90's adaptive smearing."""
        E = np.asarray(energies, float) + self.efermi
        step = (E[-1] - E[0]) / (len(E) - 1) if len(E) > 1 else 0.01
        # postw90 bins (no smearing) where the width is below 2 bins: its own grid fine enough, then interpolated
        step = min(step, np.sqrt(2) * float(smearing) / 4 if smearing is not None else 0.005)
        lines = ["dos = true", "dos_task = dos_plot", "dos_kmesh = " + " ".join(str(int(n)) for n in nk),
                 f"dos_energy_min = {_real(E[0])}", f"dos_energy_max = {_real(E[-1] + 0.5 * step)}",
                 f"dos_energy_step = {_real(step)}"]
        lines += ["dos_adpt_smr = true", "dos_smr_type = gauss"] if smearing is None else \
            ["dos_adpt_smr = false", "dos_smr_type = gauss", f"dos_smr_fixed_en_width = {_real(np.sqrt(2) * float(smearing))}"]
        out = self._run(lines, f"{self.seed}-dos.dat")
        a = np.array([[fortran_float(x) for x in ln.split()] for ln in open(out) if ln.strip()], float)
        return np.interp(E, a[:, 0], a[:, 1])

    def kubo(self, nk, freqs, *, efermi: float = 0.0, smearing: float | None = None,
             eigval_max: float | None = None) -> dict:
        """Optical conductivity (S/cm) on the frequency grid (eV, uniform, from 0 or above): {"S": {ab: complex
        (n_ω,)} for the 6 symmetric components (xx yy zz xy xz yz), "A": {ab: complex} for the 3 antisymmetric ones
        (yz zx xy), "jdos": (n_ω,)} at the Fermi energy efermi (relative); ``smearing`` fixed (eV) or None (adaptive);
        eigval_max (relative, eV) leaves out the states above it."""
        w = np.asarray(freqs, float)
        step = (w[-1] - w[0]) / (len(w) - 1) if len(w) > 1 else 0.01
        lines = ["berry = true", "berry_task = kubo", "berry_kmesh = " + " ".join(str(int(n)) for n in nk),
                 f"fermi_energy = {_real(efermi + self.efermi)}", f"kubo_freq_min = {_real(w[0])}",
                 f"kubo_freq_max = {_real(w[-1] + 0.5 * step)}", f"kubo_freq_step = {_real(step)}"]
        lines += ["kubo_adpt_smr = true"] if smearing is None else \
            ["kubo_adpt_smr = false", f"kubo_smr_fixed_en_width = {_real(float(smearing))}"]
        if eigval_max is not None:
            lines.append(f"kubo_eigval_max = {_real(eigval_max + self.efermi)}")
        S = ["xx", "yy", "zz", "xy", "xz", "yz"]
        A = ["yz", "zx", "xy"]
        names = [f"{self.seed}-kubo_S_{c}.dat" for c in S] + [f"{self.seed}-kubo_A_{c}.dat" for c in A] + \
            [f"{self.seed}-jdos.dat"]
        outs = self._run(lines, names)

        def read(path):
            a = np.array([[fortran_float(x) for x in ln.split()] for ln in open(path) if ln.strip()], float)
            return a
        out = {"S": {}, "A": {}}
        for c, path in zip(S + A, outs[:9]):
            a = read(path)
            val = np.interp(w, a[:, 0], a[:, 1]) + 1j * np.interp(w, a[:, 0], a[:, 2])
            (out["S"] if path.endswith(f"_S_{c}.dat") else out["A"])[c] = val
        a = read(outs[9])
        out["jdos"] = np.interp(w, a[:, 0], a[:, 1])
        return out

    def boltzwann(self, nk, mu, temperatures, *, tau_fs: float, tdf_step: float = 0.01,
                  tdf_smearing: float | None = None) -> dict:
        """BoltzWann (constant relaxation time ``tau_fs``): {"mu" (n_mu,) relative, "T" (n_T,), "sigma" (n_mu, n_T, 3,
        3) S/m, "seebeck" (n_mu, n_T, 3, 3) V/K, "kappa" (n_mu, n_T, 3, 3) W/m/K (BoltzWann's K: the electronic thermal
        conductivity needs the Wiedemann-Franz correction, see Wannier90's docs)} on uniform mu and T grids."""
        mu = np.asarray(mu, float) + self.efermi
        T = np.asarray(temperatures, float)
        mstep = (mu[-1] - mu[0]) / (len(mu) - 1) if len(mu) > 1 else 0.01
        tstep = (T[-1] - T[0]) / (len(T) - 1) if len(T) > 1 else 1.0
        lines = ["boltzwann = true", "boltz_kmesh = " + " ".join(str(int(n)) for n in nk),
                 f"boltz_mu_min = {_real(mu[0])}", f"boltz_mu_max = {_real(mu[-1] + 0.5 * mstep)}",
                 f"boltz_mu_step = {_real(mstep)}", f"boltz_temp_min = {_real(T[0])}",
                 f"boltz_temp_max = {_real(T[-1] + 0.5 * tstep)}", f"boltz_temp_step = {_real(tstep)}",
                 f"boltz_relax_time = {_real(float(tau_fs))}", f"boltz_tdf_energy_step = {_real(float(tdf_step))}"]
        if tdf_smearing is not None:
            lines.append(f"boltz_tdf_smr_fixed_en_width = {_real(float(tdf_smearing))}")
        outs = self._run(lines, [f"{self.seed}_elcond.dat", f"{self.seed}_seebeck.dat", f"{self.seed}_kappa.dat",
                                 f"{self.seed}_sigmas.dat"])

        def read(path):
            return np.array([[fortran_float(x) for x in ln.split()] for ln in open(path)
                             if ln.strip() and not ln.lstrip().startswith("#")], float)
        sym6 = [(0, 0), (0, 1), (1, 1), (0, 2), (1, 2), (2, 2)]          # xx xy yy xz yz zz
        el, sb, ka = read(outs[0]), read(outs[1]), read(outs[2])
        ss = read(outs[3]) if os.path.exists(outs[3]) else None
        mus, Ts = np.unique(np.round(el[:, 0], 8)), np.unique(np.round(el[:, 1], 6))

        def tensor(a, full):
            t = np.zeros((len(mus), len(Ts), 3, 3))
            for row in a:
                i, j = int(np.argmin(np.abs(mus - row[0]))), int(np.argmin(np.abs(Ts - row[1])))
                if full:
                    t[i, j] = np.asarray(row[2:11]).reshape(3, 3)
                else:
                    for (p, q), v in zip(sym6, row[2:8]):
                        t[i, j, p, q] = t[i, j, q, p] = v
            return t
        out = {"mu": mus - self.efermi, "T": Ts, "sigma": tensor(el, False), "seebeck": tensor(sb, True),
               "kappa": tensor(ka, False)}
        if ss is not None:
            out["sigma_s"] = tensor(ss, False)          # σ·S (A/m/K): BoltzWann's S = −σ⁻¹ (σS)
        return out

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def seebeck_from(sigma, sigma_s):
    """BoltzWann's Seebeck tensor S = −σ⁻¹ (σS) at each (μ, T) (V/K); a singular σ (a 2D cell's out-of-plane row, or
    no carriers) is inverted where it can be (pseudo-inverse: zero where σ is zero)."""
    out = np.zeros_like(sigma)
    for idx in np.ndindex(sigma.shape[:2]):
        s = sigma[idx]
        scale = float(np.abs(s).max())
        if scale > 0:
            out[idx] = -np.linalg.pinv(s, rcond=1e-10) @ sigma_s[idx]
    return out


class CollinearSession:
    """A collinear run's two spin channels (<seed>_up, <seed>_dn: one spinless set of files each), unpacked once;
    each task runs on both with num_elec_per_state = 1 (one electron per state) and the channels are added. Only the
    tasks whose outputs add up channel by channel: the DOS and BoltzWann (σ, σS and K add; S = −σ⁻¹ (σS) of the
    sums)."""
    CHANNELS = (("up", "_up"), ("down", "_dn"))

    def __init__(self, w90: dict, check=None, log=None, timeout_s: float | None = None):
        if not (w90.get("dir") or w90.get("zip")):
            raise ValueError("postw90: the run's postw90 files were not given (no zip or folder)")
        self.w90, self.seed = dict(w90), w90["seed"]
        self.efermi = float(w90.get("efermi") or 0.0)
        self.dir = None
        src = w90.get("dir")
        if not src:
            import zipfile
            self.dir = src = tempfile.mkdtemp(prefix="prayoga-p90c-")
            with zipfile.ZipFile(w90["zip"]) as z:
                z.extractall(src, [n for n in z.namelist() if n.split(".")[-1].lower() in FILES])
        self.channels = {}
        try:
            for name, suf in self.CHANNELS:
                if not os.path.exists(os.path.join(src, f"{self.seed}{suf}.win")):
                    raise ValueError(f"postw90: a collinear run's files lack the {name} channel ({self.seed}{suf}.*)")
                cw = {k: v for k, v in w90.items() if k != "zip"}
                cw.update(dir=src, seed=f"{self.seed}{suf}")
                self.channels[name] = Postw90Session(cw, check=check, log=log, timeout_s=timeout_s,
                                                     fixed=["num_elec_per_state = 1"])
        except BaseException:
            self.close()
            raise
        self.has_spin, self.spin_formatted = False, False
        self.last = {}                                  # the channels of the last task, for the result

    @property
    def runs(self):
        return sum(s.runs for s in self.channels.values())

    def dos(self, nk, energies, *, smearing: float | None = None) -> np.ndarray:
        self.last = {c: s.dos(nk, energies, smearing=smearing) for c, s in self.channels.items()}
        return self.last["up"] + self.last["down"]

    def boltzwann(self, nk, mu, temperatures, **kw) -> dict:
        per = {c: s.boltzwann(nk, mu, temperatures, **kw) for c, s in self.channels.items()}
        up, dn = per["up"], per["down"]
        if up["sigma"].shape != dn["sigma"].shape or "sigma_s" not in up or "sigma_s" not in dn:
            raise ValueError("postw90.x: the spin channels' BoltzWann outputs do not match (no _sigmas.dat?)")
        out = {"mu": up["mu"], "T": up["T"]}
        for k in ("sigma", "sigma_s", "kappa"):
            out[k] = up[k] + dn[k]
        out["seebeck"] = seebeck_from(out["sigma"], out["sigma_s"])
        self.last = {c: {k: per[c][k] for k in ("sigma", "seebeck", "kappa")} for c in per}
        return out

    def kubo(self, nk, freqs, **kw) -> dict:
        """The interband Kubo-Greenwood σ of a collinear run: dipole transitions keep the spin, so σ^S, σ^A and the
        JDOS are the sums of the two channels'; ``last`` keeps each channel's.

        Spin factor (issue 40, measured with postw90.x 3.1.0 on silicon sp3): for a spinless run postw90's kubo counts
        two electrons per state whatever num_elec_per_state says (its DOS and BoltzWann follow num_elec_per_state; its
        kubo does not - the JDOS integrates to 2 x N_occ x N_empty per cell volume with 1 and with 2). So each channel's
        output is halved here: one channel's own σ and JDOS, and two identical channels give the spinless run's."""
        per = {}
        for c, s in self.channels.items():
            o = s.kubo(nk, freqs, **kw)
            per[c] = {"S": {k: v / 2 for k, v in o["S"].items()}, "A": {k: v / 2 for k, v in o["A"].items()},
                      "jdos": o["jdos"] / 2}
        up, dn = per["up"], per["down"]
        out = {part: {c: up[part][c] + dn[part][c] for c in up[part]} for part in ("S", "A")}
        out["jdos"] = up["jdos"] + dn["jdos"]
        self.last = per
        return out

    def __getattr__(self, name):
        if name in ("ahc", "shc", "bands_path", "curv_path", "shc_path", "kslice_bands", "kslice_curv", "kslice_shc"):
            raise ValueError(f"postw90 engine: {name} is not available for a collinear run (two spinless channels) - "
                             "the DOS and Boltzmann transport are; or use the native engine")
        raise AttributeError(name)

    def close(self):
        for s in self.channels.values():
            s.close()
        if self.dir:
            shutil.rmtree(self.dir, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


# -- for the calculators ------------------------------------------------------------------------------------------
def session_for(ctx, model, res, *, spin: bool = False, collinear: bool = False):
    """A session on the model's Wannier run's own files (the w90 route only: refused with the reason otherwise), its
    E_F the model's (a warning when the run's differs). collinear: the calculator takes a collinear run (a
    CollinearSession on its two channels); refused otherwise."""
    from .wannierberri import choose_route
    choose_route("w90", ctx.w90, spin=spin, model=model, collinear_ok=collinear)
    w90 = dict(ctx.w90)
    ef = float(getattr(model, "efermi", 0.0) or 0.0)
    if w90.get("efermi") is not None and abs(float(w90["efermi"]) - ef) > 1e-6:
        res.warnings.append(f"The run's E_F ({w90['efermi']} eV) and the model's ({ef} eV) differ: the model's is "
                            "used.")
    w90["efermi"] = ef
    if w90.get("collinear"):
        res.notes.append("A collinear run: postw90.x on each spin channel (one electron per state), the two added.")
        return CollinearSession(w90, check=ctx.check, log=ctx.log)
    return Postw90Session(w90, check=ctx.check, log=ctx.log)


def record(ctx, session, **extra) -> None:
    """What engine_info keeps of a postw90 calculation."""
    ctx.engine_info.update({"engine": NAME, "version": status().get("version"), "route": "w90",
                            "runs": session.runs, "efermi_shift": session.efermi, "symmetrised": False,
                            **({"spin_channels": ["up", "down"]} if isinstance(session, CollinearSession) else {}),
                            "files": {k: session.w90.get(k) for k in ("job", "seed", "file") if session.w90.get(k)},
                            **extra})

