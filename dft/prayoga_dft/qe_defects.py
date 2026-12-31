# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Point defects in a Quantum ESPRESSO recipe (the DFT module's Defects tab, D-1; docs/QE_RECIPES.md, "Defects"):

- ``host_sites``: the host's atoms by symmetry class (Wyckoff letter, how many in the cell): one atom of a class
  stands for all of them, so a vacancy or substitution is chosen once per class.
- ``interstitial_sites``: the empty places of the host (the largest spheres between the atoms, by symmetry class),
  with their size and neighbours (tetrahedral, octahedral, ...).
- ``supercell_options``: the smallest supercells whose periodic images of a defect are at least a given distance
  apart (10 Angstrom by default), by a search over all supercells of each size (Hermite normal forms, reduced); for a
  2D layer only in the plane.
- ``make_defect``: the defect supercell recipe: the host repeated, then vacancies, substitutions, antisites and
  interstitials - one, or several for a complex (each next one next to the first) -, the defect put in the middle of
  the cell, new elements with the library's pseudopotentials and cutoffs, smearing, the number of bands left to the
  server, a shorter band path, optionally the relaxation of the atoms (recipe field relax), and a ``defect`` field
  that says what was made (the host, the supercell, the operations, the centre).

Only numpy, spglib and scipy (the last two imported inside the functions); the recipe helpers of prayoga_dft.qe and prayoga_dft.qe_edit.
"""
from __future__ import annotations

import copy
import itertools
import json
import math
from typing import Optional

import numpy as np

import prayoga_dft.qe as Q
import prayoga_dft.qe_edit as E

DEFAULT_DISTANCE = 10.0            # Angstrom: periodic images of a defect at least this far apart
MAX_DEFECT_ATOMS = 400             # the builder's own ceiling (the plan's dft.max_atoms is checked as for any recipe)
MAX_SEARCH_FACTOR = 200            # supercells searched up to this many host cells
DEFECT_PATH_POINTS = 40            # k-points on the band path of a defect supercell (the bands fold; a short path)
DEFECT_BANDS_CONV = 1e-6           # Ry: the bands run's threshold without a library (the electrons unknown)
DEFECT_BANDS_ETHR = 1e-10          # Ry: the eigenvalue accuracy aimed at; pw.x's bands run uses ethr = 0.1 conv_thr / nelec,
                                   # so conv_thr = 10 ethr nelec (D-1 pilot: MoS2 V_S, 410 electrons, 1e-8 -> ethr 2.4e-12:
                                   # 146 bands never converged and every k-point was tried 6 times - 7.3 h of bands)
DEFECT_DEGAUSS = 0.002             # Ry: the smearing of a defect in a semiconductor or insulator (a metal keeps its own)
METALS = set("Li Be Na Mg Al K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Cs Ba La Ce Pr "
             "Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Th U".split())
DEFECT_EMPTY_BANDS = (8, 0.15)     # empty bands above the occupied ones: at least 8, or 15 % of the occupied
KINDS = ("vacancy", "substitution", "antisite", "interstitial")
SYMPREC = 1e-3                     # fractional tolerance of the symmetry search (spglib's symprec is in Angstrom: 0.01)
MIN_VOID_RADIUS = 0.9              # Angstrom: smaller holes are not offered


class DefectError(ValueError):
    """The defect cannot be made (the message says why)."""


# ================================================================================================ helpers
def _host(recipe: dict) -> tuple:
    """(normalised recipe, cell, fractional positions, species labels) of a recipe."""
    try:
        norm = E._norm(recipe)
        cell, frac = E._cell_and_frac(norm)
    except E.EditError as exc:
        raise DefectError(str(exc)) from None
    labels = [a["species"] for a in norm["structure"]["atoms"]]
    return norm, cell, np.mod(frac, 1.0), labels


def _vacuum(cell, frac) -> list:
    return Q.vacuum_axes(np.asarray(cell, float), np.asarray(frac, float) @ cell)


def _symmetry(cell, frac, labels) -> dict:
    """spglib's dataset of the cell (types: the species labels, so Fe1 and Fe2 differ)."""
    import spglib
    kinds = sorted(set(labels))
    types = [kinds.index(x) + 1 for x in labels]
    ds = spglib.get_symmetry_dataset((np.asarray(cell, float), np.asarray(frac, float), types), symprec=0.01)
    if ds is None:
        return {"rotations": np.eye(3, dtype=int)[None], "translations": np.zeros((1, 3)),
                "equivalent_atoms": np.arange(len(labels)), "wyckoffs": ["?"] * len(labels), "international": "P1",
                "number": 1}

    def get(name):
        return getattr(ds, name) if hasattr(ds, name) else ds[name]
    return {"rotations": np.asarray(get("rotations")), "translations": np.asarray(get("translations")),
            "equivalent_atoms": np.asarray(get("equivalent_atoms")), "wyckoffs": list(get("wyckoffs")),
            "international": str(get("international")), "number": int(get("number"))}


def _frac_dist(cell, a, b) -> float:
    d = np.asarray(a, float) - np.asarray(b, float)
    return float(Q.image_distances(cell, d[None, :], [0, 0, 0])[0])


def _wrap(x):
    x = np.mod(np.asarray(x, float), 1.0)
    return np.where(np.abs(x - 1.0) < 1e-9, 0.0, x)


# ================================================================================================ sites
def host_sites(recipe: dict) -> dict:
    """{"spacegroup", "number", "classes": [{id, species, element, wyckoff, count, atoms (1-based), representative,
    frac, neighbours}], "dimensionality"}: the host's atoms by symmetry class."""
    norm, cell, frac, labels = _host(recipe)
    sym = _symmetry(cell, frac, labels)
    eq = sym["equivalent_atoms"]
    cart = frac @ cell
    classes = []
    for rep in sorted(set(int(i) for i in eq)):
        members = [i for i in range(len(labels)) if int(eq[i]) == rep]
        nn = _nearest(cell, frac, frac[rep])
        counts = _neighbours(cell, frac, labels, frac[rep], nn + 0.1) if nn else {}
        classes.append({"id": f"{labels[rep]}-{sym['wyckoffs'][rep]}-{rep + 1}", "species": labels[rep],
                        "element": Q.element_of(labels[rep]), "wyckoff": sym["wyckoffs"][rep], "count": len(members),
                        "atoms": [i + 1 for i in members], "representative": rep + 1,
                        "frac": [round(float(x), 6) for x in frac[rep]],
                        "neighbours": {"distance_A": None if nn is None else round(nn, 4), "species": counts}})
    vac = Q.vacuum_axes(cell, cart)
    return {"spacegroup": sym["international"], "number": sym["number"], "classes": classes,
            "atoms": len(labels), "dimensionality": "3D" if not vac else ("2D" if len(vac) == 1 else "low-dimensional")}


def _images(cell, frac_atoms, reach: int = 1) -> np.ndarray:
    shifts = np.array(list(itertools.product(range(-reach, reach + 1), repeat=3)), float)
    return (frac_atoms[None, :, :] + shifts[:, None, :]).reshape(-1, 3) @ cell


def _min_dist_to_atoms(cell, frac_atoms, pts_frac, images=None) -> np.ndarray:
    """Distance of each point (fractional) to the nearest atom over periodic images, in chunks."""
    images = _images(cell, frac_atoms) if images is None else images
    out = np.empty(len(pts_frac))
    for s in range(0, len(pts_frac), 2048):
        p = pts_frac[s:s + 2048] @ cell
        d2 = ((p[:, None, :] - images[None, :, :]) ** 2).sum(axis=2)
        out[s:s + 2048] = np.sqrt(d2.min(axis=1))
    return out


def _neighbours(cell, frac_atoms, labels, x, cutoff) -> dict:
    """{species: number of atoms (all periodic images) within cutoff (Angstrom) of x (fractional)}."""
    reach = max(1, int(math.ceil(cutoff / min(np.linalg.norm(cell, axis=1)))))
    imgs = _images(cell, frac_atoms, reach)
    lab = labels * ((2 * reach + 1) ** 3)
    d = np.linalg.norm(imgs - np.asarray(x, float) @ cell, axis=1)
    near = [lab[i] for i in np.nonzero((d < cutoff) & (d > 1e-6))[0]]
    return {k: near.count(k) for k in sorted(set(near))}


def _nearest(cell, frac_atoms, x) -> Optional[float]:
    """The distance from x (fractional) to the nearest other atom (periodic images included; 0 apart is x itself)."""
    reach = 2
    d = np.linalg.norm(_images(cell, frac_atoms, reach) - np.asarray(x, float) @ cell, axis=1)
    d = d[d > 1e-6]
    return float(d.min()) if len(d) else None


def _orbit(sym, x) -> np.ndarray:
    pts = np.einsum("nij,j->ni", sym["rotations"], np.asarray(x, float)) + sym["translations"]
    return _wrap(pts)


def _symmetrize_point(sym, cell, x, tol=0.35) -> np.ndarray:
    """The point averaged over the symmetry operations that leave it (nearly) in place: a hole found on the grid
    moves onto its exact Wyckoff position."""
    x = np.asarray(x, float)
    acc, n = np.zeros(3), 0
    for R, t in zip(sym["rotations"], sym["translations"]):
        y = R @ x + t
        dy = y - x
        dy -= np.round(dy)
        if np.linalg.norm(dy @ cell) < tol:
            acc += x + dy
            n += 1
    return _wrap(acc / max(n, 1))


def _layer(frac, ax) -> tuple:
    """(the middle of a layer along axis ax, its lowest and highest atom relative to the middle), fractional."""
    z = frac[:, ax]
    mid = (np.angle(np.exp(2j * np.pi * z).mean()) / (2 * np.pi)) % 1.0
    dz = (z - mid + 0.5) % 1.0 - 0.5
    return mid, float(dz.min()), float(dz.max())


def _hole_centres(cell, frac, vac) -> np.ndarray:
    """The local maxima of the distance to the nearest atom (fractional, in the cell): the centres of the empty
    spheres of the Delaunay tetrahedra of the atoms (and their periodic images) that lie inside their own tetrahedron
    (or on its boundary); for a flat layer the circles of its Delaunay triangles in the plane."""
    from scipy.spatial import Delaunay
    rng = [(-1, 0, 1)] * 3
    if vac:
        rng[vac[0]] = (0,)
    shifts = np.array(list(itertools.product(*rng)), float)
    pts = ((frac[None, :, :] + shifts[:, None, :]).reshape(-1, 3)) @ cell
    flat = False
    if vac:
        n_hat = np.cross(*[cell[i] for i in range(3) if i != vac[0]])
        n_hat /= np.linalg.norm(n_hat)
        h = pts @ n_hat
        flat = float(h.max() - h.min()) < 0.2
    if flat:
        e1 = cell[[i for i in range(3) if i != vac[0]][0]]
        e1 = e1 / np.linalg.norm(e1)
        e2 = np.cross(n_hat, e1)
        P = np.stack([pts @ e1, pts @ e2], axis=1)
        height = float(h.mean())
    else:
        P = pts
    try:
        tri = Delaunay(P)
    except Exception:                                      # noqa: BLE001 - degenerate (one atom, a line): none
        return np.zeros((0, 3))
    dim = P.shape[1]
    S = P[tri.simplices]                                   # (m, dim+1, dim)
    A = 2 * (S[:, 1:, :] - S[:, :1, :])
    b = (S[:, 1:, :] ** 2).sum(axis=2) - (S[:, :1, :] ** 2).sum(axis=2)
    ok = np.abs(np.linalg.det(A)) > 1e-8
    centres = np.full((len(S), dim), np.nan)
    centres[ok] = np.linalg.solve(A[ok], b[ok][..., None])[..., 0]
    T = tri.transform
    bary = np.einsum("mij,mj->mi", T[:, :dim, :], centres - T[:, dim, :])
    bary = np.concatenate([bary, 1 - bary.sum(axis=1, keepdims=True)], axis=1)
    inside = ok & np.all(bary >= -1e-6, axis=1)
    c = centres[inside]
    if flat:
        c = c[:, :1] * e1 + c[:, 1:2] * e2 + height * n_hat
    if not len(c):
        return np.zeros((0, 3))
    f = c @ np.linalg.inv(cell)
    lo = -1e-6
    keep = np.all((f >= lo) & (f < 1 + lo), axis=1) if not vac else \
        np.all((np.delete(f, vac[0], axis=1) >= lo) & (np.delete(f, vac[0], axis=1) < 1 + lo), axis=1)
    return _wrap(f[keep])


def interstitial_sites(recipe: dict, max_sites: int = 6) -> list:
    """The empty places of the host, largest first: [{id, frac, radius_A (distance to the nearest atom), count (in
    the cell), neighbours {species: n} (atoms within radius + 0.15 Angstrom), kind (tetrahedral, octahedral,
    hexagonal, bond-centred, ...), saddle (a place between two larger holes, e.g. the hexagonal site of diamond, or a
    bond centre)}]; for a 2D layer only within the layer's thickness (adatoms on a layer come with surfaces). The
    holes (the local maxima of the distance to the nearest atom), the places half way between neighbouring holes,
    and the centres of the bonds, each on its exact symmetric position."""
    norm, cell, frac, labels = _host(recipe)
    sym = _symmetry(cell, frac, labels)
    vac = Q.vacuum_axes(cell, frac @ cell)
    if vac:
        mid, lo, hi = _layer(frac, vac[0])
    inside = (lambda p: np.ones(len(p), bool)) if not vac else \
        (lambda p: np.abs(((p[:, vac[0]] - mid + 0.5) % 1.0 - 0.5) - (lo + hi) / 2) <= (hi - lo) / 2 + 1e-6)
    images = _images(cell, frac)

    def radius(x):
        return float(_min_dist_to_atoms(cell, frac, np.asarray(x, float)[None, :], images)[0])
    found = []

    def keep(x, kind_hint=None, saddle=False):
        x = _symmetrize_point(sym, cell, x, tol=0.05)
        if not inside(x[None, :])[0]:
            return None
        r = radius(x)
        if r < MIN_VOID_RADIUS or any(min(_frac_dist(cell, x, o) for o in f["orbit"]) < 0.2 for f in found):
            return None
        uniq = []
        for o in _orbit(sym, x):
            if all(_frac_dist(cell, o, u) > 0.05 for u in uniq):
                uniq.append(o)
        found.append({"frac": x, "radius": r, "orbit": uniq, "hint": kind_hint, "saddle": saddle})
        return found[-1]

    holes = _hole_centres(cell, frac, vac)
    maxima = []
    for x in holes[np.argsort(-_min_dist_to_atoms(cell, frac, holes, images))] if len(holes) else []:
        f = keep(x)
        if f is not None:
            maxima.append(f)
    # half way between neighbouring holes (saddles: diamond's hexagonal site between two tetrahedral ones)
    for i, f in enumerate(maxima):
        for g in maxima[i:]:
            for o in g["orbit"]:
                dd = np.asarray(o, float) - f["frac"]
                for t in itertools.product((-1, 0, 1), repeat=3):
                    v = dd - np.round(dd) + np.array(t, float)
                    L = float(np.linalg.norm(v @ cell))
                    if 0.5 < L < 3.6:
                        keep(_wrap(f["frac"] + v / 2), saddle=True)
    # bond centres
    for i in range(len(labels)):
        dist = Q.image_distances(cell, frac, frac[i])
        dist[i] = np.inf
        nn = dist.min() if len(labels) > 1 else np.inf
        for t in itertools.product((-1, 0, 1), repeat=3):
            for j in range(len(labels)):
                v = frac[j] + np.array(t, float) - frac[i]
                L = float(np.linalg.norm(v @ cell))
                if 0.5 < L < min(nn + 0.1, 3.2):
                    keep(_wrap(frac[i] + v / 2), "bond-centred", saddle=True)
    for f in found:
        f["nb"] = _neighbours(cell, frac, labels, f["frac"], f["radius"] + 0.15)
    found = [f for f in found if sum(f["nb"].values()) >= 2]       # not beside a single atom
    found.sort(key=lambda f: (f["saddle"], -f["radius"]))
    found = found[:max_sites]
    found.sort(key=lambda f: -f["radius"])
    out = []
    for k, f in enumerate(found, 1):
        nb = f["nb"]
        nn = sum(nb.values())
        kind = f["hint"] or {4: "tetrahedral", 6: "hexagonal" if _is_hexagonal(cell, frac, labels, f) else
                             "octahedral", 8: "cubic", 3: "trigonal", 2: "bond-centred"}.get(nn, f"{nn}-fold")
        out.append({"id": f"i{k}", "frac": [round(float(v), 6) for v in f["frac"]], "radius_A": round(f["radius"], 3),
                    "count": len(f["orbit"]), "neighbours": nb, "kind": kind, "saddle": bool(f["saddle"])})
    return out


def _is_hexagonal(cell, frac, labels, f) -> bool:
    """Six neighbours in a puckered ring (the hexagonal site of diamond), not at the corners of an octahedron: in an
    octahedron opposite neighbours are on a line through the site."""
    reach = 1
    imgs = _images(cell, frac, reach)
    x = np.asarray(f["frac"], float) @ cell
    d = np.linalg.norm(imgs - x, axis=1)
    near = imgs[d < f["radius"] + 0.15] - x
    if len(near) != 6:
        return False
    u = near / np.linalg.norm(near, axis=1)[:, None]
    dots = [float(u[i] @ u[j]) for i in range(6) for j in range(i + 1, 6) if u[i] @ u[j] > -0.95]
    return max(abs(x) for x in dots) > 0.2            # an octahedron's other neighbours are at right angles


# ================================================================================================ supercells
def _lll(basis: np.ndarray, delta: float = 0.75) -> np.ndarray:
    """LLL-reduced rows of `basis` (2 or 3 vectors)."""
    b = [np.array(v, float) for v in basis]
    k, n = 1, len(b)

    def gs(bs):
        out = []
        for v in bs:
            w = v.copy()
            for u in out:
                w -= (v @ u) / (u @ u) * u
            out.append(w)
        return out
    bstar = gs(b)
    guard = 0
    while k < n and guard < 1000:
        guard += 1
        for j in range(k - 1, -1, -1):
            mu = (b[k] @ bstar[j]) / (bstar[j] @ bstar[j])
            if abs(mu) > 0.5:
                b[k] = b[k] - round(mu) * b[j]
                bstar = gs(b)
        mu = (b[k] @ bstar[k - 1]) / (bstar[k - 1] @ bstar[k - 1])
        if bstar[k] @ bstar[k] >= (delta - mu * mu) * (bstar[k - 1] @ bstar[k - 1]):
            k += 1
        else:
            b[k], b[k - 1] = b[k - 1], b[k]
            bstar = gs(b)
            k = max(k - 1, 1)
    return np.array(b)


def _shortest(basis: np.ndarray) -> float:
    """The shortest non-zero vector of the lattice spanned by the rows of an LLL-reduced basis."""
    best = np.inf
    for c in itertools.product(range(-2, 3), repeat=len(basis)):
        if any(c):
            best = min(best, float(np.linalg.norm(np.array(c, float) @ basis)))
    return best


def _hnfs(det: int, dims: int) -> np.ndarray:
    """All lower-triangular Hermite normal forms of determinant `det` (dims x dims), as an array (k, dims, dims)."""
    out = []
    if dims == 2:
        for a in range(1, det + 1):
            if det % a == 0:
                c = det // a
                for b in range(c):
                    out.append([[a, 0], [b, c]])
    else:
        for a in range(1, det + 1):
            if det % a:
                continue
            for c in range(1, det // a + 1):
                if (det // a) % c:
                    continue
                f = det // (a * c)
                for b in range(c):
                    for d in range(f):
                        for e in range(f):
                            out.append([[a, 0, 0], [b, c, 0], [d, e, f]])
    return np.array(out, dtype=float)


def _short_vectors(basis: np.ndarray, radius: float) -> tuple:
    """(integer coordinates, lengths) of the lattice vectors of `basis` (rows) shorter than `radius`, non-zero,
    sorted by length."""
    red = _lll(basis)
    T = np.round(red @ np.linalg.pinv(basis)).astype(int)         # red = T basis
    reach = [int(math.ceil(radius * np.linalg.norm(np.linalg.pinv(red)[:, i]))) for i in range(len(basis))]
    grids = np.stack(np.meshgrid(*[np.arange(-r, r + 1) for r in reach], indexing="ij"), axis=-1).reshape(-1, len(basis))
    v = grids @ red
    L = np.linalg.norm(v, axis=1)
    keep = (L > 1e-6) & (L < radius)
    coords = grids[keep] @ T                                      # in the original basis
    order = np.argsort(L[keep])
    return coords[order].astype(float), L[keep][order]


def _best_of_size(H: np.ndarray, coords: np.ndarray, lengths: np.ndarray, cap: float) -> tuple:
    """(index of the HNF whose sublattice's shortest vector is longest, that length): a host vector n belongs to
    the supercell lattice of H when n H^-1 is whole. The host's vectors are tried from the shortest, in chunks; an HNF
    leaves the search at its first (shortest) member."""
    Hinv = np.linalg.inv(H)                                          # (k, d, d)
    short = np.full(len(H), cap)
    left = np.arange(len(H))
    for s in range(0, len(coords), 48):
        if not len(left):
            break
        X = np.einsum("vd,kde->kve", coords[s:s + 48], Hinv[left])
        member = np.all(np.abs(X - np.round(X)) < 1e-6, axis=2)      # (k, v)
        hit = member.any(axis=1)
        short[left[hit]] = lengths[s + member[hit].argmax(axis=1)]
        left = left[~hit]
    k = int(np.argmax(short))
    return k, float(short[k])


def _option(cell, M, nat, plane):
    sc = M @ cell
    image = _shortest(_lll(sc[plane])) if plane is not None else _shortest(_lll(sc))
    det = int(round(abs(np.linalg.det(M))))
    lengths = [float(np.linalg.norm(v)) for v in sc]
    return {"matrix": M.astype(int).tolist(), "cells": det, "atoms": nat * det, "image_distance_A": round(image, 3),
            "lengths_A": [round(x, 3) for x in lengths],
            "diagonal": bool(np.count_nonzero(M - np.diag(np.diag(M))) == 0)}


def _reduced_matrix(cell, H, vac_axis):
    """The supercell H A with its vectors LLL-reduced (in the plane for a 2D layer), as a matrix of whole numbers in
    the host's lattice vectors, right-handed."""
    sc = H @ cell
    if vac_axis is None:
        red = _lll(sc)
    else:
        plane = [i for i in range(3) if i != vac_axis]
        red2 = _lll(sc[plane])
        red = np.zeros((3, 3))
        red[plane[0]], red[plane[1]] = red2[0], red2[1]
        red[vac_axis] = cell[vac_axis]
    M = np.round(red @ np.linalg.inv(cell)).astype(int)
    if np.linalg.det(M) < 0:
        k = 0 if vac_axis != 0 else 1
        M[k] = -M[k]
    return M


def _conventional(cell, frac, labels):
    """The integer matrix of the conventional cell in the cell's vectors (spglib), or None when it is the cell."""
    import spglib
    kinds = sorted(set(labels))
    types = [kinds.index(x) + 1 for x in labels]
    ds = spglib.get_symmetry_dataset((np.asarray(cell, float), np.asarray(frac, float), types), symprec=0.01)
    if ds is None:
        return None
    P = np.asarray(getattr(ds, "transformation_matrix") if hasattr(ds, "transformation_matrix")
                   else ds["transformation_matrix"], float)
    Mc = np.linalg.inv(P).T
    if not np.allclose(Mc, np.round(Mc), atol=1e-6) or round(abs(np.linalg.det(Mc))) <= 1:
        return None
    Mc = np.round(Mc).astype(int)
    if np.linalg.det(Mc) < 0:
        Mc[0] = -Mc[0]
    return Mc


def supercell_options(recipe: dict, min_distance: float = DEFAULT_DISTANCE, max_atoms: int = 128) -> dict:
    """{"recommended": the smallest supercell whose defect images are at least ``min_distance`` apart (or, if none
    within ``max_atoms``, the one of at most max_atoms with the images farthest apart), "options": a few supercells
    from small to large (the recommended one, n x n x n of the cell and of the conventional cell, the best of a few
    larger sizes), "host_atoms", "dimensionality", "min_distance_A"}. Each option: matrix (rows: the new vectors in
    the host's), cells, atoms, image_distance_A (the shortest periodic repeat of the defect), lengths_A, diagonal,
    label, recommended, over_limit."""
    norm, cell, frac, labels = _host(recipe)
    nat = len(labels)
    vac = _vacuum(cell, frac)
    if len(vac) > 1:
        raise DefectError("defect supercells are made for 3D crystals and 2D layers (this cell has empty gaps along "
                          f"{len(vac)} directions)")
    vac_axis = vac[0] if vac else None
    plane = [i for i in range(3) if i != vac_axis] if vac_axis is not None else None
    basis = cell[plane] if plane is not None else cell
    dims = len(basis)
    max_cells = max(1, min(MAX_SEARCH_FACTOR, int(max_atoms // max(nat, 1))))
    cap = 1.6 * float(min_distance)
    coords, lengths = _short_vectors(basis, cap)
    best_by_det, found, searched = {}, None, 0
    for det in range(1, max_cells + 1):
        H = _hnfs(det, dims)
        k, image = _best_of_size(H, coords, lengths, cap)
        best_by_det[det] = (image, H[k].astype(int))
        if found is None and image >= min_distance - 1e-6:
            found = det
        searched += len(H)
        if found is not None and (det >= min(max_cells, int(found * 1.6) + 1) or searched > 400_000):
            break

    def full(Hd):
        if plane is None:
            return np.asarray(Hd, int)
        M = np.eye(3, dtype=int)
        M[np.ix_(plane, plane)] = Hd
        return M
    opts = {}

    def add(M, label):
        o = _option(cell, M, nat, plane)
        key = (o["atoms"], o["image_distance_A"])
        if key not in opts:
            o["label"] = label
            opts[key] = o
        elif opts[key]["label"] in ("smallest", "larger", "largest within the limit"):
            old = opts[key]          # the same size and spacing as a usual cell: shown as that one
            old.update(matrix=o["matrix"], diagonal=o["diagonal"], lengths_A=o["lengths_A"],
                       label=label if old["label"] == "larger" else f"{label} ({old['label']})")
        return opts[key]
    if found is not None:
        rec = add(_reduced_matrix(cell, full(best_by_det[found][1]), vac_axis), "smallest")
    else:
        top = max(best_by_det.items(), key=lambda kv: (kv[1][0], -kv[0]))
        rec = add(_reduced_matrix(cell, full(top[1][1]), vac_axis), "largest within the limit")
    last = rec["image_distance_A"]
    for det in sorted(best_by_det):             # larger sizes that bring the images notably farther apart
        if det > rec["cells"] and best_by_det[det][0] > last * 1.12:
            last = best_by_det[det][0]
            add(_reduced_matrix(cell, full(best_by_det[det][1]), vac_axis), "larger")
    for k in range(2, 7):                        # n x n x n of the cell (n x n x 1 for a layer), the usual choice
        M = np.diag([1 if i == vac_axis else k for i in range(3)])
        if nat * int(round(np.linalg.det(M))) > 4 * max_atoms:
            break
        add(M, f"{k} x {k} x {'1' if vac_axis is not None else k}")
    Mc = _conventional(cell, frac, labels) if vac_axis is None else None
    if Mc is not None:                           # n x n x n of the conventional cell (Si: 8, 64, 216 atoms)
        for k in range(1, 5):
            M = k * Mc
            if nat * int(round(abs(np.linalg.det(M)))) > 4 * max_atoms:
                break
            add(M, f"conventional {k} x {k} x {k}")
    options = sorted(opts.values(), key=lambda o: (o["atoms"], -o["image_distance_A"]))
    for o in options:
        o["recommended"] = o is rec
        o["over_limit"] = o["atoms"] > max_atoms
    host_image = _shortest(_lll(basis))
    return {"recommended": rec, "options": options, "host_atoms": nat, "host_image_distance_A": round(host_image, 3),
            "dimensionality": "3D" if vac_axis is None else "2D", "min_distance_A": float(min_distance),
            "max_atoms": int(max_atoms)}


# ================================================================================================ the defect
def _label(op) -> str:
    k = op["kind"]
    if k == "vacancy":
        return f"V_{op['host_element']}"
    if k == "interstitial":
        return f"{op['element']}_i"
    return f"{op['element']}_{op['host_element']}"


def _species_for(recipe: dict, element: str, library) -> tuple:
    """(species entry, pseudopotential file or None, note) for an element new to the recipe: the library's file, of
    the recipe's protocol library when it has one."""
    spin = str(recipe.get("spin") or "none")
    prot = recipe.get("protocol") or {}
    if library is None:
        return {"pseudo": None}, None, f"{element}: choose its pseudopotential (no library here)"
    opts = []
    try:
        opts = library.options(element, spin, prot.get("library")) if prot.get("library") else []
    except (KeyError, ValueError):
        opts = []
    if not opts:
        sug = library.suggest([element], spin).get(element)
        opts = [sug] if sug is not None else []
    if not opts:
        return {"pseudo": None}, None, f"{element}: no pseudopotential on this server - add one (Pseudopotentials)"
    o = opts[0]
    return {"pseudo": o.file}, o.file, f"{element}: {o.file}"


HOST_RECIPE_MAX_BYTES = 12_000     # the host's recipe kept in the defect field (under the field's 20 kB)
SHELL_TOLERANCE = 0.15            # Angstrom: atoms this much farther than a shell's first are still in it
SPIN_START = 0.5                   # starting_magnetization of the defect's own species (a fraction of the valence charge)
DISTORT_AMPLITUDE = 0.1            # Angstrom: the random displacements that break the symmetry
DISTORT_MAX = 0.5


def neighbour_shells(cell, frac, sites, exclude=(), shells: int = 2, tol: float = SHELL_TOLERANCE) -> list:
    """The atoms (0-based) around a defect by distance from the nearest of its ``sites`` (fractional coordinates;
    the periodic images counted), in ``shells`` groups: the nearest neighbours, the next ones. ``exclude``: the
    defect's own atoms."""
    frac = np.asarray(frac, float)
    if not len(sites) or not len(frac):
        return []
    d = np.min([Q.image_distances(cell, frac, np.asarray(x, float)) for x in sites], axis=0)
    skip = set(int(i) for i in exclude)
    out, cur, ref = [], [], None
    for i in np.argsort(d, kind="stable"):
        i = int(i)
        if i in skip or d[i] < 0.3:
            continue
        if ref is None or d[i] - ref <= tol:
            ref = d[i] if ref is None else ref
            cur.append(i)
            continue
        out.append(sorted(cur))
        if len(out) == shells:
            return out
        cur, ref = [i], d[i]
    if cur:
        out.append(sorted(cur))
    return out[:shells]


def _free_label(element: str, taken) -> str:
    for d in "123456789":
        lab = f"{element}{d}"
        if lab not in taken:
            return lab
    raise DefectError(f"no free species name for {element} (all of {element}1 ... {element}9 are used)")


def _apply_spin(out: dict, final: list, species: dict, defect_atoms: list, first: list, vacancies: list, spin,
                notes: list) -> dict:
    """Collinear spins with a starting moment on the defect (its own atoms and / or its first shell, their own
    species), in place; the description of what was set."""
    opts = {} if spin is True else dict(spin) if isinstance(spin, dict) else None
    if opts is None:
        raise DefectError("spin: true or {on: shell | defect, start, moment}")
    unknown = set(opts) - {"on", "start", "moment"}
    if unknown:
        raise DefectError(f"spin: unknown field {sorted(unknown)[0]!r} (on, start, moment)")
    host_spin = str(out.get("spin") or "none").lower()
    if host_spin in ("noncollinear", "soc"):
        raise DefectError("the spin options are for collinear spins: this recipe has non-collinear spins")
    on = str(opts.get("on") or "shell").lower()
    if on not in ("shell", "defect"):
        raise DefectError("spin.on: shell (the defect and its nearest neighbours) or defect (its own atoms)")
    try:
        start = float(opts.get("start", SPIN_START))
    except (TypeError, ValueError):
        raise DefectError("spin.start: a number between -1 and 1") from None
    if not 0 < abs(start) <= 1:
        raise DefectError("spin.start: a number between -1 and 1 (not 0)")
    moment = opts.get("moment")
    if moment is not None:
        try:
            moment = float(moment)
        except (TypeError, ValueError):
            raise DefectError("spin.moment: the total moment in Bohr magnetons (a number)") from None
        if not 0 <= moment <= 20:
            raise DefectError("spin.moment: 0 ... 20 Bohr magnetons")
    own = [a - 1 for a in defect_atoms]
    targets = own + (list(first) if on == "shell" else [])
    if not targets:
        raise DefectError("a vacancy has no atom of its own: put the moment on its neighbours (spin.on: shell)")
    renamed = {}
    hub = out.get("hubbard")
    for i in sorted(set(targets)):
        old = final[i][0]
        if old not in renamed:
            new = _free_label(Q.element_of(old), set(species) | set(renamed.values()))
            entry = dict(species[old])
            entry.pop("label", None)
            entry["starting_magnetization"] = start
            species[new] = entry
            renamed[old] = new
            if hub and isinstance(hub.get("u"), dict):
                for k, v in list(hub["u"].items()):
                    lab, _, orb = k.rpartition("-")
                    if lab == old:
                        hub["u"][f"{new}-{orb}"] = v
            if hub and hub.get("v"):                     # the new label gets the V rules of the one it came from
                from .hubbard_v import relabel_rules
                labs = {lab: lab for lab in species}
                labs[new] = old
                hub["v"] = relabel_rules(hub["v"], labs)
        final[i][0] = renamed[old]
    out["spin"] = "collinear"
    if moment is not None:
        extra = dict(out.get("extra") or {})
        system = dict(extra.get("system") or {})
        system["tot_magnetization"] = moment
        extra["system"] = system
        out["extra"] = extra
    notes.append(f"spin: collinear, starting moment {start:g} on {len(set(targets))} atoms (" +
                 ", ".join(f"{k} -> {v}" for k, v in renamed.items()) + ")" +
                 (f"; total moment fixed at {moment:g} Bohr magnetons" if moment is not None else
                  "; the total moment is free"))
    return {"on": on, "start": start, "moment": moment, "atoms": [i + 1 for i in sorted(set(targets))],
            "species": renamed}


def _distort(cell, final: list, targets: list, distort) -> dict:
    """Random displacements of ``targets`` (0-based atoms), in place; what was done."""
    opts = {} if distort is True else dict(distort) if isinstance(distort, dict) else None
    if opts is None:
        raise DefectError("distort: true or {amplitude, seed}")
    unknown = set(opts) - {"amplitude", "seed"}
    if unknown:
        raise DefectError(f"distort: unknown field {sorted(unknown)[0]!r} (amplitude, seed)")
    try:
        amp = float(opts.get("amplitude", DISTORT_AMPLITUDE))
        seed = int(opts.get("seed", 1))
    except (TypeError, ValueError):
        raise DefectError("distort: amplitude in Angstrom, seed a whole number") from None
    if not 0.005 <= amp <= DISTORT_MAX:
        raise DefectError(f"distort.amplitude: 0.005 ... {DISTORT_MAX:g} Angstrom")
    if not targets:
        raise DefectError("distort: the defect has no atoms or neighbours to move")
    rng = np.random.default_rng(seed)
    inv = np.linalg.inv(np.asarray(cell, float))
    for i in sorted(set(targets)):
        v = rng.normal(size=3)
        v *= amp / np.linalg.norm(v)
        f = np.asarray(final[i][1:], float) + v @ inv
        final[i][1:] = [round(float(x), 10) for x in _wrap(f)]
    return {"amplitude_A": amp, "seed": seed, "atoms": [i + 1 for i in sorted(set(targets))]}


def _keep_hubbard(out: dict, species: dict) -> None:
    """Drop the Hubbard U and V rules of species that have no atoms any more (in place)."""
    hub = out.get("hubbard")
    if hub and isinstance(hub.get("u"), dict):
        hub = dict(hub, u={k: v for k, v in hub["u"].items() if k.rsplit("-", 1)[0] in species})
        if hub.get("v"):
            hub["v"] = [r for r in hub["v"] if all(str(m).rsplit("-", 1)[0] in species for m in r.get("pair") or [])]
            if not hub["v"]:
                hub.pop("v")
        if hub["u"] or hub.get("v"):
            out["hubbard"] = hub
        else:
            out.pop("hubbard")


def _settings(out: dict, final: list, species: dict, library, new_files: list, sp_notes: list,
              metal: Optional[bool] = None) -> None:
    """The run settings of a defect supercell (or its host reference), in place: cutoffs (the larger of the host's
    and the new files'), smearing, the number of bands, the bands run's threshold and a shorter band path."""
    # cutoffs: the larger of the host's and the new files'
    if new_files and library is not None:
        files = [v.get("pseudo") for v in species.values() if v.get("pseudo")]
        prot = out.get("protocol") or {}
        try:
            if prot.get("name") in Q.PROTOCOLS:
                p = Q.PROTOCOLS[prot["name"]]
                ew, er = library.cutoffs_level(files, p["cutoffs"], p["cutoff_scale"],
                                               library.preferred_sources(prot.get("library"), str(out.get("spin") or "none")))
            else:
                ew, er = library.cutoffs_for(files)
        except (KeyError, ValueError, TypeError):
            ew, er = 0, 0
        cut = dict(out.get("cutoffs") or {})
        if ew and float(ew) > float(cut.get("ecutwfc") or 0):
            cut["ecutwfc"] = int(math.ceil(float(ew)))
            sp_notes.append(f"ecutwfc raised to {cut['ecutwfc']} Ry for the new element")
        if er and float(er) > float(cut.get("ecutrho") or 0):
            cut["ecutrho"] = int(math.ceil(float(er)))
        if cut.get("ecutrho") and cut.get("ecutwfc") and cut["ecutrho"] < 4 * cut["ecutwfc"]:
            cut["ecutrho"] = 4 * cut["ecutwfc"]
        out["cutoffs"] = cut
    # occupations: smearing (a defect level may be partly filled) - narrow in a semiconductor or insulator, so that
    # a partly filled level can split (spins, Jahn-Teller) and a charge stays on the defect (D-3 pilot: 0.02 Ry
    # left Si V_Si+ without a moment and V_Si without its distortion); a metal keeps its own
    occ = out.get("occupations") or {}
    occ_kind = occ if isinstance(occ, str) else (occ.get("kind") or "smearing")
    if metal is None:
        metal = all(Q.element_of(a[0]) in METALS for a in final)
    if not metal:
        old = occ.get("degauss") if isinstance(occ, dict) else None
        if occ_kind == "fixed" or old is None or float(old) > DEFECT_DEGAUSS:
            out["occupations"] = {"kind": "smearing", "smearing": "mv", "degauss": DEFECT_DEGAUSS}
            sp_notes.append(f"occupations: narrow smearing (mv, {DEFECT_DEGAUSS:g} Ry = "
                            f"{DEFECT_DEGAUSS * 13.6057:.3f} eV) - a defect level in the gap may be partly filled, "
                            "and a narrow smearing lets it split (spins, distortions)")
    elif occ_kind == "fixed":
        out["occupations"] = {"kind": "smearing", "smearing": "mv", "degauss": 0.02}
    scf = dict(out.get("scf") or {})
    scf.pop("nbnd", None)
    out["scf"] = scf
    # bands: the defect levels and the band edges, not every empty band; a threshold for band energies, not a fit's
    # (D-1 pilot: the hBN recipe's 1e-13 with diago_full_acc and 132 bands made the bands two thirds of a 3 h run)
    bands = dict(out.get("bands") or {})
    bands["nbnd"] = "auto"
    bands["conv_thr"] = DEFECT_BANDS_CONV
    bands["diago_full_acc"] = False
    if library is not None:
        try:
            n_tmp, _ = Q.normalize(dict(out, structure={"lattice": out["structure"]["lattice"], "positions": "crystal",
                                                         "atoms": final}, species=species))
            nelec = Q.valence_electrons(n_tmp, library)
            n_occ = Q.occupied_bands(n_tmp, nelec)
        except (KeyError, ValueError, TypeError):
            nelec, n_occ = None, None
        if n_occ:
            lo, frac = DEFECT_EMPTY_BANDS
            bands["nbnd"] = int(n_occ + max(lo, math.ceil(frac * n_occ)))
            bands["conv_thr"] = float(f"{10 * DEFECT_BANDS_ETHR * nelec:.2g}")
            sp_notes.append(f"bands: {bands['nbnd']} ({n_occ} occupied and the lowest empty ones), threshold "
                            f"{bands['conv_thr']:g} Ry (eigenvalues to about {DEFECT_BANDS_ETHR:g} Ry)")
    path = bands.get("path") or {}
    pts_ = [list(p) for p in path.get("points") or []]
    if len(pts_) >= 2:
        counts = [p[3] for p in pts_[:-1]]
        total = sum(c for c in counts if c > 1)
        if total > DEFECT_PATH_POINTS:
            for p in pts_[:-1]:
                if p[3] > 1:
                    p[3] = max(3, int(round(p[3] * DEFECT_PATH_POINTS / total)))
            bands["path"] = dict(path, points=pts_)
            sp_notes.append(f"band path: about {DEFECT_PATH_POINTS} k-points (the supercell's bands are folded)")
    out["bands"] = bands


def make_defect(recipe: dict, matrix, operations: list, *, library=None, relax=None, spin=None, distort=None,
                metal: Optional[bool] = None, center: bool = True, name: Optional[str] = None,
                max_atoms: int = MAX_DEFECT_ATOMS) -> tuple:
    """(the defect supercell recipe, notes, the defect's description). ``matrix``: the supercell ([n1, n2, n3] or
    3 x 3; supercell_options). ``operations``: [{kind: vacancy | substitution | antisite | interstitial, site: host
    atom number (1-based; for vacancy, substitution, antisite), atom: a supercell atom number instead, element (for
    substitution, antisite, interstitial), position: fractional coordinates in the host cell (interstitial; e.g.
    from interstitial_sites)}]. The first operation's site is the one nearest the middle of the supercell, each next
    one's the nearest to the first (a complex); with ``center`` the cell is shifted to put the defect in its middle.
    ``relax``: None (no relaxation), or the recipe's relax field ({forc_conv_thr, nstep, free_radius, ...}; the
    centre is the defect's). ``spin`` (D-2): None (the host's), True or {on: shell | defect, start, moment}: collinear
    spins with a starting moment on the defect's atoms and its first neighbour shell (their own species, e.g. N1) -
    ``moment`` fixes the total (tot_magnetization, Bohr magnetons). ``distort`` (D-2, with ``relax``): True or
    {amplitude (Angstrom), seed}: the defect's atoms and first shell moved at random, so the relaxation can break the
    symmetry (Jahn-Teller)."""
    if not operations:
        raise DefectError("no defect: add a vacancy, substitution, antisite or interstitial")
    if len(operations) > 6:
        raise DefectError("at most 6 operations in one defect")
    host = Q.load_recipe(recipe)
    if host.get("defect"):
        raise DefectError("this recipe is already a defect supercell: start from the host crystal (the perfect cell)")
    hnorm, hcell, hfrac, hlabels = _host(host)
    hnat = len(hlabels)
    host_elements = sorted({Q.element_of(x) for x in hlabels})
    try:
        M = E._matrix(matrix, MAX_SEARCH_FACTOR)
    except E.EditError as exc:
        raise DefectError(str(exc)) from None
    det = int(round(np.linalg.det(M)))
    if hnat * det > max_atoms:
        raise DefectError(f"{hnat * det} atoms: at most {max_atoms} here")
    try:
        sup, notes = E.supercell(host, M.tolist(), max_factor=MAX_SEARCH_FACTOR, max_atoms=max_atoms)
    except E.EditError as exc:
        raise DefectError(str(exc)) from None
    snorm = E._norm(sup)
    scell, sfrac = E._cell_and_frac(snorm)
    sfrac = _wrap(sfrac)
    slabels = [a["species"] for a in snorm["structure"]["atoms"]]
    # each supercell atom's host atom
    hinv = np.linalg.inv(hcell)
    owner = []
    for f in sfrac:
        h = _wrap((f @ scell) @ hinv)
        dist = Q.image_distances(hcell, hfrac, h)
        owner.append(int(np.argmin(dist)))
    vac = _vacuum(scell, sfrac)
    middle = np.full(3, 0.5)
    if vac:                                     # a layer: the middle in the plane, at the layer's height
        ax = vac[0]
        z = sfrac[:, ax]
        middle[ax] = (np.angle(np.exp(2j * np.pi * z).mean()) / (2 * np.pi)) % 1.0

    # resolve every operation to a supercell atom or position (before anything is removed)
    used, resolved, anchor = set(), [], None
    for k, op in enumerate(operations):
        if not isinstance(op, dict):
            raise DefectError(f"operation {k + 1}: {{kind, site | atom | position, element}}")
        kind = str(op.get("kind") or "").lower()
        if kind not in KINDS:
            raise DefectError(f"operation {k + 1}: kind is one of {', '.join(KINDS)}")
        ref = middle if anchor is None else anchor
        el = op.get("element")
        el = str(el).strip().capitalize() if el else None
        if kind in ("substitution", "antisite", "interstitial"):
            if not el or el not in Q.ATOMIC_MASS:
                raise DefectError(f"operation {k + 1} ({kind}): give a chemical element")
        if kind == "interstitial":
            pos = op.get("position")
            if not isinstance(pos, (list, tuple)) or len(pos) != 3:
                raise DefectError(f"operation {k + 1} (interstitial): give its position (fractional, host cell)")
            p_host = np.asarray([float(x) for x in pos])
            # the image of the host position nearest the reference, in supercell coordinates
            best = None
            minv = np.linalg.inv(M.astype(float))
            base = p_host @ minv                       # host fractional -> supercell fractional
            span = int(np.abs(M).max()) + 1
            for t in itertools.product(range(-span, span + 1), repeat=3):
                q = _wrap(base + np.array(t, float) @ minv)
                d = _frac_dist(scell, q, ref)
                if best is None or d < best[0] - 1e-9:
                    best = (d, q)
            q = best[1]
            near = Q.image_distances(scell, sfrac, q)
            if near.min() < 0.7:
                raise DefectError(f"operation {k + 1} (interstitial): {near.min():.2f} Angstrom from atom "
                                  f"{int(np.argmin(near)) + 1}: not an empty place")
            resolved.append({"kind": kind, "element": el, "frac": q, "host_element": None})
            anchor = q if anchor is None else anchor
            continue
        if op.get("atom") is not None:
            i = int(op["atom"]) - 1
            if not 0 <= i < len(slabels):
                raise DefectError(f"operation {k + 1}: atom {i + 1}: the supercell has {len(slabels)} atoms")
        else:
            if op.get("site") is None:
                raise DefectError(f"operation {k + 1} ({kind}): choose the site (a host atom)")
            s = int(op["site"]) - 1
            if not 0 <= s < hnat:
                raise DefectError(f"operation {k + 1}: site {s + 1}: the host has {hnat} atoms")
            sym = _symmetry(hcell, hfrac, hlabels)
            klass = {j for j in range(hnat) if sym["equivalent_atoms"][j] == sym["equivalent_atoms"][s]}
            cands = [j for j in range(len(slabels)) if owner[j] in klass and j not in used]
            if not cands:
                raise DefectError(f"operation {k + 1}: no free atom of site {s + 1} left")
            d = Q.image_distances(scell, sfrac[cands], ref)
            i = cands[int(np.argmin(d))]
        if i in used:
            raise DefectError(f"operation {k + 1}: atom {i + 1} is already changed")
        host_el = Q.element_of(slabels[i])
        if kind == "substitution" and el == host_el:
            raise DefectError(f"operation {k + 1}: atom {i + 1} is {host_el} already")
        if kind == "antisite" and (el not in host_elements or el == host_el):
            raise DefectError(f"operation {k + 1} (antisite): another element of the host ({', '.join(e for e in host_elements if e != host_el) or 'none'}) "
                              f"on a {host_el} site")
        used.add(i)
        resolved.append({"kind": kind, "element": el if kind != "vacancy" else None, "atom": i,
                         "frac": sfrac[i].copy(), "host_element": host_el, "host_site": owner[i] + 1})
        anchor = sfrac[i].copy() if anchor is None else anchor

    # the defect's centre (the mean of its sites over the periodic images), and the shift to the middle
    pts = [r["frac"] for r in resolved]
    c0 = pts[0]
    cen = c0 + np.mean([(p - c0) - np.round(p - c0) for p in pts], axis=0)
    shift = (middle - cen) if center else np.zeros(3)
    if vac and center:
        shift[vac[0]] = 0.0
    centre = _wrap(cen + shift)

    # apply: substitutions, then interstitials appended, vacancies removed
    atoms = [[slabels[j]] + list(_wrap(sfrac[j] + shift)) for j in range(len(slabels))]
    gone = set()
    for r in resolved:
        if r["kind"] == "vacancy":
            gone.add(r["atom"])
        elif r["kind"] in ("substitution", "antisite"):
            atoms[r["atom"]][0] = r["element"]
    new_atoms = []
    for r in resolved:
        if r["kind"] == "interstitial":
            new_atoms.append([r["element"]] + list(_wrap(r["frac"] + shift)))
    kept = [j for j in range(len(atoms)) if j not in gone]
    index_of = {j: n for n, j in enumerate(kept)}
    final = [atoms[j] for j in kept] + new_atoms
    final = [[a[0]] + [round(float(x), 10) for x in a[1:]] for a in final]
    defect_atoms, vacancies = [], []
    n_inter = 0
    ops_out = []
    for r in resolved:
        o = {"kind": r["kind"], "element": r["element"], "host_element": r["host_element"]}
        if r["kind"] == "vacancy":
            o["position"] = [round(float(x), 6) for x in _wrap(r["frac"] + shift)]
            o["host_site"] = r["host_site"]
            vacancies.append(o["position"])
        elif r["kind"] == "interstitial":
            o["atom"] = len(kept) + n_inter + 1
            n_inter += 1
            o["position"] = [round(float(x), 6) for x in _wrap(r["frac"] + shift)]
            defect_atoms.append(o["atom"])
        else:
            o["atom"] = index_of[r["atom"]] + 1
            o["host_site"] = r["host_site"]
            o["position"] = [round(float(x), 6) for x in _wrap(r["frac"] + shift)]
            defect_atoms.append(o["atom"])
        o["label"] = _label(o)
        ops_out.append(o)
    label = "+".join(o["label"] for o in ops_out)

    # species: new elements with the library's files; species without atoms go
    out = copy.deepcopy(sup)
    species = E._species_dict(out)
    present = {a[0] for a in final}
    new_files, sp_notes = [], []
    for el in sorted({a[0] for a in final} - set(species)):
        entry, f, note = _species_for(out, el, library)
        species[el] = entry
        if f:
            new_files.append(f)
        sp_notes.append(note)
    for lab in list(species):
        if lab not in present:
            species.pop(lab)
    out["species"] = species
    _keep_hubbard(out, species)
    # the neighbour shells of the defect (atoms by distance from its sites), for spins, distortions and the analysis
    fcell = np.asarray(scell, float)
    ffrac = np.array([a[1:] for a in final], float)
    sites = [ffrac[a - 1] for a in defect_atoms] + [np.asarray(v, float) for v in vacancies]
    shells = neighbour_shells(fcell, ffrac, sites, exclude=[a - 1 for a in defect_atoms])
    first = shells[0] if shells else []
    spin_info = _apply_spin(out, final, species, defect_atoms, first, vacancies, spin, sp_notes) \
        if spin not in (None, False) else None
    dist_info = None
    if distort not in (None, False):
        if relax is None or relax is False:
            raise DefectError("breaking the symmetry needs the relaxation: switch it on")
        dist_info = _distort(fcell, final, [a - 1 for a in defect_atoms] + first, distort)
        sp_notes.append(f"symmetry broken: {len(dist_info['atoms'])} atoms moved by {dist_info['amplitude_A']:g} "
                        f"Angstrom in random directions (seed {dist_info['seed']}); the relaxation finds the "
                        "lower-symmetry structure if there is one")
    for lab in list(species):
        if lab not in {a[0] for a in final}:
            species.pop(lab)
    _keep_hubbard(out, species)
    out["structure"] = {"lattice": out["structure"]["lattice"], "positions": "crystal", "atoms": final}
    hel = {Q.element_of(x) for x in hlabels}
    _settings(out, final, species, library, new_files, sp_notes,
              metal=metal if metal is not None else hel <= METALS)
    # the host's DOS stays as it was; spin as the host's unless asked
    image = _option(hcell, M, hnat, None if not vac else [i for i in range(3) if i != vac[0]])["image_distance_A"]
    host_name = hnorm["name"]
    out["name"] = name or f"{host_name}: {label} ({len(final)} atoms)"
    out["description"] = (f"Defect {label} in {host_name}: a {det}-fold supercell ({hnat * det} host atoms, periodic "
                          f"images {image:.1f} Angstrom apart), made by the defect builder." +
                          (f" {hnorm['description']}" if hnorm.get("description") else ""))[:2000]
    info = {"label": label, "host": host_name, "host_atoms": hnat, "supercell": M.astype(int).tolist(),
            "cells": det, "image_distance_A": image, "operations": ops_out,
            "center": [round(float(x), 6) for x in centre], "atoms": defect_atoms, "vacancies": vacancies,
            "atoms_total": len(final), "shells": [[i + 1 for i in sh] for sh in shells]}
    hr = {k: v for k, v in host.items() if k not in ("description", "relax", "dos")}
    if len(json.dumps(Q._plain(hr), default=str)) <= HOST_RECIPE_MAX_BYTES:
        info["host_recipe"] = Q._plain(hr)               # for its host reference later (host_reference_for)
    if spin_info:
        info["spin"] = spin_info
    if dist_info:
        info["distortion"] = dist_info
    out["defect"] = info
    if relax is not None and relax is not False:
        rel = {} if relax is True else dict(relax)
        if rel.get("free_radius") and rel.get("center") is None:
            rel["center"] = info["center"]
        out["relax"] = rel or True
    notes = [n for n in notes if not n.startswith(("SCF k-mesh", "the band path"))]
    nk = (out.get("scf") or {}).get("kmesh")
    notes = [f"{label}: {len(final)} atoms in a {det}-fold supercell of {host_name}; periodic images "
             f"{image:.2f} Angstrom apart"] + ([f"SCF k-mesh {' x '.join(map(str, nk))} (the host's spacing)"]
                                               if nk else []) + sp_notes + notes[1:]
    if out.get("relax"):
        notes.append("the atoms are relaxed first (pw.x relax, the cell fixed), then the SCF and bands use the "
                     "relaxed positions")
    return out, notes, info


def make_host_reference(recipe: dict, matrix, *, library=None, like: Optional[dict] = None, name: Optional[str] = None,
                        max_atoms: int = MAX_DEFECT_ATOMS) -> tuple:
    """(the perfect supercell recipe, notes, its description): the host repeated by ``matrix`` with a defect
    supercell's run settings - the reference for its levels (the host's band edges in the same cell, the energies
    aligned) and, later, its formation energy. ``like``: the defect supercell recipe whose cutoffs, k-meshes,
    smearing, band path and thresholds are copied (the two runs must differ only by the defect); its supercell
    must be ``matrix``. Not relaxed (a perfect crystal has no forces); spins as the host's."""
    host = Q.load_recipe(recipe)
    if host.get("defect"):
        raise DefectError("this recipe is a supercell made by the defect builder: start from the host crystal")
    hnorm, hcell, hfrac, hlabels = _host(host)
    hnat = len(hlabels)
    try:
        M = E._matrix(matrix, MAX_SEARCH_FACTOR)
    except E.EditError as exc:
        raise DefectError(str(exc)) from None
    det = int(round(np.linalg.det(M)))
    if hnat * det > max_atoms:
        raise DefectError(f"{hnat * det} atoms: at most {max_atoms} here")
    if like is not None:
        like = Q.load_recipe(like)
        like_info = like.get("defect") if isinstance(like.get("defect"), dict) else None
        if not like_info or like_info.get("reference"):
            raise DefectError("like: a defect supercell made by the defect builder")
        if np.asarray(like_info.get("supercell")).tolist() != M.astype(int).tolist():
            raise DefectError(f"the defect's supercell is {like_info.get('supercell')}, not {M.astype(int).tolist()}")
        if like_info.get("host") and like_info["host"] != hnorm["name"]:
            raise DefectError(f"the defect was made from {like_info['host']!r}, not {hnorm['name']!r}")
    try:
        sup, notes = E.supercell(host, M.tolist(), max_factor=MAX_SEARCH_FACTOR, max_atoms=max_atoms)
    except E.EditError as exc:
        raise DefectError(str(exc)) from None
    snorm = E._norm(sup)
    scell, sfrac = E._cell_and_frac(snorm)
    sfrac = _wrap(sfrac)
    final = [[a["species"]] + [round(float(x), 10) for x in f] for a, f in zip(snorm["structure"]["atoms"], sfrac)]
    out = copy.deepcopy(sup)
    species = E._species_dict(out)
    out["species"] = species
    out["structure"] = {"lattice": out["structure"]["lattice"], "positions": "crystal", "atoms": final}
    sp_notes: list = []
    _settings(out, final, species, library, [], sp_notes, metal={Q.element_of(x) for x in hlabels} <= METALS)
    if like is not None:                       # the defect run's settings: only the defect differs
        for key in ("cutoffs", "occupations", "protocol", "electrons"):
            if like.get(key) is not None:
                out[key] = copy.deepcopy(like[key])
        scf = dict(out.get("scf") or {})
        for key, val in (like.get("scf") or {}).items():
            if key != "nbnd":
                scf[key] = copy.deepcopy(val)
        out["scf"] = scf
        bands = dict(out.get("bands") or {})
        for key, val in (like.get("bands") or {}).items():
            if key not in ("nbnd", "conv_thr"):
                bands[key] = copy.deepcopy(val)
        out["bands"] = bands
        if like.get("dos"):
            out["dos"] = copy.deepcopy(like["dos"])
        sp_notes.append(f"the settings of {like.get('name') or 'the defect run'}: cutoffs, k-meshes, smearing, "
                        "band path")
    vac = _vacuum(scell, sfrac)
    image = _option(hcell, M, hnat, None if not vac else [i for i in range(3) if i != vac[0]])["image_distance_A"]
    host_name = hnorm["name"]
    out.pop("relax", None)
    out["name"] = name or f"{host_name}: host reference ({len(final)} atoms)"
    out["description"] = (f"The perfect {det}-fold supercell of {host_name} ({len(final)} atoms): the reference for "
                          "defects in the same supercell, made by the defect builder.")
    info = {"label": "host", "reference": True, "host": host_name, "host_atoms": hnat,
            "supercell": M.astype(int).tolist(), "cells": det, "image_distance_A": image, "operations": [],
            "center": None, "atoms": [], "vacancies": [], "atoms_total": len(final), "shells": []}
    out["defect"] = info
    nk = (out.get("scf") or {}).get("kmesh")
    notes = [f"host reference: {len(final)} atoms, the {det}-fold supercell of {host_name}"] + \
        ([f"SCF k-mesh {' x '.join(map(str, nk))}"] if nk else []) + sp_notes
    return out, notes, info


def host_reference_for(defect_recipe: dict, *, library=None, max_atoms: int = MAX_DEFECT_ATOMS) -> tuple:
    """The host reference (make_host_reference) of a defect supercell made by the builder: its host recipe and
    supercell come from its defect field, its run settings from the defect recipe itself."""
    d = Q.load_recipe(defect_recipe)
    info = d.get("defect") if isinstance(d.get("defect"), dict) else None
    if not info:
        raise DefectError("not a defect supercell: make one in the Defects tab first")
    if info.get("reference"):
        raise DefectError("this recipe is a host reference already")
    host = info.get("host_recipe")
    if not isinstance(host, dict):
        raise DefectError("this defect supercell does not carry its host's recipe (made before October 2026): make "
                          "the host reference from the host crystal in the Defects tab")
    return make_host_reference(host, info["supercell"], library=library, like=d, max_atoms=max_atoms)
