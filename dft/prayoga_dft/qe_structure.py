# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Structure files -> Quantum ESPRESSO recipes (the DFT module's "Structure file" source; docs/QE_RECIPES.md).

    recipe, info = recipe_from_structure(text, "Si.cif", library=lib)            # standard primitive cell
    recipe, info = recipe_from_structure(text, "POSCAR", cell="as_given", vacuum=20.0)

1. ``read_structure`` reads a CIF, POSCAR / CONTCAR (VASP 5, with element names) or XSF file with pymatgen and refuses
   what cannot be calculated as it is: no unit cell (XYZ), partial occupancies (disorder), dummy species, atoms on top
   of each other.
2. The cell: the standard primitive cell (default; fewest atoms), the standard conventional cell, or the cell as in the
   file; optionally scaled, and for a 2D layer (one lattice direction with an empty gap) with the vacuum set.
3. The band path: the standard path through the Brillouin zone (Setyawan & Curtarolo, Comput. Mater. Sci. 49, 299
   (2010), via pymatgen's HighSymmKpath on the standard primitive cell), carried over to the chosen cell by the rotation
   between the two lattices; for a 2D layer only the in-plane part.
4. The recipe: species with the library's recommended pseudopotentials and cutoffs, smearing (safe for metals), the
   SCF k-mesh from a k-spacing (1 along the vacuum), the band count chosen by the server, the path - complete, so it
   runs without editing; the checks (prayoga_dft.qe.check_recipe) then apply as to any recipe.

pymatgen is imported inside the functions: the module itself imports with numpy only (the core's layer rule).
"""
from __future__ import annotations

import math
import os
import re
import warnings
from typing import Optional

import numpy as np

import prayoga_dft.qe as Q

FORMATS = ("cif", "poscar", "xsf")
CELLS = ("primitive", "conventional", "as_given")
SYMPREC = 0.01                     # Å: symmetry tolerance (pymatgen's default; tolerant of rounded CIF coordinates)
MIN_DISTANCE = 0.5                 # Å: closer atoms are refused (duplicates, wrong units)
PATH_POINTS = 150                  # k-points on the band path, shared out by the length of each segment
MIN_SEGMENT_POINTS = 5
VACUUM_GAP = 8.0                   # Å: an empty gap this wide along a lattice vector makes a 2D layer
GOOD_VACUUM = 15.0                 # Å: less vacuum than this is warned about
MAGNETIC = {"Cr", "Mn", "Fe", "Co", "Ni", "Gd", "Eu", "Tb", "Dy", "Nd", "Sm", "V", "Ce", "U"}


class StructureError(ValueError):
    """The file cannot be read, or its structure cannot be calculated as it is (the message says why)."""


# ================================================================================================ reading
def guess_format(filename: str, text: str) -> str:
    """'cif', 'poscar' or 'xsf' from the file name, else from the text."""
    base = os.path.basename(filename or "").lower()
    ext = os.path.splitext(base)[1]
    if ext in (".xyz", ".pdb", ".mol"):
        raise StructureError(f"{os.path.basename(filename)}: {ext[1:].upper()} files have no unit cell - use a CIF, "
                             "POSCAR or XSF file of the crystal")
    if ext == ".cif" or ext == ".mcif":
        return "cif"
    if ext == ".xsf":
        return "xsf"
    if base.startswith(("poscar", "contcar")) or ext in (".vasp", ".poscar", ".contcar"):
        return "poscar"
    head = text[:4000]
    if re.search(r"^\s*data_", head, re.M) and "_cell_length_a" in text:
        return "cif"
    if re.search(r"^\s*(PRIMVEC|CRYSTAL|SLAB|POLYMER)\b", head, re.M):
        return "xsf"
    return "poscar"


def read_structure(text: str, filename: str = "") -> tuple:
    """(pymatgen Structure, format, notes) from the text of a structure file."""
    from pymatgen.core import Element
    fmt = guess_format(filename, text)
    notes = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            if fmt == "cif":
                from pymatgen.io.cif import CifParser
                parser = CifParser.from_str(text)
                structures = parser.parse_structures(primitive=False, check_occu=False, on_error="raise")
                if not structures:
                    raise StructureError("the CIF file holds no structure")
                if len(structures) > 1:
                    notes.append(f"the file holds {len(structures)} structures: the first is used")
                st = structures[0]
            elif fmt == "xsf":
                from pymatgen.io.xcrysden import XSF
                st = XSF.from_str(text).structure
            else:
                from pymatgen.io.vasp import Poscar
                _check_poscar_names(text)
                st = Poscar.from_str(text, read_velocities=False).structure
        except StructureError:
            raise
        except Exception as exc:  # noqa: BLE001 - every reader's own errors, said plainly
            hint = {"poscar": " (a POSCAR needs the line of element names - VASP 5 format)",
                    "xsf": " (a periodic XSF file with PRIMVEC and PRIMCOORD)", "cif": ""}[fmt]
            raise StructureError(f"could not read the file as {fmt.upper()}{hint}: {type(exc).__name__}: {exc}") from None
    if len(st) == 0:
        raise StructureError("the file has no atoms")
    if not st.is_ordered:
        raise StructureError("the structure has partial occupancies (disorder): choose an ordered structure, e.g. "
                             "a supercell with the sites decided, or another entry of the database")
    try:
        st.remove_oxidation_states()
    except Exception:  # noqa: BLE001
        pass
    for site in st:
        sym = getattr(site.specie, "symbol", str(site.specie))
        if not isinstance(site.specie, Element) and Q.element_of(sym) is None:
            raise StructureError(f"{sym!r} is not a chemical element")
    if st.lattice.volume < 1.0:
        raise StructureError("the unit cell has (almost) no volume")
    _check_distances(st)
    return st, fmt, notes


def _check_poscar_names(text: str) -> None:
    """A VASP 4 POSCAR has no line of element names: pymatgen then takes them from the comment line, or silently
    makes every atom hydrogen. Only a comment that lists the elements is accepted."""
    lines = [ln.strip() for ln in text.splitlines()]
    if len(lines) < 7:
        raise StructureError("a POSCAR has a comment, the scale, three lattice vectors, element names, counts and "
                             "the positions")
    counts = lines[5].split()
    if counts and all(c.isdigit() for c in counts):                 # VASP 4: counts right after the lattice
        names = lines[0].split()[:len(counts)]
        if len(names) < len(counts) or any(Q.element_of(n) != n for n in names):
            raise StructureError("this POSCAR has no line of element names (VASP 4 format): add the element "
                                 "symbols on a line above the atom counts (VASP 5 format)")


def _check_distances(st) -> None:
    if len(st) < 2:
        return
    dm = st.distance_matrix
    np.fill_diagonal(dm, np.inf)
    i, j = np.unravel_index(int(np.argmin(dm)), dm.shape)
    if dm[i, j] < MIN_DISTANCE:
        raise StructureError(f"atoms {i + 1} ({st[i].specie}) and {j + 1} ({st[j].specie}) are only {dm[i, j]:.3f} Å "
                             "apart: duplicated atoms, or coordinates in the wrong units")


# ================================================================================================ the cell
def vacuum_axes(st, min_gap: float = VACUUM_GAP) -> list:
    return Q.vacuum_axes(np.asarray(st.lattice.matrix, float), np.asarray(st.cart_coords, float), min_gap)


def standard_cells(st) -> tuple:
    """(SpacegroupAnalyzer, standard primitive, standard conventional)."""
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sga = SpacegroupAnalyzer(st, symprec=SYMPREC)
        prim = sga.get_primitive_standard_structure(international_monoclinic=False)
        conv = sga.get_conventional_standard_structure(international_monoclinic=False)
    return sga, prim, conv


def set_vacuum(st, axis: int, length: float):
    """A copy of the 2D layer ``st`` whose lattice vector ``axis`` is ``length`` Å long, the layer centred in it (its
    shape and in-plane positions unchanged; the vector should be roughly normal to the layer)."""
    lat = np.array(st.lattice.matrix, float)
    old = float(np.linalg.norm(lat[axis]))
    frac = np.array(st.frac_coords, float) % 1.0
    f = np.sort(frac[:, axis])
    gaps = np.diff(np.concatenate([f, [f[0] + 1.0]]))
    start = f[(int(np.argmax(gaps)) + 1) % len(f)]               # the layer begins after the widest gap
    along = (frac[:, axis] - start) % 1.0
    thick = float(along.max()) * old
    if length <= thick + 2.0:
        raise StructureError(f"a cell of {length:g} Å along a{axis + 1} leaves no vacuum around a layer "
                             f"{thick:.1f} Å thick")
    new_frac = frac.copy()
    new_frac[:, axis] = 0.5 + (along * old - thick / 2) / length
    lat[axis] *= length / old
    from pymatgen.core import Lattice, Structure
    return Structure(Lattice(lat), st.species, new_frac)


# ================================================================================================ the band path
def _label(lab: str) -> str:
    lab = lab.replace("\\Gamma", "G").replace("\\", "").replace("{", "").replace("}", "").replace("$", "")
    return lab[:16]


def _rotation_to(used, prim) -> np.ndarray:
    """The rotation (3x3, acting on row vectors from the right: v @ R) that carries Cartesian vectors of the standard
    primitive cell's frame into the frame of ``used`` (the same crystal in another cell / orientation)."""
    def same_volume(a):
        return abs(a.lattice.volume - prim.lattice.volume) <= 0.02 * prim.lattice.volume
    candidates = [used] if same_volume(used) else []
    for tol in (SYMPREC, 0.05, 0.1):                              # a larger cell: its primitive one, as symmetric
        p_used = used.get_primitive_structure(tolerance=tol)
        if same_volume(p_used):
            candidates.append(p_used)
            break
    for p_used in candidates:
        for ltol, atol in ((1e-3, 0.5), (1e-2, 1.0), (5e-2, 3.0)):
            found = p_used.lattice.find_mapping(prim.lattice, ltol=ltol, atol=atol)
            if found is not None:
                _, rot, _ = found
                return np.asarray(rot, float).T                   # aligned = prim.matrix @ rot.T
    raise StructureError("could not match the cell with its standard primitive cell")


def special_kpoints(used, prim) -> tuple:
    """({label: fractional coordinates in ``used``'s reciprocal lattice}, the standard path as branches of labels): the
    special points of the standard primitive cell ``prim`` (Setyawan & Curtarolo), carried over to the cell ``used``."""
    from pymatgen.symmetry.bandstructure import HighSymmKpath
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        kp = HighSymmKpath(prim, path_type="setyawan_curtarolo", symprec=SYMPREC)
    pts = kp.kpath["kpoints"]
    rot = np.eye(3) if used is prim else _rotation_to(used, prim)
    rec_prim = np.asarray(prim.lattice.reciprocal_lattice.matrix, float)
    rec_used = np.asarray(used.lattice.reciprocal_lattice.matrix, float)
    out = {}
    for label, k in pts.items():
        cart = np.asarray(k, float) @ rec_prim @ rot
        f = np.linalg.solve(rec_used.T, cart)
        out[label] = np.where(np.abs(f) < 1e-9, 0.0, f)
    return out, [list(b) for b in kp.kpath["path"]]


def band_path(used, prim, vac: list, n_points: int = PATH_POINTS) -> list:
    """Recipe path points [[kx, ky, kz, n, label], ...] (crystal_b of ``used``): the standard path of the standard
    primitive cell ``prim``; for a 2D layer (``vac`` = [axis]) only its in-plane part. Branches are joined by a jump
    (n = 1 at the end of a branch)."""
    points, path = special_kpoints(used, prim)
    rec_used = np.asarray(used.lattice.reciprocal_lattice.matrix, float)

    def frac_used(label):
        return points[label]

    branches = []
    for branch in path:
        cur = []
        for lab in branch:
            f = frac_used(lab)
            if vac and any(abs(f[a]) > 1e-6 for a in vac):          # out of the plane of a 2D layer: cut here
                if len(cur) > 1:
                    branches.append(cur)
                cur = []
                continue
            if not cur or cur[-1][1] != lab:
                cur.append((f, lab))
        if len(cur) > 1:
            branches.append(cur)
    seen, unique = set(), []
    for b in branches:                                              # a 2D cut can repeat a branch (A-L-H-A -> -)
        key = tuple(lab for _, lab in b)
        if key not in seen and tuple(reversed(key)) not in seen:
            seen.add(key)
            unique.append(b)
    if not unique:
        raise StructureError("no band path could be made for this cell")
    seg = []
    for b in unique:
        for (f0, _), (f1, _) in zip(b, b[1:]):
            seg.append(float(np.linalg.norm((f1 - f0) @ rec_used)))
    total = sum(seg) or 1.0
    out, s = [], 0
    for bi, b in enumerate(unique):
        for i, (f, lab) in enumerate(b):
            if i < len(b) - 1:
                n = max(MIN_SEGMENT_POINTS, int(round(n_points * seg[s] / total)))
                s += 1
            else:
                n = 1                                               # end of a branch: jump to the next one
            out.append([round(float(x), 10) for x in f] + [n, _label(lab)])
    return out


# ================================================================================================ the recipe
def recipe_from_structure(text: str, filename: str = "", *, cell: str = "primitive", scale: float = 1.0,
                          vacuum: Optional[float] = None, library=None, spin: str = "none",
                          kspacing: float = Q.DEFAULTS["kspacing"], name: Optional[str] = None,
                          source: Optional[str] = None, protocol: Optional[str] = None,
                          library_name: Optional[str] = None) -> tuple:
    """(recipe, info) from the text of a structure file; see the module's docstring. ``info``: what the page shows
    (format, formula, space group, atoms in each cell, the cell used, 2D vacuum, warnings and notes). ``source``: where
    the file came from (e.g. "COD 9008565"), said in the recipe's description instead of the file name. ``protocol``
    (fast / balanced / precise, with ``library``): the pseudopotentials, cutoffs, k-mesh and SCF settings from that
    protocol and library (prayoga_dft.qe_library.apply_protocol; ``library_name``: a source, default the protocol's)."""
    if cell not in CELLS:
        raise StructureError(f"cell is one of {', '.join(CELLS)}")
    if not (0.5 <= float(scale) <= 2.0):
        raise StructureError("scale the lattice by a factor between 0.5 and 2")
    st, fmt, notes = read_structure(text, filename)
    sga, prim, conv = standard_cells(st)
    n_prim = len(prim)
    used = {"primitive": prim, "conventional": conv, "as_given": st}[cell].copy()
    warn = []
    if scale != 1.0:
        used.scale_lattice(used.lattice.volume * float(scale) ** 3)
    if vacuum is not None:
        vac0 = vacuum_axes(used)
        if len(vac0) != 1:
            raise StructureError("the vacuum can be set for a 2D layer only (one lattice direction with an empty gap)")
        used = set_vacuum(used, vac0[0], float(vacuum))
    vac = vacuum_axes(used)
    if len(vac) > 1:
        warn.append(f"empty gaps along {len(vac)} lattice directions (a wire or a molecule): the k-mesh is 1 along them; "
                    "check that this is meant")
    gap = None
    if len(vac) == 1:
        lat = np.asarray(used.lattice.matrix, float)
        f = np.sort(np.asarray(used.frac_coords)[:, vac[0]] % 1.0)
        gaps = np.diff(np.concatenate([f, [f[0] + 1.0]]))
        gap = float(gaps.max() / np.linalg.norm(np.linalg.inv(lat)[:, vac[0]]))
        if gap < GOOD_VACUUM:
            warn.append(f"a 2D layer with {gap:.1f} Å of vacuum along a{vac[0] + 1}: {GOOD_VACUUM:g}-20 Å keeps periodic "
                        "images from interacting")
    # the path: of the standard primitive cell as it is, or carried over from the final structure's own one
    unchanged_primitive = cell == "primitive" and scale == 1.0 and vacuum is None
    path = band_path(used, used if unchanged_primitive else standard_cells(used)[1], vac)

    # species, pseudopotentials, cutoffs
    elements = []
    for site in used:
        el = site.specie.symbol
        if el not in elements:
            elements.append(el)
    species, missing, files = {}, [], []
    suggested = library.suggest(elements, spin) if library is not None else {}
    for el in elements:
        opt = suggested.get(el)
        species[el] = {"pseudo": opt.file if opt is not None else None}
        if opt is None:
            missing.append(el)
        else:
            files.append(opt.file)
    if library is not None and missing:
        warn.append(f"no pseudopotential for {', '.join(missing)} in this server's library")
    ew, er = library.cutoffs_for(files) if library is not None else (0.0, 0.0)
    ew, er = (math.ceil(ew) if ew else 50), (math.ceil(er) if er else 400)
    mag = sorted(set(elements) & MAGNETIC)
    if mag:
        notes.append(f"{', '.join(mag)} can carry magnetic moments: if the material is magnetic, set the spin (and "
                     "the moments in the Magnetism tab)")

    lat = np.round(np.asarray(used.lattice.matrix, float), 10)
    atoms = [[s.specie.symbol] + [round(float(x) % 1.0, 10) for x in s.frac_coords] for s in used]
    mesh = Q.auto_kmesh(lat, kspacing, vac)
    sym, num = sga.get_space_group_symbol(), sga.get_space_group_number()
    formula = used.composition.reduced_formula
    cell_text = {"primitive": "standard primitive cell", "conventional": "standard conventional cell",
                 "as_given": "the cell of the file"}[cell]
    recipe = {
        "format": Q.FORMAT, "version": Q.VERSION,
        "name": name or f"{formula} ({sym})",
        "description": f"From {source or os.path.basename(filename) or 'a structure file'}: {formula}, space group {sym} ({num}), "
                       f"{len(used)} atoms in the {cell_text}" + (f", 2D layer (vacuum along a{vac[0] + 1})"
                                                                  if len(vac) == 1 else "") + ".",
        "structure": {"lattice": {"ibrav": 0, "vectors": lat.tolist()}, "positions": "crystal", "atoms": atoms},
        "species": species,
        "spin": spin,
        "cutoffs": {"ecutwfc": ew, "ecutrho": er},
        "occupations": dict(Q.DEFAULTS["occupations"]),
        "scf": {"kmesh": [int(k) for k in mesh]},
        "bands": {"nbnd": "auto", "path": {"units": "crystal_b", "points": path}},
    }
    if protocol is not None and library is not None:
        import prayoga_dft.qe_library as L
        recipe, pnotes = L.apply_protocol(recipe, library, protocol, library_name)
        notes.extend(pnotes)
        mesh = recipe["scf"].get("kmesh", mesh)
        missing = [el for el in missing if el not in {Q.element_of(k) for k, v in recipe["species"].items()
                                                      if (v or {}).get("pseudo")}]
    abc = [float(x) for x in used.lattice.abc]
    info = {
        "format": fmt, "filename": os.path.basename(filename or ""), "formula": formula,
        "spacegroup": {"symbol": sym, "number": int(num)}, "cell": cell,
        "atoms": {"file": len(st), "primitive": n_prim, "conventional": len(conv), "used": len(used)},
        "abc": [round(x, 5) for x in abc], "angles": [round(float(x), 4) for x in used.lattice.angles],
        "vacuum_axes": vac, "vacuum_gap": None if gap is None else round(gap, 3),
        "dimensionality": "3D" if not vac else ("2D" if len(vac) == 1 else ("1D" if len(vac) == 2 else "0D")),
        "path_labels": [p[4] for p in path], "kmesh": [int(k) for k in mesh], "missing_pseudos": missing,
        "warnings": warn, "notes": notes, "protocol": recipe.get("protocol"),
    }
    return recipe, info


# ================================================================================================ for the 3D view
def structure_meta(recipe) -> dict:
    """The cell of a recipe in the form skfitter.structure.structure_view takes (lattice, sites with element, Z and
    fractional coordinates; the starting magnetisation of each atom when spin-polarised): the DFT module's structure
    view needs no calculation."""
    from pymatgen.core import Element
    norm, _ = Q.normalize(recipe)
    cell = Q.cell_vectors(norm["structure"]["lattice"])
    cart = Q.cartesian_positions(norm)
    if cell is None or cart is None or not len(cart):
        raise StructureError("the recipe's cell or atoms are not complete")
    frac = np.asarray(cart, float) @ np.linalg.inv(cell)
    sites, elements, moments = [], [], []
    mag = {sp["label"]: sp.get("starting_magnetization") for sp in norm["species"]}
    for a, f in zip(norm["structure"]["atoms"], frac):
        moments.append(mag.get(a["species"]))
        el = Q.element_of(a["species"])
        if el is None:
            raise StructureError(f"{a['species']!r} is not a chemical element")
        sites.append({"symbol": el, "Z": int(Element(el).Z), "frac": [float(x) for x in f]})
        if el not in elements:
            elements.append(el)
    magnetic = norm["spin"] in ("collinear", "noncollinear", "soc") and any(m for m in moments)
    return {"lattice": np.asarray(cell, float).tolist(), "sites": sites, "elements": elements,
            "moments": [float(m or 0.0) for m in moments] if magnetic else [], "magnetic": magnetic,
            "soc": norm["spin"] == "soc", "dft_code": "espresso", "moment_label": "starting magnetisation"}
