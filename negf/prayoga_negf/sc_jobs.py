# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Superconducting contacts as NEGF Transport jobs (phase SC1): the spec, its checks, and the sweeps.

Two calculations use the BdG devices of :mod:`prayoga_negf.sc`:

* ``sc_conductance`` - the differential conductance G(V) of a normal probe lead (Andreev / BTK, units of 2e^2/h)
  at one setting of field, gate and chemical potential, with N, R_ee, R_he (and the electron / hole transmissions
  into a second normal lead);
* ``sc_map`` - G(V, X) for X one of
    ``B``      |B| along x, y, z or the direction (theta, phi) of the measurements (G(V_d, B) maps),
    ``angle``  the angle of a field of fixed |B| in the XY, XZ or YZ plane (angle sweeps),
    ``gate``   a gate potential on a range of device cells (G(V_d, V_TG) maps),
    ``mu``     the chemical potential everywhere.

Angles follow the measurements: phi is the polar angle from Z (the wire), theta the azimuth from X towards Y
(:func:`prayoga_negf.sc.b_spherical`). Energies in the spec are in meV (gaps are sub-meV), fields in tesla, bias in mV;
the bias V is the energy eV of the incoming electron (the probe at V, the superconductor grounded).

The spec part (``spec["superconductivity"]``, defaults in ``SC_DEFAULTS``)::

    {"contacts": [{"name": "Pd", "delta_meV": 0.2, "phase_deg": 0, "Tc_K": null, "Bc_T": null | [x, y, z],
                   "mu_meV": 0, "law": "gl" | "pair_breaking",
                   "axes_deg": null | {"tilt_deg": 0, "azimuth_deg": 0, "roll_deg": 0},   # axes of Bc_T (SC4)
                   "response_T2": null | [[3 x 3]]}],                 # M directly, r = B^T M B (SC4, wins)
     "left": "normal" | <contact index>, "right": "normal" | <contact index>,      # the two leads
     "regions": [{"cells": [first, last + 1], "contact": <index>}],              # proximitized device cells
     "probe": null | 0 | 1,                                                       # normal lead of G (null: the first)
     "g": 2.0023 | [[3 x 3]] | {"Te": 2.0 | [[3 x 3]]},                          # g-tensor (per element)
     "B_T": [x, y, z], "peierls": true,                                           # field (Zeeman always; orbital opt.)
     "mu_meV": 0, "gate": {"cells": null | [a, b], "V_meV": 0},
     "temperature_K": 0,                                                          # gap(T) and thermal smearing of G
     "charging_energy_meV": 0,                                                    # E_C: kept with the run (SC3)
     "bias": {"min_mV": -1, "max_mV": 1, "n": 201},
     "sweep": {"variable": "B" | "angle" | "gate" | "mu", "min": 0, "max": 2, "n": 21,
               "direction": "x" | "y" | "z" | "angles", "theta_deg": 0, "phi_deg": 0,   # variable B
               "plane": "XY" | "XZ" | "YZ", "B_T": 0.9},                                # variable angle
     "gap": false}                                                                # the wire's BdG gap at each X

The charging energy is a parameter of the model now; the coherent scattering of SC1 does not use it (Coulomb blockade
needs the rate equations of phase SC3) and the result says so.

Phase SC4 adds: a contact's field ``law`` ("gl": sqrt(1 - r), "pair_breaking": 1 - r) and its field response,
r = B^T M B in the wire's frame, from critical fields along rotated axes (``axes_deg``: tilt, azimuth, roll) or a
3 x 3 matrix M (``response_T2``, T^-2); the wire's ``orientation``
{"tilt_deg", "azimuth_deg"} in the magnet's frame (fields, sweeps and angles stay in the magnet's frame; the model and
the contacts see B' = R^T B); and in ``cb``: ``island`` "levels" (discrete levels, SC3) or "dense" (a metallic island,
orthodox theory, junction conductances ``G_L`` / ``G_R`` in 2e^2/h), ``mode`` "gate" (G(V_g, V)) or "field" (G(V, X)
over ``sweep`` - B or angle - at the gate ``gate_fixed_mV``).

Phase SC5 adds, in ``cb``: the bias split ``eta`` (mu_L = eta V, mu_R = -(1 - eta) V; 0.5 = symmetric) and a
field-dependent gate charge ``gate_Q_per_T2`` (null or a symmetric 3 x 3 matrix Q, e per T^2): n_g(B) = n_g + B^T Q B
with B in the wire's frame (as for the contacts' M; the magnet's frame without an ``orientation``) - the field shifts
the island's chemical potential like a small gate voltage.
"""
from __future__ import annotations

import copy
import os
import time

import numpy as np

from .figures_ctx import save_fig

SC_CALCULATIONS = ("sc_conductance", "sc_map", "sc_abs", "sc_ldos", "cb_map")
METHODS = ("coherent", "tunnel")
WIRE_DOS = ("bdg", "bcs")
MAX_PHASE_POINTS = 721
SWEEP_VARIABLES = ("B", "angle", "gate", "mu")
DIRECTIONS = ("x", "y", "z", "angles")
UNITS = {"B": "T", "angle": "deg", "gate": "meV", "mu": "meV"}
MAX_BIAS_POINTS = 20001
MAX_SWEEP_POINTS = 2001

SC_DEFAULTS = {
    "contacts": [{"name": "contact", "delta_meV": 0.2, "phase_deg": 0.0, "Tc_K": None, "Bc_T": None, "mu_meV": 0.0,
                  "law": "gl"}],
    # phase SC4: the wire's axis in the magnet's frame (tilt from Z, azimuth from X towards Y)
    "orientation": {"tilt_deg": 0.0, "azimuth_deg": 0.0},
    "left": "normal",
    "right": 0,
    "regions": [],
    "probe": None,
    "g": 2.0023193,
    "B_T": [0.0, 0.0, 0.0],
    "peierls": True,
    "mu_meV": 0.0,
    "gate": {"cells": None, "V_meV": 0.0},
    "temperature_K": 0.0,
    "charging_energy_meV": 0.0,
    "bias": {"min_mV": -1.0, "max_mV": 1.0, "n": 201},
    "sweep": {"variable": "B", "min": 0.0, "max": 2.0, "n": 21, "direction": "z", "theta_deg": 0.0, "phi_deg": 0.0,
              "plane": "XY", "B_T": 0.9},
    "gap": False,
    # phase SC2 ------------------------------------------------------------------------------------------------
    # method: "coherent" (tier 1, BdG scattering, the probe is a normal lead) or "tunnel" (tier 2: a BCS-Dynes
    # contact tunnels weakly into the wire, whose density of states comes from the BdG model or is a BCS one)
    "method": "coherent",
    "tunnel": {"probe_contact": 0, "gamma_meV": 0.005, "G_N": 0.2, "wire": "bdg", "wire_contact": 0,
               "wire_gamma_meV": 0.0, "cells": [0, 1], "dE_meV": 0.005},
    # sc_abs: Andreev levels and supercurrent of the closed wire as the phase of one contact advances
    "abs": {"contact": 1, "phase_min_deg": 0.0, "phase_max_deg": 360.0, "n": 37, "levels": 12, "map": False},
    # sc_ldos: the electron BdG LDOS on every site at one energy
    "ldos": {"energy_meV": 0.0},
    # cb_map (phase SC3): Coulomb diamonds from constant-interaction rate equations (prayoga_negf.coulomb); the
    # charging energy is charging_energy_meV, the leads are left / right (normal or a contact's BCS gap)
    "cb": {"levels": "model", "manual_meV": [0.0, 0.0, 0.5, 0.5], "n_levels": 6, "lever_arm": 0.1, "n0": 0.0,
           "gate_mV": {"min": -20.0, "max": 20.0, "n": 81}, "gamma_L_ueV": 1.0, "gamma_R_ueV": 1.0,
           "rates": "constant", "dynes_meV": 0.01,
           # phase SC4: a dense-level (metallic) island, and maps over the field at a fixed gate
           "island": "levels", "G_L": 0.3, "G_R": 0.3, "mode": "gate", "gate_fixed_mV": 0.0,
           # phase SC5: bias split and a field-dependent gate charge n_g(B) = n_g + B^T Q B (Q in e / T^2, or null)
           "eta": 0.5, "gate_Q_per_T2": None},
}
CONTACT_DEFAULTS = SC_DEFAULTS["contacts"][0]


def merged_sc(p: dict | None) -> dict:
    """The superconductivity part with every default filled in."""
    out = copy.deepcopy(SC_DEFAULTS)
    for k, v in (p or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = copy.deepcopy(v)
    if isinstance(out.get("contacts"), list):
        out["contacts"] = [{**CONTACT_DEFAULTS, **c} if isinstance(c, dict) else c for c in out["contacts"]]
    return out


def _num(x) -> float:
    v = float(x)
    if not np.isfinite(v):
        raise ValueError
    return v


def _vec3(x) -> list:
    v = [_num(a) for a in x]
    if len(v) != 3:
        raise ValueError
    return v


def _g_ok(g) -> bool:
    try:
        a = np.asarray(g, dtype=float)
    except (TypeError, ValueError):
        return False
    return bool(a.shape in ((), (3, 3)) and np.all(np.isfinite(a)))


def lead_contact(p: dict, side: str):
    """The contact index of a lead ("left" / "right"), or None for a normal lead."""
    v = p[side]
    return None if v in (None, "normal") else int(v)


def _response_problems(c: dict, n: int) -> list:
    """Problems of a contact's critical-field axes (axes_deg) or field-response matrix (response_T2)."""
    errs, ax, M = [], c.get("axes_deg"), c.get("response_T2")
    if ax is not None:
        try:
            t = _num(ax.get("tilt_deg", 0)); _num(ax.get("azimuth_deg", 0)); _num(ax.get("roll_deg", 0))
            if not 0 <= t <= 180:
                errs.append(f"contact {n + 1}: the critical-field axes' tilt is 0 … 180° from z")
        except (AttributeError, TypeError, ValueError):
            errs.append(f"contact {n + 1}: axes_deg is {{tilt_deg, azimuth_deg, roll_deg}} (numbers) or null")
        if c.get("Bc_T") is None and M is None:
            errs.append(f"contact {n + 1}: rotated critical-field axes need the critical fields Bc_T")
    if M is not None:
        try:
            A = np.array([[_num(v) for v in row] for row in M], float)
            if A.shape != (3, 3):
                raise ValueError
            if not np.allclose(A, A.T, rtol=1e-6, atol=1e-9):
                errs.append(f"contact {n + 1}: the field-response matrix must be symmetric")
            elif np.linalg.eigvalsh(A).min() < -1e-9 * max(1.0, float(np.abs(A).max())):
                errs.append(f"contact {n + 1}: the field-response matrix must be positive semi-definite "
                            "(no field direction strengthens the gap)")
        except (TypeError, ValueError):
            errs.append(f"contact {n + 1}: response_T2 is a 3 x 3 matrix of numbers (T^-2) or null")
    return errs


def validate_sc(p: dict, calculation: str, length: int) -> list:
    """Every problem of a merged superconductivity part (an empty list: fine)."""
    errs = []
    contacts = p.get("contacts")
    if not isinstance(contacts, list) or not contacts:
        errs.append("superconductivity: at least one contact (a superconductor)")
        contacts = []
    for n, c in enumerate(contacts):
        try:
            if not isinstance(c, dict):
                raise ValueError
            if _num(c["delta_meV"]) < 0:
                errs.append(f"contact {n + 1}: the gap cannot be negative")
            _num(c["phase_deg"]), _num(c["mu_meV"])
            if c.get("Tc_K") is not None and _num(c["Tc_K"]) <= 0:
                errs.append(f"contact {n + 1}: Tc above 0 K (or none)")
            if c.get("Bc_T") is not None and min(_vec3(c["Bc_T"])) <= 0:
                errs.append(f"contact {n + 1}: critical fields above 0 T (or none)")
            if c.get("law", "gl") not in ("gl", "pair_breaking"):
                errs.append(f"contact {n + 1}: law 'gl' (sqrt(1 - r)) or 'pair_breaking' (1 - r)")
            errs += _response_problems(c, n)
        except (TypeError, ValueError, KeyError):
            errs.append(f"contact {n + 1}: delta_meV, phase_deg, mu_meV are numbers; Tc_K a number or null; "
                        "Bc_T [x, y, z] or null")
    for side in ("left", "right"):
        v = p.get(side)
        if v not in (None, "normal") and not (isinstance(v, int) and 0 <= v < len(contacts)):
            errs.append(f"superconductivity.{side}: 'normal' or the index of a contact")
    sc_leads = [s for s in ("left", "right") if p.get(s) not in (None, "normal")]
    method = p.get("method", "coherent")
    if method not in METHODS:
        errs.append(f"superconductivity.method: one of {METHODS}")
    if len(sc_leads) == 2 and calculation in ("sc_conductance", "sc_map") and method == "coherent":
        errs.append("both leads are superconducting: the coherent G(V) needs a normal probe lead - use the tunnel "
                    "method (tier 2, a BCS contact tunnelling into the wire) or the Andreev levels / supercurrent "
                    "calculation for an S-wire-S (Josephson) junction")
    probe = p.get("probe")
    if probe is not None:
        if probe not in (0, 1):
            errs.append("superconductivity.probe: 0 (left), 1 (right) or null")
        elif p.get(("left", "right")[probe]) not in (None, "normal"):
            errs.append("superconductivity.probe: the probe lead must be a normal lead")
    regions = p.get("regions")
    if not isinstance(regions, list):
        errs.append("superconductivity.regions: a list")
        regions = []
    spans = []
    for n, r in enumerate(regions):
        try:
            a, b = int(r["cells"][0]), int(r["cells"][1])
            k = int(r["contact"])
            if not (0 <= a < b <= length):
                errs.append(f"region {n + 1}: cells [first, last + 1) within 0 … {length}")
            if not (0 <= k < len(contacts)):
                errs.append(f"region {n + 1}: no contact {k + 1}")
            spans.append((a, b))
        except (TypeError, ValueError, KeyError, IndexError):
            errs.append(f"region {n + 1}: cells [first, last + 1] and a contact index")
    spans.sort()
    if any(s[1] > t[0] for s, t in zip(spans, spans[1:])):
        errs.append("regions overlap")
    if not _g_ok(p.get("g")) and not (isinstance(p.get("g"), dict) and p["g"]
                                      and all(_g_ok(v) for v in p["g"].values())):
        errs.append("superconductivity.g: a number, a 3x3 matrix, or {element: number | 3x3}")
    try:
        _vec3(p["B_T"])
        _num(p["mu_meV"])
        if _num(p["temperature_K"]) < 0:
            errs.append("superconductivity.temperature_K: 0 or more")
        if _num(p["charging_energy_meV"]) < 0:
            errs.append("superconductivity.charging_energy_meV: 0 or more")
        _num(p["gate"]["V_meV"])
        gc = p["gate"].get("cells")
        if gc is not None and not (0 <= int(gc[0]) < int(gc[1]) <= length):
            errs.append(f"superconductivity.gate.cells: [first, last + 1) within 0 … {length}, or null (all)")
    except (TypeError, ValueError, KeyError, IndexError):
        errs.append("superconductivity: B_T [x, y, z]; mu_meV, temperature_K, charging_energy_meV, gate.V_meV numbers")
    try:
        o = p.get("orientation") or {}
        if not 0 <= _num(o.get("tilt_deg", 0)) <= 180:
            errs.append("superconductivity.orientation.tilt_deg: 0 … 180 (from Z)")
        _num(o.get("azimuth_deg", 0))
    except (TypeError, ValueError):
        errs.append("superconductivity.orientation: tilt_deg and azimuth_deg (numbers)")
    try:
        b = p["bias"]
        if not (_num(b["max_mV"]) > _num(b["min_mV"])) or not (2 <= int(b["n"]) <= MAX_BIAS_POINTS):
            errs.append(f"superconductivity.bias: max_mV > min_mV and 2 <= n <= {MAX_BIAS_POINTS}")
    except (TypeError, ValueError, KeyError):
        errs.append("superconductivity.bias: min_mV, max_mV, n")
    if method == "tunnel" and calculation in ("sc_conductance", "sc_map"):
        errs += _validate_tunnel(p, contacts, length)
    if calculation == "sc_abs":
        errs += _validate_abs(p, contacts)
    if calculation == "cb_map":
        errs += _validate_cb(p)
    if calculation == "sc_ldos":
        try:
            _num(p["ldos"]["energy_meV"])
        except (TypeError, ValueError, KeyError):
            errs.append("superconductivity.ldos.energy_meV: a number")
    field_cb = calculation == "cb_map" and (p.get("cb") or {}).get("mode") == "field"
    if field_cb and (p.get("sweep") or {}).get("variable") not in ("B", "angle"):
        errs.append("Coulomb maps over the field: the sweep is |B| or the field angle (gate maps: cb.mode 'gate')")
    if calculation == "sc_map" or field_cb or (calculation == "sc_abs" and (p.get("abs") or {}).get("map")):
        w = p.get("sweep") or {}
        try:
            if w["variable"] not in SWEEP_VARIABLES:
                errs.append(f"sweep.variable: one of {SWEEP_VARIABLES}")
            if not (_num(w["max"]) != _num(w["min"])) or not (2 <= int(w["n"]) <= MAX_SWEEP_POINTS):
                errs.append(f"sweep: max != min and 2 <= n <= {MAX_SWEEP_POINTS}")
            if w["variable"] == "B":
                if w["direction"] not in DIRECTIONS:
                    errs.append(f"sweep.direction: one of {DIRECTIONS}")
                _num(w["theta_deg"]), _num(w["phi_deg"])
            if w["variable"] == "angle":
                from .sc import PLANES
                if w["plane"] not in PLANES:
                    errs.append(f"sweep.plane: one of {tuple(PLANES)}")
                _num(w["B_T"])
        except (TypeError, ValueError, KeyError):
            errs.append("sweep: variable, min, max, n (+ direction for B, plane and B_T for angle)")
    return errs


def _validate_tunnel(p: dict, contacts: list, length: int) -> list:
    errs = []
    tn = p.get("tunnel") or {}
    try:
        if not (0 <= int(tn["probe_contact"]) < len(contacts)):
            errs.append("tunnel.probe_contact: the index of a contact (the tunnelling superconductor)")
        if _num(tn["gamma_meV"]) < 0 or _num(tn["wire_gamma_meV"]) < 0:
            errs.append("tunnel: Dynes broadenings of 0 or more")
        if not _num(tn["G_N"]) > 0:
            errs.append("tunnel.G_N: the normal-state tunnel conductance (2e^2/h) above 0")
        if tn["wire"] not in WIRE_DOS:
            errs.append(f"tunnel.wire: one of {WIRE_DOS}")
        elif tn["wire"] == "bcs" and not (0 <= int(tn["wire_contact"]) < len(contacts)):
            errs.append("tunnel.wire_contact: the index of a contact (the second superconductor)")
        elif tn["wire"] == "bdg":
            a, b = int(tn["cells"][0]), int(tn["cells"][1])
            if not (0 <= a < b <= length):
                errs.append(f"tunnel.cells: [first, last + 1) within 0 … {length} (where the probe tunnels in)")
        if not _num(tn["dE_meV"]) > 0:
            errs.append("tunnel.dE_meV above 0")
    except (TypeError, ValueError, KeyError, IndexError):
        errs.append("tunnel: probe_contact, gamma_meV, G_N, wire (bdg | bcs), wire_contact, wire_gamma_meV, cells, dE_meV")
    return errs


def _validate_abs(p: dict, contacts: list) -> list:
    errs = []
    a = p.get("abs") or {}
    try:
        k = int(a["contact"])
        if not (0 <= k < len(contacts)):
            errs.append("abs.contact: the index of the contact whose phase is advanced")
        elif not any(int(r["contact"]) == k for r in p.get("regions") or []):
            errs.append("abs.contact: no proximitized region uses this contact (the closed wire has no leads: "
                        "give the two superconductors as regions)")
        if len({int(r["contact"]) for r in p.get("regions") or []}) < 2:
            errs.append("Andreev levels need two superconducting regions with different contacts (S-wire-S)")
        _num(a["phase_min_deg"]), _num(a["phase_max_deg"])
        if not (2 <= int(a["n"]) <= MAX_PHASE_POINTS):
            errs.append(f"abs.n: 2 … {MAX_PHASE_POINTS} phases")
        if not (1 <= int(a["levels"]) <= 200):
            errs.append("abs.levels: 1 … 200")
    except (TypeError, ValueError, KeyError, IndexError):
        errs.append("abs: contact, phase_min_deg, phase_max_deg, n, levels")
    return errs


def _validate_cb(p: dict) -> list:
    from .coulomb import MAX_LEVELS
    errs = []
    c = p.get("cb") or {}
    try:
        if not _num(p["charging_energy_meV"]) > 0:
            errs.append("Coulomb diamonds need a charging energy above 0 (step 4)")
        if c["levels"] not in ("model", "manual"):
            errs.append("cb.levels: model or manual")
        elif c["levels"] == "manual":
            lv = [_num(x) for x in c["manual_meV"]]
            if not 1 <= len(lv) <= MAX_LEVELS:
                errs.append(f"cb.manual_meV: 1 … {MAX_LEVELS} levels (meV; a spin-degenerate level twice)")
        elif not 1 <= int(c["n_levels"]) <= MAX_LEVELS:
            errs.append(f"cb.n_levels: 1 … {MAX_LEVELS}")
        if not _num(c["lever_arm"]) > 0:
            errs.append("cb.lever_arm above 0")
        _num(c["n0"])
        g = c["gate_mV"]
        if not (_num(g["max"]) > _num(g["min"])) or not (2 <= int(g["n"]) <= MAX_SWEEP_POINTS):
            errs.append(f"cb.gate_mV: max > min and 2 <= n <= {MAX_SWEEP_POINTS}")
        if not (_num(c["gamma_L_ueV"]) > 0 and _num(c["gamma_R_ueV"]) > 0):
            errs.append("cb: tunnel rates gamma_L_ueV, gamma_R_ueV above 0")
        if c["rates"] not in ("constant", "wavefunction"):
            errs.append("cb.rates: constant or wavefunction")
        if c["rates"] == "wavefunction" and c["levels"] == "manual":
            errs.append("cb.rates: wavefunction weights need the levels from the model")
        if _num(c["dynes_meV"]) < 0:
            errs.append("cb.dynes_meV: 0 or more")
        if c.get("island", "levels") not in ("levels", "dense"):
            errs.append("cb.island: levels (discrete) or dense (a metallic island)")
        if c.get("island") == "dense" and not (_num(c["G_L"]) > 0 and _num(c["G_R"]) > 0):
            errs.append("cb: junction conductances G_L, G_R above 0 (2e^2/h)")
        if c.get("mode", "gate") not in ("gate", "field"):
            errs.append("cb.mode: gate (G(V_g, V)) or field (G(V, B or angle) at a fixed gate)")
        _num(c.get("gate_fixed_mV", 0.0))
        if not 0.0 < _num(c.get("eta", 0.5)) < 1.0:
            errs.append("cb.eta: the bias split, between 0 and 1 (0.5 = symmetric)")
        errs += _gate_q_problems(c.get("gate_Q_per_T2"))
    except (TypeError, ValueError, KeyError):
        errs.append("cb: levels, manual_meV, n_levels, lever_arm, n0, gate_mV {min, max, n}, gamma_L_ueV, gamma_R_ueV, "
                    "rates, dynes_meV")
    return errs


def _gate_q_problems(Q) -> list:
    if Q is None:
        return []
    try:
        A = np.array([[_num(v) for v in row] for row in Q], float)
        if A.shape != (3, 3):
            raise ValueError
    except (TypeError, ValueError):
        return ["cb.gate_Q_per_T2: a 3 x 3 matrix of numbers (e per T^2) or null"]
    if not np.allclose(A, A.T, rtol=1e-6, atol=1e-12):
        return ["cb.gate_Q_per_T2 must be symmetric (only the symmetric part of Q enters B^T Q B)"]
    return []


def gate_shift(c: dict, B) -> float:
    """The field's gate-charge offset B^T Q B (e) of ``cb.gate_Q_per_T2`` (0 without Q); B in T, wire's frame."""
    Q = c.get("gate_Q_per_T2")
    if Q is None:
        return 0.0
    b = np.asarray(B, float).reshape(3)
    return float(b @ np.array(Q, float) @ b)


def probe_lead(p: dict) -> int:
    if p.get("probe") is not None:
        return int(p["probe"])
    return 0 if lead_contact(p, "left") is None else 1


# == from the spec to sc.SC =====================================================================================
def contact_of(c: dict):
    from .sc import Contact
    return Contact(delta=float(c["delta_meV"]) * 1e-3, phase=np.radians(float(c["phase_deg"])),
                   Tc=None if c.get("Tc_K") is None else float(c["Tc_K"]),
                   Bc=None if c.get("Bc_T") is None else [float(x) for x in c["Bc_T"]], mu=float(c["mu_meV"]) * 1e-3,
                   law=c.get("law") or "gl", axes=_axes_of(c),
                   response=None if c.get("response_T2") is None else [[float(v) for v in row] for row in c["response_T2"]])


def _axes_of(c: dict):
    ax = c.get("axes_deg")
    if not ax:
        return None
    t, a, r = (float(ax.get(k, 0) or 0) for k in ("tilt_deg", "azimuth_deg", "roll_deg"))
    return None if t == 0 and r == 0 else (t, a, r)


def _g_param(g):
    if isinstance(g, dict):
        return {el: np.asarray(v, float) for el, v in g.items()}
    return np.asarray(g, float)


def gate_function(cells, V_eV: float, t_axis: int):
    if V_eV == 0.0:
        return None
    if cells is None:
        return lambda site: V_eV
    a, b = int(cells[0]), int(cells[1])
    return lambda site: V_eV if a <= site.tag[t_axis] < b else 0.0


def rotation_of(p: dict):
    """The wire's rotation (sc.wire_rotation), or None for a wire along Z."""
    from .sc import wire_rotation
    o = p.get("orientation") or {}
    t, a = float(o.get("tilt_deg", 0) or 0), float(o.get("azimuth_deg", 0) or 0)
    return None if t == 0 else wire_rotation(t, a)


def wire_field(p: dict, B) -> tuple:
    """A field of the magnet (T) in the wire's frame, as sc.SC.B takes it."""
    from .sc import to_wire
    return tuple(float(x) for x in to_wire(B, rotation_of(p)))


def base_sc(p: dict, t_axis: int):
    """The sc.SC of the spec's fixed settings (the sweep changes one of them)."""
    from .sc import SC, Region
    contacts = [contact_of(c) for c in p["contacts"]]
    leads = {}
    for k, side in enumerate(("left", "right")):
        ci = lead_contact(p, side)
        if ci is not None:
            leads[k] = contacts[ci]
    regions = [Region(cells=(int(r["cells"][0]), int(r["cells"][1])), contact=contacts[int(r["contact"])])
               for r in p["regions"]]
    return SC(mu=float(p["mu_meV"]) * 1e-3, B=wire_field(p, [float(x) for x in p["B_T"]]), g=_g_param(p["g"]),
              peierls=bool(p["peierls"]), T=float(p["temperature_K"]),
              V=gate_function(p["gate"].get("cells"), float(p["gate"]["V_meV"]) * 1e-3, t_axis),
              regions=regions, leads=leads)


def direction_vector(w: dict) -> np.ndarray:
    from .sc import b_spherical
    d = w["direction"]
    if d in ("x", "y", "z"):
        return np.eye(3)["xyz".index(d)]
    return b_spherical(1.0, float(w["theta_deg"]), float(w["phi_deg"]))


def sweep_points(p: dict, sc0, t_axis: int):
    """[(x, sc.SC)] for the map's sweep."""
    from .sc import b_in_plane
    w = p["sweep"]
    xs = np.linspace(float(w["min"]), float(w["max"]), int(w["n"]))
    v = w["variable"]
    out = []
    for x in xs:
        if v == "B":
            sc = sc0.replace(B=wire_field(p, x * direction_vector(w)))
        elif v == "angle":
            sc = sc0.replace(B=wire_field(p, b_in_plane(w["plane"], float(w["B_T"]), x)))
        elif v == "gate":
            sc = sc0.replace(V=gate_function(p["gate"].get("cells"), x * 1e-3, t_axis))
        else:
            sc = sc0.replace(mu=x * 1e-3)
        out.append((float(x), sc))
    return xs, out


def sweep_label(p: dict) -> str:
    w = p["sweep"]
    v = w["variable"]
    if v == "B":
        d = w["direction"]
        where = f"along {d}" if d != "angles" else f"at θ = {w['theta_deg']}°, φ = {w['phi_deg']}°"
        return f"|B| (T) {where}"
    if v == "angle":
        from .sc import PLANES
        pl = PLANES[w["plane"]]
        return f"{'θ' if pl['swept'] == 'theta' else 'φ'} (°) in the {w['plane']} plane, |B| = {w['B_T']} T"
    if v == "gate":
        c = p["gate"].get("cells")
        return "gate potential (meV)" + (f" on cells {c[0]}…{int(c[1]) - 1}" if c else " on the device")
    return "μ (meV)"


# == size ==========================================================================================================
def sc_device_orbitals(model, s: dict) -> int:
    """Orbitals of the BdG scattering region (electrons and holes, both spins)."""
    from .jobs import device_model
    from .sc import spinful_model
    dm = spinful_model(device_model(model, s))
    cells = int(s["length"])
    for a in range(3):
        if a != s["transport_axis"]:
            cells *= int(s["cells"].get(a, 1))
    return 2 * cells * sum(dm.norbs(i) for i in range(dm.n_sites))


def map_points(s: dict) -> int:
    p = s["superconductivity"]
    if s["calculation"] == "sc_ldos":
        return 1
    if s["calculation"] == "cb_map":
        n = int(p["sweep"]["n"]) if p["cb"].get("mode") == "field" else int(p["cb"]["gate_mV"]["n"])
        return n * int(p["bias"]["n"])
    if s["calculation"] == "sc_abs":
        n = int(p["abs"]["n"])
        return n * int(p["sweep"]["n"]) if p["abs"].get("map") else n
    n = int(p["bias"]["n"])
    return n * int(p["sweep"]["n"]) if s["calculation"] == "sc_map" else n


# == running =====================================================================================================
def _wire_gap(model, s, sc, p) -> float | None:
    """The proximitized wire's BdG gap (meV) with the first region's contact (or the superconducting lead's)."""
    from .sc import bdg_gap
    if model.non_orthogonal:
        return None
    if p["regions"]:
        c = contact_of(p["contacts"][int(p["regions"][0]["contact"])])
    else:
        ci = lead_contact(p, "left")
        ci = lead_contact(p, "right") if ci is None else ci
        if ci is None:
            return None
        c = contact_of(p["contacts"][ci])
    return 1e3 * bdg_gap(model, s["transport_axis"], s["cells"], sc.replace(V=None), c, nk=201)


def run_sc(s: dict, model, out: str, result: dict, progress=None, cancelled=None, log=print) -> dict:
    """Run a superconducting calculation on ``model`` (the device's model: supercell applied); fills ``result``."""
    from .jobs import _figure, _write_csv
    from .observables import Cancelled
    from .sc import andreev_conductance, device, thermal_smear

    p = s["superconductivity"]
    if s["calculation"] == "sc_abs":
        return run_abs(s, model, out, result, progress, cancelled, log)
    if s["calculation"] == "sc_ldos":
        return run_ldos(s, model, out, result, progress, cancelled, log)
    if s["calculation"] == "cb_map":
        return run_cb(s, model, out, result, progress, cancelled, log)
    if p.get("method") == "tunnel":
        return run_tunnel(s, model, out, result, progress, cancelled, log)
    t = int(s["transport_axis"])
    sc_leads = [k for k, side in enumerate(("left", "right")) if lead_contact(p, side) is not None]
    builder, info = device(model, t, s["length"], s["cells"], s["lead_cells"], sc_leads=sc_leads)
    fsyst = builder.finalized()
    nonorth = bool(info["non_orthogonal"])
    probe = probe_lead(p)
    sc0 = base_sc(p, t)
    V = np.linspace(float(p["bias"]["min_mV"]), float(p["bias"]["max_mV"]), int(p["bias"]["n"]))
    E = V * 1e-3
    T = float(p["temperature_K"])
    log(f"[NEGF-SC] BdG device: {len(fsyst.sites)} sites, {info['orbitals']} orbitals; leads "
        f"{['normal' if k not in sc_leads else 'superconducting' for k in range(2)]}, probe lead {probe}")

    def check():
        if cancelled is not None and cancelled():
            raise Cancelled("Stopped by the user")

    def contact_gaps(sc):
        return [round(1e3 * contact_of(c).gap(sc.B, sc.T), 6) for c in p["contacts"]]

    result.update({"device": {"sites": len(fsyst.sites), "orbitals": info["orbitals"], "bdg": True},
                   "probe": probe, "sc_leads": sc_leads, "V": V.tolist(), "temperature_K": T,
                   "charging_energy_meV": float(p["charging_energy_meV"]),
                   "notes": ["Coherent BdG scattering (tier 1): the charging energy is kept with the run and enters "
                             "with the rate equations of phase SC3."] if float(p["charging_energy_meV"]) else []})
    if s["calculation"] == "sc_conductance":
        r = andreev_conductance(fsyst, E, sc0, lead=probe, non_orthogonal=nonorth)
        if progress:
            progress(len(E), len(E))
        GT = thermal_smear(E, r["G"], T)
        result.update({k: r[k].tolist() for k in ("G", "N", "R_ee", "R_he", "T_ee", "T_he")})
        result.update({"G_T": GT.tolist(), "B": list(sc0.B), "contact_gaps_meV": contact_gaps(sc0)})
        if p.get("gap"):
            result["wire_gap_meV"] = _wire_gap(model, s, sc0, p)
        _write_csv(os.path.join(out, "sc_conductance.csv"),
                   ["V_mV", "G_2e2_h", "G_T_2e2_h", "N", "R_ee", "R_he", "T_ee", "T_he"],
                   [V, r["G"], GT, r["N"], r["R_ee"], r["R_he"], r["T_ee"], r["T_he"]])
        fig = _figure()
        ax = fig.add_subplot(111)
        ax.plot(V, r["G"], color="#2e213e", lw=1.4, label="T = 0")
        if T > 0:
            ax.plot(V, GT, color="#eb6834", lw=1.2, label=f"T = {T:g} K")
        ax.set_xlabel("Bias V (mV)")
        ax.set_ylabel("dI/dV (2e$^2$/h)")
        ax.set_title(s["name"] or "Conductance with superconducting contacts")
        ax.grid(True, ls=":", alpha=0.6)
        ax.legend(frameon=False)
        fig.tight_layout()
        save_fig(fig, os.path.join(out, "sc_conductance.png"))
        result["files"].update({"csv": "sc_conductance.csv", "png": "sc_conductance.png"})
        return result

    xs, points = sweep_points(p, sc0, t)
    G = np.zeros((len(xs), len(E)))
    GT = np.zeros_like(G)
    Rhe = np.zeros_like(G)
    gaps, cgaps, Bs = [], [], []
    total = len(xs) * len(E)
    for n, (x, sc) in enumerate(points):
        check()

        def prog(done, _tot, n=n):
            if progress:
                progress(n * len(E) + done, total)
        r = _conductance(fsyst, E, sc, probe, nonorth, prog, check)
        G[n], Rhe[n] = r["G"], r["R_he"]
        GT[n] = thermal_smear(E, r["G"], T)
        Bs.append([float(b) for b in sc.B])
        cgaps.append(contact_gaps(sc))
        if p.get("gap"):
            gaps.append(_wire_gap(model, s, sc, p))
        log(f"[NEGF-SC] {p['sweep']['variable']} = {x:g} {UNITS[p['sweep']['variable']]} ({n + 1}/{len(xs)})")
    result.update({"variable": p["sweep"]["variable"], "unit": UNITS[p["sweep"]["variable"]], "label": sweep_label(p),
                   "X": xs.tolist(), "G": G.tolist(), "G_T": GT.tolist(), "R_he": Rhe.tolist(), "B_vectors": Bs,
                   "contact_gaps_meV": cgaps})
    if gaps:
        result["wire_gap_meV"] = gaps
    head = ["X"] + [f"G(V={v:.6g} mV)" for v in V]
    np.savetxt(os.path.join(out, "sc_map.csv"), np.column_stack([xs, GT if T > 0 else G]), delimiter=",",
               header=",".join(head), comments="")
    fig = _figure()
    ax = fig.add_subplot(111)
    im = ax.pcolormesh(V, xs, GT if T > 0 else G, shading="nearest", cmap="magma")
    fig.colorbar(im, ax=ax, label="dI/dV (2e$^2$/h)")
    ax.set_xlabel("Bias V (mV)")
    ax.set_ylabel(sweep_label(p))
    ax.set_title(s["name"] or "Conductance map")
    fig.tight_layout()
    save_fig(fig, os.path.join(out, "sc_map.png"))
    result["files"].update({"csv": "sc_map.csv", "png": "sc_map.png"})
    return result


def _conductance(fsyst, E, sc, probe, nonorth, prog, check):
    from .sc import andreev_conductance
    out = {k: np.zeros(len(E)) for k in ("G", "R_he")}
    step = max(1, len(E) // 20)
    for a in range(0, len(E), step):
        check()
        r = andreev_conductance(fsyst, E[a:a + step], sc, lead=probe, non_orthogonal=nonorth)
        out["G"][a:a + step], out["R_he"][a:a + step] = r["G"], r["R_he"]
        prog(min(a + step, len(E)), len(E))
    return out


def run_sc_job(s: dict, model, out: str, run_id: str, t0: float, progress, cancelled, log) -> dict:
    """The jobs.run_job branch of the superconducting calculations."""
    import json
    from .jobs import _versions, device_model, model_hash
    result = {"run_id": run_id, "name": s["name"], "calculation": s["calculation"], "spec": s,
              "model": {"hash": model_hash(model), "source": model.source, "n_sites": model.n_sites,
                        "spinful": model.spinful, "soc": model.soc, "magnetic": model.is_magnetic,
                        "non_orthogonal": model.non_orthogonal},
              "spin_degeneracy": 1, "versions": _versions(), "files": {}}
    run_sc(s, device_model(model, s), out, result, progress=progress, cancelled=cancelled, log=log)
    o = s["superconductivity"].get("orientation") or {}
    if float(o.get("tilt_deg", 0) or 0):
        result["orientation"] = {"tilt_deg": float(o["tilt_deg"]), "azimuth_deg": float(o.get("azimuth_deg", 0) or 0)}
        result.setdefault("notes", []).append(
            f"The wire is tilted {o['tilt_deg']}° from Z (azimuth {o.get('azimuth_deg', 0)}°): fields and angles are the "
            "magnet's; the model and the contacts' critical fields act on the field in the wire's frame (B_vectors).")
    result["seconds"] = round(time.time() - t0, 3)
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1, default=str)
    result["files"]["result"] = "result.json"
    result["out_dir"] = out
    log(f"[NEGF] {s['calculation']} finished in {result['seconds']} s -> {out}")
    return result


# == phase SC2: tunnel spectroscopy, Andreev levels and supercurrent, BdG LDOS =====================================
def _checker(cancelled):
    from .observables import Cancelled

    def check():
        if cancelled is not None and cancelled():
            raise Cancelled("Stopped by the user")
    return check


def _contact_gaps(p, sc):
    return [round(1e3 * contact_of(c).gap(sc.B, sc.T), 6) for c in p["contacts"]]


def _points(s, p, sc0, t):
    if s["calculation"] == "sc_map" or (s["calculation"] == "sc_abs" and p["abs"].get("map")):
        return sweep_points(p, sc0, t)
    return None, [(None, sc0)]


def run_tunnel(s, model, out, result, progress=None, cancelled=None, log=print) -> dict:
    """Tier 2: dI/dV of a BCS-Dynes contact tunnelling into the wire (sc.tunnel_conductance); the wire's density of
    states is the electron BdG LDOS of the device on the tunnel cells (normalized to its normal state), or a second
    BCS-Dynes superconductor (an S-I-S junction)."""
    from .jobs import _figure, _write_csv
    from .sc import bcs_dos, device, site_indices, tunnel_conductance, wire_dos
    check = _checker(cancelled)
    p, tn = s["superconductivity"], s["superconductivity"]["tunnel"]
    t = int(s["transport_axis"])
    T = float(p["temperature_K"])
    sc0 = base_sc(p, t)
    V = np.linspace(float(p["bias"]["min_mV"]), float(p["bias"]["max_mV"]), int(p["bias"]["n"]))
    kT = 8.617333262e-2 * T                                      # meV
    gam = float(tn["gamma_meV"])
    emax = float(np.max(np.abs(V))) + 10 * kT + 4 * gam + 0.02
    dE = float(tn["dE_meV"])
    Ec = np.arange(-emax, emax + 0.5 * dE, dE)                   # the wire's DOS (BdG: one LDOS per energy)
    step = min(dE, (V[1] - V[0]) / 4 if len(V) > 1 else dE, 0.002)
    step = max(step, 2 * emax / 200000)
    Ef = np.arange(-emax, emax + 0.5 * step, step)               # the integration grid
    probe = contact_of(p["contacts"][int(tn["probe_contact"])])
    fsyst = sites = None
    nonorth = False
    if tn["wire"] == "bdg":
        sc_leads = [k for k, side in enumerate(("left", "right")) if lead_contact(p, side) is not None]
        builder, info = device(model, t, s["length"], s["cells"], s["lead_cells"], sc_leads=sc_leads)
        fsyst = builder.finalized()
        nonorth = bool(info["non_orthogonal"])
        sites = site_indices(fsyst, t, tn["cells"])
        log(f"[NEGF-SC] tunnel spectroscopy: BdG device {len(fsyst.sites)} sites; the probe tunnels into "
            f"{len(sites)} sites (cells {tn['cells'][0]}…{int(tn['cells'][1]) - 1}); {len(Ec)} energies per point")
    else:
        wc = contact_of(p["contacts"][int(tn["wire_contact"])])
        log("[NEGF-SC] tunnel spectroscopy: S-I-S (two BCS-Dynes superconductors)")
    xs, points = _points(s, p, sc0, t)
    G, dos, cg = [], [], []
    for n, (x, sc) in enumerate(points):
        check()
        dc = 1e3 * probe.gap(sc.B, sc.T)
        if tn["wire"] == "bdg":
            nw = wire_dos(fsyst, Ec, sc, sites, nonorth, check)
            if float(tn["wire_gamma_meV"]) > 0:                  # extra Lorentzian broadening of the wire's states
                g2 = float(tn["wire_gamma_meV"])
                ker = g2 / np.pi / ((Ec[:, None] - Ec[None, :]) ** 2 + g2 ** 2) * dE
                nw = (ker @ nw) / ker.sum(axis=1)
        else:
            nw = bcs_dos(Ec, 1e3 * wc.gap(sc.B, sc.T), float(tn["wire_gamma_meV"]))
        nf = np.interp(Ef, Ec, nw) if tn["wire"] == "bdg" else bcs_dos(Ef, 1e3 * wc.gap(sc.B, sc.T), float(tn["wire_gamma_meV"]))
        r = tunnel_conductance(V, Ef, nf, dc, gam, T)
        G.append(float(tn["G_N"]) * r["G"])
        dos.append(nw)
        cg.append(_contact_gaps(p, sc))
        if progress:
            progress(n + 1, len(points))
        if x is not None:
            log(f"[NEGF-SC] {p['sweep']['variable']} = {x:g} {UNITS[p['sweep']['variable']]} ({n + 1}/{len(points)})")
    G = np.array(G)
    result.update({"method": "tunnel", "V": V.tolist(), "temperature_K": T, "probe_contact": int(tn["probe_contact"]),
                   "wire": tn["wire"], "G_N": float(tn["G_N"]), "dos_E": Ec.tolist(),
                   "charging_energy_meV": float(p["charging_energy_meV"]),
                   "notes": ["Tunnel spectroscopy (tier 2): weak coupling, sequential tunnelling; the charging energy "
                             "enters with the rate equations of phase SC3."] if float(p["charging_energy_meV"]) else []})
    if fsyst is not None:
        result["device"] = {"sites": len(fsyst.sites), "orbitals": 2 * sum(si.family.norbs // 2 for si in fsyst.sites),
                            "bdg": True, "tunnel_sites": len(sites)}
    if xs is None:
        result.update({"G": G[0].tolist(), "G_T": G[0].tolist(), "dos": dos[0].tolist(), "contact_gaps_meV": cg[0],
                       "B": list(sc0.B)})
        _write_csv(os.path.join(out, "sc_conductance.csv"), ["V_mV", "dIdV_2e2_h"], [V, G[0]])
        fig = _figure()
        ax = fig.add_subplot(111)
        ax.plot(V, G[0], color="#2e213e", lw=1.4)
        ax.set_xlabel("Bias V (mV)")
        ax.set_ylabel("dI/dV (2e$^2$/h)")
        ax.set_title(s["name"] or "Tunnel spectroscopy")
        ax.grid(True, ls=":", alpha=0.6)
        fig.tight_layout()
        save_fig(fig, os.path.join(out, "sc_conductance.png"))
        result["files"].update({"csv": "sc_conductance.csv", "png": "sc_conductance.png"})
        return result
    result.update({"variable": p["sweep"]["variable"], "unit": UNITS[p["sweep"]["variable"]], "label": sweep_label(p),
                   "X": xs.tolist(), "G": G.tolist(), "G_T": G.tolist(), "contact_gaps_meV": cg,
                   "B_vectors": [[float(b) for b in sc.B] for _, sc in points]})
    _map_files(s, out, result, V, xs, G, p)
    return result


def _map_files(s, out, result, V, xs, G, p):
    from .jobs import _figure
    head = ["X"] + [f"G(V={v:.6g} mV)" for v in V]
    np.savetxt(os.path.join(out, "sc_map.csv"), np.column_stack([xs, G]), delimiter=",", header=",".join(head),
               comments="")
    fig = _figure()
    ax = fig.add_subplot(111)
    im = ax.pcolormesh(V, xs, G, shading="nearest", cmap="magma")
    fig.colorbar(im, ax=ax, label="dI/dV (2e$^2$/h)")
    ax.set_xlabel("Bias V (mV)")
    ax.set_ylabel(sweep_label(p))
    ax.set_title(s["name"] or "Conductance map")
    fig.tight_layout()
    save_fig(fig, os.path.join(out, "sc_map.png"))
    result["files"].update({"csv": "sc_map.csv", "png": "sc_map.png"})


def run_abs(s, model, out, result, progress=None, cancelled=None, log=print) -> dict:
    """Andreev levels E(phi) and the supercurrent I(phi) of the closed wire (no leads): the regions are the two
    superconductors; the phase of ``abs.contact`` advances. With ``abs.map``: the critical current at each point of
    the sweep (I_c vs B, angle, gate or mu)."""
    from .jobs import _figure, _write_csv
    from .sc import closed_wire, josephson
    check = _checker(cancelled)
    if model.non_orthogonal:
        raise ValueError("Andreev levels and supercurrent: non-orthogonal models are not supported yet (the closed "
                         "wire's spectrum needs the overlap) - use an orthogonal fit or a Wannier model.")
    p, a = s["superconductivity"], s["superconductivity"]["abs"]
    t = int(s["transport_axis"])
    sc0 = base_sc(p, t)
    k = int(a["contact"])
    fs = closed_wire(model, t, s["length"], s["cells"])[0].finalized()
    n_orb = sum(si.family.norbs for si in fs.sites)
    if n_orb > 12000:
        raise ValueError(f"Andreev levels: the closed wire has {n_orb} BdG orbitals; at most 12000 (dense "
                         "diagonalization) - a shorter or thinner wire, please.")
    phases = np.linspace(float(a["phase_min_deg"]), float(a["phase_max_deg"]), int(a["n"]))
    T = float(p["temperature_K"])
    log(f"[NEGF-SC] Andreev levels: closed wire, {len(fs.sites)} sites, {n_orb} BdG orbitals, {len(phases)} phases")
    xs, points = _points(s, p, sc0, t)
    Ic, Is, Es = [], [], []
    for n, (x, sc) in enumerate(points):
        c = next(r.contact for r, rp in zip(sc.regions, p["regions"]) if int(rp["contact"]) == k)
        r = josephson(fs, sc, c, np.radians(phases), T=T, levels=int(a["levels"]), check=check)
        Is.append(r["I"] * 1e9)
        Es.append(r["E"] * 1e3)
        Ic.append(float(np.max(np.abs(r["I"]))) * 1e9)
        if progress:
            progress(n + 1, len(points))
    result.update({"device": {"sites": len(fs.sites), "orbitals": n_orb, "bdg": True, "closed": True},
                   "phase_deg": phases.tolist(), "temperature_K": T, "contact": k,
                   "contact_gaps_meV": _contact_gaps(p, sc0)})
    if xs is None:
        result.update({"E_meV": Es[0].tolist(), "I_nA": Is[0].tolist(), "Ic_nA": Ic[0]})
        _write_csv(os.path.join(out, "sc_abs.csv"), ["phase_deg", "I_nA"] + [f"E{m + 1}_meV" for m in range(Es[0].shape[1])],
                   [phases, Is[0]] + [Es[0][:, m] for m in range(Es[0].shape[1])])
        fig = _figure()
        ax = fig.add_subplot(211)
        ax.plot(phases, Es[0], color="#2e213e", lw=1.0)
        ax.plot(phases, -Es[0], color="#2e213e", lw=1.0)
        ax.set_ylabel("E (meV)")
        ax.set_title(s["name"] or "Andreev levels and supercurrent")
        ax2 = fig.add_subplot(212)
        ax2.plot(phases, Is[0], color="#eb6834", lw=1.4)
        ax2.set_xlabel("phase difference φ (°)")
        ax2.set_ylabel("I (nA)")
        for x_ in (ax, ax2):
            x_.grid(True, ls=":", alpha=0.6)
        fig.tight_layout()
        save_fig(fig, os.path.join(out, "sc_abs.png"))
        result["files"].update({"csv": "sc_abs.csv", "png": "sc_abs.png"})
        return result
    result.update({"variable": p["sweep"]["variable"], "unit": UNITS[p["sweep"]["variable"]], "label": sweep_label(p),
                   "X": xs.tolist(), "Ic_nA": Ic, "I_nA": [i.tolist() for i in Is],
                   "E0_meV": [float(e[:, 0].min()) for e in Es]})
    _write_csv(os.path.join(out, "sc_ic.csv"), ["X", "Ic_nA", "lowest_level_meV"], [xs, np.array(Ic), np.array(result["E0_meV"])])
    fig = _figure()
    ax = fig.add_subplot(111)
    ax.plot(xs, Ic, color="#2e213e", marker="o", ms=3)
    ax.set_xlabel(sweep_label(p))
    ax.set_ylabel("I$_c$ (nA)")
    ax.set_title(s["name"] or "Critical current")
    ax.grid(True, ls=":", alpha=0.6)
    fig.tight_layout()
    save_fig(fig, os.path.join(out, "sc_ic.png"))
    result["files"].update({"csv": "sc_ic.csv", "png": "sc_ic.png"})
    return result


def run_ldos(s, model, out, result, progress=None, cancelled=None, log=print) -> dict:
    """The electron BdG LDOS on every site of the device at one energy (zero-energy weight at a wire's ends)."""
    from .jobs import _figure, _write_csv
    from .sc import device, electron_ldos
    p = s["superconductivity"]
    t = int(s["transport_axis"])
    sc_leads = [k for k, side in enumerate(("left", "right")) if lead_contact(p, side) is not None]
    builder, info = device(model, t, s["length"], s["cells"], s["lead_cells"], sc_leads=sc_leads)
    fsyst = builder.finalized()
    e = float(p["ldos"]["energy_meV"])
    rho = electron_ldos(fsyst, e * 1e-3, base_sc(p, t), bool(info["non_orthogonal"]))
    pos = np.array([si.pos for si in fsyst.sites], float)
    if progress:
        progress(1, 1)
    result.update({"device": {"sites": len(fsyst.sites), "orbitals": info["orbitals"], "bdg": True},
                   "energy_meV": e, "positions": pos.tolist(), "ldos": rho.tolist(),
                   "contact_gaps_meV": _contact_gaps(p, base_sc(p, t))})
    _write_csv(os.path.join(out, "sc_ldos.csv"), ["x_A", "y_A", "z_A", "electron_ldos_per_eV"],
               [pos[:, 0], pos[:, 1], pos[:, 2], rho])
    spread = [np.ptp(pos[:, a]) for a in range(3)]
    x, y = sorted(range(3), key=lambda a: -spread[a])[:2]
    fig = _figure()
    ax = fig.add_subplot(111)
    sc_ = ax.scatter(pos[:, x], pos[:, y], c=rho, s=18, cmap="magma")
    fig.colorbar(sc_, ax=ax, label="electron LDOS (states / eV)")
    ax.set_xlabel(f"{'xyz'[x]} (Å)")
    ax.set_ylabel(f"{'xyz'[y]} (Å)")
    ax.set_title((s["name"] or "BdG LDOS") + f" at E = {e:g} meV")
    fig.tight_layout()
    save_fig(fig, os.path.join(out, "sc_ldos.png"))
    result["files"].update({"csv": "sc_ldos.csv", "png": "sc_ldos.png"})
    return result


# == phase SC3: Coulomb diamonds ====================================================================================
def run_cb(s, model, out, result, progress=None, cancelled=None, log=print) -> dict:
    """Coulomb maps from rate equations (prayoga_negf.coulomb): discrete levels of the closed wire (or entered) or a
    dense-level island, the charging energy, a gate lever arm, BCS-Dynes leads; over the gate (G(V_g, V)) or over
    the field or its angle at a fixed gate (G(V, X), the leads' gaps following the field)."""
    from .coulomb import RateModel, diamond_map, island_conductance, levels_from_model, G0, E_CHARGE, HBAR_EVS
    check = _checker(cancelled)
    p, c = s["superconductivity"], s["superconductivity"]["cb"]
    t = int(s["transport_axis"])
    sc0 = base_sc(p, t)
    E_C = float(p["charging_energy_meV"])
    T = float(p["temperature_K"])
    dyn = float(c["dynes_meV"])
    dense = c.get("island", "levels") == "dense"
    field = c.get("mode", "gate") == "field"
    eta = float(c.get("eta", 0.5))
    V = np.linspace(float(p["bias"]["min_mV"]), float(p["bias"]["max_mV"]), int(p["bias"]["n"]))
    sides = [lead_contact(p, side) for side in ("left", "right")]

    def gaps_at(sc):
        return [0.0 if ci is None else 1e3 * contact_of(p["contacts"][ci]).gap(sc.B, sc.T) for ci in sides]

    def levels_at(sc):
        if c["levels"] == "manual":
            return np.array([float(x) for x in c["manual_meV"]]), None, None
        return levels_from_model(model, t, s["length"], s["cells"], sc, int(c["n_levels"]),
                                 non_orthogonal=bool(model.non_orthogonal))

    def rates_unit():
        g0 = max(float(c["gamma_L_ueV"]), float(c["gamma_R_ueV"])) * 1e-6
        return g0, E_CHARGE * g0 / HBAR_EVS * 1e9

    def levels_G(eps, wl, wr, ng, gL, gR):
        wL, wR = (wl, wr) if (c["rates"] == "wavefunction" and wl is not None) else (None, None)
        rm = RateModel(eps, E_C, wL, wR)
        g0, unit = rates_unit()
        I = np.array([unit * rm.current(ng, v, T, float(c["gamma_L_ueV"]) * 1e-6 / g0,
                                        float(c["gamma_R_ueV"]) * 1e-6 / g0, gL, gR, dyn, eta=eta) for v in V])
        return (np.gradient(I, V * 1e-3) * 1e-9 / G0 if len(V) > 2 else np.zeros_like(I)), rm

    notes = ["Sequential tunnelling (rate equations, Gamma << kT); coherent processes (cotunnelling, Andreev, Kondo) are "
             "not included."]
    if dense:
        notes.append("Dense levels (a metallic island, orthodox theory): the island's Zeeman splitting does not move "
                     "the charging thresholds; G tends to the junctions' series conductance at high bias.")
    if eta != 0.5:
        notes.append(f"Bias split eta = {eta:g}: mu_L = eta V, mu_R = -(1 - eta) V.")
    if c.get("gate_Q_per_T2") is not None:
        notes.append("Field-dependent gate charge n_g(B) = n_g + B^T Q B (B in the wire's frame).")
    if field:
        ng = float(c["lever_arm"]) * float(c["gate_fixed_mV"]) / E_C + float(c["n0"])
        xs, points = sweep_points(p, sc0, t)
        G, cg, lg, lv, ngs = [], [], [], [], []
        for n, (x, sc) in enumerate(points):
            check()
            gL, gR = gaps_at(sc)
            ngx = ng + gate_shift(c, sc.B)
            ngs.append(round(ngx, 8))
            if dense:
                G.append(island_conductance(ngx, V, E_C, gL, gR, float(c["G_L"]), float(c["G_R"]), T, dyn, eta=eta))
            else:
                eps, wl, wr = levels_at(sc)
                lv.append([float(e) for e in eps])
                G.append(levels_G(eps, wl, wr, ngx, gL, gR)[0])
            cg.append([round(1e3 * contact_of(cc).gap(sc.B, sc.T), 6) for cc in p["contacts"]])
            lg.append([round(gL, 6), round(gR, 6)])
            if progress:
                progress(n + 1, len(points))
        G = np.array(G)
        log(f"[NEGF-SC] Coulomb map over {sweep_label(p)} at V_g = {c['gate_fixed_mV']} mV (n_g = {ng:.4f}), "
            f"{'dense-level island' if dense else 'discrete levels'}")
        result.update({"mode": "field", "variable": p["sweep"]["variable"], "unit": UNITS[p["sweep"]["variable"]],
                       "label": sweep_label(p), "X": xs.tolist(), "V": V.tolist(), "G": G.tolist(), "G_T": G.tolist(),
                       "contact_gaps_meV": cg, "lead_gaps_meV": lg, "n_g": ng, "n_g_per_point": ngs, "eta": eta,
                       "E_C_meV": E_C,
                       "island": "dense" if dense else "levels", "temperature_K": T, "method": "coulomb",
                       "notes": notes})
        if lv:
            result["levels_meV_per_point"] = lv
        _map_files(s, out, result, V, xs, G, p)
        result["device"] = {"levels_from": "dense island" if dense else c["levels"]}
        return result

    g = c["gate_mV"]
    Vg = np.linspace(float(g["min"]), float(g["max"]), int(g["n"]))
    gaps = gaps_at(sc0)
    dng = gate_shift(c, sc0.B)
    if dense:
        Gm, N0 = [], []
        for a, vg in enumerate(Vg):
            check()
            ng = float(c["lever_arm"]) * vg / E_C + float(c["n0"]) + dng
            Gm.append(island_conductance(ng, V, E_C, gaps[0], gaps[1], float(c["G_L"]), float(c["G_R"]), T, dyn,
                                         eta=eta))
            N0.append(int(np.round(ng)))
            if progress:
                progress(a + 1, len(Vg))
        r = {"G": np.array(Gm), "I_nA": None, "N0": N0}
        eps = np.array([])
        log(f"[NEGF-SC] Coulomb diamonds of a dense-level island, E_C = {E_C} meV, junctions {c['G_L']}, {c['G_R']} "
            "x 2e^2/h")
    else:
        eps, wl, wr = levels_at(sc0)
        if c["levels"] == "manual":
            log(f"[NEGF-SC] Coulomb diamonds: {len(eps)} levels entered")
        else:
            log(f"[NEGF-SC] Coulomb diamonds: the {len(eps)} levels of the closed wire nearest mu: "
                f"{', '.join(f'{e:.4g}' for e in eps)} meV")
            result["level_weights"] = {"left": [float(x) for x in wl], "right": [float(x) for x in wr]}
        wL, wR = (wl, wr) if c["rates"] == "wavefunction" else (None, None)
        rm = RateModel(eps, E_C, wL, wR)
        r = diamond_map(rm, Vg, V, float(c["lever_arm"]), float(c["n0"]), T,
                        float(c["gamma_L_ueV"]), float(c["gamma_R_ueV"]), gaps[0], gaps[1], dyn,
                        check=check, progress=progress, eta=eta, ng_shift=dng)
    srt = np.sort(eps)
    result.update({"mode": "gate", "island": "dense" if dense else "levels", "Vg": Vg.tolist(), "V": V.tolist(),
                   "G": r["G"].tolist(), "N0": r["N0"], "levels_meV": [float(x) for x in eps], "E_C_meV": E_C,
                   "lever_arm": float(c["lever_arm"]), "lead_gaps_meV": [round(x, 6) for x in gaps], "eta": eta,
                   "n_g_shift": dng,
                   "temperature_K": T,
                   "addition_meV": ([E_C] if dense else
                                    [float(E_C + (srt[k + 1] - srt[k])) for k in range(len(srt) - 1)]),
                   "notes": notes})
    if r["I_nA"] is not None:
        result["I_nA"] = r["I_nA"].tolist()
    _cb_files(s, out, result, Vg, V, r["G"], eps)
    if "device" not in result:
        result["device"] = {"levels_from": "dense island" if dense else c["levels"]}
    return result


def _cb_files(s, out, result, Vg, V, G, eps):
    from .jobs import _figure, _write_csv
    head = ["Vg_mV"] + [f"G(V={v:.6g} mV)" for v in V]
    np.savetxt(os.path.join(out, "cb_map.csv"), np.column_stack([Vg, G]), delimiter=",", header=",".join(head),
               comments="")
    files = {"csv": "cb_map.csv", "png": "cb_map.png"}
    if len(eps):
        _write_csv(os.path.join(out, "cb_levels.csv"), ["level", "eps_meV"], [np.arange(1, len(eps) + 1), eps])
        files["levels"] = "cb_levels.csv"
    fig = _figure()
    ax = fig.add_subplot(111)
    im = ax.pcolormesh(Vg, V, np.asarray(G).T, shading="nearest", cmap="magma")
    fig.colorbar(im, ax=ax, label="dI/dV (2e$^2$/h)")
    ax.set_xlabel("gate V$_g$ (mV)")
    ax.set_ylabel("bias V (mV)")
    ax.set_title(s["name"] or "Coulomb diamonds")
    fig.tight_layout()
    save_fig(fig, os.path.join(out, "cb_map.png"))
    result["files"].update(files)
