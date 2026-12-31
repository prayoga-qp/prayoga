# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Quantum Materials (SKFitter): limits, the fit set-up, and the jobs of the first three desktop screens.

The web version runs the released SKFitter package (``skfitter`` 1.1.x from PyPI, the version pinned in pyproject.toml):
``skfitter.workflow`` (the Qt-free job functions, formerly PRAYOGA's ``skfitter_jobs``), ``skfitter.structure`` (the
lattice views) and ``skfitter.core`` (the ``SKFitter`` class). The few things PRAYOGA needs that SKFitter does not
provide are PRAYOGA's own stand-ins, defined here (``_Engine``): the plot colours AXIS / INK, ``Cancelled`` and
``working_directory`` for the retired property queue, ``unit_hint`` (retired path only) and ``export_wannier`` (through
``skfitter.wannier``). Steps:

  1. DFT data     ``skfitter.dft``    read the uploaded VASP / Quantum ESPRESSO files (``prepare_project``); the band
                                      plot is drawn from the cached data by the API (``band_view``)
  2. Fit set-up   ``skfitter.model``  build the model: its free parameters, default starting values and bounds
                  ``skfitter.fit``    run the fit (``run_fit_job``) - Cancel keeps the best parameters found so far
                  ``skfitter.load``   attach a saved parameter file to the model without refitting (``load_fit_job``)
  3. Fit result   the fit plot, errors and fitted parameters, and the desktop's output files
  4. Export & properties
                  ``skfitter.export``      the Wannier90 files of the fitted model (``export_wannier``: skfitter.wannier)
                  ``skfitter.properties``  the band check DFT / TB / Wannier (``run_property``). Berry curvature, AHC,
                                           SHC and SHC vs T moved to Properties (phase M3f): new specs of those are
                                           refused, runs made before stay viewable.

Saved fits and project tables made with PRAYOGA's old in-repo engine (integral names shared by all element pairs,
``v_dds_0``) are converted to SKFitter's element-pair names when they are used (``convert_legacy``,
``SKFitter.convert_legacy_params``).

A job works in a project folder made in its work folder, laid out like the desktop's: the uploaded DFT files under
the names ``skfitter.workflow.PROJECT_FILES`` gives them, and ``dft_cache.npz`` from the ``skfitter.dft`` job.
"""
from __future__ import annotations

import contextlib
import io
import json
import math
import os
import threading
import zipfile
from collections import OrderedDict
from typing import Dict, Optional

import numpy as np

from ..entitlements import LimitError, LimitSpec, at_most, raise_default, register, require
from . import JobKind, register_job
from prayoga_sk.setup import (CFG_KEYS, DEFAULTS, EXTRA_FIT_OPTS, EXTRA_KPOINTS_DEFAULTS, FIT_FLOATS,  # noqa: F401
                              MAX_WINDOW_BANDS, _extra_sites, _mixing_elements, fit_options, fits_off_path,
                              normalize_cfg)

register(
    LimitSpec("skfitter.enabled", "Tight Binding (Slater-Koster)", "bool", False, {"base": True, "advanced": True}),
    LimitSpec("skfitter.differential_evolution", "Differential evolution fits", "bool", False,
              {"base": False, "advanced": True}),
    LimitSpec("skfitter.max_ls_starts", "Least-squares starts per fit", "int", 2, {"base": 8, "advanced": 32},
              help="SKFitter's n_starts: independent least-squares runs from different starting points."),
    LimitSpec("skfitter.max_ls_evaluations", "Evaluations per least-squares run", "int", 100,
              {"base": 300, "advanced": 2000}, help="SKFitter's refine_max_nfev."),
    LimitSpec("skfitter.max_de_iterations", "Differential evolution iterations", "int", 0,
              {"base": 0, "advanced": 100}),
    LimitSpec("skfitter.max_de_popsize", "Differential evolution population size", "int", 0,
              {"base": 0, "advanced": 15}),
    # property calculations: properties.geometric.enabled and properties.max_kpoints (products/properties.py)
    # the size of a material: applies to the fits and to the structure / neighbour / parameter views
    LimitSpec("skfitter.max_cell_atoms", "Atoms in the unit cell", "int", 4, {"base": 8, "advanced": 200},
              unit="atoms", help="Atoms in the cell of the DFT calculation: fits and the lattice views."),
    LimitSpec("skfitter.max_shells", "Neighbour shells", "int", 3, {"base": 5, "advanced": 16},
              unit="shells", help="SKFitter's n_neighbors: distinct neighbour distances whose hoppings are fitted."),
    LimitSpec("skfitter.max_basis", "Tight-binding size (orbitals × spin)", "int", 18, {"base": 48, "advanced": 1024},
              unit="states", help="Hamiltonian dimension of the model: orbitals in the cell (extra sites included), doubled "
                                  "with spin-orbit coupling or magnetism. Defect and vacancy supercells need several "
                                  "hundred (a magnetic transition-metal oxide supercell with d and p orbitals: ~750); "
                                  "above the plan, an "
                                  "admin can give one user more (Admin → Users → limits)."),
    # the lattice views (drawn in the browser)
    LimitSpec("skfitter.structure_view", "Lattice structure views", "bool", False, {"base": True, "advanced": True},
              help="The lattice, neighbour and parameter-map views of the DFT data, fit set-up and fit result."),
    LimitSpec("skfitter.view_max_atoms", "Lattice views: atoms drawn", "int", 200, {"base": 500, "advanced": 5000},
              unit="atoms", help="Atoms drawn in a lattice view, supercell repeats included."),
    LimitSpec("skfitter.view_max_repeat", "Lattice views: supercell repeats per axis", "int", 3,
              {"base": 6, "advanced": 12}),
    LimitSpec("skfitter.view_max_bonds", "Lattice views: bonds drawn", "int", 500, {"base": 1000, "advanced": 20000},
              unit="bonds", help="Bonds drawn in a lattice view, supercell repeats included."),
)
# audit bug 9: the Advanced plan allowed 400 states, which refuses magnetic defect supercells (several hundred); an
# Advanced plan still at the old default moves to the new one (an admin's own value stays)
raise_default("skfitter.max_basis", "advanced", 400, 1024)
VIEW_LIMITS = ("skfitter.structure_view", "skfitter.max_cell_atoms", "skfitter.max_shells", "skfitter.max_basis",
               "skfitter.view_max_atoms", "skfitter.view_max_repeat", "skfitter.view_max_bonds")

CACHE_NAME = "dft_cache.npz"
# DFT files beyond SKFitter's PROJECT_FILES (role -> name in the project folder). Quantum ESPRESSO only:
#   qe_projwfc_down          the spin-down projections of an LSDA run
#   qe_spin, qe_spin_1..3    the spin texture of the k-path: bands.x (lsigma) filband and its .1 .2 .3 ([dft] spin)
#   extra_*                  band data off the k-path ([dft.extra]): the pw.x XML of a bands run at listed k-points
#                            from the same SCF, optionally its input, projwfc.x file and bands.x spin texture
# VASP's spin texture is read from vasprun.xml (a non-collinear run with LORBIT >= 10); VASP has no off-path data yet.
EXTRA_FILES = {"espresso": {
    "qe_projwfc_down": "qe_projwfc_down",
    "qe_spin": "qe_spin", "qe_spin_1": "qe_spin.1", "qe_spin_2": "qe_spin.2", "qe_spin_3": "qe_spin.3",
    "extra_xml": "extra_bands.xml", "extra_bands_in": "extra_bands.in", "extra_projwfc": "extra_projwfc_up",
    "extra_spin": "extra_spin", "extra_spin_1": "extra_spin.1", "extra_spin_2": "extra_spin.2",
    "extra_spin_3": "extra_spin.3"}}
EXTRA_LABELS = {
    "qe_projwfc_down": "projwfc.x filproj, spin down",
    "qe_spin": "Spin texture: bands.x filband (energies)", "qe_spin_1": "Spin texture: filband.1 (σx)",
    "qe_spin_2": "Spin texture: filband.2 (σy)", "qe_spin_3": "Spin texture: filband.3 (σz)",
    "extra_xml": "Off-path k-points: pw.x XML (bands run)", "extra_bands_in": "Off-path k-points: bands input (pw.x)",
    "extra_projwfc": "Off-path k-points: projwfc.x filproj",
    "extra_spin": "Off-path spin texture: bands.x filband", "extra_spin_1": "Off-path spin texture: filband.1 (σx)",
    "extra_spin_2": "Off-path spin texture: filband.2 (σy)", "extra_spin_3": "Off-path spin texture: filband.3 (σz)"}
SPIN_SETS = {"path": ("qe_spin", "qe_spin_1", "qe_spin_2", "qe_spin_3"),
             "extra": ("extra_spin", "extra_spin_1", "extra_spin_2", "extra_spin_3")}


def file_group(role: str) -> str:
    """The panel of the web DFT step a file role belongs to: "" (the bands run), "spin" or "extra"."""
    return "spin" if role.startswith("qe_spin") else "extra" if role.startswith("extra_") else ""


def engine_cfg(cfg: dict, project_dir: str) -> dict:
    """The set-up as SKFitter's build_fitter takes it: the web keys extra_kpoints / spin_texture become
    cfg["extra_data"] (the off-path files in the project folder; SKFitter's [dft.extra]) and cfg["spin_data"] ([dft]
    spin). Neither is part of SKFitter's config_signature, so saved fits load with or without them."""
    out = {k: v for k, v in cfg.items() if k not in ("extra_kpoints", "spin_texture")}
    names = EXTRA_FILES["espresso"]

    def here(role):
        p = os.path.join(project_dir, names[role])
        return p if os.path.isfile(p) else None

    if here("extra_xml") and fits_off_path(cfg):
        ek = {**EXTRA_KPOINTS_DEFAULTS, **(cfg.get("extra_kpoints") or {})}
        ed = {"xml": here("extra_xml"), "weight": float(ek["weight"]), "holdout": float(ek["holdout"]),
              "seed": int(ek["seed"])}
        for key, role in (("projwfc", "extra_projwfc"), ("bands_in", "extra_bands_in")):
            if here(role):
                ed[key] = here(role)
        if cfg.get("spin_texture") and here("extra_spin"):
            ed["spin"] = here("extra_spin")
        out["extra_data"] = ed
    if cfg.get("spin_texture"):
        vasprun = os.path.join(project_dir, _J().PROJECT_FILES["vasp"]["vasprun"])
        if here("qe_spin"):
            out["spin_data"] = {"code": "espresso", "path": here("qe_spin")}
        elif os.path.isfile(vasprun):
            out["spin_data"] = {"code": "vasp", "path": vasprun}
        else:
            raise ValueError("The spin texture is switched on, but the DFT step has no spin texture files (bands.x "
                             "filband and its .1, .2, .3).")
    return out


def check_side_data(dft: dict, cfg: dict, opts: Optional[dict] = None) -> None:
    """The off-path k-points and the spin texture of a set-up against the DFT files chosen (and the spin weight)."""
    files = dft.get("files") or {}
    if cfg.get("extra_kpoints") and not files.get("extra_xml"):
        raise ValueError("Off-path k-points are set up, but the DFT step has no off-path bands run (pw.x XML).")
    if files.get("extra_xml") and fits_off_path(cfg) and (cfg.get("model_states_only") or float(cfg.get("scissor") or 0.0)):
        raise ValueError("Off-path k-points cannot be fitted together with 'Fit only DFT states of the model's "
                         "orbitals' or a scissor shift (yet): switch those off, or do not fit the off-path points.")
    if cfg.get("spin_texture") and dft.get("code") == "espresso" and not files.get("qe_spin"):
        raise ValueError("The spin texture is switched on, but the DFT step has no spin texture files (bands.x "
                         "filband and its .1, .2, .3).")
    if cfg.get("spin_texture") and not cfg.get("include_soc"):
        raise ValueError("The spin texture is fitted only with spin-orbit coupling on (a spinor model).")
    check_spin_weight(cfg, opts)


def check_spin_weight(cfg: dict, opts: Optional[dict]) -> None:
    if opts and float(opts.get("spin_weight") or 0.0) > 0 and not cfg.get("spin_texture"):
        raise ValueError("Weighting the spin texture needs the DFT spin texture: add its files in the DFT step and "
                         "switch it on in the set-up, or leave the spin weight at 0.")


FILE_TIME_NS = 1_700_000_000 * 10 ** 9      # every job gives the DFT files this mtime, so the DFT cache is recognised


class _Engine:
    """``skfitter.workflow`` plus PRAYOGA's stand-ins: what the server calls ``J``. Names PRAYOGA defines here win;
    every other name is looked up in ``skfitter.workflow`` (SKFitter stays a standalone code that PRAYOGA uses, like
    Quantum ESPRESSO or Wannier90: PRAYOGA-only helpers live in PRAYOGA)."""

    # the plot colours of PRAYOGA's web plots (the desktop program's palette)
    INK = "#0b0b0b"
    AXIS = "#c3c2b7"

    def __init__(self):
        import skfitter.workflow as W
        self._W = W
        # the exception the engine raises inside a long computation when ``cancelled()`` says so; PRAYOGA must catch
        # the engine's own class (a PRAYOGA copy would not be caught)
        self.Cancelled = getattr(W, "Cancelled", None) or type("Cancelled", (BaseException,), {})

    def __getattr__(self, name):
        return getattr(self._W, name)

    # the fitter of a project folder gets its off-path band data and spin texture (SKFitter's cfg["extra_data"] /
    # cfg["spin_data"], from the files in the folder and the web set-up's extra_kpoints / spin_texture: engine_cfg)
    def build_fitter(self, cfg, project_dir):
        return self._W.build_fitter(engine_cfg(cfg, project_dir), project_dir)

    def run_fit_job(self, cfg, opts, initial, bounds, project_dir, *args, **kwargs):
        return self._W.run_fit_job(engine_cfg(cfg, project_dir), opts, initial, bounds, project_dir, *args, **kwargs)

    def load_fit_job(self, cfg, project_dir, *args, **kwargs):
        return self._W.load_fit_job(engine_cfg(cfg, project_dir), project_dir, *args, **kwargs)

    @staticmethod
    @contextlib.contextmanager
    def working_directory(path):
        """WannierBerri writes its scratch files to the current directory; keep them inside the project folder."""
        old = os.getcwd()
        os.makedirs(path, exist_ok=True)
        os.chdir(path)
        try:
            yield
        finally:
            os.chdir(old)

    def export_wannier(self, fitter, seed, project_dir, kmesh=None, log=print, tol_meV=1.0, with_info=False):
        """The fitted model as Wannier90 files through ``skfitter.wannier.export``: {"tb", "hr", "centres"} paths
        (and "npz"). Orthogonal models are exact (``kmesh`` unused); a non-orthogonal model's Löwdin H(R) is sampled
        on ``kmesh`` ("auto" or None: raised until the bands near E_F agree to ``tol_meV``). ``with_info``: also
        export()'s info (mesh used, meshes tried, n_R, ...)."""
        import datetime

        from skfitter import wannier as SW
        mesh = "auto" if kmesh in (None, "auto") else [int(k) for k in kmesh]
        # SKFitter >= 1.1.4 samples a non-orthogonal model's Löwdin H(R) with 1 along every direction it does not hop
        # in (a 2D layer's vacuum direction) - automatic or given mesh (reduced, with export()'s mesh_note)
        with self._W.captured(log):
            info = SW.export(fitter, project_dir, seed, mesh=mesh, formats=("npz", "hr", "tb"), log=log,
                             tol=float(tol_meV) * 1e-3)
        info["mesh_note"] = info.get("mesh_note") or ""
        paths = {r: info["files"][r] for r in ("tb", "hr", "centres", "npz") if r in info["files"]}
        missing = [r for r in ("tb", "hr", "centres") if r not in paths]
        if missing:
            raise ValueError(f"the Wannier90 {', '.join(missing)} file(s) were not written "
                             f"({info.get('skipped') or 'too large'}: the model is too large for text files)")
        self._W.update_sidecar(project_dir, seed, wannier_export={
            "kmesh": None if info["mesh"] is None else [int(k) for k in info["mesh"]],
            "exact": info["mesh"] is None, "n_R": int(info["n_R"]),
            "time": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")})
        return (paths, info) if with_info else paths

    def run_property(self, fitter, spec, project_dir, seed, progress, log, cancelled) -> dict:
        """The retired property queue. Its one remaining spec, the band check of the Wannier export ("bands"), is
        PRAYOGA's: SKFitter 1.1 computes properties from the SK Hamiltonian only and checks an export with
        ``skfitter.wannier.compare_bands`` (the written model read back, against SKFitter's bands and the DFT bands),
        which is what runs here - WannierBerri is no longer needed for it. Other specs go to SKFitter."""
        import time
        if spec.get("kind") != "bands":
            return self._W.run_property(fitter, spec, project_dir, seed, progress, log, cancelled)
        from skfitter import wannier as SW
        t0 = time.time()
        tag = self.property_tag(spec)
        png = os.path.join(project_dir, f"{seed}_{tag}.png")
        hr = os.path.join(project_dir, f"{seed}_hr.dat")
        progress(-1, "band check of the written Wannier90 model")
        with self._W.captured(log):
            rep = SW.compare_bands(fitter, hr, png=png, title=f"{seed}: SKFitter vs the exported Wannier90 model")
        d = rep["vs_dft_path"]
        summary = [("Wannier functions / R blocks", f"{rep['num_wann']} / {rep['n_R']}")]
        for name, v in rep["sets"].items():
            summary.append((f"written - SKFitter, {name} ({v['n_k']} k)",
                            f"RMS {v['rms_meV']:.3g} meV, max {v['max_meV']:.3g} meV "
                            f"(within 1 eV of E_F: {v['rms_near_fermi_meV']:.3g} / {v['max_near_fermi_meV']:.3g} meV)"))
        summary.append(("RMSE vs DFT on the path", f"SKFitter {d['skfitter_rmse_meV']:.2f} meV, written model "
                                                  f"{d['written_rmse_meV']:.2f} meV"))
        notes = ["The written model should reproduce SKFitter's bands to well below 1 meV; a larger difference "
                 "means the export k-mesh is too coarse for the hopping range (non-orthogonal models)."]
        return {"tag": tag, "label": self.property_label(spec), "fig": None, "png": png, "dat": None,
                "table": {"headers": [], "rows": [], "n_total": 0}, "summary": summary, "notes": notes,
                "spec": spec, "elapsed": time.time() - t0, "res": rep}

    def property_label(self, spec: dict) -> str:
        if spec.get("kind") == "bands":
            return "DFT / TB / Wannier bands - band check of the Wannier90 export"
        return self._W.property_label(spec)

    def property_tag(self, spec: dict) -> str:
        return "wb_bands" if spec.get("kind") == "bands" else self._W.property_tag(spec)

    @staticmethod
    def unit_hint(results: dict) -> str:
        """Retired property queue only: compare AHC from the SK route and from WannierBerri at E_F = 0 and explain
        a factor of ~100 (S/cm vs S/m)."""
        sk = next((r for r in results.values() if r["spec"]["kind"] == "ahc" and r["spec"]["source"] == "sk"
                   and r["spec"].get("component", "z") == "z"), None)
        wb = next((r for r in results.values() if r["spec"]["kind"] == "ahc" and r["spec"]["source"] == "wb"), None)
        if not sk or not wb:
            return ""
        try:
            a = np.loadtxt(sk["dat"])
            b = np.loadtxt(wb["dat"])
            sa = float(np.interp(0.0, a[:, 0], a[:, 1]))
            sb = float(np.interp(0.0, b[:, 0], b[:, 1]))
        except Exception:  # noqa: BLE001
            return ""
        if abs(sa) < 1e-9 or abs(sb) < 1e-9:
            return ""
        r = sb / sa
        if 80 < abs(r) < 125:
            return f"WannierBerri / SK ratio at E_F = {r:.0f}: WannierBerri is reporting S/m (divide by 100 for S/cm)."
        return f"WannierBerri / SK ratio at E_F = {r:.3g} (SK: fitted-band or all-band sum, see the options used)."


_ENGINE: Optional[_Engine] = None


def _J() -> _Engine:
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = _Engine()
    return _ENGINE


def engine_version() -> str:
    """The SKFitter release the server runs (recorded with every fit)."""
    import skfitter
    return str(getattr(skfitter, "__version__", "?"))


# == old parameter names ==========================================================================================
def has_legacy(params) -> bool:
    """Whether ``params`` (names -> anything) use the old engine's names (integrals shared by all element pairs, or
    the split-p integral names): they must be converted on the model before use."""
    from skfitter import core as C
    if not params:
        return False
    d = {str(k): 0.0 for k in params}
    return C.migrate_legacy_keys(d).keys() != d.keys() or bool(C.has_legacy_hoppings(d))


def convert_legacy(fitter, params: dict, settings: Optional[dict] = None) -> dict:
    """{name: value} of the old engine -> the names of ``fitter``'s model (``SKFitter.convert_legacy_params``); names
    that are already new pass unchanged."""
    if not params or not has_legacy(params):
        return dict(params or {})
    return dict(fitter.convert_legacy_params({k: float(v) for k, v in params.items()}, settings))


def convert_legacy_table(fitter, initial: dict, bounds: dict, log=print) -> tuple:
    """Starting values and bounds of a parameter table with old names (a project saved before the engine swap) on
    the names of ``fitter``'s model: start, lower and upper are converted as three parameter sets; a bound pair that
    the conversion turns round is put back in order."""
    if not has_legacy({**(initial or {}), **(bounds or {})}):
        return initial, bounds
    ini = convert_legacy(fitter, initial or {})
    lo = convert_legacy(fitter, {k: b[0] for k, b in (bounds or {}).items()})
    hi = convert_legacy(fitter, {k: b[1] for k, b in (bounds or {}).items()})
    bnd = {k: sorted([float(lo[k]), float(hi[k])]) for k in lo if k in hi}
    keys = set(fitter._get_param_keys())
    log(f"[prayoga] converted the parameter table from the old engine's names: {len(initial or {})} starting values "
        f"-> {sum(k in keys for k in ini)} of this model's {len(keys)} parameters")
    return ({k: v for k, v in ini.items() if k in keys}, {k: v for k, v in bnd.items() if k in keys})


# == limits ======================================================================================================
# fit options SKFitter takes beyond the GUI's DEFAULT_FIT_OPTS (fit_kwargs): convergence tolerance, the floor of the
# overlap matrix's smallest eigenvalue (non-orthogonal models); ``workers`` is the server's to set, not the user's
def check_fit_options(opts: dict, limits: dict) -> dict:
    """SKFitter fit options checked (prayoga_sk.setup.fit_options: unknown keys refused with their names, defaults
    filled) and against the user's limits."""
    require(limits, "skfitter.enabled")
    o = fit_options(opts)
    if o["method"] == "de":
        require(limits, "skfitter.differential_evolution")
        at_most(limits, "skfitter.max_de_iterations", o["maxiter"])
        at_most(limits, "skfitter.max_de_popsize", o["popsize"])
    else:
        at_most(limits, "skfitter.max_ls_starts", o["n_starts"])
    if o["method"] == "ls" or o.get("refine"):
        at_most(limits, "skfitter.max_ls_evaluations", o["refine_max_nfev"])
    return o


def model_dim(meta: dict, cfg: dict) -> int:
    """The Hamiltonian dimension of the model: orbitals in the cell, doubled with spin-orbit coupling or magnetism
    (the fitter's total_dim)."""
    J = _J()
    n = J.basis_size(cfg["orbital_config"], meta["sites"]) + extra_basis_size(cfg)
    return n * (2 if (cfg.get("include_soc") or J.model_magnetic(meta, cfg)) else 1)


def site_moments(meta: dict) -> list:
    """The DFT run's moment per site (μB; the SCF output's for Quantum ESPRESSO, MAGMOM for VASP), [] if unknown."""
    return [0.0 if v is None else float(v) for v in (meta.get("moments") or [])]


def magnetism(meta: dict) -> dict:
    """SKFitter's verdict on the run's magnetism (workflow.magnetic_from_moments): kind 'spin-polarised',
    'compensated' (equal up and down bands, site moments >= 0.5 μB: e.g. an antiferromagnet with a defect), 'non-collinear' or
    'non-magnetic'; min / max |m|, net, the magnetic elements and the text `skfitter info` prints."""
    return _J().magnetic_from_moments(meta)


def magnetic_from_moments(meta: dict) -> bool:
    """A magnetic run by its site moments (some |m| >= 0.5 μB), whatever the net moment (SKFitter's rule)."""
    return bool(magnetism(meta)["magnetic"])


def compensated(meta: dict) -> bool:
    """A collinear run with identical up and down bands but site moments: a compensated magnet. The model is magnetic
    only with site classes from the moments (SKFitter: site_classes = 'magnetic' and magnetic_orbitals)."""
    return magnetism(meta)["kind"] == "compensated"


def magnetic_possible(meta: dict) -> bool:
    """Magnetic orbitals (exchange splitting) can be chosen: spin-split bands, a non-collinear run with moments, or a
    compensated magnet (SKFitter's workflow.magnetic_possible)."""
    return bool(_J().magnetic_possible(meta))


COMPENSATED_NEEDS_CLASSES = ("This run is a compensated magnet (identical up and down bands, site moments up to "
                             "{m:.2f} μB): magnetic orbitals need site classes from the magnetic order, so that up "
                             "and down sites get their own exchange splitting.")


def magnetic_error(meta: dict, cfg: dict) -> str:
    """'' or why the magnetic set-up does not fit the run: a compensated magnet with magnetic orbitals but structural
    site classes would give SKFitter a spin-degenerate (non-magnetic) model with exchange parameters that do nothing."""
    if compensated(meta) and any(cfg.get("magnetic_orbitals") or {}) and cfg.get("site_classes") != "magnetic":
        return COMPENSATED_NEEDS_CLASSES.format(m=max(abs(v) for v in site_moments(meta)))
    return ""


def moment_summary(meta: dict) -> Optional[dict]:
    """The site moments per element (|m| range, up / down counts, net) of a magnetic run, for the DFT line and the
    set-up; None without moments of 0.5 μB or more."""
    m = site_moments(meta)
    if not magnetic_from_moments(meta):
        return None
    m_min = _J().get_skfitter().MAGNETIC_MOMENT_MIN
    syms = [s["symbol"] if isinstance(s, dict) else str(s) for s in meta.get("sites") or []][:len(m)]
    per = {}
    for el in dict.fromkeys(syms):
        vals = [m[i] for i, s in enumerate(syms) if s == el and abs(m[i]) >= m_min]
        if vals:
            per[el] = {"min": round(min(abs(v) for v in vals), 3), "max": round(max(abs(v) for v in vals), 3),
                       "up": sum(v > 0 for v in vals), "down": sum(v < 0 for v in vals)}
    return {"net": round(sum(m), 3), "elements": per, "compensated": compensated(meta)}


def moment_advice(meta: dict, cfg: dict) -> list:
    """SKFitter 1.1.2's advice on site classes and exchange from the run's site moments (what ``skfitter info``
    prints): [{kind 'a' | 'b', text, moments}]; [] without moments."""
    m = site_moments(meta)
    if not m:
        return []
    syms = [s["symbol"] if isinstance(s, dict) else str(s) for s in meta.get("sites") or []]
    try:
        tol = float(cfg.get("moment_tol") or 0.05)
    except (TypeError, ValueError):
        tol = 0.05
    return list(_J().moment_advice(syms[:len(m)], m[:len(syms)], tol=tol,
                                   site_classes=cfg.get("site_classes") or "structure",
                                   exchange=cfg.get("exchange") or "global"))


SOC_NEEDS_SOC_RUN = ("Spin-orbit needs a DFT run with spin-orbit (noncollinear). This run has none; turn spin-orbit "
                     "off or use an SOC run.")


def soc_error(meta: dict, cfg: dict) -> str:
    """'' or why spin-orbit coupling cannot be fitted to this DFT run, for the set-up page: the run has no spin-orbit
    coupling and its bands are spin-degenerate (non-magnetic, or identical up and down bands). The jobs leave the
    refusal to SKFitter 1.1.3 (_check_soc_data, the same rule: ValueError SOC_WITHOUT_SOC_DATA); this message lets the
    page say it before a job runs, and the page shows no band window then."""
    if not cfg.get("include_soc") or meta.get("soc") or meta.get("magnetic"):
        return ""
    return SOC_NEEDS_SOC_RUN


SOC_NOT_DETERMINED = "λ is not determined by this DFT run (no spin-orbit)"


def soc_warning(meta: dict, cfg: dict) -> str:
    """'' or the set-up page's warning for spin-orbit coupling on a collinear run without it whose up and down bands
    differ (Iron-Magnetic): allowed, but λ is not determined by the bands. In the jobs SKFitter 1.1.3 prints the same
    warning ([WARN] in the job log)."""
    if cfg.get("include_soc") and not meta.get("soc") and meta.get("magnetic"):
        return SOC_NOT_DETERMINED
    return ""


def check_magnetic(meta: dict, cfg: dict) -> None:
    msg = magnetic_error(meta, cfg)
    if msg:
        raise ValueError(msg)


def check_material(meta: dict, limits: dict, cfg: Optional[dict] = None) -> None:
    """The size limits of the plan: atoms in the cell, and (with a set-up) neighbour shells and the model size."""
    at_most(limits, "skfitter.max_cell_atoms", len(meta["sites"]),
            f"{meta.get('formula', 'This material')}: atoms in the unit cell")
    if cfg is not None:
        at_most(limits, "skfitter.max_shells", int(cfg["n_neighbors"]))
        at_most(limits, "skfitter.max_basis", model_dim(meta, cfg))


def check_material_or_none(meta: dict, limits: dict, cfg: Optional[dict] = None) -> Optional[dict]:
    try:
        check_material(meta, limits, cfg)
    except LimitError as exc:
        return exc.as_dict()
    return None


def convert_legacy_overrides(code: str, files: Dict[str, str], cfg: dict, overrides: dict, log=lambda *_: None) -> dict:
    """{parameter: [start, lower, upper]} of an illustrative project written with the old engine's names, converted
    to the names of the model its set-up builds (``files``: {role: path of the DFT file}; a ``.gz`` file is read
    unpacked). Values of names that are already new pass unchanged; names the model lacks are dropped."""
    import gzip
    import shutil
    import tempfile
    if not overrides or not has_legacy(overrides):
        return overrides
    J = _J()
    names = {**J.PROJECT_FILES[code], **EXTRA_FILES.get(code, {})}
    with tempfile.TemporaryDirectory(prefix="prayoga-legacy-") as tmp:
        for role, path in files.items():
            dst = os.path.join(tmp, names[role])
            if path.endswith(".gz"):
                with gzip.open(path, "rb") as src, open(dst, "wb") as out:
                    shutil.copyfileobj(src, out)
            else:
                shutil.copyfile(path, dst)
        src = J.project_sources(tmp, code)
        with J.captured(log):
            J.prepare_project(tmp, code, {r: p for r, p in src.items() if r != "code"}, lambda *_: None, log)
            fitter = J.build_fitter(cfg, tmp)
        ini, bnd = convert_legacy_table(fitter, {k: v[0] for k, v in overrides.items()},
                                        {k: [v[1], v[2]] for k, v in overrides.items()}, log=log)
    return {k: [float(ini[k]), float(bnd[k][0]), float(bnd[k][1])] for k in ini if k in bnd}


# == the forms ===================================================================================================
def forms() -> dict:
    """What the web form needs from the desktop program: DFT codes and their files, orbital choices, defaults."""
    J = _J()
    return {
        "codes": [{"value": c, "label": n} for n, c in J.DFT_CODES],
        "files": {code: [{"role": r, "label": J.FILE_LABELS.get(r) or EXTRA_LABELS.get(r, r),
                          "name": n, "required": r in J.REQUIRED_FILES[code], "group": file_group(r)}
                         for r, n in {**J.PROJECT_FILES[code], **EXTRA_FILES.get(code, {})}.items()]
                  for code in J.PROJECT_FILES},
        "orbital_layout": [{"family": f, "orbitals": subs} for f, subs in J.ORBITAL_LAYOUT],
        "orbital_tips": J.ORBITAL_TIPS,
        "presets": {k: v for k, v in J.PRESETS.items() if v},
        "fit_options": dict(J.DEFAULT_FIT_OPTS),
        # SKFitter's [model] options of 1.1.1 (site_classes, exchange, moment_tol, site_moments: values and defaults)
        "model_options": _jsonable(J.MODEL_OPTIONS),
        "setup_defaults": {"n_bands_below": 6, "n_bands_above": 5, "n_neighbors": 2, "symprec": 1e-3, "fit_eta": True,
                           "fixed_eta": 2.5, "hopping_mode": "decay", "non_orthogonal": False, "model_states_only": False, "tb_nelect": None,
                           "scissor": 0.0, "onsite_mixing": []},
        "param_groups": ["On-site energy", "On-site mixing", "Hopping", "Overlap", "Spin-orbit", "Exchange splitting", "Distance decay"],
        "wannierberri": wannierberri_status(),
    }


# == DFT files and the project folder of a job ===================================================================
def normalize_dft(d: dict, need_cache: bool = True) -> dict:
    """{"code", "files": {role: file_id}, "cache_file"?} of a job: checked against the roles of the DFT code."""
    J = _J()
    if not isinstance(d, dict):
        raise ValueError("dft must be an object")
    code = d.get("code") or "vasp"
    if code not in J.PROJECT_FILES:
        raise ValueError(f"unknown DFT code '{code}'")
    roles = {**J.PROJECT_FILES[code], **EXTRA_FILES.get(code, {})}
    files = {k: v for k, v in (d.get("files") or {}).items() if v}
    unknown = set(files) - set(roles)
    if unknown:
        raise ValueError(f"unknown DFT file role(s) for {J.DFT_CODE_NAMES[code]}: {', '.join(sorted(unknown))}")
    missing = [J.FILE_LABELS[r] for r in J.REQUIRED_FILES[code] if not files.get(r)]
    if missing:
        raise ValueError(f"Choose the {' and '.join(missing)} file{'s' if len(missing) > 1 else ''}.")
    if not all(isinstance(v, str) for v in files.values()):
        raise ValueError("file ids must be text")
    for which, rs in SPIN_SETS.items():
        if any(files.get(r) for r in rs) and not all(files.get(r) for r in rs):
            raise ValueError(f"The spin texture{' off the path' if which == 'extra' else ''} needs all four bands.x "
                             "files: the filband file (energies) and its .1, .2 and .3.")
    if any(files.get(r) for r in roles if r.startswith("extra_")) and not files.get("extra_xml"):
        raise ValueError("Off-path k-points: choose the pw.x XML of the off-path bands run.")
    out = {"code": code, "files": files}
    if need_cache:
        if not isinstance(d.get("cache_file"), str) or not d["cache_file"]:
            raise ValueError("Read the DFT data first (the fit uses its cache).")
        out["cache_file"] = d["cache_file"]
    return out


def materialize(ctx, dft: dict, extra: Optional[Dict[str, str]] = None) -> str:
    """A project folder in the job's work folder with the DFT files (and the DFT cache, and ``extra``: name -> file
    id) - the layout the desktop program's functions expect. Returns its path."""
    J = _J()
    project_dir = os.path.join(ctx.workdir, "project")
    os.makedirs(project_dir, exist_ok=True)
    names = {**J.PROJECT_FILES[dft["code"]], **EXTRA_FILES.get(dft["code"], {})}
    wanted = {names[r]: fid for r, fid in dft["files"].items()}
    if dft.get("cache_file"):
        wanted[CACHE_NAME] = dft["cache_file"]
    wanted.update(extra or {})
    for name, fid in wanted.items():
        src = ctx.input_path(fid)
        dst = os.path.join(project_dir, name)
        if os.path.exists(dst):
            os.remove(dst)
        os.replace(src, dst)
        if name != CACHE_NAME:
            os.utime(dst, ns=(FILE_TIME_NS, FILE_TIME_NS))
    return project_dir


def fitter_from_files(project_dir: str, cfg: dict, log=lambda *_: None):
    """The model's fitter (no parameters) from a project folder with the DFT files and the DFT cache."""
    J = _J()
    with J.captured(log):
        return J.build_fitter(cfg, project_dir)


def _load_dft(project_dir: str, code: str, log):
    J = _J()
    src = J.project_sources(project_dir, code)
    return J.prepare_project(project_dir, code, {r: p for r, p in src.items() if r != "code"}, lambda *_: None, log)


def _jsonable(o):
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if not math.isfinite(float(o)) else float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, np.ndarray):
        return _jsonable(o.tolist())
    return o


def _list(a, digits: int = 6):
    a = np.asarray(a, dtype=float)
    return [None if not math.isfinite(v) else round(float(v), digits) for v in a.ravel()]


TM_RANGES = ((21, 30), (39, 48), (72, 80))


def _dft_summary(dft: dict) -> dict:
    """What the web form shows about the DFT data (the desktop's info line, warnings and the set-up defaults)."""
    J = _J()
    meta = dft["meta"]
    qe = meta.get("dft_code") == "espresso"
    warnings = []
    if dft["kpath"]["mode"] == "auto":
        warnings.append("No usable K_POINTS crystal_b / tpiba_b path in the pw.x bands input: the segments were "
                        "found from the k-points and only Γ is labelled.")
    elif dft["kpath"]["mode"] != "line" or not dft["kpath"]["segments"]:
        warnings.append(("The k-points do not form a band path" if qe else
                         "This KPOINTS file is not a (fractional) line-mode path") +
                        ": the axis shows the cumulative k distance and the fit, Berry-curvature path and symmetry "
                        "weights need a line-mode path.")
    if not meta["has_projection"]:
        warnings.append("No orbital projections - add the projwfc.x filproj file (…projwfc_up) to colour the bands."
                        if qe else
                        "vasprun.xml carries no orbital projections - re-run VASP with LORBIT = 11 (or 12) to colour the bands.")
    elements = []
    for e in meta["elements"]:
        sites = [s for s in meta["sites"] if s["symbol"] == e]
        z = sites[0]["Z"]
        elements.append({"symbol": e, "count": len(sites), "Z": z, "default_orbitals": J.default_orbitals(z),
                         "default_magnetic": ["f"] if J.is_rare_earth(z) else
                         (["d"] if any(lo <= z <= hi for lo, hi in TM_RANGES) else [])})
    return {"meta": _jsonable({**{k: v for k, v in meta.items() if k != "source_stamp"}, "magnetism": magnetism(meta)}),
            "code_label": J.DFT_CODE_NAMES.get(meta.get("dft_code", "vasp"), "VASP"),
            "kpath_mode": dft["kpath"]["mode"], "warnings": warnings, "elements": elements,
            "x": _list(dft["x"]), "ticks": _list(dft["ticks"]), "tick_labels": dft["tick_labels"],
            "e_range": [float(np.min(J.all_dft_bands(dft))), float(np.max(J.all_dft_bands(dft)))]}


def side_data(project_dir: str, dft: dict, warnings: list) -> dict:
    """The off-path bands run and the spin textures of a project folder, read and checked against the bands they
    belong to (SKFitter's attach_extra_data / attach_spin_data make the same checks at the fit): what the DFT step
    shows. Files that do not fit are refused here, with the reason."""
    from skfitter import spin_texture as S
    J = _J()
    names = EXTRA_FILES["espresso"]
    path = lambda role: os.path.join(project_dir, names[role])        # noqa: E731
    have = lambda role: os.path.isfile(path(role))                    # noqa: E731
    ef = float(dft["meta"]["efermi"])
    out = {}

    def spin(role, E_abs, what):
        try:
            st = S.read_qe(path(role))
            S.check_against(st, E_abs)
        except S.SpinError as exc:
            raise ValueError(f"{what}: {exc}") from None
        return S.summary(st, fermi_eV=ef)

    if have("qe_spin"):
        out["spin"] = spin("qe_spin", np.asarray(dft["E"]["up"], float) + ef, "Spin texture")
        if dft["E"].get("down") is not None:
            raise ValueError("Spin texture: the bands run is collinear spin-polarised (LSDA); the spin texture "
                             "belongs to a spin-orbit or non-collinear run.")
    if have("extra_xml"):
        d = J.get_skfitter().read_qe_xml(path("extra_xml"))
        if d.get("eig_down") is not None:
            raise ValueError("Off-path k-points: collinear spin-polarised (LSDA) data are not supported yet.")
        E = np.asarray(d["eig_up"], float)
        nb_path = np.asarray(dft["E"]["up"]).shape[1]
        info = {"kpoints": int(E.shape[0]), "bands": int(E.shape[1]), "efermi": None}
        if d.get("efermi") is not None:
            info["efermi"] = round(float(d["efermi"]), 4)
            if abs(float(d["efermi"]) - ef) > 2e-3:
                warnings.append(f"The off-path run's E_F is {float(d['efermi']):.4f} eV, the bands run's {ef:.4f} eV: "
                                "both should come from the same SCF (the fit uses the bands run's E_F).")
        if E.shape[1] < nb_path:
            warnings.append(f"The off-path run has {E.shape[1]} bands, the bands run {nb_path}: the fitted window "
                            "must lie within the off-path run's bands.")
        if have("extra_spin"):
            info["spin"] = spin("extra_spin", E, "Off-path spin texture")
        out["extra"] = info
    return out


# == job: read the DFT data ======================================================================================
def check_dft(params: dict, limits: dict) -> dict:
    require(limits, "skfitter.enabled")
    if not isinstance(params, dict):
        raise ValueError("params must be an object")
    unknown = set(params) - {"dft", "seed"}
    if unknown:
        raise ValueError(f"unknown field(s): {', '.join(sorted(unknown))}")
    return {"dft": normalize_dft(params.get("dft") or {}, need_cache=False), "seed": _seedname(params.get("seed"))}


def _seedname(seed) -> str:
    import re
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(seed or "").strip()).strip("._-")
    if not s:
        raise ValueError("Give a seedname (letters, digits, _ . -): the output files are called <seedname>_fit.json, ...")
    return s[:60]


def run_dft(ctx, params: dict, limits: dict) -> dict:
    J = _J()
    ctx.check()
    ctx.progress(0.0, "downloading the DFT files", force=True)
    dft_in = params["dft"]
    project_dir = materialize(ctx, dft_in)
    ctx.check()
    ctx.progress(0.2, "reading the DFT data (eigenvalues and orbital projections)", force=True)
    dft = _load_dft(project_dir, dft_in["code"], ctx.log)
    ctx.check()
    out = _dft_summary(dft)
    out.update(side_data(project_dir, dft, out["warnings"]))
    out["seed"] = params["seed"]
    out["dft"] = dict(dft_in, cache_file=ctx.save_file(f"{params['seed']}_{CACHE_NAME}",
                                                         os.path.join(project_dir, CACHE_NAME), "application/octet-stream"))
    ctx.progress(1.0, "done", force=True)
    return out


# == band plot and fit window (drawn by the API from the cached DFT data) ========================================
_CACHE: "OrderedDict[str, dict]" = OrderedDict()
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 6


def dft_from_cache(path: str, summary: dict) -> dict:
    """The DFT data of a ``skfitter.dft`` job: arrays from its cache file, the k-path axis from its result."""
    z = np.load(path, allow_pickle=False)
    meta = json.loads(str(z["meta"]))
    return {"meta": meta, "kcart": z["kcart"],
            "E": {"up": z["E_up"], "down": z["E_down"] if "E_down" in z.files else None},
            "P": {k: z[f"P_{k}"] for k in ("up", "down") if f"P_{k}" in z.files},
            "x": np.asarray(summary["x"], float), "ticks": np.asarray(summary["ticks"], float),
            "tick_labels": summary.get("tick_labels")}


def cached_dft(key: str, loader) -> dict:
    with _CACHE_LOCK:
        if key in _CACHE:
            _CACHE.move_to_end(key)
            return _CACHE[key]
    dft = loader()
    with _CACHE_LOCK:
        _CACHE[key] = dft
        while len(_CACHE) > _CACHE_MAX:
            _CACHE.popitem(last=False)
    return dft


def _hex(rgb) -> str:
    r, g, b = (int(round(255 * float(np.clip(c, 0, 1)))) for c in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _segment_traces(x, E, rgb, window, default_color: str, width: float, levels: int = 10):
    """The desktop's coloured band segments (``band_segments``) as a few Plotly line traces: segments are grouped by
    colour (rounded to ``levels`` steps per channel) and drawn as broken lines."""
    J = _J()
    segs, cols = J.band_segments(np.asarray(x, float), np.asarray(E, float), rgb, *window)
    if not len(segs):
        return []
    if rgb is None or not len(cols):
        groups = {default_color: np.arange(len(segs))}
    else:
        q = np.round(np.asarray(cols) * levels) / levels
        keys, inv = np.unique(q, axis=0, return_inverse=True)
        groups = {_hex(k): np.where(inv.ravel() == i)[0] for i, k in enumerate(keys)}
    traces = []
    for color, idx in groups.items():
        s = segs[idx]
        xs = np.stack([s[:, 0, 0], s[:, 1, 0], np.full(len(s), np.nan)], axis=1).ravel()
        ys = np.stack([s[:, 0, 1], s[:, 1, 1], np.full(len(s), np.nan)], axis=1).ravel()
        traces.append({"color": color, "width": width, "x": _list(xs, 5), "y": _list(ys, 5)})
    return traces


def band_view(dft: dict, color_by: str = "family", atoms: str = "All", orbital: str = "s",
              window=(-6.0, 6.0), spin_view: str = "side") -> dict:
    """The data of the desktop's DFT band plot (``draw_dft_bands``): panels of coloured line segments, a legend or a
    colour bar, the k-path ticks."""
    J = _J()
    meta = dft["meta"]
    x = dft["x"]
    magnetic = meta["magnetic"] and dft["E"]["down"] is not None
    panels = ["up"] if not magnetic else (["up", "down"] if spin_view == "side" else
                                          [spin_view] if spin_view in ("up", "down") else ["overlay"])
    can_colour = bool(dft["P"]) and color_by != "none" and panels != ["overlay"]
    out_panels, legend, colorbar = [], [], None
    for spin in panels:
        if spin == "overlay":
            traces = (_segment_traces(x, dft["E"]["up"], None, window, J.CAT[0], 1.3)
                      + _segment_traces(x, dft["E"]["down"], None, window, J.CAT[7], 1.3))
            legend = [{"label": "spin up", "color": J.CAT[0]}, {"label": "spin down", "color": J.CAT[7]}]
            out_panels.append({"title": "Spin up and spin down", "traces": traces})
            continue
        E = dft["E"][spin]
        rgb = None
        if can_colour and spin in dft["P"]:
            if color_by == "family":
                W, names = J.projection_weights(dft, spin, atoms, "family")
                cols = [J.FAMILY_COLOR.get(n, J.CAT[3]) for n in names]
                rgb, _ = J.blend_colors(W, cols, dominant=False)
                used = W.reshape(-1, W.shape[-1]).max(axis=0) > 0.02
                legend = [{"label": J.FAMILY_LABEL.get(n, n), "color": c} for n, c, u in zip(names, cols, used) if u]
            elif color_by == "element":
                W, names = J.projection_weights(dft, spin, "All", "element")
                cols = [J.CAT[i % len(J.CAT)] for i in range(len(names))]
                rgb, _ = J.blend_colors(W, cols, dominant=False)
                legend = [{"label": n, "color": c} for n, c in zip(names, cols)]
            else:
                W, _ = J.projection_weights(dft, spin, atoms, "orbital", orbital)
                w = np.clip(W[..., 0], 0, None)
                vmax = max(float(np.percentile(w, 99.5)), 1e-6)
                rgb = J.SEQ_CMAP(np.clip(w / vmax, 0, 1))[..., :3]
                colorbar = {"label": f"{orbital} weight", "max": vmax, "colors": list(J.SEQ_BLUE)}
        traces = _segment_traces(x, E, rgb, window, J.INK, 1.5 if rgb is not None else 1.1)
        out_panels.append({"title": J._spin_title(spin, magnetic), "traces": traces})
    note = ""
    if not can_colour and not dft["P"] and color_by != "none":
        note = ("no orbital projections (projwfc.x filproj file not given)" if meta.get("dft_code") == "espresso"
                else "vasprun.xml has no orbital projections (LORBIT = 11 or 12)")
    return {"panels": out_panels, "legend": legend, "colorbar": colorbar, "note": note, "window": list(window),
            "x_range": [float(x[0]), float(x[-1])], "ticks": _list(dft["ticks"]), "tick_labels": dft["tick_labels"]}


def extra_basis_size(cfg: dict) -> int:
    """Orbitals of the extra (non-atomic) sites: per site, the size of its orbital set."""
    J = _J()
    out = 0
    for label, coords in (cfg.get("extra_sites") or {}).items():
        subs = cfg["orbital_config"].get(label) or []
        out += len(coords) * J.basis_size({label: subs}, [{"symbol": label}])
    return out


def window_bands(dft: dict, win: dict) -> np.ndarray:
    """The DFT bands the window's indices count: one list per k (all_dft_bands), or - when SKFitter models a compensated
    magnet with both channels (dft_window with the set-up) - both spins' bands sorted per k, as the fit sees them."""
    E = np.asarray(_J().all_dft_bands(dft), float)
    if win["nbands_total"] > E.shape[1]:
        up = np.asarray(dft["E"]["up"], float)
        dn = dft["E"].get("down")
        E = np.sort(np.hstack([up, up if dn is None else np.asarray(dn, float)]), axis=1)
    return E


def setup_view(dft: dict, cfg: dict) -> dict:
    """The live part of the desktop's set-up screen: orbital conflicts, basis size, the band window and its plot."""
    J = _J()
    meta = dft["meta"]
    msg = J.validate_orbital_config(cfg["orbital_config"])
    n = (J.basis_size(cfg["orbital_config"], meta["sites"]) + extra_basis_size(cfg)) if not msg else 0
    out = {"orbital_error": msg, "orbital_warning": "" if msg else J.orbital_warning(cfg["orbital_config"]),
           "basis": n, "dim": model_dim(meta, cfg) if not msg else 0, "window": None, "plot": None,
           "soc_error": soc_error(meta, cfg), "soc_warning": soc_warning(meta, cfg),
           "magnetic_error": magnetic_error(meta, cfg),
           "magnetic_possible": magnetic_possible(meta), "compensated": compensated(meta),
           "moments": moment_summary(meta), "advice": moment_advice(meta, cfg)}
    if out["soc_error"]:                       # no band window to show: SKFitter 1.1.x would count it wrongly
        return out
    win = J.dft_window(dft, cfg["include_soc"], cfg["n_bands_below"], cfg["n_bands_above"], cfg)
    if win is not None:
        idx = win["indices"]
        E = window_bands(dft, win)
        if cfg.get("scissor"):                                   # the conduction bands as the fit will see them
            E = np.array(E, float)
            E[:, win["vbm"] + 1:] += float(cfg["scissor"])
        lo, hi = (float(E[:, idx].min()), float(E[:, idx].max())) if idx else (0.0, 0.0)
        window = (min(-6.0, lo - 1.0), max(6.0, hi + 1.0))
        others = [b for b in range(E.shape[1]) if b not in set(idx)]
        out["window"] = {"first": idx[0] if idx else None, "last": idx[-1] if idx else None, "count": len(idx),
                         "lo": lo, "hi": hi, "vbm": win["vbm"]}
        out["plot"] = {"fitted": _segment_traces(dft["x"], E[:, idx], None, window, J.CAT[1], 1.6) if idx else [],
                       "others": _segment_traces(dft["x"], E[:, others], None, window, J.AXIS, 0.9) if others else [],
                       "window": list(window), "x_range": [float(dft["x"][0]), float(dft["x"][-1])],
                       "ticks": _list(dft["ticks"]), "tick_labels": dft["tick_labels"]}
    return out


def character_view(dft: dict, cfg: dict, point=None, kfrac=None) -> dict:
    """Orbital character of the bands selected for the fit at one k-point: a labelled high-symmetry point of the DFT
    path (``point``), or the path k-point nearest to ``kfrac`` (fractional coordinates; projections exist only on
    the DFT path). Also returns the high-symmetry points for the choice."""
    J = _J()
    points = J.kpath_points(dft)
    out = {"points": points, "k": None, "channels": [], "rows": [], "error": ""}
    win = J.dft_window(dft, cfg["include_soc"], cfg["n_bands_below"], cfg["n_bands_above"])
    if win is None or not win["indices"]:
        out["error"] = "No bands are selected for the fit (the electron count of the DFT run is unknown)."
        return out
    if kfrac is not None:
        idx, dist = J.nearest_kpoint(dft, kfrac)
        asked = [float(c) for c in kfrac]
    else:
        hit = next((p for p in points if p["label"] == point), points[0] if points else None)
        idx, dist, asked = (hit["index"] if hit else 0), 0.0, None
    frac = J.kpath_fractional(dft)[idx]
    label = next((p["label"] for p in points if p["index"] == idx), None)
    try:
        res = J.orbital_character(dft, win["indices"], idx)
    except ValueError as exc:
        out["error"] = str(exc)
        return out
    out.update(channels=res["channels"], rows=res["rows"],
               k={"index": idx, "frac": [round(float(c), 4) for c in frac], "label": label, "asked": asked,
                  "distance": round(dist, 4), "x": float(np.asarray(dft["x"])[idx])})
    return out


# == jobs: model, fit, load a saved fit ===========================================================================
def _check_common(params: dict, limits: dict, allowed: set) -> dict:
    require(limits, "skfitter.enabled")
    if not isinstance(params, dict):
        raise ValueError("params must be an object")
    unknown = set(params) - allowed
    if unknown:
        raise ValueError(f"unknown field(s): {', '.join(sorted(unknown))}")
    dft = normalize_dft(params.get("dft") or {})
    elements = params.get("elements")
    if not isinstance(elements, list) or not elements:
        raise ValueError("elements (from the DFT data) are missing")
    cfg = normalize_cfg(params.get("cfg") or {}, elements)
    check_side_data(dft, cfg)
    msg = _J().validate_orbital_config(cfg["orbital_config"])
    if msg:
        raise ValueError(msg)
    at_most(limits, "skfitter.max_shells", cfg["n_neighbors"])
    return {"dft": dft, "elements": [str(e) for e in elements], "cfg": cfg}


def check_model(params: dict, limits: dict) -> dict:
    return _check_common(params, limits, {"dft", "elements", "cfg"})


def run_model(ctx, params: dict, limits: dict) -> dict:
    J = _J()
    ctx.check()
    ctx.progress(0.0, "downloading the DFT files", force=True)
    project_dir = materialize(ctx, params["dft"])
    ctx.progress(0.3, "building the model (reading the DFT data, neighbour search)", force=True)
    with J.captured(ctx.log):
        dft = _load_dft(project_dir, params["dft"]["code"], ctx.log)
        check_material(dft["meta"], limits, params["cfg"])
        check_magnetic(dft["meta"], params["cfg"])
        fitter = J.build_fitter(params["cfg"], project_dir)
    ctx.check()
    d = J.describe_fitter(fitter)
    d["initial"] = J.default_initials(fitter, dft)
    d["groups"] = {k: J.param_group(k) for k in d["param_keys"]}
    try:
        d["env"] = J.model_env(fitter, params["cfg"], dft)          # for starting values from a parameter set
    except Exception as exc:  # noqa: BLE001
        ctx.log(f"(model environment not recorded: {exc})")
    d["cfg"] = params["cfg"]
    # exchange per site class (1.1.1): which per-class keys a global delta_spin_<El>_<x> stands for, so the web can
    # apply values written for the global exchange (an illustrative project's, a saved fit's) to every class
    d["exchange_classes"] = exchange_classes(d["param_keys"])
    if d["info"].get("site_classes"):
        d["site_class_lines"] = list(J.site_class_lines(fitter))
    # 1.1.2: the exchange per class at the starting values (Stoner: Δ = I × |m| per class), and the moment advice
    d["exchange_table"] = exchange_rows(fitter, d["initial"])
    d["advice"] = list(J.advice_lines(fitter))
    ctx.progress(1.0, "done", force=True)
    return _jsonable(d)


def exchange_classes(keys) -> dict:
    """{delta_spin_<El>_<x>: [delta_spin_orbit<n>_<El>_<x>, ...]} of a model with exchange per class ({} otherwise)."""
    from skfitter import core as C
    out: Dict[str, list] = {}
    for k in keys:
        g = C.global_exchange_key(k)
        if g:
            out.setdefault(g, []).append(k)
    return out


def expand_exchange(fitter, initial: dict, bounds: dict) -> tuple:
    """Starting values / bounds written with the global exchange names (delta_spin_<El>_<x>) given to every site class
    of a model with exchange per class (SKFitter's expand_global_exchange; a class key named explicitly wins)."""
    from skfitter import core as C
    keys = fitter._get_param_keys()
    if not any(C.global_exchange_key(k) for k in keys):
        return initial, bounds
    return C.expand_global_exchange(initial or {}, keys), C.expand_global_exchange(bounds or {}, keys)


def _read_table(params: dict) -> tuple:
    initial, bounds = params.get("initial") or {}, params.get("bounds") or {}
    if not isinstance(initial, dict) or not isinstance(bounds, dict):
        raise ValueError("initial and bounds must be objects")
    ini, bnd = {}, {}
    for k, b in bounds.items():
        try:
            lo, hi = float(b[0]), float(b[1])
            v = float(initial.get(k, (lo + hi) / 2))
        except (TypeError, ValueError, IndexError):
            raise ValueError(f"Row '{k}': start, lower and upper must be numbers.") from None
        if not lo < hi:
            raise ValueError(f"Row '{k}': the lower bound must be smaller than the upper bound.")
        ini[k], bnd[k] = min(max(v, lo), hi), [lo, hi]
    for k in initial:
        if k not in bounds:
            try:
                ini[k] = float(initial[k])
            except (TypeError, ValueError):
                raise ValueError(f"Row '{k}': the start value must be a number.") from None
    return ini, bnd


def check_fit(params: dict, limits: dict) -> dict:
    """A fit from the set-up form (cfg, opts, the starting-value table initial / bounds), or from an SKFitter recipe
    (``recipe``: prayoga-skfitter-recipe with source {project: true}; its model / fit give cfg and opts, its start the
    starting values - made in the job, as ``python -m prayoga_sk.recipe run`` makes them - and its checks are
    evaluated on the result)."""
    params = dict(params) if isinstance(params, dict) else params
    norm = None
    if isinstance(params, dict) and params.get("recipe") is not None:
        from prayoga_sk import recipe as R
        try:
            norm = R.normalize(params["recipe"])
        except R.RecipeError as exc:
            raise ValueError(f"The SKFitter recipe has errors: {exc}") from None
        if not norm["source"].get("project"):
            raise ValueError("A recipe run in the web app reads this project's DFT run: its source must be "
                             "{project: true} (Load recipe converts the file names).")
        if params.get("initial") or params.get("bounds"):
            raise ValueError("A recipe brings its own starting values (start): give no initial / bounds with it.")
        params["cfg"], params["opts"] = R.engine_setup(norm)
    p = _check_common(params, limits, {"dft", "elements", "cfg", "opts", "initial", "bounds", "seed", "recipe"})
    p["opts"] = check_fit_options(params.get("opts") or {}, limits)
    check_spin_weight(p["cfg"], p["opts"])
    p["initial"], p["bounds"] = _read_table(params)
    p["seed"] = _seedname(params.get("seed") or (norm or {}).get("seed"))
    if norm is not None:
        p["recipe"] = norm
    return p


def check_load(params: dict, limits: dict) -> dict:
    p = _check_common(params, limits, {"dft", "elements", "cfg", "param_file", "seed"})
    if not isinstance(params.get("param_file"), str) or not params["param_file"]:
        raise ValueError("Choose the saved parameter file (<seedname>_fit.json or .txt).")
    p["param_file"] = params["param_file"]
    p["seed"] = _seedname(params.get("seed"))
    return p


SPIN_BAND_MARGIN = 0.5           # eV beyond the fitted window: the DFT up / down bands shown with the model's


def spin_bands(fitter, dft: Optional[dict] = None) -> Optional[dict]:
    """The fit's bands resolved by spin, for a spinful model (magnetic orbitals or spin-orbit coupling; None
    otherwise), arrays band-major ([band][k], like e_dft / e_tb), energies in eV from E_F:
      "collinear" - a collinear magnet (DFT with separate up and down bands): SKFitter's workflow.spin_bands
                    (``skfitter bands --spin``: the model's states sorted by the sign of <sigma_z>) and the DFT up and
                    down bands, both within SPIN_BAND_MARGIN of the fitted window;
      "texture"   - a spin-orbit / non-collinear model: <sigma_x,y,z> of every fitted state of the model and, when the
                    DFT spin texture is attached, of the DFT states (null where the spin is not defined: a state
                    degenerate with a neighbour in the model, or in a degenerate pair in DFT) - PRAYOGA's own view
                    (<sigma> = c^+ (sigma (x) S0) c, SKFitter's _model_spins; non-orthogonal models included)."""
    try:
        fm = fitter._prepare_fast_model()
        if fm["D"] != 2 * fm["N"]:
            return None
    except Exception:  # noqa: BLE001 - an extra view, never a reason to fail the fit
        return None
    E_dft = np.asarray(fitter.target_dft_bands, float)
    r = lambda a, d=4: np.round(np.asarray(a, float), d)              # noqa: E731
    if dft is not None and dft["E"].get("down") is not None:
        try:
            sb = _J().spin_bands(fitter, dft)                           # SKFitter >= 1.1.4 (WORKAROUND S8 gone)
        except ValueError as exc:                                       # a non-orthogonal model, another k-path, ...
            return {"kind": "collinear", "note": str(exc)}
        except Exception:  # noqa: BLE001
            return None
        lo, hi = np.nanmin(E_dft) - SPIN_BAND_MARGIN, np.nanmax(E_dft) + SPIN_BAND_MARGIN
        near = lambda E: np.asarray(E, float)[:, (np.asarray(E).max(axis=0) >= lo)          # noqa: E731
                                               & (np.asarray(E).min(axis=0) <= hi)]
        return {"kind": "collinear", "dft_up": r(near(sb["dft_up"]).T), "dft_down": r(near(sb["dft_down"]).T),
                "tb_up": r(near(sb["tb_up"]).T), "tb_down": r(near(sb["tb_down"]).T)}
    try:
        w, sm = fitter._model_spins(fitter.opt_params, fm["phase_full"])
    except Exception:  # noqa: BLE001
        return None
    idx = list(fitter.target_tb_band_indices)
    E_tb = np.asarray(w)[:, idx]
    undefined = fitter._spin_degenerate_factor(w) < 0.5
    out = {"kind": "texture", "tb_e": r(E_tb.T),
           "tb_s": [r(np.where(undefined, np.nan, sm[..., c]).T, 3) for c in range(3)], "dft_e": r(E_dft.T)}
    st = (getattr(fitter, "spin_targets", None) or {}).get("path")
    if st is not None:
        S = np.asarray(st["S"], float)
        bad = np.asarray(st["pairs"], bool) | np.isnan(E_dft)
        out["dft_s"] = [r(np.where(bad, np.nan, S[..., c]).T, 3) for c in range(3)]
    return out


def _fit_payload(J, fitter, job: dict, dft: Optional[dict] = None) -> dict:
    """The fit screen: DFT vs tight-binding bands on the k-path axis, the errors, the fitted parameters."""
    e_dft = np.asarray(fitter.target_dft_bands)
    e_tb = np.asarray(fitter.tb_bands)[:, fitter.target_tb_band_indices]
    try:
        segments = fitter._get_kpath_segments()
    except Exception:  # noqa: BLE001
        segments = []
    ax = J.compute_path_axis(fitter.kpoints, segments)
    rows = J.free_parameter_rows(fitter, job.get("bounds") or None, job.get("initial") or None)
    info = J.describe_fitter(fitter)["info"]
    report = dict(job.get("report") or {})
    try:                                   # SKFitter's CLI reports this window too ("… meV within 1 eV of E_F")
        v = float(fitter.fit_error_report(fermi_window=1.0)["near_fermi"])
        report["near_fermi_1eV"] = v if math.isfinite(v) else None
    except Exception:  # noqa: BLE001
        report["near_fermi_1eV"] = None
    extra = fit_report(fitter, job, [k for _, k, _, _, _, at, _ in rows if at])
    return _jsonable({
        "report_extra": extra, "spin_bands": spin_bands(fitter, dft),
        "x": _list(ax["x"]), "ticks": _list(ax["ticks"]), "tick_labels": ax["tick_labels"],
        "e_dft": np.round(e_dft.T, 6), "e_tb": np.round(e_tb.T, 6),
        "rmse_meV": float(job["rmse"]) * 1000.0, "report": report,
        "cancelled": bool(job.get("cancelled")), "non_orthogonal": bool(fitter.non_orthogonal),
        "params": {k: float(v) for k, v in fitter.opt_params.items()},
        "rows": [{"group": g, "key": k, "value": v, "lo": lo, "hi": hi, "at_bound": at, "initial": ini}
                 for g, k, v, lo, hi, at, ini in rows],
        "info": info, "cfg": job.get("cfg"),
        "exchange_table": exchange_rows(fitter, fitter.opt_params),
    })


def _rounded(d: dict, digits: int = 3) -> dict:
    out = {}
    for k, v in d.items():
        if isinstance(v, (float, np.floating)):
            v = float(v)
            out[k] = round(v, digits) if math.isfinite(v) else None
        else:
            out[k] = v
    return out


REPORT_EXTRA_KEYS = ("gaps_near_fermi", "extra_kpoints", "spin_texture", "overlap_min_eig")


def fit_report(fitter, job: dict, at_bounds: list) -> dict:
    """The report_extra of a fit / load result: SKFitter's workflow.fit_report (what ``skfitter fit`` writes to
    <seed>_report.json; WORKAROUND S8 gone with 1.1.4) - the gaps near E_F, the off-path k-points (fitted / held out),
    the spin texture, the smallest overlap eigenvalue of a non-orthogonal model - with PRAYOGA's at_bounds (the
    table's), stopped and wall time; every part present, None when it does not apply. A spin texture that is
    attached but has every state near E_F in a degenerate pair is {} (SKFitter leaves it out). Never a reason to
    fail."""
    out = {"n_params": len(fitter._get_param_keys()), "at_bounds": list(at_bounds),
           "stopped": bool(job.get("cancelled")), "wall_s": job.get("wall_s"), **{k: None for k in REPORT_EXTRA_KEYS}}
    try:
        rep = _J().fit_report(fitter, {"rmse": float(job.get("rmse") or 0.0), "report": job.get("report") or {},
                                       "bounds": job.get("bounds") or {}, "cancelled": bool(job.get("cancelled"))},
                              float(job.get("wall_s") or 0.0))
    except Exception:  # noqa: BLE001
        return out
    for k in REPORT_EXTRA_KEYS:
        if rep.get(k) is not None:
            out[k] = _rounded(rep[k], 4) if k == "overlap_min_eig" else rep[k]
    if out["spin_texture"] is None and getattr(fitter, "spin_targets", None):
        out["spin_texture"] = {}                # attached, but every state near E_F is in a degenerate pair
    return out


def exchange_rows(fitter, params) -> list:
    """SKFitter's exchange splitting per magnetic class at ``params`` (fitter.exchange_table: class, element, sites,
    mean |m|, Δ per family / subshell) for exchange = 'class' / 'stoner' - what ``skfitter fit`` prints as
    "Exchange per class"; [] for the global exchange or a non-magnetic model."""
    if getattr(fitter, "exchange", "global") == "global" or not getattr(fitter, "is_magnetic", False):
        return []
    try:
        return [dict(r, sites=[int(i) for i in r["sites"]]) for r in fitter.exchange_table(dict(params))]
    except Exception:  # noqa: BLE001 - a table to show, never a reason to fail the fit
        return []


def _save_outputs(ctx, project_dir: str, seed: str) -> dict:
    names = [f"{seed}_fit.json", f"{seed}_fit.txt", f"{seed}_fit.png", f"{seed}_settings.json"]   # (_gui.json before 1.1)
    files = {}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for n in names:
            p = os.path.join(project_dir, n)
            if os.path.isfile(p):
                zf.write(p, f"{seed}/{n}")
                files[n] = ctx.save_file(n, p, "application/json" if n.endswith(".json") else
                                         "image/png" if n.endswith(".png") else "text/plain")
    files["zip"] = ctx.save_file(f"{seed}_fit_results.zip", buf.getvalue(), "application/zip")
    return files


def run_fit(ctx, params: dict, limits: dict) -> dict:
    """``run_fit_job`` with the web job's progress, cancel and time limit. Cancel - or reaching the plan's time
    limit - stops the fit like the desktop's "Stop and keep the best so far" button: the best parameters are saved."""
    J = _J()
    ctx.check()
    ctx.progress(0.0, "downloading the DFT files", force=True)
    project_dir = materialize(ctx, params["dft"])
    dft = _load_dft(project_dir, params["dft"]["code"], ctx.log)
    check_material(dft["meta"], limits, params["cfg"])
    check_magnetic(dft["meta"], params["cfg"])
    ctx.check()
    margin = min(30.0, 0.1 * ctx.time_limit_s)
    history = {"n": [], "rmse": [], "last": 0.0, "stop": ""}

    def cancelled():
        if ctx.cancelled():
            history["stop"] = "Stopped by the user - the best parameters found so far were kept."
            return True
        if ctx.elapsed() > ctx.time_limit_s - margin:
            history["stop"] = "Stopped at your plan's time limit - the best parameters found so far were kept."
            return True
        return False

    def progress(fraction, text):
        rm = history["rmse"][-1] if history["rmse"] else None
        ctx.progress(max(0.0, fraction), text + (f" · best RMSE {rm:.2f} meV" if rm is not None else ""), metric=rm)

    def metric(n, rmse):
        history["n"].append(int(n))
        history["rmse"].append(round(float(rmse), 4))
        import time
        now = time.monotonic()
        if now - history["last"] > 2.0:
            history["last"] = now
            ctx.publish({"convergence": {"n": history["n"][-400:], "rmse": history["rmse"][-400:]}})

    initial, bounds = params["initial"] or {}, params["bounds"] or {}
    recipe = params.get("recipe")
    recipe_notes: list = []
    if recipe is not None:                                # the recipe's start, made as the command line makes it
        from prayoga_sk.run import starting_values
        with J.captured(ctx.log):
            fitter = J.build_fitter(params["cfg"], project_dir)
        initial, bounds, recipe_notes = starting_values(recipe, fitter, params["cfg"], dft, param_set=_param_set,
                                                        log=ctx.log)
    legacy = has_legacy({**initial, **bounds})            # a table saved with the old engine's names
    per_class = params["cfg"].get("exchange") == "class" and any(
        k.startswith("delta_spin_") and not k.startswith("delta_spin_orbit") for k in {**initial, **bounds})
    if legacy or per_class:
        with J.captured(ctx.log):
            fitter = J.build_fitter(params["cfg"], project_dir)
        if legacy:
            initial, bounds = convert_legacy_table(fitter, initial, bounds, log=ctx.log)
        if per_class:                                     # global Δ names -> every class
            initial, bounds = expand_exchange(fitter, initial, bounds)
    import time
    t0 = time.monotonic()
    try:
        job = J.run_fit_job(params["cfg"], params["opts"], initial, bounds,
                            project_dir, params["seed"], progress, metric, cancelled, log=ctx.log, dft=dft)
    except RuntimeError as exc:                       # e.g. stopped before any parameters were evaluated
        raise ValueError(str(exc)) from None
    job["wall_s"] = round(time.monotonic() - t0, 1)
    ctx.progress(0.99, "saving the results", force=True)
    out = _fit_payload(J, job["fitter"], job, dft)
    out["stop_reason"] = history["stop"] if job.get("cancelled") else ""
    out["convergence"] = {"n": history["n"][-400:], "rmse": history["rmse"][-400:]}
    out["seed"] = params["seed"]
    out["opts"] = params["opts"]
    out["files"] = _save_outputs(ctx, project_dir, params["seed"])
    out["param_file"] = out["files"].get(f"{params['seed']}_fit.json")
    out["engine"] = {"name": "skfitter", "version": engine_version()}
    out.update(_model_and_checks(ctx, job, params, recipe, recipe_notes))
    save_figures(ctx, out, project_dir, params, recipe)
    ctx.progress(1.0, "done", force=True)
    return out


def _kmajor(bands) -> list:
    """Band-major [band][k] (the fit payload) as k-major rows [k][band] (prayoga_core.figures)."""
    b = np.asarray([[np.nan if v is None else v for v in row] for row in (bands or [])], float)
    return b.T.tolist() if b.size else []


def figure_views(out: dict) -> list:
    """The plots of a fit result as figure views [(stem, view)] (prayoga_core.figures): the fit against DFT, the fit's
    progress, and for a spinful model its spin-resolved bands (the "Spin" card): what the result step draws."""
    seed = out.get("seed") or "fit"
    x = out.get("x") or []
    ticks = [[t, lab] for t, lab in zip(out.get("ticks") or [], out.get("tick_labels") or [])]
    kind = "non-orthogonal" if out.get("non_orthogonal") else "orthogonal"
    views = [(f"{seed}_1_fit_vs_dft", {
        "type": "bands", "title": f"Tight-binding vs DFT ({kind})", "x": x, "ticks": ticks,
        "y_label": "E − E_F (eV)", "note": f"RMSE = {float(out.get('rmse_meV') or 0):.1f} meV",
        "sets": [{"name": "DFT", "energies": _kmajor(out.get("e_dft")), "color": "#2e213e", "linestyle": "-"},
                 {"name": "Tight-binding fit", "energies": _kmajor(out.get("e_tb")), "color": "#eb6834",
                  "linestyle": "--"}]})]
    conv = out.get("convergence") or {}
    if conv.get("n"):
        views.append((f"{seed}_2_fit_progress", {
            "type": "curve", "title": "Fit progress", "x": {"label": "function evaluations", "values": conv["n"]},
            "series": [{"name": "best RMSE", "values": conv["rmse"]}], "y_label": "best RMSE (meV)", "y_log": True}))
    sb = out.get("spin_bands") or {}
    if sb.get("kind") == "collinear" and sb.get("tb_up") is not None:
        up, down = "#2a78d6", "#d64545"
        views.append((f"{seed}_3_spin_resolved_bands", {
            "type": "bands", "title": "Spin-resolved bands (collinear magnet)", "x": x, "ticks": ticks,
            "y_label": "E − E_F (eV)",
            "sets": [{"name": "DFT spin up", "energies": _kmajor(sb.get("dft_up")), "color": up, "linestyle": "-"},
                     {"name": "model, <σz> > 0", "energies": _kmajor(sb.get("tb_up")), "color": up, "linestyle": "--"},
                     {"name": "DFT spin down", "energies": _kmajor(sb.get("dft_down")), "color": down,
                      "linestyle": "-."},
                     {"name": "model, <σz> < 0", "energies": _kmajor(sb.get("tb_down")), "color": down,
                      "linestyle": ":"}]}))
    elif sb.get("kind") == "texture" and sb.get("tb_e") is not None:
        for n, (who, E, S) in enumerate((("model", sb.get("tb_e"), (sb.get("tb_s") or [None] * 3)[2]),
                                         ("DFT", sb.get("dft_e"), (sb.get("dft_s") or [None] * 3)[2]))):
            if E is None or S is None:
                continue
            views.append((f"{seed}_{3 + n}_spin_texture_{who.lower()}_sz", {
                "type": "bands", "title": f"<σz> of the {who} states", "x": x, "ticks": ticks,
                "y_label": "E − E_F (eV)", "sets": [],
                "colors": {"energies": _kmajor(E), "values": _kmajor(S), "label": "<σz>", "vmin": -1, "vmax": 1}}))
    return views


def save_figures(ctx, out: dict, project_dir: str, params: dict, recipe=None) -> None:
    """Draw the fit's figures (figure_views) and save them as <seed>_fit_figures.zip (out["figures_file"]); never a
    reason to fail the fit."""
    from prayoga_core.figures import footer
    from .. import figures as FIG
    try:
        foot = footer(calculation="SKFitter fit", recipe=(recipe or {}).get("name"), model=out.get("model_sha256"),
                      project=FIG.project_name(ctx), run=ctx.job_id)
        views = figure_views(out)
        paths, _ = FIG.render_views(ctx, [v for _, v in views], os.path.join(project_dir, "figures"),
                                    [st for st, _ in views], foot)
        out["figures_file"] = FIG.save_zip(ctx, paths, f"{out.get('seed') or 'fit'}_fit_figures.zip",
                                           folder=out.get("seed") or "fit")
    except Exception as exc:  # noqa: BLE001
        ctx.log(f"(the fit's figures were not drawn: {exc})")


def make_figures(ctx, job) -> Optional[str]:
    """The figures of a fit from before the figures, drawn from its stored result (save_figures)."""
    out = dict(job.result or {})
    params = job.params or {}
    rec = params.get("recipe") if isinstance(params.get("recipe"), dict) else None
    save_figures(ctx, out, ctx.workdir, params, rec)
    return out.get("figures_file")


def figures_possible(job) -> bool:
    r = job.result or {}
    return bool(r.get("e_tb") and r.get("e_dft") and r.get("x"))


def _register_figure_maker():
    from .. import figures as FIG
    FIG.register_maker(("skfitter.fit", "skfitter.load"), make_figures, figures_possible)


_register_figure_maker()


def _param_set(set_id: str):
    """A parameter set the server offers (an administrator's copy wins over SKFitter's bundled one); None if it is
    not there or switched off."""
    from .. import paramsets as PS
    data = PS.get(set_id)
    return data if data is not None and data.get("enabled", True) else None


def _model_and_checks(ctx, job: dict, params: dict, recipe, notes: list) -> dict:
    """The fit's numbers as an SKFitter recipe's checks read them (``report_data``), the fitted model saved as a
    prayoga-sk-model file with its SHA-256 (what Properties / NEGF Transport and a Properties recipe's
    source.model_sha256 use) and, for a recipe fit, the recipe's checks evaluated. Never a reason to fail the fit."""
    from prayoga_core.checks import evaluate_check
    from prayoga_sk import recipe as R
    from prayoga_sk.run import report_data
    from prayoga_tb.io import model_bytes, model_sha256
    from prayoga_tb.sk import SKModel
    out: dict = {}
    fitter = job["fitter"]
    try:
        out["report_data"] = data = report_data(fitter, job)
    except Exception as exc:  # noqa: BLE001
        ctx.log(f"(the fit's report numbers were not computed: {exc})")
        data = None
    seed = params["seed"]
    source = {"seed": seed} if recipe is None else {"skfitter_recipe": recipe["name"],
                                                    "recipe_sha256": R.recipe_sha256(recipe), "seed": seed}
    try:
        blob = model_bytes(SKModel.from_fitter(fitter, source=source).to_dict())    # sha256(file) == model_sha256
        out["model_file"] = ctx.save_file(f"{seed}_model.json", blob, "application/json")
        out["model_sha256"] = model_sha256(blob)
    except Exception as exc:  # noqa: BLE001
        ctx.log(f"(the fitted model file was not written: {exc})")
    if recipe is not None:
        checks = [evaluate_check(ch, {"data": data or {}}) for ch in recipe.get("checks") or []]
        if recipe.get("model_sha256") and out.get("model_sha256") and recipe["model_sha256"] != out["model_sha256"]:
            notes = notes + ["the fitted model is not the one the recipe recorded (model_sha256): expected after a "
                             "change of SKFitter, NumPy or the machine"]
        out["recipe"] = {"name": recipe["name"], "sha256": R.recipe_sha256(recipe), "checks": checks, "notes": notes}
        try:                    # the command line's skfitter_recipe_report.json, in the project's results too
            out["recipe_report_file"] = ctx.save_file("skfitter_recipe_report.json",
                                                      json.dumps(recipe_report(recipe, job, data, checks,
                                                                               out.get("model_sha256"), notes),
                                                                 indent=1, ensure_ascii=False).encode("utf-8"),
                                                      "application/json")
        except Exception as exc:  # noqa: BLE001
            ctx.log(f"(the recipe report was not written: {exc})")
    return out


def recipe_report(recipe: dict, job: dict, data, checks: list, model_sha: str | None, notes: list) -> dict:
    """skfitter_recipe_report.json as the command line writes it (prayoga_sk.run.run_recipe): the recipe, SKFitter's
    version, the fit's numbers, the checks evaluated, the fitted model's SHA-256."""
    from collections import OrderedDict

    from prayoga_sk import recipe as R
    return OrderedDict(format="prayoga-skfitter-recipe-report", recipe=recipe["name"],
                       recipe_sha256=R.recipe_sha256(recipe), skfitter=engine_version(),
                       wall_s=job.get("wall_s"), stopped=bool(job.get("cancelled")), data=data, checks=checks,
                       model_sha256=model_sha, notes=list(notes), warnings=[])


def run_load(ctx, params: dict, limits: dict) -> dict:
    """The desktop's "Use saved parameters (no refit)": the model with a saved parameter file attached."""
    J = _J()
    ctx.check()
    ctx.progress(0.0, "downloading the files", force=True)
    name = os.path.basename(ctx.input_path(params["param_file"]))
    suffix = next((s for s in J.FIT_FILE_SUFFIXES if name.endswith(s)), None)
    if suffix is None:
        raise ValueError(f"'{name}' is not a saved Slater-Koster parameter file (<seedname>_fit.json / _fit.txt / "
                         "_params.json / _params.txt).")
    seed = params["seed"]
    project_dir = materialize(ctx, params["dft"], {f"{seed}{suffix}": params["param_file"]})
    dft = _load_dft(project_dir, params["dft"]["code"], ctx.log)
    meta = dft["meta"]
    check_material(meta, limits, params["cfg"])
    check_magnetic(meta, params["cfg"])
    ctx.progress(0.3, "rebuilding the model and loading the saved parameters", force=True)
    cfg = params["cfg"]           # SKFitter 1.1.3 loads a fit listing the same orbitals in another order (S6)
    class_info = None
    try:
        job = J.load_fit_job(cfg, project_dir, seed, strict=True, log=ctx.log)
    except RuntimeError as exc:                       # no usable parameters, or made with other settings
        # a fit made without site classes (or with the global exchange) loaded into a class model: SKFitter's
        # class_start fills the per-class parameters from it (the same bands), then SKFitter loads that file
        job = class_model(cfg) and load_with_class_start(
            cfg, project_dir, seed, os.path.join(project_dir, f"{seed}{suffix}"), ctx.log)
        if not job:
            raise ValueError(str(exc)) from None
        class_info = {"filled": job["class_filled"], "file": os.path.basename(job["class_file"])}
    job["cfg"] = cfg
    out = _fit_payload(J, job["fitter"], job, dft)
    out.update(stop_reason="", convergence=None, seed=seed, loaded_from=name, param_file=params["param_file"],
               engine={"name": "skfitter", "version": engine_version()})
    if class_info:                      # the class model's own parameter file: export / properties use it
        out["class_start"] = class_info
        out["param_file"] = ctx.save_file(class_info["file"], job["class_file"], "application/json")
    out.update(_model_and_checks(ctx, job, params, None, []))
    save_figures(ctx, out, project_dir, params)
    ctx.progress(1.0, "done", force=True)
    return out


def class_model(cfg: dict) -> bool:
    """A model with site classes from the moments or the exchange splitting per class (SKFitter 1.1.1)."""
    return (cfg.get("site_classes") or "structure") != "structure" or (cfg.get("exchange") or "global") != "global"


# the settings of a saved fit that record its site classes / exchange (SKFitter 1.1.1 _settings_snapshot)
CLASS_SETTINGS = ("site_classes", "exchange", "site_class_map", "moment_tol")


def load_with_class_start(cfg: dict, project_dir: str, seed: str, path: str, log=print) -> Optional[dict]:
    """"Use saved parameters" for a class model with a fit made without its classes: the saved parameters plus
    SKFitter's ``class_start`` values (a split class takes its structural class's e_orbit / e_mix / Δ, a per-class Δ
    the global one), written as <seed>_classes_fit.json with the saved settings, and loaded by SKFitter's own
    ``load_optimised_params`` (strict: settings and keys checked there). None when class_start fills nothing."""
    from skfitter.core import SKFitter
    J = _J()
    lines = []

    def tee(t):
        lines.append(t)
        log(t)

    with J.captured(tee):
        fitter = J.build_fitter(cfg, project_dir)
    saved, metrics, settings = SKFitter.read_param_file(path)
    saved = convert_legacy(fitter, saved, settings)
    filled = fitter.class_start(saved)
    if not filled:
        return None
    out_path = os.path.join(project_dir, f"{seed}_classes_fit.json")
    # the saved settings with the class choice of this model (what class_start translated); every other setting is
    # still compared by SKFitter's strict load below
    if settings:
        settings = {k: v for k, v in settings.items() if k not in CLASS_SETTINGS}
        for k, default in (("site_classes", "structure"), ("exchange", "global")):
            if getattr(fitter, k, default) != default:
                settings[k] = getattr(fitter, k)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump({"metrics": metrics or {}, "settings": settings,
                   "parameters": {**{k: float(v) for k, v in saved.items()}, **filled}}, fh, indent=1)
    log(f"[prayoga] {len(filled)} per-class parameters from the classes / global exchange of {os.path.basename(path)} "
        "(SKFitter class_start)")
    with J.captured(tee):
        ok = fitter.load_optimised_params(param_file=out_path, strict=True)
    if not ok:
        why = " ".join(t.replace("[WARN]", "").strip() for t in lines if "[WARN]" in t or "saved=" in t)
        raise ValueError(why or f"{os.path.basename(path)} does not fit this model, even with its classes filled.")
    return {"fitter": fitter, "cfg": cfg, "keys": list(fitter._get_param_keys()), "rmse": J.fit_rmse(fitter),
            "report": J.error_report(fitter), "initial": {}, "bounds": {}, "cancelled": False,
            "class_filled": len(filled), "class_file": out_path}


def _decay_fit(params: dict, settings: Optional[dict]) -> bool:
    """A parameter set of a decay-law model (the CLI's test: the saved hopping_mode, else its eta_ keys)."""
    if settings:
        return (settings.get("hopping_mode") or "decay") == "decay"
    return any(str(k).startswith("eta_") for k in params)


def read_param_file(path: str, fitter_of=None, model_cfg: Optional[dict] = None) -> dict:
    """The parameters of a saved fit file (the desktop's "Starting values from a saved fit"). A file of the old
    engine (``has_legacy``) is converted to the model's names when ``fitter_of()`` gives the model's fitter (the API
    builds it from the model job); otherwise only the split-p names are renamed and ``legacy`` says that the
    integrals still carry old names. ``model_cfg`` (the built model's set-up): a per-shell model gets the per-shell
    integrals of a decay-law fit (SKFitter's shell_start_from_decay, ``shell_filled``), a class model the per-class
    values of a fit without its classes (SKFitter's class_start, ``class_filled``)."""
    from skfitter.core import SKFitter, migrate_legacy_keys
    try:
        params, metrics, settings = SKFitter.read_param_file(path)
    except (OSError, ValueError, KeyError) as exc:
        return {"ok": False, "error": f"Could not read the file: {exc}"}
    if not params:
        return {"ok": False, "error": "No parameters found in this file."}
    out = {"ok": True, "metrics": _jsonable(metrics or {}), "settings": _jsonable(settings or {}), "legacy": False}
    model_cfg = model_cfg or {}
    shell_start = (model_cfg.get("hopping_mode") or "decay") == "shell" and _decay_fit(params, settings)
    class_start = class_model(model_cfg)
    fitter = None
    if has_legacy(params) or ((class_start or shell_start) and fitter_of is not None):
        fitter = fitter_of() if fitter_of is not None else None
    if has_legacy(params):
        if fitter is not None:
            params = convert_legacy(fitter, params, settings)
            out["converted"] = True
        else:
            params = migrate_legacy_keys(params)
            out["legacy"] = has_legacy(params)
        if out["legacy"]:
            out["note"] = ("This fit was saved by the old Slater-Koster engine: its hopping integrals use the old names "
                           "and are converted on the model - build the model first, or use “Use saved parameters "
                           "(no refit)”, which converts them.")
    if shell_start and fitter is not None and not out["legacy"]:
        # a per-shell model started from a decay-law fit: SKFitter's shell_start_from_decay evaluates each pair's
        # decay law at that pair's shells (the saved fit's own values win, as in the CLI's start_from)
        filled = {k: v for k, v in fitter.shell_start_from_decay(params).items() if k not in params}
        if filled:
            params = {**filled, **params}
            out["shell_filled"] = len(filled)
    if class_start and fitter is not None and not out["legacy"]:
        filled = fitter.class_start(params)         # a class model started from a fit without its classes
        if filled:
            params = {**params, **filled}
            out["class_filled"] = len(filled)
    out["params"] = _jsonable(params)
    return out


# == step 4: Wannier export and properties (the desktop's FitPage bottom half and ResultsPage) =====================
def wannierberri_status() -> dict:
    """Whether PRAYOGA can use WannierBerri ({ok, version, flavour, message}): Properties' engine status
    (engines.wbremote - the separate program prayoga-wb, which makes the calls in the form of the installed release).
    The WannierBerri routes are switched off with this message only if it lacks something, or is not installed."""
    try:
        from prayoga_properties.engines import wbremote
        st = {k: v for k, v in wbremote.status().items() if k in ("ok", "version", "flavour", "message")}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "version": None, "flavour": None, "message": f"PRAYOGA's WannierBerri helper is missing ({exc})."}
    if not st["ok"]:
        st["message"] = (f"{st['message']} The WannierBerri routes are off (the SK Hamiltonian and Kubo-on-H(R) "
                         "routes work).").replace("WannierBerri is not installed", "WannierBerri is not installed on the server")
    return st


WANNIER_SUFFIXES = {"tb": "_tb.dat", "hr": "_hr.dat", "centres": "_centres.xyz"}
EXPORT_CHECK_ROLES = ("check", "png", "zip")      # the export's band check (C4): _wannier_check.json, .png, the zip
AXES = ("x", "y", "z")


def _fit_ref(params: dict, limits: dict, extra: set) -> dict:
    """The common part of the export / properties jobs: the DFT data, the model set-up and the saved fit."""
    p = _check_common(params, limits, {"dft", "elements", "cfg", "seed", "param_file", *extra})
    require(limits, "properties.geometric.enabled")
    if not isinstance(params.get("param_file"), str) or not params["param_file"]:
        raise ValueError("Run or load a fit first (its parameter file is missing).")
    p["param_file"] = params["param_file"]
    p["seed"] = _seedname(params.get("seed"))
    return p


def _kmesh(v, name="k-mesh") -> list:
    try:
        k = [int(x) for x in v]
    except (TypeError, ValueError):
        raise ValueError(f"{name}: three whole numbers") from None
    if len(k) != 3 or min(k) < 1 or max(k) > 400:
        raise ValueError(f"{name}: three whole numbers from 1 to 400")
    return k


AUTO_MESH_MAX = 28            # skfitter.wannier.auto_blocks tries 12, 16, 20, 24, 28 per direction
EXPORT_TOL_MEV = 1.0          # the band check's tolerance: written model vs SKFitter within 1 eV of E_F (RMS)


def check_export(params: dict, limits: dict) -> dict:
    p = _fit_ref(params, limits, {"kmesh", "tolerance_meV"})
    km = params.get("kmesh")
    if km in (None, "auto"):
        p["kmesh"] = "auto"            # non-orthogonal models: raised until the bands agree to the tolerance
        at_most(limits, "properties.max_kpoints", AUTO_MESH_MAX ** 3, "Wannier export k-mesh (automatic, up to 28³)")
    else:
        p["kmesh"] = _kmesh(km, "Export k-mesh")
        at_most(limits, "properties.max_kpoints", int(np.prod(p["kmesh"])), "Wannier export k-mesh")
    p["tolerance_meV"] = _num(params.get("tolerance_meV", EXPORT_TOL_MEV), "band check tolerance (meV)", 0.01, 50.0)
    return p


def _project_with_fit(ctx, params: dict, limits: dict, wannier: Optional[dict] = None) -> tuple:
    """Project folder with the DFT files, the saved fit (as <seed>_fit.json/.txt) and optionally the Wannier files;
    returns (project_dir, fitter) - the fitter carries the saved parameters (``load_fit_job``)."""
    J = _J()
    seed = params["seed"]
    name = os.path.basename(ctx.input_path(params["param_file"]))
    suffix = next((s for s in J.FIT_FILE_SUFFIXES if name.endswith(s)), None)
    if suffix is None:
        raise ValueError(f"'{name}' is not a saved Slater-Koster parameter file.")
    extra = {f"{seed}{suffix}": params["param_file"]}
    for role, fid in (wannier or {}).items():
        extra[f"{seed}{WANNIER_SUFFIXES[role]}"] = fid
    project_dir = materialize(ctx, params["dft"], extra)
    check_material(_load_dft(project_dir, params["dft"]["code"], ctx.log)["meta"], limits, params["cfg"])
    try:
        job = J.load_fit_job(params["cfg"], project_dir, seed, strict=True, log=ctx.log)
    except RuntimeError as exc:
        raise ValueError(str(exc)) from None
    return project_dir, job["fitter"]


def band_check_summary(rep: dict, tol_meV: float) -> dict:
    """The band check of a written Wannier90 model (skfitter.wannier.compare_bands): the written model against
    SKFitter's own bands on the path and at random k-points, the largest RMS within 1 eV of E_F against the tolerance,
    and both against the DFT bands on the path."""
    sets = {k: _rounded(v, 4) for k, v in rep["sets"].items()}
    worst = max((v["rms_near_fermi_meV"] for v in rep["sets"].values()), default=0.0)
    return {"num_wann": int(rep["num_wann"]), "n_R": int(rep["n_R"]), "sets": sets,
            "vs_dft_path": _rounded(rep["vs_dft_path"], 3), "worst_rms_near_fermi_meV": round(float(worst), 4),
            "tolerance_meV": float(tol_meV), "passed": bool(worst <= tol_meV)}


def run_export(ctx, params: dict, limits: dict) -> dict:
    """The fitted model as Wannier90 files (skfitter.wannier.export: exact H(R) for an orthogonal model; the Löwdin
    H(R) of a non-orthogonal one on the given k-mesh, or "auto": raised until the bands near E_F agree to the
    tolerance), then the band check of the written model (compare_bands; no WannierBerri needed):
    <seed>_wannier_check.json and <seed>_wannier_bands.png, and every file in one zip."""
    from skfitter import wannier as SW
    J = _J()
    ctx.check()
    ctx.progress(0.0, "rebuilding the model with the fitted parameters", force=True)
    project_dir, fitter = _project_with_fit(ctx, params, limits)
    ctx.check()
    seed, km, tol = params["seed"], params["kmesh"], float(params["tolerance_meV"])
    ctx.progress(0.3, "exporting (exact H(R))" if not fitter.non_orthogonal else
                 "exporting (Löwdin H(R) on an automatic k-mesh)" if km == "auto" else
                 f"exporting (Löwdin H(R) on a {km[0]}×{km[1]}×{km[2]} k-mesh)", force=True)
    paths, info = J.export_wannier(fitter, seed, project_dir, km if fitter.non_orthogonal else None, log=ctx.log,
                                   tol_meV=tol, with_info=True)
    ctx.check()
    ctx.progress(0.7, "band check of the written model", force=True)
    png = os.path.join(project_dir, f"{seed}_wannier_bands.png")
    with J.captured(ctx.log):
        rep = SW.compare_bands(fitter, paths.get("npz") or paths["hr"], png=png,
                               title=f"{seed}: SKFitter vs the written Wannier90 model")
    report = SW.write_report(os.path.join(project_dir, f"{seed}_wannier_check.json"), info, rep)
    check = band_check_summary(rep, tol)
    names = [paths[r] for r in ("hr", "tb", "centres") if r in paths] + [report, png]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in names + ([paths["npz"]] if "npz" in paths else []):
            zf.write(p, f"{seed}_wannier/{os.path.basename(p)}")
    files = {role: ctx.save_file(os.path.basename(p), p, "text/plain") for role, p in paths.items() if role != "npz"}
    files["check"] = ctx.save_file(os.path.basename(report), report, "application/json")
    files["png"] = ctx.save_file(os.path.basename(png), png, "image/png")
    files["zip"] = ctx.save_file(f"{seed}_wannier.zip", buf.getvalue(), "application/zip")
    ctx.progress(1.0, "done", force=True)
    used = None if info["mesh"] is None else [int(k) for k in info["mesh"]]
    return {"seed": seed, "kmesh": km, "mesh_used": used, "exact": used is None, "mesh_note": info.get("mesh_note", ""),
            "mesh_scan": _jsonable(info.get("tried") or []), "files": files, "check": check,
            "names": {r: os.path.basename(p) for r, p in list(paths.items()) + [("check", report), ("png", png)]
                      if r != "npz"} | {"zip": f"{seed}_wannier.zip"}}


def _num(v, name, lo=None, hi=None, integer=False):
    try:
        x = int(v) if integer else float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a {'whole ' if integer else ''}number") from None
    if not math.isfinite(x) or (lo is not None and x < lo) or (hi is not None and x > hi):
        raise ValueError(f"{name} must be between {lo} and {hi}")
    return x


def _choice(v, name, options):
    if v not in options:
        raise ValueError(f"{name}: one of {', '.join(options)}")
    return v


BC_MODES = ("path", "map", "wilson", "chern")   # Berry-curvature displays: k-path, BZ map, Wilson loops at K/K', Chern numbers


RETIRED_KINDS = ("bc", "sbc", "ahc", "shc", "shc_T")      # moved to Properties (phase M3f); runs made before stay
RETIRED_MESSAGE = ("Berry curvature, spin Berry curvature, AHC and SHC are now computed in Properties: use "
                   "\"Properties of this model\" (or \"Continue in Properties\") on this step. The band check of the "
                   "Wannier export stays here.")


def normalize_spec(s: dict, wannier: bool, wb_ok: bool) -> dict:
    """One property of the desktop's property boxes (FitPage.collect_specs), checked."""
    if not isinstance(s, dict):
        raise ValueError("each property must be an object")
    kind = _choice(s.get("kind"), "kind", ("bc", "sbc", "ahc", "shc", "shc_T", "bands"))
    if kind in RETIRED_KINDS:
        raise ValueError(RETIRED_MESSAGE)
    allowed = {"bc": ("sk", "wb"), "sbc": ("sk",), "ahc": ("sk", "wb", "wk"), "shc": ("sk",), "shc_T": ("sk",),
               "bands": ("wb",)}[kind]
    src = _choice(s.get("source", "sk"), f"{kind} source", allowed)
    if src in ("wb", "wk") and not wannier:
        raise ValueError("Export the Wannier files first: the Wannier-based properties use them.")
    if src == "wb" and not wb_ok and kind != "bands":   # the band check no longer needs WannierBerri
        raise ValueError(wannierberri_status()["message"])
    out = {"kind": kind, "source": src}
    if kind == "bc":
        mode = _choice(s.get("mode", "path"), "Berry curvature display", BC_MODES)
        if mode in ("wilson", "chern") and src != "sk":
            raise ValueError("Wilson loops and Chern numbers are computed from the SK Hamiltonian only.")
        out.update(mode=mode, component="z" if mode in ("wilson", "chern") else _choice(s.get("component", "z"), "component", AXES),
                   dk=_num(s.get("dk", 0.01), "path spacing", 0.001, 1.0), nk=_num(s.get("nk", 40), "map grid", 4, 400, True),
                   k3=_num(s.get("k3", 0.0), "map plane kz", -0.5, 0.5),
                   wr=_num(s.get("wr", 0.0), "loop radius", 0.0, 2.0),
                   wn=_num(s.get("wn", 120), "points per loop", 16, 2000, True),
                   wnr=_num(s.get("wnr", 30), "loop radii", 1, 200, True))
    elif kind == "sbc":
        out.update(spin=_choice(s.get("spin", "z"), "spin", AXES), alpha=_choice(s.get("alpha", "x"), "α", AXES),
                   beta=_choice(s.get("beta", "y"), "β", AXES), dk=_num(s.get("dk", 0.01), "path spacing", 0.001, 1.0),
                   efermi=_num(s.get("efermi", 0.0), "Fermi energy", -20, 20),
                   smearing=_num(s.get("smearing", 0.0), "smearing", 0.0, 1.0),
                   units=_choice(s.get("units", "au"), "units", ("au", "A2")))
    elif kind in ("ahc", "shc"):
        out.update(nk=_kmesh(s.get("nk")), emin=_num(s.get("emin", -2), "E min", -20, 20),
                   emax=_num(s.get("emax", 2), "E max", -20, 20), num_efermi=_num(s.get("num_efermi", 101), "energy points", 3, 2000, True),
                   smearing=_num(s.get("smearing", 0.02), "smearing", 0.0, 1.0), refine=bool(s.get("refine", True)))
        if not out["emin"] < out["emax"]:
            raise ValueError("E min must be below E max")
        if kind == "ahc":
            out["component"] = _choice(s.get("component", "z"), "component", AXES)
            out["bands"] = "fitted" if src == "wk" else _choice(s.get("bands", "all"), "bands", ("all", "fitted"))
        else:
            out.update(spin=_choice(s.get("spin", "z"), "spin", AXES), alpha=_choice(s.get("alpha", "x"), "α", AXES),
                       beta=_choice(s.get("beta", "y"), "β", AXES))
    elif kind == "shc_T":
        temps = s.get("temperatures")
        if not isinstance(temps, list) or not temps:
            raise ValueError("Give at least one temperature (K, >= 0).")
        out.update(nk=_kmesh(s.get("nk")), spin=_choice(s.get("spin", "z"), "spin", AXES),
                   alpha=_choice(s.get("alpha", "x"), "α", AXES), beta=_choice(s.get("beta", "y"), "β", AXES),
                   temperatures=[_num(t, "temperature", 0, 1e5) for t in temps][:100],
                   efermi=_num(s.get("efermi", 0.0), "Fermi energy", -20, 20),
                   n_shifts=_num(s.get("n_shifts", 4), "k-meshes averaged", 1, 40, True), refine=bool(s.get("refine", True)))
    return out


def spec_kpoints(s: dict) -> int:
    if s["kind"] == "bc":
        if s["mode"] == "wilson":
            return 2 * s["wn"] * s["wnr"]
        return s["nk"] ** 2 if s["mode"] in ("map", "chern") else 0
    if s["kind"] in ("ahc", "shc"):
        return int(np.prod(s["nk"]))
    if s["kind"] == "shc_T":
        return int(np.prod(s["nk"])) * s["n_shifts"]
    return 0


def check_properties(params: dict, limits: dict) -> dict:
    p = _fit_ref(params, limits, {"wannier", "specs"})
    wannier = params.get("wannier") or {}
    if isinstance(wannier, dict):          # an export's result files: the band check's own outputs are not inputs
        wannier = {k: v for k, v in wannier.items() if k not in EXPORT_CHECK_ROLES}
    if not isinstance(wannier, dict) or set(wannier) - set(WANNIER_SUFFIXES) or \
            (wannier and set(wannier) != set(WANNIER_SUFFIXES)):
        raise ValueError("wannier must give the tb, hr and centres files of one export")
    p["wannier"] = {k: str(v) for k, v in wannier.items()}
    specs = params.get("specs")
    if not isinstance(specs, list) or not specs:
        raise ValueError("Export the Wannier files first, then run the band check.")
    if len(specs) > 20:
        raise ValueError("At most 20 properties per run.")
    wb_ok = wannierberri_status()["ok"]
    p["specs"] = [normalize_spec(s, bool(p["wannier"]), wb_ok) for s in specs]
    for s in p["specs"]:
        at_most(limits, "properties.max_kpoints", spec_kpoints(s))
    return p


def run_properties(ctx, params: dict, limits: dict) -> dict:
    """The desktop's property queue (ResultsPage.start): every spec through ``run_property``; each result's plot and
    data are stored as files and shown as soon as it is done. Cancel (or the plan's time limit) stops after the
    current step and keeps what is finished; WannierBerri runs cannot be interrupted."""
    J = _J()
    ctx.check()
    ctx.progress(0.0, "rebuilding the model with the fitted parameters", force=True)
    project_dir, fitter = _project_with_fit(ctx, params, limits, params.get("wannier") or None)
    seed, specs = params["seed"], params["specs"]
    margin = min(30.0, 0.1 * ctx.time_limit_s)
    state = {"stop": ""}

    def cancelled():
        if ctx.cancelled():
            state["stop"] = "Stopped by the user."
        elif ctx.elapsed() > ctx.time_limit_s - margin:
            state["stop"] = "Stopped at your plan's time limit."
        return bool(state["stop"])

    items, local = [], {}
    n = len(specs)
    for i, spec in enumerate(specs):
        if cancelled():
            break
        label = J.property_label(spec)

        def prog(f, text, i=i, label=label):
            frac = (i + (0.5 if f < 0 else f)) / n
            ctx.progress(frac, f"[{i + 1}/{n}] {label} - {text}")

        ctx.progress(i / n, f"[{i + 1}/{n}] {label}", force=True)
        try:
            with J.working_directory(project_dir):
                res = J.run_property(fitter, spec, project_dir, seed, prog, ctx.log, cancelled)
        except J.Cancelled:
            break
        except Exception as exc:  # noqa: BLE001  (one failing property does not stop the others, as on the desktop)
            import traceback
            tb = traceback.format_exc()
            ctx.log(tb)
            items.append({"tag": J.property_tag(spec), "label": label, "spec": spec,
                          "error": str(exc) or exc.__class__.__name__,
                          "traceback": tb if len(tb) <= 20000 else "...\n" + tb[-20000:]})   # shown with the result
            ctx.publish({"items": items, "total": n})
            continue
        item = {"tag": res["tag"], "label": res["label"], "spec": spec, "elapsed": round(res["elapsed"], 2),
                "summary": [[str(k), str(v)] for k, v in res["summary"]], "notes": list(res["notes"]),
                "table": _jsonable(res["table"])}
        if res.get("png") and os.path.isfile(res["png"]):
            item["png"] = ctx.save_file(os.path.basename(res["png"]), res["png"], "image/png")
        if res.get("dat"):
            item["dat"] = ctx.save_file(os.path.basename(res["dat"]), res["dat"], "text/plain")
        items.append(item)
        local[res["tag"]] = res
        ctx.publish({"items": items, "total": n})
    ctx.progress(1.0, "done", force=True)
    return {"seed": seed, "items": items, "total": n, "stopped": state["stop"],
            "unit_hint": J.unit_hint(local) if local else ""}


# == job: suggest orbitals (SKFitter's `skfitter character --suggest`) =================================================
SUGGEST_CUTOFF = 0.1            # a channel is suggested when its weight reaches this (SKFitter's default)


def check_suggest(params: dict, limits: dict) -> dict:
    p = _check_common(params, limits, {"dft", "elements", "cfg", "opts", "cutoff"})
    o = params.get("opts") or {}
    try:
        p["opts"] = {"add_weight_at_fermi_bands": bool(o.get("add_weight_at_fermi_bands", False)),
                     "fermi_weight": float(o.get("fermi_weight", 1.0)), "fermi_window": float(o.get("fermi_window", 0.5))}
        cutoff = float(params.get("cutoff", SUGGEST_CUTOFF))
    except (TypeError, ValueError):
        raise ValueError("the suggestion's weights and cut-off must be numbers") from None
    if not (math.isfinite(cutoff) and 0 < cutoff < 1):
        raise ValueError("cut-off: above 0, below 1 (a share of a state's weight)")
    if not (1 <= p["opts"]["fermi_weight"] <= 1000 and 0 < p["opts"]["fermi_window"] <= 10):
        raise ValueError("Fermi weight 1 to 1000, window above 0 to 10 eV")
    p["cutoff"] = cutoff
    return p


def suggest_orbitals(dft: dict, cfg: dict, project_dir: str, opts: dict, cutoff: float = SUGGEST_CUTOFF,
                     log=lambda *_: None, progress=lambda *_: None, check=lambda: None) -> dict:
    """The orbital families the model lacks, ranked over the fitted bands: SKFitter's workflow.suggest (``skfitter
    character --suggest``, WORKAROUND S8 gone with 1.1.4) - the fit's band window and Fermi weights, one electron per
    state with spin-orbit or two spins, the model's orbitals as built, the projected shells, the symmetry groups per
    channel and the parameters each candidate adds - plus what the web page shows: the suggested set-up per method
    in the page's orbital listing, the weights, the band numbers (1-based)."""
    J = _J()
    w = J.dft_window(dft, bool(cfg["include_soc"]), int(cfg["n_bands_below"]), int(cfg["n_bands_above"]), cfg)
    if w is None or not len(w.get("indices") or []):
        raise ValueError("The number of electrons is not in the DFT data, so the fitted bands are not known: give the "
                         "SCF output (Quantum ESPRESSO) or use a vasprun.xml with NELECT.")
    proj = os.path.join(project_dir, J.PROJECT_FILES["espresso"]["qe_projwfc"])
    progress(0.4, "ranking the missing orbitals and counting the parameters of each candidate")
    stopped = []

    def watched(line):
        # SKFitter prints while it builds each candidate's model: every line is a chance to stop. check() raises
        # the job's own JobCancelled / JobTimeLimit (Exceptions, which SKFitter's per-candidate guard would swallow),
        # so it is turned into SKFitter's Cancelled (a BaseException that its guards let through) and back below
        try:
            check()
        except Exception as exc:  # noqa: BLE001
            stopped.append(exc)
            raise J.Cancelled() from exc
        log(line)
    try:
        r = J.suggest(cfg, dft, project_dir, opts=dict(opts), bands="fit", cutoff=cutoff,
                      projwfc=proj if os.path.isfile(proj) else None, log=watched)
    except J.Cancelled:
        if stopped:
            raise stopped[0] from None
        raise
    check()
    for ch in r["channels"]:                     # SKFitter writes "n/a (reason)" for a candidate it could not build
        if isinstance(ch.get("extra_parameters"), str):
            ch["extra_parameters_error"] = ch["extra_parameters"].removeprefix("n/a (").removesuffix(")")
            ch["extra_parameters"] = None
    setup = r.get("setup") or {}
    idx = [int(i) for i in setup.get("bands") or w["indices"]]
    suggested_config = {}                        # the set-up each method suggests, in the page's orbital listing
    for m, add in r["suggested"].items():
        new = {el: list(v) for el, v in cfg["orbital_config"].items()}
        for c in add:
            el, f = c.split()
            if f not in new.setdefault(el, []):
                new[el].append(f)
        suggested_config[m] = new
    r.update(model_parameters=setup.get("n_params"), suggested_config=suggested_config,
             weights={"fermi_weight": setup.get("fermi_weight"), "fermi_window": setup.get("fermi_window")},
             electrons_per_state=setup.get("electrons_per_state"), band_numbers=[idx[0] + 1, idx[-1] + 1])
    return _jsonable(r)


def run_suggest(ctx, params: dict, limits: dict) -> dict:
    J = _J()
    ctx.check()
    ctx.progress(0.0, "downloading the DFT files", force=True)
    project_dir = materialize(ctx, params["dft"])
    ctx.progress(0.2, "reading the DFT data and building the model", force=True)
    with J.captured(ctx.log):
        dft = _load_dft(project_dir, params["dft"]["code"], ctx.log)
        check_material(dft["meta"], limits, params["cfg"])
        check_magnetic(dft["meta"], params["cfg"])
    out = suggest_orbitals(dft, params["cfg"], project_dir, params["opts"], params["cutoff"], log=ctx.log,
                           progress=lambda f, t: ctx.progress(f, t, force=True), check=ctx.check)
    out["cfg"] = params["cfg"]
    ctx.progress(1.0, "done", force=True)
    return out


# == job: confidence of a saved fit (SKFitter's `skfitter confidence`: M1-M4, M7) =====================================
def check_confidence(params: dict, limits: dict) -> dict:
    p = _check_common(params, limits, {"dft", "elements", "cfg", "seed", "param_file", "window", "erange"})
    if not isinstance(params.get("param_file"), str) or not params["param_file"]:
        raise ValueError("Run or load a fit first (its parameter file is missing).")
    p["param_file"] = params["param_file"]
    p["seed"] = _seedname(params.get("seed"))
    try:
        p["window"] = float(params.get("window", 0.5))
        er = params.get("erange")
        p["erange"] = None if er in (None, "", []) else sorted(float(x) for x in er)
    except (TypeError, ValueError):
        raise ValueError("window and energy range must be numbers (eV)") from None
    if not (math.isfinite(p["window"]) and 0.05 <= p["window"] <= 5):
        raise ValueError("window: 0.05 to 5 eV around E_F")
    if p["erange"] is not None and (len(p["erange"]) != 2 or not all(math.isfinite(x) and abs(x) <= 20 for x in p["erange"])
                                    or p["erange"][1] - p["erange"][0] < 0.01):
        raise ValueError("energy range: two energies (eV from E_F, within ±20), at least 0.01 eV apart")
    return p


def confidence_report(fitter, project_dir: str, dft: dict, window: float = 0.5, erange=None, log=lambda *_: None) -> dict:
    """SKFitter's workflow.confidence (``skfitter confidence``: M1-M4, M7; WORKAROUND S8 gone with 1.1.4) of a loaded
    fit with the off-path run of the project folder when there is one: a fit that used those points ([dft.extra]) is
    checked on its held-out ones only. Adds the summary lines and what the page shows about the off-path points."""
    from skfitter import confidence as C
    J = _J()
    names = EXTRA_FILES["espresso"]
    here = lambda n: (lambda p: p if os.path.isfile(p) else None)(os.path.join(project_dir, n))   # noqa: E731
    dx = None
    if here(names["extra_xml"]):
        with J.captured(log):
            dx = J.load_dft_espresso(here(names["extra_xml"]), here(names["extra_bands_in"]),
                                     here(J.PROJECT_FILES["espresso"]["qe_scf"]), here(names["extra_projwfc"]), log=log)
    ex = getattr(fitter, "extra", None)                 # attached when the set-up fits them (engine_cfg)
    rep = J.confidence(fitter, dft, dx, window=float(window), erange=erange)
    if dx is not None and not ex:
        rep["notes"] = ["The fit did not use the off-path k-points: all of them are unseen."] + list(rep.get("notes") or [])
    rep["lines"] = C.summary_lines(rep)
    rep["off_path"] = {"given": dx is not None, "fitted": bool(ex), "held_out": int(len(ex["k_test"])) if ex else 0}
    return _jsonable(rep)


def run_confidence(ctx, params: dict, limits: dict) -> dict:
    J = _J()
    ctx.check()
    ctx.progress(0.0, "downloading the DFT files and the fit", force=True)
    with J.captured(ctx.log):
        project_dir, fitter = _project_with_fit(ctx, params, limits)
        dft = _load_dft(project_dir, params["dft"]["code"], ctx.log)
    ctx.check()
    ctx.progress(0.3, "checking the model against the DFT data (M1-M4, M7)", force=True)
    try:
        out = confidence_report(fitter, project_dir, dft, params["window"], params["erange"], log=ctx.log)
    except Exception as e:      # SKFitter's checks on a model they do not handle (issue 41: compensated magnets, < 1.1.5)
        raise ValueError(f"SKFitter {engine_version()}'s confidence checks stopped on this fit ({type(e).__name__}: {e}). "
                         "The fit itself, its export and the hand-off to Properties / NEGF are not affected; only the "
                         "grades are missing. Please report it with the project.") from e
    out.update(seed=params["seed"], param_file=params["param_file"], engine={"name": "skfitter", "version": engine_version()})
    try:                        # in the project's results (and its zip), next to the fit and its recipe report
        out["report_file"] = ctx.save_file(f"{params['seed']}_confidence_report.json",
                                           json.dumps(out, indent=1, ensure_ascii=False).encode("utf-8"),
                                           "application/json")
    except Exception as exc:  # noqa: BLE001
        ctx.log(f"(the confidence report file was not written: {exc})")
    ctx.progress(1.0, "done", force=True)
    return out


register_job(JobKind("skfitter.dft", "skfitter", "Slater-Koster: read DFT data", check_dft, run_dft, needs_project=True))
register_job(JobKind("skfitter.model", "skfitter", "Slater-Koster: build model", check_model, run_model, needs_project=True))
register_job(JobKind("skfitter.confidence", "skfitter", "Slater-Koster: confidence checks", check_confidence,
                     run_confidence, needs_project=True))
register_job(JobKind("skfitter.suggest", "skfitter", "Slater-Koster: suggest orbitals", check_suggest, run_suggest,
                     needs_project=True))
register_job(JobKind("skfitter.fit", "skfitter", "Slater-Koster fit", check_fit, run_fit, needs_project=True))
register_job(JobKind("skfitter.load", "skfitter", "Slater-Koster: load saved fit", check_load, run_load,
                     needs_project=True))
register_job(JobKind("skfitter.export", "skfitter", "Slater-Koster: Wannier export", check_export, run_export,
                     needs_project=True))
register_job(JobKind("skfitter.properties", "skfitter", "Slater-Koster properties (retired)", check_properties, run_properties,
                     needs_project=True))
