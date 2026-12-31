# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The SKFitter recipe: one Slater-Koster fit - the DFT data it reads, the model and fit set-up, where the fit starts
and the checks its result must pass - in a small YAML or JSON file (``prayoga-skfitter-recipe``), the fourth recipe
after the Quantum ESPRESSO, Wannier and Properties ones. The set-up uses skfitter.toml's key names, so a SKFitter
configuration becomes a recipe almost line by line (``from_toml``).

    format: prayoga-skfitter-recipe
    version: 1
    name: "Graphene-Spin-Orbit: s + p with spin-orbit coupling"
    description: free text                       # optional
    seed: graphene_soc                           # optional: the file names of the fit (<seed>_fit.json, ...)
    source:                                      # the DFT data: exactly one of project and files
      code: espresso                             # espresso | vasp
      files: {xml: qe_bands.xml, bands_in: qe_bands.in, scf: qe_scf.out, projwfc: qe_projwfc_up}
                                                 #   (vasp: vasprun, kpoints), relative to the recipe; skfitter.toml's [dft]
      # project: true                            # the web app: this project's DFT run (no file names)
      sha256: {xml: 3f5c...}                     # optional, per file: a different file is a warning
      extra: {xml: off_path.xml, weight: 1, holdout: 0.2, seed: 0}   # optional: band data off the k-path ([dft.extra])
      spin: qe_spin                              # optional: the DFT spin texture ([dft] spin; true with project)
    model:                                       # skfitter.toml's [model] keys; the rest of them take their defaults
      orbitals: {C: [s, p]}
      bands_below: 4
      bands_above: 1
      neighbours: 3
      soc: true
      overlap: true
    fit:                                         # skfitter.toml's [fit] keys (method, starts, seed, refine_max_nfev, ...)
      method: ls
      starts: 8
    start:                                       # optional: where the fit starts
      set: harrison                              # a parameter set (harrison, nist, dftb-*, or default)
      parameters: {parameters: {...}, settings: {...}}   # a previous fit (<seed>_fit.json) embedded ...
      # from: reference/mnte_fit.json            # ... or a file, relative to the recipe
      sha256: 9e90...                            # of those parameters (prayoga_tb.io.model_sha256 of the file)
      initial: {lambda_C_p: 0.0077}              # skfitter.toml's [fit.initial] / [fit.bounds] / [fit.fix]
      bounds: {lambda_C_p: [0.00769, 0.00771]}
      fix: {}
    checks:                                      # the Properties recipe's checks (prayoga_core.checks) on the fit
      - {quantity: errors_meV.rmse, value: 128.78, abs: 19.3, kind: regression, source: "PRAYOGA 1.0, SKFitter 1.1.4"}
      - {quantity: errors_meV.rmse, max: 150, kind: validation, source: "SKFitter paper, Table 1"}   # one-sided
    model_sha256: 7c19...                        # optional: the fitted model this recipe made (prayoga_tb.io.model_sha256
                                                 # of <seed>_model.json) - what a Properties recipe's source.model_sha256
                                                 # names; a run that makes another model gets a note, not an error

``check_recipe`` gives the issues (errors first; the QE recipes' ``Issue``), ``normalize`` the full recipe (defaults
written out; raises ``RecipeError``), ``engine_setup`` the set-up in SKFitter's workflow names (what the web form and
the server's jobs use), ``from_toml`` a recipe from a skfitter.toml, ``from_setup`` the recipe of a web set-up (export,
the illustrative projects). ``prayoga_sk.run.run_recipe`` runs one.

Command line::

    python -m prayoga_sk.recipe check skfitter_recipe.yaml
    python -m prayoga_sk.recipe run skfitter_recipe.yaml [--out out/]
    python -m prayoga_sk.recipe export out/                  # the recipe of a finished run, its fit embedded
    python -m prayoga_sk.recipe from-toml skfitter.toml [--json]
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import sys
from collections import OrderedDict
from typing import Mapping, Optional

from prayoga_branding.formats import same_format
from prayoga_core.checks import check_list, number

try:                                       # the QE recipes' Issue, so every kind of recipe reports alike
    from prayoga_dft.qe import Issue, RecipeError, errors
except ImportError:                        # pragma: no cover
    from prayoga_properties.recipe import Issue, RecipeError, errors   # type: ignore

FORMAT, VERSION = "prayoga-skfitter-recipe", 1
FIELDS = ("format", "version", "name", "description", "seed", "source", "model", "fit", "start", "checks", "model_sha256")
SOURCE_FIELDS = ("project", "code", "files", "sha256", "extra", "spin")
FILE_KEYS = {"espresso": {"xml": "qe_xml", "bands_in": "qe_bands_in", "scf": "qe_scf", "projwfc": "qe_projwfc"},
             "vasp": {"vasprun": "vasprun", "kpoints": "kpoints"}}           # recipe key -> SKFitter's project role
REQUIRED_FILES = {"espresso": ("xml",), "vasp": ("vasprun", "kpoints")}
EXTRA_FILES = ("xml", "bands_in", "projwfc", "spin")
EXTRA_FIELDS = EXTRA_FILES + ("weight", "holdout", "seed")
START_FIELDS = ("set", "parameters", "from", "sha256", "initial", "bounds", "fix")
CHECK_KINDS = ("regression", "validation")

# skfitter.toml's [model] / [fit] keys -> SKFitter's workflow names: PRAYOGA's copy of skfitter.cli.MODEL_KEYS /
# FIT_KEYS / MODEL_DEFAULTS (SKFitter 1.1.5; not in SKFitter's stable API, so tests/test_sk_recipe.py compares them
# with the installed SKFitter)
MODEL_KEYS = {
    "orbitals": "orbital_config", "magnetic_orbitals": "magnetic_orbitals",
    "bands_below": "n_bands_below", "bands_above": "n_bands_above",
    "neighbours": "n_neighbors", "neighbors": "n_neighbors", "hopping": "hopping_mode",
    "soc": "include_soc", "overlap": "non_orthogonal", "electrons": "tb_nelect",
    "fit_eta": "fit_eta", "eta": "fixed_eta", "symprec": "symprec", "model_states_only": "model_states_only",
    "scissor": "scissor", "onsite_mixing": "onsite_mixing", "soc_orbitals": "soc_orbitals",
    "extra_sites": "extra_sites", "site_classes": "site_classes", "exchange": "exchange",
    "moment_tol": "moment_tol", "site_moments": "site_moments", "stoner_orbitals": "stoner_orbitals",
}
MODEL_DEFAULTS = {"magnetic_orbitals": {}, "bands_below": 4, "bands_above": 4, "neighbours": 3, "hopping": "decay",
                  "soc": False, "overlap": False, "electrons": None, "fit_eta": True, "eta": 2.5, "symprec": 1e-3,
                  "model_states_only": False}
MODEL_ORDER = ("orbitals",) + tuple(MODEL_DEFAULTS) + ("scissor", "onsite_mixing", "soc_orbitals", "extra_sites",
                                                       "site_classes", "exchange", "moment_tol", "site_moments",
                                                       "stoner_orbitals")
FIT_KEYS = {"method": "method", "starts": "n_starts", "seed": "seed", "workers": "workers",
            "tolerance": "tolerance", "overlap_floor": "overlap_floor",
            "maxiter": "maxiter", "popsize": "popsize",
            "k_stride": "k_stride", "refine": "refine", "refine_max_nfev": "refine_max_nfev",
            "fermi_weight": "fermi_weight", "fermi_window": "fermi_window",
            "symmetry_weight": "symmetry_weight", "symmetry_width": "symmetry_width",
            "gap_weight": "gap_weight", "gap_scale": "gap_scale", "gap_min": "gap_min", "gap_max": "gap_max",
            "gap_window": "gap_window", "spin_weight": "spin_weight", "spin_window": "spin_window",
            "spin_scale": "spin_scale"}
FIT_DEFAULTS = {"method": "ls", "starts": 8, "refine_max_nfev": 300, "seed": 0}    # skfitter.toml's (cli.load_config)
# what the checks can read: the fit's numbers (prayoga_sk.run.report_data)
QUANTITIES = ("errors_meV.rmse", "errors_meV.symmetry_points", "errors_meV.near_fermi", "errors_meV.near_fermi_1eV",
              "edges_eV.dft.vbm", "edges_eV.dft.cbm", "edges_eV.dft.gap", "edges_eV.tb.vbm", "edges_eV.tb.cbm",
              "edges_eV.tb.gap", "gaps_near_fermi_rms_meV", "n_params", "at_bounds")
_SHA = re.compile(r"[0-9a-f]{64}")
_SEED = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


class _Out(list):
    def err(self, code, where, message):
        self.append(Issue("error", code, where, message))

    def warn(self, code, where, message):
        self.append(Issue("warning", code, where, message))

    def note(self, code, where, message):
        self.append(Issue("note", code, where, message))


# == reading and writing ==============================================================================================
def load_recipe(source, fmt: Optional[str] = None) -> dict:
    """A recipe from a dict (copied), a path (.yaml / .yml / .json / .toml: a skfitter.toml is converted) or a YAML /
    JSON text."""
    if isinstance(source, Mapping):
        return copy.deepcopy(dict(source))
    text = str(source)
    if "\n" not in text and text.endswith((".yaml", ".yml", ".json", ".toml")) and os.path.isfile(text):
        if text.endswith(".toml"):
            return from_toml(text)[0]
        fmt = fmt or ("json" if text.endswith(".json") else "yaml")
        with open(text, encoding="utf-8") as fh:
            text = fh.read()
    if fmt == "json" or (fmt is None and text.lstrip().startswith("{")):
        data = json.loads(text)
    else:
        import yaml
        data = yaml.safe_load(text)
    if not isinstance(data, Mapping):
        raise ValueError("an SKFitter recipe is a mapping (key: value)")
    return dict(data)


def _plain(obj):
    if isinstance(obj, Mapping):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_plain(v) for v in obj]
    if hasattr(obj, "item") and not isinstance(obj, (str, bytes)):         # numpy scalars
        return obj.item()
    return obj


def dump_recipe(recipe: Mapping, fmt: str = "yaml") -> str:
    """The recipe as YAML (keys in the recipe's order, short lists on one line) or JSON."""
    data = _plain(recipe)
    if fmt == "json":
        return json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    from prayoga_dft.qe import dump_recipe as _qe_dump                  # the same YAML style as the other recipes
    return _qe_dump(data, "yaml")


def recipe_sha256(recipe: Mapping) -> str:
    """SHA-256 of the recipe's canonical JSON without its checks and model_sha256 (the recipe id of its fits, written
    into the fitted model's source): what the fit does, so new checks or recording the model it made do not change the
    model's own SHA-256."""
    core = {k: v for k, v in dict(recipe).items() if k not in ("checks", "model_sha256")}
    return hashlib.sha256(json.dumps(_plain(core), sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode()).hexdigest()


def parameters_sha256(params: Mapping) -> str:
    """SHA-256 of a parameter file's content (start.sha256): prayoga_tb.io.model_sha256's canonical JSON, so an
    embedded copy and the file give the same hash."""
    return hashlib.sha256(json.dumps(_plain(params), sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


def read_parameter_file(path: str) -> dict:
    """A SKFitter parameter file (<seed>_fit.json, gzipped or not) as its JSON object."""
    import gzip
    with open(path, "rb") as fh:
        data = fh.read()
    if data.startswith(b"\x1f\x8b"):
        data = gzip.decompress(data)
    obj = json.loads(data.decode("utf-8"))
    if not isinstance(obj, Mapping) or not isinstance(obj.get("parameters"), Mapping):
        raise ValueError(f"{os.path.basename(path)} is not an SKFitter parameter file (no 'parameters')")
    return dict(obj)


# == checking =========================================================================================================
def check_recipe(recipe, base_dir: Optional[str] = None, elements=None, n_sites: Optional[int] = None,
                 project_files: Optional[Mapping] = None) -> list:
    """The recipe's issues, errors first. ``base_dir``: where its files are (the command line; checks they exist and
    their hashes); ``elements`` (and ``n_sites``) of the DFT data: the model checked as the web form's jobs check it
    (prayoga_sk.setup.normalize_cfg); ``project_files``: the web app's DFT files of the project {role: True}, for
    ``source: {project: true}``."""
    out = _check(recipe, base_dir, elements, n_sites, project_files)[0]
    order = {"error": 0, "warning": 1, "note": 2}
    return sorted(out, key=lambda i: order.get(i.level, 3))


def normalize(recipe, base_dir: Optional[str] = None) -> dict:
    """The full recipe (defaults written out, keys in order); raises RecipeError when it has errors."""
    issues, norm = _check(recipe, base_dir, None, None, None)
    if errors(issues):
        raise RecipeError(issues)
    return norm


def _check(recipe, base_dir, elements, n_sites, project_files):
    out = _Out()
    try:
        r = load_recipe(recipe)
    except (ValueError, TypeError, OSError) as exc:
        out.err("recipe.read", "", f"cannot read the recipe: {exc}")
        return out, None
    norm: dict = OrderedDict()
    for k in sorted(set(r) - set(FIELDS)):
        out.err("recipe.unknown_field", k, f"unknown field {k!r} (fields: {', '.join(FIELDS)})")
    if not same_format(r.get("format"), FORMAT):
        out.err("recipe.format", "format", f"format must be {FORMAT}")
    norm["format"] = FORMAT
    try:
        if int(r.get("version", VERSION)) != VERSION:
            raise ValueError
    except (TypeError, ValueError):
        out.err("recipe.version", "version", f"version {r.get('version')!r} is not supported (this reader knows "
                                             f"{VERSION})")
    norm["version"] = VERSION
    name = r.get("name")
    if name is not None and not isinstance(name, str):
        out.err("recipe.name", "name", "name: a text")
    norm["name"] = str(name or "SKFitter fit")
    if r.get("description") is not None:
        if not isinstance(r["description"], str):
            out.err("recipe.description", "description", "description: a text")
        norm["description"] = str(r["description"])
    seed = r.get("seed")
    if seed is None:
        seed = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm["name"]).strip("_.-")[:40] or "skfitter"
    elif not isinstance(seed, str) or not _SEED.match(seed):
        out.err("recipe.seed", "seed", "seed: letters, digits, _ . - (the file names of the fit)")
    norm["seed"] = str(seed)
    norm["source"] = _check_source(r.get("source"), base_dir, project_files, out)
    norm["model"] = _check_model(r.get("model"), out)
    norm["fit"] = _check_fit(r.get("fit"), out)
    norm["start"] = _check_start(r.get("start"), base_dir, out)
    norm["checks"] = _check_checks(r.get("checks"), out)
    if r.get("model_sha256") is not None:
        if not isinstance(r["model_sha256"], str) or not _SHA.fullmatch(r["model_sha256"]):
            out.err("recipe.model_sha256", "model_sha256", "model_sha256: 64 hex digits")
        else:
            norm["model_sha256"] = r["model_sha256"]
    if not errors(out):
        try:
            engine_setup(norm, elements, n_sites)
        except ValueError as exc:
            out.err("recipe.setup", "model" if elements is not None else "fit", str(exc))
    return out, norm


def _check_source(src, base_dir, project_files, out) -> dict:
    s: dict = OrderedDict()
    if not isinstance(src, Mapping):
        out.err("source.type", "source", "source: {code, files} (the DFT files) or {project: true} (the web app)")
        return s
    for k in sorted(set(src) - set(SOURCE_FIELDS)):
        out.err("source.unknown_key", f"source.{k}", f"unknown key {k!r} (keys: {', '.join(SOURCE_FIELDS)})")
    project = src.get("project")
    if project not in (None, False, True):
        out.err("source.project", "source.project", "project: true (this project's DFT run, in the web app)")
    files = src.get("files")
    if project and files:
        out.err("source.kind", "source", "exactly one of project and files")
    if not project and not files:
        out.err("source.kind", "source", "the DFT data: files {xml, bands_in, scf, projwfc} (or {vasprun, kpoints}), "
                                         "or project: true in the web app")
    code = src.get("code", "espresso")
    if code not in FILE_KEYS:
        out.err("source.code", "source.code", "code: espresso or vasp")
        code = "espresso"
    if project:
        s["project"] = True
        if "code" in src:
            s["code"] = code
    else:
        s["code"] = code
        f: dict = OrderedDict()
        if not isinstance(files, Mapping):
            out.err("source.files", "source.files", "files: a mapping key -> file name")
        else:
            for k in files:
                if k not in FILE_KEYS[code]:
                    out.err("source.files", f"source.files.{k}", f"unknown key {k!r} for {code} (keys: "
                                                                f"{', '.join(FILE_KEYS[code])})")
                elif not isinstance(files[k], str) or not files[k]:
                    out.err("source.files", f"source.files.{k}", f"{k}: a file name, relative to the recipe")
                else:
                    f[k] = files[k]
            for k in REQUIRED_FILES[code]:
                if k not in f:
                    out.err("source.files", f"source.files.{k}", f"{k} is required for {code}")
        s["files"] = f
    sha = src.get("sha256")
    if sha is not None:
        if not isinstance(sha, Mapping) or not all(isinstance(v, str) and _SHA.fullmatch(v) for v in sha.values()):
            out.err("source.sha256", "source.sha256", "sha256: {file key: 64 hex digits}")
        else:
            bad = [k for k in sha if k not in (s.get("files") or {}) and not project]
            for k in bad:
                out.err("source.sha256", f"source.sha256.{k}", f"{k} is not one of the files")
            s["sha256"] = dict(sha)
    extra = src.get("extra")
    if extra is not None:
        e: dict = OrderedDict()
        if not isinstance(extra, Mapping):
            out.err("source.extra", "source.extra", "extra: {xml, bands_in, projwfc, spin, weight, holdout, seed}")
        else:
            for k in sorted(set(extra) - set(EXTRA_FIELDS)):
                out.err("source.extra", f"source.extra.{k}", f"unknown key {k!r} (keys: {', '.join(EXTRA_FIELDS)})")
            if code != "espresso":
                out.err("source.extra", "source.extra", "band data off the k-path needs Quantum ESPRESSO data")
            for k in EXTRA_FILES:
                if extra.get(k) is not None:
                    if project:
                        out.err("source.extra", f"source.extra.{k}", "with project: true the off-path files are the "
                                                                    "project's (give only weight, holdout, seed)")
                    elif not isinstance(extra[k], str) or not extra[k]:
                        out.err("source.extra", f"source.extra.{k}", f"{k}: a file name")
                    else:
                        e[k] = extra[k]
            if not project and "xml" not in e:
                out.err("source.extra", "source.extra.xml", "xml is required (the pw.x XML of the off-path run)")
            try:
                e["weight"] = float(extra.get("weight", 1.0))
                e["holdout"] = float(extra.get("holdout", 0.0))
                e["seed"] = int(extra.get("seed", 0))
            except (TypeError, ValueError):
                out.err("source.extra", "source.extra", "weight, holdout and seed must be numbers")
        s["extra"] = e
    spin = src.get("spin")
    if spin not in (None, False):
        if project:
            if spin is not True:
                out.err("source.spin", "source.spin", "with project: true, spin: true (the project's spin files)")
        elif not isinstance(spin, str) or not spin:
            out.err("source.spin", "source.spin", "spin: the bands.x spin file (QE) or true (VASP: vasprun.xml)"
                    if code == "espresso" else "spin: true (the spin projections of vasprun.xml)")
        s["spin"] = spin
    if base_dir is not None and not project:
        for k, rel in list((s.get("files") or {}).items()) + [(f"extra.{k}", v) for k, v in (s.get("extra") or {}).items()
                                                              if k in EXTRA_FILES] + \
                ([("spin", s["spin"])] if isinstance(s.get("spin"), str) else []):
            p = os.path.join(base_dir, rel)
            if not os.path.isfile(p):
                out.err("source.file_missing", f"source.{'files.' if '.' not in k and k != 'spin' else ''}{k}",
                        f"file not found: {rel}")
            elif k in (s.get("sha256") or {}):
                got = file_sha256(p)
                if got != s["sha256"][k]:
                    out.warn("source.sha256", f"source.sha256.{k}", f"{rel} is not the file the recipe was made with "
                                                                   f"(SHA-256 {got[:12]}..., recipe {s['sha256'][k][:12]}...)")
    if project and project_files is not None:
        roles = FILE_KEYS[code]
        if not any(project_files.values()):
            out.err("source.project", "source.project", "this project has no DFT files yet (step 1)")
        for k, sha in (s.get("sha256") or {}).items():
            got = project_files.get(f"sha256:{roles.get(k, k)}")
            if got and got != sha:
                out.warn("source.sha256", f"source.sha256.{k}", "the project's file is not the one the recipe was "
                                                               "made with")
    return s


def file_sha256(path: str) -> str:
    """SHA-256 of a DFT file's content: a gzipped file by its unpacked bytes (packing does not change it), and line ends
    read as LF (a CRLF copy - a Windows checkout or a file saved on Windows - is the same file; the hash of a file with
    LF line ends is its plain SHA-256)."""
    import gzip
    with open(path, "rb") as fh:
        data = fh.read()
    if data.startswith(b"\x1f\x8b"):
        try:
            data = gzip.decompress(data)
        except (OSError, EOFError):
            pass
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def _check_model(model, out) -> dict:
    m: dict = OrderedDict()
    if not isinstance(model, Mapping):
        out.err("model.type", "model", "model: skfitter.toml's [model] keys, at least orbitals = {El: [s, p, ...]}")
        return m
    for k in sorted(set(model) - set(MODEL_KEYS)):
        out.err("model.unknown_key", f"model.{k}", f"unknown key {k!r} (keys: {', '.join(sorted(MODEL_KEYS))})")
    if "neighbours" in model and "neighbors" in model:
        out.err("model.neighbours", "model", "give neighbours once (neighbors is the same key)")
    if not isinstance(model.get("orbitals"), Mapping) or not model.get("orbitals"):
        out.err("model.orbitals", "model.orbitals", "orbitals is required, e.g. {Mo: [d], S: [p]}")
    given = {("neighbours" if k == "neighbors" else k): v for k, v in model.items() if k in MODEL_KEYS}
    for k in MODEL_ORDER:
        if k in given:
            m[k] = given[k]
        elif k in MODEL_DEFAULTS:
            m[k] = copy.deepcopy(MODEL_DEFAULTS[k])
    for k, t in (("bands_below", int), ("bands_above", int), ("neighbours", int)):
        if not isinstance(m.get(k), int) or isinstance(m.get(k), bool):
            out.err("model.value", f"model.{k}", f"{k}: a whole number")
    for k in ("soc", "overlap", "fit_eta", "model_states_only"):
        if not isinstance(m.get(k), bool):
            out.err("model.value", f"model.{k}", f"{k}: true or false")
    if m.get("hopping") not in ("decay", "shell"):
        out.err("model.value", "model.hopping", "hopping: decay or shell")
    for k in ("eta", "symprec", "scissor", "moment_tol"):
        if k in m and m[k] is not None and not number(m[k]):
            out.err("model.value", f"model.{k}", f"{k}: a number")
    if m.get("electrons") is not None and not number(m["electrons"]):
        out.err("model.value", "model.electrons", "electrons: a number (or leave it out: from the DFT run)")
    return m


def _check_fit(fit, out) -> dict:
    f: dict = OrderedDict()
    if fit is None:
        fit = {}
    if not isinstance(fit, Mapping):
        out.err("fit.type", "fit", "fit: skfitter.toml's [fit] keys (method, starts, seed, refine_max_nfev, ...)")
        return f
    for k in sorted(set(fit) - set(FIT_KEYS)):
        hint = " (starting values go in start: set, from, initial, bounds, fix)" if k in (
            "start_set", "start_from", "initial", "bounds", "fix") else ""
        out.err("fit.unknown_key", f"fit.{k}", f"unknown key {k!r}{hint} (keys: {', '.join(FIT_KEYS)})")
    for k, v in FIT_DEFAULTS.items():
        f[k] = fit.get(k, v)
    for k in FIT_KEYS:
        if k in fit and k not in f:
            f[k] = fit[k]
    if f.get("method") not in ("ls", "de"):
        out.err("fit.method", "fit.method", "method: ls (least squares) or de (differential evolution)")
    if "workers" in f:
        out.note("fit.workers", "fit.workers", "workers: used on the command line only (the server decides)")
    return f


def _check_start(start, base_dir, out) -> dict:
    s: dict = OrderedDict()
    if start is None:
        start = {}
    if not isinstance(start, Mapping):
        out.err("start.type", "start", "start: {set, parameters | from, sha256, initial, bounds, fix}")
        return s
    for k in sorted(set(start) - set(START_FIELDS)):
        out.err("start.unknown_key", f"start.{k}", f"unknown key {k!r} (keys: {', '.join(START_FIELDS)})")
    st = start.get("set", "harrison")
    if not isinstance(st, str) or not st:
        out.err("start.set", "start.set", "set: a parameter set's id (harrison, nist, dftb-...) or default")
    s["set"] = str(st or "harrison")
    if start.get("parameters") is not None and start.get("from") is not None:
        out.err("start.parameters", "start", "exactly one of parameters (embedded) and from (a file)")
    params = None
    if start.get("parameters") is not None:
        p = start["parameters"]
        if not isinstance(p, Mapping) or not isinstance(p.get("parameters"), Mapping) or not all(
                number(v) for v in p["parameters"].values()):
            out.err("start.parameters", "start.parameters", "parameters: a SKFitter parameter file "
                                                            "({parameters: {name: value}, settings: ...})")
        else:
            params = dict(p)
            s["parameters"] = params
    if start.get("from") is not None:
        if not isinstance(start["from"], str) or not start["from"]:
            out.err("start.from", "start.from", "from: a parameter file (<seed>_fit.json), relative to the recipe")
        else:
            s["from"] = start["from"]
            if base_dir is not None:
                path = os.path.join(base_dir, start["from"])
                try:
                    params = read_parameter_file(path)
                except (OSError, ValueError) as exc:
                    out.err("start.from", "start.from", f"cannot read {start['from']}: {exc}")
    if start.get("sha256") is not None:
        if not isinstance(start["sha256"], str) or not _SHA.fullmatch(start["sha256"]):
            out.err("start.sha256", "start.sha256", "sha256: 64 hex digits")
        else:
            s["sha256"] = start["sha256"]
            if params is not None and parameters_sha256(params) != start["sha256"]:
                out.warn("start.sha256", "start.sha256", "the starting parameters are not the ones the recipe was "
                                                         "made with")
    for part, kind in (("initial", "number"), ("bounds", "pair"), ("fix", "number")):
        v = start.get(part)
        if v is None:
            continue
        ok = isinstance(v, Mapping) and all(isinstance(k, str) for k in v) and all(
            number(x) if kind == "number" else (isinstance(x, (list, tuple)) and len(x) == 2 and all(number(y) for y in x)
                                                and float(x[0]) < float(x[1])) for x in v.values())
        if not ok:
            out.err(f"start.{part}", f"start.{part}", f"{part}: {{parameter: " + ("number}" if kind == "number" else
                                                                                  "[lower, upper]} (lower < upper)"))
        elif v:
            s[part] = {k: (float(x) if kind == "number" else [float(x[0]), float(x[1])]) for k, x in v.items()}
    return s


def _check_checks(checks, out) -> list:
    if checks in (None, []):
        return []
    items = check_list(checks, "checks", out.err, out.warn, allow_max=True, kinds=CHECK_KINDS)
    for n, ch in enumerate(items):
        if ch.get("quantity") and ch["quantity"] not in QUANTITIES:
            out.err("check.quantity", f"checks[{n}].quantity", f"{ch['quantity']!r} is not a fit quantity "
                                                               f"({', '.join(QUANTITIES)})")
    return items


# == the set-up in SKFitter's workflow names ==========================================================================
def engine_setup(norm: Mapping, elements=None, n_sites: Optional[int] = None) -> tuple:
    """(cfg, opts): the recipe's set-up as the web form and the server's jobs give it to SKFitter (workflow names:
    orbital_config, n_bands_below, ...; extra_kpoints / spin_texture from source), checked with
    prayoga_sk.setup.fit_options and - with the DFT data's ``elements`` - normalize_cfg. Raises ValueError."""
    from . import setup as S
    cfg = {MODEL_KEYS[k]: copy.deepcopy(v) for k, v in norm["model"].items()}
    src = norm.get("source") or {}
    if src.get("extra") is not None:
        e = src["extra"]
        cfg["extra_kpoints"] = {"weight": e.get("weight", 1.0), "holdout": e.get("holdout", 0.0),
                                "seed": e.get("seed", 0)}
    if src.get("spin"):
        cfg["spin_texture"] = True
    if elements is not None:
        cfg = S.normalize_cfg(cfg, list(elements), n_sites)
    fit = dict(norm.get("fit") or {})
    fit.pop("workers", None)
    opts = {FIT_KEYS[k]: v for k, v in fit.items()}
    if float(opts.get("fermi_weight", 1.0)) > 1.0:            # skfitter.toml's rule (cli.load_config)
        opts["add_weight_at_fermi_bands"] = True
    if float(opts.get("symmetry_weight", 1.0)) > 1.0:
        opts["add_weight_at_symmetry_points"] = True
    try:
        opts = S.fit_options(opts)
    except (TypeError, KeyError) as exc:
        raise ValueError(f"fit: {exc}") from None
    return cfg, opts


# == from a skfitter.toml and from a web set-up ======================================================================
def from_toml(path_or_text, keep_dft: bool = True) -> tuple:
    """(recipe, notes) of a skfitter.toml (a path or its text). [model] and [fit] are taken over key by key (checked
    later, by normalize / check_recipe); [fit] start_set / start_from / initial / bounds / fix become start;
    [dft] becomes source - or, with ``keep_dft`` False (the web app), source: {project: true}. [[property]] is left
    out (a Properties recipe does that)."""
    import tomllib
    text = path_or_text
    if "\n" not in str(path_or_text) and os.path.isfile(str(path_or_text)):
        with open(path_or_text, encoding="utf-8") as fh:
            text = fh.read()
    raw = tomllib.loads(text)
    notes = []
    r: dict = OrderedDict(format=FORMAT, version=VERSION)
    name = str(raw.get("name") or "skfitter")
    r["name"] = name
    r["seed"] = re.sub(r"[^A-Za-z0-9_.-]+", "_", name)[:40] or "skfitter"
    dft = dict(raw.get("dft") or {})
    code = dft.pop("code", "espresso")
    if keep_dft:
        src: dict = OrderedDict(code=code)
        extra = dft.pop("extra", None)
        spin = dft.pop("spin", None)
        if "archive" in dft or (isinstance(extra, Mapping) and "archive" in extra):
            raise ValueError("[dft] archive: unpack the zip and name its files ([dft] xml, bands_in, ...)")
        src["files"] = dict(dft)
        if extra is not None:
            src["extra"] = dict(extra)
        if spin not in (None, False):
            src["spin"] = spin
        r["source"] = src
    else:
        r["source"] = OrderedDict(project=True, code=code)
        if dft.get("extra") is not None:
            ex = dict(dft["extra"])
            r["source"]["extra"] = {k: ex[k] for k in ("weight", "holdout", "seed") if k in ex}
        if dft.get("spin") not in (None, False):
            r["source"]["spin"] = True
        notes.append("[dft] is not used: the recipe runs on this project's DFT files")
    r["model"] = dict(raw.get("model") or {})
    fit = dict(raw.get("fit") or {})
    start: dict = OrderedDict()
    for tk, rk in (("start_set", "set"), ("start_from", "from"), ("initial", "initial"), ("bounds", "bounds"),
                   ("fix", "fix")):
        if tk in fit:
            start[rk] = fit.pop(tk)
    r["fit"] = fit
    if start:
        r["start"] = start
    if raw.get("property"):
        notes.append(f"{len(raw['property'])} [[property]] entr{'y' if len(raw['property']) == 1 else 'ies'} left out: "
                     "properties of the fitted model are a Properties recipe")
    for k in sorted(set(raw) - {"name", "output", "dft", "model", "fit", "property"}):
        raise ValueError(f"unknown table or key {k!r} in the skfitter.toml")
    return dict(r), notes


def from_setup(cfg: Mapping, opts: Mapping, *, name: str, seed: Optional[str] = None, source: Optional[Mapping] = None,
               start_set: Optional[str] = None, overrides: Optional[Mapping] = None, initial: Optional[Mapping] = None,
               bounds: Optional[Mapping] = None, fix: Optional[Mapping] = None, parameters: Optional[Mapping] = None,
               checks=None, description: Optional[str] = None) -> dict:
    """The recipe of a web set-up (SKFitter's workflow names: cfg, opts as the jobs take them): the export of a fit
    and the illustrative projects' recipes. ``overrides`` {parameter: [start, lower, upper]} (an illustrative
    project's) become start.initial / start.bounds; ``parameters`` (a fit's <seed>_fit.json object) is embedded with
    its SHA-256. Only the model keys the set-up uses are written; the fit options only where they differ from
    SKFitter's (fermi_* / symmetry_* only when that weighting is on)."""
    import skfitter.workflow as W
    inv = {v: k for k, v in MODEL_KEYS.items() if k != "neighbors"}
    r: dict = OrderedDict(format=FORMAT, version=VERSION, name=name)
    if description:
        r["description"] = description
    if seed:
        r["seed"] = seed
    src = OrderedDict(source or {"project": True})
    model: dict = OrderedDict()
    for k, v in cfg.items():
        if k == "extra_kpoints":
            if v is not None:
                src["extra"] = {**{kk: vv for kk, vv in (src.get("extra") or {}).items()}, **dict(v)}
            continue
        if k == "spin_texture":
            if v and "spin" not in src:
                src["spin"] = True
            continue
        if k not in inv:
            raise ValueError(f"set-up option {k!r} has no skfitter.toml key")
        if k in ("onsite_mixing",) and not v:
            continue
        model[inv[k]] = v
    order = [k for k in MODEL_ORDER if k in model]
    r["source"] = src
    r["model"] = OrderedDict((k, model[k]) for k in order)
    defaults = {**W.DEFAULT_FIT_OPTS, "n_starts": 8, "refine_max_nfev": 300, "seed": 0, "method": "ls"}
    finv = {v: k for k, v in FIT_KEYS.items()}
    fit: dict = OrderedDict()
    weighting = {"fermi": bool(opts.get("add_weight_at_fermi_bands")),
                 "symmetry": bool(opts.get("add_weight_at_symmetry_points"))}
    for k, v in opts.items():
        if k in ("add_weight_at_fermi_bands", "add_weight_at_symmetry_points") or k not in finv:
            continue
        if k.startswith(("fermi_", "symmetry_")) and not weighting[k.split("_")[0]]:
            continue
        if k.startswith(("fermi_", "symmetry_")) or k in ("method", "n_starts", "seed", "refine_max_nfev") or \
                v != defaults.get(k):
            if v is None:
                continue
            fit[finv[k]] = v
    r["fit"] = fit
    start: dict = OrderedDict()
    if start_set:
        start["set"] = start_set
    ini, bnd = dict(initial or {}), {k: list(v) for k, v in (bounds or {}).items()}
    for k, (v, lo, hi) in (overrides or {}).items():
        ini[k], bnd[k] = v, [lo, hi]
    if parameters is not None:
        start["parameters"] = _plain(parameters)
        start["sha256"] = parameters_sha256(parameters)
    if ini:
        start["initial"] = ini
    if bnd:
        start["bounds"] = bnd
    if fix:
        start["fix"] = dict(fix)
    if start:
        r["start"] = start
    if checks:
        r["checks"] = list(checks)
    return dict(r)


def checks_from_report(data: Mapping, source: str, quantities=("errors_meV.rmse", "errors_meV.near_fermi_1eV",
                                                                 "errors_meV.symmetry_points")) -> list:
    """Regression checks of a fit's own numbers (export, the illustrative projects): the errors within 15 % or 5 meV,
    whichever is larger, and a model gap within 15 % or 50 meV (the slow example test's margins)."""
    from prayoga_core.checks import lookup
    out = []
    for q in quantities:
        try:
            v = lookup(data, q)
        except KeyError:
            continue
        if v is None:
            continue
        v = float(v)
        tol = max(0.15 * abs(v), 0.05) if q.startswith("edges_eV.") else max(0.15 * abs(v), 5.0)
        out.append(OrderedDict(quantity=q, value=round(v, 4 if q.startswith("edges_eV.") else 2),
                               abs=round(tol, 4 if q.startswith("edges_eV.") else 2), kind="regression",
                               source=source))
    return out


DEFAULT_CHECK_QUANTITIES = ("errors_meV.rmse", "errors_meV.near_fermi_1eV", "errors_meV.symmetry_points")


def export_checks(old, data: Mapping, source: str) -> list:
    """The checks of an exported recipe: the recipe's own checks kept - a validation (or other non-regression) check
    as it was, a regression check with this fit's value (checks_from_report's margins) when the report has that
    number - and regression checks of the usual errors added for the quantities the recipe did not check yet. A
    validation check is never dropped or rewritten: it states what the fit must reach, not what it reached."""
    old = [c for c in (old or []) if isinstance(c, Mapping)]
    reg_q = [c["quantity"] for c in old if c.get("kind", "regression") == "regression" and c.get("quantity")]
    fresh = {c["quantity"]: c for c in
             checks_from_report(data, source, tuple(dict.fromkeys(list(DEFAULT_CHECK_QUANTITIES) + reg_q)))}
    out, done = [], set()
    for c in old:
        q = c.get("quantity")
        if c.get("kind", "regression") == "regression" and q in fresh:
            out.append(fresh[q])
            done.add(q)
        else:
            out.append(OrderedDict(c))
            if c.get("kind", "regression") == "regression":
                done.add(q)
    out += [c for q, c in fresh.items() if q not in done]
    return out


# == command line =====================================================================================================
def main(argv=None) -> int:
    try:                                                   # λ, Δ, Å on a Windows console (cp1252)
        from prayoga_tb.console import utf8_stdio
        utf8_stdio()
    except ImportError:
        pass
    import argparse
    ap = argparse.ArgumentParser(prog="python -m prayoga_sk.recipe",
                                 description="Check, run or export an SKFitter recipe (prayoga-skfitter-recipe).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check a recipe (its files too, relative to the recipe)")
    c.add_argument("recipe")
    c.add_argument("--normalized", action="store_true", help="print the full recipe (defaults filled)")
    r = sub.add_parser("run", help="run a recipe: read the DFT files, fit, write the model and evaluate the checks")
    r.add_argument("recipe")
    r.add_argument("--out", help="the run's folder (default: out/ next to the recipe)")
    e = sub.add_parser("export", help="the recipe of a finished run (its folder), the fitted parameters embedded")
    e.add_argument("run_dir")
    e.add_argument("--json", action="store_true")
    e.add_argument("--checks", action="store_true", help="checks: the recipe's own (validation ones kept as they are, regression ones with the run's numbers) "
                   "plus regression checks of the run's errors")
    t = sub.add_parser("from-toml", help="a recipe from a skfitter.toml ([dft] -> source)")
    t.add_argument("toml")
    t.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    if a.cmd == "check":
        base = os.path.dirname(os.path.abspath(a.recipe))
        issues = check_recipe(a.recipe, base_dir=base)
        for i in issues:
            print(f"{i.level:8s} {i.where or '-'}: {i.message}")
        if not errors(issues):
            print(f"OK: {a.recipe}" + (f" ({len(issues)} warning(s) / note(s))" if issues else ""))
            if a.normalized:
                print(dump_recipe(normalize(a.recipe, base)), end="")
        return 1 if errors(issues) else 0

    if a.cmd == "run":
        from .run import run_recipe
        base = os.path.dirname(os.path.abspath(a.recipe))
        out_dir = a.out or os.path.join(base, "out")
        try:
            res = run_recipe(a.recipe, base_dir=base, out_dir=out_dir, log=lambda *_: None,
                             progress=lambda f, msg="": print(f"\r{100 * max(f, 0):5.1f}% {msg[:70]:70s}", end="",
                                                              file=sys.stderr))
        except RecipeError as exc:
            print(file=sys.stderr)
            for i in exc.issues:
                print(f"error    {i.where}: {i.message}", file=sys.stderr)
            return 2
        except ValueError as exc:
            print(f"\nerror: {exc}", file=sys.stderr)
            return 2
        print(file=sys.stderr)
        d = res["data"]
        e = d["errors_meV"]
        print(f"{res['recipe']['name']}: RMSE {e['rmse']:.2f} meV (within 1 eV of E_F {e['near_fermi_1eV']:.2f} meV, "
              f"symmetry points {e['symmetry_points']:.2f} meV), {d['n_params']} parameters, {d['at_bounds']} at a "
              f"bound; model gap {d['edges_eV']['tb']['gap']} eV (DFT {d['edges_eV']['dft']['gap']} eV)")
        for w in res["warnings"]:
            print("warning:", w)
        for ch in res["checks"]:
            print(f"   check {'PASS' if ch['passed'] else 'FAIL'} [{ch['kind']}]: {ch['message']}"
                  + (f" - {ch['source']}" if ch.get("source") else ""))
        print("wrote " + ", ".join(os.path.relpath(p, os.getcwd()) for p in res["files"].values()))
        return 1 if any(not ch["passed"] for ch in res["checks"]) else 0

    if a.cmd == "export":
        from .run import export_run
        rec = export_run(a.run_dir, with_checks=a.checks)
        print(dump_recipe(rec, "json" if a.json else "yaml"), end="")
        return 0

    rec, notes = from_toml(a.toml)
    for n in notes:
        print("note:", n, file=sys.stderr)
    print(dump_recipe(rec, "json" if a.json else "yaml"), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
