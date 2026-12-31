# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The Properties recipe: the property calculations of one model, in a small YAML or JSON file
(``prayoga-properties-recipe``), the third recipe after the Quantum ESPRESSO (``prayoga-qe-recipe``) and Wannier
(``prayoga-wannier-recipe``) ones. Like them it never names server files or folders.

    format: prayoga-properties-recipe
    version: 1
    name: Iron AHC (QE fit)                     # optional
    source:                                     # the model the calculations run on (exactly one of the first five)
      model: fe_qe_model.json                   # a model file, relative to the recipe (command line, library)
      # textbook: {name: haldane, params: {t2: 0.1}}   # a textbook model (prayoga_tb.textbook)
      # wannier_run: <job id>                   # server: the model of a Wannier run of the project
      # model_job: <job id>                     # server: the model a Properties / NEGF model job made
      # project: current                        # server: the project's current model
      modifiers: []                             # optional: fields, strain, ... (prayoga_tb.modifiers) on that model
      model_sha256: 3f5c...                     # optional: SHA-256 of the model file the recipe was made with; a
                                                # different model gives a warning, not an error
    calculations:                               # in order; consecutive calculations of one family share one job
      - calculator: electronic.bands
        engine: native                          # native | wannierberri | postw90 (one of the calculator's engines)
        inputs: {weights: spin}                 # the calculator's inputs (missing ones: defaults; normalize() writes
                                                # them all, so a later change of a default cannot change the recipe)
        note: free text
      - calculator: geometric.ahc
        engine: native
        inputs: {mesh: [40, 40, 40], energies: {min: -2, max: 2, n: 201}}
        check:                                  # optional, one or a list
          - quantity: sigma                     # a path into the result's data ("sigma", "edges.gap", "masses.0")
            at: {efermi: 0}                     # optional: axis (a 1D array of the data) -> value; the nearest point
            value: -629.3
            rel: 0.05                           # or abs: <number> (exactly one)
            kind: regression                    # regression (this code's own number) | validation (an outside one)
            source: PRAYOGA 1.0.0               # where the value comes from: a version, an engine version or a paper
          - quantity: symmetry_check.forbidden_max_window   # an unsymmetrised WannierBerri AHC / SHC (route w90): the
            value: 0                            # largest component its magnetic group forbids within the window (or
            abs: 10                             # _all over the grid, or .forbidden_max / .residual at: {efermi: 0})
            kind: symmetry                      # a bound from the symmetry, not a recorded number (no source needed)

``check_recipe`` returns the issues (errors first; the QE recipes' ``Issue``), ``normalize`` the full recipe (raises
``RecipeError``), ``run_recipe`` runs it on a model and evaluates the checks, ``export_recipe`` makes the recipe of
finished results (the inverse), ``evaluate_check`` one check on one result. The validation table of the paper is the
``kind: validation`` checks.

Command line::

    python -m prayoga_properties.recipe check recipe.yaml [--model model.json]
    python -m prayoga_properties.recipe run recipe.yaml [--model model.json] [--out results/] [--only N|CALCULATOR]
    python -m prayoga_properties.recipe export results/*.json [--model model.json] [--json]
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import sys
from collections import OrderedDict
from typing import Iterable, Mapping, Optional

import numpy as np
from prayoga_branding.formats import same_format

try:                                       # the QE recipes' Issue, so every kind of recipe reports alike
    from prayoga_dft.qe import Issue, RecipeError, errors
except ImportError:                        # pragma: no cover - prayoga_properties without prayoga_dft on the path
    from dataclasses import asdict, dataclass

    @dataclass
    class Issue:                                           # type: ignore[no-redef]
        level: str
        code: str
        where: str
        message: str

        def to_dict(self) -> dict:
            return asdict(self)

    class RecipeError(ValueError):                         # type: ignore[no-redef]
        def __init__(self, issues):
            self.issues = [i for i in issues if i.level == "error"] or list(issues)
            super().__init__("; ".join(f"{i.where}: {i.message}" for i in self.issues[:5]))

    def errors(issues) -> list:                            # type: ignore[no-redef]
        return [i for i in issues if i.level == "error"]

FORMAT, VERSION = "prayoga-properties-recipe", 1
TOP_KEYS = ("format", "version", "name", "source", "calculations")
SOURCE_KINDS = ("model", "textbook", "wannier_run", "model_job", "project")
SOURCE_KEYS = SOURCE_KINDS + ("modifiers", "model_sha256")
CALC_KEYS = ("calculator", "engine", "inputs", "note", "check")
from prayoga_core.checks import CHECK_KEYS, CHECK_KINDS, check_list as _check_checks, checks_of  # noqa: E402,F401
from prayoga_core.checks import evaluate_check, lookup as _lookup  # noqa: E402,F401  (one implementation: prayoga_core)
_SHA = re.compile(r"[0-9a-f]{64}")


# == reading and writing ==============================================================================================
def load_recipe(source, fmt: Optional[str] = None) -> dict:
    """A recipe from a dict (copied), a path (.yaml / .yml / .json) or a YAML / JSON text."""
    if isinstance(source, Mapping):
        return copy.deepcopy(dict(source))
    text = str(source)
    if "\n" not in text and text.endswith((".yaml", ".yml", ".json")) and os.path.isfile(text):
        fmt = fmt or ("json" if text.endswith(".json") else "yaml")
        with open(text, encoding="utf-8") as fh:
            text = fh.read()
    if fmt == "json" or (fmt is None and text.lstrip().startswith("{")):
        data = json.loads(text)
    else:
        import yaml
        data = yaml.safe_load(text)
    if not isinstance(data, Mapping):
        raise ValueError("a Properties recipe is a mapping (key: value)")
    return dict(data)


def dump_recipe(recipe: Mapping, fmt: str = "yaml") -> str:
    """The recipe as YAML (keys in the recipe's order, short number lists on one line) or JSON."""
    data = _plain(recipe)
    if fmt == "json":
        return json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    try:
        from prayoga_dft.qe import dump_recipe as _qe_dump          # the same YAML style as the QE recipes
        return _qe_dump(data, "yaml")
    except ImportError:                                            # pragma: no cover
        import yaml
        return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def recipe_sha256(recipe: Mapping) -> str:
    """SHA-256 of the recipe's canonical JSON (the recipe id of its results)."""
    return hashlib.sha256(json.dumps(_plain(recipe), sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode()).hexdigest()


def bytes_sha256(data: bytes) -> str:
    """SHA-256 of a model file (source.model_sha256): prayoga_tb.io.model_sha256, the one canonical hash (a JSON
    model by its parsed content, so formatting, key order and line ends do not change it; anything else by its
    bytes). Wannier runs record the same hash (wannier_summary.json model_sha256)."""
    from prayoga_tb.io import model_sha256
    return model_sha256(data)


def file_sha256(path: str) -> str:
    """bytes_sha256 of a file (source.model_sha256)."""
    with open(path, "rb") as fh:
        return bytes_sha256(fh.read())


# == checks ===========================================================================================================
def _P():
    import prayoga_properties as P
    return P


def _default_engine(calc) -> str:
    return "native" if "native" in calc.engines else calc.engines[0]


def check_recipe(recipe, model=None, model_sha256: Optional[str] = None, engine_check=None) -> list:
    """The recipe's issues, errors first. With ``model``: the calculators' requirements on it; with
    ``model_sha256`` (the model file's): a warning when it differs from ``source.model_sha256``. ``engine_check``
    (engine -> None, ValueError when it cannot be used): whether an external engine can be used where the recipe
    will run; default engines.check, i.e. on this machine. A server whose engines run on other workers (postw90.x on
    the Quantum ESPRESSO worker) passes its own."""
    out = _check(recipe, model, model_sha256, engine_check)[0]
    order = {"error": 0, "warning": 1, "note": 2}
    return sorted(out, key=lambda i: order.get(i.level, 3))


def normalize(recipe) -> dict:
    """The recipe with every calculation's engine and the inputs that engine uses written out (defaults filled; inputs
    the engine does not use left out), checks as lists; raises
    RecipeError when it has errors."""
    issues, norm = _check(recipe, None, None)
    if errors(issues):
        raise RecipeError(issues)
    return norm


def _check(recipe, model, model_sha, engine_check=None) -> tuple:
    out: list = []

    def err(code, where, msg):
        out.append(Issue("error", code, where, msg))

    def warn(code, where, msg):
        out.append(Issue("warning", code, where, msg))

    try:
        r = load_recipe(recipe)
    except Exception as exc:  # noqa: BLE001 - any parse error is the user's
        err("recipe.parse", "", f"not a readable recipe: {exc}")
        return out, None
    norm: dict = OrderedDict()
    for k in sorted(set(r) - set(TOP_KEYS)):
        err("recipe.unknown_key", k, f"unknown key {k!r} (keys: {', '.join(TOP_KEYS)})")
    if not same_format(r.get("format"), FORMAT):
        err("recipe.format", "format", f"format must be {FORMAT!r}")
    if r.get("version") != VERSION:
        err("recipe.version", "version", f"version {r.get('version')!r} is not supported (this code reads {VERSION})")
    norm["format"], norm["version"] = FORMAT, VERSION
    if r.get("name") is not None:
        if not isinstance(r["name"], str):
            err("recipe.name", "name", "name: a text")
        else:
            norm["name"] = r["name"]
    norm["source"] = _check_source(r.get("source"), err, warn)
    if model_sha and norm["source"].get("model_sha256") and norm["source"]["model_sha256"] != model_sha:
        warn("source.model_changed", "source.model_sha256",
             "the model is not the one the recipe was made with (SHA-256 differs): the results may differ")
    calcs = r.get("calculations")
    norm["calculations"] = []
    if not isinstance(calcs, list) or not calcs:
        err("calculations.empty", "calculations", "calculations: a list of at least one {calculator, inputs}")
        return out, norm
    P = _P()
    for n, c in enumerate(calcs):
        where = f"calculations[{n}]"
        if not isinstance(c, Mapping):
            err("calculation.type", where, "a calculation is a mapping {calculator, engine, inputs, note, check}")
            continue
        for k in sorted(set(c) - set(CALC_KEYS)):
            err("calculation.unknown_key", f"{where}.{k}", f"unknown key {k!r} (keys: {', '.join(CALC_KEYS)})")
        try:
            calc = P.get(str(c.get("calculator")))
        except ValueError as exc:
            err("calculation.unknown", f"{where}.calculator", str(exc))
            continue
        item: dict = OrderedDict(calculator=calc.id)
        engine = c.get("engine") or _default_engine(calc)
        if engine not in calc.engines:
            err("calculation.engine", f"{where}.engine",
                f"{calc.title}: engine {engine!r} is not one of {', '.join(calc.engines)}")
        elif engine != "native":
            try:
                if engine_check is None:
                    from . import engines as E
                    engine_check = E.check
                engine_check(engine)
            except Exception as exc:  # noqa: BLE001 - not usable on this machine: the server or another may have it
                warn("calculation.engine_unavailable", f"{where}.engine", f"{calc.title}: {exc}")
        item["engine"] = engine
        inputs = c.get("inputs") or {}
        if not isinstance(inputs, Mapping):
            err("calculation.inputs", f"{where}.inputs", "inputs: a mapping")
            inputs = {}
        try:
            item["inputs"] = _plain(calc.only_used(calc.check(model, dict(inputs)), engine))
            unused = sorted(set(inputs) - set(calc.used_inputs(engine)))
            if unused:
                warn("calculation.input_unused", f"{where}.inputs",
                     f"{calc.title}: the {engine} engine does not use {', '.join(unused)} (left out)")
        except ValueError as exc:
            err("calculation.input", f"{where}.inputs", f"{calc.title}: {exc}")
            item["inputs"] = _plain(dict(inputs))
        if model is not None:
            for i in calc.issues(model):
                (err if i.level == "error" else warn)(f"calculation.model_{i.level}", where,
                                                      f"{calc.title}: {i.message}" + (f" ({i.fix})" if i.fix else ""))
        if c.get("note") is not None:
            item["note"] = str(c["note"])
        if c.get("check") is not None:
            item["check"] = _check_checks(c["check"], f"{where}.check", err, warn)
            _symmetry_energies(item)
        norm["calculations"].append(item)
    return out, norm


def _symmetry_energies(item) -> None:
    """A WannierBerri AHC / SHC: the energies its checks name go into wb_symmetry_energies, so the symmetry check's
    warning looks at them as well as at its window around E_F."""
    inputs = item.get("inputs")
    if not isinstance(inputs, dict) or "wb_symmetry_energies" not in inputs:
        return
    at = {float(ch["at"]["efermi"]) for ch in item.get("check") or []
          if isinstance(ch, Mapping) and isinstance(ch.get("at"), Mapping) and _number(ch["at"].get("efermi"))}
    if at:
        inputs["wb_symmetry_energies"] = sorted(set(inputs.get("wb_symmetry_energies") or []) | at)


def _check_source(src, err, warn) -> dict:
    out: dict = OrderedDict()
    if not isinstance(src, Mapping):
        err("source.missing", "source", f"source: a mapping with one of {', '.join(SOURCE_KINDS)}")
        return out
    for k in sorted(set(src) - set(SOURCE_KEYS)):
        err("source.unknown_key", f"source.{k}", f"unknown key {k!r} (keys: {', '.join(SOURCE_KEYS)})")
    given = [k for k in SOURCE_KINDS if src.get(k) not in (None, "")]
    if len(given) != 1:
        err("source.kind", "source", f"exactly one of {', '.join(SOURCE_KINDS)} (given: {', '.join(given) or 'none'})")
    for k in given:
        v = src[k]
        if k == "textbook":
            if not isinstance(v, Mapping) or set(v) - {"name", "params"} or not isinstance(v.get("name"), str):
                err("source.textbook", "source.textbook", "textbook: {name, params}")
                continue
            try:
                from prayoga_tb import textbook as T
                out[k] = {"name": v["name"], "params": _plain(T.check(v["name"], v.get("params") or {}))}
            except ValueError as exc:
                err("source.textbook", "source.textbook", str(exc))
            continue
        if not isinstance(v, str):
            err("source.value", f"source.{k}", f"{k}: a text")
        elif k == "model" and (os.path.isabs(v) or re.match(r"^[A-Za-z]:[\\/]", v)):
            warn("source.absolute_path", "source.model", "an absolute path: the recipe only works on this machine")
        elif k == "project" and v != "current":
            err("source.project", "source.project", "project: current")
        out[k] = v
    mods = src.get("modifiers")
    if mods not in (None, []):
        if not isinstance(mods, list) or not all(isinstance(m, Mapping) for m in mods):
            err("source.modifiers", "source.modifiers", "modifiers: a list of modifiers {kind: ..., ...}")
        else:
            try:
                from prayoga_tb.modifiers import check_modifier
                out["modifiers"] = [_plain(check_modifier(dict(m))) for m in mods]
            except ImportError:                                      # pragma: no cover
                out["modifiers"] = _plain(mods)
            except (ValueError, KeyError, TypeError) as exc:
                err("source.modifier", "source.modifiers", f"modifier: {exc}")
    sha = src.get("model_sha256")
    if sha is not None:
        if not isinstance(sha, str) or not _SHA.fullmatch(sha.lower()):
            err("source.model_sha256", "source.model_sha256", "model_sha256: 64 hexadecimal digits")
        else:
            out["model_sha256"] = sha.lower()
    return out


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


# == families, checks on results ======================================================================================
def family_groups(recipe: Mapping) -> list:
    """[(family, [(index, calculation), ...]), ...]: runs of consecutive calculations of one family, in order (one
    job each on the server)."""
    P = _P()
    groups: list = []
    for i, c in enumerate(recipe["calculations"]):
        fam = P.get(c["calculator"]).family
        if groups and groups[-1][0] == fam:
            groups[-1][1].append((i, c))
        else:
            groups.append((fam, [(i, c)]))
    return groups


# == running and exporting ============================================================================================
def resolve_model(recipe: Mapping, base_dir: str = ".", model_path: Optional[str] = None):
    """(model, path, warnings) for the library / command line: source.model (relative to base_dir) or model_path,
    with source.modifiers applied."""
    from prayoga_tb import load_model
    src = recipe.get("source") or {}
    if src.get("textbook") and not model_path:
        from prayoga_tb import textbook as T
        model = T.build(src["textbook"]["name"], src["textbook"].get("params"))
        if src.get("modifiers"):
            from prayoga_tb.modifiers import apply
            model = apply(model, src["modifiers"])
        return model, None, []
    path = model_path or src.get("model")
    if not path:
        raise ValueError("source: only a model file or a textbook model can be run here (wannier_run / model_job / "
                         "project are the server's): give --model")
    if not os.path.isabs(path):
        path = os.path.join(base_dir, path)
    warnings = []
    sha = file_sha256(path)
    if src.get("model_sha256") and src["model_sha256"] != sha:
        warnings.append("the model is not the one the recipe was made with (SHA-256 differs): the results may differ")
    model = load_model(path)
    if src.get("modifiers"):
        from prayoga_tb.modifiers import apply
        model = apply(model, src["modifiers"])
    return model, path, warnings


def select_calculations(recipe: Mapping, only=None) -> list:
    """The calculations a run takes (0-based indices, in order): all when ``only`` is None or empty; else each item
    of ``only`` is a calculation number (1-based, as listed: 3 or "3") or a calculator id ("boltzmann.transport": every
    calculation of it). ValueError for a number out of range or a name no calculation has."""
    calcs = list(recipe["calculations"])
    if not only:
        return list(range(len(calcs)))
    items = [only] if isinstance(only, (str, int)) else list(only)
    chosen = set()
    for it in items:
        if isinstance(it, str) and "," in it:
            for sub in select_calculations(recipe, [x.strip() for x in it.split(",") if x.strip()]):
                chosen.add(sub)
            continue
        if isinstance(it, bool):
            raise ValueError(f"only: {it!r} is not a calculation number or calculator")
        if isinstance(it, int) or (isinstance(it, str) and it.strip().isdigit()):
            n = int(it)
            if not 1 <= n <= len(calcs):
                raise ValueError(f"only: calculation {n} does not exist (the recipe has {len(calcs)})")
            chosen.add(n - 1)
            continue
        hits = [i for i, c in enumerate(calcs) if c.get("calculator") == str(it).strip()]
        if not hits:
            raise ValueError(f"only: no calculation of {it!r} in the recipe "
                             f"({', '.join(sorted({c.get('calculator') for c in calcs}))})")
        chosen.update(hits)
    return sorted(chosen)


def skipped_calculations(recipe: Mapping, selected) -> list:
    """The calculations a run leaves out, "skipped by choice": [{index, calculator, checks: number of its checks}]."""
    sel = set(selected)
    return [{"index": i, "calculator": c["calculator"], "checks": len(checks_of(c["check"])) if c.get("check") else 0}
            for i, c in enumerate(recipe["calculations"]) if i not in sel]


def run_recipe(recipe, model=None, base_dir: str = ".", model_path: Optional[str] = None, progress=None,
               log=None, w90=None, only=None) -> dict:
    """Run the calculations (all, or those ``only`` names: select_calculations; one shared Bloch kernel) and evaluate
    their checks: {recipe, results, checks, warnings, selected, skipped, not_run}. Each result carries ``recipe``
    {sha256, name, index, count, note, check} and, with checks, ``checks``. The others are "skipped by choice"; their
    checks are listed in ``not_run`` (neither passed nor failed)."""
    from .core.runner import run
    from .services.bloch import Kernel
    norm = normalize(recipe)
    warnings: list = []
    if model is None:
        model, model_path, warnings = resolve_model(norm, base_dir, model_path)
    issues = check_recipe(norm, model=model)
    if errors(issues):
        raise RecipeError(issues)
    warnings += [i.message for i in issues if i.level == "warning"]
    sha = recipe_sha256(norm)
    selected = select_calculations(norm, only)
    n = len(selected)
    kernel = Kernel(model)
    results, checks = [], []
    for k, i in enumerate(selected):
        c = norm["calculations"][i]
        inputs = dict(c["inputs"])
        if c["calculator"] == "electronic.compare":                 # other model files, relative to the recipe
            inputs["models"] = [m if os.path.isabs(m) else os.path.join(base_dir, m) for m in inputs.get("models") or []]
        r = run(model, c["calculator"], inputs, engine=c["engine"], kernel=kernel, log=log, w90=w90,
                progress=(lambda f, msg="", k=k: progress((k + f) / n, msg)) if progress else None)
        if c["calculator"] == "electronic.compare":
            r["inputs"]["models"] = c["inputs"].get("models") or []
        r["recipe"] = recipe_ref(norm, i, sha)
        if c.get("check"):
            r["checks"] = [evaluate_check(ch, r) for ch in c["check"]]
            checks += [{"index": i, "calculator": c["calculator"], **ch} for ch in r["checks"]]
        results.append(r)
    skipped = skipped_calculations(norm, selected)
    not_run = [{"index": sk["index"], "calculator": sk["calculator"], **ch, "status": "not run"}
               for sk in skipped for ch in checks_of(norm["calculations"][sk["index"]].get("check") or [])]
    return {"recipe": norm, "results": results, "checks": checks, "warnings": warnings, "selected": selected,
            "skipped": skipped, "not_run": not_run}


RUN_FILE = "recipe_run.yaml"        # in a run's --out folder: which calculations of which recipe have run there
                                    # (not .json: `export results/*.json` reads the results only)


def record_run(out_dir: str, norm: Mapping, selected) -> dict:
    """Add a run's calculations to <out_dir>/recipe_run.yaml - the same recipe (same SHA-256) run in parts into one
    folder adds up; a folder of another recipe is refused (ValueError). Returns the record {format, sha256, name,
    count, done (0-based indices), runs: [{selected, at}], complete}."""
    import time
    sha = recipe_sha256(norm)
    path = os.path.join(out_dir, RUN_FILE)
    rec = {"format": "prayoga-properties-recipe-run", "sha256": sha, "name": norm.get("name"),
           "count": len(norm["calculations"]), "done": [], "runs": []}
    if os.path.exists(path):
        old = read_run_record(out_dir) or {}
        if old.get("sha256") != sha:
            raise ValueError(f"{out_dir} holds the results of another recipe (SHA-256 {str(old.get('sha256'))[:12]}…, "
                             f"this one {sha[:12]}…): use another --out folder")
        rec.update(done=list(old.get("done") or []), runs=list(old.get("runs") or []))
    rec["done"] = sorted(set(rec["done"]) | {int(i) for i in selected})
    rec["runs"].append({"selected": [int(i) for i in selected],
                        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    rec["complete"] = len(rec["done"]) == rec["count"]
    import yaml
    with open(path, "w", encoding="utf-8") as fh:
        yaml.safe_dump(rec, fh, sort_keys=False, default_flow_style=None)
    return rec


def read_run_record(out_dir: str) -> Optional[dict]:
    """<out_dir>/recipe_run.yaml (record_run), or None."""
    path = os.path.join(out_dir, RUN_FILE)
    if not os.path.exists(path):
        return None
    import yaml
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def recipe_ref(norm: Mapping, index: int, sha: Optional[str] = None) -> dict:
    """What a result records of the recipe it came from (export_recipe reads it back)."""
    c = norm["calculations"][index]
    return {"sha256": sha or recipe_sha256(norm), "name": norm.get("name"), "index": index,
            "count": len(norm["calculations"]), **({"note": c["note"]} if "note" in c else {}),
            **({"check": c["check"]} if c.get("check") else {})}


def export_recipe(results: Iterable[Mapping], source: Optional[Mapping] = None, name: Optional[str] = None) -> dict:
    """The recipe that reproduces finished results (prayoga-property-result dicts, in order): calculators, engines and
    inputs as they ran (a refined WannierBerri run with its FFT batch as wb_fft_batch: the result depends on it);
    notes and checks from the recipe they came from, when they did."""
    norm: dict = OrderedDict(format=FORMAT, version=VERSION)
    results = list(results)
    if name is None:
        name = next(((r.get("recipe") or {}).get("name") for r in results if (r.get("recipe") or {}).get("name")),
                    None)
    if name:
        norm["name"] = name
    norm["source"] = dict(source or {})
    norm["calculations"] = []
    for r in results:
        c: dict = OrderedDict(calculator=r["calculator"]["id"], engine=r.get("engine") or "native",
                              inputs=_plain(r.get("inputs") or {}))
        batch = ((r.get("engine_info") or {}).get("memory") or {}).get("batch")
        if c["engine"] == "wannierberri" and c["inputs"].get("refine") and batch and \
                not c["inputs"].get("wb_fft_batch"):
            c["inputs"]["wb_fft_batch"] = [int(b) for b in batch]   # a refined result depends on its FFT batch
        ref = r.get("recipe") or {}
        if ref.get("note") is not None:
            c["note"] = ref["note"]
        if ref.get("check"):
            c["check"] = ref["check"]
        norm["calculations"].append(c)
    return normalize(norm)


def _plain(x):
    if isinstance(x, Mapping):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, np.ndarray):
        return _plain(x.tolist())
    if isinstance(x, np.bool_):
        return bool(x)
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, np.floating):
        return float(x)
    return x


# == command line =====================================================================================================
def main(argv=None) -> int:
    try:                                                   # σ, Å, ... on a Windows console (cp1252)
        from prayoga_tb.console import utf8_stdio
        utf8_stdio()
    except ImportError:
        pass
    import argparse
    ap = argparse.ArgumentParser(prog="python -m prayoga_properties.recipe",
                                 description="Check, run or export a Properties recipe (prayoga-properties-recipe).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check a recipe (with --model: also against the model)")
    c.add_argument("recipe")
    c.add_argument("--model")
    c.add_argument("--normalized", action="store_true", help="print the full recipe (defaults filled)")
    r = sub.add_parser("run", help="run a recipe on its model and evaluate its checks")
    r.add_argument("recipe")
    r.add_argument("--model", help="the model file (default: source.model, relative to the recipe)")
    r.add_argument("--out", help="folder for result.json / CSV files, the recipe as run and recipe_run.yaml (which "
                   "calculations have run there: run the rest later into the same folder)")
    r.add_argument("--only", "--parts", dest="only", action="append", metavar="N|CALCULATOR",
                   help="run only these calculations: numbers as listed (1-based) or calculator ids, comma-separated "
                        "or repeated (e.g. --only boltzmann.transport, --parts 3); the others are skipped by choice")
    r.add_argument("--figures", action="store_true",
                   help="with --out: also one PNG (300 dpi) and one SVG per plotted view, named as its CSV, with a "
                        "footer line naming the calculation, the recipe and the model")
    e = sub.add_parser("export", help="the recipe of finished results (result JSON files, in order)")
    e.add_argument("results", nargs="+")
    e.add_argument("--model", required=True, help="the model file the results were made with: recorded as "
                   "source.model (as given) with its SHA-256")
    e.add_argument("--name")
    e.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    if a.cmd == "check":
        model = sha = None
        if a.model:
            from prayoga_tb import load_model
            model, sha = load_model(a.model), file_sha256(a.model)
        issues = check_recipe(load_recipe(a.recipe), model=model, model_sha256=sha)
        for i in issues:
            print(f"{i.level:8s} {i.where or '-'}: {i.message}")
        if not errors(issues):
            print(f"OK: {len(load_recipe(a.recipe).get('calculations') or [])} calculation(s)"
                  + (f" ({len(issues)} warning(s))" if issues else ""))
            if a.normalized:
                print(dump_recipe(normalize(load_recipe(a.recipe))), end="")
        return 1 if errors(issues) else 0

    if a.cmd == "run":
        from .core.runner import save_result
        base = os.path.dirname(os.path.abspath(a.recipe))
        rec_in = load_recipe(a.recipe)
        try:
            sel = select_calculations(normalize(rec_in), a.only)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        prev = read_run_record(a.out) if a.out else None              # refuse a folder of another recipe first
        if prev is not None and prev.get("sha256") != recipe_sha256(normalize(rec_in)):
            print(f"error: {a.out} holds the results of another recipe: use another --out folder", file=sys.stderr)
            return 2
        out = run_recipe(rec_in, base_dir=base, model_path=a.model, only=[i + 1 for i in sel],
                         progress=lambda f, msg="": print(f"\r{100 * f:5.1f}% {msg[:70]:70s}", end="", file=sys.stderr))
        print(file=sys.stderr)
        for w in out["warnings"]:
            print("warning:", w)
        if a.out:
            os.makedirs(a.out, exist_ok=True)
            for res in out["results"]:                    # named by the calculation's number in the recipe
                save_result(res, a.out, f"{res['recipe']['index'] + 1}_{res['calculator']['id'].replace('.', '_')}",
                            figures=a.figures)
            with open(os.path.join(a.out, "recipe.yaml"), "w", encoding="utf-8") as fh:
                fh.write(dump_recipe(out["recipe"]))
        for res in out["results"]:
            print(f"{res['recipe']['index'] + 1}. {res['calculator']['title']} ({res['engine']}): "
                  + "; ".join(f"{k} {v}" for k, v in res["summary"][:3]))
        for sk in out["skipped"]:
            print(f"{sk['index'] + 1}. {sk['calculator']}: skipped by choice")
        failed = [ch for ch in out["checks"] if not ch["passed"]]
        for ch in out["checks"]:
            print(f"   check {'PASS' if ch['passed'] else 'FAIL'} [{ch['kind']}] calculation {ch['index'] + 1}: "
                  f"{ch['message']}" + (f" - {ch['source']}" if ch.get("source") else ""))
        for ch in out["not_run"]:
            print(f"   check NOT RUN [{ch['kind']}] calculation {ch['index'] + 1}: {ch['quantity']} (skipped by choice)")
        if a.out:
            rec = record_run(a.out, out["recipe"], out["selected"])
            left = [i + 1 for i in range(rec["count"]) if i not in rec["done"]]
            print(f"recipe {'complete' if rec['complete'] else 'in parts'}: {len(rec['done'])} of {rec['count']} "
                  f"calculations have run in {a.out}" + (f"; still to run: {', '.join(map(str, left))}" if left else ""))
        return 1 if failed else 0

    from .core.runner import load_result
    src = {"model": a.model, "model_sha256": file_sha256(a.model)}
    rec = export_recipe([load_result(p) for p in a.results], source=src, name=a.name)
    print(dump_recipe(rec, "json" if a.json else "yaml"), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
