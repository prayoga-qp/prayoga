# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The uniform k-mesh of a Wannierisation: the same list as Wannier90's utility/kmesh.pl, written by us into both the
nscf input (with weights) and the .win (without), so the two cannot disagree."""
from __future__ import annotations

import numpy as np


def full_mesh(mesh) -> np.ndarray:
    """All n1 x n2 x n3 points in fractional coordinates, in kmesh.pl's order (the first index slowest)."""
    n1, n2, n3 = (int(n) for n in mesh)
    if min(n1, n2, n3) < 1:
        raise ValueError("mesh: three whole numbers >= 1")
    return np.array([[x / n1, y / n2, z / n3] for x in range(n1) for y in range(n2) for z in range(n3)])


def nscf_kpoints(mesh) -> str:
    """The K_POINTS card of the nscf (crystal coordinates, weights 1/N), as kmesh.pl prints it."""
    k = full_mesh(mesh)
    w = 1.0 / len(k)
    return f"K_POINTS crystal\n{len(k)}\n" + "".join(f"{a:12.8f}{b:12.8f}{c:12.8f}{w:14.6e}\n" for a, b, c in k)


def win_kpoints(mesh) -> str:
    """The `begin kpoints` block of the .win (kmesh.pl's 'wan' form: no weights)."""
    k = full_mesh(mesh)
    return "begin kpoints\n" + "".join(f"{a:12.8f}{b:12.8f}{c:12.8f}\n" for a, b, c in k) + "end kpoints\n"
