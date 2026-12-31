# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Phonons of a recipe by finite displacements (P4, claude/dft-phonons-plan.md): the ``phonons`` block with ``method:
finite_displacement``, its checks, the displacements phonopy chooses, the recipe of each displaced supercell (an SCF
with forces) and the size of the job. Covers what ph.x refuses (DFT+U+V, ortho-atomic U, hybrids, meta-GGA, TS-vdW,
non-collinear magnets with PAW, DFT-D3): pw.x's forces are all it needs.

    phonons:
      method: finite_displacement
      supercell: [2, 2, 2]          # or a 3 x 3 matrix of whole numbers; or, without it,
      supercell_min_length: 10.0    # Angstrom: each lattice vector repeated to at least this (the default; 1 along vacuum)
      displacement: 0.01            # Angstrom (phonopy's default)
      nac: auto                     # the LO-TO term: auto | off | {epsilon: [[...]], born: [[[...]], ...]} (given)
      path: bands                   # as for dfpt
      dos: true

``nac`` (decision D6): **auto** - an insulator (fixed occupations) whose Gamma point ph.x can do gets epsilon_inf and
the Born charges from a DFPT run at Gamma, otherwise none (a metal needs none; for the rest a warning that the LO-TO
splitting is missing); **off**; **given** - epsilon_inf (3 x 3) and one 3 x 3 Born charge per atom of the cell, in the
recipe's atom order.

The displacements are phonopy's (4.13: symmetry from spglib, with the magnetic moments so that a magnet's symmetry is
its magnetic one; +/- only where symmetry does not give the opposite one). Each displaced supercell is a recipe of its
own: the cell repeated, one atom moved, the SCF k-mesh reduced so the k-points per reciprocal length stay the same,
conv_thr scaled with the number of atoms (it is a total energy), forces on (tprnfor), no bands of its own.
"""
from __future__ import annotations

import copy
import math
from typing import Mapping, Optional

DISPLACEMENT = 0.01                # Angstrom
DISPLACEMENT_RANGE = (0.002, 0.05)
SUPERCELL_MIN_LENGTH = 10.0        # Angstrom
SUPERCELL_SHORT = 8.0              # Angstrom: a supercell vector shorter than this gives poor force constants
# The default supercell: among those within SIMILAR_SIZE of the smallest that reaches supercell_min_length, the one
# with the most of the path's labelled points on its q-grid (computed, not interpolated). fd_si (stack, 22 Dec 2026):
# Si 3 x 3 x 3 (54 atoms) has neither X nor L on its grid - X TA came out 122 cm-1 against DFPT's 139 (-12 %), L TA
# 101 against 106; the cubic cell 2 x 2 x 2 (64 atoms) has both.
SIMILAR_SIZE = 1.25
# One displaced supercell's SCF against the run-time model's SCF work, by pseudopotential type (the largest of a
# recipe's species; unknown: the largest of all): the model was fitted on small cells. Ultrasoft: fd_si (54 atoms, 10
# k-points, 19 iterations, 4 processes: 279.8 s against 613 s; 64 atoms 272.8 s against 5.4 min, Check / real 1.19).
# PAW: fd_mgo on the stack (64 atoms, 4 processes: 143.0 / 149.1 s against 4.0 min at 0.456, Check / real 1.65) -
# 0.30 leaves it about 1.08 high. Norm-conserving: the ultrasoft value until a run measures it.
SUPERCELL_SCF_FACTORS = {"US": 0.456, "PAW": 0.30, "NC": 0.456}
SUPERCELL_SCF_FACTOR = SUPERCELL_SCF_FACTORS["US"]
# A displaced supercell's memory against prayoga_dft.qe.memory_need's arrays, by pseudopotential type (the largest of
# a recipe's species; unknown: the largest). pw.x's "Estimated total dynamical RAM" on the stack, 64-atom supercells
# on 4 processes, with the real files: Si (ultrasoft) 4.18 GB against arrays 1.40 GB (x2.99), MgO (PAW) 1.94 against
# 1.35 (x1.43) - pw.x's largest array is addusforce (the augmentation charges' forces: 780 / 286 MB per process),
# mostly not divided among the processes and not in memory_need. Fitted with about 5 % to spare, so the Check stays
# above pw.x's own (Check / pw.x 1.05 for both). The first value, 2.4, came from the cloud's stand-in files
# (the test fixtures, not the real projectors): their arrays were 1.76 GB for the 64-atom Si, the real file's 1.40.
# Norm-conserving: 2.4 until a run measures it. The processes' own memory (memory_need's processes_mb) comes on top.
SUPERCELL_MEMORY_FACTORS = {"US": 3.15, "PAW": 1.5, "NC": 2.4}
# A displaced supercell's SCF with a HUBBARD card against the model (which has no Hubbard projections or their
# ortho-atomic orthogonalisation): fd_nio_uv on the stack (22 Dec; 64 atoms, U+V ortho-atomic, ultrasoft Ni, 24
# processes in one pool, Davidson) - supercell 1's SCF 8 h 20 min (27 iterations, ~18 min each) against 102.5 min.
# One run, and it mixes the Hubbard work with 24 processes in one pool on one k-point at a time (the model's
# parallel efficiency was fitted on 4): the 32-atom U+V repeat on fewer processes is to separate the two.
SUPERCELL_HUBBARD_FACTOR = 4.9
# k-point pools (pw.x -nk) for a displaced supercell's SCF: the largest divisor of the processes that is at most the
# k-points, keeps at least POOL_MIN_PROCS processes in a pool, and keeps the memory - each pool holds its own copy of
# the grids, projectors and work arrays - within the worker's limit. Before 22 Dec every SCF ran in one pool.
POOL_MIN_PROCS = 4
SUPERCELL_MEMORY_FACTOR = SUPERCELL_MEMORY_FACTORS["US"]
NAC_MODES = ("auto", "off", "given")
# Runs of displaced supercells (P4 part 2 the runner, part 3 the server); False refuses them at Check time.
RUNS = True


def normalize(raw: Mapping, out) -> dict:
    """The finite-displacement fields of a phonons block (qe_phonons.normalize calls it): supercell (a 3 x 3 matrix or
    None), supercell_min_length, displacement, nac {"mode", "epsilon", "born"}."""
    sc = raw.get("supercell")
    matrix = None
    if sc is not None:
        if (isinstance(sc, (list, tuple)) and len(sc) == 3
                and all(isinstance(x, int) and not isinstance(x, bool) for x in sc)):
            matrix = [[int(sc[i]) if i == j else 0 for j in range(3)] for i in range(3)]
        elif (isinstance(sc, (list, tuple)) and len(sc) == 3
              and all(isinstance(r, (list, tuple)) and len(r) == 3 and all(isinstance(x, int) and not isinstance(x, bool)
                                                                            for x in r) for r in sc)):
            matrix = [[int(x) for x in r] for r in sc]
        else:
            out.err("phonons.supercell", "phonons.supercell", "supercell is three whole numbers ([2, 2, 2]) or a 3 x 3 "
                    "matrix of whole numbers")
        if matrix is not None:
            det = round(_det(matrix))
            if det < 1:
                out.err("phonons.supercell", "phonons.supercell", f"the supercell matrix has determinant {det}: it must be "
                        "1 or more (a right-handed repetition of the cell)")
                matrix = None
            elif det > 1000:
                out.err("phonons.supercell", "phonons.supercell", f"the supercell holds {det} cells: at most 1000")
                matrix = None
        if raw.get("supercell_min_length") is not None:
            out.err("phonons.supercell", "phonons.supercell_min_length", "give supercell or supercell_min_length, not both")
    length = raw.get("supercell_min_length", SUPERCELL_MIN_LENGTH)
    if not isinstance(length, (int, float)) or isinstance(length, bool) or not 3.0 <= float(length) <= 40.0:
        out.err("phonons.supercell_min_length", "phonons.supercell_min_length", "supercell_min_length is a length in "
                f"Angstrom from 3 to 40 ({SUPERCELL_MIN_LENGTH:g} by default)")
        length = SUPERCELL_MIN_LENGTH
    disp = raw.get("displacement", DISPLACEMENT)
    lo, hi = DISPLACEMENT_RANGE
    if not isinstance(disp, (int, float)) or isinstance(disp, bool) or not lo <= float(disp) <= hi:
        out.err("phonons.displacement", "phonons.displacement", f"displacement is in Angstrom, from {lo:g} to {hi:g} "
                f"({DISPLACEMENT:g} by default)")
        disp = DISPLACEMENT
    return {"supercell": matrix, "supercell_min_length": None if matrix is not None else float(length),
            "displacement": float(disp), "nac": _nac(raw.get("nac", "auto"), out)}


def _nac(v, out) -> dict:
    if isinstance(v, str) and v.lower() in ("auto", "off"):
        return {"mode": v.lower(), "epsilon": None, "born": None}
    if v is False:
        return {"mode": "off", "epsilon": None, "born": None}
    if isinstance(v, Mapping):
        unknown = set(v) - {"epsilon", "born"}
        if unknown:
            out.err("phonons.nac", "phonons.nac", f"unknown field(s) {', '.join(sorted(unknown))}: nac given is {{epsilon: "
                    "3 x 3, born: one 3 x 3 per atom}}")
        eps, born = v.get("epsilon"), v.get("born")
        if not _mat3(eps) or any(float(eps[i][i]) < 1.0 for i in range(3)):
            out.err("phonons.nac.epsilon", "phonons.nac.epsilon", "epsilon is epsilon_inf as a 3 x 3 matrix (diagonal 1 or "
                    "more)")
            eps = None
        if not isinstance(born, (list, tuple)) or not born or not all(_mat3(z) for z in born):
            out.err("phonons.nac.born", "phonons.nac.born", "born is one 3 x 3 Born charge matrix per atom of the cell, in "
                    "the recipe's atom order")
            born = None
        return {"mode": "given", "epsilon": [[float(x) for x in r] for r in eps] if eps else None,
                "born": [[[float(x) for x in r] for r in z] for z in born] if born else None}
    out.err("phonons.nac", "phonons.nac", "nac is auto, off, or {epsilon: [[...]], born: [[[...]], ...]} (given values)")
    return {"mode": "auto", "epsilon": None, "born": None}


def _mat3(m) -> bool:
    return (isinstance(m, (list, tuple)) and len(m) == 3
            and all(isinstance(r, (list, tuple)) and len(r) == 3
                    and all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in r)
                    for r in m))


def _det(m) -> float:
    return (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
            + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))


def _cell_cart(norm: Mapping):
    from . import qe as Q
    cell = Q.cell_vectors(norm["structure"]["lattice"])
    cart = Q.cartesian_positions(norm)
    return cell, cart


def shortest_image(lattice) -> float:
    """The shortest lattice vector of a cell (Angstrom): the distance from an atom to its nearest periodic image, which
    sets the force constants' reach (half of it)."""
    import itertools
    import numpy as np
    lat = np.asarray(lattice, float)
    best = math.inf
    for c in itertools.product(range(-2, 3), repeat=3):
        if any(c):
            best = min(best, float(np.linalg.norm(np.asarray(c) @ lat)))
    return best


def _conventional(norm: Mapping, labels: bool = True):
    """spglib's conventional cell in the cell's vectors (rows; rational), with the species labels as kinds (a magnet's
    labels: its magnetic cell) or the elements only (the crystal's cubic cell under an AFM order); None if unknown."""
    import numpy as np
    import spglib
    cell, cart = _cell_cart(norm)
    el = {s["label"]: s.get("element") or s["label"] for s in norm.get("species") or []}
    kinds = {}
    nums = [kinds.setdefault((el.get(a["species"], a["species"]),) + ((a["species"],) if labels else ()),
                             len(kinds) + 1) for a in norm["structure"]["atoms"]]
    frac = np.asarray(cart) @ np.linalg.inv(np.asarray(cell))
    try:
        ds = spglib.get_symmetry_dataset((np.asarray(cell), frac, nums), symprec=1e-4)
    except Exception:  # noqa: BLE001
        return None
    if ds is None:
        return None
    m = np.linalg.inv(np.asarray(ds.transformation_matrix)).T
    if np.linalg.det(m) < 0:
        m = -m
    return m


def conventional_matrix(norm: Mapping) -> Optional[list]:
    """The conventional cell in the cell's vectors (spglib's standardisation: fcc and bcc primitive cells give their
    cubic cell), as whole numbers; None when it is the cell itself or not a whole-number repetition."""
    import numpy as np
    m = _conventional(norm)
    if m is None or not np.allclose(m, np.round(m), atol=1e-6):
        return None
    m = np.round(m).astype(int)
    if abs(round(float(np.linalg.det(m)))) <= 1:
        return None
    return m.tolist()


def conventional_bases(norm: Mapping) -> list:
    """Whole-number matrices whose multiples are supercell candidates: the conventional cell (conventional_matrix),
    and the crystal's conventional cell without the magnetic labels in its smallest whole-number multiple - NiO's AFM
    cell (4 atoms) gives the cubic cell 2 x 2 x 2 (64 atoms, 8.4 Angstrom), which keeps the AFM order."""
    import numpy as np
    out = []
    c = conventional_matrix(norm)
    if c is not None:
        out.append(c)
    m = _conventional(norm, labels=False)
    if m is not None and abs(float(np.linalg.det(m))) > 1 + 1e-6:
        for k in range(1, 5):
            if np.allclose(k * m, np.round(k * m), atol=1e-6):
                b = np.round(k * m).astype(int).tolist()
                if b not in out:
                    out.append(b)
                break
    return out


def supercell_matrix(norm: Mapping) -> Optional[list]:
    """The supercell (supercell_choice's)."""
    c = supercell_choice(norm)
    return c["matrix"] if c else None


def supercell_choice(norm: Mapping) -> Optional[dict]:
    """{"matrix": the supercell as a 3 x 3 matrix (rows: its vectors in the cell's), "smallest", "given"}: the
    recipe's, or - from the cell repeated (each vector to at least supercell_min_length, or n x n x n) and the
    conventional cell repeated n x n x n, those whose atoms are at least supercell_min_length from their periodic
    images - the one within SIMILAR_SIZE of the smallest with the most labelled path points on its q-grid; "smallest"
    the smallest of them (the one to offer when the chosen one does not fit). 1 along vacuum. None without a cell."""
    import numpy as np
    from . import qe as Q
    ph = norm["phonons"]
    if ph.get("supercell"):
        m = [list(r) for r in ph["supercell"]]
        return {"matrix": m, "smallest": m, "given": True}
    cell, cart = _cell_cart(norm)
    if cell is None or cart is None:
        return None
    cell = np.asarray(cell, float)
    vac = set(Q.vacuum_axes(cell, cart))
    L = ph.get("supercell_min_length") or SUPERCELL_MIN_LENGTH
    n = [1 if i in vac else max(1, int(math.ceil(L / float(np.linalg.norm(cell[i])) - 1e-9))) for i in range(3)]
    cands = [np.diag(n).astype(int)]
    if not vac:
        bases = conventional_bases(norm)
        for k in range(1, 11):
            cands.append(k * np.eye(3, dtype=int))
            for conv in bases:
                cands.append(k * np.asarray(conv, int))
    else:                                           # periodic axes only
        for k in range(1, 11):
            cands.append(np.diag([1 if i in vac else k for i in range(3)]).astype(int))

    def periodic_shortest(m):
        lat = np.asarray(m) @ cell
        if not vac:
            return shortest_image(lat)
        keep = [i for i in range(3) if i not in vac]
        return shortest_image(np.array([lat[i] if i in keep else lat[i] * 1e3 for i in range(3)]))
    ok = [(round(abs(float(np.linalg.det(m)))), -periodic_shortest(m), i) for i, m in enumerate(cands)
          if periodic_shortest(m) >= L - 1e-6]
    def as_list(m):
        return [[int(x) for x in r] for r in m]
    if not ok:
        return {"matrix": as_list(cands[0]), "smallest": as_list(cands[0]), "given": False}
    small = min(ok)[0]                                # among the near-smallest: the most labelled points exact
    labels = labelled_points(norm)
    near = [(-len(exact_points(cands[i], labels)), d, s_, i) for d, s_, i in ok if d <= SIMILAR_SIZE * small]
    return {"matrix": as_list(cands[min(near)[3]]), "smallest": as_list(cands[min(ok)[2]]), "given": False}


def largest_supercell(norm: Mapping, max_atoms: int) -> Optional[dict]:
    """The supercell with the longest distance to the nearest image among those of at most ``max_atoms`` atoms (the
    cell n1 x n2 x n3, n x n x n and the conventional cells' multiples, as supercell_choice tries; fewer atoms first
    on a tie): {"matrix", "atoms", "reach"}, or None when not even the cell fits."""
    import itertools
    import numpy as np
    from . import qe as Q
    cell, cart = _cell_cart(norm)
    nat = len(norm["structure"]["atoms"])
    if cell is None or cart is None or nat > max_atoms:
        return None
    cell = np.asarray(cell, float)
    vac = set(Q.vacuum_axes(cell, cart))
    most = max_atoms // nat
    rng = [range(1, 2) if i in vac else range(1, most + 1) for i in range(3)]
    cands = [np.diag(n).astype(int) for n in itertools.product(*rng) if n[0] * n[1] * n[2] <= most]
    if not vac:
        for conv in conventional_bases(norm):
            for k in range(1, 11):
                c = k * np.asarray(conv, int)
                if round(abs(float(np.linalg.det(c)))) <= most:
                    cands.append(c)
    best = None
    for c in cands:
        lat = c @ cell
        reach = shortest_image(np.array([v * 1e3 if i in vac else v for i, v in enumerate(lat)]))
        size = int(round(abs(float(np.linalg.det(c))))) * nat
        key = (round(reach, 6), -size)
        if best is None or key > best[0]:
            best = (key, c, size, reach)
    return {"matrix": [[int(x) for x in r] for r in best[1]], "atoms": best[2], "reach": float(best[3])}


def labelled_points(norm: Mapping) -> list:
    """[(label, q in the cell's reciprocal coordinates)] of the band path's labelled nodes, each label once ("K|U"
    gives both)."""
    try:
        from .qe_phonopy_run import path_nodes
        nodes = path_nodes(norm)
    except Exception:  # noqa: BLE001  (no path: no labels)
        return []
    out, seen = [], set()
    for lab, q in nodes:
        for part in str(lab or "").split("|"):
            if part and part not in seen:
                seen.add(part)
                out.append((part, list(q)))
    return out


def exact_points(matrix, labels: list) -> list:
    """The labels whose q is on the supercell's q-grid (M q whole numbers: computed, not interpolated)."""
    import numpy as np
    m = np.asarray(matrix, float)
    return [lab for lab, q in labels if np.allclose(m @ np.asarray(q, float), np.round(m @ np.asarray(q, float)),
                                                    atol=1e-6)]


def magnetic_moments(norm: Mapping) -> Optional[list]:
    """Each atom's starting moment for phonopy's symmetry: a number (collinear) or a vector (non-collinear: pw.x's
    angle1 from z, angle2 about z), None without spin."""
    spin = norm.get("spin") or "none"
    if spin == "none":
        return None
    sp = {s["label"]: s for s in norm.get("species") or []}
    out = []
    for a in norm["structure"]["atoms"]:
        s = sp.get(a["species"]) or {}
        m = float(s.get("starting_magnetization") or 0.0)
        if spin == "collinear":
            out.append(m)
        else:
            t, p = math.radians(float(s.get("angle1") or 0.0)), math.radians(float(s.get("angle2") or 0.0))
            out.append([m * math.sin(t) * math.cos(p), m * math.sin(t) * math.sin(p), m * math.cos(t)])
    if all((x == 0 if not isinstance(x, list) else not any(x)) for x in out):
        return None
    return out


def phonopy_unitcell(norm: Mapping):
    """The cell as phonopy's PhonopyAtoms (Angstrom), with the species' elements and the magnetic moments."""
    import numpy as np
    from phonopy.structure.atoms import PhonopyAtoms
    cell, cart = _cell_cart(norm)
    el = {s["label"]: s.get("element") or s["label"] for s in norm.get("species") or []}
    frac = np.asarray(cart) @ np.linalg.inv(np.asarray(cell))
    kw = {}
    mag = magnetic_moments(norm)
    if mag is not None:
        kw["magnetic_moments"] = mag
    return PhonopyAtoms(symbols=[el.get(a["species"], a["species"]) for a in norm["structure"]["atoms"]],
                        cell=np.asarray(cell), scaled_positions=frac, **kw)


def phonopy_object(norm: Mapping, matrix: Optional[list] = None):
    """phonopy's Phonopy for the recipe with its displacements generated (the recipe's displacement, +/- only where
    symmetry needs it)."""
    from phonopy import Phonopy
    import numpy as np
    m = np.asarray(matrix or supercell_matrix(norm), int)
    # phonopy's supercell_matrix acts on the cell's vectors as columns ((a_s b_s c_s) = (a b c) M); ours has the
    # supercell's vectors as rows: its transpose (the same for the diagonal and the symmetric cubic-cell matrices)
    ph = Phonopy(phonopy_unitcell(norm), supercell_matrix=m.T, primitive_matrix="P")
    ph.generate_displacements(distance=norm["phonons"]["displacement"], is_plusminus="auto")
    return ph


def displacements(norm: Mapping, matrix: Optional[list] = None) -> dict:
    """{"matrix", "cells" (unit cells in the supercell), "atoms" (in the supercell), "displacements": [{"atom" (in the
    supercell, from 0), "of" (its atom in the cell, from 0), "vector" (Angstrom)}]}."""
    ph = phonopy_object(norm, matrix)
    sc = ph.supercell
    u2u = sc.u2u_map
    s2u = sc.s2u_map
    rows = [{"atom": int(d["number"]), "of": int(u2u[s2u[int(d["number"])]]),
             "vector": [round(float(x), 10) for x in d["displacement"]]} for d in ph.dataset["first_atoms"]]
    m = matrix or supercell_matrix(norm)
    return {"matrix": m, "cells": int(round(abs(_det(m)))), "atoms": len(sc), "displacements": rows}


def supercell_recipes(recipe, norm: Optional[Mapping] = None, matrix: Optional[list] = None) -> list:
    """The recipes of the displaced supercells, in phonopy's order: [{"index" (from 1), "atom", "of", "vector",
    "recipe"}]. Each is the recipe's own (files, cutoffs, spin, U, occupations, extra) on the supercell with one atom
    moved: an SCF with forces (tprnfor), the k-mesh reduced to the same k-points per reciprocal length, conv_thr x
    (atoms in the supercell / atoms in the cell), a two-point band path (no bands are run: P4 part 2)."""
    from . import qe as Q
    raw = Q.load_recipe(recipe)
    if norm is None:
        norm, _ = Q.normalize(raw)
    ph = phonopy_object(norm, matrix)
    sc = ph.supercell
    u2u, s2u = sc.u2u_map, sc.s2u_map
    labels = [a["species"] for a in norm["structure"]["atoms"]]
    nat, nsc = len(labels), len(sc)
    kmesh = supercell_kmesh(norm, sc.cell)
    conv = (norm["scf"].get("conv_thr") or norm["electrons"]["conv_thr"]) * nsc / nat
    base = {k: copy.deepcopy(v) for k, v in raw.items()
            if k in ("format", "version", "description", "protocol", "species", "spin", "hubbard", "cutoffs",
                     "occupations", "electrons", "extra")}
    base.setdefault("electrons", {})
    base["electrons"]["conv_thr"] = float(f"{conv:.3g}")
    extra = base.setdefault("extra", {})
    extra.setdefault("control", {})["tprnfor"] = True
    scf = {k: v for k, v in (raw.get("scf") or {}).items() if k in ("kshift", "nbnd", "diago_full_acc")}
    scf["kmesh"] = kmesh
    if scf.get("nbnd"):
        scf["nbnd"] = int(math.ceil(scf["nbnd"] * nsc / nat))
    out = []
    for i, (d, s) in enumerate(zip(ph.dataset["first_atoms"], ph.supercells_with_displacements), 1):
        rec = copy.deepcopy(base)
        rec["name"] = f"{norm['name']} - supercell {i} of {len(ph.dataset['first_atoms'])}"
        rec["structure"] = {"lattice": {"ibrav": 0, "vectors": [[round(float(x), 10) for x in v] for v in s.cell]},
                            "positions": "angstrom",
                            "atoms": [[labels[int(u2u[s2u[j]])]] + [round(float(x), 10) for x in s.positions[j]]
                                      for j in range(nsc)]}
        rec["scf"] = copy.deepcopy(scf)
        rec["bands"] = {"nbnd": "auto", "path": {"units": "crystal_b", "points": [[0, 0, 0, 1, "G"], [0.5, 0, 0, 1, "X"]]}}
        n = int(d["number"])
        out.append({"index": i, "atom": n, "of": int(u2u[s2u[n]]), "vector": [float(x) for x in d["displacement"]],
                    "recipe": rec})
    return out


def supercell_kmesh(norm: Mapping, sc_cell) -> list:
    """The supercell's SCF k-mesh: the same largest k-point spacing as the cell's mesh (1/Angstrom, 2 pi in), 1 along
    vacuum."""
    import numpy as np
    from . import qe as Q
    cell, cart = _cell_cart(norm)
    km = Q.scf_kmesh(norm)
    b = Q.reciprocal_vectors(cell)
    spacing = max(float(np.linalg.norm(b[i])) / km[i] for i in range(3))
    vac = Q.vacuum_axes(cell, cart)
    return Q.auto_kmesh(np.asarray(sc_cell), spacing, vac)


GAP_MIN_EV = 0.1          # an SCF gap at least this large: an insulator, even when smeared (only to help the SCF)


def nac_plan(norm: Mapping, pseudos=None, gap: Optional[Mapping] = None) -> dict:
    """What the LO-TO term will come from: {"mode": "dfpt" | "given" | "off", "reason"} (and "insulator": true for a
    smeared run whose SCF showed a gap). auto: a DFPT run at Gamma for an insulator (fixed occupations) whose Gamma
    point ph.x can do, else off with the reason. ``gap``: a finished SCF of the same structure, {"gap_eV", "run",
    "name"} (server.products.dft.gap_evidence) - smearing with a gap of GAP_MIN_EV or more is an insulator smeared only
    to help its SCF, not a metal: its LO-TO term is missing because ph.x's electric field needs fixed occupations
    (and, with U+V, because ph.x cannot do the Hubbard V at all), and the reason says so."""
    from . import qe as Q
    from . import qe_phonons as PH
    nac = norm["phonons"]["nac"]
    if nac["mode"] == "given":
        return {"mode": "given", "reason": "epsilon_inf and the Born charges given in the recipe"}
    if nac["mode"] == "off":
        return {"mode": "off", "reason": "nac off"}
    has_v = bool((norm.get("hubbard") or {}).get("v"))
    if norm["occupations"]["kind"] != "fixed":
        g = gap.get("gap_eV") if gap else None
        if g is not None and float(g) >= GAP_MIN_EV:
            who = f"run {gap['name']}" if gap.get("name") else "an earlier run"
            why = ("ph.x cannot do DFT+U+V's Gamma point (no Hubbard V in ph.x), and its electric field needs fixed "
                   "occupations" if has_v else "ph.x's electric field (epsilon_inf, the Born charges) needs fixed "
                   "occupations")
            return {"mode": "off", "insulator": True,
                    "reason": f"missing because of the method: an insulator ({who}'s SCF: a gap of {float(g):.2f} eV; the "
                              f"smearing only helps the SCF), but {why} - give nac (epsilon_inf and the Born charges) "
                              "for the LO-TO splitting"}
        return {"mode": "off", "reason": "smearing and no SCF of this structure showing a gap: a metal has no LO-TO "
                "splitting (an insulator smeared only for its SCF: run that SCF first, use fixed occupations, or give "
                "nac)"}
    cell, cart = _cell_cart(norm)
    if cell is not None and cart is not None and Q.vacuum_axes(cell, cart):
        return {"mode": "off", "reason": "a layer, wire or molecule: phonopy's LO-TO term is the bulk one (in 2D the "
                "LO and TO modes meet at Gamma); give nac to use it anyway"}
    probe = copy.deepcopy(dict(norm))
    probe["phonons"] = {"method": "dfpt", "qmesh": [1, 1, 1], "qspacing": None, "tr2_ph": PH.TR2_PH, "asr": "crystal",
                        "dielectric": True, "path": "bands", "dos": None, "alpha_mix": None}
    col = Q._Collector()
    PH.check(probe, col, pseudos)
    errs = [i for i in col if i.level == "error" and i.code not in ("phonons.conv_thr",)]
    if errs:
        return {"mode": "off", "reason": "ph.x cannot do this recipe's Gamma point (" + errs[0].message.split(" - ")[0]
                + "): give epsilon_inf and the Born charges (nac given) for the LO-TO splitting"}
    return {"mode": "dfpt", "reason": "epsilon_inf and the Born charges from a DFPT run at Gamma (ph.x)"}


def pseudo_kind(norm: Mapping, pseudos=None) -> Optional[str]:
    """The pseudopotential type that sets the supercell factors: "US", "PAW" or "NC" - of the recipe's species the
    one with the largest memory factor (SUPERCELL_MEMORY_FACTORS); None when a file's type is not known."""
    from . import qe as Q
    kinds = set()
    for sp in norm.get("species") or []:
        t = str((Q._pseudo_lookup(pseudos, sp.get("pseudo")) or {}).get("pseudo_type") or "").upper() \
            if pseudos is not None and sp.get("pseudo") else ""
        if t not in SUPERCELL_MEMORY_FACTORS:
            return None
        kinds.add(t)
    return max(kinds, key=SUPERCELL_MEMORY_FACTORS.get) if kinds else None


def supercell_factors(kind: Optional[str]) -> dict:
    """{"memory", "scf", "kind"}: the supercell factors for a pseudopotential type (pseudo_kind); unknown: the
    largest of each."""
    if kind in SUPERCELL_MEMORY_FACTORS:
        return {"memory": SUPERCELL_MEMORY_FACTORS[kind], "scf": SUPERCELL_SCF_FACTORS[kind], "kind": kind}
    return {"memory": max(SUPERCELL_MEMORY_FACTORS.values()), "scf": max(SUPERCELL_SCF_FACTORS.values()), "kind": None}


def supercell_memory(size: Mapping, nprocs: int, kind: Optional[str] = "US", pools: int = 1) -> Optional[dict]:
    """A displaced supercell's SCF memory on ``nprocs`` processes in ``pools`` k-point pools (MB): memory_need's arrays
    - with pools, everything but the kept wavefunctions of all k-points once per pool - x the factor of the
    pseudopotential type (SUPERCELL_MEMORY_FACTORS; None: the largest), and the processes' own memory. {total_mb,
    arrays_mb, processes_mb, nprocs, pools, factor} or None."""
    from . import qe as Q
    need = Q.memory_need(size, nprocs)
    if not need:
        return None
    f = supercell_factors(kind)["memory"]
    every_k = float((need.get("parts") or {}).get("all_kpoints") or 0.0)
    k = max(1, int(pools))
    arrays = (k * (need["arrays_mb"] - every_k) + every_k) * f
    return {"total_mb": round(arrays + need["processes_mb"], 1), "arrays_mb": round(arrays, 1),
            "processes_mb": need["processes_mb"], "nprocs": need["nprocs"], "pools": k, "factor": f}


def supercell_pools(size: Mapping, nprocs: int, kind: Optional[str] = "US", cap_mb: Optional[float] = None) -> int:
    """pw.x's k-point pools (-nk) for a displaced supercell's SCF (POOL_MIN_PROCS; the memory within ``cap_mb`` /
    1.2 when it is known); 1 without the k-points."""
    nk = (size or {}).get("kpoints_scf_irr") or (size or {}).get("kpoints_scf")
    n = max(1, int(nprocs))
    if not nk or n < 2 * POOL_MIN_PROCS:
        return 1
    best = 1
    for d in range(2, n + 1):
        if n % d or d > nk or n // d < POOL_MIN_PROCS:
            continue
        mem = supercell_memory(size, n, kind, d)
        if cap_mb and mem and mem["total_mb"] * 1.2 > cap_mb:
            continue
        best = d
    return best


def estimate(norm: Mapping, recipe=None, pseudos=None, nprocs: int = 1, matrix: Optional[list] = None,
             memory_cap_mb: Optional[float] = None) -> Optional[dict]:
    """The job's size: the supercell (matrix, atoms), the displacements and the rough seconds - one supercell SCF
    (prayoga_dft.qe's run-time model on the first displaced supercell; x SUPERCELL_HUBBARD_FACTOR with a HUBBARD
    card) times the displacements, the k-point pools (supercell_pools: within ``memory_cap_mb``) and the memory with
    them; None without a cell or phonopy. The time assumes no gain from the pools (until measured)."""
    from . import qe as Q
    try:
        rows = supercell_recipes(recipe if recipe is not None else norm, norm, matrix)
    except ImportError:
        return None
    if not rows:
        return None
    m = matrix or supercell_matrix(norm)
    first = rows[0]["recipe"]
    kind = pseudo_kind(norm, pseudos)
    fac = supercell_factors(kind)
    try:
        size = Q.estimate_size(first, pseudos)
        each = Q.rough_seconds({"work": size["work_scf"]}, nprocs) * fac["scf"]   # the SCF only
        if norm.get("hubbard"):
            each *= SUPERCELL_HUBBARD_FACTOR
    except Exception:  # noqa: BLE001  (no estimate: the counts only)
        size, each = {}, None
    pools = supercell_pools(size, nprocs, kind, memory_cap_mb) if size else 1
    return {"matrix": m, "cells": int(round(abs(_det(m)))), "atoms": len(first["structure"]["atoms"]),
            "displacements": len(rows), "kmesh": first["scf"]["kmesh"], "seconds_each": each,
            "seconds": each * len(rows) if each else None, "memory_mb": size.get("memory_mb"), "size": size,
            "memory": supercell_memory(size, nprocs, kind, pools) if size else None, "pseudo_kind": kind,
            "pools": pools}


def check(norm: Mapping, out, pseudos=None, natx: Optional[int] = None) -> None:
    """Finite displacements: what cannot work (errors), what makes poor force constants (warnings), and the job's
    size (a note). ``natx``: the QE build's most atoms with a HUBBARD card (qe.hubbard_max_atoms): a DFT+U / U+V
    supercell above it is refused with the largest that fits."""
    from . import qe as Q
    from . import qe_phonons as PH
    ph = norm["phonons"]
    cell, cart = _cell_cart(norm)
    if cell is None or cart is None:
        out.err("phonons.cell", "structure.lattice", "finite displacements need the cell (structure.lattice)")
        return
    try:
        import phonopy  # noqa: F401
    except ImportError:
        out.err("phonons.phonopy", "phonons.method", "phonopy is not installed here: finite displacements need phonopy "
                "4.13 (pip install phonopy==4.13.0 symfc==1.9.0)")
        return
    vac = set(Q.vacuum_axes(cell, cart))
    m = supercell_matrix(norm)
    for i in sorted(vac):
        if any(m[i][j] != (1 if i == j else 0) for j in range(3)) or any(m[j][i] != (1 if i == j else 0) for j in range(3)):
            out.err("phonons.supercell_vacuum", "phonons.supercell", f"the supercell repeats the cell along axis {i + 1}, "
                    "which has vacuum: 1 along vacuum")
            return
    natx = natx or Q.hubbard_max_atoms()
    sc_atoms = int(round(abs(_det(m)))) * len(norm["structure"]["atoms"])
    if norm.get("hubbard") and sc_atoms > natx:
        big = largest_supercell(norm, natx)
        offer = (f"the largest that fits: {describe_matrix(norm, big['matrix'])} (phonons.supercell: {big['matrix']}), "
                 f"{big['atoms']} atoms, {big['reach']:.1f} Angstrom to the nearest image" if big else
                 "no supercell of this cell fits")
        out.err("phonons.natx", "phonons.supercell", f"the supercell has {sc_atoms} atoms with a HUBBARD card: this "
                f"server's Quantum ESPRESSO is compiled for at most {natx} (natx in Modules/parameters.f90; pw.x stops "
                f"with 'Too many atoms') - {offer}; or a QE build with a larger natx (QE_NATX, docs/QE_SERVER.md)")
        return
    if norm.get("relax"):
        out.err("phonons.relax_fd", "relax", "finite displacements start from a relaxed structure: run the relaxation, "
                "then the phonons from its relaxed recipe (Continue from the relaxed structure)")
    if norm.get("spin_texture"):
        out.err("phonons.spin_texture_fd", "spin_texture", "a spin texture with finite displacements: run it on its own")
    conv = norm["scf"].get("conv_thr") or norm["electrons"]["conv_thr"]
    nat = len(norm["structure"]["atoms"])
    if conv and conv / nat > PH.CONV_THR_MAX:
        out.warn("phonons.conv_thr", "electrons.conv_thr", f"conv_thr {conv:g} Ry ({conv / nat:.1g} per atom) is loose for "
                 f"the small forces of a displaced atom: {PH.CONV_THR_MAX * nat:g} Ry or tighter (the Relaxation tab's Phonon-grade "
                 "preset); each supercell scales it with its atoms")
    if not norm.get("relax"):
        out.note("phonons.structure", "phonons", "the structure is used as given: relax it first (Phonon-grade) or start "
                 "from a relaxed run, or soft and imaginary modes may appear")
    sc_cell = [[sum(m[i][k] * cell[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    reach = shortest_image([v if i not in vac else [x * 1e3 for x in v] for i, v in enumerate(sc_cell)])
    if reach < SUPERCELL_SHORT:
        out.warn("phonons.supercell_short", "phonons.supercell", f"an atom of this supercell is {reach:.1f} Angstrom from "
                 f"its periodic image, under {SUPERCELL_SHORT:g}: the force constants reach only half of that (a larger "
                 f"supercell, or supercell_min_length {SUPERCELL_MIN_LENGTH:g})")
    if ph["nac"]["mode"] == "given" and ph["nac"]["born"] is not None:
        if len(ph["nac"]["born"]) != nat:
            out.err("phonons.nac.born", "phonons.nac.born", f"born has {len(ph['nac']['born'])} matrices: one per atom "
                    f"({nat})")
        else:
            total = [[sum(z[i][j] for z in ph["nac"]["born"]) for j in range(3)] for i in range(3)]
            worst = max(abs(x) for r in total for x in r)
            if worst > 0.1:
                out.warn("phonons.nac.neutrality", "phonons.nac.born", f"the Born charges add up to {worst:.2f}, not 0 "
                         "(charge neutrality): phonopy corrects it, check the values")
    plan = nac_plan(norm, pseudos)
    if ph["nac"]["mode"] == "auto" and plan["mode"] == "off" and norm["occupations"]["kind"] == "fixed":
        out.warn("phonons.nac_missing", "phonons.nac", f"no LO-TO splitting: {plan['reason']}")
    try:
        d = displacements(norm)
    except Exception as exc:  # noqa: BLE001  (phonopy refuses the cell: the reason)
        out.err("phonons.phonopy", "phonons", f"phonopy cannot set up the displacements: {exc}")
        return
    labels = labelled_points(norm)
    exact = exact_points(m, labels)
    inter = [lab for lab, _ in labels if lab not in exact]
    on_grid = (f"; on its q-grid: {', '.join(exact) or 'none'}" + (f", interpolated: {', '.join(inter)}" if inter else "")
               if labels else "")
    out.note("phonons.supercell", "phonons", f"supercell {describe_matrix(norm, m)}: {d['atoms']} atoms, {reach:.1f} "
             f"Angstrom to the nearest image{on_grid}; {len(d['displacements'])} displaced supercell(s) (phonopy, "
             f"{ph['displacement']:g} Angstrom); LO-TO: {plan['reason']}")
    if not RUNS:
        out.err("phonons.fd_runs", "phonons.method", "finite displacements check here, but runs come with the next "
                "version (P4 part 2): method dfpt to run now")


def describe_matrix(norm: Mapping, m) -> str:
    """'3 x 3 x 3', '2 x 2 x 2 of the conventional cell' or the matrix itself."""
    import numpy as np
    if _diag(m):
        return " x ".join(str(m[i][i]) for i in range(3))
    for raw in (_conventional(norm), _conventional(norm, labels=False)):
        if raw is None:
            continue
        for k in range(1, 21):
            if np.allclose(k * raw, np.asarray(m, float), atol=1e-6):
                return f"{k} x {k} x {k} of the conventional cell"
    return str([list(r) for r in m])


def _diag(m) -> bool:
    return all(m[i][j] == 0 for i in range(3) for j in range(3) if i != j)
