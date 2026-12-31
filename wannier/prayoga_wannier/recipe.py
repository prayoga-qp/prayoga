# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The Wannier recipe: one Wannierisation described in a small YAML or JSON file (``prayoga-wannier-recipe``), in the
spirit of the Quantum ESPRESSO recipes. It never names files or folders - the runner sets those - and the ``.win``
is written from it (``prayoga_wannier.win``).

    format: prayoga-wannier-recipe
    version: 1
    seed: si
    source: {qe_recipe: {...}}           # route A: a QE recipe (prayoga_dft.qe); or {dft_run: "<job id>"} (server);
                                         # or {upload: true} (route B: the user's .win/.amn/.mmn/.eig)
    mesh: [4, 4, 4]                      # mp_grid; the nscf runs on the full mesh (no symmetry)
    spin: none                           # none | collinear | spinor
    projections:                         # per element: orbital families / single orbitals / hybrids
      Si: [sp3]
    num_wann: auto                       # or a number; checked against the projections
    num_bands: 12                        # bands Wannier90 uses (exclude_bands are left out of them)
    exclude_bands: []                    # e.g. [1, 2, 3, 4, 5] or "1-5" (semicore states below)
    windows:                             # eV, relative to the Fermi energy of the DFT run; omit for isolated bands
      outer: [-12.0, 12.0]               # dis_win_min, dis_win_max
      frozen: [-12.0, 1.0]               # dis_froz_min, dis_froz_max
      projectability: {min: 0.01, max: 0.95}   # route A (W4b): states chosen by their weight on the projections'
                                         # orbitals - frozen above max, left out below min (the energy windows
                                         # optional then; both apply when given)
    scdm: {entanglement: erfc, mu: 1.0, sigma: 2.0}   # route A (W4b): SCDM projections instead of `projections`
                                         # (isolated | erfc | gaussian; mu eV from E_F, sigma eV); num_wann a number
    iterations: {disentangle: 500, localise: 200}
    options: {use_ws_distance: true, guiding_centres: false}
    postw90: {keep_files: true, spin: true, shc_ryoo: true, uhu: false}   # route A: keep the files postw90.x and
                                         # WannierBerri need (.win .nnkp .chk .eig .mmn; .spn with spin; .sHu .sIu
                                         # with shc_ryoo - WannierBerri's Ryoo spin current, not in Wannier90
                                         # 3.1.0's postw90; .uHu with uhu) in <seed>_postw90_files.zip. Large:
                                         # off by default; the check estimates their size. shc_ryoo and uhu need
                                         # norm-conserving pseudopotentials (pw2wannier90.x)
    extra: {}                            # allow-listed Wannier90 keywords (experts)

``check_recipe(recipe, structure=..., bands=..., limits=...)`` returns the issues (errors first), with the same
``Issue`` as the QE recipes; with the DFT bands it applies the window rules (every k: at least num_wann bands in the
outer window, at most num_wann in the frozen one).
"""
from __future__ import annotations

import copy
import json
import re
from collections import Counter
from typing import Mapping, Optional

import numpy as np
from prayoga_branding.formats import same_format

try:                                       # the QE recipes' Issue, so both kinds of recipe report alike
    from prayoga_dft.qe import Issue, RecipeError, errors
except ImportError:                        # pragma: no cover - prayoga_wannier without skfitter on the path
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

    def errors(issues):                                    # type: ignore[no-redef]
        return [i for i in issues if i.level == "error"]

FORMAT = "prayoga-wannier-recipe"
VERSION = 1
# the recipe's top-level fields, in the order normalize writes them; any other is an error (as in the QE and Properties
# recipes)
FIELDS = ("format", "version", "seed", "source", "mesh", "spin", "scdm", "projections", "num_wann", "num_bands",
          "exclude_bands", "windows", "iterations", "options", "extra", "postw90")
SPIN_MODES = ("none", "collinear", "spinor")
SOURCES = ("qe_recipe", "dft_run", "upload")
SCDM_MODES = ("isolated", "erfc", "gaussian")
POSTW90_FLAGS = ("keep_files", "spin", "shc_ryoo", "uhu")
POSTW90_WARN_MB = 2000                     # the size estimate above which the check warns (wannier.postw90_warn_mb)

# Wannier90's projection names (user guide, ch. 3) -> number of functions per site. The families are those of
# SKFitter's set-up (s, p, d, f); single real orbitals and the hybrids are accepted too.
PROJECTION_SIZE = {
    "s": 1, "p": 3, "d": 5, "f": 7,
    "pz": 1, "px": 1, "py": 1,
    "dz2": 1, "dxz": 1, "dyz": 1, "dx2-y2": 1, "dxy": 1,
    "fz3": 1, "fxz2": 1, "fyz2": 1, "fz(x2-y2)": 1, "fxyz": 1, "fx(x2-3y2)": 1, "fy(3x2-y2)": 1,
    "sp": 2, "sp2": 3, "sp3": 4, "sp3d": 5, "sp3d2": 6,
}
NOT_OFFERED = {"s*": "s* is an empirical Slater-Koster orbital with no atomic counterpart: use s with a radial node "
                     "(expert: 'El:l=0:r=2') or leave it out"}
DEFAULTS = {"iterations": {"disentangle": 500, "localise": 200},
            "options": {"use_ws_distance": True, "guiding_centres": False}}
# Wannier90 keywords the recipe writes itself (never through `extra`) and those an expert may add.
OWN_KEYWORDS = {"num_wann", "num_bands", "exclude_bands", "dis_win_min", "dis_win_max", "dis_froz_min",
                "dis_froz_max", "dis_num_iter", "num_iter", "mp_grid", "spinors", "use_ws_distance",
                "guiding_centres", "write_hr", "write_tb", "write_xyz", "bands_plot", "translate_home_cell",
                "restart", "postproc_setup", "kpoints", "unit_cell_cart", "atoms_frac", "atoms_cart", "projections",
                "kpoint_path"}
EXTRA_KEYWORDS = {"conv_tol", "conv_window", "dis_conv_tol", "dis_conv_window", "dis_mix_ratio", "num_print_cycles",
                  "num_dump_cycles", "iprint", "trial_step", "fixed_step", "precond", "slwf_num", "slwf_constrain",
                  "slwf_lambda", "slwf_centres", "write_r2mn", "write_rmn", "hr_cutoff", "dist_cutoff",
                  "dist_cutoff_mode", "ws_distance_tol", "ws_search_size", "bands_num_points", "auto_projections",
                  "search_shells", "kmesh_tol", "length_unit", "num_guide_cycles", "num_no_guide_iter",
                  "dis_spheres_num", "dis_spheres_first_wann", "write_u_matrices", "write_proj", "write_bvec",
                  "spin_decomp", "num_shells", "skip_b1_tests"}
_SAFE_SEED = re.compile(r"^[A-Za-z0-9_\-]{1,40}$")
_EXPERT = re.compile(r"^[A-Za-z0-9 .,;:=+\-()/\[\]{}*]+$")


class _Out(list):
    def add(self, level, code, where, message):
        self.append(Issue(level, code, where, message))

    def err(self, code, where, message):
        self.add("error", code, where, message)

    def warn(self, code, where, message):
        self.add("warning", code, where, message)

    def note(self, code, where, message):
        self.add("note", code, where, message)


# == reading ======================================================================================================
def load_recipe(source, fmt: Optional[str] = None) -> dict:
    """A recipe from a dict (copied), a path, or a YAML / JSON text."""
    if isinstance(source, Mapping):
        return copy.deepcopy(dict(source))
    text = source
    if isinstance(source, str) and "\n" not in source and source.endswith((".yaml", ".yml", ".json")):
        with open(source, encoding="utf-8") as fh:
            text = fh.read()
        fmt = fmt or ("json" if source.endswith(".json") else "yaml")
    if fmt == "json" or (fmt is None and str(text).lstrip().startswith("{")):
        return json.loads(text)
    import yaml
    data = yaml.safe_load(text)
    if not isinstance(data, Mapping):
        raise ValueError("a Wannier recipe is a mapping (key: value)")
    return dict(data)


def dump_recipe(recipe: Mapping, fmt: str = "yaml") -> str:
    if fmt == "json":
        return json.dumps(recipe, indent=2)
    import yaml
    return yaml.safe_dump(dict(recipe), sort_keys=False)


def parse_band_list(value) -> list:
    """exclude_bands as given ([1, 2, 3], "1-5, 9", 7, None) -> sorted list of band numbers (from 1)."""
    if value is None or value == "" or value == []:
        return []
    if isinstance(value, int):
        return [value]
    if isinstance(value, str):
        out = []
        for part in value.replace(";", ",").split(","):
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                a, b = part.split("-", 1)
                out += list(range(int(a), int(b) + 1))
            else:
                out.append(int(part))
        return sorted(set(out))
    return sorted({int(v) for v in value})


def band_list_text(bands: list) -> str:
    """[1, 2, 3, 7] -> '1-3, 7' (Wannier90's exclude_bands syntax)."""
    out, i = [], 0
    while i < len(bands):
        j = i
        while j + 1 < len(bands) and bands[j + 1] == bands[j] + 1:
            j += 1
        out.append(f"{bands[i]}-{bands[j]}" if j > i else f"{bands[i]}")
        i = j + 1
    return ", ".join(out)


# == normalising ==================================================================================================
def count_projections(projections: Mapping, species: Optional[list] = None, spin: str = "none") -> Optional[int]:
    """Wannier functions the projections ask for: functions per site x atoms of that element (x 2 with spinors).
    species: the element of every atom (None: not known -> None). Expert lines are not counted (None)."""
    if species is None or "expert" in projections:
        return None
    n_atoms = Counter(species)
    total = 0
    for el, names in projections.items():
        per_site = sum(PROJECTION_SIZE.get(str(n).lower(), 0) for n in names)
        total += per_site * n_atoms.get(el, 0)
    return total * (2 if spin == "spinor" else 1)


def normalize(recipe: Mapping) -> tuple:
    """(normalised recipe, issues) - the recipe with defaults filled in, and what is wrong with it on its own
    (no structure, no bands)."""
    out = _Out()
    r = load_recipe(recipe)
    if not same_format(r.get("format", FORMAT), FORMAT):
        out.err("format", "format", f"not a {FORMAT} (format: {r.get('format')!r})")
    if int(r.get("version", VERSION)) != VERSION:
        out.err("version", "version", f"version {r.get('version')} is not supported (this reader knows {VERSION})")
    norm: dict = {"format": FORMAT, "version": VERSION}
    for k in r:                              # a misspelt field (windos:) is refused, not silently left out
        if k not in FIELDS:
            out.err("unknown_field", str(k), f"unknown field {k!r} (fields: {', '.join(FIELDS)})")

    seed = str(r.get("seed", "wannier"))
    if not _SAFE_SEED.match(seed):
        out.err("seed", "seed", "seed: letters, digits, _ and - only (at most 40)")
    norm["seed"] = seed

    src = r.get("source") or {}
    if not isinstance(src, Mapping) or len(src) != 1 or next(iter(src)) not in SOURCES:
        out.err("source", "source", f"source: exactly one of {', '.join(SOURCES)}")
        src = {}
    norm["source"] = dict(src)

    mesh = r.get("mesh")
    if (not isinstance(mesh, (list, tuple)) or len(mesh) != 3
            or not all(isinstance(n, int) and not isinstance(n, bool) and n >= 1 for n in mesh)):
        out.err("mesh", "mesh", "mesh: three whole numbers >= 1 (Wannier90's mp_grid)")
        mesh = [1, 1, 1]
    norm["mesh"] = [int(n) for n in mesh]

    spin = r.get("spin", "none")
    if spin not in SPIN_MODES:
        out.err("spin", "spin", f"spin: one of {', '.join(SPIN_MODES)}")
        spin = "none"
    norm["spin"] = spin

    scdm = r.get("scdm")
    norm["scdm"] = None
    if scdm is not None:
        if not isinstance(scdm, Mapping) or scdm.get("entanglement", "isolated") not in SCDM_MODES:
            out.err("scdm", "scdm", f"scdm: {{entanglement: {' | '.join(SCDM_MODES)}, mu: eV, sigma: eV}}")
        else:
            ent = scdm.get("entanglement", "isolated")
            sd = {"entanglement": ent}
            if ent != "isolated":
                for key in ("mu", "sigma"):
                    v = scdm.get(key)
                    if not isinstance(v, (int, float)) or isinstance(v, bool) or (key == "sigma" and v <= 0):
                        out.err(f"scdm.{key}", f"scdm.{key}", f"scdm.{key}: a number in eV"
                                + (" (from the Fermi energy)" if key == "mu" else " (> 0)"))
                    else:
                        sd[key] = float(v)
            unknown = set(scdm) - {"entanglement", "mu", "sigma"}
            if unknown:
                out.err("scdm.unknown", "scdm", f"scdm: unknown {', '.join(sorted(unknown))}")
            norm["scdm"] = sd
            if r.get("projections"):
                out.err("scdm.projections", "projections", "SCDM makes its own projections: leave projections out")
            if not (isinstance(r.get("num_wann"), int) and not isinstance(r.get("num_wann"), bool)):
                out.err("scdm.num_wann", "num_wann", "with SCDM give num_wann as a number")

    proj = r.get("projections")
    norm_proj: dict = {}
    if norm["scdm"] is not None or scdm is not None:
        pass
    elif not isinstance(proj, Mapping) or not proj:
        out.err("projections", "projections", "projections: the orbitals per element, e.g. {Si: [sp3]}")
    else:
        for el, names in proj.items():
            where = f"projections.{el}"
            if el == "expert":
                lines = [names] if isinstance(names, str) else list(names or [])
                for line in lines:
                    if not _EXPERT.match(str(line)):
                        out.err("projections.expert", where, f"{line!r}: not a Wannier90 projection line")
                norm_proj["expert"] = [str(x).strip() for x in lines]
                continue
            if not re.match(r"^[A-Z][a-z]?$", str(el)):
                out.err("projections.element", where, f"{el!r} is not an element symbol")
                continue
            names = [names] if isinstance(names, str) else list(names or [])
            if not names:
                out.err("projections.empty", where, f"no orbitals for {el}")
            for n in names:
                key = str(n).strip().lower()
                if key in NOT_OFFERED:
                    out.err("projections.s_star", where, NOT_OFFERED[key])
                elif key not in PROJECTION_SIZE:
                    out.err("projections.unknown", where,
                            f"{n!r}: use one of s, p, d, f, a single orbital (pz, dxy, ...) or a hybrid (sp3, sp2, "
                            "sp); Wannier90's full syntax goes under projections.expert")
            norm_proj[str(el)] = [str(n).strip().lower() for n in names]
    norm["projections"] = norm_proj

    nw = r.get("num_wann", "auto")
    if nw != "auto" and not (isinstance(nw, int) and not isinstance(nw, bool) and nw >= 1):
        out.err("num_wann", "num_wann", "num_wann: a whole number >= 1, or auto (from the projections)")
        nw = "auto"
    if nw == "auto" and ("expert" in norm_proj or scdm is not None):
        out.err("num_wann.expert", "num_wann", "with expert projections give num_wann as a number")
    norm["num_wann"] = nw

    nb = r.get("num_bands")
    if nb is not None and not (isinstance(nb, int) and not isinstance(nb, bool) and nb >= 1):
        out.err("num_bands", "num_bands", "num_bands: a whole number >= 1 (omit: as many as num_wann)")
        nb = None
    norm["num_bands"] = nb
    try:
        norm["exclude_bands"] = parse_band_list(r.get("exclude_bands"))
        if any(b < 1 for b in norm["exclude_bands"]):
            raise ValueError
    except (TypeError, ValueError):
        out.err("exclude_bands", "exclude_bands", "exclude_bands: band numbers from 1, e.g. [1, 2] or '1-5'")
        norm["exclude_bands"] = []

    win = r.get("windows")
    norm["windows"] = None
    if win:
        w = {}
        pr = win.get("projectability") if isinstance(win, Mapping) else None
        if pr is not None:
            pd = {"min": 0.01, "max": 0.95}
            if not isinstance(pr, Mapping) or set(pr) - {"min", "max"}:
                out.err("windows.projectability", "windows.projectability",
                        "windows.projectability: {min: 0.01, max: 0.95}")
            else:
                for key in ("min", "max"):
                    v = pr.get(key, pd[key])
                    if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0.0 <= v <= 1.0:
                        out.err("windows.projectability", f"windows.projectability.{key}", "a number from 0 to 1")
                    else:
                        pd[key] = float(v)
                if pd["min"] >= pd["max"]:
                    out.err("windows.projectability", "windows.projectability", "min must be below max")
            w["projectability"] = pd
            if "expert" in norm_proj or scdm is not None:
                out.err("windows.projectability_projections", "windows.projectability",
                        "projectability disentanglement needs projections by element (not expert lines or SCDM)")
            if "upload" in norm["source"]:
                out.err("windows.projectability_route", "windows.projectability",
                        "projectability disentanglement runs from a DFT run (route A): it needs projwfc.x")
        for key in ("outer", "frozen"):
            v = win.get(key) if isinstance(win, Mapping) else None
            if v is None:
                continue
            if (not isinstance(v, (list, tuple)) or len(v) != 2
                    or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v) or v[0] >= v[1]):
                out.err(f"windows.{key}", f"windows.{key}", f"windows.{key}: [lowest, highest] in eV, lowest first")
                continue
            w[key] = [float(v[0]), float(v[1])]
        if "outer" not in w and "projectability" not in w:
            out.err("windows.outer", "windows.outer", "windows: the outer window is needed for disentanglement "
                    "(omit windows altogether for isolated bands)")
        elif "frozen" in w and "outer" in w and (w["frozen"][0] < w["outer"][0] - 1e-9
                                                 or w["frozen"][1] > w["outer"][1] + 1e-9):
            out.err("windows.frozen_outside", "windows.frozen", "the frozen window must lie inside the outer window")
        norm["windows"] = w or None

    its = dict(DEFAULTS["iterations"])
    for k, v in dict(r.get("iterations") or {}).items():
        if k not in its:
            out.err("iterations.unknown", f"iterations.{k}", "iterations: disentangle and localise")
        elif not (isinstance(v, int) and not isinstance(v, bool) and v >= 0):
            out.err("iterations", f"iterations.{k}", "a whole number >= 0")
        else:
            its[k] = v
    norm["iterations"] = its

    opts = dict(DEFAULTS["options"])
    for k, v in dict(r.get("options") or {}).items():
        if k not in opts:
            out.err("options.unknown", f"options.{k}", f"options: {', '.join(opts)}")
        elif not isinstance(v, bool):
            out.err("options", f"options.{k}", "true or false")
        else:
            opts[k] = v
    norm["options"] = opts

    extra = {}
    for k, v in dict(r.get("extra") or {}).items():
        key = str(k).lower()
        if key in OWN_KEYWORDS:
            out.err("extra.own", f"extra.{k}", f"{k} is set by the recipe itself (see its fields)")
        elif key not in EXTRA_KEYWORDS:
            out.err("extra.unknown", f"extra.{k}", f"{k} is not on the list of Wannier90 keywords a recipe may add")
        elif isinstance(v, (dict, list)) or any(c in str(v) for c in "\n\r!#"):
            out.err("extra.value", f"extra.{k}", "a single value")
        else:
            extra[key] = v
    norm["extra"] = extra
    norm["postw90"] = _normalize_postw90(r.get("postw90"), norm, out)
    if norm["scdm"] is not None and "upload" in norm["source"]:
        out.err("scdm.route", "scdm", "SCDM runs from a DFT run (route A): pw2wannier90.x makes the projections")
    if norm["scdm"] is not None and norm["scdm"]["entanglement"] == "isolated" and norm["windows"]:
        out.err("scdm.isolated_windows", "windows", "SCDM for isolated bands takes no windows (use erfc or gaussian "
                "for entangled bands)")
    return norm, list(out)


def _normalize_postw90(p90, norm, out):
    """The postw90 block: None (off) or {keep_files, spin, shc_ryoo, uhu} with keep_files true."""
    if p90 in (None, False) or p90 == {}:
        return None
    if p90 is True:
        p90 = {"keep_files": True}
    if not isinstance(p90, Mapping):
        out.err("postw90", "postw90", "postw90: {keep_files: true, spin: true, shc_ryoo: true, uhu: false}")
        return None
    unknown = set(p90) - set(POSTW90_FLAGS)
    if unknown:
        out.err("postw90.unknown", "postw90", f"postw90: unknown {', '.join(sorted(map(str, unknown)))} "
                f"(known: {', '.join(POSTW90_FLAGS)})")
    vals = {k: False for k in POSTW90_FLAGS}
    for k in POSTW90_FLAGS:
        if k in p90:
            if not isinstance(p90[k], bool):
                out.err("postw90.value", f"postw90.{k}", "true or false")
            else:
                vals[k] = p90[k]
    if not vals["keep_files"]:
        if any(vals[k] for k in ("spin", "shc_ryoo", "uhu")):
            out.err("postw90.keep_files", "postw90.keep_files", "spin, shc_ryoo and uhu are files to keep: they need "
                    "keep_files: true")
        return None
    if "upload" in norm["source"]:
        out.err("postw90.route", "postw90", "postw90 files are kept for runs from a DFT run (route A); route B "
                "already starts from your own interface files")
    if (vals["spin"] or vals["shc_ryoo"]) and norm["spin"] != "spinor":
        out.err("postw90.spinor", "postw90", "the .spn and the .sHu / .sIu are spin matrix elements of spinor runs "
                "(spin: spinor)")
    if vals["shc_ryoo"] and not vals["spin"]:
        out.err("postw90.shc_ryoo", "postw90.shc_ryoo", "Ryoo's spin current (.sHu / .sIu; WannierBerri's SHCryoo) "
                "also needs the .spn: set spin: true")
    if (vals["shc_ryoo"] or vals["uhu"]) and (norm.get("windows") or {}).get("projectability"):
        out.err("postw90.projectability", "postw90", "projectability disentanglement rotates the .eig, .mmn and .spn "
                "into the Wannier subspace; the .sHu, .sIu and .uHu are not rotated - use energy windows for "
                "shc_ryoo or uhu")
    return vals


def nntot_estimate(lattice, mesh) -> int:
    """How many b vectors (nntot) Wannier90 will use for this cell and mesh: shells of the k-mesh's reciprocal grid,
    added nearest first (a shell that adds no new direction is skipped) until their weights satisfy the B1
    condition sum_b w_b b_a b_c = delta_ac - as kmesh.F90 does. An estimate for the size of the overlaps."""
    B = 2 * np.pi * np.linalg.inv(np.asarray(lattice, float)).T
    m = np.asarray(mesh, int)
    rng = np.arange(-3, 4)
    idx = np.array(np.meshgrid(rng, rng, rng, indexing="ij")).reshape(3, -1).T
    idx = idx[np.any(idx != 0, axis=1)]
    vec = (idx / m[None, :]) @ B
    d = np.linalg.norm(vec, axis=1)
    order = np.argsort(d, kind="stable")
    vec, d = vec[order], d[order]
    shells, start = [], 0
    for i in range(1, len(d) + 1):
        if i == len(d) or d[i] > d[start] * (1 + 1e-6) + 1e-9:
            shells.append(vec[start:i])
            start = i
    target = np.array([1.0, 1.0, 1.0, 0.0, 0.0, 0.0])

    def col(b):
        return np.array([np.sum(b[:, 0] ** 2), np.sum(b[:, 1] ** 2), np.sum(b[:, 2] ** 2),
                         np.sum(b[:, 0] * b[:, 1]), np.sum(b[:, 1] * b[:, 2]), np.sum(b[:, 2] * b[:, 0])])
    used, cols = [], []
    for sh in shells[:12]:
        trial = cols + [col(sh)]
        A = np.array(trial).T
        if np.linalg.matrix_rank(A, tol=1e-8 * max(1.0, np.abs(A).max())) < len(trial):
            continue                                       # adds no new direction: Wannier90 skips it
        cols, used = trial, used + [sh]
        w, *_ = np.linalg.lstsq(A, target, rcond=None)
        if np.allclose(A @ w, target, atol=1e-6):
            break
    return int(sum(len(sh) for sh in used)) or 6


def postw90_estimate(norm: Mapping, nw: int, nb: int, lattice=None) -> dict:
    """Bytes of each file postw90 would keep, per seed (a collinear run has two): .mmn (text, num_bands^2 x nntot x
    nk complex numbers at ~37 bytes), .eig, .chk, .spn (unformatted, upper triangle x 3), .sHu / .sIu (3 x
    num_bands^2 x nntot x nk complex), .uHu (num_bands^2 x nntot^2 x nk complex)."""
    p = norm.get("postw90") or {}
    nk = int(np.prod(norm["mesh"]))
    nn = nntot_estimate(lattice, norm["mesh"]) if lattice is not None else 12
    out = {".mmn": nk * nn * (nb * nb * 37 + 40), ".eig": nk * nb * 42,
           ".chk": nk * (nb * nw + nw * nw + nn * nw * nw) * 16 + nk * nb * 4}
    if p.get("spin"):
        out[".spn"] = nk * 3 * (nb * (nb + 1) // 2) * 16
    if p.get("shc_ryoo"):
        out[".sHu"] = out[".sIu"] = nk * nn * 3 * nb * nb * 16
    if p.get("uhu"):
        out[".uHu"] = nk * nn * nn * nb * nb * 16
    seeds = 2 if norm["spin"] == "collinear" else 1
    total = seeds * sum(out.values())
    return {"nntot": nn, "num_bands": nb, "kpoints": nk, "per_seed": out, "seeds": seeds, "total": total}


# == checking =====================================================================================================
def resolve_num_wann(norm: Mapping, species: Optional[list]) -> Optional[int]:
    """num_wann of a normalised recipe: the given number, or counted from the projections and the atoms."""
    if norm["num_wann"] != "auto":
        return int(norm["num_wann"])
    return count_projections(norm["projections"], species, norm["spin"])


def check_recipe(recipe, *, structure: Optional[Mapping] = None, bands: Optional[Mapping] = None,
                 limits: Optional[Mapping] = None) -> list:
    """All issues of a recipe, errors first.

    structure  {"species": [element of each atom]} (from the DFT run or the uploaded .win): checks the projections
               against the atoms and counts num_wann
    bands      {"energies": (nk, nb) eV, "efermi": eV} - the DFT bands (on the path or the mesh): the window rules
    limits     the plan's limits: wannier.max_wann, max_bands, max_kpoints, max_iterations
    """
    norm, issues = normalize(recipe)
    out = _Out(issues)
    species = list(structure["species"]) if structure and structure.get("species") is not None else None
    if species is not None:
        present = set(species)
        for el in norm["projections"]:
            if el != "expert" and el not in present:
                out.err("projections.no_atoms", f"projections.{el}", f"there is no {el} atom in the structure")
        missing = present - set(norm["projections"])
        if missing and "expert" not in norm["projections"] and not norm["scdm"]:
            out.note("projections.unused_elements", "projections",
                     f"no projections on {', '.join(sorted(missing))}: those atoms carry no Wannier functions")
    nw = resolve_num_wann(norm, species)
    counted = None if norm["scdm"] else count_projections(norm["projections"], species, norm["spin"])
    if norm["num_wann"] != "auto" and counted is not None and counted != norm["num_wann"]:
        out.err("num_wann.projections", "num_wann",
                f"num_wann = {norm['num_wann']} but the projections give {counted} functions")
    if norm["spin"] == "spinor" and norm["num_wann"] != "auto" and norm["num_wann"] % 2:
        out.err("num_wann.spinor", "num_wann", "spinor Wannier functions come in pairs: num_wann must be even")
    nb = norm["num_bands"] if norm["num_bands"] is not None else nw
    if nw is not None and nb is not None and nb < nw:
        out.err("num_bands.too_few", "num_bands", f"num_bands ({nb}) must be at least num_wann ({nw})")
    if nw is not None and nb is not None and nb > nw and not norm["windows"]:
        out.err("windows.needed", "windows", f"num_bands ({nb}) > num_wann ({nw}): disentanglement needs an outer "
                "window (windows.outer)")
    if norm["scdm"] and norm["scdm"]["entanglement"] == "isolated" and nw is not None and nb != nw:
        out.err("scdm.isolated_bands", "num_bands", "SCDM for isolated bands: num_bands = num_wann (the bands you "
                "want, the others in exclude_bands)")
    if nw is not None and nb == nw and norm["windows"]:
        out.note("windows.unused", "windows", "num_bands = num_wann: no disentanglement; the windows are not used")

    nk = int(np.prod(norm["mesh"]))
    if limits:
        def lim(key, value, what):
            cap = limits.get(f"wannier.{key}")
            if cap is not None and value is not None and value > cap:
                out.err(f"limit.{key}", what, f"{what} = {value} is above your plan's limit of {cap}")
        lim("max_kpoints", nk, "mesh")
        lim("max_wann", nw, "num_wann")
        lim("max_bands", (nb or 0) + len(norm["exclude_bands"]), "num_bands")
        lim("max_iterations", norm["iterations"]["disentangle"] + norm["iterations"]["localise"], "iterations")
    if min(norm["mesh"]) < 2 and nk > 1:
        out.note("mesh.flat", "mesh", "one k-point along an axis: right for a layer or wire with vacuum along it")

    if norm.get("postw90") and nw is not None and nb is not None:
        est = postw90_estimate(norm, nw, nb, structure.get("lattice") if structure else None)
        mb = est["total"] / 1e6
        cap = float((limits or {}).get("wannier.postw90_warn_mb") or POSTW90_WARN_MB)
        parts = ", ".join(f"{k} {v / 1e6:.0f} MB" for k, v in est["per_seed"].items())
        what = (f"the postw90 files come to about {mb:,.0f} MB ({parts}"
                + (" per spin channel" if est["seeds"] > 1 else "")
                + f"; num_bands {nb}, {est['kpoints']} k-points, nntot ~{est['nntot']})")
        if mb > cap:
            out.warn("postw90.size", "postw90", what + f": above {cap:,.0f} MB - a coarser mesh or fewer bands keeps "
                     "them smaller, or keep only what you need (spin, shc_ryoo, uhu)")
        else:
            out.note("postw90.size", "postw90", what)
    if bands is not None and nw is not None:
        _check_windows(norm, nw, nb, bands, out)
    return sorted(out, key=lambda i: {"error": 0, "warning": 1, "note": 2}[i.level])


def _check_windows(norm, nw, nb, bands, out):
    """The window rules on the DFT bands (absolute eV; the windows are relative to efermi)."""
    E = np.asarray(bands["energies"], dtype=float)
    ef = float(bands.get("efermi", 0.0))
    excl = [b - 1 for b in norm["exclude_bands"] if b - 1 < E.shape[1]]
    keep = [i for i in range(E.shape[1]) if i not in excl]
    E = E[:, keep]
    missing = max(0, nb - E.shape[1]) if nb is not None else 0      # bands the nscf adds above the DFT run's
    if missing:
        out.warn("bands.too_few", "num_bands", f"the DFT run has {E.shape[1]} bands (after exclude_bands), "
                 f"num_bands is {nb}: the nscf will compute num_bands bands")
    Eb = E[:, :nb] if nb is not None else E
    w = norm["windows"]
    if not w:
        return
    if "outer" not in w:                                   # projectability alone: checked when the states are chosen
        return
    lo, hi = ef + w["outer"][0], ef + w["outer"][1]
    n_outer = ((Eb >= lo) & (Eb <= hi)).sum(axis=1)
    short = n_outer < nw
    # the bands the nscf adds lie above the DFT run's highest band at each k: where the outer window reaches above
    # that band they may well fall inside it, but how many cannot be known from this run - a warning, not an error
    top = Eb.max(axis=1) if Eb.size else np.full(len(n_outer), -np.inf)
    maybe = short & (missing > 0) & (hi > top) & (n_outer + missing >= nw)
    bad = np.where(short & ~maybe)[0]
    if len(bad):
        out.err("windows.outer_too_few", "windows.outer",
                f"the outer window holds only {int(n_outer[bad].min())} bands at some k-points (k #{int(bad[0]) + 1}); "
                f"it needs at least num_wann = {nw} everywhere: widen it")
    elif maybe.any():
        k = int(np.where(maybe)[0][0])
        out.warn("windows.outer_unverified", "windows.outer",
                 f"the DFT run's bands fill the outer window with only {int(n_outer[maybe].min())} bands at some "
                 f"k-points (k #{k + 1}), num_wann = {nw}; the {missing} band(s) the nscf adds above them should make "
                 "up the rest, but this cannot be checked here - if wannier90.x stops with too few bands in the outer "
                 "window, widen it or raise num_bands")
    if "frozen" in w:
        flo, fhi = ef + w["frozen"][0], ef + w["frozen"][1]
        n_frozen = ((Eb >= flo) & (Eb <= fhi)).sum(axis=1)
        bad = np.where(n_frozen > nw)[0]
        if len(bad):
            out.err("windows.frozen_too_many", "windows.frozen",
                    f"the frozen window holds {int(n_frozen.max())} bands at some k-points (k #{int(bad[0]) + 1}); "
                    f"at most num_wann = {nw}: lower its top")
        else:
            # the bands the nscf adds lie above the run's highest band: where the frozen top is above it they may
            # land inside the frozen window, and enough of them would take it past num_wann - not visible here
            risk = (missing > 0) & (fhi > top) & (n_frozen + missing > nw)
            if risk.any():
                k = int(np.where(risk)[0][0])
                out.warn("windows.frozen_unverified", "windows.frozen",
                         f"the top of the frozen window is above the DFT run's highest band at some k-points "
                         f"(k #{k + 1}): the {missing} band(s) the nscf adds may land inside it, and the frozen window "
                         f"would then hold more than num_wann = {nw} bands (it holds {int(n_frozen[risk].max())} of "
                         "the run's) - wannier90.x stops then; lower the frozen top below the run's highest band, or "
                         "give the DFT run more bands")
        if not (flo <= ef <= fhi):
            out.warn("windows.frozen_no_fermi", "windows.frozen", "the frozen window leaves out the Fermi energy: "
                     "the bands at E_F are not reproduced exactly")
        gap = 0.02                                          # eV: an edge this close to a band cuts through it
        near = np.abs(Eb - fhi).min() if Eb.size else np.inf
        if near < gap:
            out.warn("windows.frozen_cuts_band", "windows.frozen",
                     f"the top of the frozen window is {near * 1000:.0f} meV from a band: move it into a gap "
                     "or a little away, so a band is not cut through")


def suggest_windows(energies, projectability, efermi: float = 0.0, *, frozen_min: float = 0.9,
                    outer_min: float = 0.1, pad: float = 0.1) -> Optional[dict]:
    """Windows from the DFT bands and the projectability of the chosen orbitals (both (nk, nb); eV absolute):
    the outer window spans every band state with projectability above outer_min; the frozen window runs from the
    bottom of the outer window up to just below the lowest state whose projectability drops under frozen_min.
    Returns {"outer": [lo, hi], "frozen": [lo, hi]} relative to efermi, or None when no band carries the orbitals."""
    E = np.asarray(energies, dtype=float)
    P = np.asarray(projectability, dtype=float)
    sel = P > outer_min
    if not sel.any():
        return None
    lo, hi = E[sel].min() - pad, E[sel].max() + pad
    weak = (P < frozen_min) & (E > lo)
    ftop = (E[weak].min() - 0.01) if weak.any() else hi
    ftop = min(ftop, hi)
    out = {"outer": [round(float(lo - efermi), 3), round(float(hi - efermi), 3)]}
    if ftop > lo:
        out["frozen"] = [round(float(lo - efermi), 3), round(float(ftop - efermi), 3)]
    return out
