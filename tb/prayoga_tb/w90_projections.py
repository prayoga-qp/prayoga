# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""What each Wannier function was projected on: the site, the angular momentum l and the real harmonic mr, in
Wannier90's order of the functions.

Two sources, the first preferred:

* ``from_nnkp(text)``: the ``projections`` (or ``spinor_projections``) block of seedname.nnkp, written by
  ``wannier90.x -pp`` - Wannier90's own list, one entry per function;
* ``from_win(text)``: the ``projections`` block of seedname.win, expanded the way Wannier90 3.1 expands it
  (checked against ``wannier90.x -pp``): the lines in order; within a line the atoms of the named site (in the order
  of atoms_frac / atoms_cart), then l ascending (hybrids, l < 0, first; ``Ni:d;s`` gives s before d), then mr
  ascending, then (spinors) spin up and down.

Each entry is {"frac": site in fractional coordinates, "l", "mr", "name", "spin": None | +1 | -1}. Names are
Wannier90's (s; pz, px, py; dz2, dxz, dyz, dx2-y2, dxy; fz3, ...; sp3-1, ...). ``orbital_l(entry)`` is the l of an
atomic projection (0-3) and None for a hybrid. Random projections and SCDM have no list: the functions stay unnamed.
"""
from __future__ import annotations

import re
from typing import Optional

import numpy as np

NAMES = {0: ["s"], 1: ["pz", "px", "py"], 2: ["dz2", "dxz", "dyz", "dx2-y2", "dxy"],
         3: ["fz3", "fxz2", "fyz2", "fz(x2-y2)", "fxyz", "fx(x2-3y2)", "fy(3x2-y2)"],
         -1: ["sp-1", "sp-2"], -2: ["sp2-1", "sp2-2", "sp2-3"], -3: ["sp3-1", "sp3-2", "sp3-3", "sp3-4"],
         -4: ["sp3d-1", "sp3d-2", "sp3d-3", "sp3d-4", "sp3d-5"],
         -5: ["sp3d2-1", "sp3d2-2", "sp3d2-3", "sp3d2-4", "sp3d2-5", "sp3d2-6"]}
# the angular part of a projection line: a name -> (l, [mr, ...])
SHELLS = {"s": (0, [1]), "p": (1, [1, 2, 3]), "d": (2, [1, 2, 3, 4, 5]), "f": (3, list(range(1, 8))),
          "sp": (-1, [1, 2]), "sp2": (-2, [1, 2, 3]), "sp3": (-3, [1, 2, 3, 4]), "sp3d": (-4, [1, 2, 3, 4, 5]),
          "sp3d2": (-5, [1, 2, 3, 4, 5, 6])}
for _l, _names in NAMES.items():
    for _m, _n in enumerate(_names):
        if _l >= 0:
            SHELLS.setdefault(_n, (_l, [_m + 1]))
SHELLS.update({"dx2y2": (2, [4]), "dx2-y2": (2, [4]), "pz": (1, [1]), "px": (1, [2]), "py": (1, [3]),
               "fz(x2-y2)": (3, [4]), "fx(x2-3y2)": (3, [6]), "fy(3x2-y2)": (3, [7])})
for _l, _names in NAMES.items():
    if _l < 0:
        for _m, _n in enumerate(_names):
            SHELLS[_n] = (_l, [_m + 1])


def name_of(l: int, mr: int) -> str:
    names = NAMES.get(int(l))
    return names[int(mr) - 1] if names and 1 <= int(mr) <= len(names) else f"l{l}m{mr}"


def orbital_l(entry) -> Optional[int]:
    """l of an atomic projection (s, p, d, f); None for a hybrid or an unknown function."""
    if not entry:
        return None
    l = entry.get("l")
    return int(l) if l is not None and 0 <= int(l) <= 3 else None


def from_nnkp(text: str) -> Optional[list]:
    """The projections of a .nnkp (None when it has none, e.g. auto_projections)."""
    m = re.search(r"begin\s+(spinor_)?projections\s*\n(.*?)\n\s*end\s+(spinor_)?projections", text, re.I | re.S)
    if not m:
        return None
    spinor = bool(m.group(1))
    rows = [r.split() for r in m.group(2).splitlines() if r.strip()]
    n = int(rows[0][0])
    step = 3 if spinor else 2
    out = []
    for i in range(n):
        r = rows[1 + step * i]
        l, mr = int(r[3]), int(r[4])
        out.append({"frac": [float(x) for x in r[:3]], "l": l, "mr": mr, "name": name_of(l, mr),
                    "spin": int(rows[1 + step * i + 2][0]) if spinor else None})
    return out or None


def _atoms(text: str):
    """(labels, fractional positions) of the atoms of a .win."""
    from .wannier90 import _block, parse_win
    geo = parse_win(text)
    lat = geo["lattice"]
    rows = _block(text, "atoms_frac")
    if rows is None:
        rows = [r for r in (_block(text, "atoms_cart") or []) if r]
        if rows and rows[0].lower().startswith(("bohr", "ang")):
            rows = rows[1:]
    labels = [r.split()[0] for r in rows if r]
    frac = np.asarray(geo["cart"], float) @ np.linalg.inv(lat)
    return labels, frac, lat


def _angular(spec: str) -> list:
    """'s;p' / 'd' / 'l=2,mr=1,3' / 'l=1;l=2' -> [(l, mr), ...] in Wannier90's order (l ascending, mr ascending)."""
    want = {}
    for part in spec.split(";"):
        part = part.strip().lower()
        if not part:
            continue
        m = re.match(r"l\s*=\s*(-?\d+)\s*(?:,\s*mr\s*=\s*([\d,\s]+))?$", part)
        if m:
            l = int(m.group(1))
            mrs = [int(x) for x in re.split(r"[,\s]+", m.group(2).strip())] if m.group(2) else \
                list(range(1, len(NAMES[l]) + 1))
        elif part in SHELLS:
            l, mrs = SHELLS[part]
        else:
            raise ValueError(f"unknown projection {part!r}")
        want.setdefault(l, set()).update(mrs)
    return [(l, mr) for l in sorted(want) for mr in sorted(want[l])]


def from_win(text: str) -> Optional[list]:
    """The projections of a .win's projections block, as Wannier90 expands them (None without the block, with
    random projections or auto_projections)."""
    from .wannier90 import _block
    rows = _block(text, "projections")
    if not rows or re.search(r"^\s*auto_projections\s*[=:]?\s*(t|true|\.true\.)", text, re.I | re.M):
        return None
    spinor = bool(re.search(r"^\s*spinors\s*[=:]?\s*(t|true|\.true\.)", text, re.I | re.M))
    labels, frac, lat = _atoms(text)
    out = []
    for row in filter(None, rows):
        if row.lower() in ("random", "bohr", "ang"):
            if row.lower() == "random":
                return None
            continue
        parts = row.split(":")
        site, ang = parts[0].strip(), parts[1] if len(parts) > 1 else ""
        if site.lower().startswith(("f=", "c=")):
            v = np.array([float(x) for x in site[2:].split(",")])
            sites = [v if site.lower().startswith("f=") else v @ np.linalg.inv(lat)]
        else:
            sites = [frac[i] for i, lab in enumerate(labels) if lab.lower() == site.lower()]
            if not sites:
                raise ValueError(f"projection site {site!r} is not an atom of the .win")
        for f in sites:
            for l, mr in _angular(ang):
                for sp in ((1, -1) if spinor else (None,)):
                    out.append({"frac": [float(x) for x in f], "l": l, "mr": mr, "name": name_of(l, mr), "spin": sp})
    return out or None
