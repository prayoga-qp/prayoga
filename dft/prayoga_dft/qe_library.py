# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The pseudopotential library of the Quantum ESPRESSO runs: the UPF files in one or more folders, what each file is
(prayoga_dft.qe.read_upf_info: element, relativistic type, functional, valence, suggested cutoffs, atomic wavefunctions)
and, per element, the choices a user is offered with their recommended cutoffs - the "starting values" table of
the pseudopotentials.

    lib = PseudoLibrary(["/srv/pseudo"])                     # or several folders; files indexed once (cached)
    lib.get("B.pbe-n-kjpaw_psl.1.0.0.UPF")                   # read_upf_info dict + path, md5, sources
    prayoga_dft.qe.check_recipe(recipe, pseudos=lib)            # a library is what `pseudos` expects
    lib.options("Ce", spin="soc")                            # [Option] best first
    lib.suggest(["Ce", "O"], spin="none")                    # {element: Option}, cutoffs_for([...])

Sources ("SSSP efficiency", "pslibrary 1.0.0", ...) are JSON tables that name a file per element with the cutoffs
recommended for it. They live in <folder>/sources/*.json, in either the SSSP format
    {"Ce": {"filename": "...", "cutoff_wfc": 50, "cutoff_rho": 400, "md5": "...", "pseudopotential": "..."}, ...}
or ours
    {"name": "...", "description": "...", "elements": {<the same per-element entries>}}.
A file that no source names is still offered, with the cutoffs its header suggests.

Libraries: a source is also a library a user can choose (``libraries()``); ours may describe it -
    {"name": "PseudoDojo 0.4 PBE FR standard", "library": {"family": "PseudoDojo 0.4 PBE standard", "functional": "PBE",
     "relativistic": "full", "accuracy": "standard", "url": ..., "licence": ..., "citation": ...},
     "elements": {"Bi": {"filename": ..., "cutoff_wfc": 66, "cutoff_rho": 264, "hints": {"low": [58, 232], ...}}}}
(tools/qe_pseudo/install_libraries.py writes these for SSSP and PseudoDojo). ``apply_protocol`` sets a recipe's
pseudopotentials, cutoffs, k-mesh, smearing and SCF accuracy from a library and a protocol (prayoga_dft.qe.PROTOCOLS);
``extended`` adds a user's own UPF files to a copy of the library (a project's files, for its checks and runs).

Command line (index folders and show the table):
    python -m prayoga_dft.qe_library ~/qe/pseudo ~/qe_2d/pseudo [--json index.json] [--elements C B N]
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import re
import sys
from dataclasses import dataclass, field, asdict
from typing import Iterable, Optional

import prayoga_dft.qe as Q

INDEX_VERSION = 3                    # 2: beta_l (the projectors, for the memory estimate); 3: rhoatom_charge
_UPF = re.compile(r".+\.upf$", re.IGNORECASE)


def md5_of(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class Option:
    """One pseudopotential a user can pick for an element."""
    file: str
    element: str
    source: str                      # the source table naming it, or "file header"
    ecutwfc: float                   # recommended (source), else suggested by the file, else 0
    ecutrho: float
    relativistic: str                # "full" | "scalar" | ...
    pseudo_type: str                 # NC | US | PAW
    functional: str
    z_valence: Optional[float]
    orbitals: str                    # "2S 2P" - the atomic wavefunctions (what projwfc.x projects on)
    projections: bool                # has atomic wavefunctions
    recommended: bool = False        # the default choice
    notes: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class PseudoLibrary:
    """UPF files of one or more folders. A Mapping-like lookup by file name (what prayoga_dft.qe expects for `pseudos`):
    lib(name) / lib.get(name) -> info dict or None. File names are unique in the library: a name found twice with
    different contents keeps the first folder's file (warnings lists the clash)."""

    def __init__(self, folders: Iterable[str], cache: Optional[str] = None, sources: Iterable[str] = ()):
        self.folders = [os.path.abspath(os.path.expanduser(f)) for f in folders]
        self.cache = cache
        self.files: dict = {}            # name -> info (read_upf_info + path, md5, size, mtime, sources)
        self.sources: dict = {}          # source name -> {element: entry}
        self.descriptions: dict = {}
        self.meta: dict = {}             # source name -> its "library" description (family, relativistic, ...)
        self.warnings: list = []
        self._index()
        for f in self.folders:
            d = os.path.join(f, "sources")
            if os.path.isdir(d):
                for fn in sorted(os.listdir(d)):
                    if fn.lower().endswith(".json"):
                        self.add_source(os.path.join(d, fn))
        for s in sources:
            self.add_source(s)

    # ------------------------------------------------------------------------------------------- index
    def _index(self):
        old = {}
        if self.cache and os.path.isfile(self.cache):
            try:
                with open(self.cache, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if data.get("version") == INDEX_VERSION:
                    old = {e["path"]: e for e in data.get("files", [])}
            except (OSError, ValueError, KeyError):
                old = {}
        for folder in self.folders:
            if not os.path.isdir(folder):
                self.warnings.append(f"{folder}: no such folder")
                continue
            for fn in sorted(os.listdir(folder)):
                path = os.path.join(folder, fn)
                if not _UPF.match(fn) or not os.path.isfile(path):
                    continue
                st = os.stat(path)
                prev = old.get(path)
                if prev and prev.get("size") == st.st_size and prev.get("mtime") == int(st.st_mtime):
                    info = prev
                else:
                    try:
                        info = Q.read_upf_info(path)
                    except (OSError, ValueError) as exc:
                        self.warnings.append(f"{fn}: cannot read ({exc})")
                        continue
                    info.update({"path": path, "md5": md5_of(path), "size": st.st_size, "mtime": int(st.st_mtime)})
                info.setdefault("sources", [])
                info["sources"] = []
                info["file"] = fn
                if not info.get("element"):
                    el = Q.element_of(re.split(r"[._\-]", fn)[0].capitalize())
                    info["element"] = el
                    self.warnings.append(f"{fn}: no element in the header; {el or '?'} from the file name")
                else:
                    info["element"] = info["element"].strip().capitalize()
                if not Q._SAFE_PSEUDO.match(fn):
                    self.warnings.append(f"{fn}: name not usable in a recipe (letters, digits, . _ - + only); skipped")
                    continue
                if fn in self.files:
                    if self.files[fn]["md5"] != info["md5"]:
                        self.warnings.append(f"{fn}: two different files with this name; using "
                                             f"{self.files[fn]['path']}")
                    continue
                if not info.get("wavefunctions"):
                    self.warnings.append(f"{fn}: no atomic wavefunctions - projwfc.x cannot project with it")
                self.files[fn] = info
        if self.cache:
            try:
                with open(self.cache, "w", encoding="utf-8") as fh:
                    json.dump({"version": INDEX_VERSION, "files": list(self.files.values())}, fh, indent=1)
            except OSError as exc:
                self.warnings.append(f"cannot write the index cache {self.cache}: {exc}")

    def add_source(self, path: str, name: Optional[str] = None):
        """A source table (SSSP or our JSON format): the file it names per element and the recommended cutoffs."""
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        elements = data.get("elements") if isinstance(data.get("elements"), dict) else data
        name = name or data.get("name") or os.path.splitext(os.path.basename(path))[0]
        table = {}
        for el, entry in elements.items():
            if not isinstance(entry, dict) or "filename" not in entry:
                continue
            el = str(el).strip().capitalize()
            fn = entry["filename"]
            hints = {}
            for level, pair in (entry.get("hints") or {}).items():
                if isinstance(pair, (list, tuple)) and len(pair) == 2 and all(isinstance(x, (int, float)) for x in pair):
                    hints[str(level)] = (float(pair[0]), float(pair[1]))
            table[el] = {"file": fn, "ecutwfc": float(entry.get("cutoff_wfc") or entry.get("ecutwfc") or 0),
                         "ecutrho": float(entry.get("cutoff_rho") or entry.get("ecutrho") or 0),
                         "md5": entry.get("md5"), "hints": hints}
            info = self.files.get(fn)
            if info is None:
                continue
            if entry.get("md5") and entry["md5"] != info["md5"]:
                self.warnings.append(f"{name}: {fn} differs from the file the source lists (md5)")
            if name not in info["sources"]:
                info["sources"].append(name)
        self.sources[name] = table
        self.descriptions[name] = data.get("description", "") if "elements" in data else ""
        self.meta[name] = dict(data.get("library") or {}) if isinstance(data.get("library"), dict) else {}

    # ------------------------------------------------------------------------------------------- lookup
    def get(self, name, default=None):
        return self.files.get(name, default)

    def __call__(self, name):
        return self.files.get(name)

    def __contains__(self, name):
        return name in self.files

    def __len__(self):
        return len(self.files)

    def path(self, name) -> str:
        return self.files[name]["path"]

    def elements(self) -> list:
        return sorted({i["element"] for i in self.files.values() if i.get("element")})

    # ------------------------------------------------------------------------------------------- choices
    def options(self, element: str, spin: str = "none", library: Optional[str] = None) -> list:
        """Every file of an element as an Option, the recommended one first: a file that suits the spin set-up
        (fully relativistic for spin-orbit), has atomic wavefunctions, and is named by a source - with ``library``,
        the file that library names (for spin-orbit its fully relativistic companion's) first."""
        element = element.strip().capitalize()
        soc = spin == "soc"
        preferred = [n for n in self.preferred_sources(library, spin) if self.sources.get(n, {}).get(element)]
        pref_files = [self.sources[n][element]["file"] for n in preferred]
        out = []
        for fn, info in self.files.items():
            if info.get("element") != element:
                continue
            full = (info.get("relativistic") or "").lower() == "full" or bool(info.get("has_so"))
            src = [(n, self.sources[n][element]) for n in self.sources if self.sources[n].get(element, {}).get("file") == fn]
            ew = max([s[1]["ecutwfc"] for s in src] or [float(info.get("wfc_cutoff") or 0)])
            er = max([s[1]["ecutrho"] for s in src] or [float(info.get("rho_cutoff") or 0)])
            wf = info.get("wavefunctions") or []
            notes = []
            if soc and not full:
                notes.append("scalar relativistic: not for spin-orbit")
            elif full and spin in ("none", "collinear"):
                notes.append("fully relativistic: only for spin-orbit or non-collinear runs (pw.x stops otherwise)")
            if not wf:
                notes.append("no atomic wavefunctions: no projections")
            elif element in Q.F_ELEMENTS and not any(w.get("l") == 3 for w in wf) and all(w.get("l", 0) >= 0 for w in wf):
                notes.append("no f wavefunction")
            if not ew:
                notes.append("no suggested cutoff")
            out.append(Option(file=fn, element=element,
                              source=", ".join(s[0] for s in src) or ("your file" if info.get("user") else "file header"),
                              ecutwfc=ew, ecutrho=er, relativistic=info.get("relativistic") or "",
                              pseudo_type=info.get("pseudo_type") or "", functional=_short(info.get("functional")),
                              z_valence=info.get("z_valence"),
                              orbitals=" ".join(w.get("label", "") for w in wf if w.get("label")),
                              projections=bool(wf), notes=notes))

        def rank(o: Option):
            info = self.files[o.file]
            full = (info.get("relativistic") or "").lower() == "full" or bool(info.get("has_so"))
            usable = (full if soc else not (full and spin in ("none", "collinear"))) and o.projections
            pref = pref_files.index(o.file) if o.file in pref_files else len(pref_files)
            return (not usable, not o.projections, pref, (not full) if soc else full, o.source in ("file header", "your file"),
                    {"PAW": 0, "US": 1, "NC": 2}.get(o.pseudo_type.upper(), 3), o.ecutwfc or 1e9, o.file)

        out.sort(key=rank)
        if out:
            out[0].recommended = True
        return out

    def suggest(self, elements: Iterable[str], spin: str = "none", library: Optional[str] = None) -> dict:
        """{element: recommended Option or None}."""
        res = {}
        for el in elements:
            opts = self.options(el, spin, library)
            res[el] = opts[0] if opts else None
        return res

    # ------------------------------------------------------------------------------------------- libraries
    def _source_relativistic(self, name: str) -> str:
        rel = (self.meta.get(name) or {}).get("relativistic")
        if rel:
            return rel
        kinds = {(self.files[e["file"]].get("relativistic") or "").lower() == "full" or
                 bool(self.files[e["file"]].get("has_so")) for e in self.sources[name].values() if e["file"] in self.files}
        return "full" if kinds == {True} else "scalar"

    def libraries(self) -> list:
        """The sources as libraries a user can choose (those with at least one file here), SSSP first."""
        out = []
        for name, table in self.sources.items():
            here = sorted(el for el, e in table.items() if e["file"] in self.files)
            if not here:
                continue
            meta = self.meta.get(name) or {}
            low = name.lower()
            accuracy = meta.get("accuracy") or ("precision" if "precision" in low else
                                                "efficiency" if "efficiency" in low else "")
            out.append({"name": name, "description": self.descriptions.get(name, ""),
                        "family": meta.get("family") or name, "functional": meta.get("functional") or "",
                        "relativistic": self._source_relativistic(name), "accuracy": accuracy,
                        "url": meta.get("url", ""), "licence": meta.get("licence", ""),
                        "citation": meta.get("citation", ""), "elements": here, "files": len(here),
                        "levels": sorted({lv for e in table.values() for lv in e.get("hints", {})})})
        out.sort(key=lambda d: (not d["name"].upper().startswith("SSSP"), d["relativistic"] == "full", d["name"]))
        return out

    def default_library(self, accuracy: str = "efficiency") -> Optional[str]:
        """The library a protocol uses when none is chosen: SSSP of that accuracy (the newest), else any scalar one."""
        libs = [d for d in self.libraries() if d["relativistic"] != "full"]
        def version(d):
            m = re.search(r"(\d+(?:\.\d+)+)", d["name"])
            return tuple(int(x) for x in m.group(1).split(".")) if m else ()
        for want in (lambda d: d["name"].upper().startswith("SSSP") and d["accuracy"] == accuracy,
                     lambda d: d["name"].upper().startswith("SSSP"), lambda d: d["accuracy"] == accuracy, lambda d: True):
            hits = sorted((d for d in libs if want(d)), key=version, reverse=True)
            if hits:
                return hits[0]["name"]
        return None

    def preferred_sources(self, library: Optional[str], spin: str = "none") -> list:
        """The sources to take files from, in order: the chosen library; for spin-orbit first a fully relativistic
        one - the library's companion of the same family (PseudoDojo SR -> FR), else any fully relativistic one."""
        if not library or library not in self.sources:
            return []
        rel = self._source_relativistic(library)
        fam = (self.meta.get(library) or {}).get("family")
        if spin in ("none", "collinear") and rel == "full":
            # a fully relativistic library for a run without spin-orbit: its scalar companion (PseudoDojo FR -> SR)
            scalar = [d["name"] for d in self.libraries() if d["relativistic"] != "full"]
            same = [n for n in scalar if fam and (self.meta.get(n) or {}).get("family") == fam]
            return same + [library]
        if spin != "soc" or rel == "full":
            return [library]
        full = [d["name"] for d in self.libraries() if d["relativistic"] == "full"]
        same = [n for n in full if fam and (self.meta.get(n) or {}).get("family") == fam]
        return same + [n for n in full if n not in same] + [library]

    def cutoffs_level(self, files: Iterable[str], level: str = "normal", scale: float = 1.0,
                      sources: Iterable[str] = ()) -> tuple:
        """(ecutwfc, ecutrho) for ``files`` at a protocol's cutoff level: a source's hint for that level where it has
        one (PseudoDojo: low / normal / high), else its recommended cutoffs x ``scale``; rounded like cutoffs_for."""
        ew = er = 0.0
        hard = False
        order = list(sources) + [n for n in self.sources if n not in sources]
        for fn in files:
            info = self.files.get(fn)
            if not info:
                continue
            el = info.get("element")
            entry = next((self.sources[n][el] for n in order if self.sources[n].get(el, {}).get("file") == fn), None)
            if entry is not None and level in entry.get("hints", {}):
                w, r = entry["hints"][level]
            elif entry is not None:
                w, r = entry["ecutwfc"] * scale, entry["ecutrho"] * scale
            else:
                w, r = float(info.get("wfc_cutoff") or 0) * scale, float(info.get("rho_cutoff") or 0) * scale
            ew, er = max(ew, w), max(er, r)
            hard |= (info.get("pseudo_type") or "").upper() in ("US", "PAW")
        if ew:
            ew = float(math.ceil(ew - 1e-9))
            er = float(max(math.ceil(er - 1e-9), (8 if hard else 4) * ew))
        return ew, er

    # ------------------------------------------------------------------------------------------- a user's files
    def extended(self, paths: Iterable[str]) -> "PseudoLibrary":
        """A copy of the library with a user's own UPF files added (``paths``; the file name is the name a recipe
        uses). A file that cannot be read, or whose name the library already has, is left out with a warning in
        ``user_problems`` (name -> why)."""
        lib = copy.copy(self)
        lib.files = dict(self.files)
        lib.warnings = list(self.warnings)
        lib.user_problems = {}
        for path in paths:
            fn = os.path.basename(path)
            why = user_file_problem(path)
            if not why and fn in self.files:
                why = "the server's library has a file of this name: rename yours"
            if why:
                lib.user_problems[fn] = why
                continue
            info = Q.read_upf_info(path)
            info.update({"path": path, "md5": md5_of(path), "size": os.path.getsize(path), "file": fn, "sources": [],
                         "user": True, "element": info["element"].strip().capitalize()})
            lib.files[fn] = info
        return lib

    def cutoffs_for(self, files: Iterable[str]) -> tuple:
        """(ecutwfc, ecutrho) in Ry for a set of files: the largest recommended values (sources, else the headers);
        ecutrho at least 8 x ecutwfc with ultrasoft / PAW files and 4 x otherwise. Whole Rydbergs, rounded up -
        ecutwfc first, then ecutrho from it, so the ratio still holds (46.65 / 373.2 -> 47 / 376). (0, 0) when nothing
        is known."""
        ew = er = 0.0
        hard = False
        for fn in files:
            info = self.files.get(fn)
            if not info:
                continue
            el = info.get("element")
            src = [self.sources[n][el] for n in self.sources if self.sources[n].get(el, {}).get("file") == fn]
            ew = max([ew] + [s["ecutwfc"] for s in src] + ([float(info.get("wfc_cutoff") or 0)] if not src else []))
            er = max([er] + [s["ecutrho"] for s in src] + ([float(info.get("rho_cutoff") or 0)] if not src else []))
            hard |= (info.get("pseudo_type") or "").upper() in ("US", "PAW")
        if ew:
            ew = float(math.ceil(ew - 1e-9))
            er = float(max(math.ceil(er - 1e-9), (8 if hard else 4) * ew))
        return ew, er

    def table(self, elements: Optional[Iterable[str]] = None, spin: str = "none") -> str:
        """A text table of the choices per element (the command line's output)."""
        rows = [("", "element", "file", "source", "type", "rel", "Z", "ecutwfc", "ecutrho", "orbitals", "notes")]
        for el in (elements or self.elements()):
            for o in self.options(el, spin):
                rows.append(("*" if o.recommended else "", o.element, o.file, o.source, o.pseudo_type,
                             o.relativistic, f"{o.z_valence:g}" if o.z_valence is not None else "?",
                             f"{o.ecutwfc:g}" if o.ecutwfc else "-", f"{o.ecutrho:g}" if o.ecutrho else "-",
                             o.orbitals, "; ".join(o.notes)))
        widths = [max(len(str(r[i])) for r in rows) for i in range(len(rows[0]))]
        return "\n".join("  ".join(str(c).ljust(w) for c, w in zip(r, widths)).rstrip() for r in rows)


USER_FILE_MAX_BYTES = 10 * 1024 * 1024


def user_file_problem(path: str) -> str:
    """'' if a user's UPF file can be used, else why not (name, size, a readable header with element and valence)."""
    fn = os.path.basename(path)
    if not Q._SAFE_PSEUDO.match(fn):
        return "the name must be letters, digits, . _ - + and end in .upf"
    try:
        size = os.path.getsize(path)
    except OSError as exc:
        return f"cannot read it ({exc})"
    if size > USER_FILE_MAX_BYTES:
        return f"{size / 1e6:.1f} MB: at most {USER_FILE_MAX_BYTES // (1024 * 1024)} MB"
    try:
        info = Q.read_upf_info(path)
    except (OSError, ValueError) as exc:
        return f"not a readable UPF file ({exc})"
    if not info.get("format"):
        return "not a UPF file"
    if not info.get("element") or Q.element_of(info["element"].strip().capitalize()) is None:
        return "no chemical element in its header"
    if info.get("z_valence") is None:
        return "no valence (z_valence) in its header"
    return ""


def _species_items(recipe: dict) -> list:
    """[(label, dict of the species)] of a recipe, the dicts being the recipe's own (a plain file name becomes a dict)."""
    sp = recipe.get("species")
    out = []
    if isinstance(sp, dict):
        for label in list(sp):
            if not isinstance(sp[label], dict):
                sp[label] = {"pseudo": sp[label]} if sp[label] else {}
            out.append((str(label), sp[label]))
    elif isinstance(sp, list):
        for i, item in enumerate(sp):
            if not isinstance(item, dict):
                sp[i] = item = {"label": item}
            out.append((str(item.get("label")), item))
    return out


def apply_protocol(recipe: dict, lib: "PseudoLibrary", protocol: str = "balanced",
                   library: Optional[str] = None) -> tuple:
    """(a copy of the recipe with the protocol applied, notes): each species' pseudopotential from ``library`` (default:
    the protocol's SSSP) - for spin-orbit from a fully relativistic library -, another library's file for an element
    the library does not have, the cutoffs at the protocol's level, the SCF k-mesh from its k-spacing (1 along a vacuum),
    smearing width and SCF accuracy. The structure, spin, path and everything else stay as they are."""
    if protocol not in Q.PROTOCOLS:
        raise ValueError(f"protocol is one of {', '.join(Q.PROTOCOLS)}")
    p = Q.PROTOCOLS[protocol]
    if library is not None and library not in lib.sources:
        raise ValueError(f"no library {library!r} on this server")
    library = library or lib.default_library(p["accuracy"])
    out = copy.deepcopy(dict(recipe))
    norm, _ = Q.normalize(out)
    spin = norm.get("spin") or "none"
    notes = []
    chosen, files = {}, []
    sources = lib.preferred_sources(library, spin)
    for label, sp in _species_items(out):
        el = Q.element_of(label)
        if el is None:
            continue
        if el not in chosen:
            opts = lib.options(el, spin, library)
            if not opts:
                notes.append(f"{el}: no pseudopotential on this server")
                chosen[el] = None
                continue
            o = opts[0]
            chosen[el] = o.file
            files.append(o.file)
            if library and not any(lib.sources.get(n, {}).get(el, {}).get("file") == o.file for n in sources):
                notes.append(f"{el}: not in {library}; {o.file} ({o.source}) is used")
            elif spin == "soc" and sources and sources[0] != library and o.file == lib.sources[sources[0]].get(el, {}).get("file"):
                notes.append(f"{el}: spin-orbit needs a fully relativistic file: {o.file} ({sources[0]})")
        if chosen[el]:
            sp["pseudo"] = chosen[el]
    ew, er = lib.cutoffs_level(files, p["cutoffs"], p["cutoff_scale"], sources)
    if ew:
        out["cutoffs"] = {**(out.get("cutoffs") or {}), "ecutwfc": int(ew), "ecutrho": int(er)}
    cell = Q.cell_vectors(norm["structure"]["lattice"]) if norm.get("structure") else None
    cart = Q.cartesian_positions(norm) if cell is not None else None
    scf = dict(out.get("scf") or {})
    scf.pop("kspacing", None)
    if cell is not None and cart is not None:
        scf["kmesh"] = [int(k) for k in Q.auto_kmesh(cell, p["kspacing"], Q.vacuum_axes(cell, cart))]
    else:
        scf["kspacing"] = p["kspacing"]
    out["scf"] = scf
    occ = dict(out.get("occupations") or Q.DEFAULTS["occupations"])
    if occ.get("kind", "smearing") == "smearing":
        occ["degauss"] = p["degauss"]
        out["occupations"] = occ
    out["electrons"] = {**(out.get("electrons") or {}), "conv_thr": p["conv_thr"]}
    out["protocol"] = {"name": protocol, "library": library}
    return out, notes


def _short(functional) -> str:
    if not functional:
        return ""
    return Q._functional_key(functional)


def main(argv=None) -> int:
    try:                                                   # σ, Å, ... on a Windows console (cp1252)
        from prayoga_tb.console import utf8_stdio
        utf8_stdio()
    except ImportError:
        pass
    ap = argparse.ArgumentParser(prog="python -m prayoga_dft.qe_library",
                                 description="Index pseudopotential folders and show the choices per element.")
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--source", action="append", default=[], help="a source table (SSSP JSON or ours)")
    ap.add_argument("--elements", nargs="*")
    ap.add_argument("--spin", default="none", choices=Q.SPIN_MODES)
    ap.add_argument("--json", help="write the index (all files and what they are) to this file")
    a = ap.parse_args(argv)
    lib = PseudoLibrary(a.folders, sources=a.source)
    print(f"{len(lib)} pseudopotential files in {', '.join(lib.folders)}; sources: "
          f"{', '.join(lib.sources) or 'none'}\n")
    print(lib.table(a.elements, a.spin))
    if lib.warnings:
        print("\nwarnings:")
        for w in lib.warnings:
            print("  " + w)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump({"version": INDEX_VERSION, "folders": lib.folders, "sources": lib.sources,
                       "files": list(lib.files.values())}, fh, indent=1)
        print(f"\nindex written to {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
