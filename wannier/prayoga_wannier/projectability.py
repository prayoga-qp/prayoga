# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Projectability: how much of each Bloch state lies on the atomic orbitals a recipe's projections stand for
(phase W4b), from projwfc.x's ``filproj`` file (Löwdin-orthogonalised pseudo-atomic orbitals, as the DFT module's
band colouring). Used to choose states for projectability disentanglement (prayoga_wannier.disentangle) and, by the
server, to suggest windows from a DFT run's path.

    pj = read_filproj("dft/wannier_proj.projwfc_up")             # states (atom, l, m), |<psi|phi>|^2 (ns, nk, nbnd)
    p = projectability(pj, species, {"Si": ["sp3"]})            # (nk, nbnd), 0 ... 1

A projection stands for the orbitals it is made of: sp3 for s and p, sp2 for s, px, py, single orbitals for
themselves. Spin-orbit runs list (j, mj) states: an orbital then stands for its whole l.
"""
from __future__ import annotations

import re
from typing import Mapping, Optional, Sequence

import numpy as np

# hybrids -> the atomic orbitals they are made of (Wannier90's definitions)
HYBRID_SPAN = {"sp": ["s", "px"], "sp2": ["s", "px", "py"], "sp3": ["s", "p"], "sp3d": ["s", "p", "dz2"],
               "sp3d2": ["s", "p", "dz2", "dx2-y2"]}
L_OF = {"s": 0, "p": 1, "d": 2, "f": 3}
# Quantum ESPRESSO's real spherical harmonics: (l, m) of each single orbital (projwfc.x's m)
QE_LM = {"pz": (1, 1), "px": (1, 2), "py": (1, 3),
         "dz2": (2, 1), "dxz": (2, 2), "dyz": (2, 3), "dx2-y2": (2, 4), "dxy": (2, 5),
         "fz3": (3, 1), "fxz2": (3, 2), "fyz2": (3, 3), "fz(x2-y2)": (3, 4), "fxyz": (3, 5),
         "fx(x2-3y2)": (3, 6), "fy(3x2-y2)": (3, 7)}


def read_filproj(path: str) -> dict:
    """projwfc.x's filproj file: {"states": [(atom 0-based, l, m or None)], "proj": (ns, nk, nbnd)}."""
    with open(path, encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    head = None
    for i in range(len(lines) - 1):
        t = lines[i].split()
        if len(t) == 3 and all(x.isdigit() for x in t):
            u = lines[i + 1].replace(".", "").split()
            if len(u) == 2 and all(x.upper() in ("T", "F", "TRUE", "FALSE") for x in u):
                head = i
                break
    if head is None:
        raise ValueError(f"{path} is not a projwfc.x filproj file")
    ns, nk, nb = (int(x) for x in lines[head].split())
    state_re = re.compile(r"^\s*(\d+)\s+(\d+)\s*([A-Za-z][A-Za-z0-9_\-]*)\s+(\S+)\s+(.*)$")
    states, proj, pos = [], np.empty((ns, nk, nb)), head + 2
    for s in range(ns):
        m = state_re.match(lines[pos])
        if m is None:
            raise ValueError(f"{path}: cannot read the state header {lines[pos]!r}")
        nums = m.group(5).split()
        mm = int(nums[2]) if len(nums) > 2 and re.fullmatch(r"[-+]?\d+", nums[2]) else None
        states.append((int(m.group(2)) - 1, int(nums[1]), mm))
        data = np.array(" ".join(lines[pos + 1:pos + 1 + nk * nb]).split(), float)
        if data.size != 3 * nk * nb:
            raise ValueError(f"{path}: state {s + 1} has {data.size // 3} values, expected {nk * nb}")
        proj[s] = data[2::3].reshape(nk, nb)
        pos += 1 + nk * nb
    return {"states": states, "proj": proj}


def orbitals_of(name: str) -> list:
    """The (l, m or None) a projection name stands for (m None: all of that l)."""
    out = []
    for part in HYBRID_SPAN.get(name, [name]):
        if part in L_OF:
            out.append((L_OF[part], None))
        elif part in QE_LM:
            out.append(QE_LM[part])
        else:
            raise ValueError(f"'{name}': no atomic orbitals for this projection")
    return out


def projectability(pj: Mapping, species: Sequence[str], projections: Mapping, *, nk: Optional[int] = None,
                   half: Optional[int] = None, exclude_bands: Sequence[int] = ()) -> np.ndarray:
    """(nk, nb): the weight of each state on the projections' orbitals (summed over the atoms of each element),
    clipped to [0, 1]. half 0 / 1: the spin-up / spin-down half of a file that lists both (nk given);
    exclude_bands (1-based) are left out, as Wannier90 leaves them out."""
    P = np.asarray(pj["proj"], float)
    if half is not None and nk is not None and P.shape[1] == 2 * nk:
        P = P[:, half * nk:(half + 1) * nk]
    wanted = {}
    for el, names in projections.items():
        if el == "expert":
            raise ValueError("projectability needs projections by element (not expert lines)")
        if el not in species:
            raise ValueError(f"{el}: no such element in the structure")
        wanted[el] = [lm for n in names for lm in orbitals_of(str(n))]
    W = np.zeros(P.shape[1:])
    for s, (atom, l, m) in enumerate(pj["states"]):
        if not 0 <= atom < len(species) or species[atom] not in wanted:
            continue
        for wl, wm in wanted[species[atom]]:
            if l == wl and (wm is None or m is None or m == wm):
                W += P[s]
                break
    keep = [b for b in range(W.shape[1]) if b + 1 not in set(exclude_bands)]
    return np.clip(W[:, keep], 0.0, 1.0)
