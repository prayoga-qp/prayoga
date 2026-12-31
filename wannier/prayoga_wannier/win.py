# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The Wannier90 input (``seedname.win``) written from a normalised recipe and the structure of the DFT run.

    text = write_win(norm, structure, efermi=6.2, path=[("G", [0, 0, 0], "X", [0.5, 0, 0.5]), ...])

structure: {"lattice": (3, 3) Å (rows a1 a2 a3), "species": [element per atom], "frac": (n_atoms, 3)}; ``labels``
(the QE species labels, e.g. Fe1 / Fe2) are written instead of the elements when given. Energies of the windows are
absolute (recipe values + efermi). The run always writes the model files: _hr.dat, _wsvec.dat (use_ws_distance),
_tb.dat and _centres.xyz.
"""
from __future__ import annotations

import re
from typing import Mapping, Optional

import numpy as np

from .kmesh import win_kpoints
from .recipe import band_list_text, resolve_num_wann


def _fmt(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (float, np.floating)):
        return float_text(v)
    return str(v)


def float_text(v) -> str:
    """A real for wannier90's / postw90's input: the shortest text that reads back as the same double (Python's repr:
    0.1, 1000.0, 2.5e-07, 1e-09 - wannier90 3.1 reads keywords list-directed, which takes all of these). Never rounds:
    a fixed number of decimals turned dis_conv_tol 1e-9 into 0 (issue 39)."""
    x = float(v)
    if not np.isfinite(x):
        raise ValueError(f"not a finite number: {v!r}")
    return repr(x)


def _element(label: str) -> str:
    m = re.match(r"[A-Z][a-z]?", str(label))
    return m.group(0) if m else str(label)


def projection_lines(projections: Mapping, labels=None) -> list:
    """{Si: [sp3], Fe: [s, p, d], expert: [...]} -> ['Si:sp3', 'Fe:s;p;d', ...]. With the atoms' ``labels`` (the
    names atoms_frac uses), a key that is an element written there under other labels (Ni for Ni1 and Ni2, the two
    spin sublattices of an antiferromagnet) becomes one line per label: Wannier90 matches projection sites to the
    atoms_frac names exactly ("param_get_projection: Atom site not recognised ni")."""
    present = list(dict.fromkeys(labels or []))
    out = []
    for el, names in projections.items():
        if el == "expert":
            out += list(names)
            continue
        sites = [el] if not present or el in present else [lab for lab in present if _element(lab) == el] or [el]
        out += [f"{s}:" + ";".join(names) for s in sites]
    return out


def write_win(norm: Mapping, structure: Mapping, *, efermi: float = 0.0, path: Optional[list] = None,
              num_wann: Optional[int] = None, restart: Optional[str] = None, subspace: bool = False) -> str:
    """The .win of a normalised recipe. subspace=True: for the files already rotated into the disentangled subspace
    (projectability disentanglement, prayoga_wannier.disentangle): num_bands = num_wann, no exclusions, no windows.
    Projectability disentanglement is done before wannier90.x, so its .win carries no dis_* keywords either way; SCDM
    writes auto_projections instead of the projections block."""
    species = list(structure["species"])
    nw = num_wann if num_wann is not None else resolve_num_wann(norm, species)
    if nw is None:
        raise ValueError("num_wann cannot be counted from expert projections: give it in the recipe")
    nb = norm["num_bands"] if norm["num_bands"] is not None else nw
    if subspace:
        nb = nw
    kv = [("num_wann", nw), ("num_bands", nb)]
    if norm["exclude_bands"] and not subspace:
        kv.append(("exclude_bands", band_list_text(norm["exclude_bands"])))
    if norm["spin"] == "spinor":
        kv.append(("spinors", True))
    w = norm.get("windows")
    if w and nb > nw and "outer" in w and not w.get("projectability"):
        kv += [("dis_win_min", efermi + w["outer"][0]), ("dis_win_max", efermi + w["outer"][1])]
        if "frozen" in w:
            kv += [("dis_froz_min", efermi + w["frozen"][0]), ("dis_froz_max", efermi + w["frozen"][1])]
        kv.append(("dis_num_iter", norm["iterations"]["disentangle"]))
    kv.append(("num_iter", norm["iterations"]["localise"]))
    kv += [("use_ws_distance", norm["options"]["use_ws_distance"]),
           ("guiding_centres", norm["options"]["guiding_centres"]),
           ("write_hr", True), ("write_tb", True), ("write_xyz", True), ("translate_home_cell", False)]
    if path:
        kv.append(("bands_plot", True))
    if restart:
        kv.append(("restart", restart))
    if subspace and "precond" not in norm.get("extra", {}):
        kv.append(("precond", True))           # rotated files: the plain steepest descent can run away (Si 6³)
    if norm.get("scdm"):
        kv.append(("auto_projections", True))
    kv += sorted((k, v) for k, v in norm.get("extra", {}).items() if not (norm.get("scdm") and k == "auto_projections"))
    kv.append(("mp_grid", " ".join(str(n) for n in norm["mesh"])))

    lines = [f"! {norm['seed']}: written by prayoga_wannier from a prayoga-wannier-recipe (do not edit by hand)", ""]
    width = max(len(k) for k, _ in kv)
    lines += [f"{k:<{width}} = {_fmt(v)}" for k, v in kv]
    if norm.get("scdm"):
        lines += [""]
    else:
        lines += ["", "begin projections", *projection_lines(norm["projections"], structure.get("labels")),
                  "end projections", ""]
    lat = np.asarray(structure["lattice"], dtype=float)
    lines += ["begin unit_cell_cart", "ang", *("  " + "  ".join(f"{x:14.8f}" for x in row) for row in lat),
              "end unit_cell_cart", ""]
    labels = structure.get("labels") or species
    frac = np.asarray(structure["frac"], dtype=float)
    lines += ["begin atoms_frac", *(f"  {lab:<4} " + "  ".join(f"{x:12.8f}" for x in f) for lab, f in zip(labels, frac)),
              "end atoms_frac", ""]
    if path:
        lines.append("begin kpoint_path")
        for a, ka, b, kb in path:
            lines.append(f"  {a} " + " ".join(f"{x:.6f}" for x in ka) + f"   {b} " + " ".join(f"{x:.6f}" for x in kb))
        lines += ["end kpoint_path", ""]
    return "\n".join(lines) + "\n" + win_kpoints(norm["mesh"])


def parse_win_keywords(text: str) -> dict:
    """The key = value lines of a .win (lower-case keys; blocks and comments left out), for comparisons."""
    out, block = {}, None
    for raw in text.splitlines():
        line = raw.split("!")[0].split("#")[0].strip()
        if not line:
            continue
        low = line.lower()
        if low.startswith("begin"):
            block = low.split()[1] if len(low.split()) > 1 else "?"
            continue
        if low.startswith("end"):
            block = None
            continue
        if block:
            continue
        for sep in ("=", ":"):
            if sep in line:
                k, v = line.split(sep, 1)
                out[k.strip().lower()] = v.strip()
                break
        else:
            parts = line.split(None, 1)
            if len(parts) == 2:
                out[parts[0].lower()] = parts[1].strip()
    return out


def parse_win_block(text: str, name: str) -> Optional[list]:
    """The lines of a `begin <name>` ... `end <name>` block (comments stripped), or None."""
    lines, inside = [], False
    for raw in text.splitlines():
        line = raw.split("!")[0].split("#")[0].strip()
        low = line.lower()
        if low.replace(" ", "") == f"begin{name}":
            inside = True
            continue
        if inside and low.replace(" ", "") == f"end{name}":
            return lines
        if inside and line:
            lines.append(line)
    return None
