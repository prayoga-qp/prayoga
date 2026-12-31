# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Illustrative projects ("Materials - Illustrative Projects"): ready-made SKFitter projects that show one feature each.

Each example is a folder <examples_dir>/skfitter/<id>/ with the DFT files, a GUIDE.md (what makes the fit and the
calculation work) and example.json:

    id, order, name, material, speciality (list), summary     what the list shows
    code                 "vasp" | "espresso"
    files                {role: file name in the folder}  (roles: skfitter.workflow.PROJECT_FILES); a name ending in
                         .gz is a gzipped file, given to the user unpacked (without .gz)
    seed                 seedname of the fit
    cfg, opts            the fit set-up (web step 2), as the web form stores it
    start_set            parameter set for the starting values ("default", "harrison", "nist", ...)
    overrides            {parameter: [start, lower, upper]} applied on top of the starting values
    export_kmesh         optional: the Wannier export k-mesh of step 4
    properties_continue  optional: {what, calculations: [{calculator, inputs}], modifiers?} - what the example continues
                         with in Properties (modifiers: model changes the Properties project offers to apply first) in
                         Properties ("Continue in Properties" on step 4 makes a Properties project of the user's fit
                         with these calculations suggested; it keeps the example's Advanced resources)
    steps                optional: {dft | setup | result | properties: one line shown on that step}

Opening an example gives the user a project of their own with copies of the files and the set-up filled in; the
user then runs each step (read the DFT data, build the model, fit, compute). One project per example and user;
opening it again returns that project. Illustrative projects do not count against the plan's number of projects.

"DFT - Illustrative Projects" are finished Quantum ESPRESSO runs of the DFT module (the G-6 pilot's ten materials),
in <examples_dir>/dft/<id>/ (ids start with "dft-"): example.json -
    id, order, name, material, speciality, summary, seed   as above
    recipe               the run's recipe (a JSON file in the folder)
    files                the run's files: qe_bands.xml, qe_bands.in, qe_scf.out, qe_projwfc_up [, _down], qe_dos.json,
                         provenance.json, qe_run.zip (each may be .gz)
    run                  the run's summary (summary.json: {"qe": the result's qe summary, ...})
    reference            what the result is compared with, check: one line on how it compares
    tries                [{id, title, about, change}]: "try this" - a new DFT project with the recipe changed
                         (change: protocol, library, spin, set {dotted.path: value}, unset [paths], scale, dos)
    runs                 optional (defect projects, D-3): the other runs of the project - [{seed, title, recipe, run,
                         files}] with paths relative to the example's folder: the host reference, the element
                         references, other charge states; each is copied in as a run of its own, so that the
                         Defect levels and Formation energy tabs find them
Opening one gives the user a DFT project of their own whose run is the finished one (a dft.example job copies the files
and reads them: bands, DOS, summary, provenance, "Use in SKFitter" work as after a real run); "try this" makes a new
DFT project with the changed recipe, ready to check and run.

"NEGF - Illustrative Projects" are ready-made NEGF Transport projects, in <examples_dir>/negf/<id>/ (ids start with
"negf-"): example.json -
    id, order, name, material, speciality, summary, seed   as above
    model                the model file in the folder (<seed>_model.json: an SK model or a Wannier90 TB model; .gz ok)
    model_source         one line on where the model comes from (a fit, a textbook model, Wannier90 files)
    memory               the workspace's settings on top of the defaults (NEGF_DEFAULTS): device, calc, form,
                         electrostatics - as the web workspace stores them (project.settings.negf)
    expect               one line: what the calculation shows when it works
    steps                optional: {model | device | gates | calc: one line shown on that step}
    tries                [{id, title, about, change: {memory: {...}}}]: "try this" - a new NEGF project with those settings
                         changed (merged into the example's settings)
Opening one gives the user an NEGF project of their own with a copy of the model file, its summary and the settings
filled in: the user goes straight to the device, looks at it and runs the calculation. tools/negf_examples makes the
model files again from data in the repository.

"Properties - Illustrative Projects" are ready-made Properties projects, in <examples_dir>/properties/<id>/ (ids
start with "props-"): example.json -
    id, order, name, material, speciality, summary, seed   as above
    model                the model: a file in the folder (<seed>_model.json, .gz ok: a Materials project's fit) or
                         {"textbook": name, "params": {...}} (prayoga_tb.textbook.CATALOGUE)
    modifiers            optional: changes applied to it (prayoga_tb modifiers: fields, masses, scissor)
    model_source         one line on where the model comes from
    calculations         [{calculator, inputs, note}]: the guide's sequence (the first one is shown first)
    expect               one line: what the calculations show when they work
    counterpart          optional: the Materials illustrative project it continues (its "Continue in Properties"
                         links here; this example's model is that project's fit)
    tries                [{id, title, about, change}]: "try this" - a new Properties project with the model or the
                         calculations changed; change: {params: {...}} (a textbook model's parameters),
                         {modifiers: [...]} (added to the example's), {set_modifiers: [...]} (instead of them),
                         {inputs: {calculator: {...}}}, {calculator: id}, {engines: {calculator: engine}}
Opening one gives the user a Properties project of their own with the model file, its summary and the calculations
filled in; "try this" makes a new one (settings.continued_from: the example, for its Advanced resources).
tools/properties_examples/make_models.py makes the fitted models again from the Materials projects.

Access (admin panel, table example_access): an example is open to all users (the default) or only to the users an
admin lists; admins see every example. An example.json may name the plans it is for ("plans": ["advanced"], e.g. a
run too large for the other plans' limits): then only users on those plans see it (and the users an admin lists). With "Advanced plan" on, the jobs of a user's own copy of the example run
with the Advanced plan's per-job resources (BOOSTED: the SKFitter features and limits, the time per job, the queue)
while the account's own quotas (jobs per day, compute budget, storage) stay those of the user's plan.
"""
from __future__ import annotations

import copy
import gzip
import json
import os
import shutil
import tempfile
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Dict, Optional

from .config import get_settings
from .entitlements import REGISTRY, builtin_plan_values, effective_limits, user_limits

REQUIRED = ("id", "name", "material", "speciality", "code", "files", "seed", "cfg")
REQUIRED_DFT = ("id", "name", "material", "speciality", "summary", "seed", "recipe", "files", "run")
REQUIRED_NEGF = ("id", "name", "material", "speciality", "summary", "seed", "model", "memory")
REQUIRED_PROPS = ("id", "name", "material", "speciality", "summary", "seed", "model", "model_source", "calculations",
                  "expect")
REQUIRED_WANNIER = ("id", "name", "material", "speciality", "summary", "seed", "recipe", "dft", "wannier", "expect")
PRODUCTS = {"skfitter": REQUIRED, "dft": REQUIRED_DFT, "negf": REQUIRED_NEGF, "properties": REQUIRED_PROPS,
            "wannier": REQUIRED_WANNIER}
PREFIX = {"dft": "dft-", "negf": "negf-", "properties": "props-", "wannier": "wannier-"}


def examples_dir() -> Path:
    """<settings.examples_dir>, else the repository's examples/ folder (running from the source tree)."""
    configured = get_settings().examples_dir
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[2] / "examples"


@lru_cache(maxsize=4)
def _load(root: str) -> tuple:
    out = []
    for product, required in PRODUCTS.items():
        base = Path(root) / product
        if not base.is_dir():
            continue
        found = []
        for d in sorted(base.iterdir()):
            spec = d / "example.json"
            if not spec.is_file():
                continue
            with open(spec, encoding="utf-8") as fh:
                ex = json.load(fh)
            missing = [k for k in required if k not in ex]
            if missing:
                raise ValueError(f"{spec}: missing {missing}")
            if ex["id"] != d.name:
                raise ValueError(f"{spec}: id {ex['id']!r} is not the folder name {d.name!r}")
            if product in PREFIX and not ex["id"].startswith(PREFIX[product]):
                raise ValueError(f"{spec}: the id of a {product.upper()} illustrative project starts with "
                                 f"'{PREFIX[product]}'")
            ex["_dir"], ex["product"] = str(d), product
            found.append(ex)
        found.sort(key=lambda e: (e.get("order", 99), e["id"]))
        out += found
    return tuple(out)


def all_examples() -> list:
    return list(_load(str(examples_dir())))


def get_example(example_id: str) -> Optional[dict]:
    return next((e for e in all_examples() if e["id"] == example_id), None)


def public(ex: dict, with_guide: bool = False) -> dict:
    """What the web app sees of an example (no server paths)."""
    out = {k: ex.get(k) for k in ("id", "order", "name", "material", "speciality", "summary", "code", "steps",
                                  "properties_continue")}
    out["product"] = ex.get("product", "skfitter")
    if out["product"] == "dft":
        out["code"] = "espresso"
        out["files"] = sorted(user_name(n) for n in ex["files"])
        out.update({k: ex.get(k) for k in ("reference", "check")})
        out["result"] = dft_run(ex).get("qe") or {}
        out["tries"] = [{k: t.get(k) for k in ("id", "title", "about")} for t in ex.get("tries", [])]
        out["runs"] = [{"seed": r["seed"], "title": r.get("title") or r["seed"]} for r in ex.get("runs") or []]
    elif out["product"] == "negf":
        out["code"] = "negf"
        out["files"] = [user_name(ex["model"])]
        out.update({k: ex.get(k) for k in ("expect", "model_source")})
        mem = negf_memory(ex)
        out["calc"] = mem["calc"]
        out["tries"] = [{k: t.get(k) for k in ("id", "title", "about")} for t in ex.get("tries", [])]
    elif out["product"] == "wannier":
        out["code"] = "wannier"
        out["files"] = sorted(user_name(os.path.basename(n)) for n in ex["wannier"]["files"])
        out.update({k: ex.get(k) for k in ("expect", "dft_example", "reference")})
        out["result"] = wannier_result(ex)
        out["recipe"] = wannier_recipe(ex)
        out["tries"] = [{k: t.get(k) for k in ("id", "title", "about")} for t in ex.get("tries", [])]
    elif out["product"] == "properties":
        out["code"] = "properties"
        m = ex["model"]
        out["files"] = [user_name(m)] if isinstance(m, str) else []
        out["textbook"] = m.get("textbook") if isinstance(m, dict) else None
        out.update({k: ex.get(k) for k in ("expect", "model_source", "counterpart")})
        out["calculations"] = [{"calculator": c["calculator"], "note": c.get("note", "")} for c in ex["calculations"]]
        out["tries"] = [{k: t.get(k) for k in ("id", "title", "about")} for t in ex.get("tries", [])]
    else:
        out["files"] = sorted(user_name(n) for n in ex["files"].values())
        out["properties_counterpart"] = properties_counterpart(ex["id"])
    if with_guide:
        guide = Path(ex["_dir"]) / ex.get("guide", "GUIDE.md")
        out["guide"] = guide.read_text(encoding="utf-8") if guide.is_file() else ""
    return out


def user_name(name: str) -> str:
    """The name of an example file in the user's project (a gzipped file is given unpacked)."""
    return name[:-3] if name.endswith(".gz") else name


@contextmanager
def unpacked(path: str):
    """(path, name) of the file as the user gets it: a .gz file unpacked into a temporary file, others as they are."""
    name = user_name(os.path.basename(path))
    if not path.endswith(".gz"):
        yield path, name
        return
    fd, tmp = tempfile.mkstemp(suffix="-" + name)
    try:
        with os.fdopen(fd, "wb") as out, gzip.open(path, "rb") as src:
            shutil.copyfileobj(src, out, 1 << 20)
        yield tmp, name
    finally:
        os.unlink(tmp)


def _dft_part(ex: dict, run: Optional[int] = None) -> dict:
    """{recipe, run, files[, seed]} of the DFT run an example holds: a DFT illustrative project's own keys (or, with
    ``run``, its runs[run]: a defect project's other runs), or a Wannier illustrative project's "dft" (the run its
    Wannier run started from; paths relative to the example's folder)."""
    if run is not None:
        runs = ex.get("runs") or []
        if not 0 <= int(run) < len(runs):
            raise ValueError("no such run in this illustrative project")
        return runs[int(run)]
    return ex["dft"] if ex.get("product") == "wannier" else ex


def dft_run(ex: dict, run: Optional[int] = None) -> dict:
    """The summary of a DFT illustrative project's run (its run file)."""
    path = Path(ex["_dir"]) / _dft_part(ex, run)["run"]
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def dft_recipe(ex: dict, run: Optional[int] = None) -> dict:
    return json.loads((Path(ex["_dir"]) / _dft_part(ex, run)["recipe"]).read_text(encoding="utf-8"))


def dft_seed(ex: dict, run: Optional[int] = None) -> str:
    return _dft_part(ex, run).get("seed") or ex["seed"]


def dft_files(ex: dict, run: Optional[int] = None) -> dict:
    """{name as the user gets it: path in the example folder} of a DFT illustrative project's run."""
    return {user_name(os.path.basename(n)): os.path.join(ex["_dir"], n) for n in _dft_part(ex, run)["files"]}


# -- Wannier illustrative projects -----------------------------------------------------------------------------------
def wannier_recipe(ex: dict) -> dict:
    return json.loads((Path(ex["_dir"]) / ex["recipe"]).read_text(encoding="utf-8"))


def wannier_files(ex: dict) -> dict:
    """{name as the user gets it: path} of a Wannier illustrative project's finished run (with its summary and band
    plot)."""
    w = ex["wannier"]
    names = list(w["files"]) + [w["summary"]] + ([w["bands"]] if w.get("bands") else [])
    return {user_name(os.path.basename(n)): os.path.join(ex["_dir"], n) for n in names}


def wannier_summary(ex: dict) -> dict:
    path = Path(ex["_dir"]) / ex["wannier"]["summary"]
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def wannier_result(ex: dict) -> dict:
    """The run's headline numbers for the gallery: Ω, band error, functions, convergence, time."""
    s = wannier_summary(ex)
    seeds = s.get("seeds") or []
    q = (s.get("quality") or {}).get(seeds[0], {}) if seeds else {}
    err = q.get("band_error_path") or q.get("band_error_mesh") or {}
    w = (s.get("wout") or {}).get(seeds[0], {}) if seeds else {}
    return {"num_wann": s.get("num_wann"), "omega_A2": (q.get("spreads") or {}).get("Total"),
            "band_error_max_eV": err.get("max"), "band_error_rms_eV": err.get("rms"),
            "converged": bool(w.get("converged")) and w.get("dis_converged") is not False,
            "warnings": len(s.get("warnings") or []), "efermi_eV": s.get("efermi_eV"),
            "wannier90_version": s.get("wannier90_version"), "total_s": s.get("total_s")}


def wannier_memory(ex: dict, change: Optional[dict] = None) -> dict:
    """project.settings.wannier of a project from this example (the web workspace's WannierMemory): the recipe's
    settings, with a "try this" change ({"recipe": {...}} merged into the recipe) on top."""
    rec = deep_update(wannier_recipe(ex), (change or {}).get("recipe") or {})
    proj = dict(rec.get("projections") or {})
    expert = proj.pop("expert", [])
    ex_bands = rec.get("exclude_bands")
    return {"source": "dft", "seed": rec.get("seed") or ex["seed"], "mesh": list(rec["mesh"]),
            "num_bands": rec.get("num_bands"), "exclude_bands": ex_bands if isinstance(ex_bands, str) else
            ", ".join(str(b) for b in (ex_bands or [])),
            "projections": proj, "expert": "\n".join(expert), "num_wann": rec.get("num_wann"),
            "windows": {k: v for k, v in rec["windows"].items() if v is not None} if rec.get("windows") else None,
            "iterations": {"disentangle": 500, "localise": 200, **(rec.get("iterations") or {})},
            "dft_label": ex["material"], "spin": rec.get("spin", "none"), "hop_cutoff": 0}


def _set(d: dict, path: str, value) -> None:
    keys = path.split(".")
    for k in keys[:-1]:
        if not isinstance(d.get(k), dict):
            d[k] = {}
        d = d[k]
    d[keys[-1]] = value


def _unset(d: dict, path: str) -> None:
    keys = path.split(".")
    for k in keys[:-1]:
        d = d.get(k) if isinstance(d, dict) else None
        if d is None:
            return
    if isinstance(d, dict):
        d.pop(keys[-1], None)


def apply_try(recipe: dict, change: dict, library=None) -> tuple:
    """(the recipe with a "try this" change, notes): unset, set, spin, scale (the lattice), then the protocol (or, after a
    spin change, the recipe's own protocol again: spin-orbit needs fully relativistic files), then dos."""
    import copy
    r = copy.deepcopy(recipe)
    notes = []
    for path in change.get("unset", []):
        _unset(r, path)
    for path, value in (change.get("set") or {}).items():
        _set(r, path, value)
    if change.get("spin"):
        r["spin"] = change["spin"]
    if change.get("scale"):
        st = r.get("structure", {})
        lat = st.get("lattice", {})
        f = float(change["scale"])
        if isinstance(lat.get("vectors"), list):
            lat["vectors"] = [[round(x * f, 8) for x in v] for v in lat["vectors"]]
        for k in ("a", "b", "c"):
            if isinstance(lat.get(k), (int, float)):
                lat[k] = round(lat[k] * f, 8)
        cd = lat.get("celldm")
        if isinstance(cd, dict):
            for k in (1, "1"):
                if k in cd:
                    cd[k] = round(float(cd[k]) * f, 8)
        if str(st.get("positions", "crystal")).lower() in ("angstrom", "bohr"):
            st["atoms"] = [[a[0]] + [round(float(x) * f, 8) for x in a[1:4]] for a in st.get("atoms", [])]
        notes.append(f"lattice scaled by {f:g}")
    protocol = change.get("protocol") or (((r.get("protocol") or {}).get("name") or "balanced")
                                          if change.get("spin") else None)
    if protocol and library is not None and len(library):
        import prayoga_dft.qe_library as L
        lib_name = change.get("library") or (None if change.get("spin") else (r.get("protocol") or {}).get("library"))
        if lib_name and lib_name not in library.sources:
            notes.append(f"the library {lib_name} is not on this server: the default library is used")
            lib_name = None
        r, more = L.apply_protocol(r, library, protocol, lib_name)
        notes += list(more)
    if "dos" in change:
        if change["dos"]:
            r["dos"] = change["dos"] if isinstance(change["dos"], dict) else {}
        else:
            r.pop("dos", None)
    return r, notes


# -- NEGF illustrative projects: the workspace settings ----------------------------------------------------------------
# The defaults of the web workspace (web/src/lib/negf.ts: defaultMemory, defaultElectrostatics, defaultHubbard), so a
# project opened from an example holds complete settings; example.json gives only what differs.
NEGF_DEFAULTS = {
    "device": {"transport_axis": 0, "length": 6, "cells": {"1": 4, "2": 1}, "lead_cells": 1, "supercell": None},
    "calc": "transmission",
    "form": {"name": "", "energies": {"min": -2, "max": 2, "n": 201}, "spin": "auto",
             "iv": {"bias_min": -0.5, "bias_max": 0.5, "n": 11, "mu": 0, "temperature_K": 300, "mode": "rigid",
                    "dE": 0.002},
             "ldos": {"energy": 0}},
    "electrostatics": {"temperature_K": 300, "mu": 0, "eps_r": 1, "grid": 1, "vacuum": 8, "doping": 0, "gates": [],
                       "tol_meV": 1, "max_iter": 60, "mixing": 0.3, "dE": 0.002},
}
GATE_DEFAULTS = {"name": "gate", "side": "below", "distance": 10, "thickness": 2, "voltage": 1, "eps_r": None, "x": None,
                 "y": None}
HUBBARD_DEFAULTS = {"enabled": True, "U": {}, "seed": "auto", "lead_magnetism": True}
SCF_IV_DEFAULTS = {"bias_min": -0.3, "bias_max": 0.3, "n": 7, "dE": 0.002}
# superconducting contacts: the web workspace's ScForm (lib/sc.ts defaultSc) and what it sends (scSpec)
G_E = 2.0023193
SC_CONTACT_DEFAULTS = {"name": "Pd", "delta_meV": 0.3, "phase_deg": 0, "Tc_K": None, "Bc_T": None, "mu_meV": 0,
                       "law": "gl", "field_axes": "wire",
                       "axes_deg": {"tilt_deg": 0, "azimuth_deg": 0, "roll_deg": 0},
                       "response_T2": [[1, 0, 0], [0, 1, 0], [0, 0, 1]]}
SC_FORM_DEFAULTS = {
    "contacts": [SC_CONTACT_DEFAULTS], "left": "normal", "right": 0, "regions": [], "probe": None,
    "g_mode": "isotropic", "g": G_E, "g_diag": [G_E, G_E, G_E], "g_tensor": [[G_E, 0, 0], [0, G_E, 0], [0, 0, G_E]],
    "g_element": {}, "B_T": [0, 0, 0], "peierls": True, "mu_meV": 0, "gate": {"cells": None, "V_meV": 0},
    "temperature_K": 0, "charging_energy_meV": 0, "bias": {"min_mV": -1, "max_mV": 1, "n": 201},
    "sweep": {"variable": "B", "min": 0, "max": 2, "n": 21, "direction": "z", "theta_deg": 0, "phi_deg": 0, "plane": "XY",
              "B_T": 0.9},
    "gap": False, "method": "coherent",
    "tunnel": {"probe_contact": 0, "gamma_meV": 0.005, "G_N": 0.2, "wire": "bdg", "wire_contact": 0, "wire_gamma_meV": 0,
               "cells": [0, 1], "dE_meV": 0.005},
    "abs": {"contact": 1, "phase_min_deg": 0, "phase_max_deg": 360, "n": 37, "levels": 12, "map": False},
    "ldos": {"energy_meV": 0},
    "cb": {"levels": "model", "manual_meV": [0, 0, 0.5, 0.5], "n_levels": 6, "lever_arm": 0.1, "n0": 0,
           "gate_mV": {"min": -20, "max": 20, "n": 81}, "gamma_L_ueV": 1, "gamma_R_ueV": 1, "rates": "constant",
           "dynes_meV": 0.01, "island": "levels", "G_L": 0.3, "G_R": 0.3, "mode": "gate", "gate_fixed_mV": 0,
           "eta": 0.5, "gate_Q_per_T2": None},
    "orientation": {"tilt_deg": 0, "azimuth_deg": 0},
}
SC_CALCS = ("sc_conductance", "sc_map", "sc_abs", "sc_ldos", "cb_map")


def sc_g_spec(f: dict):
    diag = lambda d: [[d[0], 0, 0], [0, d[1], 0], [0, 0, d[2]]]
    mode = f.get("g_mode", "isotropic")
    if mode == "diagonal":
        return diag(f["g_diag"])
    if mode == "tensor":
        return f["g_tensor"]
    if mode == "element":
        return {el: diag(d) for el, d in f["g_element"].items()}
    return f["g"]


def sc_response_spec(c: dict) -> dict:
    """A contact's field response (web contactResponse): critical fields along the wire's axes, along rotated axes
    (axes_deg) or a 3 x 3 matrix (response_T2)."""
    mode = c.get("field_axes") or "wire"
    return {"axes_deg": c.get("axes_deg") if mode == "rotated" else None,
            "response_T2": c.get("response_T2") if mode == "matrix" else None}


def negf_sc_spec(f: dict, calc: str) -> dict:
    """spec.superconductivity from the settings (web scSpec)."""
    out = {"contacts": [{**{k: c[k] for k in ("name", "delta_meV", "phase_deg", "Tc_K", "Bc_T", "mu_meV")},
                         "law": c.get("law") or "gl", **sc_response_spec(c)} for c in f["contacts"]],
           "g": sc_g_spec(f), "orientation": f.get("orientation") or {"tilt_deg": 0, "azimuth_deg": 0}}
    out.update({k: f[k] for k in ("left", "right", "regions", "probe", "B_T", "peierls", "mu_meV", "gate", "temperature_K",
                                  "charging_energy_meV", "bias", "gap", "method")})
    if f["method"] == "tunnel":
        out["tunnel"] = f["tunnel"]
    if calc == "sc_map" or (calc == "sc_abs" and f["abs"].get("map")):
        out["sweep"] = f["sweep"]
    if calc == "sc_abs":
        out["abs"] = f["abs"]
    if calc == "sc_ldos":
        out["ldos"] = f["ldos"]
    if calc == "cb_map":
        out["cb"] = f["cb"]
        if f["cb"].get("mode") == "field":
            out["sweep"] = f["sweep"]
    return out


def deep_merge(base, extra):
    """``base`` with ``extra`` merged in: dicts key by key, everything else (lists, numbers, None) replaced."""
    import copy
    if not isinstance(base, dict) or not isinstance(extra, dict):
        return copy.deepcopy(extra)
    out = copy.deepcopy(base)
    for k, v in extra.items():
        out[k] = deep_merge(out[k], v) if isinstance(out.get(k), dict) and isinstance(v, dict) else copy.deepcopy(v)
    return out


def complete_negf_memory(mem: dict) -> dict:
    """Complete settings: gates and the Hubbard form filled with their defaults, the SC I-V form when it is used."""
    mem = deep_merge(NEGF_DEFAULTS, mem)
    es = mem["electrostatics"]
    es["gates"] = [deep_merge(GATE_DEFAULTS, g) for g in es.get("gates") or []]
    if es.get("hubbard") is not None:
        es["hubbard"] = deep_merge(HUBBARD_DEFAULTS, es["hubbard"])
    if mem["calc"] == "scf_iv":
        mem["form"]["scf_iv"] = deep_merge(SCF_IV_DEFAULTS, mem["form"].get("scf_iv") or {})
    if mem.get("sc") is not None or mem["calc"] in SC_CALCS:
        sc = deep_merge(SC_FORM_DEFAULTS, mem.get("sc") or {})
        sc["contacts"] = [deep_merge(SC_CONTACT_DEFAULTS, c) for c in sc["contacts"]]
        mem["sc"] = sc
    return mem


def negf_memory(ex: dict, change: Optional[dict] = None) -> dict:
    """The settings of an NEGF example (with a "try this" change merged in), complete."""
    mem = deep_merge(ex.get("memory") or {}, (change or {}).get("memory") or {})
    return complete_negf_memory(mem)


def negf_model_path(ex: dict) -> str:
    return os.path.join(ex["_dir"], ex["model"])


def negf_es_spec(es: dict) -> dict:
    """The electrostatics of a job spec from the settings (web esSpec)."""
    rest = {k: v for k, v in es.items() if k not in ("gates", "hubbard", "poisson")}
    if es.get("poisson") is False:
        rest["poisson"] = False
    h = es.get("hubbard")
    if h and h.get("enabled"):
        rest["hubbard"] = {"U": h["U"], "seed": h["seed"], "lead_magnetism": h["lead_magnetism"]}
    gates = []
    for g in es.get("gates") or []:
        out = {k: g[k] for k in ("name", "side", "distance", "thickness", "voltage")}
        if g.get("eps_r") and g["eps_r"] > 0:
            out["eps_r"] = g["eps_r"]
        if g.get("x"):
            out["x"] = g["x"]
        if g.get("y") and g["side"] in ("below", "above"):
            out["y"] = g["y"]
        gates.append(out)
    rest["gates"] = gates
    return rest


def negf_spec(mem: dict) -> dict:
    """The job spec the web workspace submits for these settings (web calcSpec; without the model)."""
    d, calc, f = mem["device"], mem["calc"], mem["form"]
    axis = int(d["transport_axis"])
    cells = {str(a): max(1, int(round(d["cells"].get(str(a), 1)))) for a in range(3) if a != axis}
    spec = {"transport_axis": axis, "length": d["length"], "cells": cells, "lead_cells": d["lead_cells"]}
    if d.get("supercell") and d["supercell"] != [[1, 0, 0], [0, 1, 0], [0, 0, 1]]:
        spec["supercell"] = d["supercell"]
    spec.update(calculation=calc, name=f["name"].strip())
    if calc == "transmission":
        spec.update(energies=f["energies"], spin=f["spin"])
    elif calc == "iv":
        spec["iv"] = f["iv"]
    elif calc == "ldos":
        spec["ldos"] = f["ldos"]
    elif calc == "scf":
        spec["energies"] = f["energies"]
    elif calc == "scf_iv":
        spec["iv"] = f.get("scf_iv") or dict(SCF_IV_DEFAULTS)
    if calc in ("scf", "scf_iv"):
        spec["electrostatics"] = negf_es_spec(mem["electrostatics"])
    if calc in SC_CALCS:
        spec["superconductivity"] = negf_sc_spec(mem["sc"], calc)
    return spec


def file_paths(ex: dict) -> dict:
    """{role: absolute path} of the example's DFT files."""
    return {role: os.path.join(ex["_dir"], name) for role, name in ex["files"].items()}


_OVERRIDES: Dict[tuple, dict] = {}


def overrides(ex: dict) -> Optional[dict]:
    """The example's fixed starting values and bounds, on the parameter names of SKFitter 1.1: an example written
    with the old engine's names (integrals shared by all element pairs, ``v_dds_0``) is converted on its model when
    it is loaded (and the result kept for the example's files as they are)."""
    ov = ex.get("overrides")
    if not ov:
        return ov
    from .products import skfitter as K
    if not K.has_legacy(ov):
        return ov
    key = (ex["id"], os.path.getmtime(os.path.join(ex["_dir"], "example.json")))
    if key not in _OVERRIDES:
        _OVERRIDES[key] = K.convert_legacy_overrides(ex["code"], file_paths(ex), ex["cfg"], ov)
    return _OVERRIDES[key]


def memory(ex: dict, file_ids: dict) -> dict:
    """project.settings.skfitter of a new project from this example (the web workspace's SkMemory)."""
    mem = {"code": ex["code"], "files": dict(file_ids), "seed": ex["seed"], "cfg": ex["cfg"], "example": ex["id"]}
    for key, target in (("opts", "opts"), ("start_set", "start_set"), ("overrides", "overrides"),
                        ("export_kmesh", "export_kmesh")):
        if ex.get(key) is not None:
            mem[target] = overrides(ex) if key == "overrides" else ex[key]
    if ex.get("properties_continue"):
        mem["props_continue"] = ex["properties_continue"]["what"]
    return mem


def properties_counterpart(materials_id: str) -> Optional[str]:
    """The Properties illustrative project that continues a Materials one, if any."""
    return next((e["id"] for e in all_examples() if e.get("product") == "properties"
                 and e.get("counterpart") == materials_id), None)


def deep_update(base: dict, change: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (change or {}).items():
        out[k] = deep_update(out.get(k) or {}, v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def properties_model(ex: dict, change: Optional[dict] = None):
    """(model, file name) of a Properties example with a "try this" change: the shipped fit or the textbook model
    (with changed parameters), then the example's modifiers and the try's."""
    from prayoga_tb import apply, load_model
    from prayoga_tb import textbook as T
    change = change or {}
    m = ex["model"]
    if isinstance(m, dict):
        model = T.build(m["textbook"], {**(m.get("params") or {}), **(change.get("params") or {})})
    else:
        if change.get("params"):
            raise ValueError(f"{ex['id']}: only a textbook model has parameters to change")
        with unpacked(os.path.join(ex["_dir"], m)) as (path, _):
            model = load_model(path)
    base = change["set_modifiers"] if "set_modifiers" in change else (ex.get("modifiers") or [])
    mods = list(base) + list(change.get("modifiers") or [])
    if mods:
        model = apply(model, mods)
    return model, f"{ex['seed']}_model.json"


def properties_memory(ex: dict, change: Optional[dict] = None) -> dict:
    """project.settings.properties of a Properties example (with a "try this" change): the calculations of the guide
    (inputs merged), the first one - or the try's - shown, the example's steps as the preset."""
    change = change or {}
    calcs = [{"calculator": c["calculator"], "inputs": deep_update(c.get("inputs") or {},
                                                                    (change.get("inputs") or {}).get(c["calculator"]) or {}),
              "note": c.get("note", "")} for c in ex["calculations"]]
    for cid, inp in (change.get("inputs") or {}).items():
        if not any(c["calculator"] == cid for c in calcs):
            calcs.append({"calculator": cid, "inputs": dict(inp), "note": ""})
    shown = change.get("calculator") or calcs[0]["calculator"]
    return {"family": shown.split(".")[0], "calculator": shown, "engines": dict(change.get("engines") or {}),
            "inputs": {c["calculator"]: c["inputs"] for c in calcs},
            "preset": {"kind": "example", "example": ex["id"], "name": ex["name"], "what": ex["expect"],
                       "calculations": calcs},
            "source": {"kind": "example", "name": ex["name"], "example": ex["id"]}}


def continued_example(db, user, project) -> Optional[dict]:
    """The illustrative project a Properties project continues (settings.continued_from, set by the server only, when
    the project was made from a fit of the user's copy of that example), or None."""
    st = project.settings if project is not None and isinstance(project.settings, dict) else {}
    ex_id = st.get("continued_from")
    ex = get_example(ex_id) if isinstance(ex_id, str) and ex_id else None
    if ex is None or project.product != "properties" or not can_access(db, user, ex_id):
        return None
    return ex


# -- who may open an example, and the Advanced resources of its projects ---------------------------------------------
BOOSTED_PLATFORM = ("platform.job_time_limit_s", "platform.queue")
NOT_BOOSTED = ("skfitter.enabled", "negf.enabled",  # an admin who switched a product off for a user keeps it off
               "dft.qe_hours_month", "dft.density_retention_days")   # the account's, not a job's (class DFT boost)
NOT_BOOSTED_PREFIXES: tuple = ()                # (DFT runs are the "dft" product's: only skfitter.* is boosted)


def access(db, example_id: str) -> dict:
    """{all_users, user_ids, advanced} of an example (defaults: everybody, no Advanced resources)."""
    from .models import ExampleAccess
    row = db.get(ExampleAccess, example_id)
    if row is None:
        return {"all_users": True, "user_ids": [], "advanced": False}
    return {"all_users": bool(row.all_users), "user_ids": [int(u) for u in (row.user_ids or [])],
            "advanced": bool(row.advanced)}


def can_access(db, user, example_id: str, acc: Optional[dict] = None) -> bool:
    if getattr(user, "is_admin", False):
        return True
    from .classes import hides_example
    if db is not None and hides_example(db, user, example_id):   # a student in an open class (classes A4)
        return False
    acc = acc or access(db, example_id)
    if user.id in acc["user_ids"]:
        return True
    plans = (get_example(example_id) or {}).get("plans")
    if plans and getattr(getattr(user, "plan", None), "key", None) not in plans:
        return False                                 # an example for some plans only (example.json "plans")
    return acc["all_users"]


def visible(db, user) -> list:
    """The examples this user may see and open, in their order."""
    return [e for e in all_examples() if can_access(db, user, e["id"])]


def project_example(project) -> Optional[str]:
    """The example a project was opened from (settings.example, set by the server only), or None."""
    st = project.settings if project is not None and isinstance(project.settings, dict) else {}
    ex = st.get("example")
    return ex if isinstance(ex, str) and ex else None


def wannier_try_of(project) -> Optional[str]:
    """The Wannier illustrative project a "try this" project was made from (its copy of the DFT run is that
    example's), or None."""
    st = project.settings if project is not None and isinstance(project.settings, dict) else {}
    w = st.get("wannier") if isinstance(st.get("wannier"), dict) else {}
    ex = (w.get("from_example") or {}).get("id") if isinstance(w.get("from_example"), dict) else None
    return ex if isinstance(ex, str) and ex and project.product == "wannier" else None


def _more_generous(key: str, own, adv):
    spec = REGISTRY.get(key)
    if spec is None or adv is None:
        return own
    if spec.kind == "bool":
        return bool(own) or bool(adv)
    if spec.kind in ("int", "float"):
        return max(own, adv) if own is not None else adv
    if spec.kind == "choice" and spec.choices:          # choices are listed from the least to the most generous
        rank = {c: i for i, c in enumerate(spec.choices)}
        return adv if rank.get(adv, -1) > rank.get(own, -1) else own
    return own


def advanced_limits(db) -> dict:
    """The Advanced plan's values as configured (falls back to the built-in values)."""
    from .models import Plan
    plan = db.query(Plan).filter(Plan.key == "advanced").first()
    return effective_limits(plan.limits if plan is not None else builtin_plan_values("advanced"))


# the limit prefixes boosted for a product's examples (SKFitter's Wannier export uses the Properties limits; a
# Properties project continuing a Materials example gets the Properties ones)
BOOSTED_PRODUCTS = {"skfitter": ("skfitter.", "properties.geometric.", "properties.max_"), "negf": ("negf.",),
                    "properties": ("properties.",),
                    # route A (a "try this" run: nscf, pw2wannier90, wannier90 on the example's DFT run) also needs
                    # dft.qe_run; the account's QE hours (dft.qe_hours_month) stay the user's own
                    "wannier": ("wannier.", "dft.qe_run")}


# products boosted only in a class with Advanced resources (A6): DFT examples are not boosted, assignments may be
CLASS_ONLY_PREFIXES = {"dft": ("dft.",)}


def boosted(own: dict, adv: dict, product: str = "skfitter") -> dict:
    """The user's limits with the per-job resources of the Advanced plan, wherever those are more generous (the
    product's own limits and the platform's time per job and queue)."""
    out = dict(own)
    prefix = BOOSTED_PRODUCTS.get(product) or CLASS_ONLY_PREFIXES.get(product, ("skfitter.",))
    for key in own:
        if key in NOT_BOOSTED or key.startswith(NOT_BOOSTED_PREFIXES) or not (key.startswith(prefix)
                                                                                or key in BOOSTED_PLATFORM):
            continue
        out[key] = _more_generous(key, own[key], adv.get(key))
    return out


def advanced_project(db, user, project) -> bool:
    """True if this project is the user's copy of an example that an admin set to run with Advanced resources (or a
    Properties project continuing such an example from the user's fit)."""
    if getattr(project, "assignment_id", None) and project.frozen_at is None:
        return assignment_advanced(db, project)
    cont = continued_example(db, user, project)
    if cont is not None:
        return bool(access(db, cont["id"])["advanced"])
    ex_id = project_example(project) or wannier_try_of(project)   # a Wannier "try this" project counts as its example's
    ex = get_example(ex_id) if ex_id is not None else None
    if ex is None or project.product not in BOOSTED_PRODUCTS or ex.get("product", "skfitter") != project.product:
        return False
    acc = access(db, ex_id)
    return acc["advanced"] and can_access(db, user, ex_id, acc)


def assignment_advanced(db, project) -> bool:
    """A student's copy of an assignment in a class an admin set to "Advanced resources" (classes A6): its jobs run
    with the Advanced plan's per-job resources, as an example's copies do."""
    from .models import Assignment, SchoolClass
    a = db.get(Assignment, project.assignment_id)
    k = db.get(SchoolClass, a.class_id) if a is not None else None
    return bool(k is not None and k.advanced
                and (project.product in BOOSTED_PRODUCTS or project.product in CLASS_ONLY_PREFIXES))


def project_limits(db, user, project=None, own: Optional[dict] = None) -> dict:
    """The limits for work in ``project`` (owned by ``user``): the user's own, boosted to the Advanced plan's
    per-job resources for an example with "Advanced plan" on."""
    own = own if own is not None else user_limits(user)
    if project is not None and advanced_project(db, user, project):
        return boosted(own, advanced_limits(db), project.product)
    return own
