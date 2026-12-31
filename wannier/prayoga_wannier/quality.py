# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The quality report of a Wannier model - the analogue of SKFitter's fit report (design, section "Quality report").

    report = quality_report(model, hr_text=..., wout_summary=..., structure=..., dft=..., windows=..., efermi=...)

Measures: band error in the frozen window (model against the DFT bands along the path, or against the .eig on the
mesh), spreads, centres against the atoms, convergence, locality (|H(R)| against |R|, the range needed for a 1e-3 eV
cut-off), the imaginary part of H(R) for models without spin-orbit coupling, and for spinor models the spin
(Kramers) degeneracy: when the DFT states come in degenerate pairs (time reversal with inversion), whether the model
keeps them paired between the mesh points too (W4e). Warnings use the design's
thresholds (to be tuned on more examples); each is {code, message}.
"""
from __future__ import annotations

from typing import Mapping, Optional

import numpy as np

from prayoga_tb.bands import eigen, reciprocal
from prayoga_tb.wannier90 import BOHR, _real_space, parse_hr, parse_wsvec

THRESHOLDS = {
    "band_max_eV": 0.010, "band_rms_eV": 0.002,         # band error in the frozen window
    "spread_factor": 3.0,                                # a spread above 3 x the median ...
    "centre_fraction": 0.5,                              # a centre further than half the shortest bond from its atom
    "imag_fraction": 1e-2,                               # max |Im H| / max |H| without spin-orbit coupling
    "cutoff_eV": 1e-3,                                   # the hopping cut-off of the locality measure
    "edge_fraction": 0.9,                                # hoppings this far out (of the longest R) count as "at the edge"
    "pair_dft_eV": 1e-3,                                 # DFT states this close in pairs: Kramers-degenerate
    "spin_split_eV": 2e-3,                               # the model splitting such pairs by more: a warning
}


def model_bands(model, k_frac) -> np.ndarray:
    """Eigenvalues (eV, relative to the model's E_F) at fractional k-points: (nk, n_orbitals)."""
    B = reciprocal(model)
    return np.array([eigen(model, np.asarray(k) @ B) for k in np.atleast_2d(k_frac)])


def band_error(model_E: np.ndarray, dft_E: np.ndarray, window) -> dict:
    """Every DFT band state inside `window` ([lo, hi], same reference as the energies) matched to the nearest model
    band at the same k: the largest and the RMS difference (eV), and how many states were compared."""
    diffs = []
    for em, ed in zip(np.atleast_2d(model_E), np.atleast_2d(dft_E)):
        inside = ed[(ed >= window[0]) & (ed <= window[1])]
        for e in inside:
            diffs.append(np.min(np.abs(em - e)))
    if not diffs:
        return {"max": None, "rms": None, "states": 0}
    d = np.array(diffs)
    return {"max": float(d.max()), "rms": float(np.sqrt(np.mean(d ** 2))), "states": int(d.size)}


def paired(E: np.ndarray, tol: float) -> bool:
    """True when the sorted states at every k come in degenerate pairs (0-1, 2-3, ...) within tol."""
    E = np.sort(np.atleast_2d(np.asarray(E, float)), axis=1)
    if E.shape[1] < 2:
        return False
    n = E.shape[1] - E.shape[1] % 2
    return bool(np.abs(E[:, 1:n:2] - E[:, 0:n:2]).max() < tol)


def spin_degeneracy(model, dft_E: np.ndarray, k_dft, k_test=None, window=None,
                    tol: float = THRESHOLDS["pair_dft_eV"]) -> dict:
    """The Kramers degeneracy of a spinor model. expected: the DFT states (dft_E at k_dft) come in degenerate pairs;
    then the model's pair splittings |E_2i+1 - E_2i| at k_test (default k_dft) - zero for a model that keeps the
    symmetry, large when its spin-up and spin-down functions are not exact partners between the mesh points.
    window ([lo, hi], the model's energies): also the largest splitting of the pairs inside it (max_split_window).
    Returns {expected, dft_max_split, max_split, rms_split, worst_k, worst_pair, points[, max_split_window]} (eV)."""
    E = np.sort(np.atleast_2d(np.asarray(dft_E, float)), axis=1)
    n = E.shape[1] - E.shape[1] % 2
    dft_split = float(np.abs(E[:, 1:n:2] - E[:, 0:n:2]).max()) if n else None
    out = {"expected": bool(n and dft_split < tol), "dft_max_split": dft_split}
    if not out["expected"]:
        return out
    k = np.atleast_2d(np.asarray(k_dft if k_test is None else k_test, float))
    Em = np.sort(model_bands(model, k), axis=1)
    m = Em.shape[1] - Em.shape[1] % 2
    split = np.abs(Em[:, 1:m:2] - Em[:, 0:m:2])
    worst = np.unravel_index(int(np.argmax(split)), split.shape)
    out.update({"max_split": float(split.max()), "rms_split": float(np.sqrt(np.mean(split ** 2))),
                "worst_k": k[worst[0]].round(6).tolist(), "worst_pair": int(worst[1]) + 1, "points": int(len(k))})
    if window is not None:
        mid = 0.5 * (Em[:, 1:m:2] + Em[:, 0:m:2])
        inside = (mid >= window[0]) & (mid <= window[1])
        out["window"] = [float(window[0]), float(window[1])]
        out["max_split_window"] = float(split[inside].max()) if inside.any() else None
    return out


def _between(mesh_k: np.ndarray) -> np.ndarray:
    """Test points between the mesh points: each mesh point shifted by half a mesh step along every periodic axis."""
    k = np.asarray(mesh_k, float)
    steps = []
    for a in range(3):
        u = np.unique(np.round(np.mod(k[:, a], 1.0), 8))
        steps.append(0.5 / len(u) if len(u) > 1 else 0.0)
    return k + np.array(steps)


def shortest_bond(lattice, cart) -> float:
    """The shortest distance between two atoms (images included), Å."""
    L = np.asarray(lattice, float)
    C = np.asarray(cart, float)
    shifts = np.array([[a, b, c] for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)]) @ L
    best = np.inf
    for i in range(len(C)):
        for j in range(len(C)):
            d = np.linalg.norm(C[j] + shifts - C[i], axis=1)
            if i == j:
                d = d[d > 1e-8]
            if d.size:
                best = min(best, d.min())
    return float(best)


def centre_offsets(lattice, cart, centres) -> np.ndarray:
    """Distance of every Wannier centre to the nearest atom (images included), Å."""
    L = np.asarray(lattice, float)
    shifts = np.array([[a, b, c] for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)]) @ L
    C = np.asarray(cart, float)
    out = []
    for w in np.asarray(centres, float):
        out.append(min(np.linalg.norm(C + s - w, axis=1).min() for s in shifts))
    return np.array(out)


def locality(hr_text: str, lattice, wsvec_text: Optional[str] = None, cutoff: float = THRESHOLDS["cutoff_eV"]) -> dict:
    """max |H_mn(R)| per lattice vector against |R| (Å, sorted), the range needed for the cut-off, the largest
    hopping at the edge of the Wigner-Seitz supercell, and max |Im H| / max |H|."""
    nw, Rs, deg, H = parse_hr(hr_text)
    HR = _real_space(nw, Rs, deg, H, parse_wsvec(wsvec_text) if wsvec_text else None)
    L = np.asarray(lattice, float)
    rows = []
    for R, M in HR.items():
        if any(R):
            rows.append((float(np.linalg.norm(np.asarray(R) @ L)), float(np.abs(M).max())))
    rows.sort()
    dist = np.array([r for r, _ in rows])
    hmax = np.array([h for _, h in rows])
    rng = float(dist[hmax > cutoff].max()) if (hmax > cutoff).any() else 0.0
    edge = float(hmax[dist >= THRESHOLDS["edge_fraction"] * dist.max()].max()) if dist.size else 0.0
    allH = np.concatenate([M.ravel() for M in HR.values()])
    imag = float(np.abs(allH.imag).max() / max(np.abs(allH).max(), 1e-300))
    return {"distance": dist.tolist(), "max_hopping": hmax.tolist(), "range_for_cutoff": rng, "cutoff": cutoff,
            "edge_hopping": edge, "imag_fraction": imag, "n_R": len(HR), "num_wann": nw}


def quality_report(model, *, hr_text: str, wout_summary: Mapping, structure: Mapping, efermi: float = 0.0,
                   windows: Optional[Mapping] = None, dft_path: Optional[Mapping] = None,
                   dft_mesh: Optional[Mapping] = None, wsvec_text: Optional[str] = None, spinor: bool = False) -> dict:
    """The report of one spin channel (a collinear run gives one per channel).

    structure  {"lattice": Å, "cart": Å (atoms)}
    windows    the recipe's windows relative to E_F ({"outer": [...], "frozen": [...]}); none: isolated bands
    dft_path   {"k_frac": (nk, 3), "energies": (nk, nb) eV absolute} - the DFT bands along the path (route A)
    dft_mesh   {"k_frac": ..., "energies": ...} - the .eig on the mesh (route B, when there is no path)
    """
    T = THRESHOLDS
    rep: dict = {"warnings": [], "thresholds": dict(T)}
    warn = lambda code, msg: rep["warnings"].append({"code": code, "message": msg})  # noqa: E731

    frozen = None
    if windows and windows.get("frozen"):
        frozen = list(windows["frozen"])
    elif not windows:                                    # isolated bands: compare all the model's bands
        frozen = None
    for name, data in (("path", dft_path), ("mesh", dft_mesh)):
        if data is None:
            continue
        Em = model_bands(model, data["k_frac"])
        Ed = np.asarray(data["energies"], float) - efermi
        # isolated bands: every DFT state in the model's energy range is a target band (they are separated from the
        # rest by gaps); with disentanglement only the frozen window is reproduced exactly
        win = frozen if frozen is not None else [float(Em.min()) - 0.05, float(Em.max()) + 0.05]
        err = band_error(Em, Ed, win)
        err["window"] = win
        rep[f"band_error_{name}"] = err
        if err["max"] is not None and (err["max"] > T["band_max_eV"] or err["rms"] > T["band_rms_eV"]):
            warn("bands.error", f"band error in the frozen window ({name}): largest {err['max'] * 1000:.1f} meV, "
                 f"RMS {err['rms'] * 1000:.1f} meV (thresholds {T['band_max_eV'] * 1000:.0f} / "
                 f"{T['band_rms_eV'] * 1000:.0f} meV)")

    if spinor:                                           # Kramers pairs (W4e): along the path, else between mesh points
        src = dft_path if dft_path is not None else dft_mesh
        if src is not None:
            sd = spin_degeneracy(model, np.asarray(src["energies"], float) - efermi, src["k_frac"],
                                 k_test=None if dft_path is not None else _between(src["k_frac"]), window=frozen)
            sd["where"] = "path" if dft_path is not None else "between mesh points"
            rep["spin_degeneracy"] = sd
            if sd["expected"] and sd["max_split"] > T["spin_split_eV"]:
                where = "along the path" if dft_path is not None else "between the mesh points"
                warn("spin.degeneracy", f"the DFT states come in degenerate pairs (time reversal with inversion), but "
                     f"the model splits them by up to {sd['max_split'] * 1000:.1f} meV {where} "
                     f"(RMS {sd['rms_split'] * 1000:.2f} meV"
                     + (f"; {sd['max_split_window'] * 1000:.1f} meV in the frozen window"
                        if sd.get("max_split_window") is not None else "")
                     + "): its spin-up and spin-down functions are not exact "
                     "partners there. A finer mesh or a converged localisation helps; field splittings smaller than "
                     "this are not resolved by the model.")

    s = dict(wout_summary)
    unit2 = BOHR ** 2 if s.get("length_unit") == "Bohr" else 1.0          # spreads in Å²
    spreads = np.array([w["spread"] for w in s.get("wannier", [])]) * unit2
    rep["spreads"] = {"each": spreads.tolist(), **{k: v * unit2 for k, v in s.get("omega", {}).items()}}
    lat, cart = np.asarray(structure["lattice"], float), np.asarray(structure["cart"], float)
    bond = shortest_bond(lat, cart)
    rep["shortest_bond"] = bond
    if spreads.size:
        med = float(np.median(spreads))
        big = [i + 1 for i, x in enumerate(spreads) if x > T["spread_factor"] * med or x > bond ** 2]
        if big:
            warn("spread.large", f"Wannier function(s) {', '.join(map(str, big))}: spread above "
                 f"{T['spread_factor']:g} x the median ({med:.2f} Å²) or above the square of the shortest bond "
                 f"({bond ** 2:.2f} Å²) - poorly localised")
    centres = np.array([w["centre"] for w in s.get("wannier", [])]) * (BOHR if s.get("length_unit") == "Bohr" else 1)
    if centres.size:
        off = centre_offsets(lat, cart, centres)
        rep["centre_offsets"] = off.tolist()
        far = [i + 1 for i, x in enumerate(off) if x > T["centre_fraction"] * bond]
        if far:
            warn("centres.far", f"Wannier centre(s) {', '.join(map(str, far))} more than half the shortest bond "
                 f"({bond:.2f} Å) from any atom (fine for bond-centred functions such as sp3 in silicon)")
    rep["converged"] = {"localisation": s.get("converged"), "disentanglement": s.get("dis_converged")}
    if s.get("dis_converged") is False:
        if s.get("dis_from_previous_run"):
            warn("dis.not_converged", "the disentanglement of the run this one restarts did not converge (a restart "
                 "from the .chk continues only the localisation): run again with a larger iterations.disentangle")
        else:
            warn("dis.not_converged", "the disentanglement did not converge: run again with a larger "
                 "iterations.disentangle (a restart from the .chk continues only the localisation)")
    if not s.get("converged"):
        warn("loc.not_converged", "the localisation did not converge: raise iterations.localise and restart")

    loc = locality(hr_text, lat, wsvec_text)
    rep["locality"] = loc
    if loc["edge_hopping"] > T["cutoff_eV"]:
        warn("locality.edge", f"hoppings of {loc['edge_hopping'] * 1000:.1f} meV at the edge of the Wigner-Seitz "
             "supercell: the k-mesh is too coarse for this model's range - use a finer mesh")
    if not spinor and loc["imag_fraction"] > T["imag_fraction"]:
        warn("hr.imaginary", f"imaginary part of H(R) up to {loc['imag_fraction']:.1e} of its largest element "
             "without spin-orbit coupling: often a mesh that does not match the nscf, or a broken symmetry")
    return rep
