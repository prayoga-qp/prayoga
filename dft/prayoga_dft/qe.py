# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Quantum ESPRESSO recipes for SKFitter: one small YAML/JSON file describes a material and the calculation; from it come
the three Quantum ESPRESSO inputs (pw.x SCF, pw.x bands along a k-path, projwfc.x) whose results are the files SKFitter
reads (qe_bands.xml, qe_bands.in, qe_scf.out, qe_projwfc_up [+ qe_projwfc_down]).

No Quantum ESPRESSO is needed here: this module reads, checks and writes recipes and inputs only (no Qt, no pymatgen;
numpy, and PyYAML for YAML files). Running the inputs is the job of the QE runner (a later phase).

    recipe = load_recipe("graphene_soc.yaml")              # dict (YAML or JSON)
    issues = check_recipe(recipe, pseudos=library)         # [Issue(level, code, where, message)], errors first
    files = render_inputs(recipe, prefix="job42", outdir="./tmp", pseudo_dir="/srv/pseudo", pseudos=library)
    # -> {"scf.in": ..., "qe_bands.in": ..., "projwfc.in": ...}

The recipe format (version 1) is described in docs/QE_RECIPES.md; ready-made recipes are in the data package
prayoga_dft.qe_recipes (list_templates / load_template). A recipe never names files or folders other than the
pseudopotential file names, which must be plain names in the server's pseudopotential library: prefix, outdir,
pseudo_dir and the calculation type are always set by whoever runs the inputs.

`pseudos` (optional everywhere) maps a pseudopotential file name to what read_upf_info() reports about the file
(element, z_valence, relativistic, pseudo_type, functional, suggested cutoffs, atomic wavefunctions). Without it the
checks that need the files (spin-orbit, projections, number of electrons) are skipped and reported as notes.
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
from dataclasses import dataclass, asdict
from typing import Mapping, Optional, Sequence

import numpy as np
from prayoga_branding.formats import same_format

FORMAT = "prayoga-qe-recipe"
VERSION = 1
BOHR_ANGSTROM = 0.529177210903                # Quantum ESPRESSO 7.x (CODATA 2018)
SKFITTER_FILES = ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up")
INPUT_FILES = ("scf.in", "qe_bands.in", "projwfc.in")
DOS_INPUT_FILES = ("dos_nscf.in", "dos_projwfc.in")      # the optional density of states (recipe field dos)
DOS_FILPDOS = "qe_dos"                                    # projwfc.x's DOS files: qe_dos.pdos_tot, qe_dos.pdos_atm#...
TEMPLATES_PACKAGE = "qe_recipes"

# ------------------------------------------------------------------------------------------------ elements
_ELEMENTS = """H 1.008 He 4.0026 Li 6.94 Be 9.0122 B 10.81 C 12.011 N 14.007 O 15.999 F 18.998 Ne 20.18 Na 22.99
Mg 24.305 Al 26.982 Si 28.085 P 30.974 S 32.06 Cl 35.45 Ar 39.95 K 39.098 Ca 40.078 Sc 44.956 Ti 47.867 V 50.942
Cr 51.996 Mn 54.938 Fe 55.845 Co 58.933 Ni 58.693 Cu 63.546 Zn 65.38 Ga 69.723 Ge 72.63 As 74.922 Se 78.971 Br 79.904
Kr 83.798 Rb 85.468 Sr 87.62 Y 88.906 Zr 91.224 Nb 92.906 Mo 95.95 Tc 98.0 Ru 101.07 Rh 102.91 Pd 106.42 Ag 107.87
Cd 112.41 In 114.82 Sn 118.71 Sb 121.76 Te 127.6 I 126.9 Xe 131.29 Cs 132.91 Ba 137.33 La 138.91 Ce 140.12 Pr 140.91
Nd 144.24 Pm 145.0 Sm 150.36 Eu 151.96 Gd 157.25 Tb 158.93 Dy 162.5 Ho 164.93 Er 167.26 Tm 168.93 Yb 173.05 Lu 174.97
Hf 178.49 Ta 180.95 W 183.84 Re 186.21 Os 190.23 Ir 192.22 Pt 195.08 Au 196.97 Hg 200.59 Tl 204.38 Pb 207.2 Bi 208.98
Po 209.0 At 210.0 Rn 222.0 Fr 223.0 Ra 226.0 Ac 227.0 Th 232.04 Pa 231.04 U 238.03 Np 237.0 Pu 244.0 Am 243.0 Cm 247.0
Bk 247.0 Cf 251.0 Es 252.0 Fm 257.0 Md 258.0 No 259.0 Lr 262.0""".split()
ATOMIC_MASS = {_ELEMENTS[i]: float(_ELEMENTS[i + 1]) for i in range(0, len(_ELEMENTS), 2)}
F_ELEMENTS = set("La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr".split())

# ------------------------------------------------------------------------------------------------ choices
POSITION_UNITS = ("crystal", "alat", "angstrom", "bohr")
PATH_UNITS = ("crystal_b", "tpiba_b")
SPIN_MODES = ("none", "collinear", "noncollinear", "soc")
SMEARINGS = ("gaussian", "mv", "m-v", "marzari-vanderbilt", "cold", "mp", "m-p", "methfessel-paxton",
             "fd", "f-d", "fermi-dirac")
HUBBARD_PROJECTORS = ("atomic", "ortho-atomic", "norm-atomic")
HYBRID_FUNCTIONALS = ("pbe0", "hse", "b3lyp", "gaupbe", "hf", "x3lyp", "scan0", "b3lyp-v1r", "pbe0-d", "gau-pbe")

# spin_texture.pair_tol_meV: degenerate pairs (where symmetry does not decide) within this splitting, spins cancelling
SPIN_PAIR_TOL_MEV = 5.0
# spin_texture.map: a constant-energy spin map instead of the path - a square n x n grid of k-points in the Cartesian
# kx-ky plane through `centre` (crystal coordinates of the reciprocal vectors), `extent` (1/Angstrom, 2 pi included)
# on a side; the bands run computes exactly those points (crystal_b nodes with n = 1), the texture keeps the bands
# within SPIN_MAP_WINDOW_EV of E_F
SPIN_MAP_N = 41
SPIN_MAP_N_RANGE = (5, 101)
SPIN_MAP_EXTENT = 0.4
SPIN_MAP_EXTENT_MAX = 3.0
SPIN_MAP_WINDOW_EV = 3.0

# bands.diagonalization: pw.x's diagonalization for the bands and DOS runs only (the SCF keeps extra's or Davidson)
BANDS_DIAGONALIZATION = ("david", "cg", "ppcg", "paro", "rmm-davidson")

# expert settings a recipe may add to the namelists ("extra"); everything else (files, folders, the calculation,
# the cell, the spin set-up, nbnd, ...) comes from the recipe's own fields or from whoever runs it
EXTRA_KEYS = {
    "control": {"tstress", "tprnfor", "tefield", "dipfield", "disk_io", "gate"},
    "system": {"input_dft", "tot_charge", "tot_magnetization", "nosym", "noinv", "nosym_evc", "force_symmorphic",
               "use_all_frac", "assume_isolated", "vdw_corr", "london_s6", "london_rcut", "edir", "emaxpos",
               "eopreg", "eamp", "nr1", "nr2", "nr3", "nr1s", "nr2s", "nr3s",
               # a gate electrode in a slab (with tefield / dipfield): the charged plate and its blocking potential
               # (gate itself is a &CONTROL keyword of pw.x; given here it is moved there)
               "gate", "zgate", "block", "block_1", "block_2", "block_height"},
    "electrons": {"mixing_mode", "mixing_ndim", "electron_maxstep", "diagonalization", "startingwfc", "startingpot",
                  "diago_david_ndim", "diago_thr_init",
                  "tqr"},      # real-space augmentation charges (PAW / ultrasoft): no dense-grid array per atom
}
# keywords a recipe may give in the "wrong" namelist, and the namelist pw.x reads them from
EXTRA_MOVE = {("system", "gate"): "control"}
_SAFE_TEXT = re.compile(r"^[A-Za-z0-9_.+\-]{1,40}$")
_SAFE_PSEUDO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+\-]{0,127}\.(upf|UPF|Upf)$")
_SAFE_PREFIX = re.compile(r"^[A-Za-z0-9_\-]{1,40}$")
_SPECIES_LABEL = re.compile(r"^([A-Z][a-z]?)([0-9_\-][A-Za-z0-9]?)?$")
_HUBBARD_MANIFOLD = re.compile(r"^([A-Za-z0-9_\-]+)-([1-7])([spdf])$")

# QE's latgen: celldm entries each Bravais lattice needs
IBRAV_CELLDM = {1: (1,), 2: (1,), 3: (1,), -3: (1,), 4: (1, 3), 5: (1, 4), -5: (1, 4), 6: (1, 3), 7: (1, 3),
                8: (1, 2, 3), 9: (1, 2, 3), -9: (1, 2, 3), 91: (1, 2, 3), 10: (1, 2, 3), 11: (1, 2, 3),
                12: (1, 2, 3, 4), -12: (1, 2, 3, 5), 13: (1, 2, 3, 4), -13: (1, 2, 3, 5), 14: (1, 2, 3, 4, 5, 6)}

# defaults that a recipe may leave out
DEFAULTS = {
    "occupations": {"kind": "smearing", "smearing": "mv", "degauss": 0.01},
    "electrons": {"conv_thr": 1e-9, "mixing_beta": 0.3, "diago_full_acc": False},
    "projwfc": {"deltae": 0.05, "lsym": False},
    "dos": {"kspacing": 0.1, "degauss": 0.01, "deltae": 0.02},    # 1/Angstrom, Ry, eV
    "kspacing": 0.2,           # 1/Angstrom (with the 2 pi): the default SCF k-mesh
    "relax": {"forc_conv_thr": 1e-3, "etot_conv_thr": 1e-4, "nstep": 50},     # Ry/bohr, Ry, BFGS steps
}
RELAX_INPUT = "relax.in"           # the optional relaxation (recipe field relax): pw.x 'relax' before the SCF
RELAX_MAX_STEPS = 300
# relax.cell: a variable-cell relaxation (pw.x 'vc-relax', BFGS on the atoms and the cell) instead of 'relax'
CELL_DOFREE = ("all", "ibrav", "a", "b", "c", "fixa", "fixb", "fixc", "x", "y", "z", "xy", "xz", "yz", "xyz",
               "shape", "volume", "2Dxy", "2Dshape", "epitaxial_ab", "epitaxial_ac", "epitaxial_bc")
CELL_DEFAULTS = {"cell_dofree": "all", "press": 0.0, "press_conv_thr": 0.5, "cell_factor": 2.0}
PULAY_FACTOR = 1.3                  # a cell relaxation wants ecutwfc about this x the files' suggested (Pulay stress)
CELL_CONV_THR = 1e-10               # SCF conv_thr (Ry, per atom) for converged stresses
DEFECT_MAX_BYTES = 20_000          # the informative defect field (prayoga_dft.qe_defects) as JSON
STARTING_CHARGE_TOL = 1e-3         # e: a file whose atomic charge differs from its valence by more gets a correction
STARTING_CHARGE_MODES = ("auto", "off")
# the SCF convergence ladder (`convergence`, 1.0.x): accept a looser level when pw.x's SCF reaches a noise floor
LADDER_KEYS = ("max_iterations", "accept", "stall")
LADDER_DEFAULTS = {"max_iterations": 300, "stall": {"iterations": 40, "factor": 10.0}}
LADDER_LOOSEST = 1e-4              # Ry: no accept level looser than this
LADDER_WARN = 1e-6                 # Ry: a looser level warns when bands or a DOS follow (energies near E_F may move)
LADDER_MAX_ITERATIONS = (10, 2000)
SURFACE_MAX_BYTES = 40_000         # the informative surface field (prayoga_dft.qe_surfaces) as JSON
# accuracy presets (prayoga_dft.qe_library.apply_protocol applies one to a recipe): which library kind of the server's
# (SSSP efficiency / precision), which cutoff level of the library (a level it does not have: the normal cutoffs x
# cutoff_scale), the SCF k-spacing, smearing width and SCF accuracy
PROTOCOLS = {
    "fast": {"label": "Fast", "accuracy": "efficiency", "cutoffs": "low", "cutoff_scale": 1.0, "kspacing": 0.3,
             "degauss": 0.02, "conv_thr": 1e-8,
             "about": "a first look: the library's low cutoffs, k-mesh 0.3 1/Angstrom, looser SCF"},
    "balanced": {"label": "Balanced", "accuracy": "efficiency", "cutoffs": "normal", "cutoff_scale": 1.0,
                 "kspacing": 0.2, "degauss": 0.01, "conv_thr": 1e-9,
                 "about": "band structures for fitting: the library's normal cutoffs, k-mesh 0.2 1/Angstrom"},
    "precise": {"label": "Precise", "accuracy": "precision", "cutoffs": "high", "cutoff_scale": 1.2,
                "kspacing": 0.15, "degauss": 0.01, "conv_thr": 1e-10,
                "about": "careful results: the library's high cutoffs (SSSP: precision, +20 %), k-mesh 0.15 1/Angstrom, "
                         "tight SCF"},
}
LIMIT_NAMES = ("max_atoms", "max_species", "max_ecutwfc", "max_ecutrho", "max_kpoints_scf", "max_kpoints_bands",
               "max_bands")


# ================================================================================================ issues
@dataclass
class Issue:
    level: str               # "error" (cannot run) | "warning" (runs, but check) | "note" (information)
    code: str                # stable identifier, e.g. "pseudo.not_relativistic"
    where: str               # field of the recipe, e.g. "species.C.pseudo"
    message: str

    def to_dict(self) -> dict:
        return asdict(self)


_LEVEL_ORDER = {"error": 0, "warning": 1, "note": 2}


class RecipeError(ValueError):
    """The recipe has errors; .issues lists them all."""

    def __init__(self, issues):
        self.issues = [i for i in issues if i.level == "error"] or list(issues)
        super().__init__("; ".join(f"{i.where}: {i.message}" for i in self.issues[:5])
                         + (f" (+{len(self.issues) - 5} more)" if len(self.issues) > 5 else ""))


def errors(issues) -> list:
    return [i for i in issues if i.level == "error"]


class _Collector(list):
    def add(self, level, code, where, message):
        self.append(Issue(level, code, where, message))

    def err(self, code, where, message):
        self.add("error", code, where, message)

    def warn(self, code, where, message):
        self.add("warning", code, where, message)

    def note(self, code, where, message):
        self.add("note", code, where, message)


# ================================================================================================ reading / writing
def load_recipe(source, fmt: Optional[str] = None) -> dict:
    """A recipe from a file path, a YAML/JSON string or an already-parsed dict (copied). fmt: 'yaml' | 'json' | None
    (from the file extension, else JSON when the text starts with '{', else YAML)."""
    if isinstance(source, Mapping):
        return copy.deepcopy(dict(source))
    text = str(source)
    if fmt is None and "\n" not in text and len(text) < 4096 and os.path.isfile(text):
        ext = os.path.splitext(text)[1].lower()
        fmt = "json" if ext == ".json" else ("yaml" if ext in (".yaml", ".yml") else None)
        with open(text, "r", encoding="utf-8") as fh:
            text = fh.read()
    if fmt is None:
        fmt = "json" if text.lstrip().startswith("{") else "yaml"
    if fmt == "json":
        data = json.loads(text)
    else:
        try:
            import yaml
        except ImportError as exc:                          # pragma: no cover - PyYAML is a dependency
            raise ValueError("reading YAML recipes needs PyYAML (pip install pyyaml); JSON works without it") from exc
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise ValueError(f"the recipe is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("a recipe is a mapping (YAML keys / a JSON object) at the top level")
    return data


def dump_recipe(recipe: Mapping, fmt: str = "yaml") -> str:
    """The recipe as YAML (block style, keys in the recipe's order) or JSON."""
    data = _plain(recipe)
    if fmt == "json":
        return json.dumps(data, indent=2) + "\n"
    import yaml

    class _Dumper(yaml.SafeDumper):
        pass

    def _list(dumper, value):                           # short lists of numbers (vectors, atoms, k-points) on one line
        flow = len(value) <= 6 and all(isinstance(v, (int, float, str)) and not isinstance(v, bool) or v is None
                                       for v in value)
        return dumper.represent_sequence("tag:yaml.org,2002:seq", value, flow_style=flow)

    _Dumper.add_representer(list, _list)
    return yaml.dump(data, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=120)


def _plain(obj):
    if isinstance(obj, Mapping):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_plain(v) for v in obj]
    if isinstance(obj, np.generic):
        return obj.item()
    return obj


# ================================================================================================ templates
def templates_dir() -> str:
    """The folder of the ready-made recipes (data package prayoga_dft.qe_recipes, next to this module)."""
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(here, TEMPLATES_PACKAGE)


def list_templates() -> list:
    """[{id, name, description, file}] of the ready-made recipes, sorted by id."""
    out = []
    folder = templates_dir()
    if not os.path.isdir(folder):
        return out
    for fn in sorted(os.listdir(folder)):
        if fn.endswith((".yaml", ".yml", ".json")):
            r = load_recipe(os.path.join(folder, fn))
            out.append({"id": os.path.splitext(fn)[0], "name": r.get("name", fn), "description": r.get("description", ""),
                        "file": fn})
    return out


def load_template(template_id: str) -> dict:
    if not re.match(r"^[A-Za-z0-9_\-]+$", template_id or ""):
        raise KeyError(template_id)
    for ext in (".yaml", ".yml", ".json"):
        path = os.path.join(templates_dir(), template_id + ext)
        if os.path.isfile(path):
            return load_recipe(path)
    raise KeyError(template_id)


# ================================================================================================ helpers
def _num(value, where, out: _Collector, *, integer=False, positive=False, allow_none=False, code="value.number"):
    """A number from the recipe (YAML may give '1e-10' or '1.0d-10' as text). None + error when it is not one."""
    if value is None:
        if not allow_none:
            out.err(code, where, "missing")
        return None
    if isinstance(value, bool):
        out.err(code, where, f"expected a number, got {value!r}")
        return None
    if isinstance(value, str):
        try:
            value = float(value.strip().replace("D", "e").replace("d", "e"))
        except ValueError:
            out.err(code, where, f"expected a number, got {value!r}")
            return None
    if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        out.err(code, where, f"expected a number, got {value!r}")
        return None
    if integer:
        if float(value) != int(value):
            out.err(code, where, f"expected a whole number, got {value!r}")
            return None
        value = int(value)
    if positive and value <= 0:
        out.err(code, where, f"must be greater than 0 (got {value})")
        return None
    return value


def _bool(value, where, out: _Collector, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in (".true.", "true", "yes", "t", ".false.", "false", "no", "f"):
        return value.strip().lower() in (".true.", "true", "yes", "t")
    out.err("value.bool", where, f"expected true or false, got {value!r}")
    return default


def element_of(label: str) -> Optional[str]:
    """'Fe1' -> 'Fe', 'C' -> 'C', 'Ce_a' -> 'Ce'; None when the label does not start with an element symbol."""
    m = _SPECIES_LABEL.match(label or "")
    if not m:
        return None
    return m.group(1) if m.group(1) in ATOMIC_MASS else None


def _fortran(value) -> str:
    """A namelist value: .true./.false., integers, reals (Fortran 'd' exponent when small or large), 'text'."""
    if isinstance(value, bool):
        return ".true." if value else ".false."
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    if isinstance(value, (float, np.floating)):
        x = float(value)
        if x != 0.0 and (abs(x) < 1e-3 or abs(x) >= 1e7):
            # the shortest digits that read back as the same double (10 fixed digits lost the 11th-17th: issue 39)
            mant, exp = np.format_float_scientific(x, unique=True, trim="0").split("e")
            if mant.endswith("."):
                mant += "0"
            return f"{mant}d{int(exp)}"
        return repr(x)
    return "'" + str(value).replace("'", "") + "'"


def _coord(x: float) -> str:
    return f"{float(x):.12f}"


# ================================================================================================ normalising
def normalize(recipe: Mapping) -> tuple:
    """(normalised recipe, issues): every field in one fixed shape with the defaults filled in. Problems of form
    (missing fields, wrong types, unknown names) are errors here; check_recipe adds the physics."""
    out = _Collector()
    r = load_recipe(recipe)
    n: dict = {}
    fmt = r.get("format", FORMAT)
    if not same_format(fmt, FORMAT):                  # prayog- or prayoga- (issue 38, step 1)
        out.err("format", "format", f"not a PRAYOGA QE recipe (format {fmt!r}, expected {FORMAT!r})")
    ver = r.get("version", VERSION)
    if ver != VERSION:
        out.err("format.version", "version", f"recipe version {ver!r} is not supported (this program reads {VERSION})")
    known = {"format", "version", "name", "description", "protocol", "structure", "species", "spin", "hubbard",
             "cutoffs", "occupations", "electrons", "scf", "bands", "projwfc", "dos", "relax", "defect", "surface",
             "spin_texture", "phonons", "starting_charge", "convergence", "extra"}
    for k in r:
        if k not in known:
            out.err("unknown_field", str(k), f"unknown field {k!r} (fields: {', '.join(sorted(known))})")
    n["format"], n["version"] = FORMAT, VERSION
    n["name"] = str(r.get("name") or "").strip() or "Untitled material"
    n["description"] = str(r.get("description") or "").strip()
    # how the recipe was made (informative): {name: fast | balanced | precise, library: a source's name}
    prot = r.get("protocol")
    n["protocol"] = None
    if prot is not None:
        if not isinstance(prot, Mapping) or set(prot) - {"name", "library"}:
            out.err("protocol", "protocol", "protocol is {name: fast | balanced | precise, library: <name>}")
        elif prot.get("name") is not None and prot.get("name") not in PROTOCOLS:
            out.err("protocol.name", "protocol.name", f"protocol is one of {', '.join(PROTOCOLS)}")
        else:
            n["protocol"] = {"name": prot.get("name"), "library": str(prot["library"])[:120]
                             if prot.get("library") else None}

    # ---------------------------------------------------------------------------------- species
    species = []
    raw_species = r.get("species")
    if isinstance(raw_species, Mapping):
        items = [dict(v or {}, label=str(k)) if isinstance(v, Mapping) or v is None else {"label": str(k), "pseudo": v}
                 for k, v in raw_species.items()]
    elif isinstance(raw_species, list):
        items = [dict(v) if isinstance(v, Mapping) else {"label": v} for v in raw_species]
    else:
        items = []
        out.err("species.missing", "species", "no species: list each element with its pseudopotential file")
    seen = set()
    for sp in items:
        label = str(sp.get("label") or "").strip()
        where = f"species.{label or '?'}"
        el = element_of(label)
        if not label or not _SPECIES_LABEL.match(label):
            out.err("species.label", where, f"species name {label!r}: an element symbol, optionally followed by one "
                    "digit/letter tag of at most 3 characters in all (C, Fe1, Mn_)")
        elif el is None:
            out.err("species.element", where, f"{label!r} does not start with a chemical element symbol")
        if sp.get("element") and el and str(sp["element"]) != el:
            out.err("species.element", where, f"element {sp['element']!r} does not match the name {label!r}")
        if label in seen:
            out.err("species.duplicate", where, f"species {label!r} is listed twice")
        seen.add(label)
        for k in sp:
            if k not in ("label", "element", "mass", "pseudo", "starting_magnetization", "angle1", "angle2",
                         "starting_charge"):
                out.err("species.unknown_field", f"{where}.{k}", f"unknown species field {k!r}")
        pseudo = sp.get("pseudo")
        if not pseudo:
            out.err("species.pseudo", f"{where}.pseudo", "no pseudopotential file")
        elif not isinstance(pseudo, str) or not _SAFE_PSEUDO.match(pseudo):
            out.err("species.pseudo", f"{where}.pseudo", f"{pseudo!r} is not a plain pseudopotential file name "
                    "(letters, digits, . _ - + and ending in .upf; no folders)")
        mass = _num(sp.get("mass"), f"{where}.mass", out, positive=True, allow_none=True)
        if mass is None and el:
            mass = ATOMIC_MASS[el]
        mag = _num(sp.get("starting_magnetization"), f"{where}.starting_magnetization", out, allow_none=True)
        if mag is not None and not -1.0 <= mag <= 1.0:
            out.err("species.magnetization", f"{where}.starting_magnetization",
                    f"starting_magnetization is a fraction between -1 and 1 (got {mag})")
        sc = sp.get("starting_charge", "auto")
        if isinstance(sc, str) and sc.lower() in STARTING_CHARGE_MODES:
            sc = sc.lower()
        elif sc is not False:
            sc = _num(sc, f"{where}.starting_charge", out, code="species.starting_charge")
        else:
            sc = "off"
        species.append({"label": label, "element": el, "mass": mass, "pseudo": pseudo,
                        "starting_magnetization": mag, "starting_charge": sc,
                        "angle1": _num(sp.get("angle1"), f"{where}.angle1", out, allow_none=True),
                        "angle2": _num(sp.get("angle2"), f"{where}.angle2", out, allow_none=True)})
    n["species"] = species
    mode = r.get("starting_charge", "auto")
    if mode is False:
        mode = "off"
    if not isinstance(mode, str) or mode.lower() not in STARTING_CHARGE_MODES:
        out.err("starting_charge", "starting_charge", "starting_charge: auto (each species' atomic charge made its "
                                                      "valence where its file holds less or more) or off")
        mode = "auto"
    n["starting_charge"] = mode.lower()
    labels = [s["label"] for s in species]

    # ---------------------------------------------------------------------------------- structure
    st = r.get("structure")
    if not isinstance(st, Mapping):
        out.err("structure.missing", "structure", "no structure (lattice, positions, atoms)")
        st = {}
    lat = st.get("lattice")
    n_lat = {"ibrav": None, "style": None, "celldm": {}, "abc": {}, "vectors": None}
    if not isinstance(lat, Mapping):
        out.err("lattice.missing", "structure.lattice", "no lattice")
        lat = {}
    for k in lat:
        if k not in ("ibrav", "celldm", "a", "b", "c", "cosab", "cosac", "cosbc", "vectors"):
            out.err("lattice.unknown_field", f"structure.lattice.{k}", f"unknown lattice field {k!r}")
    ibrav = _num(lat.get("ibrav", 0 if "vectors" in lat else None), "structure.lattice.ibrav", out, integer=True,
                 code="lattice.ibrav")
    n_lat["ibrav"] = ibrav
    has_celldm = bool(lat.get("celldm"))
    has_abc = any(k in lat for k in ("a", "b", "c", "cosab", "cosac", "cosbc"))
    if ibrav == 0:
        vec = lat.get("vectors")
        ok = isinstance(vec, list) and len(vec) == 3 and all(isinstance(v, list) and len(v) == 3 for v in vec)
        if not ok:
            out.err("lattice.vectors", "structure.lattice.vectors", "ibrav 0 needs vectors: three [x, y, z] in Angstrom")
        else:
            vv = [[_num(x, "structure.lattice.vectors", out) for x in v] for v in vec]
            if all(x is not None for v in vv for x in v):
                n_lat["vectors"] = vv
                if abs(np.linalg.det(np.array(vv, float))) < 1e-6:
                    out.err("lattice.vectors", "structure.lattice.vectors", "the three vectors are not independent")
                else:
                    near = nearly_bravais(vv)
                    if near:
                        out.warn("lattice.nearly_ibrav", "structure.lattice.vectors", near)
        n_lat["style"] = "vectors"
        if has_celldm or has_abc:
            out.err("lattice.mixed", "structure.lattice", "with vectors (ibrav 0) give no celldm / a, b, c")
    elif ibrav is not None:
        if ibrav not in IBRAV_CELLDM:
            out.err("lattice.ibrav", "structure.lattice.ibrav",
                    f"ibrav {ibrav} is not a Quantum ESPRESSO Bravais lattice (0, {', '.join(map(str, IBRAV_CELLDM))})")
        elif has_celldm and has_abc:
            out.err("lattice.mixed", "structure.lattice", "give either celldm or a, b, c (+ cos..), not both")
        elif has_celldm:
            cd = lat.get("celldm")
            if not isinstance(cd, Mapping):
                out.err("lattice.celldm", "structure.lattice.celldm", "celldm is a mapping {1: a in bohr, 3: c/a, ...}")
            else:
                for k, v in cd.items():
                    try:
                        i = int(k)
                    except (TypeError, ValueError):
                        i = 0
                    if not 1 <= i <= 6:
                        out.err("lattice.celldm", f"structure.lattice.celldm.{k}", "celldm entries are 1 ... 6")
                        continue
                    x = _num(v, f"structure.lattice.celldm.{i}", out)
                    if x is not None:
                        n_lat["celldm"][i] = x
                need = [i for i in IBRAV_CELLDM[ibrav] if i not in n_lat["celldm"]]
                if need:
                    out.err("lattice.missing_parameter", "structure.lattice.celldm",
                            f"ibrav {ibrav} needs celldm({'), celldm('.join(map(str, need))})")
            n_lat["style"] = "celldm"
        else:
            for k in ("a", "b", "c", "cosab", "cosac", "cosbc"):
                if k in lat:
                    x = _num(lat[k], f"structure.lattice.{k}", out, positive=k in ("a", "b", "c"))
                    if x is not None:
                        n_lat["abc"][k] = x
            need = [k for k in _abc_needed(ibrav) if k not in n_lat["abc"]]
            if need:
                out.err("lattice.missing_parameter", "structure.lattice",
                        f"ibrav {ibrav} needs {', '.join(need)} (lengths in Angstrom)")
            n_lat["style"] = "abc"
    if ibrav is not None and ibrav != 0 and lat.get("vectors") is not None:
        out.err("lattice.mixed", "structure.lattice.vectors", "vectors are only for ibrav 0")
    for k in ("cosab", "cosac", "cosbc"):
        if k in n_lat["abc"] and not -1 < n_lat["abc"][k] < 1:
            out.err("lattice.angle", f"structure.lattice.{k}", "a cosine between -1 and 1")
    units = str(st.get("positions", "crystal")).lower().strip("{}() ")
    if units not in POSITION_UNITS:
        out.err("positions.units", "structure.positions", f"positions in {', '.join(POSITION_UNITS)} (got {units!r})")
    atoms = []
    raw_atoms = st.get("atoms")
    if not isinstance(raw_atoms, list) or not raw_atoms:
        out.err("atoms.missing", "structure.atoms", "no atoms: list them as [species, x, y, z]")
        raw_atoms = []
    for i, a in enumerate(raw_atoms, 1):
        where = f"structure.atoms.{i}"
        if isinstance(a, Mapping):
            lab, pos = a.get("species"), a.get("position")
        elif isinstance(a, list) and len(a) == 4:
            lab, pos = a[0], a[1:]
        else:
            out.err("atoms.format", where, f"an atom is [species, x, y, z] (got {a!r})")
            continue
        lab = str(lab)
        if lab not in labels:
            out.err("atoms.species", where, f"species {lab!r} is not in the species list ({', '.join(labels) or '-'})")
        if not isinstance(pos, list) or len(pos) != 3:
            out.err("atoms.format", where, "a position is three numbers")
            continue
        xyz = [_num(x, where, out) for x in pos]
        if None not in xyz:
            atoms.append({"species": lab, "position": xyz})
    n["structure"] = {"lattice": n_lat, "positions": units, "atoms": atoms}
    used = {a["species"] for a in atoms}
    for s in species:
        if s["label"] and s["label"] not in used and raw_atoms:
            out.err("species.unused", f"species.{s['label']}", f"species {s['label']!r} has no atoms")

    # ---------------------------------------------------------------------------------- spin, Hubbard
    spin = str(r.get("spin", "none")).lower()
    if spin in ("false", "no", "off"):
        spin = "none"
    if spin not in SPIN_MODES:
        out.err("spin", "spin", f"spin is one of {', '.join(SPIN_MODES)} (got {spin!r})")
    n["spin"] = spin
    hub = r.get("hubbard")
    n["hubbard"] = None
    if hub:
        if not isinstance(hub, Mapping) or not isinstance(hub.get("u", {}), Mapping) or not (
                hub.get("u") or hub.get("v")):
            out.err("hubbard.format", "hubbard", "hubbard is {projector: ortho-atomic, u: {Ce-4f: 4.5}, v: [...]}")
        else:
            for k in sorted(set(hub) - {"projector", "u", "v", "source"}):
                out.err("hubbard.unknown_field", f"hubbard.{k}", f"unknown field {k!r} (projector, u, v, source)")
            proj = str(hub.get("projector", "ortho-atomic")).lower()
            if proj not in HUBBARD_PROJECTORS:
                out.err("hubbard.projector", "hubbard.projector", f"projector is one of {', '.join(HUBBARD_PROJECTORS)}")
            u = {}
            for k, v in (hub.get("u") or {}).items():
                m = _HUBBARD_MANIFOLD.match(str(k))
                where = f"hubbard.u.{k}"
                if not m:
                    out.err("hubbard.manifold", where, f"{k!r}: a manifold is <species>-<n><l>, e.g. Ce-4f, Mn-3d")
                    continue
                if m.group(1) not in labels:
                    out.err("hubbard.manifold", where, f"species {m.group(1)!r} is not in the species list")
                x = _num(v, where, out)
                if x is not None:
                    if x < 0:
                        out.err("hubbard.value", where, "U is not negative")
                    u[str(k)] = x
            n["hubbard"] = {"projector": proj, "u": u}
            vr = _hubbard_v_rules(hub.get("v"), labels, out)
            if vr:
                n["hubbard"]["v"] = vr
            if hub.get("source") not in (None, ""):
                n["hubbard"]["source"] = str(hub["source"])

    # ---------------------------------------------------------------------------------- cutoffs, occupations
    cut = r.get("cutoffs") or {}
    if not isinstance(cut, Mapping):
        out.err("cutoffs.format", "cutoffs", "cutoffs is {ecutwfc: Ry, ecutrho: Ry}")
        cut = {}
    ew = _num(cut.get("ecutwfc"), "cutoffs.ecutwfc", out, positive=True, code="cutoffs.ecutwfc")
    er = _num(cut.get("ecutrho"), "cutoffs.ecutrho", out, positive=True, allow_none=True)
    n["cutoffs"] = {"ecutwfc": ew, "ecutrho": er}

    occ = dict(DEFAULTS["occupations"])
    occ_in = r.get("occupations") or {}
    if isinstance(occ_in, str):
        occ_in = {"kind": occ_in}
    occ.update({k: v for k, v in occ_in.items()})
    kind = str(occ.get("kind")).lower()
    if kind not in ("smearing", "fixed"):
        out.err("occupations.kind", "occupations.kind", "occupations: smearing (metals, small gaps) or fixed (insulators)")
    smear = str(occ.get("smearing", "mv")).lower()
    if kind == "smearing" and smear not in SMEARINGS:
        out.err("occupations.smearing", "occupations.smearing", f"smearing is one of {', '.join(SMEARINGS)}")
    deg = _num(occ.get("degauss"), "occupations.degauss", out, positive=True) if kind == "smearing" else None
    n["occupations"] = {"kind": kind, "smearing": smear if kind == "smearing" else None, "degauss": deg}

    el_in = r.get("electrons") or {}
    n["electrons"] = {"conv_thr": _num(el_in.get("conv_thr", DEFAULTS["electrons"]["conv_thr"]), "electrons.conv_thr",
                                       out, positive=True),
                      "mixing_beta": _num(el_in.get("mixing_beta", DEFAULTS["electrons"]["mixing_beta"]),
                                          "electrons.mixing_beta", out, positive=True),
                      "diago_full_acc": _bool(el_in.get("diago_full_acc"), "electrons.diago_full_acc", out)}
    for k in el_in:
        if k not in n["electrons"]:
            out.err("electrons.unknown_field", f"electrons.{k}", f"unknown field {k!r} (expert settings go in extra)")

    # ---------------------------------------------------------------------------------- scf
    scf = r.get("scf") or {}
    kmesh = scf.get("kmesh")
    if kmesh is not None:
        if not isinstance(kmesh, list) or len(kmesh) != 3:
            out.err("scf.kmesh", "scf.kmesh", "kmesh is three whole numbers, e.g. [12, 12, 12]")
            kmesh = None
        else:
            kmesh = [_num(x, "scf.kmesh", out, integer=True, positive=True, code="scf.kmesh") for x in kmesh]
            kmesh = None if None in kmesh else kmesh
    kshift = scf.get("kshift", [0, 0, 0])
    if not isinstance(kshift, list) or len(kshift) != 3 or any(x not in (0, 1) for x in kshift):
        out.err("scf.kshift", "scf.kshift", "kshift is three numbers, each 0 or 1")
        kshift = [0, 0, 0]
    n["scf"] = {"kmesh": kmesh, "kshift": [int(x) for x in kshift],
                "nbnd": _num(scf.get("nbnd"), "scf.nbnd", out, integer=True, positive=True, allow_none=True),
                "conv_thr": _num(scf.get("conv_thr"), "scf.conv_thr", out, positive=True, allow_none=True),
                "diago_full_acc": None if scf.get("diago_full_acc") is None
                else _bool(scf.get("diago_full_acc"), "scf.diago_full_acc", out),
                "kspacing": _num(scf.get("kspacing", DEFAULTS["kspacing"]), "scf.kspacing", out, positive=True)}
    for k in scf:
        if k not in n["scf"]:
            out.err("scf.unknown_field", f"scf.{k}", f"unknown field {k!r}")

    # ---------------------------------------------------------------------------------- bands
    bands = r.get("bands") or {}
    nb = bands.get("nbnd", "auto")
    nb = None if nb in (None, "auto") else _num(nb, "bands.nbnd", out, integer=True, positive=True)
    path = bands.get("path")
    n_path = {"units": None, "points": []}
    st_raw = r.get("spin_texture")
    if isinstance(st_raw, Mapping) and st_raw.get("map") is not None:
        path = None                          # a spin map: its grid is the bands run's k-points (made below)
        n_path = {"units": "crystal_b", "points": []}
    elif not isinstance(path, Mapping):
        out.err("path.missing", "bands.path", "no k-path: bands.path {units: crystal_b, points: [[kx, ky, kz, n, label], ...]}")
    else:
        pu = str(path.get("units", "crystal_b")).lower()
        if pu not in PATH_UNITS:
            out.err("path.units", "bands.path.units", f"path units are {' or '.join(PATH_UNITS)} (a path through nodes)")
        n_path["units"] = pu
        pts = path.get("points")
        if not isinstance(pts, list) or len(pts) < 2:
            out.err("path.points", "bands.path.points", "a path needs at least two points")
            pts = []
        for i, p in enumerate(pts, 1):
            where = f"bands.path.points.{i}"
            if isinstance(p, Mapping):
                k, cnt, lab = p.get("k"), p.get("n", 1), p.get("label", "")
            elif isinstance(p, list) and len(p) in (4, 5):
                k, cnt, lab = p[:3], p[3], (p[4] if len(p) == 5 else "")
            else:
                out.err("path.format", where, f"a path point is [kx, ky, kz, n, label] (got {p!r})")
                continue
            kk = [_num(x, where, out) for x in (k or [])] if isinstance(k, list) and len(k) == 3 else None
            if kk is None:
                out.err("path.format", where, "a path point has three coordinates")
                continue
            c = _num(cnt, where, out, integer=True, positive=True, code="path.count")
            lab = "" if lab is None else str(lab).strip()
            if lab and not re.match(r"^[A-Za-z0-9_'\\$^{}|.,+\-Γ]{1,16}$", lab):
                out.err("path.label", where, f"label {lab!r}: up to 16 letters/digits (G, K, K', M, X1, ...)")
            if None not in kk and c is not None:
                n_path["points"].append({"k": kk, "n": c, "label": lab})
    n["bands"] = {"nbnd": nb, "path": n_path,
                  "conv_thr": _num(bands.get("conv_thr"), "bands.conv_thr", out, positive=True, allow_none=True),
                  "diago_full_acc": None if bands.get("diago_full_acc") is None
                  else _bool(bands.get("diago_full_acc"), "bands.diago_full_acc", out),
                  "diagonalization": None}
    diag = bands.get("diagonalization")
    if diag is not None:                     # the bands (and DOS) runs only: the SCF keeps its own (Davidson)
        if str(diag).lower() not in BANDS_DIAGONALIZATION:
            out.err("bands.diagonalization", "bands.diagonalization",
                    f"diagonalization {diag!r}: one of {', '.join(BANDS_DIAGONALIZATION)}")
        else:
            n["bands"]["diagonalization"] = str(diag).lower()
    for k in bands:
        if k not in n["bands"]:
            out.err("bands.unknown_field", f"bands.{k}", f"unknown field {k!r}")

    pw = dict(DEFAULTS["projwfc"])
    pw_in = r.get("projwfc") or {}
    for k in pw_in:
        if k.lower() not in pw:
            out.err("projwfc.unknown_field", f"projwfc.{k}", f"unknown field {k!r} (deltae, lsym)")
    pw.update({k.lower(): v for k, v in pw_in.items()})
    n["projwfc"] = {"deltae": _num(pw["deltae"], "projwfc.deltae", out, positive=True),
                    "lsym": _bool(pw["lsym"], "projwfc.lsym", out)}

    # ---------------------------------------------------------------------------------- spin texture (optional)
    # bands.x with lsigma(1:3) after the bands run: <sigma_x,y,z> of every state along the path (non-collinear spins)
    st = r.get("spin_texture")
    n["spin_texture"] = None
    if st is True or st == {}:
        st = {}
    if st not in (None, False):
        if not isinstance(st, Mapping):
            out.err("spin_texture.format", "spin_texture", "spin_texture is true, or {pair_tol_meV: meV}")
        else:
            for k in st:
                if k not in ("pair_tol_meV", "map"):
                    out.err("spin_texture.unknown_field", f"spin_texture.{k}", f"unknown field {k!r} (pair_tol_meV, map)")
            tol = _num(st.get("pair_tol_meV", SPIN_PAIR_TOL_MEV), "spin_texture.pair_tol_meV", out, positive=True)
            n["spin_texture"] = {"pair_tol_meV": tol, "map": _spin_map(st.get("map"), out)}
            if n.get("spin") not in ("soc", "noncollinear"):
                out.err("spin_texture.spin", "spin_texture", "the spin texture (bands.x lsigma) needs non-collinear "
                        "spins: spin soc or noncollinear (a collinear run's bands are spin up or down)")

    # ---------------------------------------------------------------------------------- dos (optional)
    # a density of states on a uniform k-mesh: pw.x nscf, then projwfc.x (total and projected DOS)
    dos = r.get("dos")
    n["dos"] = None
    if dos is True or dos == {}:
        dos = {}
    if dos not in (None, False):
        if not isinstance(dos, Mapping):
            out.err("dos.format", "dos", "dos is {kspacing: 1/Angstrom | kmesh: [n1, n2, n3], degauss: Ry, deltae: eV}"
                    " (or true for the defaults)")
        else:
            for k in dos:
                if k not in ("kspacing", "kmesh", "degauss", "deltae"):
                    out.err("dos.unknown_field", f"dos.{k}", f"unknown field {k!r} (kspacing, kmesh, degauss, deltae)")
            dkm = dos.get("kmesh")
            if dkm is not None:
                if not isinstance(dkm, list) or len(dkm) != 3:
                    out.err("dos.kmesh", "dos.kmesh", "kmesh is three whole numbers, e.g. [24, 24, 24]")
                    dkm = None
                else:
                    dkm = [_num(x, "dos.kmesh", out, integer=True, positive=True, code="dos.kmesh") for x in dkm]
                    dkm = None if None in dkm else dkm
            d = DEFAULTS["dos"]
            n["dos"] = {"kmesh": dkm,
                        "kspacing": _num(dos.get("kspacing", d["kspacing"]), "dos.kspacing", out, positive=True),
                        "degauss": _num(dos.get("degauss", d["degauss"]), "dos.degauss", out, positive=True),
                        "deltae": _num(dos.get("deltae", d["deltae"]), "dos.deltae", out, positive=True)}

    # ---------------------------------------------------------------------------------- relax (optional)
    # pw.x 'relax' (BFGS, the cell fixed) before the SCF: the atoms move until the forces are below forc_conv_thr;
    # the SCF, bands and DOS then use the relaxed positions. Atoms can be held fixed: by number (fixed, 1-based), and
    # / or all atoms farther than free_radius (Angstrom) from center (crystal coordinates; default: the defect's)
    rel = r.get("relax")
    n["relax"] = None
    if rel is True or rel == {}:
        rel = {}
    if rel not in (None, False):
        if not isinstance(rel, Mapping):
            out.err("relax.format", "relax", "relax is {forc_conv_thr: Ry/bohr, etot_conv_thr: Ry, nstep: n, fixed: "
                    "[atom numbers], free_radius: Angstrom, center: [x, y, z]} (or true for the defaults)")
        else:
            d = DEFAULTS["relax"]
            for k in rel:
                if k not in ("forc_conv_thr", "etot_conv_thr", "nstep", "fixed", "free_radius", "center", "cell"):
                    out.err("relax.unknown_field", f"relax.{k}", f"unknown field {k!r} (forc_conv_thr, etot_conv_thr, "
                            "nstep, fixed, free_radius, center, cell)")
            nstep = _num(rel.get("nstep", d["nstep"]), "relax.nstep", out, integer=True, positive=True)
            if nstep is not None and nstep > RELAX_MAX_STEPS:
                out.err("relax.nstep", "relax.nstep", f"at most {RELAX_MAX_STEPS} relaxation steps")
            nat = len(atoms)
            fixed = []
            raw_fixed = rel.get("fixed") or []
            if not isinstance(raw_fixed, list):
                out.err("relax.fixed", "relax.fixed", "fixed is a list of atom numbers (1, 2, ...)")
                raw_fixed = []
            for x in raw_fixed:
                i = _num(x, "relax.fixed", out, integer=True, positive=True, code="relax.fixed")
                if i is not None and nat and i > nat:
                    out.err("relax.fixed", "relax.fixed", f"atom {i}: the structure has {nat} atoms")
                elif i is not None and i not in fixed:
                    fixed.append(i)
            radius = _num(rel.get("free_radius"), "relax.free_radius", out, positive=True, allow_none=True)
            center = rel.get("center")
            if center is not None:
                if not isinstance(center, list) or len(center) != 3:
                    out.err("relax.center", "relax.center", "center is three crystal coordinates [x, y, z]")
                    center = None
                else:
                    center = [_num(x, "relax.center", out) for x in center]
                    center = None if None in center else center
            if radius is not None and center is None:
                dc = (r.get("defect") or {}).get("center") if isinstance(r.get("defect"), Mapping) else None
                if isinstance(dc, list) and len(dc) == 3 and all(isinstance(x, (int, float)) for x in dc):
                    center = [float(x) for x in dc]
                else:
                    out.err("relax.center", "relax.free_radius", "free_radius needs a center (crystal coordinates), "
                            "or a defect made by the defect builder")
            n["relax"] = {"forc_conv_thr": _num(rel.get("forc_conv_thr", d["forc_conv_thr"]), "relax.forc_conv_thr",
                                                out, positive=True),
                          "etot_conv_thr": _num(rel.get("etot_conv_thr", d["etot_conv_thr"]), "relax.etot_conv_thr",
                                                out, positive=True),
                          "nstep": nstep, "fixed": sorted(fixed), "free_radius": radius, "center": center,
                          "cell": _relax_cell(rel.get("cell"), out)}

    # ---------------------------------------------------------------------------------- defect (informative)
    # what the defect builder (prayoga_dft.qe_defects) made: the host, the supercell, the operations, the centre; kept
    # with the recipe for the page and later steps (the reference run, formation energies), not used by pw.x
    dfct = r.get("defect")
    n["defect"] = None
    if dfct is not None:
        if not isinstance(dfct, Mapping):
            out.err("defect.format", "defect", "defect is the defect builder's description (a mapping)")
        else:
            plain = _plain(dfct)
            if len(json.dumps(plain, default=str)) > DEFECT_MAX_BYTES:
                out.err("defect.size", "defect", "the defect description is too long")
            else:
                n["defect"] = plain

    # ---------------------------------------------------------------------------------- surface (informative)
    # what the surface builder (prayoga_dft.qe_surfaces) made: a slab, an oriented bulk reference, a slab with
    # adsorbates or a gas molecule; kept with the recipe for the page and the work function, not used by pw.x
    surf = r.get("surface")
    n["surface"] = None
    if surf is not None:
        if not isinstance(surf, Mapping):
            out.err("surface.format", "surface", "surface is the surface builder's description (a mapping)")
        else:
            plain = _plain(surf)
            if len(json.dumps(plain, default=str)) > SURFACE_MAX_BYTES:
                out.err("surface.size", "surface", "the surface description is too long")
            else:
                n["surface"] = plain

    # ---------------------------------------------------------------------------------- extra (expert)
    extra = {"control": {}, "system": {}, "electrons": {}}
    ex_in = r.get("extra") or {}
    if not isinstance(ex_in, Mapping):
        out.err("extra.format", "extra", "extra is {control: {...}, system: {...}, electrons: {...}}")
        ex_in = {}
    for nl, entries in ex_in.items():
        nl_l = str(nl).lower()
        if nl_l not in EXTRA_KEYS:
            out.err("extra.namelist", f"extra.{nl}", f"extra settings go in control, system or electrons (got {nl!r})")
            continue
        if not isinstance(entries, Mapping):
            out.err("extra.format", f"extra.{nl}", "a mapping of keyword: value")
            continue
        for k, v in entries.items():
            k_l = str(k).lower()
            where = f"extra.{nl_l}.{k}"
            if k_l not in EXTRA_KEYS[nl_l]:
                out.err("extra.not_allowed", where, f"{k!r} cannot be set in a recipe (allowed in {nl_l}: "
                        f"{', '.join(sorted(EXTRA_KEYS[nl_l]))})")
                continue
            dest = EXTRA_MOVE.get((nl_l, k_l), nl_l)
            if dest != nl_l:
                out.note("extra.moved", where, f"{k_l} is a &{dest.upper()} keyword of pw.x: it is written there")
            if isinstance(v, bool) or (isinstance(v, (int, float)) and math.isfinite(float(v))):
                extra[dest][k_l] = v
            elif isinstance(v, str) and _SAFE_TEXT.match(v):
                extra[dest][k_l] = v
            else:
                out.err("extra.value", where, f"value {v!r}: a number, true/false or a short word")
    n["extra"] = extra
    sm = (n.get("spin_texture") or {}).get("map")
    if sm:                                   # the map's grid becomes the bands run's k-points
        cell = cell_vectors(n["structure"]["lattice"]) if n.get("structure") else None
        if cell is None:
            out.err("spin_texture.map.cell", "spin_texture.map", "a spin map needs the cell (structure.lattice)")
        else:
            n["bands"]["path"] = {"units": "crystal_b", "points": spin_map_points(cell, sm)}
    # -------------------------------------------------------------------------------- phonons (optional, P3)
    from . import qe_phonons as PH
    n["phonons"] = PH.normalize(r.get("phonons"), out)
    n["convergence"] = _normalize_ladder(r, n, out)
    return n, out


def _normalize_ladder(r: Mapping, n: dict, out: "_Collector"):
    """The SCF convergence ladder (`convergence`), normalised: {max_iterations, accept (tightest first), stall:
    {iterations, factor}}, or None when the recipe has none. pw.x then runs with electron_maxstep = max_iterations and
    scf_must_converge = .false.; the runner (prayoga_dft.qe_run) stops a stalled SCF and accepts the tightest level
    the median of its estimated accuracies over the stalled window
    (stall.iterations; at max_iterations the last 50) meets."""
    lad = r.get("convergence")
    if lad is None:
        return None
    where = "convergence"
    if not isinstance(lad, Mapping):
        out.err("convergence.format", where, "convergence is {max_iterations, accept: [levels in Ry], stall: "
                                             "{iterations, factor}}")
        return None
    for k in lad:
        if k not in LADDER_KEYS:
            out.err("convergence.unknown", f"{where}.{k}", f"unknown field {k!r} ({', '.join(LADDER_KEYS)})")
    lo, hi = LADDER_MAX_ITERATIONS
    mx = _num(lad.get("max_iterations", LADDER_DEFAULTS["max_iterations"]), f"{where}.max_iterations", out,
              integer=True, positive=True, code="convergence.max_iterations")
    if mx is not None and not lo <= mx <= hi:
        out.err("convergence.max_iterations", f"{where}.max_iterations", f"max_iterations: {lo} to {hi}")
    conv = (n.get("scf") or {}).get("conv_thr") or (n.get("electrons") or {}).get("conv_thr")
    acc_in = lad.get("accept")
    levels = []
    if not isinstance(acc_in, (list, tuple)) or not acc_in:
        out.err("convergence.accept", f"{where}.accept", "accept: a list of looser conv_thr levels in Ry, e.g. "
                                                         "[1e-8, 1e-7, 1e-6]")
    else:
        for i, v in enumerate(acc_in):
            x = _num(v, f"{where}.accept[{i}]", out, positive=True, code="convergence.accept")
            if x is None:
                continue
            if conv is not None and x <= float(conv):
                out.err("convergence.accept", f"{where}.accept[{i}]", f"{x:g} Ry is not looser than conv_thr "
                                                                      f"{float(conv):g} Ry")
            elif x > LADDER_LOOSEST:
                out.err("convergence.accept", f"{where}.accept[{i}]", f"{x:g} Ry is looser than {LADDER_LOOSEST:g} "
                                                                      "Ry: that is not a converged SCF")
            else:
                levels.append(float(x))
        levels = sorted(set(levels))
        if levels and levels[-1] > LADDER_WARN:
            out.warn("convergence.loose", f"{where}.accept", f"the loosest level, {levels[-1]:g} Ry, is above "
                     f"{LADDER_WARN:g} Ry: band energies near E_F may move by about a meV; the run reports the level "
                     "it reached")
    st_in = lad.get("stall", LADDER_DEFAULTS["stall"])
    stall = None
    if not isinstance(st_in, Mapping) or set(st_in) - {"iterations", "factor"}:
        out.err("convergence.stall", f"{where}.stall", "stall is {iterations, factor}: stopped when the best accuracy "
                                                       "of the last `iterations` is not `factor` x better than before")
    else:
        it = _num(st_in.get("iterations", LADDER_DEFAULTS["stall"]["iterations"]), f"{where}.stall.iterations", out,
                  integer=True, positive=True, code="convergence.stall")
        fa = _num(st_in.get("factor", LADDER_DEFAULTS["stall"]["factor"]), f"{where}.stall.factor", out,
                  positive=True, code="convergence.stall")
        if it is not None and (it < 10 or (mx is not None and it >= mx)):
            out.err("convergence.stall", f"{where}.stall.iterations", "stall.iterations: at least 10 and fewer than "
                                                                      "max_iterations")
        elif fa is not None and fa <= 1:
            out.err("convergence.stall", f"{where}.stall.factor", "stall.factor: more than 1")
        elif it is not None and fa is not None:
            stall = {"iterations": int(it), "factor": float(fa)}
    if "electron_maxstep" in ((n.get("extra") or {}).get("electrons") or {}):
        out.err("convergence.electron_maxstep", "extra.electrons.electron_maxstep",
                "give the SCF's iterations as convergence.max_iterations, not extra.electrons.electron_maxstep")
    if n.get("relax"):
        out.err("convergence.relax", where, "the convergence ladder is not for relaxations (BFGS on loosely converged "
                                            "SCFs gets noisy forces): leave out relax or convergence")
    if n.get("phonons"):
        out.err("convergence.phonons", where, "the convergence ladder is not for phonons (DFPT and finite "
                                              "displacements need a converged SCF): leave out phonons or convergence")
    if mx is None or not levels or stall is None:
        return None
    return {"max_iterations": int(mx), "accept": levels, "stall": stall}


def _spin_map(m, out) -> Optional[dict]:
    """spin_texture.map normalised: {plane: "kxky", centre [3] (crystal), extent (1/Angstrom), n (odd)} or None."""
    if m is None:
        return None
    if m is True:
        m = {}
    if not isinstance(m, Mapping):
        out.err("spin_texture.map.format", "spin_texture.map", "map is {centre: [k1, k2, k3], extent: 1/Angstrom, n: points}")
        return None
    for k in m:
        if k not in ("plane", "centre", "center", "extent", "n"):
            out.err("spin_texture.unknown_field", f"spin_texture.map.{k}", f"unknown field {k!r} (plane, centre, extent, n)")
    plane = str(m.get("plane", "kxky")).lower()
    if plane != "kxky":
        out.err("spin_texture.map.plane", "spin_texture.map.plane", "plane is kxky (the Cartesian kx-ky plane through "
                "the centre, at its kz)")
    c = m.get("centre", m.get("center", [0, 0, 0]))
    cc = [_num(x, "spin_texture.map.centre", out) for x in c] if isinstance(c, list) and len(c) == 3 else None
    if cc is None or None in cc:
        out.err("spin_texture.map.centre", "spin_texture.map.centre", "centre is [k1, k2, k3] in crystal coordinates "
                "of the reciprocal vectors (A of a hexagonal crystal: [0, 0, 0.5])")
        return None
    ext = _num(m.get("extent", SPIN_MAP_EXTENT), "spin_texture.map.extent", out, positive=True)
    npts = _num(m.get("n", SPIN_MAP_N), "spin_texture.map.n", out, integer=True, positive=True)
    if ext is not None and ext > SPIN_MAP_EXTENT_MAX:
        out.err("spin_texture.map.extent", "spin_texture.map.extent", f"extent {ext:g} 1/Angstrom: at most "
                f"{SPIN_MAP_EXTENT_MAX:g} (the side of the square, 2 pi included)")
    lo, hi = SPIN_MAP_N_RANGE
    if npts is not None and (npts < lo or npts > hi or npts % 2 == 0):
        out.err("spin_texture.map.n", "spin_texture.map.n", f"n = {npts}: an odd number from {lo} to {hi} (the centre "
                f"is a grid point; {SPIN_MAP_N} x {SPIN_MAP_N} = {SPIN_MAP_N ** 2} k-points by default)")
    if ext is None or npts is None:
        return None
    return {"plane": "kxky", "centre": cc, "extent": float(ext), "n": int(npts)}


def spin_map_grid(cell, sm: Mapping) -> tuple:
    """(offsets [n] in 1/Angstrom from the centre along kx and ky, the centre in Cartesian 1/Angstrom, the points
    [n*n, 3] in crystal coordinates): row by row - ky outer, kx inner - so point j*n + i is (kx_i, ky_j)."""
    b = reciprocal_vectors(np.asarray(cell, float))
    n, ext = int(sm["n"]), float(sm["extent"])
    off = np.linspace(-ext / 2, ext / 2, n)
    centre = np.asarray(sm["centre"], float) @ b
    cart = np.array([centre + [x, y, 0.0] for y in off for x in off])
    return off, centre, cart @ np.linalg.inv(b)


def spin_map_points(cell, sm: Mapping) -> list:
    """The map's grid as path nodes with n = 1 (pw.x computes exactly these k-points); the centre labelled C."""
    _, _, frac = spin_map_grid(cell, sm)
    mid = (len(frac) - 1) // 2
    return [{"k": [round(float(v), 10) for v in k], "n": 1, "label": "C" if i == mid else ""} for i, k in enumerate(frac)]


# ibrav 0 vectors close to a Bravais lattice but not on it (rounded or hand-written vectors): pw.x then finds fewer
# symmetries than the crystal has, or nearly-symmetric operations that projwfc.x refuses ("d_matrix: D_S not
# orthogonal", hexagonal cells in runs of Dec 2026). Close: lengths within NEAR_REL, angles within NEAR_DEG of the
# lattice's; exact: within EXACT_REL / EXACT_DEG (no warning).
NEAR_REL, NEAR_DEG = 1e-3, 0.05
EXACT_REL, EXACT_DEG = 1e-8, 1e-6
_NEAR_LATTICES = (      # (name, ibrav, lengths: "aaa" all equal / "aac" a = b / "abc" any, angles alpha, beta, gamma)
    ("simple cubic", 1, "aaa", (90, 90, 90)),
    ("face-centred cubic (primitive vectors)", 2, "aaa", (60, 60, 60)),
    ("body-centred cubic (primitive vectors)", 3, "aaa", (109.4712206, 109.4712206, 109.4712206)),
    ("hexagonal", 4, "aac", (90, 90, 120)),
    ("hexagonal", 4, "aac", (90, 90, 60)),
    ("tetragonal", 6, "aac", (90, 90, 90)),
    ("orthorhombic", 8, "abc", (90, 90, 90)),
)


def nearly_bravais(vectors) -> Optional[str]:
    """The warning for ibrav 0 vectors that are nearly - not exactly - a cubic, hexagonal, tetragonal or orthorhombic
    lattice (the most symmetric that fits), naming the ibrav and its parameters; None when they are on one, or near
    none."""
    v = np.array(vectors, float)
    L = np.linalg.norm(v, axis=1)
    ang = [math.degrees(math.acos(max(-1.0, min(1.0, float(np.dot(v[i], v[j]) / (L[i] * L[j]))))))
           for i, j in ((1, 2), (0, 2), (0, 1))]
    for name, ib, lengths, want in _NEAR_LATTICES:
        pairs = {"aaa": ((0, 1), (0, 2)), "aac": ((0, 1),), "abc": ()}[lengths]
        drel = max([abs(L[i] - L[j]) / max(L[i], L[j]) for i, j in pairs] or [0.0])
        ddeg = max(abs(a - w) for a, w in zip(ang, want))
        if drel <= NEAR_REL and ddeg <= NEAR_DEG:
            if drel <= EXACT_REL and ddeg <= EXACT_DEG:
                return None
            a = float(np.mean([L[i] for p in pairs for i in p])) if pairs else float(L[0])
            if ib == 2:
                par = f"a = {a * math.sqrt(2):.6g} A (the cubic cell's: {a:.6g} x sqrt 2)"
            elif ib == 3:
                par = f"a = {a * 2 / math.sqrt(3):.6g} A (the cubic cell's)"
            elif ib == 4:
                par = f"a = {a:.6g}, c = {L[2]:.6g} A"
            elif ib == 6:
                par = f"a = {a:.6g}, c = {L[2]:.6g} A"
            elif ib == 8:
                par = f"a = {L[0]:.6g}, b = {L[1]:.6g}, c = {L[2]:.6g} A"
            else:
                par = f"a = {a:.6g} A"
            where = ("lengths differ by up to {:.2g} %".format(100 * drel) if drel > EXACT_REL else "") + \
                ((", " if drel > EXACT_REL else "") + f"angles are off by up to {ddeg:.3g} deg" if ddeg > EXACT_DEG else "")
            pos = (" With ibrav 4, a1 and a2 are 120 deg apart: give positions for that pair (yours are 60 deg apart)."
                   if ib == 4 and want[2] == 60 else "")
            return (f"the vectors are nearly but not exactly {name} ({where}): pw.x then misses symmetries or finds "
                    f"near-symmetries that can stop projwfc.x (\"d_matrix: D_S not orthogonal\"). Write the lattice as "
                    f"ibrav {ib} with {par}, with crystal positions.{pos}")
    return None


def _abc_needed(ibrav: int) -> list:
    need = ["a"]
    cd = IBRAV_CELLDM.get(ibrav, (1,))
    if 2 in cd:
        need.append("b")
    if 3 in cd:
        need.append("c")
    if ibrav == 14:
        need += ["cosbc", "cosac", "cosab"]
    elif ibrav in (-12, -13):
        need.append("cosac")
    elif ibrav in (5, -5, 12, 13):
        need.append("cosab")
    return need


# ================================================================================================ geometry
def celldm_of(lattice: Mapping) -> Optional[dict]:
    """celldm {1..6} of a normalised lattice (a, b, c in Angstrom converted as QE's abc2celldm does)."""
    ib = lattice.get("ibrav")
    if lattice.get("style") == "celldm":
        return dict(lattice["celldm"])
    if lattice.get("style") == "abc":
        abc = lattice["abc"]
        if "a" not in abc:
            return None
        cd = {1: abc["a"] / BOHR_ANGSTROM, 2: abc.get("b", abc["a"]) / abc["a"], 3: abc.get("c", abc["a"]) / abc["a"]}
        if ib == 14:
            cd.update({4: abc.get("cosbc", 0.0), 5: abc.get("cosac", 0.0), 6: abc.get("cosab", 0.0)})
        elif ib in (-12, -13):
            cd.update({4: 0.0, 5: abc.get("cosac", 0.0), 6: 0.0})
        else:
            cd.update({4: abc.get("cosab", 0.0), 5: 0.0, 6: 0.0})
        return cd
    return None


def cell_vectors(lattice: Mapping) -> Optional[np.ndarray]:
    """Lattice vectors (rows, Angstrom) of a normalised lattice, as pw.x builds them (latgen); None if unknown."""
    ib = lattice.get("ibrav")
    if ib == 0:
        return None if lattice.get("vectors") is None else np.array(lattice["vectors"], float)
    cd = celldm_of(lattice)
    if cd is None or ib not in IBRAV_CELLDM or any(i not in cd for i in IBRAV_CELLDM[ib]):
        return None
    a = cd[1] * BOHR_ANGSTROM
    b, c = a * cd.get(2, 1.0), a * cd.get(3, 1.0)
    s3 = math.sqrt(3.0)
    if ib == 1:
        v = [[a, 0, 0], [0, a, 0], [0, 0, a]]
    elif ib == 2:
        v = [[-a / 2, 0, a / 2], [0, a / 2, a / 2], [-a / 2, a / 2, 0]]
    elif ib == 3:
        v = [[a / 2, a / 2, a / 2], [-a / 2, a / 2, a / 2], [-a / 2, -a / 2, a / 2]]
    elif ib == -3:
        v = [[-a / 2, a / 2, a / 2], [a / 2, -a / 2, a / 2], [a / 2, a / 2, -a / 2]]
    elif ib == 4:
        v = [[a, 0, 0], [-a / 2, a * s3 / 2, 0], [0, 0, c]]
    elif ib in (5, -5):
        cg = cd[4]
        tx, ty, tz = math.sqrt((1 - cg) / 2), math.sqrt((1 - cg) / 6), math.sqrt((1 + 2 * cg) / 3)
        if ib == 5:
            v = [[a * tx, -a * ty, a * tz], [0, 2 * a * ty, a * tz], [-a * tx, -a * ty, a * tz]]
        else:
            ap = a / s3
            u, w = tz - 2 * math.sqrt(2) * ty, tz + math.sqrt(2) * ty
            v = [[ap * u, ap * w, ap * w], [ap * w, ap * u, ap * w], [ap * w, ap * w, ap * u]]
    elif ib == 6:
        v = [[a, 0, 0], [0, a, 0], [0, 0, c]]
    elif ib == 7:
        v = [[a / 2, -a / 2, c / 2], [a / 2, a / 2, c / 2], [-a / 2, -a / 2, c / 2]]
    elif ib == 8:
        v = [[a, 0, 0], [0, b, 0], [0, 0, c]]
    elif ib == 9:
        v = [[a / 2, b / 2, 0], [-a / 2, b / 2, 0], [0, 0, c]]
    elif ib == -9:
        v = [[a / 2, -b / 2, 0], [a / 2, b / 2, 0], [0, 0, c]]
    elif ib == 91:
        v = [[a, 0, 0], [0, b / 2, -c / 2], [0, b / 2, c / 2]]
    elif ib == 10:
        v = [[a / 2, 0, c / 2], [a / 2, b / 2, 0], [0, b / 2, c / 2]]
    elif ib == 11:
        v = [[a / 2, b / 2, c / 2], [-a / 2, b / 2, c / 2], [-a / 2, -b / 2, c / 2]]
    elif ib == 12:
        cg = cd[4]
        sg = math.sqrt(1 - cg * cg)
        v = [[a, 0, 0], [b * cg, b * sg, 0], [0, 0, c]]
    elif ib == -12:
        cb = cd[5]
        v = [[a, 0, 0], [0, b, 0], [c * cb, 0, c * math.sqrt(1 - cb * cb)]]
    elif ib == 13:
        cg = cd[4]
        v = [[a / 2, 0, -c / 2], [b * cg, b * math.sqrt(1 - cg * cg), 0], [a / 2, 0, c / 2]]
    elif ib == -13:
        cb = cd[5]
        v = [[a / 2, b / 2, 0], [-a / 2, b / 2, 0], [c * cb, 0, c * math.sqrt(1 - cb * cb)]]
    elif ib == 14:
        ca, cb, cg = cd[4], cd[5], cd[6]
        sg = math.sqrt(1 - cg * cg)
        z2 = 1 + 2 * ca * cb * cg - ca * ca - cb * cb - cg * cg
        if z2 <= 0 or sg == 0:
            return None
        v = [[a, 0, 0], [b * cg, b * sg, 0], [c * cb, c * (ca - cb * cg) / sg, c * math.sqrt(z2) / sg]]
    else:                                                     # pragma: no cover
        return None
    return np.array(v, float)


def alat_angstrom(lattice: Mapping) -> Optional[float]:
    if lattice.get("ibrav") == 0:
        vec = cell_vectors(lattice)
        return None if vec is None else float(np.linalg.norm(vec[0]))
    cd = celldm_of(lattice)
    return None if cd is None else cd[1] * BOHR_ANGSTROM


def cartesian_positions(norm: Mapping) -> Optional[np.ndarray]:
    """Atom positions (rows, Angstrom) of a normalised recipe; None when the cell is unknown."""
    st = norm["structure"]
    cell = cell_vectors(st["lattice"])
    pos = np.array([a["position"] for a in st["atoms"]], float).reshape(-1, 3)
    units = st["positions"]
    if units == "angstrom":
        return pos
    if units == "bohr":
        return pos * BOHR_ANGSTROM
    if units == "alat":
        alat = alat_angstrom(st["lattice"])
        return None if alat is None else pos * alat
    return None if cell is None else pos @ cell


def _hubbard_v_rules(v, labels, out) -> list:
    """hubbard.v normalised: [{pair: [A-nl, B-nl], shell: k | cutoff: A, value: eV}] (prayoga_dft.hubbard_v)."""
    if v in (None, []):
        return []
    if not isinstance(v, list):
        out.err("hubbard.v", "hubbard.v", "v is a list of {pair: [Ni-3d, O-2p], shell: 1, value: 3.15}")
        return []
    rules = []
    for n, r in enumerate(v):
        where = f"hubbard.v[{n}]"
        if not isinstance(r, Mapping):
            out.err("hubbard.v", where, "a V rule is {pair: [Ni-3d, O-2p], shell: 1 | cutoff: 2.2, value: 3.15}")
            continue
        for k in sorted(set(r) - {"pair", "shell", "cutoff", "value"}):
            out.err("hubbard.v.unknown_field", f"{where}.{k}", f"unknown field {k!r} (pair, shell, cutoff, value)")
        pair = r.get("pair")
        ok = isinstance(pair, (list, tuple)) and len(pair) == 2
        for m in (pair if ok else []):
            mm = _HUBBARD_MANIFOLD.match(str(m))
            if not mm:
                out.err("hubbard.manifold", f"{where}.pair", f"{m!r}: a manifold is <species>-<n><l>, e.g. O-2p")
                ok = False
            elif mm.group(1) not in labels:
                out.err("hubbard.manifold", f"{where}.pair", f"species {mm.group(1)!r} is not in the species list")
                ok = False
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            out.err("hubbard.v.pair", f"{where}.pair", "pair: two manifolds, e.g. [Ni1-3d, O-2p]")
        if ("shell" in r) == ("cutoff" in r):
            out.err("hubbard.v.reach", where, "exactly one of shell (1 = nearest neighbours) and cutoff (Angstrom)")
            ok = False
        rule = {"pair": [str(x) for x in pair] if ok else None}
        if "shell" in r:
            k = _num(r["shell"], f"{where}.shell", out, integer=True, positive=True)
            ok = ok and k is not None
            rule["shell"] = k
        if "cutoff" in r:
            c = _num(r["cutoff"], f"{where}.cutoff", out, positive=True)
            ok = ok and c is not None
            rule["cutoff"] = c
        x = _num(r.get("value"), f"{where}.value", out)
        if x is not None and x < 0:
            out.err("hubbard.value", f"{where}.value", "V is not negative")
        rule["value"] = x
        if ok and x is not None:
            rules.append(rule)
    return rules


def _relax_cell(c, out) -> Optional[dict]:
    """relax.cell normalised: {cell_dofree, press (kbar), press_conv_thr (kbar), cell_factor} or None (the cell fixed)."""
    if c in (None, False):
        return None
    if c is True:
        c = {}
    if not isinstance(c, Mapping):
        out.err("relax.cell.format", "relax.cell", "cell is {cell_dofree: all | ibrav | shape | z | 2Dxy ..., press: kbar, "
                "press_conv_thr: kbar, cell_factor: 2} (or true for the defaults)")
        return None
    for k in c:
        if k not in CELL_DEFAULTS:
            out.err("relax.unknown_field", f"relax.cell.{k}", f"unknown field {k!r} ({', '.join(CELL_DEFAULTS)})")
    free = str(c.get("cell_dofree", CELL_DEFAULTS["cell_dofree"]))
    match = {x.lower(): x for x in CELL_DOFREE}.get(free.lower())
    if match is None:
        out.err("relax.cell.cell_dofree", "relax.cell.cell_dofree", f"cell_dofree {free!r}: one of {', '.join(CELL_DOFREE)}")
    press = _num(c.get("press", CELL_DEFAULTS["press"]), "relax.cell.press", out)
    pct = _num(c.get("press_conv_thr", CELL_DEFAULTS["press_conv_thr"]), "relax.cell.press_conv_thr", out, positive=True)
    fac = _num(c.get("cell_factor", CELL_DEFAULTS["cell_factor"]), "relax.cell.cell_factor", out, positive=True)
    if fac is not None and fac < 1:
        out.err("relax.cell.cell_factor", "relax.cell.cell_factor", "cell_factor is at least 1 (2 by default): pw.x "
                "sizes its G-vector table for a cell that much larger")
    return {"cell_dofree": match or free, "press": press, "press_conv_thr": pct, "cell_factor": fac}


def relax_fixed_atoms(norm: Mapping) -> list:
    """0-based numbers of the atoms held fixed in the relaxation (recipe field relax): those in relax.fixed, and those
    farther than relax.free_radius (Angstrom, nearest periodic image) from relax.center."""
    rel = norm.get("relax")
    if not rel:
        return []
    fixed = {int(i) - 1 for i in rel.get("fixed") or []}
    radius, center = rel.get("free_radius"), rel.get("center")
    if radius and center is not None:
        cell = cell_vectors(norm["structure"]["lattice"])
        cart = cartesian_positions(norm)
        if cell is not None and cart is not None and len(cart):
            for i, d in enumerate(image_distances(cell, cart @ np.linalg.inv(cell), center)):
                if d > radius + 1e-9:
                    fixed.add(i)
    return sorted(fixed)


def image_distances(cell: np.ndarray, frac, point) -> np.ndarray:
    """Distance (Angstrom) of each fractional position to `point` (fractional), over the nearest periodic images."""
    cell = np.asarray(cell, float)
    d = np.asarray(frac, float) - np.asarray(point, float)
    d -= np.round(d)
    shifts = np.array([[i, j, k] for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)], float)
    v = (d[:, None, :] + shifts[None, :, :]) @ cell
    return np.sqrt((v ** 2).sum(axis=2)).min(axis=1)


def reciprocal_vectors(cell: np.ndarray) -> np.ndarray:
    """Rows b_i with a_i . b_j = 2 pi delta_ij (1/Angstrom)."""
    return 2 * math.pi * np.linalg.inv(cell).T


def auto_kmesh(cell: np.ndarray, spacing: float, vacuum_axes=()) -> list:
    """The SCF k-mesh with at most `spacing` (1/Angstrom, 2 pi included) between points; 1 along vacuum axes."""
    b = reciprocal_vectors(cell)
    return [1 if i in vacuum_axes else max(1, int(math.ceil(np.linalg.norm(b[i]) / spacing - 1e-9))) for i in range(3)]


def vacuum_axes(cell: np.ndarray, cart: np.ndarray, min_gap: float = 8.0) -> list:
    """Lattice directions (0, 1, 2) with an empty slab of at least min_gap Angstrom: 2D layers, wires, molecules."""
    inv = np.linalg.inv(cell)
    frac = (cart @ inv) % 1.0
    out = []
    for i in range(3):
        length = np.linalg.norm(cell[i])
        # distance between the lattice planes along direction i (not the vector length, for oblique cells)
        spacing = 1.0 / np.linalg.norm(inv[:, i])
        if length < min_gap:
            continue
        f = np.sort(frac[:, i])
        gaps = np.diff(np.concatenate([f, [f[0] + 1.0]]))
        if gaps.max() * spacing >= min_gap:
            out.append(i)
    return out


def min_distance(cell: np.ndarray, cart: np.ndarray) -> tuple:
    """(shortest distance between two atoms in Angstrom, i, j) with periodic images; (inf, -1, -1) for one atom
    without close images."""
    best = (math.inf, -1, -1)
    shifts = np.array([[i, j, k] for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)], float) @ cell
    for i in range(len(cart)):
        for j in range(i, len(cart)):
            d = cart[j] + shifts - cart[i]
            dist = np.linalg.norm(d, axis=1)
            if i == j:
                dist = dist[np.linalg.norm(shifts, axis=1) > 1e-9]
            m = float(dist.min()) if len(dist) else math.inf
            if m < best[0]:
                best = (m, i, j)
    return best


# ================================================================================================ pseudopotential files
def read_upf_info(source) -> dict:
    """What SKFitter's checks need from a UPF file (v1 or v2), from a path or the file's text:
    {element, pseudo_type (NC/US/PAW), relativistic ('full'|'scalar'|...), has_so, functional, z_valence,
     wfc_cutoff, rho_cutoff (Ry, 0 if not given), wavefunctions: [{label, l}], beta_l (the projectors' l), format}."""
    text = source
    if "\n" not in str(source) and os.path.isfile(str(source)):
        with open(source, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    text = str(text)
    info = {"element": None, "pseudo_type": None, "relativistic": None, "has_so": False, "functional": None,
            "z_valence": None, "wfc_cutoff": 0.0, "rho_cutoff": 0.0, "wavefunctions": [], "beta_l": [],
            "format": None}
    m = re.search(r"<PP_HEADER\b([^>]*?)/?>", text, flags=re.S)
    attrs = dict((k.lower(), v.strip()) for k, v in re.findall(r'([A-Za-z_]+)\s*=\s*"([^"]*)"', m.group(1))) if m else {}
    if attrs:                                                        # UPF v2: attributes
        info["format"] = "upf2"
        info["element"] = attrs.get("element")
        info["pseudo_type"] = (attrs.get("pseudo_type") or "").upper() or None
        info["relativistic"] = (attrs.get("relativistic") or "").lower() or None
        info["has_so"] = (attrs.get("has_so") or "F").strip().upper().startswith("T")
        info["functional"] = " ".join((attrs.get("functional") or "").split()) or None
        for key in ("z_valence", "wfc_cutoff", "rho_cutoff"):
            try:
                info[key] = float(attrs.get(key, "").replace("D", "E").replace("d", "e"))
            except ValueError:
                pass
        for tag in re.finditer(r"<PP_BETA\.\d+\b([^>]*)>", text):
            a = dict((k.lower(), v.strip()) for k, v in re.findall(r'([A-Za-z_]+)\s*=\s*"([^"]*)"', tag.group(1)))
            try:
                info["beta_l"].append(int(a.get("angular_momentum", "")))
            except ValueError:
                pass
        for tag in re.finditer(r"<PP_CHI\.\d+\b([^>]*)>", text):
            a = dict((k.lower(), v.strip()) for k, v in re.findall(r'([A-Za-z_]+)\s*=\s*"([^"]*)"', tag.group(1)))
            try:
                info["wavefunctions"].append({"label": a.get("label", ""), "l": int(a.get("l", "-1"))})
            except ValueError:
                pass
    elif m:                                                          # UPF v1: text lines
        info["format"] = "upf1"
        body = text[m.end(): text.find("</PP_HEADER>", m.end())]
        lines = [ln.strip() for ln in body.splitlines() if ln.strip()]

        def tagged(word):
            for ln in lines:
                if word.lower() in ln.lower():
                    return ln.split()
            return None
        if lines:
            info["element"] = lines[1].split()[0] if len(lines) > 1 else None
            for ln in lines[:4]:
                t = ln.split()[0].upper()
                if t in ("NC", "US", "PAW", "SL"):
                    info["pseudo_type"] = t
        f = tagged("Exchange-Correlation")
        if f:
            info["functional"] = " ".join(w for w in f if not w.lower().startswith("exchange"))[:40]
        z = tagged("Z valence")
        if z:
            info["z_valence"] = float(z[0].replace("D", "E"))
        cut = tagged("Suggested cutoff")
        if cut:
            try:
                info["wfc_cutoff"], info["rho_cutoff"] = float(cut[0]), float(cut[1])
            except (ValueError, IndexError):
                pass
        start = next((i for i, ln in enumerate(lines) if "Wavefunctions" in ln and "nl" in ln), None)
        if start is not None:
            for ln in lines[start + 1:]:
                p = ln.split()
                if len(p) >= 3 and re.match(r"^\d[SPDF]$", p[0], flags=re.I):
                    info["wavefunctions"].append({"label": p[0].upper(), "l": int(p[1])})
        for m_b in re.finditer(r"^\s*\d+\s+(\d+)\s+Beta\s+L", text, flags=re.M):
            info["beta_l"].append(int(m_b.group(1)))
        info["has_so"] = "<PP_ADDINFO>" in text
        info["relativistic"] = "full" if info["has_so"] else "scalar"
        if "<PP_CHI>" in text and not info["wavefunctions"]:
            info["wavefunctions"].append({"label": "", "l": -1})
    if info["has_so"] and info["relativistic"] in (None, "scalar"):
        info["relativistic"] = "full"
    info["rhoatom_charge"] = rhoatom_charge(text)
    return info


def _upf_numbers(text: str, tag: str) -> Optional[list]:
    m = re.search(rf"<{tag}\b[^>]*>(.*?)</{tag}>", text, flags=re.S)
    if not m:
        return None
    try:
        return [float(x.replace("D", "E").replace("d", "e")) for x in m.group(1).split()]
    except ValueError:
        return None


def simpson(f: Sequence[float], rab: Sequence[float]) -> float:
    """Quantum ESPRESSO's simpson (upflib/simpsn.f90): the integral of f on a radial mesh with weights rab; an even
    number of points drops the last one, as pw.x does."""
    n = min(len(f), len(rab))
    total, f3 = 0.0, f[0] * rab[0] / 3.0
    for i in range(1, n - 1, 2):
        f1 = f3
        f2 = f[i] * rab[i] / 3.0
        f3 = f[i + 1] * rab[i + 1] / 3.0
        total += f1 + 4.0 * f2 + f3
    return total


def rhoatom_charge(text: str) -> Optional[float]:
    """The charge of a UPF file's atomic density, Q = integral of PP_RHOATOM over the mesh (PP_RAB), as pw.x starts
    from it; None when the file has no PP_RHOATOM or PP_RAB (UPF v1 and v2)."""
    rho, rab = _upf_numbers(text, "PP_RHOATOM"), _upf_numbers(text, "PP_RAB")
    if not rho or not rab:
        return None
    return simpson(rho, rab)


def scalar_twin(pseudos, name):
    """The scalar-relativistic companion of a fully relativistic file in the library, by name (PseudoDojo
    X.dojo04-pbe-fr.upf -> X.dojo04-pbe-sr.upf, pslibrary X.rel-pbe-... -> X.pbe-...), or None."""
    cands = [name.replace("-fr.", "-sr."), name.replace("-fr-", "-sr-"), name.replace("_fr.", "_sr."),
             name.replace("_fr_", "_sr_"), name.replace(".rel-", ".")]
    for c in cands:
        if c != name:
            info = _pseudo_lookup(pseudos, c)
            if info and not ((info.get("relativistic") or "").lower() == "full" or info.get("has_so")):
                return c
    return None


def _pseudo_lookup(pseudos, name):
    if pseudos is None or name is None:
        return None
    if callable(pseudos):
        return pseudos(name)
    return pseudos.get(name)


# ================================================================================================ electrons, bands
def valence_electrons(norm: Mapping, pseudos) -> Optional[float]:
    """Number of valence electrons (from the pseudopotentials' z_valence, minus extra.system.tot_charge)."""
    zs = {}
    for s in norm["species"]:
        info = _pseudo_lookup(pseudos, s["pseudo"])
        if not info or info.get("z_valence") is None:
            return None
        zs[s["label"]] = float(info["z_valence"])
    nel = sum(zs.get(a["species"], 0.0) for a in norm["structure"]["atoms"])
    return nel - float(norm["extra"]["system"].get("tot_charge", 0.0))


def starting_charges(norm: Mapping, pseudos) -> tuple:
    """({label: pw.x starting_charge}, [why for each automatic one]) for the inputs that start from atomic charges.
    A UPF file whose atomic density holds Q electrons, Q != its valence zp by more than 1e-3, gets
    starting_charge = zp - zp^2 / Q: pw.x then scales that species' atomic charge to zp, so every species starts with
    its own valence instead of the total being scaled uniformly (which, in a cell that mixes materials, puts electrons
    on the wrong side - a metal / semiconductor junction started 3 electrons off with ultrasoft files that hold about
    one electron less than their valence). A species' own number overrides; "off" (a species' or the recipe's) leaves
    it out; files without PP_RHOATOM are skipped."""
    out, why = {}, []
    if norm.get("starting_charge", "auto") == "off":
        return out, why
    for s in norm["species"]:
        sc = s.get("starting_charge", "auto")
        if sc == "off":
            continue
        if isinstance(sc, (int, float)):
            out[s["label"]] = float(sc)
            continue
        info = _pseudo_lookup(pseudos, s["pseudo"]) or {}
        q, zp = info.get("rhoatom_charge"), info.get("z_valence")
        if q is None or zp is None or q <= 0:
            continue
        if abs(q - zp) > STARTING_CHARGE_TOL:
            out[s["label"]] = zp - zp * zp / q
            why.append({"label": s["label"], "pseudo": s["pseudo"], "charge": q, "valence": zp,
                        "starting_charge": out[s["label"]]})
    return out, why


def occupied_bands(norm: Mapping, nelec: Optional[float]) -> Optional[int]:
    """Occupied bands (spinor bands with noncollinear spins / spin-orbit, else per spin)."""
    if nelec is None:
        return None
    if norm["spin"] in ("noncollinear", "soc"):
        return int(math.ceil(nelec - 1e-6))
    return int(math.ceil(nelec / 2 - 1e-6))


def atomic_orbitals(norm: Mapping, pseudos) -> Optional[int]:
    """Number of atomic orbitals (sum of 2l+1 over the pseudopotentials' wavefunctions and the atoms; x2 for spinors):
    the bands the projections can describe. None when not known."""
    count = {}
    for s in norm["species"]:
        info = _pseudo_lookup(pseudos, s["pseudo"])
        wf = (info or {}).get("wavefunctions") or []
        if not wf or any(w.get("l", -1) < 0 for w in wf):
            return None
        if str(info.get("relativistic", "")).lower() == "full":
            # a fully relativistic file lists l = 1, 2, 3 twice (j = l - 1/2 and l + 1/2): one shell of 2l + 1
            # orbitals (2 (2l + 1) spinors below)
            wf = list({(w.get("label") or "", int(w["l"])): w for w in wf}.values())
        count[s["label"]] = sum(2 * int(w["l"]) + 1 for w in wf)
    n = sum(count.get(a["species"], 0) for a in norm["structure"]["atoms"])
    return n * (2 if norm["spin"] in ("noncollinear", "soc") else 1)


def auto_nbnd(n_occ: int, n_orbitals: Optional[int] = None) -> int:
    """Bands of the bands run when the recipe says 'auto': every band the atomic orbitals can make (the tight-binding
    basis, n_orbitals) and at least 20 % (at least 4) empty bands above the occupied ones, plus 4 for a clean top."""
    n = n_occ + max(4, int(math.ceil(0.2 * n_occ)))
    if n_orbitals:
        n = max(n, n_orbitals + 4)
    return n


def path_kpoints(norm: Mapping) -> int:
    pts = norm["bands"]["path"]["points"]
    return sum(p["n"] for p in pts[:-1]) + 1 if pts else 0


def _auto_mesh(norm: Mapping, spacing: float) -> Optional[list]:
    cell = cell_vectors(norm["structure"]["lattice"])
    if cell is None:
        return None
    cart = cartesian_positions(norm)
    return auto_kmesh(cell, spacing, vacuum_axes(cell, cart) if cart is not None and len(cart) else ())


def scf_kmesh(norm: Mapping) -> Optional[list]:
    """The SCF k-mesh: the recipe's, or the one from scf.kspacing (None when the cell is not known)."""
    return norm["scf"]["kmesh"] or _auto_mesh(norm, norm["scf"]["kspacing"])


def dos_kmesh(norm: Mapping) -> Optional[list]:
    """The density-of-states k-mesh (recipe field dos): its kmesh, or the one from dos.kspacing; None without dos."""
    d = norm.get("dos")
    if not d:
        return None
    return d["kmesh"] or (_auto_mesh(norm, d["kspacing"]) if d["kspacing"] else None)


def expected_outputs(recipe) -> tuple:
    """The files SKFitter gets from this recipe (collinear spin adds the spin-down projections)."""
    spin = str(load_recipe(recipe).get("spin", "none")).lower()
    return SKFITTER_FILES + (("qe_projwfc_down",) if spin == "collinear" else ())


# ================================================================================================ checks
# The worker image's Quantum ESPRESSO (server/Dockerfile, stage qe: QE 7.5 from source with libxc) is compiled with
# Modules/parameters.f90's natx raised from 50 to QE_NATX (build argument QE_NATX): the HUBBARD card's arrays hold
# natx atoms, and pw.x stops on a larger cell ("card_hubbard: Too many atoms. Increase the value of natx") - a DFT+U
# or U+V supercell for phonons is the usual case. conda-forge's build (QE_LIBXC=0) keeps 50: PRAYOGA_QE_NATX=50.
# The worker records its own value in /opt/qe/share/doc/prayoga/qe-limits.json (qe_run.compiled_limits).
QE_NATX_DEFAULT = 50                      # QE's own natx
QE_NATX = 256                             # this image's (server/Dockerfile ARG QE_NATX)


def hubbard_max_atoms(limits: Optional[Mapping] = None) -> int:
    """The most atoms a recipe with a HUBBARD card may have on this server (limits' qe_natx, else QE_NATX)."""
    v = (limits or {}).get("qe_natx")
    return int(v) if v else QE_NATX


def check_recipe(recipe, pseudos=None, limits: Optional[Mapping] = None) -> list:
    """Every problem of the recipe, errors first: form (normalize), sizes against `limits`
    ({max_atoms, max_species, max_ecutwfc, max_ecutrho, max_kpoints_scf, max_kpoints_bands, max_bands; qe_natx: the
    QE build's natx, hubbard_max_atoms}), the pseudopotentials against `pseudos` (file name -> read_upf_info dict, or
    a callable), and the physics."""
    norm, out = normalize(recipe)
    if errors(out):                       # the physics checks need a well-formed recipe
        return _sorted(out)
    _check_sizes(norm, out, limits or {})
    _check_hubbard_atoms(norm, out, hubbard_max_atoms(limits))
    _check_pseudos(norm, out, pseudos)
    _check_physics(norm, out, pseudos)
    _check_relax(norm, out)
    if norm.get("phonons"):
        from . import qe_phonons as PH
        PH.check(norm, out, pseudos, natx=hubbard_max_atoms(limits))
    return _sorted(out)


def _check_hubbard_atoms(norm, out, natx: int) -> None:
    nat = len(norm["structure"]["atoms"])
    if norm.get("hubbard") and nat > natx:
        out.err("hubbard.natx", "structure.atoms", f"{nat} atoms with a HUBBARD card: this server's Quantum ESPRESSO "
                f"is compiled for at most {natx} (natx in Modules/parameters.f90; pw.x stops with 'Too many atoms') - "
                "a smaller cell, or a QE build with a larger natx (QE_NATX, docs/QE_SERVER.md)")


def _check_relax(norm, out):
    rel = norm.get("relax")
    if not rel:
        return
    nat = len(norm["structure"]["atoms"])
    fixed = relax_fixed_atoms(norm)
    if nat and len(fixed) >= nat:
        out.err("relax.all_fixed", "relax", "every atom is held fixed: nothing would relax (a larger free_radius, or "
                "fewer fixed atoms)")
        return
    cell = rel.get("cell")
    out.note("relax.atoms", "relax", f"relaxation: {nat - len(fixed)} of {nat} atoms move"
             + (f", {len(fixed)} held fixed" if fixed else "") + f" (forces below {rel['forc_conv_thr']:g} Ry/bohr, "
             f"at most {rel['nstep']} steps)"
             + (f", and the cell ({cell['cell_dofree']}; to {cell['press']:g} kbar within {cell['press_conv_thr']:g})"
                if cell else "") + "; the SCF and bands then use the relaxed " + ("cell and positions" if cell else "positions"))
    if cell:
        conv_c = norm["scf"]["conv_thr"] or norm["electrons"]["conv_thr"]
        if conv_c and conv_c > CELL_CONV_THR * max(1, nat) * 10:
            out.warn("relax.cell.conv_thr", "electrons.conv_thr", f"conv_thr {conv_c:g} Ry is loose for stresses: the cell "
                     f"relaxation may wander or stop early ({CELL_CONV_THR * max(1, nat):.0e} Ry or tighter for {nat} atoms)")
        if cell["cell_dofree"] in ("all", "shape", "volume", "xyz", "ibrav"):
            cart = cartesian_positions(norm)
            lat = cell_vectors(norm["structure"]["lattice"])
            if cart is not None and lat is not None and vacuum_axes(lat, cart):
                out.warn("relax.cell.vacuum", "relax.cell.cell_dofree", f"cell_dofree {cell['cell_dofree']} with vacuum "
                         "in the cell: the vacuum would shrink too - use 2Dxy (or 2Dshape) for a layer or a slab")
    if rel["forc_conv_thr"] > 1e-2:
        out.warn("relax.loose", "relax.forc_conv_thr", f"forc_conv_thr {rel['forc_conv_thr']:g} Ry/bohr is loose "
                 "(1e-3 is usual; 1e-2 Ry/bohr is about 0.26 eV/Angstrom)")
    conv = norm["scf"]["conv_thr"] or norm["electrons"]["conv_thr"]
    if conv and conv > 1e-8 * max(1, nat):
        out.warn("relax.conv_thr", "electrons.conv_thr", f"conv_thr {conv:g} Ry is loose for forces: the relaxation "
                 "may not converge (1e-8 Ry or tighter)")


def _sorted(issues):
    return sorted(issues, key=lambda i: _LEVEL_ORDER.get(i.level, 3))


def _check_sizes(norm, out, limits):
    def over(name, value, where, what):
        lim = limits.get(name)
        if lim is not None and value is not None and value > lim:
            out.err(f"limit.{name}", where, f"{what} {value} is over the limit of your plan ({lim})")
    nat = len(norm["structure"]["atoms"])
    over("max_atoms", nat, "structure.atoms", "number of atoms")
    over("max_species", len(norm["species"]), "species", "number of species")
    over("max_ecutwfc", norm["cutoffs"]["ecutwfc"], "cutoffs.ecutwfc", "ecutwfc")
    over("max_ecutrho", norm["cutoffs"]["ecutrho"], "cutoffs.ecutrho", "ecutrho")
    km = scf_kmesh(norm)
    if km:
        over("max_kpoints_scf", km[0] * km[1] * km[2], "scf.kmesh", "SCF k-points")
    km = dos_kmesh(norm)
    if km:
        over("max_kpoints_scf", km[0] * km[1] * km[2], "dos.kmesh", "DOS k-points")
    over("max_kpoints_bands", path_kpoints(norm), "bands.path", "k-points on the path")
    over("max_bands", norm["bands"]["nbnd"], "bands.nbnd", "number of bands")


def _check_pseudos(norm, out, pseudos):
    if pseudos is None:
        out.note("pseudo.unchecked", "species", "pseudopotential files not checked (no library given): spin-orbit, "
                 "projections and the number of electrons are checked when the run is prepared")
        return
    try:
        empty = len(pseudos) == 0
    except TypeError:                                   # a lookup function: its size is not known
        empty = False
    if empty:
        out.err("pseudo.library_empty", "species", "the pseudopotential library on this server is empty: an "
                "administrator adds the UPF files (docs/QE_SERVER.md, \"Pseudopotentials\")")
        return
    functionals = set()
    soc = norm["spin"] == "soc"
    ecutwfc, ecutrho = norm["cutoffs"]["ecutwfc"], norm["cutoffs"]["ecutrho"] or 4 * norm["cutoffs"]["ecutwfc"]
    any_full = soc and any(((_pseudo_lookup(pseudos, s["pseudo"]) or {}).get("relativistic") or "").lower() == "full"
                           or bool((_pseudo_lookup(pseudos, s["pseudo"]) or {}).get("has_so"))
                           for s in norm["species"])
    for s in norm["species"]:
        where = f"species.{s['label']}.pseudo"
        info = _pseudo_lookup(pseudos, s["pseudo"])
        if not info:
            out.err("pseudo.unknown", where, f"{s['pseudo']} is not in the pseudopotential library: choose another "
                    f"{s['element']} file, or ask the administrator to add this one")
            continue
        el = info.get("element")
        if el and s["element"] and el.strip().capitalize() != s["element"]:
            out.err("pseudo.element", where, f"{s['pseudo']} is a pseudopotential of {el}, not of {s['element']}")
        rel = (info.get("relativistic") or "").lower()
        full = rel == "full" or bool(info.get("has_so"))
        if soc and not full and any_full:
            # pw.x runs a mixed set: this species simply gets no spin-orbit term (e.g. Eu 4f7, L = 0, where
            # no fully relativistic file is in the libraries); the others keep theirs.
            out.warn("pseudo.scalar_in_soc", where, f"{s['pseudo']} is {rel or 'scalar'}-relativistic: pw.x "
                     f"treats {s['label']} without spin-orbit coupling (the other species keep it)")
        elif soc and not full:
            out.err("pseudo.not_relativistic", where, f"spin-orbit coupling needs fully relativistic "
                    f"pseudopotentials; {s['pseudo']} is {rel or 'scalar'}-relativistic")
        elif full and norm["spin"] == "noncollinear":
            out.note("pseudo.relativistic_without_soc", where, f"{s['pseudo']} is fully relativistic; without "
                     "spin-orbit coupling pw.x uses its scalar-relativistic average")
        elif full and not soc:
            # pw.x (7.x, average_pp) averages a fully relativistic file only for a non-collinear run; with no spin or
            # collinear spin it stops: "Fully relativistic PPs, need spin-orbit calc."
            twin = scalar_twin(pseudos, s["pseudo"])
            out.err("pseudo.relativistic_without_soc", where, f"pw.x needs spin-orbit coupling for this fully "
                    f"relativistic file ({s['pseudo']}); use the scalar-relativistic one"
                    + (f": {twin}" if twin else f" (no scalar-relativistic {s['element']} file of the same name in "
                       "the library: choose another)"))
        wf = info.get("wavefunctions") or []
        if not wf:
            out.err("pseudo.no_wavefunctions", where, f"{s['pseudo']} has no atomic wavefunctions (PP_CHI): "
                    "projwfc.x cannot project, so SKFitter would get no orbital weights - choose another file")
        elif s["element"] in F_ELEMENTS and not any(w.get("l") == 3 for w in wf) and all(w.get("l", 0) >= 0 for w in wf):
            out.warn("pseudo.no_f", where, f"{s['pseudo']} has no f wavefunction: the bands are fine, but SKFitter "
                     "cannot show or start the f orbitals from the projections")
        if info.get("functional"):
            functionals.add(_functional_key(info["functional"]))
        wc, rc = float(info.get("wfc_cutoff") or 0), float(info.get("rho_cutoff") or 0)
        tested = _library_cutoffs(pseudos, s["pseudo"])      # a library's tested cutoffs beat the file's header
        if tested:
            wc, rc = tested
        if wc and ecutwfc < wc:
            out.warn("cutoff.below_suggested", "cutoffs.ecutwfc", f"ecutwfc {ecutwfc} Ry is below the {wc:g} Ry "
                     f"suggested for {s['pseudo']}")
        elif wc and (norm.get("relax") or {}).get("cell") and ecutwfc < PULAY_FACTOR * wc:
            out.warn("cutoff.pulay", "cutoffs.ecutwfc", f"ecutwfc {ecutwfc} Ry is below {PULAY_FACTOR:g} x the {wc:g} Ry "
                     f"suggested for {s['pseudo']}: a cell relaxation then feels a Pulay stress (the cell comes out too "
                     f"small) - about {PULAY_FACTOR * wc:.0f} Ry or more")
        if rc and ecutrho < rc:
            out.warn("cutoff.below_suggested", "cutoffs.ecutrho", f"ecutrho {ecutrho} Ry is below the {rc:g} Ry "
                     f"suggested for {s['pseudo']}")
        if (info.get("pseudo_type") or "").upper() in ("US", "PAW") and ecutrho < 8 * ecutwfc - 1e-9:
            out.warn("cutoff.ratio", "cutoffs.ecutrho", f"{s['pseudo']} is {info['pseudo_type']}: ecutrho is "
                     f"usually 8-12 x ecutwfc ({8 * ecutwfc:g}-{12 * ecutwfc:g} Ry)")
    _note_starting_charges(norm, out, pseudos)
    if len(functionals) > 1:
        out.warn("pseudo.functionals", "species", "the pseudopotentials were made with different functionals ("
                 + ", ".join(sorted(functionals)) + "): pw.x stops unless extra.system.input_dft is set")


def _note_starting_charges(norm, out, pseudos) -> None:
    """The Check's notes on the starting charges: the species corrected (and why), and the files that could not be
    checked (no PP_RHOATOM)."""
    if norm.get("starting_charge") == "off":
        return
    _, why = starting_charges(norm, pseudos)
    if why:
        out.note("pseudo.starting_charge", "species", "starting charges set so each species starts from its own "
                 "valence (pw.x scales the total otherwise): " + "; ".join(
                     f"{w['label']} - {w['pseudo']} holds {w['charge']:.4f} of {w['valence']:g} electrons, "
                     f"starting_charge {w['starting_charge']:.4f}" for w in why)
                 + " (species.<label>.starting_charge overrides; starting_charge: off leaves them out)")
    skipped = [s["label"] for s in norm["species"] if s.get("starting_charge", "auto") == "auto"
               and (_pseudo_lookup(pseudos, s["pseudo"]) or {}).get("z_valence") is not None
               and (_pseudo_lookup(pseudos, s["pseudo"]) or {}).get("rhoatom_charge") is None]
    if skipped:
        out.note("pseudo.no_rhoatom", "species", f"{', '.join(skipped)}: the file has no atomic density "
                 "(PP_RHOATOM) - its starting charge is not checked")


def _library_cutoffs(pseudos, name):
    """The lowest (ecutwfc, ecutrho) that a library source (SSSP, PseudoDojo, ...) recommends for this file - its
    normal cutoffs or its lowest tested level (PseudoDojo's "low" hint, which the Fast protocol uses) - or None."""
    best = None
    for table in (getattr(pseudos, "sources", None) or {}).values():
        for entry in table.values():
            if entry.get("file") != name or not entry.get("ecutwfc"):
                continue
            pairs = [(float(entry["ecutwfc"]), float(entry.get("ecutrho") or 0))]
            pairs += [(float(a), float(b)) for a, b in (entry.get("hints") or {}).values()]
            for pair in pairs:
                best = pair if best is None or pair[0] < best[0] else best
    return best


def _functional_key(f: str) -> str:
    t = f.upper().replace("-", " ")
    if "PBESOL" in t or "PSX" in t:
        return "PBEsol"
    if "PBE" in t or ("PBX" in t and "PBC" in t):
        return "PBE"
    if "PZ" in t or ("SLA" in t and "PW" in t and "PBX" not in t) or "LDA" in t:
        return "LDA"
    return f.strip()


def _check_hubbard_v(norm, out):
    """DFT+U+V (prayoga_dft.hubbard_v): every rule finds pairs inside QE's 3x3x3 supercell; a split magnetic species
    (Ni1 / Ni2) with V on one label only; QE's forces / stress for the projector when the recipe relaxes."""
    hub = norm["hubbard"]
    if hub["projector"] == "norm-atomic" and norm.get("relax"):
        out.err("hubbard.projector", "hubbard.projector", "relax: QE has no Hubbard forces or stress for norm-atomic "
                "projectors (atomic or ortho-atomic)")
    rules = hub.get("v") or []
    if not rules:
        return
    from .hubbard_v import v_pairs
    try:
        pairs = v_pairs(norm)
    except ValueError as exc:
        out.err("hubbard.v.pairs", "hubbard.v", str(exc))
        return
    if any(c is None for c in (cell_vectors(norm["structure"]["lattice"]),)):
        return
    n = {}
    for mi, mj, *_ in pairs:
        n[(mi, mj)] = n.get((mi, mj), 0) + 1
    out.note("hubbard.v", "hubbard.v", "V pairs written for pw.x: " + ", ".join(
        f"{a} - {b}: {k}" for (a, b), k in n.items()) + " (both directions)")
    named = {_HUBBARD_MANIFOLD.match(m).group(1) for r in rules for m in r["pair"]}
    by_element: dict = {}
    for s in norm["species"]:
        by_element.setdefault(s["element"], []).append(s["label"])
    for el, labs in by_element.items():
        if len(labs) > 1 and named & set(labs):
            for lab in labs:
                if lab not in named and any(k.startswith(f"{lab}-") for k in hub["u"]):
                    out.warn("hubbard.v.split", "hubbard.v", f"{lab} has U but no V while "
                             f"{', '.join(sorted(named & set(labs)))} has V: the same element split into species (a "
                             "magnetic sublattice) usually gets the same V rules")


def _check_physics(norm, out, pseudos):
    st = norm["structure"]
    cell = cell_vectors(st["lattice"])
    cart = cartesian_positions(norm)
    occ = norm["occupations"]
    ecutwfc, ecutrho = norm["cutoffs"]["ecutwfc"], norm["cutoffs"]["ecutrho"]
    spin = norm["spin"]
    if ecutrho is not None and ecutrho < 4 * ecutwfc - 1e-9:
        out.err("cutoff.ecutrho", "cutoffs.ecutrho", f"ecutrho must be at least 4 x ecutwfc ({4 * ecutwfc:g} Ry)")
    if ecutwfc is not None and ecutwfc < 20:
        out.warn("cutoff.low", "cutoffs.ecutwfc", f"ecutwfc {ecutwfc} Ry is very low for any pseudopotential")
    vac = []
    if cell is not None and cart is not None:
        if len(cart):
            d, i, j = min_distance(cell, cart)
            if d < 0.5:
                out.err("atoms.overlap", f"structure.atoms.{i + 1}", f"atoms {i + 1} and {j + 1} are {d:.2f} Angstrom "
                        "apart (or an atom meets its own periodic image): check the positions and their units")
            elif d < 0.9 and not any(norm["species"][k]["element"] == "H" for k in range(len(norm["species"]))):
                out.warn("atoms.close", f"structure.atoms.{i + 1}", f"atoms {i + 1} and {j + 1} are only {d:.2f} "
                         "Angstrom apart")
        vac = vacuum_axes(cell, cart)
        if vac:
            out.note("structure.vacuum", "structure", "vacuum along lattice vector(s) "
                     + ", ".join(str(v + 1) for v in vac) + ": treated as a layer / wire / molecule (one k-point along "
                     "the vacuum). In 2D layers the lowest empty bands near Gamma can be vacuum (free-electron-like) "
                     "states: fit with 'model states only' in SKFitter")
        km = norm["scf"]["kmesh"]
        if km is None:
            km = auto_kmesh(cell, norm["scf"]["kspacing"], vac)
            norm["scf"]["kmesh"] = km
            out.note("scf.kmesh_auto", "scf.kmesh", f"k-mesh {km[0]} x {km[1]} x {km[2]} from a spacing of "
                     f"{norm['scf']['kspacing']} 1/Angstrom")
        b = reciprocal_vectors(cell)
        limit = 0.3 if occ["kind"] == "smearing" else 0.5
        for ax in range(3):
            if ax in vac:
                if km[ax] > 1:
                    out.warn("kmesh.vacuum", "scf.kmesh", f"{km[ax]} k-points along lattice vector {ax + 1}, which "
                             "is vacuum: 1 is enough and much cheaper")
                continue
            spacing = np.linalg.norm(b[ax]) / km[ax]
            if spacing > limit:
                out.warn("kmesh.coarse", "scf.kmesh", f"k-mesh is coarse along b{ax + 1} ({spacing:.2f} 1/Angstrom "
                         f"between points; under {limit} is advisable{' for a metal' if limit == 0.3 else ''})")
        if norm["bands"]["path"]["units"] == "crystal_b":
            for p_i, p in enumerate(norm["bands"]["path"]["points"], 1):
                if any(abs(p["k"][ax]) > 1e-8 for ax in vac):
                    out.warn("path.vacuum", f"bands.path.points.{p_i}", "this path point goes along a vacuum "
                             "direction, where the bands are flat")
                    break
    elif cell is None:
        out.note("structure.unchecked", "structure.lattice", "this lattice is not drawn here: atom distances and the "
                 "k-mesh are not checked")
        if norm["scf"]["kmesh"] is None:
            out.err("scf.kmesh", "scf.kmesh", "give scf.kmesh (the k-mesh cannot be chosen for this lattice)")
    if norm["dos"]:
        dkm = dos_kmesh(norm)
        if dkm is None:
            out.err("dos.kmesh", "dos.kmesh", "give dos.kmesh (the k-mesh cannot be chosen for this lattice)")
        else:
            out.note("dos.kmesh", "dos", f"density of states on a {dkm[0]} x {dkm[1]} x {dkm[2]} k-mesh (pw.x nscf, "
                     f"then projwfc.x with a Gaussian broadening of {norm['dos']['degauss']:g} Ry)")
            km = norm["scf"]["kmesh"] or scf_kmesh(norm)
            if km and dkm[0] * dkm[1] * dkm[2] < km[0] * km[1] * km[2]:
                out.warn("dos.coarse", "dos.kmesh", f"the DOS k-mesh ({dkm[0]} x {dkm[1]} x {dkm[2]}) is coarser than "
                         f"the SCF one ({km[0]} x {km[1]} x {km[2]}): a DOS needs a denser mesh")
        if norm["dos"]["degauss"] and norm["dos"]["degauss"] > 0.05:
            out.warn("dos.degauss", "dos.degauss", f"a broadening of {norm['dos']['degauss']:g} Ry "
                     f"({norm['dos']['degauss'] * 13.6057:.2f} eV) smooths away most features")
    pts = norm["bands"]["path"]["points"]
    if pts and any(not p["label"] for p in pts):
        out.warn("path.labels", "bands.path.points", "path points without a label: SKFitter's band plot shows "
                 "labels at the nodes (G, X, K, ...)")
    if pts and pts[-1]["n"] != 1:
        out.note("path.last", "bands.path.points", "the count of the last path point is not used")
    # spin and magnetism
    mags = [s["starting_magnetization"] for s in norm["species"] if s["starting_magnetization"]]
    if spin == "collinear" and not mags and "tot_magnetization" not in norm["extra"]["system"]:
        out.warn("spin.no_moment", "spin", "collinear spins without any starting_magnetization: the run will end "
                 "non-magnetic")
    if spin in ("none", "soc") and mags and spin == "none":
        out.warn("spin.ignored", "species", "starting_magnetization is ignored without spin (spin: none)")
    if spin == "collinear" and occ["kind"] == "fixed" and "tot_magnetization" not in norm["extra"]["system"]:
        out.err("occupations.fixed_spin", "occupations.kind", "fixed occupations with collinear spins need "
                "extra.system.tot_magnetization; or use smearing")
    if occ["kind"] == "smearing" and occ["degauss"] and occ["degauss"] > 0.05:
        out.warn("occupations.degauss", "occupations.degauss", f"degauss {occ['degauss']} Ry is large (smears the "
                 "bands near the Fermi level)")
    # convergence
    conv = norm["scf"]["conv_thr"] or norm["electrons"]["conv_thr"]
    if conv > 1e-6:
        out.warn("electrons.conv_thr", "electrons.conv_thr", f"conv_thr {conv:g} is loose (1e-8 ... 1e-10 is usual)")
    # hybrid functionals: no non-self-consistent bands run
    dft = str(norm["extra"]["system"].get("input_dft", "")).lower()
    if dft and any(dft.startswith(h) for h in HYBRID_FUNCTIONALS):
        out.err("extra.hybrid", "extra.system.input_dft", f"{dft}: hybrid functionals cannot run the bands step "
                "(calculation='bands') of this recipe")
    if norm["hubbard"]:
        for k, u in norm["hubbard"]["u"].items():
            if u > 10:
                out.warn("hubbard.large", f"hubbard.u.{k}", f"U = {u} eV is unusually large")
        _check_hubbard_v(norm, out)
    # electrons and bands
    nelec = valence_electrons(norm, pseudos) if pseudos is not None else None
    n_occ = occupied_bands(norm, nelec)
    if nelec is not None:
        if occ["kind"] == "fixed" and spin in ("none",) and abs(nelec / 2 - round(nelec / 2)) > 1e-6:
            out.warn("occupations.odd", "occupations.kind", f"{nelec:g} valence electrons (odd) with fixed "
                     "occupations: a half-filled band is a metal - use smearing")
        nb = norm["bands"]["nbnd"]
        if nb is not None and nb <= n_occ:
            out.err("bands.too_few", "bands.nbnd", f"nbnd {nb} is not more than the {n_occ} occupied bands "
                    f"({nelec:g} electrons{', spinor bands' if spin in ('soc', 'noncollinear') else ''})")
        elif nb is not None and nb - n_occ < 4:
            out.warn("bands.few_empty", "bands.nbnd", f"only {nb - n_occ} empty bands above the {n_occ} occupied "
                     "ones: SKFitter's 'bands above' window has little to fit")
        if nb is None:
            nb_auto = auto_nbnd(n_occ, atomic_orbitals(norm, pseudos))
            out.note("bands.auto", "bands.nbnd", f"nbnd: {nb_auto} ({n_occ} occupied + {nb_auto - n_occ} empty)")
        nbs = norm["scf"]["nbnd"]
        if nbs is not None and nbs < n_occ:
            out.err("scf.too_few", "scf.nbnd", f"scf nbnd {nbs} is less than the {n_occ} occupied bands")
        elif nbs is not None and occ["kind"] == "smearing" and nbs <= n_occ:
            out.warn("scf.few_empty", "scf.nbnd", "with smearing the SCF needs some empty bands")
    elif norm["bands"]["nbnd"] is None:
        if pseudos is not None:
            out.err("bands.nbnd", "bands.nbnd", "nbnd 'auto' needs the valence charges of the pseudopotentials: "
                    "give bands.nbnd")
        else:
            out.note("bands.nbnd", "bands.nbnd", "nbnd 'auto' is set when the run is prepared")


# ================================================================================================ rendering
def render_inputs(recipe, *, prefix: str = "pwscf", outdir: str = "./tmp", pseudo_dir: str = "./pseudo",
                  pseudos=None, max_seconds: Optional[float] = None, limits: Optional[Mapping] = None) -> dict:
    """The three inputs {'scf.in', 'qe_bands.in', 'projwfc.in'} of a recipe (and, with a dos field, 'dos_nscf.in' and
    'dos_projwfc.in'); RecipeError when check_recipe finds
    errors. prefix / outdir / pseudo_dir / max_seconds are the runner's, never the recipe's."""
    if not _SAFE_PREFIX.match(prefix):
        raise ValueError(f"prefix {prefix!r}: letters, digits, _ and - only")
    for name, value in (("outdir", outdir), ("pseudo_dir", pseudo_dir)):
        if not value or any(c in value for c in "'\"\n\r!"):
            raise ValueError(f"{name} {value!r} cannot be written into a namelist")
    issues = check_recipe(recipe, pseudos=pseudos, limits=limits)
    if errors(issues):
        raise RecipeError(issues)
    norm, _ = normalize(recipe)
    st = norm["structure"]
    cell = cell_vectors(st["lattice"])
    if norm["scf"]["kmesh"] is None:                        # check_recipe guarantees a cell here
        cart = cartesian_positions(norm)
        norm["scf"]["kmesh"] = auto_kmesh(cell, norm["scf"]["kspacing"], vacuum_axes(cell, cart))
    if norm["bands"]["nbnd"] is None:
        n_occ = occupied_bands(norm, valence_electrons(norm, pseudos) if pseudos is not None else None)
        if n_occ is None:
            raise RecipeError([Issue("error", "bands.nbnd", "bands.nbnd",
                                     "nbnd 'auto' needs the pseudopotential library: give bands.nbnd")])
        norm["bands"]["nbnd"] = auto_nbnd(n_occ, atomic_orbitals(norm, pseudos))

    big_scf = False
    if "disk_io" not in norm["extra"]["control"]:
        est = estimate_size(recipe, pseudos)
        big_scf = (est.get("scf_wavefunctions_mb") or 0) > DISK_IO_MB

    def control(calc):
        lines = [f"  calculation = '{calc}'", f"  prefix = '{prefix}'", f"  outdir = '{outdir}'",
                 f"  pseudo_dir = '{pseudo_dir}'", "  verbosity = 'high'"]
        if big_scf and calc in ("scf", "relax", "vc-relax"):     # keep the wavefunctions on disk, not all k-points in memory
            lines.append("  disk_io = 'medium'")
        if calc in ("relax", "vc-relax"):
            rel = norm["relax"]
            lines += [f"  forc_conv_thr = {_fortran(float(rel['forc_conv_thr']))}",
                      f"  etot_conv_thr = {_fortran(float(rel['etot_conv_thr']))}", f"  nstep = {int(rel['nstep'])}"]
        if max_seconds:
            lines.append(f"  max_seconds = {_fortran(float(max_seconds))}")
        lines += [f"  {k} = {_fortran(v)}" for k, v in norm["extra"]["control"].items()]
        return "&CONTROL\n" + "\n".join(lines) + "\n/\n"

    charges = starting_charges(norm, pseudos)[0] if pseudos is not None else {}
    from_file = str(norm["extra"]["electrons"].get("startingpot", "")).strip("'\"").lower() == "file"

    def system(nbnd, atomic_start=False):
        lat = st["lattice"]
        lines = [f"  ibrav = {lat['ibrav']}"]
        if lat["style"] == "celldm":
            lines += [f"  celldm({i}) = {_fortran(float(v))}" for i, v in sorted(lat["celldm"].items())]
        elif lat["style"] == "abc":
            lines += [f"  {k} = {_fortran(float(lat['abc'][k]))}" for k in ("a", "b", "c", "cosab", "cosac", "cosbc")
                      if k in lat["abc"]]
        lines += [f"  nat = {len(st['atoms'])}", f"  ntyp = {len(norm['species'])}"]
        spin = norm["spin"]
        if spin == "collinear":
            lines.append("  nspin = 2")
        elif spin in ("noncollinear", "soc"):
            lines.append("  noncolin = .true.")
            if spin == "soc":
                lines.append("  lspinorb = .true.")
        if spin != "none":
            for i, s in enumerate(norm["species"], 1):
                if s["starting_magnetization"] is not None:
                    lines.append(f"  starting_magnetization({i}) = {_fortran(float(s['starting_magnetization']))}")
                if spin in ("noncollinear", "soc"):
                    for ang in ("angle1", "angle2"):
                        if s[ang] is not None:
                            lines.append(f"  {ang}({i}) = {_fortran(float(s[ang]))}")
        if atomic_start and not from_file:          # the runs that start from atomic charges (scf, relax)
            for i, s in enumerate(norm["species"], 1):
                if s["label"] in charges:
                    lines.append(f"  starting_charge({i}) = {_fortran(float(round(charges[s['label']], 8)))}")
        cut = norm["cutoffs"]
        lines.append(f"  ecutwfc = {_fortran(cut['ecutwfc'])}")
        if cut["ecutrho"] is not None:
            lines.append(f"  ecutrho = {_fortran(cut['ecutrho'])}")
        if nbnd is not None:
            lines.append(f"  nbnd = {nbnd}")
        occ = norm["occupations"]
        lines.append(f"  occupations = '{occ['kind']}'")
        if occ["kind"] == "smearing":
            lines += [f"  smearing = '{occ['smearing']}'", f"  degauss = {_fortran(float(occ['degauss']))}"]
        lines += [f"  {k} = {_fortran(v)}" for k, v in norm["extra"]["system"].items()]
        return "&SYSTEM\n" + "\n".join(lines) + "\n/\n"

    def electrons(run):
        el = norm["electrons"]
        conv = norm[run]["conv_thr"] or el["conv_thr"]
        full = norm[run]["diago_full_acc"] if norm[run]["diago_full_acc"] is not None else el["diago_full_acc"]
        lines = [f"  conv_thr = {_fortran(float(conv))}", f"  mixing_beta = {_fortran(float(el['mixing_beta']))}"]
        if full:
            lines.append("  diago_full_acc = .true.")
        diag = norm["bands"].get("diagonalization") if run == "bands" else None
        if diag:
            lines.append(f"  diagonalization = {_fortran(diag)}")
        lines += [f"  {k} = {_fortran(v)}" for k, v in norm["extra"]["electrons"].items()
                  if not (diag and k == "diagonalization")]
        lad = norm.get("convergence")
        if lad and run == "scf":                       # the ladder: pw.x keeps going; the runner decides
            lines += [f"  electron_maxstep = {int(lad['max_iterations'])}", "  scf_must_converge = .false."]
        return "&ELECTRONS\n" + "\n".join(lines) + "\n/\n"

    def cards(fixed=()):
        lines = ["ATOMIC_SPECIES"]
        lines += [f"  {s['label']} {_fortran(float(s['mass']))} {s['pseudo']}" for s in norm["species"]]
        if st["lattice"]["ibrav"] == 0:
            lines.append("CELL_PARAMETERS angstrom")
            lines += ["  " + " ".join(_coord(x) for x in v) for v in st["lattice"]["vectors"]]
        lines.append(f"ATOMIC_POSITIONS {st['positions']}")
        lines += [f"  {a['species']} " + " ".join(_coord(x) for x in a["position"]) + ("  0 0 0" if i in fixed else "")
                  for i, a in enumerate(st["atoms"])]
        if norm["hubbard"] and (norm["hubbard"]["u"] or norm["hubbard"].get("v")):
            lines.append(f"HUBBARD {{{norm['hubbard']['projector']}}}")
            lines += [f"  U {k} {_fortran(float(v))}" for k, v in norm["hubbard"]["u"].items()]
            if norm["hubbard"].get("v"):                    # DFT+U+V: the V lines from the structure (hubbard_v)
                from .hubbard_v import v_lines
                lines += v_lines(norm, _fortran)
        return "\n".join(lines) + "\n"

    km, ks = norm["scf"]["kmesh"], norm["scf"]["kshift"]
    k_scf = f"K_POINTS automatic\n  {km[0]} {km[1]} {km[2]} {ks[0]} {ks[1]} {ks[2]}\n"
    path = norm["bands"]["path"]
    k_path = [f"K_POINTS {path['units']}", str(len(path["points"]))]
    for p in path["points"]:
        k_path.append("  " + " ".join(_coord(x) for x in p["k"]) + f" {p['n']}" + (f" ! {p['label']}" if p["label"]
                                                                                    else ""))
    k_bands = "\n".join(k_path) + "\n"
    scf = control("scf") + system(norm["scf"]["nbnd"], True) + electrons("scf") + cards() + k_scf
    bands = control("bands") + system(norm["bands"]["nbnd"]) + electrons("bands") + cards() + k_bands
    proj = ("&PROJWFC\n" + f"  prefix = '{prefix}'\n" + f"  outdir = '{outdir}'\n" + "  filproj = 'qe_proj'\n"
            + f"  lsym = {_fortran(norm['projwfc']['lsym'])}\n" + f"  DeltaE = {_fortran(float(norm['projwfc']['deltae']))}\n"
            + "/\n")
    out = {"scf.in": scf, "qe_bands.in": bands, "projwfc.in": proj}
    if norm["relax"]:                    # pw.x 'relax' first; the runner puts its final positions into the others
        cell = norm["relax"].get("cell")
        if cell:                         # 'vc-relax': the cell too; the runner puts the final cell into the others
            cell_nl = ("&CELL\n  cell_dynamics = 'bfgs'\n" + f"  cell_dofree = '{cell['cell_dofree']}'\n"
                       + f"  press = {_fortran(float(cell['press']))}\n"
                       + f"  press_conv_thr = {_fortran(float(cell['press_conv_thr']))}\n"
                       + f"  cell_factor = {_fortran(float(cell['cell_factor']))}\n/\n")
            out[RELAX_INPUT] = (control("vc-relax") + system(norm["scf"]["nbnd"], True) + electrons("scf")
                                + "&IONS\n  ion_dynamics = 'bfgs'\n/\n" + cell_nl + cards(set(relax_fixed_atoms(norm)))
                                + k_scf)
        else:
            out[RELAX_INPUT] = (control("relax") + system(norm["scf"]["nbnd"], True) + electrons("scf")
                                + "&IONS\n  ion_dynamics = 'bfgs'\n/\n" + cards(set(relax_fixed_atoms(norm))) + k_scf)
    if norm["dos"]:                      # pw.x nscf on a uniform mesh after the path (its XML is copied by then)
        dkm = dos_kmesh(norm)
        d = norm["dos"]
        k_dos = f"K_POINTS automatic\n  {dkm[0]} {dkm[1]} {dkm[2]} 0 0 0\n"
        out["dos_nscf.in"] = control("nscf") + system(norm["bands"]["nbnd"]) + electrons("bands") + cards() + k_dos
        out["dos_projwfc.in"] = ("&PROJWFC\n" + f"  prefix = '{prefix}'\n" + f"  outdir = '{outdir}'\n"
                                 + "  filproj = 'qe_dosproj'\n" + f"  filpdos = '{DOS_FILPDOS}'\n"
                                 + "  ngauss = 0\n" + f"  degauss = {_fortran(float(d['degauss']))}\n"
                                 + f"  DeltaE = {_fortran(float(d['deltae']))}\n" + "/\n")
    return out


# ================================================================================================ size estimate
# The run-time model, calibrated in the QE-5 pilot (the six ready-made recipes on 2 MPI processes and hBN on 1, 2 and
# 4, Quantum ESPRESSO 7.5 in the Docker QE worker on a laptop; real / model between 0.74 and 1.11):
#
#   work    = spins x spinor x (SCF_ITERATIONS x nk_irr x nbnd_scf x u(nbnd_scf) + BANDS_FACTOR x nk_path x nbnd x u(nbnd))
#   u(nb)   = N_s log2 N_s + ORTHO_FACTOR x npw x nb       (one band at one k-point, one iteration)
#   seconds = TIME_BASE_S + work x TIME_PER_WORK_S / nprocs ** TIME_PARALLEL_EXP
#
# N_s: points of the smooth FFT grid (wavefunctions; as pw.x chooses it), nk_irr: SCF k-points after symmetry (as
# pw.x counts them; irreducible_kpoints), nk_path: k-points of the bands run. A bands k-point costs about BANDS_FACTOR
# SCF iterations (tight threshold, many Davidson steps). TIME_PARALLEL_EXP: hBN took 118 / 76 / 63 s on 1 / 2 / 4
# processes of that laptop (exponent 0.47); a server with more physical cores scales better (to be measured, B5).
# ORTHO_FACTOR (D-1 pilot, Oct 2026: defect supercells of 32 and 63 atoms on 8 processes): the FFTs alone gave 2.6-7 x
# too little time for cells with 100-250 bands; the orthogonalisation and subspace work (npw x nbnd per band) fitted
# both the SCF iterations and the bands runs of hBN C_B and Si V_Si within 15 %. A relaxation step took 11-12 SCF
# iterations' worth (the SCF of each BFGS step and the forces).
SCF_ITERATIONS = 12
RELAX_SCF_ITERATIONS = 11           # per BFGS step of a relaxation (its SCF from the previous step's density, forces)
ORTHO_FACTOR = 11.5                 # with TIME_PER_WORK_S fitted to both pilots; the QE-5 recipes: 1.0-1.3 x before
BANDS_FACTOR = 6.0
CG_FACTOR = 3.0                     # bands.diagonalization cg against Davidson (a rough factor; pw.x runs vary)
TIME_BASE_S = 5.0
TIME_PER_WORK_S = 2.7e-9            # seconds per unit of work on one process (3.74e-9 before the ORTHO term, D-1)
TIME_PARALLEL_EXP = 0.5
# projwfc.x (serial: the runner starts it without MPI) after the bands run and after a DOS nscf: PROJWFC_BASE_S of
# start-up plus PROJWFC_S_PER_UNIT x k-points x bands x plane waves (x spins). Measured 2 Jan 2027, QE 7.5 on one core:
# silicon cells of 2, 8 and 16 atoms, 41-449 path points, 8-64 bands, 749-4563 plane waves - 2.0-5.6 s, the model
# within 0.5 s (the timer's step; 16 atoms on 121 points: 5.6 s, model 5.9 s). Small cells: the start-up; a large
# interface cell: minutes. The bands' projwfc.x
# start-up is already in TIME_BASE_S (the QE-5 pilot's times were whole runs); a DOS adds a second one.
PROJWFC_BASE_S = 2.0
PROJWFC_S_PER_UNIT = 1.1e-7
DISK_IO_MB = 1000.0                 # SCF wavefunctions of all k-points above this: disk_io = 'medium' (kept on disk)


def good_fft_size(n: int) -> int:
    """The smallest n' >= n whose only prime factors are 2, 3 and 5 (the FFT sizes pw.x uses)."""
    n = max(1, int(n))
    while True:
        m = n
        for p in (2, 3, 5):
            while m % p == 0:
                m //= p
        if m == 1:
            return n
        n += 1


def fft_grid_for(cell: np.ndarray, ecut_ry: float) -> list:
    """The FFT grid pw.x uses for a cutoff (Ry) in this cell (Angstrom rows)."""
    gmax = math.sqrt(ecut_ry)                                   # 1/bohr
    return [good_fft_size(int(math.ceil(2 * gmax * np.linalg.norm(v) / BOHR_ANGSTROM / (2 * math.pi) - 1e-9)))
            for v in cell]


def lattice_rotations(cell: np.ndarray, tol: float = 1e-5) -> np.ndarray:
    """The integer matrices W (fractional coordinates, x' = W x) that keep the lattice: W^T G W = G, G = A A^T."""
    import itertools
    G = cell @ cell.T
    w = np.array(list(itertools.product((-1, 0, 1), repeat=9)), dtype=int).reshape(-1, 3, 3)
    w = w[np.abs(np.round(np.linalg.det(w))) == 1]
    gw = np.einsum("nji,jk,nkl->nil", w, G, w)
    return w[np.all(np.abs(gw - G) < tol * max(1.0, float(np.abs(G).max())), axis=(1, 2))]


def crystal_rotations(cell: np.ndarray, frac, types, tol: float = 1e-3) -> list:
    """The rotations of the space group (with any fractional translation): W of lattice_rotations that map every atom
    onto an atom of the same type (tol in Angstrom)."""
    frac = np.asarray(frac, float) % 1.0
    types = np.asarray(types)
    out = []
    for W in lattice_rotations(cell):
        rot = frac @ W.T
        for j in np.where(types == types[0])[0]:
            new = (rot + frac[j] - rot[0]) % 1.0
            ok = True
            for i in range(len(frac)):
                d = new[i] - frac[types == types[i]]
                d -= np.round(d)
                if np.min(np.linalg.norm(d @ cell, axis=1)) > tol:
                    ok = False
                    break
            if ok:
                out.append(W)
                break
    return out


def irreducible_kpoints(norm: Mapping, cell: np.ndarray, kmesh, kshift=None) -> Optional[int]:
    """SCF k-points after symmetry, as pw.x counts them: the points of the (shifted) Monkhorst-Pack mesh up to the
    crystal's rotations and, unless the spins are non-collinear, time reversal (k ~ -k). Species labels tell atoms
    apart (Fe1 / Fe2 of an antiferromagnet differ). The same counts as spglib's get_ir_reciprocal_mesh, without it.
    None when the positions are not known."""
    import itertools
    cart = cartesian_positions(norm)
    if cart is None:
        return None
    frac = cart @ np.linalg.inv(cell)
    labels = [a["species"] for a in norm["structure"]["atoms"]]
    names = sorted(set(labels))
    types = [names.index(lab) for lab in labels]
    mesh = np.array([int(k) for k in kmesh])
    shift = np.array([0.5 if x else 0.0 for x in (kshift if kshift is not None else norm["scf"].get("kshift") or [0, 0, 0])])
    kops = [np.round(np.linalg.inv(W).T).astype(int) for W in crystal_rotations(cell, frac, types)]
    if norm["spin"] != "noncollinear":
        kops += [-K for K in kops]
    idx = np.array(list(itertools.product(*[range(n) for n in mesh])))
    k = (idx + shift) / mesh

    def index(kk):                          # mesh index of each point, -1 if it is not on the mesh
        g = kk * mesh - shift
        gi = np.round(g).astype(int)
        on = np.all(np.abs(g - gi) < 1e-6, axis=1)
        gi %= mesh
        return np.where(on, (gi[:, 0] * mesh[1] + gi[:, 1]) * mesh[2] + gi[:, 2], -1)

    images = [index(k @ K.T) for K in kops]
    rep = np.arange(len(idx))
    for _ in range(len(kops) + 1):          # smallest index of each orbit (one pass for a mesh that has the symmetry)
        new = rep.copy()
        for img in images:
            on = img >= 0
            src = np.where(on)[0]
            np.minimum.at(new, src, rep[img[on]])
            np.minimum.at(new, img[on], rep[src])
        new = new[new]
        if np.array_equal(new, rep):
            break
        rep = new
    return int(len(np.unique(rep)))


# Memory of a pw.x SCF on all its processes (MB), after Quantum ESPRESSO's own accounting (its "Dynamical RAM for"
# lines), checked against its estimate for the 292-atom twisted bilayer (22 Nov 2026: 44.6 GB on 24 processes; this
# model: 46 GB): arrays spread over the processes - wavefunctions, the beta projectors (vkb), the dense-grid arrays
# (DENSE_BYTES per grid point: densities, potentials, mixing, G-vectors) - plus the largest of the work arrays used one
# at a time: the diagonaliser's work space, the starting wavefunctions, and with PAW / ultrasoft files the augmentation
# charges on the dense grid (addusdens: G-vectors x (atoms of a species + projector pairs), unless tqr). Each process
# also needs memory of its own (program, MPI, FFT plans): PROCESS_OVERHEAD_MB measured on that run (655 MB of QE's
# arrays per process); a small cell's processes need far less (graphene on 2 processes: 43 MB of arrays each, the
# whole run well under 1 GB) - process_overhead_mb scales it: a floor plus a part that grows with the arrays, at most
# the measured value.
DENSE_BYTES = 200.0
PROCESS_OVERHEAD_MB = 750.0
PROCESS_OVERHEAD_FLOOR_MB = 150.0          # the program, MPI and its buffers on a tiny cell
PROCESS_OVERHEAD_SLOPE = 1.05              # x QE's arrays per process: 150 + 1.05 x 576 (the TBG's static) = 755


def process_overhead_mb(arrays_per_process_mb) -> float:
    """A pw.x process's own memory besides QE's arrays (MB): PROCESS_OVERHEAD_FLOOR_MB + PROCESS_OVERHEAD_SLOPE x its
    share of the arrays, at most PROCESS_OVERHEAD_MB (measured on the 292-atom cell); the full value when unknown."""
    if arrays_per_process_mb is None or arrays_per_process_mb < 0:
        return PROCESS_OVERHEAD_MB
    return min(PROCESS_OVERHEAD_MB, PROCESS_OVERHEAD_FLOOR_MB + PROCESS_OVERHEAD_SLOPE * float(arrays_per_process_mb))
DIAG_WORK = {"david": None, "rmm-davidson": None, "cg": 1.0, "ppcg": 3.0, "paro": 3.0}  # x wavefunctions (None: 3 x ndim)


def _memory_parts(norm, pseudos, npw, spinor, nbands, grid, vol_b, ecutrho, all_mb) -> dict:
    """The pieces memory_need() adds up (MB, all processes together)."""
    nh, aug = {}, False
    for sp in norm["species"]:
        info = _pseudo_lookup(pseudos, sp["pseudo"]) or {}
        aug |= str(info.get("pseudo_type") or "").upper() in ("US", "PAW")
        if info.get("beta_l"):
            nh[sp["label"]] = sum(2 * int(l) + 1 for l in info["beta_l"])
        elif info.get("wavefunctions") and all(int(w.get("l", -1)) >= 0 for w in info["wavefunctions"]):
            nh[sp["label"]] = 2 * sum(2 * int(w["l"]) + 1 for w in info["wavefunctions"])   # two projectors a channel
    atoms = [a["species"] for a in norm["structure"]["atoms"]]
    nkb = sum(nh[a] for a in atoms) if all(a in nh for a in atoms) else None
    per_species = max((atoms.count(x) for x in set(atoms)), default=0)
    nhm = max(nh.values(), default=0)
    ngm = vol_b * float(ecutrho) ** 1.5 / (6 * math.pi ** 2)
    el = norm.get("extra", {}).get("electrons", {})
    diag = str(el.get("diagonalization") or "david").lower()
    ndim = int(el.get("diago_david_ndim") or 2)
    wfc = npw * spinor * nbands * 16 / 1e6
    tqr = bool(el.get("tqr"))
    return {"wavefunctions": round(wfc, 1),
            "projectors": round(npw * nkb * 16 / 1e6, 1) if nkb else None,
            "dense_grid": round(grid[0] * grid[1] * grid[2] * DENSE_BYTES / 1e6, 1),
            "all_kpoints": round(all_mb, 1) if all_mb <= DISK_IO_MB else 0.0,
            "diagonaliser": diag, "david_ndim": ndim,
            "work_space": round(wfc * (DIAG_WORK.get(diag) or 3 * ndim), 1),
            "starting_wavefunctions": round(2 * wfc, 1),
            "augmentation": (round(ngm * (per_species + nhm * (nhm + 1) // 2) * 16 / 1e6, 1)
                             if aug and not tqr else 0.0),
            "paw_or_ultrasoft": aug, "tqr": tqr}


def memory_need(estimate: Mapping, nprocs: int = 1) -> Optional[dict]:
    """The memory of the SCF on `nprocs` MPI processes (MB, all of them), from estimate_size's memory_parts:
    {total_mb, arrays_mb, largest_work (which work array is largest), processes_mb, parts}. None when not known."""
    p = (estimate or {}).get("memory_parts")
    if not p:
        return None
    static = p["wavefunctions"] + (p["projectors"] or 0.0) + p["dense_grid"] + p["all_kpoints"]
    work = {"diagonaliser work space": p["work_space"], "starting wavefunctions": p["starting_wavefunctions"],
            "augmentation charges (PAW / ultrasoft)": p["augmentation"]}
    largest = max(work, key=work.get)
    n = max(1, int(nprocs))
    arrays = static + work[largest]
    own = n * process_overhead_mb(static / n)
    return {"total_mb": round(arrays + own, 1), "arrays_mb": round(arrays, 1),
            "largest_work": largest, "largest_work_mb": work[largest], "processes_mb": round(own, 1),
            "nprocs": n, "parts": dict(p)}


# k-point pools (pw.x / ph.x -nk, 1.0.1): the largest divisor of the processes that is at most the step's k-points and
# keeps the memory within the worker's limit (/ POOL_MEMORY_MARGIN). In one pool the processes share each k-point's
# FFTs, which for a small cell is mostly communication: Si DFPT on the small worker (4 processes, one pool) spent ~80 %
# of its time there. Each pool holds its own copy of the grids, projectors and work arrays (memory_with_pools).
POOL_MEMORY_MARGIN = 1.2
POOL_STEPS = {"relax": "kpoints_scf_irr", "scf": "kpoints_scf_irr", "phonons": "kpoints_scf_irr",
              "bands": "kpoints_bands", "dos": "kpoints_dos_irr"}


def memory_with_pools(estimate: Mapping, nprocs: int = 1, pools: int = 1) -> Optional[dict]:
    """memory_need on ``nprocs`` processes in ``pools`` k-point pools: every array but the kept wavefunctions of all
    k-points once per pool. {total_mb, arrays_mb, processes_mb, nprocs, pools} or None."""
    need = memory_need(estimate, nprocs)
    if not need:
        return None
    k = max(1, int(pools))
    every_k = float(need["parts"].get("all_kpoints") or 0.0)
    arrays = k * (need["arrays_mb"] - every_k) + every_k
    return {"total_mb": round(arrays + need["processes_mb"], 1), "arrays_mb": round(arrays, 1),
            "processes_mb": need["processes_mb"], "nprocs": need["nprocs"], "pools": k}


def kpoint_pools(kpoints: Optional[int], nprocs: int, estimate: Optional[Mapping] = None,
                 cap_mb: Optional[float] = None, min_procs: int = 1) -> int:
    """pw.x's / ph.x's -nk for a step with ``kpoints`` k-points on ``nprocs`` processes: the largest divisor of nprocs
    that is at most kpoints, leaves at least ``min_procs`` processes in a pool and - when the memory model and
    ``cap_mb`` are known - keeps memory_with_pools x POOL_MEMORY_MARGIN within the cap. 1 without k-points."""
    n = max(1, int(nprocs))
    if not kpoints or n < 2:
        return 1
    best = 1
    for d in range(2, n + 1):
        if n % d or d > int(kpoints) or n // d < max(1, int(min_procs)):
            continue
        mem = memory_with_pools(estimate, n, d) if estimate and cap_mb else None
        if mem and mem["total_mb"] * POOL_MEMORY_MARGIN > cap_mb:
            continue
        best = d
    return best


def step_pools(estimate: Mapping, nprocs: int, cap_mb: Optional[float] = None) -> dict:
    """{step: pools} for the pw.x / ph.x steps of a run (POOL_STEPS: each by its own k-points, estimate_size's)."""
    est = estimate or {}
    out = {}
    for step, key in POOL_STEPS.items():
        nk = est.get(key) or (est.get(key.replace("_irr", "")) if key.endswith("_irr") else None)
        out[step] = kpoint_pools(nk, nprocs, est, cap_mb)
    return out


def nscf_work(estimate: Mapping, kpoints: int, nbands: int, slow: float = 1.0) -> Optional[float]:
    """The work (estimate_size's units) of a pw.x nscf on ``kpoints`` k-points with ``nbands`` bands - as a bands run
    costs it: BANDS_FACTOR x k x nbnd x u(nbnd) (the Wannier route's nscf on its full mesh). None without the
    estimate's band_unit."""
    u = (estimate or {}).get("band_unit")
    if not u or not kpoints or not nbands:
        return None
    per_band = u["spins"] * (u["fft"] + ORTHO_FACTOR * u["npw"] * int(nbands))
    return float(slow * BANDS_FACTOR * int(kpoints) * int(nbands) * per_band)


def memory_need_advice(need: Mapping) -> str:
    """What lowers the memory of a run that memory_need() finds too large."""
    p, n = need["parts"], need["nprocs"]
    tips = []
    if p["augmentation"] and need["largest_work"].startswith("augmentation"):
        tips.append(f"extra.electrons.tqr = true (real-space augmentation; the augmentation charges on the dense grid "
                    f"are the largest part here, ~{p['augmentation'] / 1024:.0f} GB - check the energies against a "
                    "run without it on a smaller cell)")
    if p["diagonaliser"] in ("david", "rmm-davidson"):
        tips.append("extra.electrons.diagonalization = 'ppcg' or 'paro' (smaller work space than Davidson; 'cg' the "
                    "smallest and slowest)")
    if n > 1:
        tips.append(f"fewer MPI processes (QE_NPROCS; ~{PROCESS_OVERHEAD_MB / 1024:.2f} GB each besides the arrays)")
    tips.append("a lower ecutrho, fewer bands or k-points, or more memory for the Quantum ESPRESSO worker (QE_MEMORY)")
    return "; ".join(tips)


def rough_seconds(estimate: Mapping, nprocs: int = 1) -> Optional[float]:
    """Wall time of the whole run (SCF, bands, projections) on `nprocs` MPI processes, from estimate_size."""
    work = (estimate or {}).get("work")
    if not work:
        return None
    return (TIME_BASE_S + work * TIME_PER_WORK_S / max(1, int(nprocs)) ** TIME_PARALLEL_EXP
            + float((estimate or {}).get("projwfc_seconds") or 0.0))


def estimate_size(recipe, pseudos=None) -> dict:
    """Rough size of the run, for limits and the time estimate: plane waves per k-point, k-points (SCF mesh; after
    symmetry; path), bands, FFT grids, memory (MB), the work of the run-time model above and its time on one process
    (serial_seconds; rough_seconds() for more processes). Values are None when the cell is not known."""
    norm, _ = normalize(recipe)
    cell = cell_vectors(norm["structure"]["lattice"])
    out = {"atoms": len(norm["structure"]["atoms"]), "volume_A3": None, "plane_waves": None, "fft_grid": None,
           "fft_smooth": None, "kpoints_scf": None, "kpoints_scf_irr": None, "kpoints_bands": path_kpoints(norm),
           "bands": norm["bands"]["nbnd"], "bands_scf": norm["scf"]["nbnd"],
           "spinor": 2 if norm["spin"] in ("soc", "noncollinear") else 1,
           "spins": 2 if norm["spin"] == "collinear" else 1, "memory_mb": None, "work": None, "serial_seconds": None,
           "kpoints_dos": None, "kpoints_dos_irr": None, "relax_steps": None, "work_relax": None}
    if cell is None or norm["cutoffs"]["ecutwfc"] is None:
        return out
    vol = abs(float(np.linalg.det(cell)))
    vol_b = vol / BOHR_ANGSTROM ** 3
    ew = norm["cutoffs"]["ecutwfc"]
    er = norm["cutoffs"]["ecutrho"] or 4 * ew
    npw = vol_b * ew ** 1.5 / (6 * math.pi ** 2)
    grid = fft_grid_for(cell, er)
    smooth = fft_grid_for(cell, min(er, 4 * ew))
    km = norm["scf"]["kmesh"]
    if km is None:
        cart = cartesian_positions(norm)
        km = auto_kmesh(cell, norm["scf"]["kspacing"], vacuum_axes(cell, cart) if cart is not None else ())
    nks = km[0] * km[1] * km[2]
    nk_irr = irreducible_kpoints(norm, cell, km)
    dkm = dos_kmesh(norm)
    if dkm:
        out["kpoints_dos"] = dkm[0] * dkm[1] * dkm[2]
        out["kpoints_dos_irr"] = irreducible_kpoints(norm, cell, dkm, [0, 0, 0])
    nb, nbs = norm["bands"]["nbnd"], norm["scf"]["nbnd"]
    if nb is None or nbs is None:
        n_occ = occupied_bands(norm, valence_electrons(norm, pseudos) if pseudos is not None else None)
        auto = auto_nbnd(n_occ, atomic_orbitals(norm, pseudos)) if n_occ is not None else None
        nb = nb if nb is not None else auto
        nbs = nbs if nbs is not None else (n_occ if n_occ is not None else nb)
    spinor, spins = out["spinor"], out["spins"]
    out.update({"volume_A3": vol, "plane_waves": int(npw), "fft_grid": grid, "fft_smooth": smooth, "kpoints_scf": nks,
                "kpoints_scf_irr": nk_irr, "bands": nb, "bands_scf": nbs})
    if nb is not None:
        wfc_mb = npw * spinor * nb * 16 / 1e6
        fft_mb = grid[0] * grid[1] * grid[2] * 16 * 12 / 1e6
        # pw.x's SCF keeps every k-point's wavefunctions in memory (disk_io 'low'), unless render_inputs switches it
        # to 'medium' for a large run; the bands runs keep them on disk
        all_mb = (nk_irr or nks) * spins * npw * spinor * (nbs or nb) * 16 / 1e6
        out["scf_wavefunctions_mb"] = round(all_mb, 1)
        out["disk_io"] = "medium" if all_mb > DISK_IO_MB else "low"
        out["memory_mb"] = round(4 * wfc_mb + fft_mb + 50 + (all_mb if all_mb <= DISK_IO_MB else 0), 1)
        out["memory_parts"] = _memory_parts(norm, pseudos, npw, spinor, nbs or nb, grid, vol_b, er, all_mb)
        n_s = smooth[0] * smooth[1] * smooth[2]
        k_scf = nk_irr if nk_irr is not None else nks
        fft = n_s * math.log2(max(n_s, 2))

        def per_band(nbands):
            return spins * spinor * (fft + ORTHO_FACTOR * npw * nbands)
        out["band_unit"] = {"fft": fft, "npw": float(npw), "spins": spins * spinor}    # nscf_work's pieces
        k_dos = (out["kpoints_dos_irr"] or out["kpoints_dos"]) if out["kpoints_dos"] else 0
        nbs_ = nbs or nb
        out["work_scf"] = float(SCF_ITERATIONS * k_scf * nbs_ * per_band(nbs_))
        # conjugate gradients (bands.diagonalization cg) takes several times Davidson's time for the same states
        slow = CG_FACTOR if norm["bands"].get("diagonalization") == "cg" else 1.0
        out["work_bands"] = float(slow * BANDS_FACTOR * out["kpoints_bands"] * nb * per_band(nb))
        out["work_dos"] = float(slow * BANDS_FACTOR * k_dos * nb * per_band(nb))
        out["work"] = out["work_scf"] + out["work_bands"] + out["work_dos"]
        rel = norm.get("relax")
        if rel:        # a guess at the BFGS steps: more free atoms, more steps (D-1: C_B in hBN 4, V_Si in 63 atoms 11)
            free = len(norm["structure"]["atoms"]) - len(relax_fixed_atoms(norm))
            steps = int(min(rel["nstep"], max(5, min(20, 3 + free // 8))))
            out["relax_steps"] = steps
            out["work_relax"] = float(RELAX_SCF_ITERATIONS * steps * k_scf * nbs_ * per_band(nbs_))
            out["work"] += out["work_relax"]
        out["serial_seconds"] = round(out["work"] * TIME_PER_WORK_S, 1)
        # projwfc.x: after the bands run, and after the DOS nscf when the recipe has one (serial: not / nprocs)
        units = spins * spinor * npw * nb * ((out["kpoints_bands"] or 0) + k_dos)
        out["projwfc_seconds"] = round(PROJWFC_BASE_S * (1 if k_dos else 0) + PROJWFC_S_PER_UNIT * units, 1)
    return out


# ================================================================================================ pw.x inputs
_CARDS = ("ATOMIC_SPECIES", "ATOMIC_POSITIONS", "K_POINTS", "CELL_PARAMETERS", "OCCUPATIONS", "CONSTRAINTS",
          "ATOMIC_FORCES", "HUBBARD", "ADDITIONAL_K_POINTS", "SOLVENTS", "TOTAL_CHARGE", "ATOMIC_VELOCITIES")


def _v_rules_of(rec, vlines, out) -> list:
    """V lines of an imported input as rules (prayoga_dft.hubbard_v.rules_from_lines), from the imported structure."""
    from .hubbard_v import rules_from_lines
    try:
        n, issues = normalize({**rec, "hubbard": None})
        cell, cart = cell_vectors(n["structure"]["lattice"]), cartesian_positions(n)
        if cell is None or cart is None:
            raise ValueError("no cell")
        labels = [a["species"] for a in n["structure"]["atoms"]]
        rules, notes = rules_from_lines(vlines, labels, cell, cart)
    except Exception as exc:  # noqa: BLE001
        out.warn("import.hubbard_v", "HUBBARD", f"the V lines could not be read as rules ({exc}): add hubbard.v by hand")
        return []
    for m in notes:
        out.warn("import.hubbard_v", "HUBBARD", m)
    return rules


def _strip_comment(line: str) -> str:
    out, q = [], None
    for ch in line:
        if q:
            if ch == q:
                q = None
        elif ch in "'\"":
            q = ch
        elif ch in "!#":
            break
        out.append(ch)
    return "".join(out)


def _value(text: str):
    t = text.strip()
    if len(t) >= 2 and t[0] in "'\"" and t[-1] == t[0]:
        return t[1:-1]
    low = t.lower()
    if low in (".true.", ".t.", "t", "true"):
        return True
    if low in (".false.", ".f.", "f", "false"):
        return False
    try:
        return int(t)
    except ValueError:
        pass
    try:
        return float(low.replace("d", "e"))
    except ValueError:
        return t


def parse_pw_input(text: str) -> dict:
    """{'namelists': {CONTROL: {key: value}}, 'cards': {NAME: {'option': str, 'lines': [raw lines]}}} of a pw.x /
    projwfc.x input. Namelist and card names upper case, keys lower case ('celldm(1)', 'starting_magnetization(2)');
    card lines keep their comments (K_POINTS labels)."""
    lines = text.replace("\r\n", "\n").split("\n")
    namelists, cards = {}, {}
    i, current = 0, None
    while i < len(lines):
        raw = lines[i]
        line = _strip_comment(raw).strip()
        i += 1
        if current is not None:
            body = line
            end = False
            if body.endswith("/") and not body.endswith("'/") or body == "/":
                body, end = body[:-1], True
            for m in re.finditer(r"([A-Za-z_][A-Za-z0-9_]*(?:\(\s*\d+\s*(?:,\s*\d+\s*)*\))?)\s*=\s*('[^']*'|\"[^\"]*\"|[^,\s]+)",
                                 body):
                key = re.sub(r"\s+", "", m.group(1)).lower()
                namelists[current][key] = _value(m.group(2))
            if end:
                current = None
            continue
        if not line:
            continue
        if line.startswith("&"):
            current = line[1:].split()[0].upper()
            namelists[current] = {}
            rest = line[1 + len(current):]
            if rest.strip():
                lines.insert(i, rest)
            continue
        word = line.split()[0].upper()
        if word in _CARDS:
            opt = line[len(word):].strip().strip("{}()").strip().lower()
            body = []
            while i < len(lines):
                nxt = _strip_comment(lines[i]).strip()
                if nxt and (nxt.split()[0].upper() in _CARDS or nxt.startswith("&")):
                    break
                if lines[i].strip():
                    body.append(lines[i].strip())
                i += 1
            cards[word] = {"option": opt, "lines": body}
    return {"namelists": namelists, "cards": cards}


def recipe_from_pw_inputs(scf_text: str, bands_text: Optional[str] = None, *, name: str = "") -> tuple:
    """(recipe, issues): a recipe made from a pw.x SCF input (from any tool: Materials Cloud's input generator, BURAI,
    PWgui, ASE, ...) and, when given, the bands input (k-path, nbnd, conv_thr). Settings a recipe cannot hold are
    reported (warning: ignored) rather than carried over. The recipe still needs check_recipe."""
    out = _Collector()
    p = parse_pw_input(scf_text)
    nl = p["namelists"]
    ctl, sysn, ele = nl.get("CONTROL", {}), nl.get("SYSTEM", {}), nl.get("ELECTRONS", {})
    cards = p["cards"]
    calc = str(ctl.get("calculation", "scf")).lower()
    if calc not in ("scf",):
        out.warn("import.calculation", "control.calculation", f"calculation '{calc}' read as an SCF input")
    rec: dict = {"format": FORMAT, "version": VERSION, "name": name or "Imported from pw.x input"}
    ib = int(sysn.get("ibrav", 0))
    lat: dict = {"ibrav": ib}
    celldm = {int(re.findall(r"\d+", k)[0]): v for k, v in sysn.items() if k.startswith("celldm(")}
    if celldm:
        lat["celldm"] = celldm
    for k in ("a", "b", "c", "cosab", "cosac", "cosbc"):
        if k in sysn:
            lat[k] = sysn[k]
    if ib == 0:
        cp = cards.get("CELL_PARAMETERS")
        if not cp:
            out.err("import.cell", "CELL_PARAMETERS", "ibrav = 0 without CELL_PARAMETERS")
        else:
            vec = [[float(x.replace("d", "e").replace("D", "e")) for x in _strip_comment(ln).split()[:3]]
                   for ln in cp["lines"][:3]]
            unit = cp["option"] or ("alat" if (celldm or "a" in sysn) else "bohr")
            if unit == "bohr":
                vec = [[x * BOHR_ANGSTROM for x in v] for v in vec]
            elif unit == "alat":
                alat = celldm.get(1, 0) * BOHR_ANGSTROM if celldm else float(sysn.get("a", 0))
                vec = [[x * alat for x in v] for v in vec]
            lat = {"ibrav": 0, "vectors": vec}
            if unit == "alat":
                out.note("import.alat", "CELL_PARAMETERS", "CELL_PARAMETERS alat converted to Angstrom")
    species, masses = {}, {}
    for ln in cards.get("ATOMIC_SPECIES", {}).get("lines", []):
        t = _strip_comment(ln).split()
        if len(t) >= 3:
            species[t[0]] = {"mass": _value(t[1]), "pseudo": t[2]}
    pos_card = cards.get("ATOMIC_POSITIONS", {"option": "alat", "lines": []})
    units = pos_card["option"] or "alat"
    atoms = []
    for ln in pos_card["lines"]:
        t = _strip_comment(ln).split()
        if len(t) >= 4:
            atoms.append([t[0]] + [float(x.replace("d", "e").replace("D", "e")) for x in t[1:4]])
            if len(t) > 4:
                out.note("import.if_pos", "ATOMIC_POSITIONS", "fixed-coordinate flags ignored (no relaxation here)")
    labels = list(species)
    for key, v in sysn.items():
        m = re.match(r"(starting_magnetization|angle1|angle2|starting_charge)\((\d+)\)", key)
        if m and 1 <= int(m.group(2)) <= len(labels):
            species[labels[int(m.group(2)) - 1]][m.group(1)] = v
    rec["structure"] = {"lattice": lat, "positions": units, "atoms": atoms}
    rec["species"] = species
    if sysn.get("lspinorb"):
        rec["spin"] = "soc"
    elif sysn.get("noncolin"):
        rec["spin"] = "noncollinear"
    elif int(sysn.get("nspin", 1)) == 2:
        rec["spin"] = "collinear"
    rec["cutoffs"] = {"ecutwfc": sysn.get("ecutwfc")}
    if "ecutrho" in sysn:
        rec["cutoffs"]["ecutrho"] = sysn["ecutrho"]
    occ = str(sysn.get("occupations", "fixed")).lower()
    if occ == "smearing":
        rec["occupations"] = {"kind": "smearing", "smearing": str(sysn.get("smearing", "gaussian")).lower(),
                              "degauss": sysn.get("degauss", 0.01)}
    else:
        if occ not in ("fixed",):
            out.warn("import.occupations", "system.occupations", f"occupations '{occ}' read as fixed")
        rec["occupations"] = {"kind": "fixed"}
    rec["electrons"] = {"conv_thr": ele.get("conv_thr", 1e-6), "mixing_beta": ele.get("mixing_beta", 0.7)}
    if ele.get("diago_full_acc"):
        rec["electrons"]["diago_full_acc"] = True
    kp = cards.get("K_POINTS", {"option": "tpiba", "lines": []})
    rec["scf"] = {}
    if kp["option"] == "automatic" and kp["lines"]:
        t = [int(x) for x in _strip_comment(kp["lines"][0]).split()[:6]]
        rec["scf"] = {"kmesh": t[:3], "kshift": t[3:6]}
    elif kp["option"] == "gamma":
        rec["scf"] = {"kmesh": [1, 1, 1]}
    else:
        out.warn("import.kpoints", "K_POINTS", f"SCF K_POINTS {kp['option'] or 'list'} is not a mesh: the k-mesh is "
                 "chosen from the cell")
    if "nbnd" in sysn:
        rec["scf"]["nbnd"] = sysn["nbnd"]
    # Hubbard (QE >= 7.1 card)
    hub = cards.get("HUBBARD")
    if hub:
        u, vlines = {}, []
        for ln in hub["lines"]:
            t = _strip_comment(ln).split()
            if len(t) >= 3 and t[0].upper() == "U":
                u[t[1]] = _value(t[2])
            elif len(t) >= 6 and t[0].upper() == "V" and t[1] != t[2]:
                vlines.append((t[1], t[2], int(t[3]), int(t[4]), _value(t[5])))
            elif t:
                out.warn("import.hubbard", "HUBBARD", f"Hubbard line {ln!r} ignored (U and inter-site V are read)")
        rec["hubbard"] = {"projector": hub["option"] or "atomic", "u": u}
        if vlines:
            rec["hubbard"]["v"] = _v_rules_of(rec, vlines, out)
    if sysn.get("lda_plus_u"):
        out.warn("import.hubbard_old", "system.lda_plus_u", "old-style lda_plus_u / Hubbard_U ignored: add the "
                 "hubbard section by hand")
    # whatever else: extras when allowed, otherwise reported
    handled = {"ibrav", "a", "b", "c", "cosab", "cosac", "cosbc", "nat", "ntyp", "ecutwfc", "ecutrho", "occupations",
               "smearing", "degauss", "nspin", "noncolin", "lspinorb", "nbnd", "lda_plus_u"}
    extra = {"control": {}, "system": {}, "electrons": {}}
    for nl_name, entries, skip in (("control", ctl, {"calculation", "prefix", "outdir", "pseudo_dir", "verbosity",
                                                     "wfcdir", "max_seconds", "restart_mode", "disk_io", "wf_collect",
                                                     "iprint", "title"}),
                                   ("system", sysn, handled),
                                   ("electrons", ele, {"conv_thr", "mixing_beta", "diago_full_acc"})):
        for k, v in entries.items():
            if k in skip or re.match(r"(celldm|starting_magnetization|angle1|angle2|starting_charge|hubbard_\w+)\(", k):
                continue
            if k in EXTRA_KEYS[nl_name]:
                extra[nl_name][k] = v
            else:
                out.warn("import.ignored", f"{nl_name}.{k}", f"{k} = {v!r} is not used by recipes and was left out")
    if any(extra.values()):
        rec["extra"] = {k: v for k, v in extra.items() if v}
    for c in cards:
        if c not in ("ATOMIC_SPECIES", "ATOMIC_POSITIONS", "K_POINTS", "CELL_PARAMETERS", "HUBBARD"):
            out.warn("import.card", c, f"card {c} is not used by recipes and was left out")
    # bands input: path, nbnd, conv_thr
    rec["bands"] = {"nbnd": "auto"}
    if bands_text:
        pb = parse_pw_input(bands_text)
        bs = pb["namelists"].get("SYSTEM", {})
        be = pb["namelists"].get("ELECTRONS", {})
        if "nbnd" in bs:
            rec["bands"]["nbnd"] = bs["nbnd"]
        if "conv_thr" in be and be["conv_thr"] != rec["electrons"]["conv_thr"]:
            rec["bands"]["conv_thr"] = be["conv_thr"]
        if be.get("diago_full_acc") and not ele.get("diago_full_acc"):
            rec["bands"]["diago_full_acc"] = True
        if ele.get("diago_full_acc") and not be.get("diago_full_acc"):
            rec["bands"]["diago_full_acc"] = False
        kb = pb["cards"].get("K_POINTS")
        if kb and kb["option"] in PATH_UNITS:
            n = int(_strip_comment(kb["lines"][0]).split()[0])
            pts = []
            for ln in kb["lines"][1:1 + n]:
                body = _strip_comment(ln).split()
                m = re.search(r"[!#]\s*(\S+)", ln)
                lab = m.group(1) if m else (body[4] if len(body) > 4 else "")
                pts.append([float(x.replace("d", "e").replace("D", "e")) for x in body[:3]] + [int(float(body[3])), lab])
            rec["bands"]["path"] = {"units": kb["option"], "points": pts}
        else:
            out.err("import.path", "bands K_POINTS", "the bands input has no crystal_b / tpiba_b path")
    else:
        out.err("import.path", "bands.path", "no bands input: add the k-path (bands.path) by hand")
    return rec, _sorted(out)
