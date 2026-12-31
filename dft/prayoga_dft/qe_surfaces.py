# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Surfaces and adsorbates in a Quantum ESPRESSO recipe (the DFT module's Surfaces tab, D-4; docs/QE_RECIPES.md,
"Surfaces"):

- ``surface_options``: the terminations of a crystal's (hkl) surface (pymatgen's SlabGenerator on the standard
  primitive cell, the Miller index of the standard conventional cell): what each exposes on top and at the bottom,
  whether the two faces are alike, polar (a dipole across the slab, from guessed oxidation states), the area.
- ``make_slab``: the slab recipe: a number of atomic layers, the vacuum, an in-plane supercell, the slab normal along
  the third lattice vector (k-mesh 1 along it), the bottom (or middle) layers held fixed in the relaxation, a dipole
  correction (pw.x tefield / dipfield) when the two faces differ, the bulk's pseudopotentials, cutoffs, smearing and
  k-point spacing, a 2D band path; and a ``surface`` field that says what was made (the bulk, the Miller index, the
  layers, the area, the oriented bulk cell for the reference).
- ``make_bulk_reference``: the oriented bulk cell of a slab (the slab's in-plane cell, one repeat along the normal)
  with the slab's in-plane k-mesh: the bulk energy of the surface energy, with the errors of the k-sampling cancelled.
- ``adsorption_sites``: the top face's on-top, bridge and hollow places (pymatgen's AdsorbateSiteFinder), the hollows
  told apart (fcc: no atom in the second layer below; hcp: one), with a height from the covalent radii.
- ``make_adsorbate``: atoms or small molecules (CO, NO, OH, CN, NH3, CH3, H2O) at those places, the binding atom
  down; ``clean_reference_for``: the clean slab with the adsorbate run's settings; ``molecule_reference``: a molecule
  in a box (its gas-phase energy; single elements are prayoga_dft.qe_formation's element references).
- ``potential_profile`` / ``work_function``: the planar average of the electrostatic potential (pp.x plot_num 11,
  a cube file) and the vacuum levels on both sides; work function = vacuum level - Fermi energy.
- ``surface_energy`` and ``adsorption_energy``: from the runs' total energies.

numpy and pymatgen (imported inside the functions); the recipe helpers of prayoga_dft.qe, prayoga_dft.qe_edit and
prayoga_dft.qe_defects.
"""
from __future__ import annotations

import copy
import json
import math
import warnings
from typing import Optional

import numpy as np

import prayoga_dft.qe as Q
import prayoga_dft.qe_defects as D
import prayoga_dft.qe_edit as E

RY_EV = 13.605693122994
BOHR_A = 0.529177210903
J_PER_M2 = 16.0217663                # 1 eV / Angstrom^2 in J / m^2
DEFAULT_LAYERS = 6
DEFAULT_VACUUM = 20.0                # Angstrom (the vacuum level needs a plateau on both sides)
MIN_VACUUM = 8.0
MAX_VACUUM = 40.0
MAX_LAYERS = 30
MAX_MILLER = 4
MAX_SLAB_ATOMS = D.MAX_DEFECT_ATOMS
LAYER_TOL = 0.3                      # Angstrom: atoms whose heights differ less are one atomic layer
DIPOLE_REGION = 1.5                  # Angstrom: the width of the dipole correction's sawtooth (eopreg), in the vacuum
SLAB_PATH_POINTS = 40                # k-points on a slab's band path
SURFACE_MAX_BYTES = 40_000           # the informative surface field as JSON (with the host's recipe and the bulk cell)
HOST_RECIPE_MAX_BYTES = 12_000
VACUUM_MARGIN = 3.0                  # Angstrom from the outermost atoms (and 1 Angstrom from the sawtooth) where the
                                     # vacuum level is read
FLAT_TOL = 0.05                      # eV: a vacuum plateau flatter than this is a converged vacuum level
SITE_KINDS = ("ontop", "bridge", "fcc", "hcp", "hollow")
POLAR_TOL = 0.05                     # e / Angstrom: a slab dipole per area larger than this is polar
# molecules: the binding atom first (at the site), the others above it (Angstrom, the binding atom at the origin),
# and the gas molecule's total moment (Bohr magnetons)
MOLECULES = {
    "CO": ([("C", 0, 0, 0), ("O", 0, 0, 1.143)], 0),
    "NO": ([("N", 0, 0, 0), ("O", 0, 0, 1.169)], 1),
    "OH": ([("O", 0, 0, 0), ("H", 0, 0, 0.977)], 1),
    "CN": ([("C", 0, 0, 0), ("N", 0, 0, 1.172)], 1),
    "NH3": ([("N", 0, 0, 0), ("H", 0.940, 0, 0.375), ("H", -0.470, 0.814, 0.375), ("H", -0.470, -0.814, 0.375)], 0),
    "CH3": ([("C", 0, 0, 0), ("H", 1.035, 0, 0.360), ("H", -0.518, 0.896, 0.360), ("H", -0.518, -0.896, 0.360)], 1),
    "H2O": ([("O", 0, 0, 0), ("H", 0.757, 0, 0.586), ("H", -0.757, 0, 0.586)], 0),
}
MOLECULE_BOX = 12.0


class SurfaceError(ValueError):
    """The surface cannot be made (the message says why)."""


# ================================================================================================ helpers
def _structure(recipe: dict):
    """(normalised recipe, pymatgen Structure) of a recipe (atoms by element; the labels kept as a site property)."""
    from pymatgen.core import Lattice, Structure
    try:
        norm = E._norm(recipe)
        cell, frac = E._cell_and_frac(norm)
    except E.EditError as exc:
        raise SurfaceError(str(exc)) from None
    labels = [a["species"] for a in norm["structure"]["atoms"]]
    els = [Q.element_of(x) for x in labels]
    if None in els:
        raise SurfaceError("every species label must start with a chemical element")
    st = Structure(Lattice(np.asarray(cell, float)), els, np.asarray(frac, float), site_properties={"label": labels})
    return norm, st


def _miller(miller) -> tuple:
    if not isinstance(miller, (list, tuple)) or len(miller) != 3:
        raise SurfaceError("the Miller index is three integers (h k l) of the conventional cell")
    try:
        hkl = tuple(int(x) for x in miller)
    except (TypeError, ValueError):
        raise SurfaceError("the Miller index is three integers (h k l)") from None
    if any(float(x) != int(float(x)) for x in miller):
        raise SurfaceError("the Miller index is three integers (h k l)")
    if hkl == (0, 0, 0):
        raise SurfaceError("the Miller index cannot be (0 0 0)")
    if max(abs(x) for x in hkl) > MAX_MILLER:
        raise SurfaceError(f"Miller indices up to {MAX_MILLER} here")
    g = math.gcd(math.gcd(abs(hkl[0]), abs(hkl[1])), abs(hkl[2]))
    return tuple(x // g for x in hkl)


def _prim_miller(prim, conv, hkl) -> tuple:
    """The Miller index in the primitive cell of the plane (hkl) of the conventional cell (the same plane: its
    reciprocal vector's components on the primitive reciprocal basis, made integers)."""
    T = np.linalg.solve(np.asarray(conv.lattice.matrix, float).T, np.asarray(prim.lattice.matrix, float).T).T
    v = T @ np.asarray(hkl, float)
    for scale in (1, 2, 3, 4, 6, 12):
        w = v * scale
        if np.allclose(w, np.round(w), atol=1e-6):
            w = np.round(w).astype(int)
            g = math.gcd(math.gcd(abs(int(w[0])), abs(int(w[1]))), abs(int(w[2])))
            return tuple(int(x) // g for x in w)
    raise SurfaceError("the plane could not be expressed in the primitive cell")


def _layers(z: np.ndarray, tol: float = LAYER_TOL) -> tuple:
    """(layer index of each atom, from 0 at the bottom; the layers' mean heights) of heights z (Angstrom)."""
    order = np.argsort(z)
    idx = np.empty(len(z), int)
    heights, cur, start = [], [], None
    k = -1
    for i in order:
        if start is None or z[i] - start > tol:
            if cur:
                heights.append(float(np.mean(cur)))
            k += 1
            start = z[i]
            cur = []
        idx[i] = k
        cur.append(z[i])
    if cur:
        heights.append(float(np.mean(cur)))
    return idx, heights


def _formula(els) -> str:
    from collections import Counter
    c = Counter(els)
    return "".join(f"{e}{n if n > 1 else ''}" for e, n in sorted(c.items()))


def _oxidation(comp) -> Optional[dict]:
    """Guessed oxidation states {element: state} of a composition (None: an element, or no guess)."""
    if len(comp.elements) < 2:
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            g = comp.oxi_state_guesses(max_sites=-50)
    except Exception:  # noqa: BLE001 - pymatgen raises several kinds here
        return None
    return dict(g[0]) if g else None


def _dipole_per_area(els, z, area, oxi) -> Optional[float]:
    if oxi is None:
        return None
    q = np.array([oxi.get(e, 0.0) for e in els], float)
    zc = z - z.mean()
    return float((q * zc).sum() / area)


def _area(a, b) -> float:
    return float(np.linalg.norm(np.cross(a, b)))


def _bulk_spacing(norm, cell) -> Optional[float]:
    """The bulk recipe's k-point spacing (1/Angstrom, 2 pi included): its own, or that of its k-mesh."""
    ks = (norm.get("scf") or {}).get("kspacing")
    if ks:
        return float(ks)
    mesh = (norm.get("scf") or {}).get("kmesh")
    if mesh and len(mesh) == 3 and all(int(k) > 0 for k in mesh):
        b = Q.reciprocal_vectors(np.asarray(cell, float))
        return float(max(np.linalg.norm(b[i]) / int(mesh[i]) for i in range(3)))
    return None


def _path_2d(a, b, n_points: int = SLAB_PATH_POINTS) -> list:
    """A band path of a slab's in-plane cell (crystal_b: third component 0): hexagonal G-M-K-G, square G-X-M-G, else
    G-X-S-Y-G."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    la, lb = np.linalg.norm(a), np.linalg.norm(b)
    cosg = float(a @ b / (la * lb))
    if abs(la - lb) < 1e-3 * la and abs(abs(cosg) - 0.5) < 1e-3:
        k = [1 / 3, 1 / 3] if cosg > 0 else [1 / 3, 2 / 3]              # 60 or 120 degrees
        if cosg < 0:
            k = [2 / 3, 1 / 3]
        # K: the reciprocal point at |b*| / sqrt(3) (a corner of the hexagonal Brillouin zone)
        cell = np.array([a, b, np.cross(a, b) / np.linalg.norm(np.cross(a, b))])
        rec = Q.reciprocal_vectors(cell)
        for cand in ([1 / 3, 1 / 3], [2 / 3, 1 / 3], [1 / 3, 2 / 3], [1 / 3, -1 / 3]):
            kv = cand[0] * rec[0] + cand[1] * rec[1]
            if abs(np.linalg.norm(kv) - np.linalg.norm(rec[0]) / math.sqrt(3)) < 1e-6:
                k = cand
                break
        pts = [([0, 0], "G"), ([0.5, 0], "M"), (k, "K"), ([0, 0], "G")]
    elif abs(cosg) < 1e-3 and abs(la - lb) < 1e-3 * la:
        pts = [([0, 0], "G"), ([0.5, 0], "X"), ([0.5, 0.5], "M"), ([0, 0], "G")]
    else:
        pts = [([0, 0], "G"), ([0.5, 0], "X"), ([0.5, 0.5], "S"), ([0, 0.5], "Y"), ([0, 0], "G")]
    cell = np.array([a, b, [0, 0, 1.0]])
    rec = Q.reciprocal_vectors(cell)
    seg = [float(np.linalg.norm((np.array(p1[0]) - np.array(p0[0])) @ rec[:2])) for p0, p1 in zip(pts, pts[1:])]
    total = sum(seg) or 1.0
    out = []
    for i, (f, lab) in enumerate(pts):
        n = max(3, int(round(n_points * seg[i] / total))) if i < len(pts) - 1 else 1
        out.append([round(float(f[0]), 10), round(float(f[1]), 10), 0.0, n, lab])
    return out


def _host_plain(host: dict) -> Optional[dict]:
    hr = {k: v for k, v in host.items() if k not in ("description", "relax", "dos", "surface", "defect")}
    plain = Q._plain(hr)
    return plain if len(json.dumps(plain, default=str)) <= HOST_RECIPE_MAX_BYTES else None


def _rotation(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """The rotation R (3 x 3) with R @ src_i = dst_i for the two in-plane vectors and their normal."""
    def frame(v):
        a, b = v
        n = np.cross(a, b)
        return np.array([a, b, n / np.linalg.norm(n) * np.linalg.norm(a)]).T
    R = frame(dst) @ np.linalg.inv(frame(src))
    if not np.allclose(R @ R.T, np.eye(3), atol=1e-5):
        raise SurfaceError("the slab's in-plane cell is not the oriented bulk cell's (internal)")
    return R


# ================================================================================================ terminations
def _generator(recipe: dict, miller, n_units: int, symmetric: bool = False):
    """(normalised bulk, standard primitive, standard conventional, Miller index of the primitive cell, the
    SlabGenerator, its slabs)."""
    import prayoga_dft.qe_structure as QS
    from pymatgen.core.surface import SlabGenerator
    host = Q.load_recipe(recipe)
    if host.get("surface") or host.get("defect"):
        raise SurfaceError("start from the bulk crystal (this recipe is a slab or a defect supercell)")
    norm, st = _structure(host)
    cell = np.asarray(st.lattice.matrix, float)
    if Q.vacuum_axes(cell, np.asarray(st.cart_coords, float)):
        raise SurfaceError("this recipe has vacuum already (a layer or a slab): start from the bulk crystal")
    hkl = _miller(miller)
    _, prim, conv = QS.standard_cells(st)
    hp = _prim_miller(prim, conv, hkl)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        gen = SlabGenerator(prim, hp, min_slab_size=n_units, min_vacuum_size=2, in_unit_planes=True,
                            center_slab=True, lll_reduce=False, reorient_lattice=True, primitive=False)
        slabs = gen.get_slabs(symmetrize=bool(symmetric), tol=0.1)
    if not slabs:
        raise SurfaceError(f"no {'symmetric ' if symmetric else ''}slab of ({' '.join(map(str, hkl))}) could be made")
    return norm, prim, conv, hkl, hp, gen, slabs


def _planes_per_unit(gen) -> tuple:
    """(atomic layers in one oriented bulk cell, its height along the normal, Angstrom)."""
    ouc = gen.oriented_unit_cell
    lat = np.asarray(ouc.lattice.matrix, float)
    n = np.cross(lat[0], lat[1])
    n /= np.linalg.norm(n)
    h = abs(float(lat[2] @ n))
    z = (np.asarray(ouc.cart_coords, float) @ n) % h
    z = np.sort(z)
    # layers modulo the repeat: heights closer than the tolerance (also across the top/bottom) are one layer
    idx, heights = _layers(z)
    k = len(heights)
    if k > 1 and (heights[0] + h) - heights[-1] < LAYER_TOL:
        k -= 1
    return max(1, k), h


def _slab_geometry(slab, vacuum: float) -> tuple:
    """(cell 3 x 3, cartesian positions, elements) of a pymatgen slab with its normal along z, the third vector
    normal to the plane, ``vacuum`` Angstrom of empty space, the slab in the middle."""
    o = slab.get_orthogonal_c_slab()
    lat = np.asarray(o.lattice.matrix, float)
    a, b = lat[0], lat[1]
    n = np.cross(a, b)
    n /= np.linalg.norm(n)
    # rotate: a along x, the normal along z
    x = a / np.linalg.norm(a)
    y = np.cross(n, x)
    R = np.array([x, y, n])
    cart = np.asarray(o.cart_coords, float) @ R.T
    a2, b2 = R @ a, R @ b
    a2[2] = b2[2] = 0.0
    a2, b2 = _reduce_2d(a2, b2)
    z = cart[:, 2]
    # the slab may sit across the cell boundary: unwrap along the normal by the largest gap
    c_len = abs(float((R @ lat[2])[2]))
    zs = np.sort(z % c_len)
    gaps = np.diff(np.concatenate([zs, [zs[0] + c_len]]))
    start = zs[(int(np.argmax(gaps)) + 1) % len(zs)]
    z = (z - start) % c_len
    thick = float(z.max() - z.min())
    c = thick + float(vacuum)
    z = z - z.min() + (c - thick) / 2
    cart[:, 2] = z
    cell = np.array([a2, b2, [0.0, 0.0, c]])
    # in-plane positions into the cell
    frac = cart @ np.linalg.inv(cell)
    frac[:, :2] = np.mod(frac[:, :2], 1.0)
    cart = frac @ cell
    els = [s.specie.symbol for s in o]
    return cell, cart, els, R, o


def _reduce_2d(a, b) -> tuple:
    """The Lagrange-reduced basis of a 2D lattice (the two shortest vectors; right-handed)."""
    a, b = np.array(a, float), np.array(b, float)
    for _ in range(100):
        if b @ b < a @ a - 1e-9:
            a, b = b, a
        mu = round(float(a @ b) / float(a @ a))
        if mu == 0:
            break
        b = b - mu * a
    if np.cross(a, b)[2] < 0:
        b = -b
    return a, b


def _describe(cell, cart, els) -> dict:
    """What a slab exposes: its layers, the top and bottom layers' composition, its thickness."""
    z = cart[:, 2]
    idx, heights = _layers(z)
    top = [els[i] for i in range(len(els)) if idx[i] == len(heights) - 1]
    bot = [els[i] for i in range(len(els)) if idx[i] == 0]
    return {"layers": len(heights), "layer_index": idx, "layer_z": heights, "top": _formula(top),
            "bottom": _formula(bot), "thickness_A": round(float(z.max() - z.min()), 4)}


def _units_for(recipe: dict, miller, layers: int, vacuum: float) -> int:
    """The smallest slab size of pymatgen's SlabGenerator (in its (hkl) planes, rounded up to whole oriented bulk
    cells) that gives at least ``layers`` atomic layers."""
    for m in range(max(1, layers // 4), 2 * MAX_LAYERS + 1):
        *_, slabs = _generator(recipe, miller, m)
        cell, cart, els, _, _ = _slab_geometry(slabs[0], vacuum)
        if len(_layers(cart[:, 2])[1]) >= layers:
            return m
        if len(els) > MAX_SLAB_ATOMS:
            break
    raise SurfaceError(f"{layers} atomic layers could not be made")


def surface_options(recipe: dict, miller, layers: int = DEFAULT_LAYERS, symmetric: bool = False,
                    vacuum: float = DEFAULT_VACUUM) -> dict:
    """{"miller", "miller_primitive", "area_A2" (1 x 1), "planes_per_unit", "unit_height_A", "terminations": [{index,
    shift, top, bottom, symmetric, stoichiometric, polar, dipole_e_per_A, atoms, layers, formula}]} of the (hkl)
    surface of a bulk recipe, for slabs of about ``layers`` atomic layers."""
    layers = int(layers)
    if not 1 <= layers <= MAX_LAYERS:
        raise SurfaceError(f"1 to {MAX_LAYERS} atomic layers")
    norm0, prim0, conv0, hkl, hp, gen, _ = _generator(recipe, miller, 1)
    ppu, h = _planes_per_unit(gen)
    n_units = _units_for(recipe, miller, layers, vacuum)
    norm, prim, conv, hkl, hp, gen, slabs = _generator(recipe, miller, n_units, symmetric)
    bulk_comp = prim.composition.reduced_composition
    oxi = _oxidation(prim.composition)
    out = []
    for i, s in enumerate(slabs):
        cell, cart, els, _, o = _slab_geometry(s, vacuum)
        d = _describe(cell, cart, els)
        area = _area(cell[0], cell[1])
        comp = o.composition
        stoich = comp.reduced_composition == bulk_comp
        dip = _dipole_per_area(els, cart[:, 2], area, oxi)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                sym = bool(s.is_symmetric())
            except Exception:  # noqa: BLE001
                sym = d["top"] == d["bottom"]
        out.append({"index": i, "shift": round(float(s.shift), 5), "top": d["top"], "bottom": d["bottom"],
                    "symmetric": sym, "stoichiometric": bool(stoich),
                    "polar": None if dip is None else abs(dip) > POLAR_TOL,
                    "dipole_e_per_A": None if dip is None else round(dip, 4), "atoms": len(els),
                    "layers": d["layers"], "formula": comp.formula.replace(" ", ""),
                    "thickness_A": d["thickness_A"]})
    cell, _, _, _, _ = _slab_geometry(slabs[0], vacuum)
    return {"miller": list(hkl), "miller_primitive": list(hp), "area_A2": round(_area(cell[0], cell[1]), 4),
            "in_plane": {"a_A": round(float(np.linalg.norm(cell[0])), 4),
                         "b_A": round(float(np.linalg.norm(cell[1])), 4),
                         "gamma_deg": round(math.degrees(math.acos(float(cell[0] @ cell[1]) /
                                                                   (np.linalg.norm(cell[0]) * np.linalg.norm(cell[1])))), 3)},
            "planes_per_unit": ppu, "unit_height_A": round(h, 4), "terminations": out, "units": n_units,
            "bulk": norm0["name"], "symmetric_requested": bool(symmetric)}


# ================================================================================================ the slab
def _inplane_matrix(supercell) -> np.ndarray:
    if supercell is None:
        return np.eye(2, dtype=int)
    m = np.asarray(supercell)
    if m.shape == (2,):
        m = np.diag(m)
    if m.shape != (2, 2):
        raise SurfaceError("the in-plane supercell is [n1, n2] or a 2 x 2 integer matrix")
    if not np.allclose(m, np.round(m)):
        raise SurfaceError("the in-plane supercell's entries are integers")
    m = np.round(m).astype(int)
    det = int(round(np.linalg.det(m)))
    if det <= 0:
        raise SurfaceError("the in-plane supercell must keep the orientation (a positive determinant)")
    if det > 36:
        raise SurfaceError("at most 36 surface cells in the supercell")
    return m


def _fixed_atoms(idx, n_layers: int, fix: str, fixed_layers: Optional[int]) -> tuple:
    fix = str(fix or "bottom").lower()
    if fix not in ("bottom", "middle", "none"):
        raise SurfaceError("fix: bottom (the bottom layers held fixed), middle (the middle ones) or none")
    if fix == "none":
        return [], [], fix
    k = n_layers // 2 if fixed_layers is None else int(fixed_layers)
    if not 0 <= k < n_layers:
        raise SurfaceError(f"fixed layers: 0 to {n_layers - 1} of {n_layers}")
    if fix == "bottom":
        layers = list(range(k))
    else:
        lo = (n_layers - k) // 2
        layers = list(range(lo, lo + k))
    atoms = [i + 1 for i in range(len(idx)) if int(idx[i]) in layers]
    return atoms, layers, fix


def _dipole(cell_c: float, z_bottom: float, z_top: float) -> dict:
    """pw.x's dipole correction (tefield, dipfield, edir 3): the sawtooth's region at the top of the cell, inside the
    vacuum above the slab (the slab in the middle of the cell, so the region does not wrap around)."""
    w = DIPOLE_REGION / cell_c
    emax = 1.0 - w - 0.5 / cell_c
    if emax * cell_c < z_top + 1.0:
        raise SurfaceError("not enough vacuum for the dipole correction: more vacuum")
    return {"tefield": True, "dipfield": True, "edir": 3, "emaxpos": round(emax, 6), "eopreg": round(w, 6),
            "eamp": 0.0}


def _apply_dipole(out: dict, dip: Optional[dict]) -> None:
    extra = copy.deepcopy(out.get("extra") or {})
    ctl = dict(extra.get("control") or {})
    sysn = dict(extra.get("system") or {})
    for k in ("tefield", "dipfield"):
        ctl.pop(k, None)
    for k in ("edir", "emaxpos", "eopreg", "eamp"):
        sysn.pop(k, None)
    if dip:
        ctl.update(tefield=True, dipfield=True)
        sysn.update(edir=3, emaxpos=dip["emaxpos"], eopreg=dip["eopreg"], eamp=0.0)
    extra = {k: v for k, v in (("control", ctl), ("system", sysn), ("electrons", extra.get("electrons") or {}))
             if v}
    if extra:
        out["extra"] = extra
    else:
        out.pop("extra", None)


def _run_settings(out: dict, final: list, species: dict, library, new_files: list, notes: list, metal: bool,
                  spacing: Optional[float], cell, path) -> None:
    """The run settings of a slab (in place): the defect builder's (cutoffs with the new files, the number of
    bands, the bands threshold; a metal's smearing kept, others as the bulk's), the k-mesh from the bulk's spacing
    (1 along the normal), a 2D band path."""
    occ = out.get("occupations") or {}
    occ_kind = occ if isinstance(occ, str) else (occ.get("kind") or "smearing")
    D._settings(out, final, species, library, new_files, notes, metal=True)
    if occ_kind == "fixed":                       # a surface may be metallic: smearing
        out["occupations"] = {"kind": "smearing", "smearing": "mv", "degauss": 0.01}
        notes.append("occupations: smearing (mv, 0.01 Ry) - surface states may cross the Fermi level")
    scf = dict(out.get("scf") or {})
    scf.pop("kspacing", None)
    if spacing:
        scf["kmesh"] = [int(k) for k in Q.auto_kmesh(np.asarray(cell, float), spacing, [2])]
    else:
        km = list(scf.get("kmesh") or [1, 1, 1])
        scf["kmesh"] = [int(km[0]), int(km[1]), 1]
    out["scf"] = scf
    bands = dict(out.get("bands") or {})
    bands["path"] = {"units": "crystal_b", "points": path}
    out["bands"] = bands
    out.pop("dos", None)


def make_slab(recipe: dict, miller, *, layers: int = DEFAULT_LAYERS, vacuum: float = DEFAULT_VACUUM,
              termination: int = 0, symmetric: bool = False, supercell=None, fix: str = "bottom",
              fixed_layers: Optional[int] = None, relax=True, dipole: Optional[bool] = None, library=None,
              name: Optional[str] = None, max_atoms: int = MAX_SLAB_ATOMS) -> tuple:
    """(the slab recipe, notes, the surface's description) of the (hkl) surface (Miller index of the standard
    conventional cell) of a bulk recipe: ``layers`` atomic layers (rounded up to whole oriented bulk cells),
    ``vacuum`` Angstrom, the ``termination`` (surface_options' index), ``symmetric`` (the two faces made alike -
    then perhaps not stoichiometric), the in-plane ``supercell`` ([n1, n2] or 2 x 2), the layers held fixed in the
    relaxation (``fix``: bottom | middle | none, ``fixed_layers``: how many, default half), ``relax`` (True, the
    recipe's relax field, or None: no relaxation), ``dipole`` (the dipole correction; None: when the faces differ
    or only one face relaxes)."""
    if not MIN_VACUUM <= float(vacuum) <= MAX_VACUUM:
        raise SurfaceError(f"the vacuum is {MIN_VACUUM:g} ... {MAX_VACUUM:g} Angstrom")
    opts = surface_options(recipe, miller, layers, symmetric, vacuum)
    terms = opts["terminations"]
    if not 0 <= int(termination) < len(terms):
        raise SurfaceError(f"termination: 0 to {len(terms) - 1}")
    host = Q.load_recipe(recipe)
    norm, prim, conv, hkl, hp, gen, slabs = _generator(host, miller, opts["units"], symmetric)
    slab = slabs[int(termination)]
    t = terms[int(termination)]
    M2 = _inplane_matrix(supercell)
    cell, cart, els, R, o = _slab_geometry(slab, vacuum)
    # the in-plane supercell
    A, B = cell[0], cell[1]
    A2, B2 = M2[0, 0] * A + M2[0, 1] * B, M2[1, 0] * A + M2[1, 1] * B
    ncell = int(round(np.linalg.det(M2)))
    if len(els) * ncell > max_atoms:
        raise SurfaceError(f"{len(els) * ncell} atoms: at most {max_atoms} here")
    newcell = np.array([A2, B2, cell[2]])
    inv = np.linalg.inv(newcell)
    pts, new_els = [], []
    span = int(np.abs(M2).max()) + 1
    for i, p in enumerate(cart):
        for u in range(-span, span + 1):
            for v in range(-span, span + 1):
                q = p + u * A + v * B
                f = q @ inv
                if -1e-6 <= f[0] < 1 - 1e-6 and -1e-6 <= f[1] < 1 - 1e-6:
                    f = f.copy()
                    f[:2] = np.mod(f[:2], 1.0)
                    pts.append(f)
                    new_els.append(els[i])
    frac = np.array(pts, float)
    if len(frac) != len(els) * ncell:
        raise SurfaceError("the in-plane supercell went wrong (internal)")
    # order: by layer from the bottom, then in-plane
    fcart = frac @ newcell
    idx, heights = _layers(fcart[:, 2])
    order = sorted(range(len(frac)), key=lambda i: (idx[i], round(frac[i, 1], 6), round(frac[i, 0], 6)))
    frac, new_els = frac[order], [new_els[i] for i in order]
    fcart = frac @ newcell
    idx, heights = _layers(fcart[:, 2])
    n_layers = len(heights)
    # species: the bulk's labels (one per element here: Fe1 / Fe2 of a magnetic bulk become one species)
    species_in = E._species_dict(host)
    by_el = {}
    for lab, entry in species_in.items():
        by_el.setdefault(Q.element_of(lab), (lab, entry))
    species = {by_el[e][0]: copy.deepcopy(by_el[e][1]) for e in sorted(set(new_els))}
    notes = []
    if len(species_in) > len(species):
        notes.append("the bulk's species of one element are one species in the slab (set the moments again in the "
                     "Magnetism tab if they differ)")
    final = [[by_el[e][0]] + [round(float(x), 10) for x in f] for e, f in zip(new_els, frac)]
    fixed, fixed_l, fix = _fixed_atoms(idx, n_layers, fix if relax not in (None, False) else "none", fixed_layers)
    sym_faces = bool(t["symmetric"])
    one_face = relax not in (None, False) and fix == "bottom" and fixed_l
    want_dip = (not sym_faces or bool(one_face)) if dipole is None else bool(dipole)
    if want_dip:                     # the slab a little lower: room for the sawtooth in the vacuum above it
        frac[:, 2] -= (DIPOLE_REGION + 1.0) / 2 / newcell[2, 2]
        final = [[a[0]] + [round(float(x), 10) for x in f] for a, f in zip(final, frac)]
        fcart = frac @ newcell
        _, heights = _layers(fcart[:, 2])
    zb, zt = float(fcart[:, 2].min()), float(fcart[:, 2].max())
    dip = _dipole(float(newcell[2, 2]), zb, zt) if want_dip else None
    # the recipe
    out = copy.deepcopy({k: v for k, v in host.items() if k not in ("relax", "dos", "defect", "surface")})
    out["species"] = species
    D._keep_hubbard(out, species)
    out["structure"] = {"lattice": {"ibrav": 0, "vectors": np.round(newcell, 10).tolist()}, "positions": "crystal",
                        "atoms": final}
    metal = set(new_els) <= D.METALS
    hcell = np.asarray(Q.cell_vectors(norm["structure"]["lattice"]), float)
    spacing = _bulk_spacing(norm, hcell)
    path = _path_2d(newcell[0], newcell[1])
    _run_settings(out, final, species, library, [], notes, metal, spacing, newcell, path)
    _apply_dipole(out, dip)
    if relax not in (None, False):
        rel = {} if relax is True else {k: v for k, v in dict(relax).items() if k != "fixed"}
        if fixed:
            rel["fixed"] = fixed
        out["relax"] = rel or True
    # the oriented bulk cell in the slab's frame, with the same in-plane supercell (the surface energy's reference)
    ouc = gen.oriented_unit_cell
    olat = np.asarray(ouc.lattice.matrix, float)
    slat = np.asarray(o.lattice.matrix, float)
    Rb = _rotation(olat[:2], (slat[:2] @ R.T))
    bc = np.array([A, B, Rb @ olat[2]])
    if bc[2, 2] < 0:
        bc[2] = -bc[2]
    bcart = np.asarray(ouc.cart_coords, float) @ Rb.T
    bels = [s.specie.symbol for s in ouc]
    bcell = np.array([A2, B2, bc[2]])
    binv = np.linalg.inv(bcell)
    bpts, bel2 = [], []
    for i, p in enumerate(bcart):
        for u in range(-span, span + 1):
            for v in range(-span, span + 1):
                for w in (-1, 0, 1):
                    f = (p + u * A + v * B + w * bc[2]) @ binv
                    if all(-1e-6 <= x < 1 - 1e-6 for x in f):
                        bpts.append(np.mod(f, 1.0))
                        bel2.append(bels[i])
    if len(bpts) != len(bels) * ncell:
        raise SurfaceError("the oriented bulk cell went wrong (internal)")
    area = _area(A2, B2)
    image = float(newcell[2, 2] - (zt - zb))
    hkl_s = "".join(str(x) if x >= 0 else f"-{-x}" for x in hkl)
    sc_label = "1x1" if ncell == 1 and np.array_equal(M2, np.eye(2)) else \
        (f"{M2[0, 0]}x{M2[1, 1]}" if M2[0, 1] == 0 and M2[1, 0] == 0 else f"{M2.tolist()}")
    host_name = norm["name"]
    label = f"({hkl_s}) {sc_label}"
    out["name"] = name or f"{host_name} {label} slab ({n_layers} layers, {len(final)} atoms)"
    out["description"] = (f"The ({' '.join(map(str, hkl))}) surface of {host_name}: {n_layers} atomic layers "
                          f"({t['top']} on top, {t['bottom']} at the bottom), {sc_label} in the plane, "
                          f"{vacuum:g} Angstrom of vacuum, made by the surface builder.")[:2000]
    layer_atoms = [[i + 1 for i in range(len(final)) if idx[i] == k] for k in range(n_layers)]
    info = {"kind": "slab", "label": label, "host": host_name, "miller": list(hkl), "miller_primitive": list(hp),
            "termination": int(termination), "shift": t["shift"], "symmetric": sym_faces,
            "stoichiometric": t["stoichiometric"], "polar": t["polar"], "top": t["top"], "bottom": t["bottom"],
            "supercell": M2.tolist(), "cells": ncell, "layers": n_layers, "layer_z_A": [round(z, 4) for z in heights],
            "layer_atoms": layer_atoms, "top_layer": layer_atoms[-1], "bottom_layer": layer_atoms[0],
            "fixed_layers": [k + 1 for k in fixed_l], "fix": fix, "area_A2": round(area, 5),
            "vacuum_A": round(image, 4), "thickness_A": round(zt - zb, 4),
            "slab_z": [round(zb / newcell[2, 2], 6), round(zt / newcell[2, 2], 6)], "dipole": dip,
            "units": int(round(len(final) / max(1, len(bels) * ncell))) if len(final) % max(1, len(bels) * ncell) == 0
            else None,
            "bulk_cell": {"vectors": np.round(bcell, 8).tolist(),
                          "atoms": [[e] + [round(float(x), 8) for x in f] for e, f in zip(bel2, bpts)]},
            "atoms_total": len(final), "adsorbates": []}
    hp_ = _host_plain(host)
    if hp_ is not None:
        info["host_recipe"] = hp_
    out["surface"] = info
    nk = out["scf"]["kmesh"]
    notes = [f"({' '.join(map(str, hkl))}) slab: {n_layers} atomic layers, {len(final)} atoms, {sc_label} in the "
             f"plane ({area:.2f} Angstrom^2), {image:.1f} Angstrom of vacuum; {t['top']} on top, {t['bottom']} at "
             f"the bottom" + ("" if sym_faces else " (the two faces differ)"),
             f"SCF k-mesh {' x '.join(map(str, nk))} (the bulk's spacing; 1 along the normal)"] + notes
    if not t["stoichiometric"]:
        notes.append("not stoichiometric (the faces made alike): its surface energy needs chemical potentials")
    if t["polar"]:
        notes.append("polar: a dipole across the slab - its faces may reconstruct or need passivation; the dipole "
                     "correction removes the artificial field in the vacuum")
    if out.get("relax"):
        notes.append("the atoms are relaxed first (pw.x relax, the cell fixed)" +
                     (f"; layers {', '.join(map(str, info['fixed_layers']))} held fixed (bulk-like)" if fixed else ""))
    if dip:
        notes.append(f"dipole correction (tefield, dipfield; edir 3, emaxpos {dip['emaxpos']:.3f}, eopreg "
                     f"{dip['eopreg']:.3f}): the two sides of the slab have their own vacuum level")
    return out, notes, info


def _surface_info(recipe: dict) -> dict:
    r = Q.load_recipe(recipe)
    info = r.get("surface") if isinstance(r.get("surface"), dict) else None
    if not info:
        raise SurfaceError("not a slab: make one in the Surfaces tab first")
    return info


def make_bulk_reference(slab_recipe: dict, *, library=None, name: Optional[str] = None) -> tuple:
    """(the oriented bulk recipe, notes, its description): the bulk cell of a slab (its in-plane supercell, one
    oriented bulk cell along the normal) with the slab's cutoffs, smearing and in-plane k-mesh (the k-mesh along
    the normal from the slab's spacing) - the reference of the surface energy. Not relaxed."""
    slab = Q.load_recipe(slab_recipe)
    info = _surface_info(slab)
    if info.get("kind") != "slab":
        raise SurfaceError("the bulk reference is made from a clean slab")
    bc = info["bulk_cell"]
    cell = np.asarray(bc["vectors"], float)
    n_s, _ = Q.normalize(slab)
    out = copy.deepcopy({k: v for k, v in slab.items() if k not in ("relax", "extra", "surface", "dos")})
    labels = {Q.element_of(lab): lab for lab in E._species_dict(slab)}
    out["structure"] = {"lattice": {"ibrav": 0, "vectors": cell.tolist()}, "positions": "crystal",
                        "atoms": [[labels.get(a[0], a[0])] + list(a[1:]) for a in bc["atoms"]]}
    ex = copy.deepcopy(slab.get("extra") or {})
    for k in ("tefield", "dipfield"):
        (ex.get("control") or {}).pop(k, None)
    for k in ("edir", "emaxpos", "eopreg", "eamp"):
        (ex.get("system") or {}).pop(k, None)
    ex = {k: v for k, v in ex.items() if v}
    if ex:
        out["extra"] = ex
    km = list(n_s["scf"]["kmesh"] or [1, 1, 1])
    scell = np.asarray(Q.cell_vectors(n_s["structure"]["lattice"]), float)
    b = Q.reciprocal_vectors(scell)
    spacing = max(np.linalg.norm(b[i]) / int(km[i]) for i in range(2))
    bz = Q.reciprocal_vectors(cell)
    kz = max(1, int(math.ceil(np.linalg.norm(bz[2]) / spacing - 1e-9)))
    out["scf"] = dict(out.get("scf") or {}, kmesh=[int(km[0]), int(km[1]), kz])
    pts = [[0, 0, 0, 8, "G"], [0, 0, 0.5, 1, "Z"]]
    out["bands"] = dict(out.get("bands") or {}, path={"units": "crystal_b", "points": pts})
    out["name"] = name or f"{info['host']} {info['label']}: oriented bulk ({len(bc['atoms'])} atoms)"
    out["description"] = (f"The bulk of {info['host']} in the cell of its ({' '.join(map(str, info['miller']))}) "
                          "slab: the reference of the surface energy, made by the surface builder.")
    rinfo = {"kind": "bulk", "label": info["label"], "host": info["host"], "miller": info["miller"],
             "supercell": info["supercell"], "cells": info["cells"], "area_A2": info["area_A2"],
             "atoms_total": len(bc["atoms"])}
    out["surface"] = rinfo
    notes = [f"oriented bulk: {len(bc['atoms'])} atoms, the slab's in-plane cell; k-mesh "
             f"{' x '.join(map(str, out['scf']['kmesh']))} (the slab's in the plane)"]
    return out, notes, rinfo


# ================================================================================================ adsorption sites
def _cov_radius(el: str) -> float:
    try:
        from pymatgen.analysis.molecule_structure_comparator import CovalentRadius
        return float(CovalentRadius.radius[el])
    except Exception:  # noqa: BLE001
        from pymatgen.core import Element
        return float(Element(el).atomic_radius or 1.0)


def _top_atoms(norm, info) -> tuple:
    cell, frac = E._cell_and_frac(norm)
    cart = np.asarray(frac, float) @ cell
    top = [i - 1 for i in info["top_layer"]]
    return np.asarray(cell, float), cart, top


def _xy_dist(cell, p, q) -> float:
    """In-plane distance (Angstrom) of two points, over the in-plane periodic images."""
    d = np.asarray(q, float)[:2] - np.asarray(p, float)[:2]
    best = None
    for u in (-1, 0, 1):
        for v in (-1, 0, 1):
            dd = d + u * cell[0, :2] + v * cell[1, :2]
            x = float(np.hypot(*dd))
            best = x if best is None or x < best else best
    return best


def adsorption_sites(slab_recipe: dict, height: Optional[float] = None) -> dict:
    """{"sites": [{id, kind (ontop | bridge | fcc | hcp | hollow), frac (slab cell; the height above the top layer
    with ``height`` or the covalent radii), xy_A, neighbours: top-layer atoms around it, below: the layer of the atom
    under a hollow}], "top_layer", "area_A2"} of a clean slab's top face."""
    from pymatgen.analysis.adsorption import AdsorbateSiteFinder
    from pymatgen.core import Lattice, Structure
    r = Q.load_recipe(slab_recipe)
    info = _surface_info(r)
    if info.get("kind") != "slab":
        raise SurfaceError("adsorption sites are found on a clean slab")
    norm = E._norm(r)
    cell, cart, top = _top_atoms(norm, info)
    els = [Q.element_of(a["species"]) for a in norm["structure"]["atoms"]]
    st = Structure(Lattice(cell), els, cart, coords_are_cartesian=True)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        asf = AdsorbateSiteFinder(st, mi_vec=[0, 0, 1], height=0.9)
        found = asf.find_adsorption_sites(distance=0.0, symm_reduce=0.01, near_reduce=0.01,
                                          positions=["ontop", "bridge", "hollow"])
    ztop = float(np.mean(cart[top, 2]))
    layer_atoms = [[i - 1 for i in L] for L in info["layer_atoms"]]
    out = []
    for kind in ("ontop", "bridge", "hollow"):
        for p in found.get(kind, []):
            p = np.asarray(p, float)
            dists = sorted((_xy_dist(cell, cart[i], p), i) for i in top)
            dmin = dists[0][0]
            near = [i for d, i in dists if d < dmin + 0.25]
            k = kind
            below = None
            if kind == "hollow":
                k = "hollow"
                for depth in (2, 3):
                    if len(layer_atoms) >= depth:
                        if any(_xy_dist(cell, cart[i], p) < 0.6 for i in layer_atoms[-depth]):
                            below = depth
                            break
                if len(near) == 3:
                    k = "hcp" if below == 2 else ("fcc" if below == 3 else "hollow")
            sub_el = els[near[0]]
            out.append({"kind": k, "xy": p[:2], "dxy": dmin, "near": near, "below": below, "element": sub_el,
                        "coordination": len(near)})
    sites = []
    count = {}
    for s in out:
        count[s["kind"]] = count.get(s["kind"], 0) + 1
        sid = f"{s['kind']}-{count[s['kind']]}"
        h = height
        if h is None:
            h = _site_height("O", s["element"], s["dxy"])
        f = np.array([s["xy"][0], s["xy"][1], ztop + h]) @ np.linalg.inv(cell)
        f[:2] = np.mod(f[:2], 1.0)
        sites.append({"id": sid, "kind": s["kind"], "frac": [round(float(x), 6) for x in f],
                      "xy_A": [round(float(x), 4) for x in s["xy"]], "height_A": round(float(h), 3),
                      "coordination": s["coordination"], "neighbours": [i + 1 for i in s["near"]],
                      "nearest_A": round(float(s["dxy"]), 4), "below_layer": s["below"],
                      "surface_element": s["element"]})
    return {"sites": sites, "top_layer": info["top_layer"], "top_z_A": round(ztop, 4), "area_A2": info["area_A2"],
            "top_atoms": len(top)}


def _site_height(ads_el: str, surf_el: str, dxy: float) -> float:
    """The height above the top layer at which the binding atom is at the sum of the covalent radii from the
    nearest surface atoms (at least 0.8 Angstrom)."""
    bond = _cov_radius(ads_el) + _cov_radius(surf_el)
    return max(0.8, math.sqrt(max(bond ** 2 - dxy ** 2, 0.0)))


def _adsorbate_atoms(species: str) -> tuple:
    """([(element, dx, dy, dz)], name) of an adsorbate: a molecule of MOLECULES or one atom."""
    s = str(species).strip()
    if s in MOLECULES:
        return [tuple(a) for a in MOLECULES[s][0]], s
    el = s.capitalize()
    if el in Q.ATOMIC_MASS:
        return [(el, 0.0, 0.0, 0.0)], el
    raise SurfaceError(f"adsorbate {species!r}: a chemical element or one of {', '.join(MOLECULES)}")


def make_adsorbate(slab_recipe: dict, adsorbates: list, *, library=None, relax=True, name: Optional[str] = None,
                   max_atoms: int = MAX_SLAB_ATOMS) -> tuple:
    """(the slab with adsorbates, notes, its description). ``adsorbates``: [{species: element or molecule, site: an
    id of adsorption_sites, or position: [x, y] fractional in the plane, height: Angstrom above the top layer
    (default from the covalent radii)}] on the top face of a clean slab (made by make_slab). The dipole correction
    is switched on; the slab's fixed layers stay fixed; the adsorbates and the free layers relax."""
    slab = Q.load_recipe(slab_recipe)
    info = _surface_info(slab)
    if info.get("kind") != "slab":
        raise SurfaceError("adsorbates go on a clean slab (made in the Surfaces tab)")
    if not adsorbates or not isinstance(adsorbates, list):
        raise SurfaceError("give at least one adsorbate: {species, site | position, height}")
    if len(adsorbates) > 8:
        raise SurfaceError("at most 8 adsorbates in one recipe")
    norm = E._norm(slab)
    cell, cart, top = _top_atoms(norm, info)
    ztop = float(np.mean(cart[top, 2]))
    sites = {s["id"]: s for s in adsorption_sites(slab)["sites"]}
    atoms = [list(a) for a in slab["structure"]["atoms"]] if slab["structure"].get("positions") == "crystal" else None
    if atoms is None:
        frac = cart @ np.linalg.inv(cell)
        atoms = [[a["species"]] + [round(float(x), 10) for x in f] for a, f in zip(norm["structure"]["atoms"], frac)]
    n0 = len(atoms)
    added, placed, desc = [], [], []
    inv = np.linalg.inv(cell)
    for k, ad in enumerate(adsorbates):
        if not isinstance(ad, dict):
            raise SurfaceError(f"adsorbate {k + 1}: {{species, site | position, height}}")
        parts, sp = _adsorbate_atoms(ad.get("species") or "")
        if ad.get("site") is not None:
            s = sites.get(str(ad["site"]))
            if s is None:
                raise SurfaceError(f"adsorbate {k + 1}: no site {ad['site']!r} (sites: {', '.join(sites)})")
            xy = np.array(s["xy_A"], float)
            kind, dxy, sub = s["kind"], s["nearest_A"], s["surface_element"]
        elif ad.get("position") is not None:
            pos = ad["position"]
            if not isinstance(pos, (list, tuple)) or len(pos) < 2:
                raise SurfaceError(f"adsorbate {k + 1}: position [x, y] (fractional, in the plane)")
            xy = (np.array([float(pos[0]), float(pos[1]), 0.0]) @ cell)[:2]
            ds = sorted((_xy_dist(cell, cart[i], np.r_[xy, 0]), i) for i in top)
            kind, dxy, sub = "position", ds[0][0], Q.element_of(atoms[ds[0][1]][0])
        else:
            raise SurfaceError(f"adsorbate {k + 1}: choose its site or position")
        h = ad.get("height")
        h = _site_height(parts[0][0], sub, dxy) if h is None else float(h)
        if not 0.5 <= h <= 5.0:
            raise SurfaceError(f"adsorbate {k + 1}: the height is 0.5 ... 5 Angstrom")
        base = np.array([xy[0], xy[1], ztop + h])
        mine = []
        for el, dx, dy, dz in parts:
            p = base + np.array([dx, dy, dz], float)
            f = p @ inv
            f[:2] = np.mod(f[:2], 1.0)
            if p[2] > cell[2, 2] - DIPOLE_REGION - 2.0:
                raise SurfaceError(f"adsorbate {k + 1}: too high for the vacuum (more vacuum)")
            atoms.append([el] + [round(float(x), 10) for x in f])
            mine.append(len(atoms))
            placed.append(p)
        added.append({"species": sp, "site": ad.get("site"), "kind": kind, "height_A": round(h, 3),
                      "atoms": mine, "xy_A": [round(float(x), 4) for x in xy]})
        desc.append(f"{sp}@{kind}")
    # no two atoms too close
    for i in range(n0, len(atoms)):
        d = Q.image_distances(cell, np.asarray([a[1:] for a in atoms], float), atoms[i][1:])
        d[i] = np.inf
        j = int(np.argmin(d))
        if d[j] < 0.7:
            raise SurfaceError(f"atom {i + 1} ({atoms[i][0]}) is {d[j]:.2f} Angstrom from atom {j + 1}: too close")
    out = copy.deepcopy(slab)
    species = E._species_dict(out)
    new_files, notes = [], []
    for el in sorted({a[0] for a in atoms[n0:]} - set(species)):
        entry, f, note = D._species_for(out, el, library)
        species[el] = entry
        if f:
            new_files.append(f)
        notes.append(note)
    out["species"] = species
    out["structure"] = {"lattice": out["structure"]["lattice"], "positions": "crystal", "atoms": atoms}
    path = (out.get("bands") or {}).get("path", {}).get("points")
    km = list((out.get("scf") or {}).get("kmesh") or [1, 1, 1])
    occ = copy.deepcopy(out.get("occupations"))
    D._settings(out, atoms, species, library, new_files, notes, metal=True)
    out["occupations"] = occ
    out["scf"] = dict(out.get("scf") or {}, kmesh=km)
    if path:
        out["bands"] = dict(out.get("bands") or {}, path={"units": "crystal_b", "points": path})
    zb = float(min(c[2] for c in np.asarray([a[1:] for a in atoms], float) @ cell))
    zt = float(max(c[2] for c in np.asarray([a[1:] for a in atoms], float) @ cell))
    dip = _dipole(float(cell[2, 2]), zb, zt)
    _apply_dipole(out, dip)
    if relax not in (None, False):
        rel = {} if relax is True else {k: v for k, v in dict(relax).items() if k != "fixed"}
        fixed = list((slab.get("relax") or {}).get("fixed") or []) if isinstance(slab.get("relax"), dict) else []
        if not fixed and info.get("fixed_layers"):
            fixed = [i for L in info["fixed_layers"] for i in info["layer_atoms"][L - 1]]
        if fixed:
            rel["fixed"] = fixed
        out["relax"] = rel or True
    else:
        out.pop("relax", None)
    top_n = len(info["top_layer"])
    n_ads = len(added)
    label = "+".join(desc)
    clean = {k: info[k] for k in ("label", "host", "miller", "supercell", "cells", "layers", "termination",
                                  "area_A2", "atoms_total")}
    ainfo = dict(info, kind="adsorbate", adsorbates=added, dipole=dip, coverage_ML=round(n_ads / top_n, 4),
                 adsorbate_label=label, clean=clean, atoms_total=len(atoms), slab_atoms=n0)
    ainfo.pop("bulk_cell", None)
    out["surface"] = ainfo
    out["name"] = name or f"{info['host']} {info['label']}: {label} ({len(atoms)} atoms)"
    out["description"] = (f"{label} on the {info['label']} surface of {info['host']} ({n_ads} on {top_n} top-layer "
                          f"atoms: {n_ads / top_n:.2f} monolayer), made by the surface builder.")[:2000]
    notes = [f"{label}: {n_ads} adsorbate(s) on {top_n} top-layer atoms ({n_ads / top_n:.2f} ML), {len(atoms)} atoms",
             f"dipole correction (tefield, dipfield; emaxpos {dip['emaxpos']:.3f})"] + notes
    if out.get("relax"):
        notes.append("relaxed first (the adsorbates and the free layers; the slab's fixed layers stay)")
    return out, notes, ainfo


def clean_reference_for(adsorbate_recipe: dict, *, library=None) -> tuple:
    """(the clean slab with the run settings of an adsorbate recipe, notes, its description): the same slab (its
    positions as made), cutoffs, k-mesh, smearing, dipole correction and fixed layers - the reference of the
    adsorption energy."""
    ad = Q.load_recipe(adsorbate_recipe)
    info = _surface_info(ad)
    if info.get("kind") != "adsorbate":
        raise SurfaceError("the clean reference is made from a slab with adsorbates")
    n0 = int(info["slab_atoms"])
    out = copy.deepcopy(ad)
    atoms = [list(a) for a in ad["structure"]["atoms"]][:n0]
    out["structure"] = {"lattice": ad["structure"]["lattice"], "positions": ad["structure"].get("positions",
                                                                                               "crystal"),
                        "atoms": atoms}
    species = E._species_dict(out)
    present = {a[0] for a in atoms}
    out["species"] = {k: v for k, v in species.items() if k in present}
    D._keep_hubbard(out, out["species"])
    bands = dict(out.get("bands") or {})
    bands["nbnd"] = "auto"
    out["bands"] = bands
    if library is not None:
        sp_notes: list = []
        km = list(out["scf"]["kmesh"])
        path = bands.get("path")
        occ = copy.deepcopy(out.get("occupations"))
        cut = copy.deepcopy(out.get("cutoffs"))
        D._settings(out, atoms, out["species"], library, [], sp_notes, metal=True)
        out["occupations"], out["cutoffs"] = occ, cut
        out["scf"] = dict(out["scf"], kmesh=km)
        if path:
            out["bands"] = dict(out["bands"], path=path)
    cinfo = {k: v for k, v in info.items() if k not in ("adsorbates", "adsorbate_label", "coverage_ML", "clean",
                                                         "slab_atoms")}
    cinfo.update(kind="slab", reference=True, atoms_total=n0, adsorbates=[])
    out["surface"] = cinfo
    out["name"] = f"{info['host']} {info['label']}: clean slab ({n0} atoms, the adsorbate run's settings)"
    out["description"] = (f"The clean {info['label']} slab of {info['host']} with the settings of "
                          f"{ad.get('name') or 'its adsorbate run'}: the reference of the adsorption energy.")
    return out, [f"clean slab: {n0} atoms, the settings of the adsorbate run (cutoffs, k-mesh, dipole correction)"], \
        cinfo


def molecule_reference(species: str, *, library=None, like: Optional[dict] = None) -> tuple:
    """(the recipe of a molecule in a box, notes): a molecule of MOLECULES (single elements: the element reference
    of prayoga_dft.qe_formation, e.g. 1/2 O2), relaxed, at Gamma, with the cutoffs and pseudopotentials of ``like``."""
    import prayoga_dft.qe_formation as F
    s = str(species).strip()
    if s not in MOLECULES:
        el = s.capitalize()
        if el in Q.ATOMIC_MASS:
            return F.element_reference(el, library=library, like=like)
        raise SurfaceError(f"{species!r}: a chemical element or one of {', '.join(MOLECULES)}")
    parts, moment = MOLECULES[s]
    L = MOLECULE_BOX
    cen = np.array([0.5, 0.5, 0.5]) * L
    com = np.mean([[a[1], a[2], a[3]] for a in parts], axis=0)
    atoms = [[a[0]] + [round(float(x), 8) for x in ((np.array(a[1:], float) - com + cen) / L)] for a in parts]
    els = sorted({a[0] for a in parts})
    like_n = Q.normalize(Q.load_recipe(like))[0] if like is not None else None
    species_d, files = {}, []
    for el in els:
        same = [sp for sp in (like_n or {}).get("species", []) if sp["element"] == el] if like_n else []
        if same:
            species_d[el] = {"pseudo": same[0]["pseudo"]}
            files.append(same[0]["pseudo"])
        elif library is not None:
            sug = library.suggest([el], "none").get(el)
            species_d[el] = {"pseudo": sug.file if sug is not None else None}
            if sug is not None:
                files.append(sug.file)
        else:
            species_d[el] = {"pseudo": None}
    if like_n is not None:
        cut = like_n["cutoffs"]
        cutoffs = {"ecutwfc": cut["ecutwfc"], "ecutrho": cut["ecutrho"] or 4 * cut["ecutwfc"]}
    else:
        ew, er = library.cutoffs_for(files) if library is not None and files else (50, 400)
        cutoffs = {"ecutwfc": math.ceil(ew or 50), "ecutrho": math.ceil(er or 400)}
    recipe = {"format": Q.FORMAT, "version": Q.VERSION, "name": f"{s} molecule (gas-phase reference)",
              "description": f"{s} in a {L:g} Angstrom box: the gas-phase reference of an adsorption energy, made by "
                             "the surface builder.",
              "structure": {"lattice": {"ibrav": 0, "vectors": [[L, 0, 0], [0, L, 0], [0, 0, L]]},
                            "positions": "crystal", "atoms": atoms},
              "species": species_d, "spin": "collinear" if moment else "none", "cutoffs": cutoffs,
              "occupations": {"kind": "smearing", "smearing": "gaussian", "degauss": 0.005},
              "scf": {"kmesh": [1, 1, 1]},
              "bands": {"nbnd": "auto", "path": {"units": "crystal_b",
                                                 "points": [[0, 0, 0, 2, "G"], [0.5, 0, 0, 1, "X"]]}},
              "relax": {}}
    if like_n is not None and like_n.get("protocol"):
        recipe["protocol"] = dict(like_n["protocol"])
    notes = [f"{s}: in a {L:g} Angstrom box, Gamma only, relaxed"]
    if moment:
        for v in recipe["species"].values():
            v["starting_magnetization"] = 0.3
        recipe["extra"] = {"system": {"tot_magnetization": float(moment)}}
        notes.append(f"{s}: spin-polarised, total moment {moment} Bohr magneton(s)")
    recipe["surface"] = {"kind": "molecule", "species": s, "label": s}
    return recipe, notes


# ================================================================================================ results
def read_cube(text: str) -> tuple:
    """(values (n1, n2, n3) as written, cell 3 x 3 Angstrom, atoms count) of a Gaussian cube file (pp.x
    output_format 6: Bohr units, the third index fastest)."""
    lines = text.splitlines()
    nat = int(lines[2].split()[0])
    grid, vecs = [], []
    for k in range(3):
        p = lines[3 + k].split()
        grid.append(int(p[0]))
        vecs.append([float(x) for x in p[1:4]])
    unit = BOHR_A if grid[0] > 0 else 1.0
    grid = [abs(g) for g in grid]
    cell = np.array([np.array(v) * g * unit for v, g in zip(vecs, grid)])
    start = 6 + abs(nat)
    data = np.array(" ".join(lines[start:]).split(), float)
    n = grid[0] * grid[1] * grid[2]
    if data.size < n:
        raise SurfaceError(f"the cube file has {data.size} values, its grid {n}")
    return data[:n].reshape(grid), cell, abs(nat)


def potential_profile(cube_text: str, *, unit_eV: float = RY_EV) -> dict:
    """The planar average along the third lattice vector of the potential in a cube file (pp.x plot_num 11: the bare
    plus Hartree potential in Ry): {"z_A", "v_eV", "c_A"}."""
    vals, cell, _ = read_cube(cube_text)
    avg = vals.mean(axis=(0, 1)) * unit_eV
    c = float(np.linalg.norm(cell[2]))
    z = np.arange(len(avg)) * c / len(avg)
    return {"z_A": z, "v_eV": avg, "c_A": c}


def _plateau(z, v, lo, hi) -> Optional[dict]:
    m = (z >= lo) & (z <= hi)
    if m.sum() < 2:
        return None
    w = v[m]
    return {"level_eV": float(w.mean()), "spread_eV": float(w.max() - w.min()), "from_A": float(lo),
            "to_A": float(hi), "points": int(m.sum())}


def work_function(profile: dict, fermi_eV: float, slab_z: list, dipole: Optional[dict] = None) -> dict:
    """The vacuum levels above and below a slab (the planar average's plateaus, VACUUM_MARGIN from the outermost
    atoms and 1 Angstrom from the dipole correction's sawtooth) and the work functions (vacuum level - Fermi
    energy). ``slab_z``: the slab's bottom and top (fractional); ``dipole``: the recipe's (emaxpos, eopreg)."""
    z = np.asarray(profile["z_A"], float)
    v = np.asarray(profile["v_eV"], float)
    c = float(profile["c_A"])
    zb, zt = float(slab_z[0]) * c, float(slab_z[1]) * c
    warn = []
    if dipole:
        # the sawtooth sits at the top of the cell, above the slab: the vacuum above runs up to it, the vacuum
        # below starts after it (across the cell's boundary)
        s0 = float(dipole["emaxpos"]) * c
        s1 = (float(dipole["emaxpos"]) + float(dipole["eopreg"])) * c
        top = _plateau(z, v, zt + VACUUM_MARGIN, s0 - 1.0)
        bot = _plateau(z, v, max(0.0, s1 + 1.0 - c), zb - VACUUM_MARGIN)
    else:
        # the vacuum's middle region on both sides (the cell is periodic: the vacuum wraps around)
        gap = c - (zt - zb)
        top = _plateau(z, v, zt + VACUUM_MARGIN, min(c, zt + gap - VACUUM_MARGIN))
        bot = _plateau(z, v, max(0.0, zb - gap + VACUUM_MARGIN), zb - VACUUM_MARGIN)
        if top is None and bot is not None:
            top = bot
        if bot is None and top is not None:
            bot = top
    if top is None or bot is None:
        raise SurfaceError("no vacuum plateau to read the vacuum level from: more vacuum")
    for side, p in (("above", top), ("below", bot)):
        if p["spread_eV"] > FLAT_TOL:
            warn.append(f"the potential {side} the slab varies by {p['spread_eV']:.3f} eV over "
                        f"{p['to_A'] - p['from_A']:.1f} Angstrom: the vacuum level is not converged (more vacuum)")
    out = {"fermi_eV": round(float(fermi_eV), 5),
           "vacuum_top_eV": round(top["level_eV"], 5), "vacuum_bottom_eV": round(bot["level_eV"], 5),
           "work_function_top_eV": round(top["level_eV"] - fermi_eV, 4),
           "work_function_bottom_eV": round(bot["level_eV"] - fermi_eV, 4),
           "plateaus": {"top": top, "bottom": bot}, "dipole_correction": bool(dipole), "warnings": warn}
    out["work_function_eV"] = out["work_function_top_eV"]
    out["step_eV"] = round(top["level_eV"] - bot["level_eV"], 4)
    return out


def profile_summary(profile: dict, max_points: int = 600) -> dict:
    """The planar average for the page (at most ``max_points`` points)."""
    z = np.asarray(profile["z_A"], float)
    v = np.asarray(profile["v_eV"], float)
    step = max(1, int(math.ceil(len(z) / max_points)))
    return {"z_A": [round(float(x), 4) for x in z[::step]], "v_eV": [round(float(x), 4) for x in v[::step]],
            "c_A": round(float(profile["c_A"]), 5), "points": int(len(z))}


def surface_energy(slab: dict, bulk: dict) -> dict:
    """The surface energy of a stoichiometric slab: ``slab`` {energy_eV, composition, area_A2, relaxed (only the top
    face relaxed: the bottom held fixed), energy_change_eV (the relaxation's), both_relaxed}; ``bulk`` {energy_eV,
    composition} of the oriented bulk reference. Returns gamma (eV / Angstrom^2 and J / m^2) of the unrelaxed faces
    and of the relaxed one(s)."""
    sc, bc = dict(slab["composition"]), dict(bulk["composition"])
    if set(sc) != set(bc):
        raise SurfaceError("the slab and the bulk reference have different elements")
    ratios = {el: sc[el] / bc[el] for el in sc}
    n = next(iter(ratios.values()))
    if any(abs(r - n) > 1e-6 for r in ratios.values()):
        raise SurfaceError("the slab is not stoichiometric: its surface energy needs chemical potentials")
    A = float(slab["area_A2"])
    e_bulk = n * float(bulk["energy_eV"])
    e = float(slab["energy_eV"])
    de = float(slab.get("energy_change_eV") or 0.0)
    e0 = e - de                                    # before the relaxation
    g0 = (e0 - e_bulk) / (2 * A)
    out = {"bulk_units": round(n, 6), "area_A2": A, "unrelaxed_eV_A2": round(g0, 6),
           "unrelaxed_J_m2": round(g0 * J_PER_M2, 4), "relaxation_eV": round(de, 6)}
    if slab.get("both_relaxed"):
        g = (e - e_bulk) / (2 * A)
        out.update(relaxed_eV_A2=round(g, 6), relaxed_J_m2=round(g * J_PER_M2, 4), faces="both relaxed")
    elif abs(de) > 0:
        g = g0 + de / A                            # the relaxed top face; the fixed bottom face stays unrelaxed
        out.update(relaxed_eV_A2=round(g, 6), relaxed_J_m2=round(g * J_PER_M2, 4), faces="top relaxed")
    else:
        out.update(relaxed_eV_A2=round(g0, 6), relaxed_J_m2=round(g0 * J_PER_M2, 4), faces="not relaxed")
    return out


def adsorption_energy(system: dict, clean: dict, adsorbates: list, refs: dict) -> dict:
    """The adsorption energy per adsorbate: (E(slab + adsorbates) - E(clean) - sum of the references) / n.
    ``system`` / ``clean`` {energy_eV, composition}; ``adsorbates``: the species of each (the surface field's);
    ``refs``: {species: energy of one (a molecule's run, or an element's energy per atom)}."""
    from collections import Counter
    need = Counter(adsorbates)
    diff = Counter(system["composition"])
    diff.subtract(Counter(clean["composition"]))
    diff = {k: v for k, v in diff.items() if v}
    want = Counter()
    for sp, k in need.items():
        parts, _ = _adsorbate_atoms(sp)
        for a in parts:
            want[a[0]] += k
    if dict(want) != diff:
        raise SurfaceError(f"the runs differ by {diff}, the adsorbates by {dict(want)}")
    missing = [sp for sp in need if sp not in refs]
    if missing:
        raise SurfaceError(f"no reference for {', '.join(missing)}")
    e_ref = sum(refs[sp] * k for sp, k in need.items())
    n = sum(need.values())
    e = (float(system["energy_eV"]) - float(clean["energy_eV"]) - e_ref) / n
    return {"adsorption_eV": round(e, 5), "adsorbates": n, "references": {k: round(float(v), 6) for k, v in refs.items()},
            "total_eV": round(e * n, 5)}
