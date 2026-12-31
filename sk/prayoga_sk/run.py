# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Run an SKFitter recipe (prayoga_sk.recipe) the way the web app's jobs fit: the DFT files read into a project
folder (SKFitter's prepare_project), the model built (build_fitter), the starting values made as the web's set-up
step makes them - the model's defaults, a parameter set (skfitter.params.starting_values), the recipe's initial /
bounds / fix (an illustrative project's fixed values) - or from a previous fit as ``skfitter fit`` does (start_from),
then SKFitter's run_fit_job; the fitted model is written as a prayoga-sk-model file (prayoga_tb.sk.SKModel, what
Properties and NEGF Transport read) with its SHA-256, and the recipe's checks are evaluated on the fit's numbers
(``report_data``)."""
from __future__ import annotations

import json
import math
import os
import time
from collections import OrderedDict
from typing import Callable, Mapping, Optional

import numpy as np

from prayoga_core.checks import evaluate_check

from . import recipe as R

REPORT = "skfitter_recipe_report.json"
RECIPE_FILE = "skfitter_recipe.yaml"


def _quiet(*_a, **_k):
    pass


def _level(v):
    return round(float(v), 4) if v is not None and math.isfinite(float(v)) else None


def band_edges(e_dft, e_tb) -> dict:
    """The highest fitted level at or below E_F and the lowest above it, anywhere on the path, for DFT and the model
    (eV from E_F; bands rounded to 6 decimals first, as the web's fit result has them): {dft|tb: {vbm, cbm, gap}}."""
    out = {}
    for who, arr in (("dft", e_dft), ("tb", e_tb)):
        e = np.round(np.asarray(arr, float), 6)
        e = e[np.isfinite(e)]
        lo, hi = e[e <= 0.0], e[e > 0.0]
        vbm = float(lo.max()) if lo.size else None
        cbm = float(hi.min()) if hi.size else None
        out[who] = {"vbm": _level(vbm), "cbm": _level(cbm),
                    "gap": _level(cbm - vbm) if vbm is not None and cbm is not None else None}
    return out


def report_data(fitter, job: Mapping) -> dict:
    """The numbers a recipe's checks read (prayoga_sk.recipe.QUANTITIES): the errors (meV) - all bands in the window,
    at the symmetry points, within the Fermi window and within 1 eV of E_F -, the band edges and gap of DFT and of the
    model, the gaps near E_F, the number of parameters and how many ended at a bound."""
    import skfitter.workflow as J
    rep = job.get("report") or {}
    try:
        v = float(fitter.fit_error_report(fermi_window=1.0)["near_fermi"])
        nf1 = v if math.isfinite(v) else None
    except Exception:  # noqa: BLE001
        nf1 = None

    def meV(x):
        return round(float(x), 2) if x is not None and math.isfinite(float(x)) else None

    e_dft = np.asarray(fitter.target_dft_bands)
    e_tb = np.asarray(fitter.tb_bands)[:, fitter.target_tb_band_indices]
    rows = J.free_parameter_rows(fitter, job.get("bounds") or None, job.get("initial") or None)
    gaps = None
    try:
        fr = J.fit_report(fitter, {"rmse": float(job.get("rmse") or 0.0), "report": rep, "bounds": job.get("bounds")
                                   or {}, "cancelled": bool(job.get("cancelled"))}, float(job.get("wall_s") or 0.0))
        g = (fr.get("gaps_near_fermi") or {}).get("rms_meV")
        gaps = round(float(g), 2) if g is not None and math.isfinite(float(g)) else None
    except Exception:  # noqa: BLE001
        pass
    return {"errors_meV": {"rmse": meV(rep.get("all")), "symmetry_points": meV(rep.get("symmetry_points")),
                           "near_fermi": meV(rep.get("near_fermi")), "near_fermi_1eV": meV(nf1)},
            "edges_eV": band_edges(e_dft, e_tb),
            "gaps_near_fermi_rms_meV": gaps,
            "n_params": len(fitter._get_param_keys()),
            "at_bounds": sum(1 for r in rows if r[5])}


# == starting values ==================================================================================================
def starting_values(norm: Mapping, fitter, cfg: Mapping, dft: Mapping, base_dir: Optional[str] = None,
                    param_set: Optional[Callable] = None, log=print) -> tuple:
    """(initial, bounds, notes) as the web's set-up step makes the table - the model's defaults, then the parameter
    set (``param_set(id)`` -> the set's data; default: SKFitter's bundled sets), then start.initial / start.bounds /
    start.fix - and, with start.parameters / start.from, a previous fit's values as ``skfitter fit`` takes them
    (start_from: they win over start.initial; the bounds widen to include them)."""
    import skfitter.params as SP
    import skfitter.workflow as J
    from skfitter.core import expand_global_exchange
    start = norm.get("start") or {}
    keys = list(fitter._get_param_keys())
    notes = []
    initial = {k: float(v) for k, v in J.default_initials(fitter, dft).items()}
    bounds = {k: tuple(float(x) for x in J.default_bound(k)) for k in keys}
    set_id = start.get("set", "harrison")
    if set_id not in ("default", "", None):
        bundled = SP.bundled_sets()
        data = param_set(set_id) if param_set else bundled.get(set_id)
        if data is None:
            raise ValueError(f"start.set: {set_id!r} is not a parameter set here ({', '.join(sorted(bundled))}, "
                             "default)")
        nist = (param_set("nist") if param_set else None) or bundled.get("nist")
        env = J.model_env(fitter, dict(cfg), dft)
        sv = SP.starting_values(data, env, keys, initial, bounds, nist_atoms=(nist or {}).get("atoms"))
        initial = {k: float(v) for k, v in sv["initial"].items()}
        bounds = {k: (float(b[0]), float(b[1])) for k, b in sv["bounds"].items()}
        notes.append(f"starting values: parameter set {set_id}")
    from_prev = set()
    prev_obj = start.get("parameters")
    if prev_obj is None and start.get("from"):
        prev_obj = R.read_parameter_file(os.path.join(base_dir or ".", start["from"]))
    if prev_obj is not None:
        prev = {k: float(v) for k, v in prev_obj["parameters"].items()}
        settings = prev_obj.get("settings") or {}
        prev = fitter.convert_legacy_params(prev, settings)
        if any(getattr(fitter, "onsite_mix_terms", None) or []) and any(k.startswith("e_mix") for k in prev):
            settings = fitter.align_saved_settings(settings)
            if not fitter.adopt_onsite_mix_basis(settings.get("onsite_mix_matrices"), "start.parameters"):
                raise ValueError("start.parameters: their on-site mixing terms do not match this model's")
        prev_decay = settings.get("hopping_mode", "decay") == "decay" if settings else \
            any(k.startswith("eta_") for k in prev)
        if cfg.get("hopping_mode") == "shell" and prev_decay:
            prev = {**fitter.shell_start_from_decay(prev, settings.get("fixed_eta")), **prev}
        prev = {**fitter.split_start(prev), **prev}
        for k in keys:
            if k in prev:
                from_prev.add(k)
                v = float(prev[k])
                lo, hi = bounds.get(k, (v - 1.0, v + 1.0))
                if k.startswith(("v_", "s_")):
                    w = max(1.0, 0.6 * abs(v))
                    lo, hi = min(lo, v - w), max(hi, v + w)
                bounds[k], initial[k] = (min(lo, v), max(hi, v)), v
        rest = len(keys) - len(from_prev)
        set_note = f"starting values: parameter set {set_id}"
        if set_note in notes:                    # the report names only where the values came from: the previous fit,
            notes.remove(set_note)               # and the set only for the ones it did not have
        notes.append(f"{len(from_prev)} of {len(keys)} starting values from the previous fit"
                     + (f"; the other {rest} from parameter set {set_id}"
                        if rest and set_id not in ("default", "", None) else ""))
    parts = {p: expand_global_exchange(dict(start.get(p) or {}), keys) for p in ("initial", "bounds", "fix")}
    unknown = sorted({k for p in parts.values() for k in p if k not in keys})
    if unknown:
        raise ValueError("start: parameter(s) not in this model: " + ", ".join(unknown))
    for k, v in parts["initial"].items():
        if k not in from_prev:
            initial[k] = float(v)
    for k, (lo, hi) in parts["bounds"].items():
        lo, hi = float(lo), float(hi)
        if k in from_prev:
            lo, hi = min(lo, initial[k]), max(hi, initial[k])
        bounds[k] = (lo, hi)
    for k, v in parts["fix"].items():
        v = float(v)
        initial[k], bounds[k] = v, (v - 1e-6, v + 1e-6)
    return initial, {k: list(v) for k, v in bounds.items()}, notes


# == the run ==========================================================================================================
def engine_side_data(norm: Mapping, cfg: Mapping, base_dir: str) -> dict:
    """cfg with SKFitter's extra_data / spin_data from the recipe's files (skfitter.toml's [dft.extra] / [dft] spin)."""
    out = {k: v for k, v in cfg.items() if k not in ("extra_kpoints", "spin_texture")}
    src = norm["source"]
    e = src.get("extra")
    if e is not None:
        ed = {"xml": os.path.join(base_dir, e["xml"]), "weight": float(e["weight"]), "holdout": float(e["holdout"]),
              "seed": int(e["seed"])}
        for k in ("projwfc", "bands_in", "spin"):
            if e.get(k):
                ed[k] = os.path.join(base_dir, e[k])
        out["extra_data"] = ed
    if src.get("spin"):
        if src.get("code") == "vasp":
            out["spin_data"] = {"code": "vasp", "path": os.path.join(base_dir, src["files"]["vasprun"])}
        else:
            out["spin_data"] = {"code": "espresso", "path": os.path.join(base_dir, src["spin"])}
    return out


def run_recipe(recipe, base_dir: str = ".", out_dir: Optional[str] = None, *, param_set: Optional[Callable] = None,
               log=_quiet, progress=None, metric=None, cancelled=None) -> dict:
    """Run a recipe from its DFT files (source.files, relative to ``base_dir``) in ``out_dir`` (default
    base_dir/out): {recipe (normalized), sha256, data (report_data), checks (evaluated), warnings, files
    {fit, model, report, recipe}, model_sha256, fitter}. Raises RecipeError / ValueError."""
    import skfitter.workflow as J
    from prayoga_tb.io import model_bytes, model_file_sha256
    from prayoga_tb.sk import SKModel
    base_dir = os.path.abspath(base_dir)
    issues = R.check_recipe(recipe, base_dir=base_dir)
    if R.errors(issues):
        raise R.RecipeError(issues)
    norm = R.normalize(recipe, base_dir)
    warnings = [f"{i.where}: {i.message}" for i in issues if i.level == "warning"]
    src = norm["source"]
    if src.get("project"):
        raise ValueError("source: project - this recipe runs on a project's DFT run in the web app; give "
                         "source.files to run it here")
    progress = progress or _quiet
    out_dir = os.path.abspath(out_dir or os.path.join(base_dir, "out"))
    os.makedirs(out_dir, exist_ok=True)
    code = src["code"]
    sources = {R.FILE_KEYS[code][k]: os.path.join(base_dir, v) for k, v in src["files"].items()}
    progress(0.02, "reading the DFT files")
    with J.project_lock(out_dir):
        J.write_project_file(out_dir, dft_code=code)
    dft = J.prepare_project(out_dir, code, sources, _quiet, log)
    meta = dft["meta"]
    cfg, opts = R.engine_setup(norm, meta["elements"], len(meta["sites"]))
    ecfg = engine_side_data(norm, cfg, base_dir)
    progress(0.08, "building the model")
    with J.captured(log):
        fitter = J.build_fitter(ecfg, out_dir)
    initial, bounds, notes = starting_values(norm, fitter, cfg, dft, base_dir, param_set, log)
    seed = norm["seed"]
    hist = {"best": None}

    def _metric(n, rmse):
        hist["best"] = float(rmse)
        if metric:
            metric(n, rmse)

    def _progress(f, text):
        b = hist["best"]
        progress(0.1 + 0.85 * max(0.0, float(f)), text + (f" · best RMSE {b:.2f} meV" if b is not None else ""))

    t0 = time.monotonic()
    job = J.run_fit_job(ecfg, opts, initial, bounds, out_dir, seed, _progress, _metric, cancelled or (lambda: False),
                        log=log, dft=dft)
    job["wall_s"] = round(time.monotonic() - t0, 1)
    fitter = job["fitter"]
    if job.get("cancelled"):
        warnings.append("the fit was stopped before it finished: the best parameters found so far were kept")
    data = report_data(fitter, job)
    sha = R.recipe_sha256(norm)
    model = SKModel.from_fitter(fitter, source={"skfitter_recipe": norm["name"], "recipe_sha256": sha, "seed": seed})
    model_path = os.path.join(out_dir, f"{seed}_model.json")
    with open(model_path, "wb") as fh:                       # the hashed form: sha256(file) == model_sha256
        fh.write(model_bytes(model.to_dict()))
    model_sha = model_file_sha256(model_path)
    if norm.get("model_sha256") and norm["model_sha256"] != model_sha:
        notes.append("the fitted model is not the one the recipe recorded (model_sha256): expected after a change of "
                     "SKFitter, NumPy or the machine; a Properties recipe naming the recorded model gets a warning")
    checks = [evaluate_check(ch, {"data": data}) for ch in norm["checks"]]
    import skfitter
    report = OrderedDict(format="prayoga-skfitter-recipe-report", recipe=norm["name"], recipe_sha256=sha,
                         skfitter=str(getattr(skfitter, "__version__", "?")), wall_s=job["wall_s"],
                         stopped=bool(job.get("cancelled")), data=data, checks=checks, model_sha256=model_sha,
                         notes=notes, warnings=warnings)
    report_path = os.path.join(out_dir, REPORT)
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)
    recipe_path = os.path.join(out_dir, RECIPE_FILE)
    with open(recipe_path, "w", encoding="utf-8") as fh:
        fh.write(R.dump_recipe(_with_absolute_files(norm, base_dir, out_dir)))
    progress(1.0, "done")
    files = {"fit": job["files"]["json"], "model": model_path, "report": report_path, "recipe": recipe_path}
    return {"recipe": norm, "sha256": sha, "data": data, "checks": checks, "warnings": warnings, "notes": notes,
            "files": files, "model_sha256": model_sha, "fitter": fitter, "wall_s": job["wall_s"]}


def _with_absolute_files(norm: Mapping, base_dir: str, out_dir: str) -> dict:
    """The recipe as run, written into the run folder: its file names made relative to that folder."""
    import copy
    r = copy.deepcopy(dict(norm))
    src = r["source"]

    def rel(p):
        return os.path.relpath(os.path.join(base_dir, p), out_dir).replace(os.sep, "/")
    if src.get("files"):
        src["files"] = {k: rel(v) for k, v in src["files"].items()}
    for k in R.EXTRA_FILES:
        if (src.get("extra") or {}).get(k):
            src["extra"][k] = rel(src["extra"][k])
    if isinstance(src.get("spin"), str):
        src["spin"] = rel(src["spin"])
    if (r.get("start") or {}).get("from"):
        r["start"]["from"] = rel(r["start"]["from"])
    return r


def export_run(run_dir: str, with_checks: bool = False, source: str = "") -> dict:
    """The recipe of a finished command-line run (its folder): the recipe as run, with the fitted parameters
    embedded as start.parameters (and their SHA-256; start.from dropped), the fitted model's SHA-256 and - ``with_checks``
    - the recipe's checks with the run's own numbers in its regression checks, its validation checks kept as they are,
    and regression checks of the usual errors added (recipe.export_checks)."""
    norm = R.normalize(R.load_recipe(os.path.join(run_dir, RECIPE_FILE)), run_dir)
    with open(os.path.join(run_dir, REPORT), encoding="utf-8") as fh:
        rep = json.load(fh)
    params = R.read_parameter_file(os.path.join(run_dir, f"{norm['seed']}_fit.json"))
    start = OrderedDict((k, v) for k, v in (norm.get("start") or {}).items() if k not in ("from", "parameters",
                                                                                           "sha256"))
    start["parameters"] = params
    start["sha256"] = R.parameters_sha256(params)
    norm["start"] = start
    if with_checks:
        norm["checks"] = R.export_checks(norm.get("checks"), rep["data"],
                                         source or f"this fit (SKFitter {rep.get('skfitter')})")
    norm["model_sha256"] = rep["model_sha256"]
    return norm
