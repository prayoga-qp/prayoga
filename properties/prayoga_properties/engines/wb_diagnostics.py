# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Symmetry check of an unsymmetrised AHC / SHC result: which tensor components the system's magnetic point group
forbids, and how large they came out (result diagnostic (a) of the v1.0 release checklist).

PRAYOGA v1.0 does not symmetrise WannierBerri results (irrep's licence, engines/wb_symmetry.py). An unsymmetrised
result carries the numerical artefacts symmetrisation would remove - sampling, degeneracy-threshold and refinement
artefacts. EuMn2Bi2 O2 (group m_x) showed one: a symmetry-forbidden σ^z_zz of 138 (ħ/e) S/cm at −0.31 eV and 169 at
−0.44 eV with degeneracy threshold 1e-3, nearly all of it from one k-point. This module reports such values with
every result, so they are seen at once.

The magnetic group comes from spglib (BSD-3-Clause; no irrep): the run's structure (from its QE recipe) with element
types and the magnetic moments - the converged ones from the DFT output when the run has them, else the recipe's
starting moments (both groups are reported when they differ). Moments are axial vectors; spglib's tolerances:
SYMPREC on positions (Å), MAG_SYMPREC on moments (μB, the moment tolerance SKFitter's magnetic site classes use).

Transformation rules, for an operation g = (R) or (R)' (primed: combined with time reversal T), R the Cartesian
rotation part (det R = ±1):

* AHC: σ_yz, σ_zx, σ_xy form the axial vector Ω = (Ω_x, Ω_y, Ω_z), odd under T:
  Ω → (−1 if primed) · det(R) · R Ω.
* SHC: σ^s_αβ (current α, field β: polar; spin s: axial). The intrinsic (Fermi-sea, Kubo-Bastin interband) part
  that WannierBerri's static SHC returns (Qiao's or Ryoo's spin current {v, s}/2: even under T, like the field) is
  even under T, with no exchange of α and β: under an antiunitary operation the matrix elements are conjugated and
  the two sign changes (v odd, j^s even) cancel. So every operation, primed or not, acts as det(R) · R ⊗ R ⊗ R.
  A T-odd part (the magnetic spin Hall effect, Fermi-surface, ∝ τ) follows the opposite T rule and is not covered.
  Checked on the EuMn2Bi2 O0 / O1 / O3 tensors (groups with 6 / 2 / 2 primed operations): the residual σ − Pσ is
  1–3 (ħ/e) S/cm of an allowed scale of 130–220 near E_F under this rule, the whole tensor (125–208) with α and β
  exchanged for primed operations, and the T-odd sign would forbid every component.

P = (1/|G|) Σ_g D(g) projects onto the invariant tensors: a component is forbidden when its row of P vanishes;
σ − Pσ (the residual) also shows broken relations between allowed components (e.g. σ^z_xy = −σ^z_yx).
"""
from __future__ import annotations

from typing import Optional

import numpy as np

SYMPREC = 1e-3              # Å: positions (the relaxed cells' own precision)
MAG_SYMPREC = 0.05          # μB: moments - the moment tolerance of SKFitter's magnetic site classes
WARN_RATIO = 0.1            # a forbidden component above this fraction of the allowed scale: a warning
ABS_FLOOR = 10.0            # ... and above this size (S/cm for AHC, (ħ/e) S/cm for SHC): a group that forbids every
                            # component (P·T: AHC) has no allowed scale, and a P·T antiferromagnet's leftover AHC
                            # (EuMn2Bi2 O0 / O1 / O3: up to 0.1 / 1.3 / 1.6 S/cm near E_F, 2.7 / 7.5 over ±1.5 eV)
                            # is the sampling's, not a broken model's
FLAG_WINDOW_EV = 0.5        # the warning looks at |E − E_F| <= this (and at the energies a recipe's checks name):
                            # far from E_F the bands are fewer and the Fermi-sea sum noisier (EuMn2Bi2 O0 AHC: 0.4 at
                            # E_F, 5.9 within ±0.5 eV, 31 at the grid's edge, −1.49 eV) - reported there as a note
XYZ = "xyz"
AHC_NAMES = ["σ_yz", "σ_zx", "σ_xy"]                 # = Ω_x, Ω_y, Ω_z
SHC_RULE = ("SHC σ^s_αβ: α (current) and β (field) polar, s (spin) axial; the intrinsic (Fermi-sea) spin Hall "
            "conductivity that WannierBerri's static calculator returns is even under time reversal, so primed "
            "operations act as unprimed ones (det R · R⊗R⊗R, no exchange of α and β). A T-odd part (magnetic spin "
            "Hall effect, Fermi-surface, ∝ τ) would follow the opposite rule: not covered.")
AHC_RULE = ("AHC: (σ_yz, σ_zx, σ_xy) is an axial vector, odd under time reversal: primed operations act as "
            "−det R · R, unprimed as det R · R.")


def shc_name(i: int) -> str:
    """Component i of the flattened σ[current α, field β, spin s] (the result's tensor order) as σ^s_αβ."""
    a, b, s = np.unravel_index(int(i), (3, 3, 3))
    return f"σ^{XYZ[s]}_{XYZ[a]}{XYZ[b]}"


def magnetic_point_group(lattice, positions, elements, moments, symprec: float = SYMPREC,
                         mag_symprec: float = MAG_SYMPREC) -> dict:
    """The magnetic point group (spglib) of a crystal: lattice rows a_i (Å), reduced positions, element names (the
    atom types: sublattices are told apart by their moments), moments (μB, Cartesian, axial; zero for none).
    {operations: [(R (3, 3) Cartesian, primed)], n, primed, P, PT, T, text}."""
    import spglib
    lattice = np.asarray(lattice, float)
    types = {e: i for i, e in enumerate(dict.fromkeys(elements))}
    mag = np.asarray(moments, float).reshape(len(elements), 3)
    ds = spglib.get_magnetic_symmetry((lattice, np.asarray(positions, float), [types[e] for e in elements], mag),
                                      symprec=symprec, mag_symprec=mag_symprec, is_axial=True)
    if ds is None:
        raise ValueError(f"spglib found no symmetry: {spglib.get_error_message()}")
    A = lattice.T                                       # r = A x (x reduced)
    seen = {}
    for W, tr in zip(ds["rotations"], ds["time_reversals"]):
        R = A @ np.asarray(W, float) @ np.linalg.inv(A)
        key = (tuple(np.round(R, 6).ravel()), bool(tr))
        seen[key] = (np.round(R, 12), bool(tr))
    ops = [seen[k] for k in sorted(seen)]
    inv = [t for R, t in ops if np.allclose(R, -np.eye(3))]
    T = any(t for R, t in ops if np.allclose(R, np.eye(3)))
    out = {"operations": ops, "n": len(ops), "primed": sum(t for _, t in ops), "P": any(not t for t in inv),
           "PT": any(t for t in inv), "T": T, "symprec": symprec, "mag_symprec": mag_symprec}
    out["text"] = (f"{out['n']} operations ({out['primed']} with time reversal)"
                   + (", with T" if T else "") + (", with P" if out["P"] else "") + (", with P·T" if out["PT"] else ""))
    return out


def projector(ops, kind: str) -> np.ndarray:
    """P = (1/|G|) Σ_g D(g): AHC (3 × 3, on (σ_yz, σ_zx, σ_xy)) or SHC (27 × 27, on σ[α, β, s] flattened)."""
    if kind == "ahc":
        P = sum((-1.0 if t else 1.0) * np.linalg.det(R) * R for R, t in ops)
    elif kind == "shc":
        P = sum(np.linalg.det(R) * np.kron(np.kron(R, R), R) for R, t in ops)
    else:
        raise ValueError(f"kind: ahc or shc, not {kind!r}")
    return P / len(ops)


def forbidden_components(P, tol: float = 1e-6) -> list:
    return [i for i in range(P.shape[0]) if np.abs(P[i]).max() < tol]


def group_input(sym: Optional[dict], lattice) -> tuple:
    """(lattice, positions, elements, moments by source, why not) from the symmetrisation input of a Wannier run
    (engines.wannierberri.symmetry_from_recipes, with final_moments added from the DFT output when known)."""
    if not isinstance(sym, dict) or not sym.get("positions"):
        return None, None, None, {}, "the run's structure and moments are not known (no QE recipe with the run)"
    lat = sym.get("lattice") if sym.get("lattice") is not None else lattice
    if lat is None:
        return None, None, None, {}, "the run's cell is not known"
    elements = sym.get("elements") or sym.get("atom_name") or sym.get("labels")
    moms = {}
    if sym.get("final_moments") is not None and len(sym["final_moments"]) == len(elements):
        moms["final"] = np.asarray(sym["final_moments"], float)
    if sym.get("magmom") is not None and len(sym["magmom"]) == len(elements):
        moms["starting"] = np.asarray(sym["magmom"], float)
    if not moms:
        moms["starting"] = np.zeros((len(elements), 3))
    return np.asarray(lat, float), np.asarray(sym["positions"], float), list(elements), moms, None


MOMENTS_FROM = {"final": "the converged moments (the DFT output)",
                "starting": "the starting moments (the QE recipe)"}


def flag_window(E, half_width: float = FLAG_WINDOW_EV, energies=None):
    """The energies the warning looks at: |E − E_F| <= half_width, plus the grid point nearest each of ``energies``
    (E − E_F; the recipe's check energies) when one lies within half a grid step of it. Returns (mask, the energies
    taken, the energies not on the grid)."""
    E = np.asarray(E, float)
    mask = np.abs(E) <= float(half_width) + 1e-9
    step = float(np.min(np.diff(np.sort(E)))) if len(E) > 1 else 0.0
    taken, missed = [], []
    for e in energies or []:
        i = int(np.argmin(np.abs(E - float(e))))
        if abs(E[i] - float(e)) <= 0.5 * step + 1e-9:
            mask[i] = True
            taken.append(float(e))
        else:
            missed.append(float(e))
    return mask, taken, missed


def judge(E, forbidden_max, residual, allowed_scale, half_width: float = FLAG_WINDOW_EV, energies=None) -> dict:
    """The warning from the per-energy curves (data.symmetry_check): flagged when, inside the window (flag_window),
    the largest forbidden value or residual exceeds max(WARN_RATIO × the window's allowed scale, ABS_FLOOR). Outside
    the window the same test gives only a note. Works on a stored result's data as well."""
    E = np.asarray(E, float)
    f, r, a = (np.asarray(x, float) for x in (forbidden_max, residual, allowed_scale))
    mask, taken, missed = flag_window(E, half_width, energies)
    worst = np.maximum(f, r)

    def part(m):
        if not m.any():
            return None
        idx = np.flatnonzero(m)
        k = idx[int(np.argmax(worst[idx]))]
        scale = float(a[idx].max())
        val = float(worst[k])
        return {"worst": val, "efermi": float(E[k]), "allowed_scale": scale,
                "ratio": (val / scale) if scale > 0 else None,
                "over": bool(val > max(WARN_RATIO * scale, ABS_FLOOR))}
    inside, outside = part(mask), part(~mask)
    return {"window": {"half_width_eV": float(half_width), "energies_eV": taken, "not_on_grid_eV": missed,
                       "points": int(mask.sum())},
            "in_window": inside, "outside_window": outside,
            "flagged": bool(inside and inside["over"]), "note_outside": bool(outside and outside["over"])}


def check(kind: str, values, efermi, sym: Optional[dict], lattice=None, window: float = FLAG_WINDOW_EV,
          energies=None, group: Optional[dict] = None) -> dict:
    """The symmetry check of one unsymmetrised result: kind "ahc" (values (n_E, 3) = σ_yz, σ_zx, σ_xy) or "shc"
    (values (n_E, 3, 3, 3) = σ[E, current α, field β, spin s]). Returns engine_info's symmetry_check:
    {checked, why_not | group, moments_from, other_group?, rule, assumption?, allowed, forbidden, max_forbidden
    {value, component, efermi}, at_fermi {max_forbidden, allowed_scale}, allowed_scale, residual {value, efermi},
    ratio, flagged, per_energy {forbidden_max, residual, allowed_scale} (lists, for the data / recipe checks)}.
    The warning (flagged) looks only at the window (judge): |E − E_F| <= window and the ``energies`` a recipe's checks
    name; the largest values outside it are reported (outside_window, a note). ``group``: a magnetic point group as
    magnetic_point_group returns it, instead of the one from ``sym`` (tests)."""
    if group is not None:
        return _check(kind, values, efermi, {"given": group}, "given", window, energies)
    lat, pos, el, moms, why = group_input(sym, lattice)
    if why:
        return {"checked": False, "why_not": why}
    groups = {}
    for src, m in moms.items():
        try:
            groups[src] = magnetic_point_group(lat, pos, el, m)
        except Exception as exc:  # noqa: BLE001  (the result stands; the check says why it is missing)
            groups[src] = {"error": str(exc)}
    use = "final" if "final" in groups and "error" not in groups["final"] else "starting"
    g = groups.get(use) or {}
    if "error" in g or not g:
        return {"checked": False, "why_not": f"the magnetic group could not be found: {g.get('error')}"}
    return _check(kind, values, efermi, groups, use, window, energies)


def _check(kind, values, efermi, groups, use, window, energies) -> dict:
    g = groups[use]
    E = np.asarray(efermi, float)
    v = np.asarray(values, float).reshape(len(E), -1)
    P = projector(g["operations"], kind)
    names = AHC_NAMES if kind == "ahc" else [shc_name(i) for i in range(27)]
    fb = forbidden_components(P)
    al = [i for i in range(v.shape[1]) if i not in fb]
    res = v - v @ P.T                                    # the part outside the invariant tensors (per energy)
    f_e = np.abs(v[:, fb]).max(1) if fb else np.zeros(len(E))
    a_e = np.abs(v[:, al]).max(1) if al else np.zeros(len(E))
    r_e = np.abs(res).max(1)
    i0 = int(np.argmin(np.abs(E)))
    out = {"checked": True, "kind": kind, "group": g["text"], "operations": g["n"], "primed": g["primed"],
           "moments_from": MOMENTS_FROM.get(use, use), "symprec_angstrom": g.get("symprec"),
           "mag_symprec_muB": g.get("mag_symprec"),
           "rule": AHC_RULE if kind == "ahc" else SHC_RULE,
           "allowed": [names[i] for i in al], "forbidden": [names[i] for i in fb],
           "allowed_scale": float(a_e.max()) if al else 0.0,
           "at_fermi": {"efermi": float(E[i0]), "max_forbidden": float(f_e[i0]), "allowed_scale": float(a_e[i0]),
                        "residual": float(r_e[i0])},
           "per_energy": {"forbidden_max": f_e.tolist(), "residual": r_e.tolist(), "allowed_scale": a_e.tolist()}}
    if kind == "shc":
        out["assumption"] = ("intrinsic (Fermi-sea, T-even) spin Hall conductivity, as WannierBerri's static "
                             "calculator returns it; a T-odd (magnetic spin Hall, Fermi-surface) part is not covered")
    if fb:
        j = np.unravel_index(int(np.argmax(np.abs(v[:, fb]))), (len(E), len(fb)))
        out["max_forbidden"] = {"value": float(v[j[0], fb[j[1]]]), "component": names[fb[j[1]]],
                                "efermi": float(E[j[0]])}
    else:
        out["max_forbidden"] = None
    k = int(np.argmax(r_e))
    out["residual"] = {"value": float(r_e[k]), "efermi": float(E[k])}
    scale = out["allowed_scale"]
    worst = max(float(f_e.max()) if fb else 0.0, float(r_e.max()))
    out["ratio"] = (worst / scale) if scale > 0 else None
    j = judge(E, f_e, r_e, a_e, window, energies)
    for part in ("in_window", "outside_window"):           # the component behind each part's largest value
        q = j[part]
        if q is not None and fb:
            k = int(np.argmin(np.abs(E - q["efermi"])))
            c = fb[int(np.argmax(np.abs(v[k, fb])))]
            q["component"], q["value"] = names[c], float(v[k, c])
    out.update(j)
    out["flag_rule"] = (f"inside the window (|E − E_F| <= {float(window):g} eV and the recipe's check energies): "
                        f"largest forbidden or residual > max({WARN_RATIO:g} × the window's allowed scale, "
                        f"{ABS_FLOOR:g}); outside it the same test gives a note")
    other = [s for s in groups if s != use and s != "given"]
    if other:
        o = groups[other[0]]
        if "error" in o:
            out["other_group"] = {"moments_from": MOMENTS_FROM[other[0]], "error": o["error"]}
        else:
            same = sorted(map(_key, o["operations"])) == sorted(map(_key, g["operations"]))
            out["other_group"] = {"moments_from": MOMENTS_FROM[other[0]], "group": o["text"], "same": same}
            if not same:                                   # report both: the forbidden set the other group gives
                Po = projector(o["operations"], kind)
                out["other_group"]["forbidden"] = [names[i] for i in forbidden_components(Po)]
    return out


def _key(op):
    R, t = op
    return (tuple(np.round(R, 6).ravel()), t)


def summary_rows(c: dict, unit: str) -> list:
    """Rows of the result's summary."""
    if not c.get("checked"):
        return [("symmetry check", f"not made: {c.get('why_not')}")]
    rows = [("symmetry check: group", f"{c['group']} (from {c['moments_from']})")]
    if c.get("other_group") and not c["other_group"].get("same", True):
        rows.append(("symmetry check: other group", f"{c['other_group']['group']} from "
                                                     f"{c['other_group']['moments_from']} - not the same"))
    n_f, n_all = len(c["forbidden"]), len(c["forbidden"]) + len(c["allowed"])
    mf = c.get("max_forbidden")
    if mf:
        rows.append(("symmetry check: forbidden", f"{n_f} of {n_all} components; max |forbidden| {abs(mf['value']):.3g} "
                                                  f"{unit} ({mf['component']} at E − E_F = {mf['efermi']:+.3f} eV); "
                                                  f"at E_F {c['at_fermi']['max_forbidden']:.3g}"))
    else:
        rows.append(("symmetry check: forbidden", f"none of the {n_all} components"))
    w, q = c.get("window") or {}, c.get("in_window")
    if w:
        extra = (f" and {', '.join(f'{e:+g}' for e in w['energies_eV'])} eV" if w.get("energies_eV") else "")
        rows.append(("symmetry check: window", f"warning checked within ±{w['half_width_eV']:g} eV of E_F{extra} "
                                               f"({w['points']} points): " + (
                         f"largest {q['worst']:.3g} {unit} at {q['efermi']:+.3f} eV"
                         + (f" ({q['component']})" if q.get("component") else "")
                         + f", allowed up to {q['allowed_scale']:.4g} - "
                         + ("FLAGGED" if c.get("flagged") else "not flagged") if q else "no grid point in it")))
    rows.append(("symmetry check: scale", f"allowed components up to {c['allowed_scale']:.4g} {unit} "
                                          f"(at E_F {c['at_fermi']['allowed_scale']:.4g}); residual |σ − Pσ| up to "
                                          f"{c['residual']['value']:.3g} at {c['residual']['efermi']:+.3f} eV"))
    return rows


def _what(q: dict, unit: str) -> str:
    if q.get("component"):
        return f"{q['component']} = {q['value']:.3g} {unit} at E − E_F = {q['efermi']:+.3f} eV"
    return f"a residual of {q['worst']:.3g} {unit} at E − E_F = {q['efermi']:+.3f} eV"


def warning(c: dict, unit: str) -> Optional[str]:
    """The result's warning: only for the window (judge)."""
    if not c.get("checked") or not c.get("flagged"):
        return None
    q = c["in_window"]
    return (f"Symmetry check: the magnetic group ({c['group']}) forbids components that came out large within "
            f"±{c['window']['half_width_eV']:g} eV of E_F - {_what(q, unit)}, against allowed components up to "
            f"{q['allowed_scale']:.3g} {unit} there. Unsymmetrised results carry numerical artefacts (k-sampling, the "
            "degeneracy threshold, adaptive refinement); check the mesh and threshold near that energy.")


def note(c: dict, unit: str) -> Optional[str]:
    """A note (not a warning) when the largest forbidden value outside the window is above the threshold."""
    if not c.get("checked") or not c.get("note_outside"):
        return None
    q = c["outside_window"]
    return (f"Symmetry check, outside ±{c['window']['half_width_eV']:g} eV of E_F (not a warning): {_what(q, unit)}, "
            f"against allowed components up to {q['allowed_scale']:.3g} {unit} there - far from E_F the "
            "unsymmetrised Fermi-sea sum is noisier.")
