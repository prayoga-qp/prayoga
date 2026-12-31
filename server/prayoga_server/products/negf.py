# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""NEGF Transport: quantum transport (non-equilibrium Green's functions, Kwant) on SKFitter's fitted models.

The web workspace follows the Phase 1 core (``prayoga_negf``, Qt-free, shared with scripts and - later - the
desktop program):

  1. Model    ``negf.model``         the SK model of a saved fit (an SKFitter project's fit: DFT files, set-up and
                                     parameter file), or an uploaded ``<seed>_model.json``; saved as a model file
  2. Device   (API, no job)          the device drawn from the model and the device part of a spec, with its size
                                     against the plan (``POST /api/negf/device``)
  3. Results  ``negf.transmission``  T(E), open channels, spin-resolved T for collinear magnets
              ``negf.iv``            Landauer I-V (rigid band, or a linear potential drop; not self-consistent)
              ``negf.ldos``          local density of states at one energy
              ``negf.scf``           self-consistent NEGF-Poisson potential and charge (gates), T(E) on it
              ``negf.scf_iv``        self-consistent I-V (bias sweep)
              ``negf.field_sweep``   T(B, E): transmission against the field strength (Landau levels, quantum Hall)
              ``negf.lead_bands``    the lead's band structure (with the field: Landau bands, edge states)
              ``negf.sc_conductance`` G(V) of a normal probe against superconducting contacts (BdG, Andreev)
              ``negf.sc_map``        G(V, X): X = |B| along an axis, the field angle in a plane, a gate, mu
                                     (coherent BdG scattering, or tunnel spectroscopy with BCS-Dynes contacts)
              ``negf.sc_abs``        Andreev levels E(phi) and supercurrent I(phi) of an S-wire-S junction;
                                     I_c against a sweep
              ``negf.sc_ldos``       the electron BdG LDOS on every site at one energy
              ``negf.cb_map``        Coulomb maps - G(V_g, V), or G(V, B or angle) at a fixed gate (SC4), of
                                     discrete levels or a dense-level island (SC4) - constant-interaction rate
                                     equations with the
                                     wire's levels and a charging energy (normal or superconducting leads)
              ``negf.continuum_fit`` continuum (k·p) parameters of a band edge of a model (phase SC3)
  Model tools (phase M2c, numpy only):
              ``negf.modify``        the model with modifiers (Zeeman, on-site shifts, sublattice mass, scissor),
                                     saved as a new model file (the base model stays as it was)
              ``negf.band_edges``    band edges, valley edges, bands zoomed on the edges, and their change with B
                                     (strength and direction sweeps, g factors) - ``prayoga_tb.analysis``

A calculation job takes ``{"model_file": <file id>, "spec": {...}}`` where spec is a ``prayoga_negf.jobs`` spec
without its model part. Kwant runs in the worker; the API process needs only numpy (models and geometry).
"""
from __future__ import annotations

import io
import json
import os
import zipfile

from ..entitlements import LimitSpec, at_most, register, require
from . import JobKind, register_job
from ..model_files import read_model

register(
    LimitSpec("negf.enabled", "NEGF Transport", "bool", False, {"base": True, "advanced": True},
              help="Quantum transport through devices built from tight-binding models (Kwant, NEGF)."),
    LimitSpec("negf.max_device_orbitals", "NEGF: device size", "int", 2000, {"base": 20000, "advanced": 500000},
              unit="orbitals", help="Orbitals (with spin) in the scattering region of a device."),
    LimitSpec("negf.max_energy_points", "NEGF: energy points per calculation", "int", 100,
              {"base": 400, "advanced": 5000}, unit="points",
              help="Energies of a transmission sweep, or of the bias-window grid of an I-V curve."),
    LimitSpec("negf.max_bias_points", "NEGF: bias points per I-V curve", "int", 5, {"base": 11, "advanced": 101},
              unit="points"),
    LimitSpec("negf.scf_max_device_orbitals", "NEGF: self-consistent device size", "int", 500,
              {"base": 2000, "advanced": 50000}, unit="orbitals",
              help="Orbitals in the scattering region of a self-consistent (NEGF-Poisson) calculation."),
    LimitSpec("negf.scf_max_grid_points", "NEGF: electrostatics grid", "int", 50000,
              {"base": 150000, "advanced": 1000000}, unit="points",
              help="Points of the Poisson grid of a self-consistent calculation."),
    LimitSpec("negf.view_max_sites", "NEGF: atoms drawn in the device view", "int", 2000,
              {"base": 5000, "advanced": 20000}, unit="atoms"),
    LimitSpec("negf.max_field_points", "NEGF: field points per sweep", "int", 11, {"base": 21, "advanced": 201},
              unit="points", help="Field strengths (or field angles) of a T(B, E) map or a band-edge sweep."),
    LimitSpec("negf.max_gate_points", "NEGF: gate voltage points (transfer curve)", "int", 11,
              {"base": 51, "advanced": 201}, unit="points",
              help="Gate voltage points of a transfer-curve (Id vs Vg) calculation."),
    LimitSpec("negf.sc_max_map_points", "NEGF: points of a superconducting conductance map", "int", 2000,
              {"base": 20000, "advanced": 400000}, unit="points",
              help="Bias points × sweep points of a G(V, B), G(V, angle) or G(V, gate) map with superconducting "
                   "contacts (each point is a BdG scattering problem)."),
)
CALC_KINDS = {"negf.transmission": "transmission", "negf.iv": "iv", "negf.ldos": "ldos",
              "negf.scf": "scf", "negf.scf_iv": "scf_iv", "negf.field_sweep": "field_sweep",
              "negf.lead_bands": "lead_bands", "negf.sc_conductance": "sc_conductance", "negf.sc_map": "sc_map",
              "negf.sc_abs": "sc_abs", "negf.sc_ldos": "sc_ldos",
              "negf.cb_map": "cb_map", "negf.transfer_curve": "transfer_curve",
              "negf.scf_transfer_curve": "scf_transfer_curve"}
MAX_MODIFIERS = 20
MAX_SCISSOR_KPOINTS = 48 * 48
SCF_CALCS = ("scf", "scf_iv", "scf_transfer_curve")
SC_CALCS = ("sc_conductance", "sc_map", "sc_abs", "sc_ldos", "cb_map")
CONTENT_TYPES = {".csv": "text/csv", ".png": "image/png", ".svg": "image/svg+xml", ".json": "application/json"}


def _N():
    import prayoga_negf.jobs as N                 # the Phase 1 jobs layer (no Kwant import at module level)
    return N


def _SK():
    from . import skfitter as SK                 # the fit's DFT files / set-up checks and the project folder
    return SK


def kwant_status() -> dict:
    """Whether this process can run NEGF jobs, and with which solver (MUMPS or SciPy's fallback)."""
    try:
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import kwant
            from kwant.solvers import default
        return {"ok": True, "kwant": kwant.__version__, "solver": default.smodule.__name__.rsplit(".", 1)[-1]}
    except Exception as exc:  # noqa: BLE001 - reported to the admin and the user
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


# == 1. the model ===============================================================================================
def check_model(params: dict, limits: dict) -> dict:
    require(limits, "negf.enabled")
    if not isinstance(params, dict):
        raise ValueError("params must be an object")
    if "wannier" in params:
        return {"wannier": _check_wannier(params)}
    if "continuum" in params:
        return {"continuum": _check_continuum(params)}
    if "model_file" in params:
        if set(params) - {"model_file", "copy", "wannier_run"}:
            raise ValueError("give either a model file or a fit, not both")
        if not isinstance(params["model_file"], str) or not params["model_file"]:
            raise ValueError("Choose the model file (<seedname>_model.json).")
        out = {"model_file": params["model_file"]}
        if params.get("copy"):                      # another project's model (a Wannier run): copied into this one
            out["copy"] = True
        if params.get("wannier_run"):
            out["wannier_run"] = str(params["wannier_run"])[:64]
        return out
    SK = _SK()
    p = SK._check_common(params, limits, {"dft", "elements", "cfg", "param_file", "seed", "source_project"})
    if not isinstance(params.get("param_file"), str) or not params["param_file"]:
        raise ValueError("Choose a saved fit: its parameter file is missing.")
    p["param_file"] = params["param_file"]
    p["seed"] = SK._seedname(params.get("seed"))
    if params.get("source_project") is not None:
        p["source_project"] = str(params["source_project"])
    return p


WANNIER_FILES = ("hr", "hr_dn", "wout", "win", "centres", "wsvec", "wsvec_dn")


def _check_continuum(params: dict) -> dict:
    """{"continuum": {...prayoga_tb.continuum parameters..., "seed"?}}: a k·p band on a grid (phase SC3)."""
    from prayoga_tb.continuum import check_params
    if set(params) - {"continuum"}:
        raise ValueError("give either continuum parameters, Wannier90 files, a model file or a fit")
    c = dict(params["continuum"] or {})
    seed = _SK()._seedname(c.pop("seed", None) or "continuum")
    try:
        q = check_params(c)
    except ValueError as exc:
        raise ValueError(str(exc)) from None
    return {**q, "seed": seed}


def _check_wannier(params: dict) -> dict:
    """{"wannier": {hr, hr_dn?, wout | win + centres, wsvec?, wsvec_dn?, spin, spinor_order, efermi, hop_cutoff,
    max_range?, seed}} with file ids of the project's uploads."""
    from prayoga_negf.wannier import SPIN_MODES, SPINOR_ORDERS
    if set(params) - {"wannier"}:
        raise ValueError("give either Wannier90 files, a model file or a fit")
    w = params["wannier"]
    if not isinstance(w, dict):
        raise ValueError("wannier: an object")
    out = {}
    for k in WANNIER_FILES:
        v = w.get(k)
        if v is not None:
            if not isinstance(v, str) or not v:
                raise ValueError(f"wannier.{k}: a file id")
            out[k] = v
    spin = w.get("spin", "none")
    if spin not in SPIN_MODES:
        raise ValueError(f"wannier.spin: one of {SPIN_MODES}")
    errs = []
    if "hr" not in out:
        errs.append("the _hr.dat file" + (" (spin up)" if spin == "collinear" else ""))
    if spin == "collinear" and "hr_dn" not in out:
        errs.append("the spin-down _hr.dat file")
    if "wout" not in out and not ("win" in out and "centres" in out):
        errs.append("the .wout file (or the .win and _centres.xyz files)")
    if errs:
        raise ValueError("Wannier90 model: choose " + "; ".join(errs) + ".")
    order = w.get("spinor_order", "auto")
    if order not in SPINOR_ORDERS:
        raise ValueError(f"wannier.spinor_order: one of {SPINOR_ORDERS}")
    try:
        efermi = float(w.get("efermi", 0.0))
        cutoff = float(w.get("hop_cutoff", 1e-3))
        rng = None if w.get("max_range") in (None, "", 0) else float(w["max_range"])
    except (TypeError, ValueError):
        raise ValueError("wannier: efermi, hop_cutoff and max_range are numbers") from None
    if cutoff < 0 or (rng is not None and rng <= 0):
        raise ValueError("wannier: hop_cutoff >= 0 and max_range > 0")
    return {**out, "spin": spin, "spinor_order": order, "efermi": efermi, "hop_cutoff": cutoff, "max_range": rng,
            "seed": _SK()._seedname(w.get("seed") or "wannier")}


def _run_wannier(ctx, w: dict):
    from prayoga_negf.wannier import from_wannier
    ctx.progress(0.1, "reading the Wannier90 files", force=True)
    texts = {}
    for k in WANNIER_FILES:
        if k in w:
            with open(ctx.input_path(w[k]), encoding="utf-8", errors="replace") as fh:
                texts[k] = fh.read()
    ctx.check()
    ctx.progress(0.4, "building the tight-binding model", force=True)
    model = from_wannier(texts["hr"], wout=texts.get("wout"), win=texts.get("win"), centres=texts.get("centres"),
                         hr_dn=texts.get("hr_dn"), wsvec=texts.get("wsvec"), wsvec_dn=texts.get("wsvec_dn"),
                         spin=w["spin"], spinor_order=w["spinor_order"], efermi=w["efermi"],
                         hop_cutoff=w["hop_cutoff"], max_range=w["max_range"],
                         source={"wannier90_files": {k: w[k] for k in WANNIER_FILES if k in w}}, log=ctx.log)
    return model


def run_model(ctx, params: dict, limits: dict) -> dict:
    from prayoga_negf import SKModel
    N = _N()
    ctx.check()
    if "continuum" in params:
        from prayoga_tb.continuum import ContinuumModel
        c = dict(params["continuum"])
        seed = c.pop("seed")
        ctx.progress(0.3, "building the continuum model on its grid", force=True)
        model = ContinuumModel(c)
        fid = ctx.save_file(f"{seed}_model.json", json.dumps(model.to_dict(), indent=1).encode(), "application/json")
        ctx.progress(1.0, "done", force=True)
        return {"model_file": fid, "seed": seed, "summary": N.model_summary(model)}
    if "wannier" in params:
        try:
            model = _run_wannier(ctx, params["wannier"])
        except (ValueError, KeyError, IndexError) as exc:
            raise ValueError(f"Could not read the Wannier90 files: {exc}") from None
        seed = params["wannier"]["seed"]
        fid = ctx.save_file(f"{seed}_model.json", json.dumps(model.to_dict()).encode(), "application/json")
        ctx.progress(1.0, "done", force=True)
        return {"model_file": fid, "seed": seed, "summary": N.model_summary(model)}
    if "model_file" in params:
        ctx.progress(0.2, "reading the model file", force=True)
        path = ctx.input_path(params["model_file"])
        try:
            model = read_model(path)
        except (OSError, ValueError, KeyError) as exc:
            raise ValueError(f"'{os.path.basename(path)}' is not an SK model file or a tight-binding model file: "
                             f"{exc}") from None
        fid, seed = params["model_file"], os.path.basename(path).replace("_model.json", "")
        if params.get("copy"):
            fid = ctx.save_file(os.path.basename(path), path, "application/json")
        if params.get("wannier_run"):
            ctx.progress(1.0, "done", force=True)
            return {"model_file": fid, "seed": seed, "summary": N.model_summary(model),
                    "wannier_run": params["wannier_run"]}
    else:
        ctx.progress(0.1, "rebuilding the fitted model from the SKFitter project's files", force=True)
        _, fitter = _SK()._project_with_fit(ctx, params, limits)
        ctx.check()
        seed = params["seed"]
        model = SKModel.from_fitter(fitter, source={"skfitter_project": params.get("source_project"), "seed": seed,
                                                   "param_file": params["param_file"]})
        fid = ctx.save_file(f"{seed}_model.json", json.dumps(model.to_dict(), indent=1).encode(), "application/json")
    ctx.progress(1.0, "done", force=True)
    return {"model_file": fid, "seed": seed, "summary": N.model_summary(model)}


# == 3. calculations ============================================================================================
def _check_calc(calc: str):
    def check(params: dict, limits: dict) -> dict:
        require(limits, "negf.enabled")
        if not isinstance(params, dict) or set(params) - {"model_file", "spec"}:
            raise ValueError("params: {model_file, spec}")
        if not isinstance(params.get("model_file"), str) or not params["model_file"]:
            raise ValueError("Build or choose the model first (step 1).")
        spec = dict(params.get("spec") or {})
        spec.pop("model", None)
        spec["calculation"] = calc
        N = _N()
        s, errs = N.validate_spec({**spec, "model": {"file": "-"}})
        if errs:
            raise ValueError("The device or calculation is not complete:\n" + "\n".join(errs))
        s.pop("model", None)
        if calc in ("transmission", "scf", "field_sweep"):
            at_most(limits, "negf.max_energy_points", int(s["energies"]["n"]), "Energy points")
        if calc == "field_sweep":
            at_most(limits, "negf.max_field_points", int(s["field_sweep"]["n"]), "Field points")
        if calc == "lead_bands":
            at_most(limits, "negf.max_energy_points", int(s["lead_bands"]["nk"]), "k-points of the lead bands")
        if calc in SC_CALCS:
            from prayoga_negf.sc_jobs import map_points
            p = s["superconductivity"]
            if calc in ("sc_conductance", "sc_map"):
                at_most(limits, "negf.max_energy_points", int(p["bias"]["n"]), "Bias points")
            if calc == "sc_abs":
                at_most(limits, "negf.max_energy_points", int(p["abs"]["n"]), "Phase points")
            if calc == "cb_map":
                at_most(limits, "negf.max_energy_points", int(p["bias"]["n"]), "Bias points")
                at_most(limits, "negf.max_energy_points", int(p["cb"]["gate_mV"]["n"]), "Gate points")
            field_cb = calc == "cb_map" and (p.get("cb") or {}).get("mode") == "field"
            if calc == "sc_map" or field_cb or (calc == "sc_abs" and p["abs"].get("map")):
                at_most(limits, "negf.max_field_points", int(p["sweep"]["n"]), "Sweep points")
            at_most(limits, "negf.sc_max_map_points", map_points(s), "Points of the conductance map")
        if calc in ("iv", "scf_iv"):
            iv = s["iv"]
            at_most(limits, "negf.max_bias_points", int(iv["n"]), "Bias points")
            from prayoga_negf.observables import KB_EV, bias_grid
            vmax = max(abs(float(iv["bias_min"])), abs(float(iv["bias_max"])))
            src = s["electrostatics"] if calc == "scf_iv" else iv          # self-consistent: mu, T of the electrostatics
            grid = len(bias_grid(float(src["mu"]), vmax, KB_EV * float(src["temperature_K"]), float(iv["dE"])))
            at_most(limits, "negf.max_energy_points", grid, "Energy points of the bias window (range / dE)")
        if calc == "transfer_curve":
            at_most(limits, "negf.max_gate_points", int(s["transfer_curve"]["n_Vg"]), "Gate voltage points")
            from prayoga_negf.observables import KB_EV, bias_grid
            tc = s["transfer_curve"]
            grid = len(bias_grid(float(tc["mu_eV"]), float(tc["bias_V"]),
                                 KB_EV * float(tc["temperature_K"]), float(tc["dE_eV"])))
            at_most(limits, "negf.max_energy_points", grid, "Energy points of the gate bias window")
        if calc == "scf_transfer_curve":
            at_most(limits, "negf.max_gate_points", int(s["scf_transfer_curve"]["n_Vg"]), "Gate voltage points")
            from prayoga_negf.observables import KB_EV, bias_grid
            tc = s["scf_transfer_curve"]
            es = s["electrostatics"]
            grid = len(bias_grid(float(es["mu"]), float(tc["bias_V"]),
                                 KB_EV * float(es["temperature_K"]), float(tc["dE_eV"])))
            at_most(limits, "negf.max_energy_points", grid, "Energy points of the gate bias window")
        return {"model_file": params["model_file"], "spec": s}
    return check


def _run_calc(ctx, params: dict, limits: dict) -> dict:
    N = _N()
    ctx.check()
    status = kwant_status()
    if not status["ok"]:
        raise ValueError("NEGF Transport is not installed on this server (Kwant is missing): "
                         f"{status['error']}. Please tell the administrator.")
    ctx.progress(0.0, "reading the model", force=True)
    path = ctx.input_path(params["model_file"])
    model = read_model(path)
    spec = {**params["spec"], "model": {"file": path}}
    orbitals = N.device_orbitals(model, spec)
    at_most(limits, "negf.max_device_orbitals", orbitals, "Device size")
    calc = spec["calculation"]
    if calc in SCF_CALCS:
        at_most(limits, "negf.scf_max_device_orbitals", orbitals, "Self-consistent device size")
        spec["electrostatics"] = {**(spec.get("electrostatics") or {}),
                                  "max_grid_points": int(limits.get("negf.scf_max_grid_points") or 50000)}

    def progress(done, total):
        ctx.progress(0.02 + 0.95 * done / max(total, 1), f"{calc}: {done}/{total}")

    def cancelled():
        return ctx.cancelled() or ctx.elapsed() > ctx.time_limit_s

    out_dir = os.path.join(ctx.workdir, "negf")
    from prayoga_negf.poisson import GridTooLarge
    from prayoga_negf.figures_ctx import FOOTER
    from prayoga_core.figures import footer
    from .. import figures as FIG
    try:
        from prayoga_tb.io import model_file_sha256
        mhash = model_file_sha256(path)
    except Exception:  # noqa: BLE001 - the footer is a convenience
        mhash = None
    token = FOOTER.set(footer(calculation=f"NEGF Transport: {calc}", recipe=params["spec"].get("name") or None,
                              model=mhash, project=FIG.project_name(ctx), run=ctx.job_id))
    try:
        r = N.run_job(spec, out_dir, progress=progress, cancelled=cancelled, log=ctx.log, run_id="run")
    except GridTooLarge as exc:
        at_most(limits, "negf.scf_max_grid_points", exc.points, "Electrostatics grid")
        raise
    except N.Cancelled:
        ctx.check()                                         # raises the right "cancelled" / "time limit" error
        raise ValueError("Stopped.") from None
    finally:
        FOOTER.reset(token)
    ctx.progress(0.98, "saving the results", force=True)
    files, buf, figs = {}, io.BytesIO(), []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:      # "Download data": spec, result, CSV
        for name in sorted(os.listdir(r["out_dir"])):
            p = os.path.join(r["out_dir"], name)
            if name.endswith((".png", ".svg")):            # "Download figures": the plots, PNG and SVG
                figs.append(p)
            else:
                zf.write(p, f"negf_{calc}/{name}")
            files[name] = ctx.save_file(name, p, CONTENT_TYPES.get(os.path.splitext(name)[1], "application/octet-stream"))
    files["zip"] = ctx.save_file(f"negf_{calc}.zip", buf.getvalue(), "application/zip")
    r.pop("out_dir", None)
    r["spec"] = params["spec"]
    r["files"] = files
    r["export_file"] = files["zip"]
    r["figures_file"] = FIG.save_zip(ctx, figs, f"negf_{calc}_figures.zip", folder=f"negf_{calc}")
    ctx.progress(1.0, "done", force=True)
    return r


# == model tools: modifiers and band edges (phase M2c) =========================================================
def _check_model_file(params: dict, keys: set) -> None:
    if not isinstance(params, dict) or set(params) - keys:
        raise ValueError("params: {" + ", ".join(sorted(keys)) + "}")
    if not isinstance(params.get("model_file"), str) or not params["model_file"]:
        raise ValueError("Build or choose the model first (step 1).")


def check_modify(params: dict, limits: dict) -> dict:
    """{model_file, modifiers: [...], seed?}: each modifier checked by prayoga_tb.modifiers.check_modifier."""
    from prayoga_tb.modifiers import check_modifier
    require(limits, "negf.enabled")
    _check_model_file(params, {"model_file", "modifiers", "seed"})
    mods = params.get("modifiers")
    if not isinstance(mods, list) or not mods:
        raise ValueError("modifiers: a list of at least one modifier")
    if len(mods) > MAX_MODIFIERS:
        raise ValueError(f"modifiers: at most {MAX_MODIFIERS}")
    out = []
    for n, m in enumerate(mods):
        try:
            m = check_modifier(m)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"modifier {n + 1}: {exc}") from None
        if m["kind"] == "scissor" and m.get("mesh") and int(_prod(m["mesh"])) > MAX_SCISSOR_KPOINTS:
            raise ValueError(f"modifier {n + 1}: scissor mesh of at most {MAX_SCISSOR_KPOINTS} k-points")
        out.append(m)
    p = {"model_file": params["model_file"], "modifiers": out}
    if params.get("seed"):
        p["seed"] = _SK()._seedname(params["seed"])
    return p


def _prod(xs) -> int:
    n = 1
    for x in xs:
        n *= int(x)
    return n


def _model_seed(path: str) -> str:
    name = os.path.basename(path)
    for suffix in ("_model.json.gz", "_model.json", ".json.gz", ".json"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


def _load(ctx, file_id: str):
    path = ctx.input_path(file_id)
    try:
        return read_model(path), path
    except (OSError, ValueError, KeyError) as exc:
        raise ValueError(f"'{os.path.basename(path)}' is not a model file: {exc}") from None


def run_modify(ctx, params: dict, limits: dict) -> dict:
    from prayoga_tb import apply
    N = _N()
    ctx.check()
    ctx.progress(0.1, "reading the model", force=True)
    model, path = _load(ctx, params["model_file"])
    ctx.progress(0.3, "applying the modifiers", force=True)
    m = apply(model, params["modifiers"])
    for w in m.warnings:
        ctx.log(f"[modify] {w}")
    ctx.check()
    seed = params.get("seed") or (_model_seed(path).removesuffix("_modified") + "_modified")
    fid = ctx.save_file(f"{seed}_model.json", json.dumps(m.to_dict()).encode(), "application/json")
    ctx.progress(1.0, "done", force=True)
    return {"model_file": fid, "base_file": params["model_file"], "seed": seed, "modifiers": m.modifiers,
            "warnings": m.warnings, "summary": N.model_summary(m)}


def check_band_edges(params: dict, limits: dict) -> dict:
    """{model_file, request}: a prayoga_tb.analysis request (edges, bands, field, angle or electric field sweep)."""
    from prayoga_tb.analysis import check_request, points
    require(limits, "negf.enabled")
    _check_model_file(params, {"model_file", "request"})
    req = check_request(params.get("request") or {})
    if req["analysis"] in ("field", "angle", "efield"):
        at_most(limits, "negf.max_field_points", points(req), "Field points")
    return {"model_file": params["model_file"], "request": req}


def run_band_edges(ctx, params: dict, limits: dict) -> dict:
    from prayoga_tb import bands as B
    from prayoga_tb.analysis import analyse
    ctx.check()
    ctx.progress(0.1, "reading the model", force=True)
    model, _ = _load(ctx, params["model_file"])
    req = params["request"]
    ctx.progress(0.2, f"band edges: {req['analysis']}", force=True)
    try:
        r = analyse(model, req, log=ctx.log)
    except ValueError as exc:
        raise ValueError(f"Band edges: {exc}") from None
    ctx.check()
    if r.get("rows"):
        out = os.path.join(ctx.workdir, "edges.csv")
        B.write_csv(r["rows"], out)
        name = {"field": "gap_vs_B.csv", "efield": "gap_vs_E.csv"}.get(req["analysis"], "gap_vs_angle.csv")
        r["files"] = {"csv": ctx.save_file(name, out, "text/csv")}
        r["csv_name"] = name
    ctx.progress(1.0, "done", force=True)
    return r


def check_continuum_fit(params: dict, limits: dict) -> dict:
    """{model_file, k0_frac: [3 numbers], band: "auto" | "cbm" | "vbm" | index, dk_per_nm?, n_valence?}"""
    require(limits, "negf.enabled")
    _check_model_file(params, {"model_file", "k0_frac", "band", "dk_per_nm", "n_valence"})
    try:
        k0 = [float(x) for x in params.get("k0_frac", [0, 0, 0])]
        dk = float(params.get("dk_per_nm", 0.02))
    except (TypeError, ValueError):
        raise ValueError("k0_frac: three numbers; dk_per_nm: a number") from None
    if len(k0) != 3 or not 0 < dk <= 0.5:
        raise ValueError("k0_frac: three fractional coordinates; 0 < dk_per_nm <= 0.5")
    band = params.get("band", "auto")
    if band not in ("auto", "cbm", "vbm") and not (isinstance(band, int) and band >= 0):
        raise ValueError("band: auto, cbm, vbm or a band index")
    nv = params.get("n_valence")
    if nv not in (None, 0) and not (isinstance(nv, int) and nv >= 1):
        raise ValueError("n_valence: the number of valence bands (1 or more), or 0 / absent")
    return {"model_file": params["model_file"], "k0_frac": k0, "band": band, "dk_per_nm": dk, "n_valence": nv or None}


def run_continuum_fit(ctx, params: dict, limits: dict) -> dict:
    from prayoga_tb.continuum import fit_continuum
    ctx.check()
    ctx.progress(0.1, "reading the model", force=True)
    model, _ = _load(ctx, params["model_file"])
    ctx.progress(0.4, "fitting the band edge", force=True)
    try:
        p = fit_continuum(model, params["k0_frac"], params["band"], params["dk_per_nm"], n_valence=params.get("n_valence"))
    except ValueError as exc:
        raise ValueError(f"Continuum fit: {exc}") from None
    ctx.progress(1.0, "done", force=True)
    return {"params": p, "model_file": params["model_file"]}


register_job(JobKind("negf.continuum_fit", "negf", "NEGF: continuum fit of a band edge", check_continuum_fit,
                     run_continuum_fit, needs_project=True))
register_job(JobKind("negf.modify", "negf", "NEGF: modify the model", check_modify, run_modify, needs_project=True))
register_job(JobKind("negf.band_edges", "negf", "NEGF: band edges", check_band_edges, run_band_edges,
                     needs_project=True))
register_job(JobKind("negf.model", "negf", "NEGF: model from a fit", check_model, run_model, needs_project=True))
for _kind, _calc in CALC_KINDS.items():
    register_job(JobKind(_kind, "negf", f"NEGF: {_calc}", _check_calc(_calc), _run_calc, needs_project=True))
