# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Changing the physics of a Quantum ESPRESSO recipe (the DFT module's Magnetism, DFT+U and Band path tabs;
docs/QE_RECIPES.md, "Magnetism, DFT+U and the band path"):

- ``site_moments`` / ``set_site_moments``: a starting magnetisation per atom (QE's starting_magnetization: a fraction
  of the valence charge, -1 ... 1; for non-collinear spins also the angles theta / phi). QE sets these per species,
  so atoms of one element with different moments become species of their own (Fe1, Fe2, ...); their
  pseudopotential, mass and DFT+U values are those of the species they came from.
- ``magnetic_orders``: the ferromagnetic order and the distinct antiferromagnetic orders of the cell's magnetic atoms
  (up / down with no net moment; ferrimagnetic when the count is odd), told apart by the crystal's symmetry and a
  global flip, the most symmetric first.
- ``supercell``: the cell repeated (n1 x n2 x n3, or an integer matrix such as the sqrt2 x sqrt2 cell); atoms, moments
  and the band path carried over; the k-mesh scaled.
- ``hubbard_suggestions``: per species the usual DFT+U manifold (3d, 4d, 5d, 4f, 5f) and a U to start from.
- ``kpoint_choices``: the special points of the cell (labels and coordinates) and the standard path, for the path
  editor.

pymatgen / spglib are imported inside the functions (the core's layer rule).
"""
from __future__ import annotations

import copy
import itertools
import math
from typing import Optional

import numpy as np

import prayoga_dft.qe as Q

MAX_PATTERN_SITES = 12            # magnetic atoms whose up/down orders are enumerated (2^11 orders)
MAX_ORDERS = 12
MAX_SUPERCELL_ATOMS = 400
MAX_SUPERCELL_FACTOR = 16
SITE_TOL = 1e-3                   # fractional: the same site after a symmetry operation
MAGNETIC = {"Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Mo", "Ru", "Rh", "Os", "Ir", "Ce", "Pr", "Nd", "Pm", "Sm",
            "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb", "U", "Np", "Pu"}

# DFT+U: the manifold of an element, and a U to start from (eV). The 3d / 4d / 5d values are the Materials Project's
# (PBE+U, Dudarev, fitted to oxide formation energies: A. Jain et al., Phys. Rev. B 84, 045115 (2011)); Ce 4f: the
# value usual for ceria. They are starting points, not answers: U depends on the compound and the projector.
U_SUGGESTED = {"Co": 3.32, "Cr": 3.7, "Fe": 5.3, "Mn": 3.9, "Mo": 4.38, "Ni": 6.2, "V": 3.25, "W": 6.2, "Ce": 4.5}
_D3 = {"Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn"}
_D4 = {"Y", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd"}
_D5 = {"Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg"}
_F4 = {"La", "Ce", "Pr", "Nd", "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb", "Lu"}
_F5 = {"Ac", "Th", "Pa", "U", "Np", "Pu", "Am", "Cm"}


class EditError(ValueError):
    """The change cannot be made (the message says why)."""


# ================================================================================================ helpers
def _norm(recipe: dict) -> dict:
    norm, _ = Q.normalize(recipe)
    if not norm.get("structure") or not norm["structure"].get("atoms"):
        raise EditError("the recipe has no structure")
    return norm


def _species_dict(recipe: dict) -> dict:
    """{label: dict} of a recipe's species (list or mapping form), copies."""
    sp = recipe.get("species") or {}
    if isinstance(sp, dict):
        return {str(k): dict(v) if isinstance(v, dict) else ({"pseudo": v} if v else {}) for k, v in sp.items()}
    out = {}
    for item in sp:
        item = dict(item) if isinstance(item, dict) else {"label": item}
        out[str(item.pop("label"))] = item
    return out


def _atoms(recipe: dict) -> list:
    """[[species, x, y, z], ...] of a recipe (list or {species, position} form)."""
    out = []
    for a in (recipe.get("structure") or {}).get("atoms") or []:
        if isinstance(a, dict):
            out.append([str(a.get("species")), *[float(x) for x in a.get("position", [0, 0, 0])]])
        else:
            out.append([str(a[0]), *[float(x) for x in a[1:4]]])
    return out


def _cell_and_frac(norm: dict) -> tuple:
    cell = Q.cell_vectors(norm["structure"]["lattice"])
    cart = Q.cartesian_positions(norm)
    if cell is None or cart is None:
        raise EditError("the recipe's cell or atom positions are not complete")
    frac = np.asarray(cart, float) @ np.linalg.inv(cell)
    return np.asarray(cell, float), frac


def _structure(norm: dict):
    from pymatgen.core import Lattice, Structure
    cell, frac = _cell_and_frac(norm)
    return Structure(Lattice(cell), [Q.element_of(a["species"]) for a in norm["structure"]["atoms"]], frac)


# ================================================================================================ moments
def site_moments(recipe: dict) -> list:
    """Per atom: {"m": starting magnetisation (-1 ... 1), "theta": angle1, "phi": angle2} from its species."""
    sp = _species_dict(recipe)
    out = []
    for a in _atoms(recipe):
        s = sp.get(a[0], {})
        out.append({"m": float(s.get("starting_magnetization") or 0.0),
                    "theta": None if s.get("angle1") is None else float(s["angle1"]),
                    "phi": None if s.get("angle2") is None else float(s["angle2"])})
    return out


def _moment(v) -> tuple:
    if v is None:
        return 0.0, None, None
    if isinstance(v, (int, float)):
        m, th, ph = float(v), None, None
    elif isinstance(v, dict):
        m = float(v.get("m") or 0.0)
        th = None if v.get("theta") is None else float(v["theta"])
        ph = None if v.get("phi") is None else float(v["phi"])
    else:
        raise EditError(f"a moment is a number or {{m, theta, phi}} (got {v!r})")
    if not -1.0 <= m <= 1.0:
        raise EditError(f"a starting magnetisation is a fraction between -1 and 1 (got {m:g})")
    return round(m, 4), (None if th is None else round(th, 3)), (None if ph is None else round(ph, 3))


def set_site_moments(recipe: dict, moments: list) -> tuple:
    """(a copy of the recipe with these starting moments per atom, notes). Atoms of one element that differ in moment
    (or angles) become species of their own: El if one group, else El1, El2, ... (in the order of the atoms)."""
    out = copy.deepcopy(dict(recipe))
    atoms = _atoms(out)
    if len(moments) != len(atoms):
        raise EditError(f"give one moment per atom ({len(atoms)}), got {len(moments)}")
    old = _species_dict(out)
    groups: dict = {}                                  # element -> [key, ...] in order of appearance
    keys = []
    for a, v in zip(atoms, moments):
        el = Q.element_of(a[0])
        if el is None:
            raise EditError(f"{a[0]!r} is not a species of a chemical element")
        m, th, ph = _moment(v)
        base = old.get(a[0], {})
        key = (el, m, th, ph, base.get("pseudo"), base.get("mass"))
        groups.setdefault(el, [])
        if key not in groups[el]:
            groups[el].append(key)
        keys.append((key, a[0]))
    labels = {}
    for el, ks in groups.items():
        if len(ks) > 9:
            raise EditError(f"{el}: at most 9 different moments (species {el}1 ... {el}9)")
        for i, k in enumerate(ks, 1):
            labels[k] = el if len(ks) == 1 else f"{el}{i}"
    species, origin = {}, {}
    for (key, src), a in zip(keys, atoms):
        lab = labels[key]
        a[0] = lab
        if lab in species:
            continue
        el, m, th, ph, pseudo, mass = key
        s = {k: v for k, v in old.get(src, {}).items() if k not in ("starting_magnetization", "angle1", "angle2")}
        if m:
            s["starting_magnetization"] = m
        if th is not None:
            s["angle1"] = th
        if ph is not None:
            s["angle2"] = ph
        species[lab] = s
        origin[lab] = src
    out["species"] = species
    out.setdefault("structure", {})["atoms"] = atoms
    notes = []
    hub = out.get("hubbard")
    if isinstance(hub, dict) and isinstance(hub.get("u"), dict):    # U of the species a new one came from
        new_u = {}
        for man, u in hub["u"].items():
            src, _, orb = str(man).rpartition("-")
            for lab, o in origin.items():
                if o == src:
                    new_u[f"{lab}-{orb}"] = u
        hub["u"] = new_u
    if isinstance(hub, dict) and hub.get("v"):                      # V rules: repeated for every split species
        from .hubbard_v import relabel_rules
        hub["v"] = relabel_rules(hub["v"], origin)
    any_m = any(_moment(v)[0] for v in moments)
    any_angle = any(_moment(v)[1] is not None or _moment(v)[2] is not None for v in moments)
    spin = out.get("spin") or "none"
    if any_angle and spin not in ("noncollinear", "soc"):
        out["spin"] = "noncollinear"
        notes.append("spin set to non-collinear (moments with angles)")
    elif any_m and spin == "none":
        out["spin"] = "collinear"
        notes.append("spin set to collinear (magnetic)")
    changed = sorted(set(species) - set(old))
    if changed:
        notes.append(f"species {', '.join(changed)}: atoms of one element with different moments are species of their "
                     "own (same pseudopotential)")
    return out, notes


# ================================================================================================ orders
def magnetic_sites(recipe: dict, elements: Optional[list] = None) -> list:
    atoms = _atoms(recipe)
    want = set(elements) if elements else MAGNETIC
    return [i for i, a in enumerate(atoms) if Q.element_of(a[0]) in want]


def _symmetry_permutations(norm: dict) -> list:
    """The crystal's symmetry operations as permutations of the atoms (atom i goes to perm[i])."""
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer
    import warnings
    st = _structure(norm)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        ops = SpacegroupAnalyzer(st, symprec=0.01).get_symmetry_operations(cartesian=False)
    frac = np.asarray(st.frac_coords, float) % 1.0
    els = [str(s.specie) for s in st]
    perms = []
    for op in ops:
        new = (frac @ np.asarray(op.rotation_matrix, float).T + np.asarray(op.translation_vector, float)) % 1.0
        perm = []
        for i, f in enumerate(new):
            d = np.abs(frac - f)
            d = np.minimum(d, 1.0 - d).max(axis=1)
            j = int(np.argmin(np.where(np.array(els) == els[i], d, 9.0)))
            if d[j] > 0.02:
                perm = None
                break
            perm.append(j)
        if perm is not None and sorted(perm) == list(range(len(frac))):
            perms.append(perm)
    return perms or [list(range(len(frac)))]


def _spacegroup(norm: dict, signs_by_atom: dict) -> str:
    import spglib
    cell, frac = _cell_and_frac(norm)
    types = []
    for i, a in enumerate(norm["structure"]["atoms"]):
        el = Q.element_of(a["species"])
        types.append(hash((el, signs_by_atom.get(i, 0))) % 100000)
    try:
        return spglib.get_spacegroup((cell, frac % 1.0, types), symprec=0.01) or "?"
    except Exception:  # noqa: BLE001
        return "?"


def magnetic_orders(recipe: dict, elements: Optional[list] = None, magnitude: float = 0.5,
                    max_orders: int = MAX_ORDERS) -> dict:
    """{"sites": magnetic atoms, "orders": [{name, kind, signs (per magnetic atom), moments (per atom), spacegroup}],
    "notes"}: ferromagnetic first, then the distinct antiferromagnetic (net zero) orders - or, with an odd number of
    magnetic atoms, the ferrimagnetic ones closest to zero - most symmetric first."""
    if not 0 < magnitude <= 1:
        raise EditError("the starting magnetisation of an order is between 0 and 1")
    norm = _norm(recipe)
    sites = magnetic_sites(recipe, elements)
    notes = []
    if not sites:
        return {"sites": [], "orders": [], "notes": ["no magnetic atoms (give the elements that carry moments)"]}
    n_atoms = len(norm["structure"]["atoms"])

    def moments_for(signs):
        mm = [0.0] * n_atoms
        for s, i in zip(signs, sites):
            mm[i] = round(magnitude * s, 4)
        return mm
    fm = (1,) * len(sites)
    orders = [{"name": "Ferromagnetic", "kind": "FM", "signs": list(fm), "moments": moments_for(fm),
               "spacegroup": _spacegroup(norm, {i: 1 for i in sites})}]
    if len(sites) < 2:
        notes.append("one magnetic atom in the cell: for an antiferromagnetic order make a supercell first "
                     "(e.g. 2 x 1 x 1, or the sqrt2 x sqrt2 cell)")
        return {"sites": sites, "orders": orders, "notes": notes}
    if len(sites) > MAX_PATTERN_SITES:
        notes.append(f"{len(sites)} magnetic atoms: orders are listed for at most {MAX_PATTERN_SITES}; set the moments "
                     "per atom instead")
        return {"sites": sites, "orders": orders, "notes": notes}
    perms = _symmetry_permutations(norm)
    pos = {i: k for k, i in enumerate(sites)}
    site_perms = []
    for p in perms:
        if all(p[i] in pos for i in sites):
            site_perms.append([pos[p[i]] for i in sites])
    best = min(abs(sum(s)) for s in itertools.product((1, -1), repeat=len(sites)))
    seen, found = set(), []
    for rest in itertools.product((1, -1), repeat=len(sites) - 1):
        signs = (1,) + rest
        if abs(sum(signs)) != best:
            continue
        variants = []
        for sp in site_perms:
            moved = [0] * len(sites)
            for k, j in enumerate(sp):
                moved[j] = signs[k]
            variants += [tuple(moved), tuple(-x for x in moved)]
        canon = min(variants)
        if canon in seen:
            continue
        seen.add(canon)
        stabiliser = sum(1 for v in variants[0::2] if v == signs)       # operations that keep the order
        found.append((stabiliser, signs))
    found.sort(key=lambda t: (-t[0], t[1]))
    kind = "AFM" if best == 0 else "FiM"
    for k, (_, signs) in enumerate(found[:max_orders - 1], 1):
        orders.append({"name": f"{'Antiferromagnetic' if kind == 'AFM' else 'Ferrimagnetic'} {k}", "kind": kind,
                       "signs": list(signs), "moments": moments_for(signs),
                       "spacegroup": _spacegroup(norm, {i: s for i, s in zip(sites, signs)})})
    if len(found) > max_orders - 1:
        notes.append(f"{len(found)} distinct orders; the {max_orders - 1} most symmetric are listed")
    return {"sites": sites, "orders": orders, "notes": notes}


# ================================================================================================ supercell
def _matrix(m, max_factor: int = MAX_SUPERCELL_FACTOR) -> np.ndarray:
    a = np.array(m, dtype=float)
    if a.shape == (3,):
        a = np.diag(a)
    if a.shape != (3, 3) or not np.allclose(a, np.round(a)):
        raise EditError("a supercell is three whole numbers (n1, n2, n3) or a 3 x 3 matrix of whole numbers")
    a = np.round(a).astype(int)
    det = int(round(np.linalg.det(a)))
    if det < 1:
        raise EditError("the supercell matrix must keep the handedness and have a positive volume (det > 0)")
    if det > max_factor:
        raise EditError(f"at most {max_factor} times the cell")
    return a


def supercell(recipe: dict, matrix, max_factor: int = MAX_SUPERCELL_FACTOR,
              max_atoms: int = MAX_SUPERCELL_ATOMS) -> tuple:
    """(the recipe for the supercell A' = M A, notes): lattice as vectors (ibrav 0), atoms in crystal coordinates of
    the new cell (species and so moments as they were), the band path in the new cell's crystal_b (the same k-points:
    the bands fold), the SCF k-mesh at the same spacing, a number of bands given as a number scaled by the cell's
    size."""
    M = _matrix(matrix, max_factor)
    det = int(round(np.linalg.det(M)))
    norm = _norm(recipe)
    cell, frac = _cell_and_frac(norm)
    if len(frac) * det > max_atoms:
        raise EditError(f"{len(frac) * det} atoms: at most {max_atoms}")
    new_cell = M @ cell
    inv_new = np.linalg.inv(new_cell)
    corners = np.array(list(itertools.product((0, 1), repeat=3))) @ M
    lo, hi = corners.min(axis=0), corners.max(axis=0)
    atoms_in = norm["structure"]["atoms"]
    atoms = []
    seen = []
    for t in itertools.product(*(range(int(lo[i]) - 1, int(hi[i]) + 1) for i in range(3))):
        for a, f in zip(atoms_in, frac):
            nf = ((f + np.array(t)) @ cell) @ inv_new
            nf = np.where(np.abs(nf) < 1e-9, 0.0, nf)
            if np.all(nf >= -1e-7) and np.all(nf < 1 - 1e-7):
                nf = np.mod(nf, 1.0)
                key = tuple(np.round(nf, 6))
                if key in seen:
                    continue
                seen.append(key)
                atoms.append([a["species"], *[round(float(x), 10) for x in nf]])
    if len(atoms) != len(atoms_in) * det:
        raise EditError(f"the supercell has {len(atoms)} atoms, expected {len(atoms_in) * det}")
    out = copy.deepcopy(dict(recipe))
    tag = "x".join(str(M[i, i]) for i in range(3)) if np.count_nonzero(M - np.diag(np.diag(M))) == 0 else \
        f"{det}-fold"
    out["name"] = f"{norm['name']} ({tag} supercell)"
    out["structure"] = {"lattice": {"ibrav": 0, "vectors": np.round(new_cell, 10).tolist()}, "positions": "crystal",
                        "atoms": atoms}
    notes = [f"{tag} supercell: {len(atoms)} atoms"]
    # the band path: the same k-points in the new cell's reciprocal coordinates (f' = f M^T)
    path = norm["bands"]["path"]
    if path["points"]:
        pts = []
        for p in path["points"]:
            k = np.asarray(p["k"], float)
            if path["units"] == "tpiba_b":
                alat = Q.alat_angstrom(norm["structure"]["lattice"])
                k = (k * 2 * math.pi / alat) @ cell.T / (2 * math.pi)
            kn = k @ M.T
            pts.append([round(float(x), 10) for x in kn] + [p["n"], p["label"]])
        out.setdefault("bands", {})["path"] = {"units": "crystal_b", "points": pts}
        notes.append("the band path is the same in k: the bands of the supercell are folded into its smaller zone")
    # bands given as numbers: as many per cell of the original
    for part in ("scf", "bands"):
        nb = (out.get(part) or {}).get("nbnd")
        if isinstance(nb, (int, float)) and not isinstance(nb, bool) and det > 1:
            out[part] = dict(out[part], nbnd=int(nb) * det)
    # the SCF k-mesh at the same spacing
    scf = dict(out.get("scf") or {})
    if scf.get("kmesh"):
        rec = Q.reciprocal_vectors(cell)
        spacing = min(float(np.linalg.norm(rec[i])) / max(1, int(scf["kmesh"][i])) for i in range(3))
        cart = np.asarray([a[1:4] for a in atoms], float) @ new_cell
        scf["kmesh"] = [int(k) for k in Q.auto_kmesh(new_cell, spacing, Q.vacuum_axes(new_cell, cart))]
        out["scf"] = scf
        notes.append(f"SCF k-mesh {' x '.join(str(k) for k in scf['kmesh'])} (the same spacing)")
    return out, notes


# ================================================================================================ DFT+U
def manifold_of(element: str) -> Optional[str]:
    if element in _D3:
        return "3d"
    if element in _D4:
        return "4d"
    if element in _D5:
        return "5d"
    if element in _F4:
        return "4f"
    if element in _F5:
        return "5f"
    return None


def hubbard_suggestions(recipe: dict) -> list:
    """Per species of a d or f element: {species, element, manifold, u (the recipe's, or None), suggested, source}."""
    hub = (recipe.get("hubbard") or {}).get("u") or {}
    out = []
    for label in _species_dict(recipe):
        el = Q.element_of(label)
        man = manifold_of(el) if el else None
        if man is None:
            continue
        cur = hub.get(f"{label}-{man}")
        sug = U_SUGGESTED.get(el)
        out.append({"species": label, "element": el, "manifold": man, "u": None if cur is None else float(cur),
                    "suggested": sug,
                    "source": ("Materials Project (oxides)" if el in U_SUGGESTED and el != "Ce" else
                               "usual for ceria" if el == "Ce" else "")})
    return out


# ================================================================================================ k-points
def kpoint_choices(recipe: dict) -> dict:
    """{"points": [{label, k, in_plane}], "standard": recipe path points of the standard path, "reciprocal": the
    reciprocal vectors (rows, 1/Angstrom with 2 pi; for segment lengths), "dimensionality"}: the special points of the
    recipe's cell (its standard primitive cell's, carried over), for the band-path editor."""
    import prayoga_dft.qe_structure as QS
    norm = _norm(recipe)
    st = _structure(norm)
    _, prim, _ = QS.standard_cells(st)
    vac = QS.vacuum_axes(st)
    points, _ = QS.special_kpoints(st, prim)
    standard = QS.band_path(st, prim, vac)
    out = []
    for label, k in points.items():
        in_plane = not vac or all(abs(k[a]) < 1e-6 for a in vac)
        out.append({"label": QS._label(label), "k": [round(float(x), 6) for x in k], "in_plane": bool(in_plane)})
    out.sort(key=lambda d: (d["label"] != "G", d["label"]))
    return {"points": out, "standard": standard,
            "reciprocal": np.round(Q.reciprocal_vectors(np.asarray(st.lattice.matrix, float)), 8).tolist(),
            "dimensionality": "3D" if not vac else ("2D" if len(vac) == 1 else "low-dimensional")}
