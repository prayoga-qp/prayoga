# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""What a Quantum ESPRESSO run made, read for the DFT module's results (no Qt, no SKFitter; numpy only):

    dos = read_pdos(folder, "qe_dos", fermi_eV=ef)       # projwfc.x's DOS files -> {"energies", "total", "projected"}
    bands = read_bands_xml("qe_bands.xml", recipe)       # pw.x's eigenvalues along the path, with the path's labels
    rows = compare_rows([digest(recipe_a, summary_a), digest(recipe_b, summary_b)])   # what differs between runs
    prov = provenance(recipe, library, summary, ...)     # the record of a run: recipe, files (md5), program, times

The DOS files are those of projwfc.x (filpdos): <filpdos>.pdos_tot and one <filpdos>.pdos_atm#<n>(<species>)_wfc#<m>(<l>)
per atom and orbital ((<l>_j<j>) with spin-orbit coupling). Their first line names the columns: E (eV), then dos(E) /
ldos(E) - or dosup(E) dosdw(E) / ldosup(E) ldosdw(E) for spin-polarised runs - and the projections.
"""
from __future__ import annotations

import datetime
import glob
import math
import os
import re
import xml.etree.ElementTree as ET
from typing import Mapping, Optional

import numpy as np

import prayoga_dft.qe as Q
from prayoga_branding.formats import same_format

HARTREE_EV = 27.211386245988
FORMAT = "prayoga-qe-provenance"
_ATM = re.compile(r"\.pdos_atm#(\d+)\(([^)]+)\)_wfc#(\d+)\(([spdf])(?:_j([0-9.]+))?\)$")
L_ORDER = "spdf"


# ================================================================================================ density of states
def _columns(path: str) -> tuple:
    """(column names, data array) of a projwfc.x pdos file."""
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        head = fh.readline()
    names = [t for t in head.lstrip("#").split() if t != "(eV)"]
    data = np.loadtxt(path, comments="#", ndmin=2)
    if data.shape[1] < len(names):
        names = names[:data.shape[1]]
    return [n.lower() for n in names], data


def _pick(names, data, *wanted):
    for w in wanted:
        if w in names:
            return data[:, names.index(w)]
    return None


def read_pdos(folder: str, filpdos: str = Q.DOS_FILPDOS, *, fermi_eV: Optional[float] = None,
              decimals: int = 5, groups: Optional[Mapping] = None) -> dict:
    """The density of states of a run, from projwfc.x's files <folder>/<filpdos>.pdos_*:
    {"energies": [eV], "spin": bool, "total": {"dos": [...]} or {"up": [...], "down": [...]},
     "projected": [{"element", "species", "l", "dos" | "up"/"down"}], "fermi_eV", "files"}, in states / eV / cell.
    Projections are summed per element and angular momentum (all atoms, all m and j). ValueError when there is no
    pdos_tot file. ``groups``: {name: [atom numbers (1-based)]} adds "groups": [{"name", "atoms", "dos" | "up"/"down"}],
    the DOS on those atoms (all their orbitals; e.g. a defect and its neighbour shells)."""
    tot_path = os.path.join(folder, f"{filpdos}.pdos_tot")
    if not os.path.isfile(tot_path):
        raise ValueError(f"no {filpdos}.pdos_tot in {folder}")
    names, data = _columns(tot_path)
    energies = data[:, 0]
    spin = "dosup(e)" in names and "dosdw(e)" in names
    if spin:
        total = {"up": _pick(names, data, "dosup(e)"), "down": _pick(names, data, "dosdw(e)")}
    else:
        total = {"dos": _pick(names, data, "dos(e)")}
        if total["dos"] is None:
            total["dos"] = data[:, 1]
    sel = {str(k): sorted({int(a) for a in v}) for k, v in (groups or {}).items() if v}
    gsum = {k: {"up": np.zeros(len(energies)), "down": np.zeros(len(energies)), "dos": np.zeros(len(energies))}
            for k in sel}
    groups = {}
    files = 1
    for path in sorted(glob.glob(os.path.join(glob.escape(folder), glob.escape(filpdos) + ".pdos_atm#*"))):
        m = _ATM.search(os.path.basename(path))
        if not m:
            continue
        files += 1
        atom_no, species, lq = int(m.group(1)), m.group(2), m.group(4)
        element = Q.element_of(species) or species
        n2, d2 = _columns(path)
        if d2.shape[0] != len(energies):
            raise ValueError(f"{os.path.basename(path)} has {d2.shape[0]} energies, pdos_tot {len(energies)}")
        key = (element, lq)
        g = groups.setdefault(key, {"element": element, "species": set(), "l": lq,
                                    "up": np.zeros(len(energies)), "down": np.zeros(len(energies)),
                                    "dos": np.zeros(len(energies))})
        g["species"].add(species)
        up, dn = _pick(n2, d2, "ldosup(e)"), _pick(n2, d2, "ldosdw(e)")
        one = _pick(n2, d2, "ldos(e)")
        if up is not None and dn is not None:
            g["up"] += up
            g["down"] += dn
            g["dos"] += up + dn
        else:
            g["dos"] += one if one is not None else d2[:, 1]
        for name, atoms in sel.items():
            if atom_no in atoms:
                if up is not None and dn is not None:
                    gsum[name]["up"] += up
                    gsum[name]["down"] += dn
                else:
                    gsum[name]["dos"] += one if one is not None else d2[:, 1]

    def r(a):
        return [round(float(x), decimals) for x in a]
    projected = []
    for (el, lq), g in sorted(groups.items(), key=lambda kv: (kv[0][0], L_ORDER.index(kv[0][1]))):
        item = {"element": el, "species": sorted(g["species"]), "l": lq}
        if spin:
            item.update({"up": r(g["up"]), "down": r(g["down"])})
        else:
            item["dos"] = r(g["dos"])
        projected.append(item)
    out = {"energies": r(energies), "spin": spin, "total": {k: r(v) for k, v in total.items()},
           "projected": projected, "fermi_eV": fermi_eV, "files": files}
    if sel:
        out["groups"] = [dict({"name": k, "atoms": sel[k]}, **({"up": r(gsum[k]["up"]), "down": r(gsum[k]["down"])}
                                                              if spin else {"dos": r(gsum[k]["dos"])}))
                         for k in sel]
    return out


def dos_summary(dos: Mapping) -> dict:
    """A few numbers about a DOS (for the run's summary): points, energy range, spin, the projections there are."""
    e = dos.get("energies") or []
    return {"points": len(e), "emin_eV": e[0] if e else None, "emax_eV": e[-1] if e else None,
            "spin": bool(dos.get("spin")), "projections": [f"{p['element']}-{p['l']}" for p in dos.get("projected", [])]}


# ================================================================================================ bands
def read_bands_xml(path: str, recipe: Optional[Mapping] = None) -> dict:
    """pw.x's band structure from its XML file: {"x": distance along the path (1/Angstrom, 2 pi included),
    "energies": [[eV per band] per k-point] or "up"/"down" for spin-polarised runs, "lsda", "ticks": [[x, label]]}.
    Ticks come from the recipe's path (its nodes); without it there are none. Jumps of the path (a node with count
    1 before another) do not add distance."""
    root = ET.parse(path).getroot()
    alat = float(root.find("output/atomic_structure").get("alat"))           # bohr
    bs = root.find("output/band_structure")
    lsda = (bs.findtext("lsda") or "false").strip().lower() == "true"
    ks = bs.findall("ks_energies")
    kc = np.array([[float(x) for x in k.find("k_point").text.split()] for k in ks]) * 2 * math.pi / (alat * Q.BOHR_ANGSTROM)
    eig = np.array([[float(x) * HARTREE_EV for x in k.find("eigenvalues").text.split()] for k in ks])
    nodes = []
    if recipe is not None:
        norm, _ = Q.normalize(recipe)
        pts = norm["bands"]["path"]["points"]
        idx = 0
        for i, p in enumerate(pts):
            nodes.append((idx, p["label"], p["n"]))
            idx += p["n"] if i < len(pts) - 1 else 0
        if not nodes or nodes[-1][0] != len(ks) - 1:
            nodes = []
    step = np.linalg.norm(np.diff(kc, axis=0), axis=1) if len(kc) > 1 else np.zeros(0)
    for i, label, n in nodes[:-1]:                     # a jump: the segment from a node with count 1 is not walked
        if n == 1 and i < len(step):
            step[i] = 0.0
    x = np.concatenate([[0.0], np.cumsum(step)])
    ticks = []
    for i, label, n in nodes:
        lab = "Γ" if label.upper() in ("G", "GAMMA", "\\GAMMA") else label
        if ticks and abs(ticks[-1][0] - x[i]) < 1e-9:   # a jump: "X|Y"
            if lab and lab != ticks[-1][1]:
                ticks[-1][1] = f"{ticks[-1][1]}|{lab}"
            continue
        ticks.append([float(x[i]), lab])
    out = {"x": [round(float(v), 6) for v in x], "lsda": lsda, "ticks": ticks}
    if lsda:
        nb = eig.shape[1] // 2
        out["up"] = np.round(eig[:, :nb], 5).tolist()
        out["down"] = np.round(eig[:, nb:], 5).tolist()
    else:
        out["energies"] = np.round(eig, 5).tolist()
    return out


# ================================================================================================ comparing runs
def digest(recipe: Mapping, summary: Optional[Mapping] = None, pseudos=None) -> dict:
    """The settings of a run that matter when comparing it with another, flat and readable."""
    norm, _ = Q.normalize(recipe)
    summary = summary or {}
    prot = norm.get("protocol") or {}
    km = Q.scf_kmesh(norm)
    dkm = Q.dos_kmesh(norm)
    hub = norm.get("hubbard") or {}
    moments = {s["label"]: s["starting_magnetization"] for s in norm["species"]
               if s.get("starting_magnetization")}
    occ = norm["occupations"]
    cut = norm["cutoffs"]
    rel, ran = norm.get("relax"), summary.get("relax") or {}
    if ran:
        relax = (f"{ran.get('bfgs_steps')} steps{'' if ran.get('converged') else ' (not converged)'}, largest move "
                 f"{ran.get('max_displacement_A') or 0:.3f} Å, {ran.get('energy_change_eV') or 0:+.3f} eV")
    elif rel:
        relax = f"forces < {rel['forc_conv_thr']:g} Ry/bohr" + (f", {len(Q.relax_fixed_atoms(norm))} fixed"
                                                                 if rel.get("fixed") or rel.get("free_radius") else "")
    else:
        relax = "-"
    dfct = norm.get("defect") or {}
    surf = norm.get("surface") or {}
    wf = summary.get("surface") or {}
    if surf.get("kind") == "adsorbate":
        surf_text = f"{surf.get('adsorbate_label')} on {surf.get('host')} {surf.get('label')} ({surf.get('coverage_ML')} ML)"
    elif surf.get("kind") == "slab":
        surf_text = (f"{surf.get('host')} {surf.get('label')}: {surf.get('layers')} layers, "
                     f"{surf.get('vacuum_A')} Å vacuum" + (", dipole correction" if surf.get("dipole") else ""))
    elif surf.get("kind") == "bulk":
        surf_text = f"oriented bulk of {surf.get('host')} {surf.get('label')}"
    elif surf.get("kind") == "molecule":
        surf_text = f"{surf.get('species')} molecule (gas phase)"
    else:
        surf_text = "-"
    if wf.get("work_function_eV") is None:
        wf_text = "-"
    elif surf.get("dipole"):
        wf_text = (f"{wf['work_function_top_eV']:.3f} eV (top), {wf['work_function_bottom_eV']:.3f} eV (bottom)")
    else:
        wf_text = f"{wf['work_function_eV']:.3f} eV"
    return {
        "name": norm["name"],
        "protocol": prot.get("name") or "-",
        "library": prot.get("library") or "-",
        "pseudopotentials": ", ".join(f"{s['label']}: {s['pseudo']}" for s in norm["species"]),
        "cutoffs": f"{cut['ecutwfc']:g} / {(cut['ecutrho'] or 4 * cut['ecutwfc']):g} Ry",
        "kmesh": " x ".join(str(k) for k in km) if km else "-",
        "kshift": " ".join(str(k) for k in norm["scf"]["kshift"]),
        "occupations": occ["kind"] if occ["kind"] != "smearing" else f"{occ['smearing']} {occ['degauss']:g} Ry",
        "spin": norm["spin"],
        "hubbard": ", ".join(f"{k} {v:g}" for k, v in (hub.get("u") or {}).items()) + (f" ({hub['projector']})"
                                                                                        if hub.get("u") else "") or "-",
        "moments": ", ".join(f"{k} {v:+g}" for k, v in moments.items()) or "-",
        "atoms": str(len(norm["structure"]["atoms"])),
        "defect": str(dfct.get("label") or "-") + (f" ({dfct.get('cells')} cells, images "
                                                   f"{dfct.get('image_distance_A')} Å)" if dfct.get("label") else ""),
        "surface": surf_text,
        "work_function": wf_text,
        "relax": relax,
        "bands": str(summary.get("bands") or norm["bands"]["nbnd"] or "auto"),
        "path": " - ".join(p["label"] or "?" for p in norm["bands"]["path"]["points"]),
        "dos": " x ".join(str(k) for k in dkm) if dkm else "-",
        "conv_thr": f"{(norm['scf']['conv_thr'] or norm['electrons']['conv_thr']):g}",
        "gap": "-" if summary.get("gap_eV") is None else f"{summary['gap_eV']:.3f} eV",
        "fermi": "-" if summary.get("fermi_energy_eV") is None else f"{summary['fermi_energy_eV']:.3f} eV",
        "magnetization": "-" if summary.get("total_magnetization") is None else
        f"{summary['total_magnetization']:.2f} (abs. {summary.get('absolute_magnetization') or 0:.2f}) μB/cell",
        "time": "-" if summary.get("seconds") is None else _duration(summary["seconds"]),
        "qe_version": summary.get("qe_version") or "-",
        "nprocs": str(summary.get("nprocs") or "-"),
    }


DIGEST_LABELS = {"protocol": "Protocol", "library": "Library", "pseudopotentials": "Pseudopotentials",
                 "cutoffs": "Cutoffs (ecutwfc / ecutrho)", "kmesh": "SCF k-mesh", "kshift": "k-mesh shift",
                 "occupations": "Occupations", "spin": "Spin", "hubbard": "DFT+U", "moments": "Starting moments",
                 "atoms": "Atoms", "defect": "Defect", "surface": "Surface", "relax": "Relaxation", "bands": "Bands", "path": "Band path", "dos": "DOS k-mesh",
                 "conv_thr": "SCF conv_thr", "gap": "Gap along the path", "fermi": "Fermi energy",
                 "magnetization": "Magnetisation", "work_function": "Work function", "time": "Run time",
                 "qe_version": "Quantum ESPRESSO", "nprocs": "Processes"}
RESULT_KEYS = ("gap", "fermi", "magnetization", "work_function", "time")


def compare_rows(digests: list) -> list:
    """One row per setting: {"key", "label", "values": [one per run], "differs", "result"}; the recipe's settings
    first, then the results (gap, Fermi energy, time)."""
    rows = []
    for key, label in DIGEST_LABELS.items():
        values = [d.get(key, "-") for d in digests]
        rows.append({"key": key, "label": label, "values": values, "differs": len(set(values)) > 1,
                     "result": key in RESULT_KEYS})
    return rows


def _duration(s: float) -> str:
    return f"{s:.0f} s" if s < 90 else f"{s / 60:.1f} min" if s < 5400 else f"{s / 3600:.1f} h"


# ================================================================================================ provenance
def provenance(recipe: Mapping, library, summary: Mapping, *, files: Optional[Mapping] = None,
               user: Optional[Mapping] = None, job: Optional[Mapping] = None,
               finished: Optional[datetime.datetime] = None) -> dict:
    """The record of a run, to keep with its results: the recipe (normalised), the pseudopotential files (md5, size,
    the libraries that list them, with their citations), the program (version, processes, launcher), the time of each
    step, who ran it and when, what came out, and what to cite."""
    norm, _ = Q.normalize(recipe)
    libs = {d["name"]: d for d in (library.libraries() if hasattr(library, "libraries") else [])}
    pseudos, cite = [], []
    for s in norm["species"]:
        info = library.get(s["pseudo"]) if library is not None else None
        info = info or {}
        sources = list(info.get("sources") or [])
        item = {"species": s["label"], "element": s["element"], "file": s["pseudo"], "md5": info.get("md5"),
                "size": info.get("size"), "sources": sources, "own_file": bool(info.get("user")) or not sources,
                "functional": info.get("functional"), "relativistic": info.get("relativistic"),
                "pseudo_type": info.get("pseudo_type")}
        pseudos.append(item)
        for src in sources:
            c = (libs.get(src) or {}).get("citation")
            if c and c not in cite:
                cite.append(c)
    cite = ["P. Giannozzi et al., J. Phys.: Condens. Matter 21, 395502 (2009); P. Giannozzi et al., "
            "J. Phys.: Condens. Matter 29, 465901 (2017) - Quantum ESPRESSO"] + cite
    keep = ("qe_version", "nprocs", "launcher", "steps", "seconds", "fermi_energy_eV", "fermi_source", "gap_eV",
            "kpoints_path", "bands", "electrons", "lsda", "noncolin", "spinorbit", "warnings", "mpi_fallback", "dos",
            "gap_direct", "total_magnetization", "absolute_magnetization", "site_moments", "scf_from", "hubbard_moments",
            "hubbard_v", "scf_edges")
    return {
        "format": FORMAT, "version": 1,
        "created": (finished or datetime.datetime.now(datetime.timezone.utc)).replace(microsecond=0).isoformat(),
        "job": dict(job or {}), "user": dict(user or {}),
        "program": {"name": "Quantum ESPRESSO", "version": summary.get("qe_version"),
                    "steps": list((summary.get("steps") or {}).keys()), "nprocs": summary.get("nprocs"),
                    "launcher": summary.get("launcher")},
        "recipe": Q._plain(norm),
        "pseudopotentials": pseudos,
        "libraries": [{k: libs[n].get(k) for k in ("name", "family", "url", "licence", "citation")}
                      for n in sorted({src for p in pseudos for src in p["sources"]}) if n in libs],
        "result": {k: summary.get(k) for k in keep if k in summary},
        "files": dict(files or {}),
        "cite": cite,
    }


# ================================================================================================ spin texture
# bands.x with lsigma(1:3) = .true. writes <filband>.1, .2, .3: <sigma_x>, <sigma_y>, <sigma_z> of every Kohn-Sham state
# in the same layout as its energies file <filband>: a header " &plot nbnd=  40, nks=    23 /", then per k-point a
# line with the k-point (Cartesian, 2 pi / alat) and the nbnd values, ten per line in Fortran F9.3 (QE 7.5: the spin
# components to 0.001). Those values are the spin in units of hbar, s = sigma / 2 (|s| <= 1/2: a fully polarised
# state gives 0.5); the texture stores the Pauli expectation values sigma = 2 s (|sigma| <= 1, to 0.002) and is kept
# as qe_spin_texture.json (SPIN_FORMAT, version SPIN_VERSION). Version 1 held s itself under the names sx, sy, sz
# (upgrade_spin_texture doubles them).
SPIN_FORMAT = "prayoga-qe-spin-texture"
SPIN_VERSION = 2
SPIN_S_TO_SIGMA = 2.0                       # bands.x's s (hbar) -> sigma
SPIN_FILES = ("qe_spin.1", "qe_spin.2", "qe_spin.3")
SPIN_VALUE_WIDTH = 9                       # bands.x writes the values as 10F9.3


class SpinTextureError(ValueError):
    """bands.x's files cannot be read, or do not match the run's qe_bands.xml."""


def read_bands_x(path: str) -> tuple:
    """(k-points [nk, 3] in Cartesian units of 2 pi / alat, values [nk, nbnd]) of one of bands.x's files (the energies
    file or a lsigma component). Values are read by their fixed width, so that wide numbers that touch are split."""
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    if not lines:
        raise SpinTextureError(f"{os.path.basename(path)} is empty")
    m = re.search(r"nbnd\s*=\s*(\d+)\s*,\s*nks\s*=\s*(\d+)", lines[0])
    if not m:
        raise SpinTextureError(f"{os.path.basename(path)}: no '&plot nbnd=, nks=' header (not a bands.x file)")
    nbnd, nks = int(m.group(1)), int(m.group(2))
    per_k = math.ceil(nbnd / 10)
    kpts, vals, i = [], [], 1

    def values(line: str) -> list:
        out = []
        for j in range(0, len(line.rstrip()), SPIN_VALUE_WIDTH):
            cell = line[j:j + SPIN_VALUE_WIDTH].strip()
            if cell:
                out.append(float(cell))
        return out
    for _ in range(nks):
        while i < len(lines) and not lines[i].strip():
            i += 1
        if i + per_k >= len(lines) + 0 and i + per_k > len(lines) - 1 + 1:
            raise SpinTextureError(f"{os.path.basename(path)}: the file ends after {len(kpts)} of {nks} k-points")
        kpts.append([float(x) for x in lines[i].split()[:3]])
        row = []
        for line in lines[i + 1:i + 1 + per_k]:
            row += values(line)
        if len(row) != nbnd:
            raise SpinTextureError(f"{os.path.basename(path)}: k-point {len(kpts)} has {len(row)} values, {nbnd} expected")
        vals.append(row)
        i += 1 + per_k
    return np.array(kpts, float), np.array(vals, float)


def _xml_basics(path: str) -> dict:
    """What the texture needs from pw.x's XML: the cell (Angstrom), the reciprocal vectors (2 pi / alat), alat, the
    k-points (Cartesian, 2 pi / alat), the energies (eV) and whether the spins are non-collinear."""
    root = ET.parse(path).getroot()
    st = root.find("output/atomic_structure")
    alat = float(st.get("alat"))                                               # bohr
    cell = np.array([[float(x) for x in st.find(f"cell/a{i}").text.split()] for i in (1, 2, 3)]) * Q.BOHR_ANGSTROM
    bs = root.find("output/band_structure")
    rec = root.find("output/basis_set/reciprocal_lattice")
    b = np.array([[float(x) for x in rec.find(f"b{i}").text.split()] for i in (1, 2, 3)])
    ks = bs.findall("ks_energies")
    k = np.array([[float(x) for x in e.find("k_point").text.split()] for e in ks])
    eig = np.array([[float(x) * HARTREE_EV for x in e.find("eigenvalues").text.split()] for e in ks])
    flag = lambda name: (bs.findtext(name) or "false").strip().lower() == "true"  # noqa: E731
    return {"alat_bohr": alat, "cell_A": cell, "b_2pi_alat": b, "k_cart": k, "energies": eig,
            "noncolin": flag("noncolin"), "lsda": flag("lsda")}


def pt_symmetry(recipe) -> dict:
    """Whether the run's crystal with its starting moments has inversion x time reversal (P*T): {"pt": True / False /
    None (not known: spglib missing or it failed), "magnetic": bool, "time_reversal": bool (T itself a symmetry: no
    moments), "note"}. Moments: starting_magnetization along (angle1, angle2) (degrees from z, azimuth), else z."""
    norm, _ = Q.normalize(recipe)
    cell = np.asarray(Q.cell_vectors(norm["structure"]["lattice"]), float)
    frac = np.asarray(Q.cartesian_positions(norm), float) @ np.linalg.inv(cell)
    species = {s["label"]: s for s in norm["species"]}
    labels = [a["species"] for a in norm["structure"]["atoms"]]
    elements = sorted({species[lab]["element"] for lab in labels})     # by element: the moments tell Fe1 from Fe2
    numbers = [elements.index(species[lab]["element"]) + 1 for lab in labels]
    mags = []
    for lab in labels:
        s = species[lab]
        m = float(s.get("starting_magnetization") or 0.0)
        th, ph = math.radians(float(s.get("angle1") or 0.0)), math.radians(float(s.get("angle2") or 0.0))
        mags.append([m * math.sin(th) * math.cos(ph), m * math.sin(th) * math.sin(ph), m * math.cos(th)])
    mags = np.round(np.array(mags), 6)
    magnetic = bool(np.any(np.abs(mags) > 1e-6))
    out = {"pt": None, "magnetic": magnetic, "time_reversal": not magnetic, "note": ""}
    try:
        import spglib
    except ImportError:
        out["note"] = "symmetry not checked (spglib missing): pairs from the threshold rule only"
        return out
    minus = -np.eye(3, dtype=int)
    try:
        if not magnetic:
            sym = spglib.get_symmetry((cell, frac, numbers), symprec=1e-3) or {}
            out["pt"] = any(np.array_equal(r, minus) for r in sym.get("rotations", []))
        else:
            sym = spglib.get_magnetic_symmetry((cell, frac, numbers, mags), symprec=1e-3, mag_symprec=1e-3) or {}
            out["pt"] = any(np.array_equal(r, minus) and bool(t)
                            for r, t in zip(sym.get("rotations", []), sym.get("time_reversals", [])))
    except Exception as exc:  # noqa: BLE001 - spglib's own errors: the threshold rule still works
        out["note"] = f"symmetry not checked ({type(exc).__name__}): pairs from the threshold rule only"
    return out


def mark_pairs(energies: np.ndarray, sigma: np.ndarray, k_frac: np.ndarray, sym: dict, tol_meV: float) -> dict:
    """The degenerate pairs whose per-state spin is not defined: {"rule", "pairs": [[(n, m) 0-based] per k],
    "max_split_meV", "marked"}. P*T: every band, pairs of neighbours by energy at every k. Otherwise: at the
    time-reversal invariant k-points of a non-magnetic run (Kramers pairs) every band too; elsewhere neighbours within
    tol_meV whose spins nearly cancel (|s_n + s_m| < 0.2 |s_n|, or both nearly zero)."""
    nk, nb = energies.shape
    tol = tol_meV / 1000.0
    pairs, splits = [], []
    trim = np.all(np.abs(2 * k_frac - np.round(2 * k_frac)) < 1e-4, axis=1)
    rule = "PT" if sym.get("pt") else "threshold"
    for ik in range(nk):
        order = np.argsort(energies[ik])
        row = []
        whole = sym.get("pt") or (sym.get("time_reversal") and trim[ik])
        j = 0
        while j < nb - 1:
            n, m = int(order[j]), int(order[j + 1])
            de = abs(energies[ik, m] - energies[ik, n])
            if whole:
                row.append((n, m))
                splits.append(de)
                j += 2
                continue
            sn, ss = np.linalg.norm(sigma[ik, n]), np.linalg.norm(sigma[ik, n] + sigma[ik, m])
            if de < tol and (ss < 0.2 * sn or (sn < 0.02 and np.linalg.norm(sigma[ik, m]) < 0.02)):
                row.append((n, m))
                splits.append(de)
                j += 2
            else:
                j += 1
        pairs.append(row)
    return {"rule": rule, "pairs": pairs, "max_split_meV": round(1000 * max(splits), 2) if splits else 0.0,
            "marked": 2 * sum(len(r) for r in pairs)}


def spin_texture(folder: str, recipe, *, fermi_eV: Optional[float], fermi_source: str = "",
                 qe_version: Optional[str] = None, pair_tol_meV: float = 5.0, seed: str = "",
                 job_id: Optional[str] = None, made_by: str = "PRAYOGA DFT module") -> dict:
    """The spin texture of a bands run in ``folder`` (qe_bands.xml and bands.x's qe_spin.1-3) as the JSON of
    qe_spin_texture.json: sigma along the Cartesian axes of the input cell, all bands, absolute energies (eV) from
    the XML with the Fermi energy, k in crystal coordinates exactly as the XML's, the degenerate pairs."""
    xml = _xml_basics(os.path.join(folder, "qe_bands.xml"))
    if not xml["noncolin"]:
        raise SpinTextureError("the bands run is not non-collinear: no spin texture (lsigma needs spinors)")
    comps = []
    for name in SPIN_FILES:
        p = os.path.join(folder, name)
        if not os.path.isfile(p):
            raise SpinTextureError(f"bands.x wrote no {name}")
        comps.append(read_bands_x(p))
    k_bx = comps[0][0]
    nk, nb = xml["energies"].shape
    for (k, v), name in zip(comps, SPIN_FILES):
        if v.shape != (nk, nb):
            raise SpinTextureError(f"{name} has {v.shape[0]} k-points x {v.shape[1]} bands, qe_bands.xml "
                                   f"{nk} x {nb}")
        if np.max(np.abs(k - xml["k_cart"])) > 2e-5:
            raise SpinTextureError(f"{name}'s k-points differ from qe_bands.xml's")
    sigma = SPIN_S_TO_SIGMA * np.stack([c[1] for c in comps], axis=-1)       # [nk, nb, 3]: sigma = 2 s
    b = xml["b_2pi_alat"]
    k_frac = xml["k_cart"] @ np.linalg.inv(b)
    two_pi_alat = 2 * math.pi / (xml["alat_bohr"] * Q.BOHR_ANGSTROM)          # 1/Angstrom
    k_cart = xml["k_cart"] * two_pi_alat
    x = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(k_cart, axis=0), axis=1))]) if nk > 1 else np.zeros(1)
    ticks = []
    try:
        ticks = read_bands_xml(os.path.join(folder, "qe_bands.xml"), recipe)["ticks"]
        bx = read_bands_xml(os.path.join(folder, "qe_bands.xml"), recipe)["x"]
        x = np.array(bx, float)                                               # the same distances as the bands view
    except Exception:  # noqa: BLE001 - ticks need the recipe's path; the texture stands without them
        pass
    sym = pt_symmetry(recipe)
    pr = mark_pairs(xml["energies"], sigma, k_frac, sym, pair_tol_meV)
    tex = {
        "format": SPIN_FORMAT, "version": SPIN_VERSION,
        "program": {"name": "Quantum ESPRESSO", "version": qe_version, "tool": "bands.x", "lsigma": [True, True, True]},
        "made_by": made_by, "seed": seed, "job_id": job_id,
        "frame": {"spin_axes": "cartesian",
                  "about": "sigma along the Cartesian x, y, z axes in which the cell is given (as in qe_bands.xml)",
                  "lattice_A": np.round(xml["cell_A"], 8).tolist(),
                  "reciprocal_inv_A": np.round(b * two_pi_alat, 8).tolist(), "matches": "qe_bands.xml"},
        "layout": "path",
        "k_frac": np.round(k_frac, 8).tolist(), "k_cart_inv_A": np.round(k_cart, 8).tolist(),
        "x": [round(float(v), 6) for v in x], "ticks": ticks,
        "band_index": list(range(1, nb + 1)),
        "energy_reference": "absolute", "energies_eV": np.round(xml["energies"], 5).tolist(),
        "fermi_eV": fermi_eV, "fermi_source": fermi_source,
        "sigma_precision": 0.002, "sigma_from": "2 x bands.x's spin s (units of hbar)",
        "sx": np.round(sigma[..., 0], 3).tolist(), "sy": np.round(sigma[..., 1], 3).tolist(),
        "sz": np.round(sigma[..., 2], 3).tolist(),
        "pairs": {"rule": pr["rule"], "pair_tol_meV": pair_tol_meV, "cancel_fraction": 0.2,
                  "symmetry": sym, "kramers_at_trim": bool(sym.get("time_reversal")),
                  "by_k": [[[n + 1, m + 1] for n, m in row] for row in pr["pairs"]],
                  "max_split_meV": pr["max_split_meV"], "marked_states": pr["marked"]},
    }
    sm = ((Q.normalize(recipe)[0].get("spin_texture") or {}).get("map")) if recipe else None
    return map_layout(tex, sm) if sm else tex


def map_layout(tex: dict, sm: Mapping, window_eV: float = Q.SPIN_MAP_WINDOW_EV) -> dict:
    """A texture of a spin map (spin_texture.map) as layout "grid": the grid's axes (kx, ky offsets from the centre
    in 1/Angstrom; point j * n + i is (kx_i, ky_j)), and only the bands that come within window_eV of E_F somewhere
    on the grid (band_index keeps their pw.x numbers; bands.x's raw files keep them all)."""
    n = int(sm["n"])
    kc = np.asarray(tex["k_cart_inv_A"], float)
    if len(kc) != n * n:
        raise SpinTextureError(f"the map has {len(kc)} k-points, not {n} x {n}")
    centre = kc[(n * n - 1) // 2]
    out = dict(tex, layout="grid")
    out["grid"] = {"plane": "kxky", "n": n, "extent_inv_A": float(sm["extent"]), "centre_frac": list(sm["centre"]),
                   "centre_cart_inv_A": np.round(centre, 8).tolist(),
                   "kx_inv_A": np.round(kc[:n, 0] - centre[0], 6).tolist(),
                   "ky_inv_A": np.round(kc[::n, 1] - centre[1], 6).tolist(),
                   "order": "ky outer, kx inner: point j * n + i is (kx_i, ky_j)"}
    ef = tex.get("fermi_eV")
    if ef is None:
        return out
    e = np.asarray(tex["energies_eV"], float)
    keep = [j for j in range(e.shape[1]) if e[:, j].max() >= ef - window_eV and e[:, j].min() <= ef + window_eV]
    kept = {tex["band_index"][j] for j in keep}
    pick = lambda rows: [[row[j] for j in keep] for row in rows]  # noqa: E731
    pairs = dict(tex["pairs"])
    pairs["by_k"] = [[pq for pq in row if pq[0] in kept and pq[1] in kept] for row in tex["pairs"]["by_k"]]
    out.update(band_index=[tex["band_index"][j] for j in keep], energies_eV=pick(tex["energies_eV"]),
               sx=pick(tex["sx"]), sy=pick(tex["sy"]), sz=pick(tex["sz"]), pairs=pairs,
               bands_window_eV=[-window_eV, window_eV], bands_in_run=len(tex["band_index"]))
    return out


def spin_summary(tex: Mapping) -> dict:
    """A few numbers about a texture, for the run's summary."""
    p = tex.get("pairs") or {}
    nk, nb = len(tex.get("k_frac") or []), len(tex.get("band_index") or [])
    return {"kpoints": nk, "bands": nb, "pair_rule": p.get("rule"), "marked_states": p.get("marked_states"),
            "states": nk * nb, "max_split_meV": p.get("max_split_meV"),
            "symmetry_note": (p.get("symmetry") or {}).get("note") or ""}


def upgrade_spin_texture(tex: dict) -> dict:
    """A texture of an older version in this version's terms: version 1 held bands.x's spin s = sigma / 2 under the
    names sx, sy, sz - doubled here to sigma. Newer or current versions come back unchanged."""
    if int(tex.get("version") or 0) != 1 or not same_format(tex.get("format"), SPIN_FORMAT):
        return tex
    out = dict(tex)
    for c in ("sx", "sy", "sz"):
        out[c] = [[round(SPIN_S_TO_SIGMA * v, 3) for v in row] for row in tex.get(c) or []]
    out.update(version=SPIN_VERSION, sigma_precision=0.002,
               sigma_from="2 x bands.x's spin s (units of hbar); upgraded from version 1, which held s")
    return out


def check_spin_texture(tex: Mapping) -> None:
    """Refuse a texture file of another format or a newer major version (readers of this version)."""
    if not same_format(tex.get("format"), SPIN_FORMAT):
        raise SpinTextureError(f"not a spin texture file (format {tex.get('format')!r})")
    if int(tex.get("version") or 0) > SPIN_VERSION:
        raise SpinTextureError(f"spin texture format version {tex.get('version')} is newer than this program reads "
                               f"({SPIN_VERSION}): update PRAYOGA")
