# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Formation energies and charge states of point defects (the DFT module's Formation energy, D-3; docs/QE_RECIPES.md,
"Formation energies"):

    rec, notes = with_charge(defect_recipe, +1, library=lib)             # the same defect, one electron fewer
    ref, notes = element_reference("Mo", library=lib, like=defect_recipe)  # bulk Mo (bcc) for its chemical potential
    mu = chemical_potentials(host_comp, e_host_cell, {"Mo": e_mo, ...}, rich="Mo")
    res = formation_energies(charges, host, mu, epsilon=11.7)             # E_f(E_F) per charge, transition levels

E_f(q, E_F) = E_D(q) - E_H - sum_i n_i mu_i + q (E_VBM + E_F) + E_corr(q):
- E_D(q), E_H: the SCF total energies of the defect supercell in charge state q and of the host reference (the
  perfect supercell with the same settings); n_i: the atoms added (+) or taken away (-) of each element; mu_i: the
  elements' chemical potentials (from element reference runs, between the rich and poor limits of the host);
- E_VBM: the host reference's valence top; E_F from 0 (the valence top) to the host's gap;
- E_corr(q): the image-charge correction of a charged supercell in the spirit of Freysoldt-Neugebauer-Van de Walle
  and Kumagai-Oba: the energy of a point charge q in the periodic cell with a compensating background, screened by the
  dielectric constant (E_PC, by Ewald summation), minus q times the potential alignment: the average, over the atoms
  far from the defect, of the defect cell's potential there (the shift of those atoms' occupied states from the
  host's - prayoga_dft.qe_defect_states) minus the point charge's own (the model). For a 2D layer no correction is made
  (a warning): the charged layer's images need a 2D model.

numpy only (pymatgen through prayoga_dft.qe_structure for the element structures).
"""
from __future__ import annotations

import copy
import math
import re
from typing import Mapping, Optional

import numpy as np

import prayoga_dft.qe as Q

COULOMB_EV_A = 14.399645          # e^2 / (4 pi eps0), eV Angstrom
RY_EV = 13.605693122994
MAX_CHARGE = 4
EPS_MAX = 1000.0
SAMPLE_FRACTION = 0.45            # alignment: the atoms farther from the defect than this x the shortest image distance
REFERENCE_PATH_POINTS = 8         # an element reference's band path (only its energy is used)


class FormationError(ValueError):
    """The formation energy cannot be worked out (the message says why)."""


# ================================================================================================ energies
_TOTAL = re.compile(r"^!\s+total energy\s+=\s+(-?[0-9.]+)\s+Ry", re.M)


def total_energy_eV(scf_text: str) -> Optional[float]:
    """The last SCF total energy of pw.x's output ('!    total energy = ... Ry'), in eV (None if none)."""
    m = _TOTAL.findall(scf_text or "")
    return float(m[-1]) * RY_EV if m else None


def composition(recipe: Mapping) -> dict:
    """{element: atoms} of a recipe's structure."""
    norm, _ = Q.normalize(recipe)
    out: dict = {}
    for a in norm["structure"]["atoms"]:
        el = Q.element_of(a["species"])
        out[el] = out.get(el, 0) + 1
    return out


# ================================================================================================ charge states
def with_charge(recipe: Mapping, charge: int, *, library=None, relax=True, spin_odd: bool = True) -> tuple:
    """(the defect supercell recipe in charge state ``charge``, notes): the same atoms with tot_charge = charge (a
    positive charge: electrons taken away), the bands run's number of bands for the new count, the relaxation on
    (each charge state relaxes on its own: start from the neutral one's relaxed structure to save steps) and, for an
    odd number of electrons without spins, collinear spins with a moment on the defect (``spin_odd``)."""
    import prayoga_dft.qe_defects as D
    r = Q.load_recipe(recipe)
    info = r.get("defect") if isinstance(r.get("defect"), dict) else None
    if not info or info.get("reference"):
        raise FormationError("charge states are for defect supercells made by the defect builder")
    try:
        q = int(charge)
    except (TypeError, ValueError):
        raise FormationError("the charge is a whole number (e.g. -1, 0, +2)") from None
    if abs(q) > MAX_CHARGE or q != float(charge):
        raise FormationError(f"the charge is a whole number from -{MAX_CHARGE} to +{MAX_CHARGE}")
    out = copy.deepcopy(r)
    extra = dict(out.get("extra") or {})
    system = dict(extra.get("system") or {})
    if q:
        system["tot_charge"] = float(q)
    else:
        system.pop("tot_charge", None)
    if system:
        extra["system"] = system
    else:
        extra.pop("system", None)
    if extra:
        out["extra"] = extra
    else:
        out.pop("extra", None)
    notes = []
    old_q = int(round(float((r.get("extra") or {}).get("system", {}).get("tot_charge", 0) or 0)))
    base = re.sub(r"\s*\(q = [+-]?\d+\)\s*$", "", str(r.get("name") or info.get("label") or "defect"))
    out["name"] = f"{base} (q = {q:+d})" if q else base
    info = dict(info, charge=q)
    out["defect"] = info
    species = {k: dict(v) if isinstance(v, dict) else {"pseudo": v} for k, v in
               (out["species"].items() if isinstance(out["species"], dict) else
                [(s["label"], {k2: v2 for k2, v2 in s.items() if k2 != "label"}) for s in out["species"]])}
    out["species"] = species
    final = [list(a) for a in out["structure"]["atoms"]]
    nelec = None
    if library is not None:
        try:
            n_tmp, _ = Q.normalize(out)
            nelec = Q.valence_electrons(n_tmp, library)
        except (KeyError, ValueError, TypeError):
            nelec = None
    if nelec is not None:
        notes.append(f"{nelec:g} electrons (q = {q:+d})")
        odd = abs(nelec - 2 * round(nelec / 2)) > 1e-6
        if odd and spin_odd and str(out.get("spin") or "none").lower() == "none":
            first = [a - 1 for a in (info.get("shells") or [[]])[0]]
            info["spin"] = D._apply_spin(out, final, species, info.get("atoms") or [], first,
                                         info.get("vacancies") or [], True, notes)
            out["structure"] = dict(out["structure"], atoms=final)
            for lab in list(species):
                if lab not in {a[0] for a in final}:
                    species.pop(lab)
            notes.append("an odd number of electrons: collinear spins with a moment on the defect")
    # the bands run: the occupied bands of the new count and the lowest empty ones
    bands = dict(out.get("bands") or {})
    if nelec is not None:
        n_tmp, _ = Q.normalize(out)
        n_occ = Q.occupied_bands(n_tmp, nelec)
        lo, frac = D.DEFECT_EMPTY_BANDS
        bands["nbnd"] = int(n_occ + max(lo, math.ceil(frac * n_occ)))
        bands["conv_thr"] = float(f"{10 * D.DEFECT_BANDS_ETHR * nelec:.2g}")
    out["bands"] = bands
    if relax:
        rel = {} if relax is True else dict(relax)
        old = out.get("relax")
        if isinstance(old, dict):
            rel = {**old, **rel}
        if rel.get("free_radius") and rel.get("center") is None:
            rel["center"] = info.get("center")
        out["relax"] = rel or True
        notes.append("relaxed in this charge state (pw.x relax, the cell fixed)")
    elif relax is False:
        out.pop("relax", None)
    if q != old_q:
        notes.insert(0, f"charge state {q:+d} (tot_charge = {q:g}: {'electrons taken away' if q > 0 else 'electrons added' if q < 0 else 'neutral'})")
    return out, notes


# ================================================================================================ element references
# the elements' standard states, as POSCAR text: lattice constants from experiment (Angstrom); molecules in a box
_FCC = {"Al": 4.0495, "Cu": 3.6149, "Ag": 4.0853, "Au": 4.0782, "Ni": 3.5240, "Pd": 3.8907, "Pt": 3.9242,
        "Ca": 5.5884, "Pb": 4.9508, "Ir": 3.8390, "Rh": 3.8034, "Sr": 6.0849}
_BCC = {"Li": 3.4910, "Na": 4.2906, "K": 5.3280, "Mo": 3.1470, "W": 3.1652, "V": 3.0240, "Nb": 3.3004,
        "Ta": 3.3013, "Fe": 2.8665, "Cr": 2.8846, "Ba": 5.0280, "Rb": 5.5850, "Cs": 6.1410}
_HCP = {"Mg": (3.2094, 5.2108), "Ti": (2.9508, 4.6855), "Zn": (2.6649, 4.9468), "Zr": (3.2316, 5.1475),
        "Co": (2.5071, 4.0695), "Be": (2.2858, 3.5843), "Cd": (2.9794, 5.6186), "Hf": (3.1964, 5.0511),
        "Sc": (3.3088, 5.2680), "Y": (3.6474, 5.7306), "Ru": (2.7059, 4.2815), "Re": (2.7610, 4.4560),
        "Os": (2.7344, 4.3173)}
_DIAMOND = {"C": 3.5668, "Si": 5.4310, "Ge": 5.6579, "Sn": 6.4892}
_A7 = {"As": (4.1320, 54.554, 0.2271), "Sb": (4.5070, 57.11, 0.2336), "Bi": (4.7460, 57.23, 0.2340)}   # a, alpha, u
_MOLECULE = {"H": 0.7414, "N": 1.0977, "O": 1.2075, "F": 1.4119, "Cl": 1.9879, "Br": 2.2810, "I": 2.6660}
_MAGNETIC = {"Fe": 2.2, "Co": 1.6, "Ni": 0.6}            # Bohr magnetons per atom (starting moment for the run)
MOLECULE_BOX = 12.0
S8 = (2.05, 108.0)                                       # S-S bond (A) and angle (deg) of the S8 crown


def element_structure(element: str) -> tuple:
    """(POSCAR text, kind, notes) of an element's standard state; FormationError when it is not in the table."""
    el = element
    notes = []
    if el in _FCC:
        a = _FCC[el] / 2
        lat = [[0, a, a], [a, 0, a], [a, a, 0]]
        pos, kind = [[0, 0, 0]], "fcc"
    elif el in _BCC:
        a = _BCC[el] / 2
        lat = [[-a, a, a], [a, -a, a], [a, a, -a]]
        pos, kind = [[0, 0, 0]], "bcc"
    elif el in _HCP:
        a, c = _HCP[el]
        lat = [[a, 0, 0], [-a / 2, a * math.sqrt(3) / 2, 0], [0, 0, c]]
        pos, kind = [[1 / 3, 2 / 3, 0.25], [2 / 3, 1 / 3, 0.75]], "hcp"
    elif el in _DIAMOND:
        a = _DIAMOND[el] / 2
        lat = [[0, a, a], [a, 0, a], [a, a, 0]]
        pos, kind = [[0, 0, 0], [0.25, 0.25, 0.25]], "diamond"
        if el == "C":
            notes.append("C: diamond (graphite, the standard state, needs van der Waals forces; PBE puts the two "
                         "within a few tens of meV per atom)")
        if el == "Sn":
            notes.append("Sn: alpha-Sn (grey tin)")
    elif el in _A7:
        a, alpha, u = _A7[el]
        ca = math.cos(math.radians(alpha))
        # rhombohedral vectors of length a, angle alpha
        tx = math.sqrt((1 - ca) / 2)
        ty = math.sqrt((1 - ca) / 6)
        tz = math.sqrt((1 + 2 * ca) / 3)
        lat = [[a * tx, -a * ty, a * tz], [0, 2 * a * ty, a * tz], [-a * tx, -a * ty, a * tz]]
        pos, kind = [[u, u, u], [-u, -u, -u]], "A7 (rhombohedral)"
    elif el in _MOLECULE:
        d = _MOLECULE[el]
        b = MOLECULE_BOX
        lat = [[b, 0, 0], [0, b + 0.3, 0], [0, 0, b + 0.6]]          # not cubic: no degenerate orientations
        pos = [[0.5, 0.5, 0.5 - d / (2 * (b + 0.6))], [0.5, 0.5, 0.5 + d / (2 * (b + 0.6))]]
        kind = f"{el}2 molecule"
        notes.append(f"{el}2 molecule in a {b:g} Angstrom box: the chemical potential of the gas at 0 K (no "
                     "zero-point or temperature terms)")
        if el == "O":
            notes.append("O2: the spin triplet (2 Bohr magnetons); PBE overbinds O2 by about 1 eV per molecule - "
                         "O-rich limits are known to need a correction")
    elif el == "S":
        d, ang = S8
        r = d * math.sqrt(1 - math.cos(math.radians(ang)))            # the crown's radius: i, i+2 at r sqrt(2)
        h = math.sqrt(max(d * d - (2 * r * math.sin(math.radians(22.5))) ** 2, 0)) / 2
        b = MOLECULE_BOX
        lat = [[b, 0, 0], [0, b + 0.3, 0], [0, 0, b + 0.6]]
        cart = [[b / 2 + r * math.cos(math.radians(45 * k)), (b + 0.3) / 2 + r * math.sin(math.radians(45 * k)),
                 (b + 0.6) / 2 + (h if k % 2 else -h)] for k in range(8)]
        pos = [[x / b, y / (b + 0.3), z / (b + 0.6)] for x, y, z in cart]
        kind = "S8 molecule"
        notes.append("S: the S8 ring in a box (alpha-sulfur, the standard state, is made of S8 rings; the crystal is "
                     "about 0.1 eV per atom lower)")
    else:
        raise FormationError(f"{el}: no standard structure here - run its element yourself (a structure file or "
                             "the database) in the project: a run with only this element counts as its reference")
    lines = [f"{el} {kind}", "1.0"] + [" ".join(f"{x:.10f}" for x in v) for v in lat] + [el, str(len(pos)), "Direct"]
    lines += [" ".join(f"{x % 1.0:.10f}" for x in p) for p in pos]
    return "\n".join(lines) + "\n", kind, notes


def element_reference(element: str, *, library, like: Optional[Mapping] = None, protocol: Optional[str] = None) -> tuple:
    """(the element's reference recipe, notes): its standard state (element_structure) with the library's file for
    the element - the defect run's own one with ``like`` -, the same cutoffs, smearing and k-point spacing as the
    defect run, and a short band path (only the total energy is used)."""
    import prayoga_dft.qe_structure as QS
    text, kind, notes = element_structure(element)
    molecule = "molecule" in kind
    like_n = Q.normalize(like)[0] if like is not None else None
    prot = protocol or ((like_n or {}).get("protocol") or {}).get("name") or ("fast" if library is not None else None)
    use_prot = prot if library is not None and library.libraries() else None
    if molecule:                                  # a box: no band path to find; Gamma only
        lines = text.splitlines()
        lat = [[float(x) for x in ln.split()] for ln in lines[2:5]]
        atoms = [[element] + [float(x) for x in ln.split()] for ln in lines[8:]]
        sug = library.suggest([element], "none").get(element) if library is not None else None
        ew, er = library.cutoffs_for([sug.file]) if sug is not None else (50, 400)
        recipe = {"format": Q.FORMAT, "version": Q.VERSION, "name": f"{element} reference ({kind})",
                  "description": f"The {kind} of {element} (element reference).",
                  "structure": {"lattice": {"ibrav": 0, "vectors": lat}, "positions": "crystal", "atoms": atoms},
                  "species": {element: {"pseudo": sug.file if sug is not None else None}}, "spin": "none",
                  "cutoffs": {"ecutwfc": math.ceil(ew or 50), "ecutrho": math.ceil(er or 400)},
                  "occupations": {"kind": "smearing", "smearing": "gaussian", "degauss": 0.005},
                  "scf": {"kmesh": [1, 1, 1]},
                  "bands": {"nbnd": "auto", "path": {"units": "crystal_b",
                                                     "points": [[0, 0, 0, 2, "G"], [0.5, 0, 0, 1, "X"]]}}}
        if use_prot is not None:
            import prayoga_dft.qe_library as L
            recipe, pnotes = L.apply_protocol(recipe, library, use_prot, None)
        info = {"warnings": []}
    else:
        try:
            recipe, info = QS.recipe_from_structure(text, f"{element}.vasp", cell="primitive", library=library,
                                                    spin="none", protocol=use_prot,
                                                    name=f"{element} reference ({kind})",
                                                    source=f"the {kind} of {element} (element reference)")
        except QS.StructureError as exc:
            raise FormationError(f"{element}: {exc}") from None
    notes = list(notes) + list(info.get("warnings") or [])
    if like_n is not None:
        same = [s for s in like_n["species"] if s["element"] == element]
        if same:                                                   # the defect run's own file for this element
            recipe["species"] = {element: {"pseudo": same[0]["pseudo"]}}
        cut = like_n["cutoffs"]
        recipe["cutoffs"] = {"ecutwfc": cut["ecutwfc"], "ecutrho": cut["ecutrho"] or 4 * cut["ecutwfc"]}
        occ = like_n["occupations"]
        import prayoga_dft.qe_defects as D
        if occ["kind"] == "smearing" and element not in D.METALS:     # a metal keeps its protocol's smearing
            recipe["occupations"] = {"kind": "smearing", "smearing": occ["smearing"], "degauss": occ["degauss"]}
        if like_n.get("protocol"):
            recipe["protocol"] = dict(like_n["protocol"])
        conv = like_n["scf"]["conv_thr"] or like_n["electrons"]["conv_thr"]
        if conv:
            recipe.setdefault("scf", {})["conv_thr"] = float(conv)
        # the k-mesh: the protocol's spacing (as the defect's host); without a protocol the recipe's spacing
        ks = None if like_n.get("protocol") else like_n["scf"].get("kspacing")
        if ks and not molecule:
            n2, _ = Q.normalize(recipe)
            cell = np.asarray(Q.cell_vectors(n2["structure"]["lattice"]), float)
            recipe["scf"]["kmesh"] = [int(k) for k in Q.auto_kmesh(cell, ks, [])]
    if molecule:
        recipe["scf"] = dict(recipe.get("scf") or {}, kmesh=[1, 1, 1])
        recipe["occupations"] = {"kind": "smearing", "smearing": "gaussian", "degauss": 0.005}
        recipe["bands"] = {"nbnd": "auto", "path": {"units": "crystal_b",
                                                    "points": [[0, 0, 0, 2, "G"], [0.5, 0, 0, 1, "X"]]}}
    else:
        pts = (recipe.get("bands") or {}).get("path", {}).get("points") or []
        if len(pts) > 2:
            pts = [list(pts[0][:3]) + [REFERENCE_PATH_POINTS, pts[0][4]], list(pts[1][:3]) + [1, pts[1][4]]]
            recipe["bands"] = {"nbnd": "auto", "path": {"units": "crystal_b", "points": pts}}
    if element in _MAGNETIC or element == "O":
        recipe["spin"] = "collinear"
        for k, v in recipe["species"].items():
            v["starting_magnetization"] = 0.5
        if element == "O":
            recipe["extra"] = {"system": {"tot_magnetization": 2.0}}
        notes.append(f"{element}: spin-polarised ({'triplet' if element == 'O' else 'ferromagnetic'})")
    recipe["description"] = (f"The chemical potential reference of {element}: {kind}. " +
                             str(recipe.get("description") or ""))[:2000]
    return recipe, notes


# ================================================================================================ chemical potentials
def chemical_potentials(host: Mapping, e_host_cell: float, refs: Mapping, *, rich: Optional[str] = None,
                        delta: Optional[Mapping] = None) -> dict:
    """The chemical potentials (eV per atom) of the host's elements and any others, for one choice of conditions.
    ``host``: {element: atoms} of the host's primitive cell, with total energy ``e_host_cell``; ``refs``: {element:
    energy per atom of its reference}. ``rich``: an element of a host of two elements at its reference (that
    element's rich limit; the other follows from the host's energy); ``delta``: {element: mu - mu_ref (<= 0)} for
    the others (impurities, or all but one element of a host of more). One host element is always worked out from
    the host's energy. Returns {element: {"mu", "delta", "ref", "from"}} and "formation_enthalpy_eV" (per cell)."""
    els = sorted(host)
    delta = {k: float(v) for k, v in (delta or {}).items()}
    missing = [el for el in els if el not in refs]
    out: dict = {}
    dh = None
    if not missing:
        dh = e_host_cell - sum(host[el] * refs[el] for el in els)
    if len(els) == 1:
        el = els[0]
        out[el] = {"mu": e_host_cell / host[el], "delta": (e_host_cell / host[el] - refs[el]) if el in refs else None,
                   "ref": refs.get(el), "from": "the host"}
    else:
        if rich is not None:
            if rich not in els:
                raise FormationError(f"{rich} is not an element of the host")
            if len(els) != 2:
                raise FormationError("rich / poor limits are worked out for hosts of two elements: give the other "
                                     "elements' chemical potentials")
            delta[rich] = 0.0
        free = [el for el in els if el not in delta]
        if len(free) != 1:
            raise FormationError(f"give the chemical potentials of all but one host element ({', '.join(els)})")
        last = free[0]
        for el in els:
            if el == last:
                continue
            if el not in refs:
                raise FormationError(f"no reference run for {el}: run its element reference")
            out[el] = {"mu": refs[el] + delta[el], "delta": delta[el], "ref": refs[el], "from": "its reference"}
        mu_last = (e_host_cell - sum(host[el] * out[el]["mu"] for el in els if el != last)) / host[last]
        out[last] = {"mu": mu_last, "delta": (mu_last - refs[last]) if last in refs else None,
                     "ref": refs.get(last), "from": "the host's energy"}
    for el, d in delta.items():                                 # impurities and other elements
        if el in out:
            continue
        if el not in refs:
            raise FormationError(f"no reference run for {el}: run its element reference")
        out[el] = {"mu": refs[el] + d, "delta": d, "ref": refs[el], "from": "its reference"}
    warn = [f"{el}: mu above its reference by {v['delta']:.2f} eV (the element would come out of the host)"
            for el, v in out.items() if v.get("delta") is not None and v["delta"] > 1e-3]
    return {"mu": out, "formation_enthalpy_eV": dh, "warnings": warn}


# ================================================================================================ the correction
def ewald_potential(cell, points, eta: Optional[float] = None) -> tuple:
    """(potential at ``points`` (Cartesian, Angstrom, from the charge), the Madelung term psi) of a unit point charge
    in the periodic ``cell`` (rows: vectors, Angstrom) with a compensating uniform background, in 1/Angstrom
    (x e^2/(4 pi eps0) for eV). psi = lim (phi(r) - 1/r) at the charge: the energy of the periodic charge is q^2 psi/2."""
    cell = np.asarray(cell, float)
    vol = abs(np.linalg.det(cell))
    eta = eta or math.sqrt(math.pi) / vol ** (1 / 3)
    pts = np.atleast_2d(np.asarray(points, float))
    rcut, gcut = 6.0 / eta, 12.0 * eta
    rec = 2 * math.pi * np.linalg.inv(cell).T
    nr = [int(math.ceil(rcut * np.linalg.norm(rec[i]) / (2 * math.pi))) + 1 for i in range(3)]
    ng = [int(math.ceil(gcut * np.linalg.norm(cell[i]) / (2 * math.pi))) + 1 for i in range(3)]
    from scipy.special import erfc
    R = np.array([[i, j, k] for i in range(-nr[0], nr[0] + 1) for j in range(-nr[1], nr[1] + 1)
                  for k in range(-nr[2], nr[2] + 1)], float) @ cell
    G = np.array([[i, j, k] for i in range(-ng[0], ng[0] + 1) for j in range(-ng[1], ng[1] + 1)
                  for k in range(-ng[2], ng[2] + 1) if (i, j, k) != (0, 0, 0)], float) @ rec
    g2 = (G * G).sum(axis=1)
    keep = g2 < gcut * gcut
    G, g2 = G[keep], g2[keep]
    gw = 4 * math.pi / vol * np.exp(-g2 / (4 * eta * eta)) / g2
    bg = math.pi / (vol * eta * eta)
    phi = np.empty(len(pts))
    for n, p in enumerate(pts):
        d = np.linalg.norm(p[None, :] + R, axis=1)
        d = d[d > 1e-8]
        phi[n] = (erfc(eta * d) / d).sum() + (gw * np.cos(G @ p)).sum() - bg
    r0 = np.linalg.norm(R, axis=1)
    r0 = r0[r0 > 1e-8]
    psi = (erfc(eta * r0) / r0).sum() + gw.sum() - 2 * eta / math.sqrt(math.pi) - bg
    return phi, float(psi)


def charge_correction(q: int, epsilon: float, cell, centre_cart, atoms_cart, shifts, *, min_image: float) -> dict:
    """The image-charge correction of charge state q (eV): E_PC (the screened point charge's periodic energy, with the
    sign that removes it) and the potential alignment from ``shifts`` (eV: the host's occupied-state centroid minus the
    defect cell's, per far atom - the defect cell's potential there) less the point charge's own potential, averaged
    over the atoms farther than SAMPLE_FRACTION x ``min_image`` from the defect."""
    if not q:
        return {"e_pc_eV": 0.0, "alignment_V": 0.0, "e_corr_eV": 0.0, "sampled": 0}
    if not epsilon or epsilon <= 0:
        raise FormationError("the dielectric constant must be positive")
    cell = np.asarray(cell, float)
    pos = np.asarray(atoms_cart, float) - np.asarray(centre_cart, float)[None, :]
    # nearest images of the atoms around the charge
    inv = np.linalg.inv(cell)
    f = pos @ inv
    f -= np.round(f)
    pos = f @ cell
    best = pos.copy()
    for t in np.array([[i, j, k] for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)], float) @ cell:
        cand = pos + t
        better = np.linalg.norm(cand, axis=1) < np.linalg.norm(best, axis=1)
        best[better] = cand[better]
    dist = np.linalg.norm(best, axis=1)
    phi, psi = ewald_potential(cell, best)
    v_model = q * COULOMB_EV_A * phi / epsilon                  # V (the point charge's potential at each atom)
    shifts = np.asarray(shifts, float)
    use = dist >= SAMPLE_FRACTION * min_image
    if use.sum() < 3:
        use = np.argsort(-dist)[:max(3, len(dist) // 3)]
        use = np.isin(np.arange(len(dist)), use)
    diff = shifts[use] - v_model[use]
    dv = float(diff.mean())
    e_pc = -q * q * COULOMB_EV_A * psi / (2 * epsilon)
    return {"e_pc_eV": round(e_pc, 5), "alignment_V": round(dv, 5), "e_corr_eV": round(e_pc - q * dv, 5),
            "sampled": int(use.sum()), "alignment_spread_V": round(float(diff.std()), 4),
            "sample_radius_A": round(SAMPLE_FRACTION * min_image, 3),
            "profile": [{"distance_A": round(float(dist[i]), 3), "dft_V": round(float(shifts[i]), 4),
                         "model_V": round(float(v_model[i]), 4), "sampled": bool(use[i])}
                        for i in np.argsort(dist)]}


# ================================================================================================ formation energies
def formation_energies(charges: list, host: Mapping, mu: Mapping, *, epsilon: Optional[float] = None,
                       dims: str = "3D", npoints: int = 2) -> dict:
    """E_f(q, E_F) for the defect's charge states and its transition levels.

    ``charges``: [{"q", "energy_eV", "composition", "label", "job_id", "far": per far atom [(cart position, shift
    eV)], "cell", "centre", "min_image"}]; ``host``: {"energy_eV", "composition", "vbm_eV", "gap_eV"};
    ``mu``: {element: eV per atom}. E_F from 0 (the host's valence top) to the gap."""
    warn = []
    if not charges:
        raise FormationError("no charge state to work with")
    qs = [int(c["q"]) for c in charges]
    if len(set(qs)) != len(qs):
        raise FormationError("two runs of the same charge state: choose one of each")
    vbm, gap = float(host["vbm_eV"]), float(host.get("gap_eV") or 0.0)
    if gap <= 0:
        gap = 0.0
        if any(int(c["q"]) for c in charges):
            raise FormationError("the host is a metal (no gap): only neutral defects have a formation energy here")
    rows = []
    for c in charges:
        q = int(c["q"])
        n = {el: c["composition"].get(el, 0) - host["composition"].get(el, 0)
             for el in set(c["composition"]) | set(host["composition"])}
        n = {el: v for el, v in n.items() if v}
        for el in n:
            if el not in mu:
                raise FormationError(f"no chemical potential for {el}")
        chem = -sum(v * mu[el] for el, v in n.items())
        corr = {"e_pc_eV": 0.0, "alignment_V": 0.0, "e_corr_eV": 0.0, "sampled": 0}
        if q:
            if dims != "3D":
                warn.append(f"q = {q:+d}: no image-charge correction for a {dims} cell (a 2D model is needed; larger "
                            "in-plane cells reduce the error)")
            elif not epsilon:
                warn.append(f"q = {q:+d}: no dielectric constant given: no image-charge correction")
            elif not c.get("far"):
                warn.append(f"q = {q:+d}: no projections on the far atoms: no image-charge correction")
            else:
                pts, sh = zip(*c["far"])
                corr = charge_correction(q, epsilon, c["cell"], c["centre"], pts, sh, min_image=c["min_image"])
                if corr.get("alignment_spread_V", 0) > 0.15:
                    warn.append(f"q = {q:+d}: the potential alignment varies by {corr['alignment_spread_V']:.2f} V "
                                "over the far atoms (no clear plateau: a larger supercell)")
        a0 = float(c["energy_eV"]) - float(host["energy_eV"]) + chem + q * vbm + corr["e_corr_eV"]
        rows.append({"q": q, "label": c.get("label"), "job_id": c.get("job_id"), "added": n,
                     "e_defect_eV": round(float(c["energy_eV"]), 5), "e_host_eV": round(float(host["energy_eV"]), 5),
                     "chemical_eV": round(chem, 5), "q_vbm_eV": round(q * vbm, 5), "correction": corr,
                     "formation_at_vbm_eV": round(a0, 4), "formation_at_cbm_eV": round(a0 + q * gap, 4)})
    rows.sort(key=lambda r: -r["q"])
    # the lowest line at each E_F and where it changes (the thermodynamic transition levels)
    levels = []
    ef = 0.0
    cur = min(rows, key=lambda r: (r["formation_at_vbm_eV"], -r["q"]))
    segments = []
    while True:
        best = None
        for r in rows:
            if r["q"] >= cur["q"]:
                continue
            x = (r["formation_at_vbm_eV"] - cur["formation_at_vbm_eV"]) / (cur["q"] - r["q"])
            if x > ef + 1e-9 and (best is None or x < best[0] - 1e-12):
                best = (x, r)
        end = gap if best is None or best[0] >= gap else best[0]
        segments.append({"q": cur["q"], "from_eV": round(ef, 4), "to_eV": round(end, 4)})
        if best is None or best[0] >= gap:
            break
        levels.append({"from_q": cur["q"], "to_q": best[1]["q"], "energy_eV": round(best[0], 4),
                       "below_cbm_eV": round(gap - best[0], 4),
                       "label": f"({cur['q']:+d}/{best[1]['q']:+d})"})
        ef, cur = best[0], best[1]
    # every pair, for the table (also those not on the lowest line)
    pairs = []
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            x = (b["formation_at_vbm_eV"] - a["formation_at_vbm_eV"]) / (a["q"] - b["q"])
            pairs.append({"from_q": a["q"], "to_q": b["q"], "energy_eV": round(x, 4), "in_gap": 0 <= x <= gap})
    return {"charges": rows, "segments": segments, "transition_levels": levels, "all_pairs": pairs,
            "gap_eV": round(gap, 4), "vbm_eV": round(vbm, 4), "mu": {k: round(v, 5) for k, v in mu.items()},
            "epsilon": epsilon, "dimensionality": dims, "warnings": warn}
