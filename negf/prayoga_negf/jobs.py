# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""NEGF Transport jobs: one Qt-free entry point for the desktop program, the server's workers and scripts.

A job is described by a *spec* (a JSON-able dict; the device-builder GUI writes it, the server stores it):

    {
      "name": "zigzag ribbon, 8 cells",                       # free text, shown in the results
      "model": {"file": "graphene_model.json"}                 # an SK model file, or
               | {"project": "<SKFitter project folder>", "seed": "graphene"},
      "supercell": [[1, 2, 0], [1, 0, 0], [0, 0, 1]],          # optional: cell rows in units of the fit's cell
      "transport_axis": 0, "length": 6, "cells": {"1": 8, "2": 1}, "lead_cells": 1,
      "calculation": "transmission" | "iv" | "ldos",
      "energies": {"min": -2.0, "max": 2.0, "n": 201},         # transmission
      "spin": "auto" | "off",                                   # spin-resolved T for collinear magnets
      "iv": {"bias_min": -0.5, "bias_max": 0.5, "n": 21, "mu": 0.0, "temperature_K": 300.0,
             "mode": "rigid" | "linear", "dE": 0.002},
      "ldos": {"energy": 0.1}
    }

``validate_spec`` fills defaults and lists every problem at once; ``device_orbitals`` gives the size the plan
limits are checked against; ``run_job`` runs it and writes the results into ``<out_dir>/<run id>/``:
spec.json, result.json (inputs, numbers, versions, the model's hash), a CSV per table and a PNG per plot.
"""
from __future__ import annotations

import copy
import datetime
import hashlib
import json
import os
import platform
import time

import numpy as np

from .figures_ctx import save_fig
from .model import SKModel
from .observables import Cancelled  # noqa: F401 - re-exported for callers
from .system import collinear_spin

CALCULATIONS = ("transmission", "iv", "ldos", "scf", "scf_iv", "field_sweep", "lead_bands", "sc_conductance", "sc_map", "sc_abs",
                "sc_ldos", "cb_map", "transfer_curve", "scf_transfer_curve")
SCF_CALCULATIONS = ("scf", "scf_iv", "scf_transfer_curve")
SC_CALCULATIONS = ("sc_conductance", "sc_map", "sc_abs", "sc_ldos", "cb_map")      # superconducting contacts (sc_jobs)
DEFAULTS = {
    "name": "",
    "supercell": None,
    "transport_axis": 0,
    "length": 6,
    "cells": {},
    "lead_cells": 1,
    "calculation": "transmission",
    "energies": {"min": -2.0, "max": 2.0, "n": 201},
    "spin": "auto",
    "iv": {"bias_min": -0.5, "bias_max": 0.5, "n": 21, "mu": 0.0, "temperature_K": 300.0, "mode": "rigid",
           "dE": 0.002},
    "ldos": {"energy": 0.0},
    "electrostatics": {},                 # scf / scf_iv: gates, dielectrics, temperature, mu (scf.ES_DEFAULTS)
    # fields (phase M2b): B in tesla, E in V/Å (across the transport direction); "peierls" - B in the hoppings
    # (orbital motion, Landau levels); "zeeman" - the spin (g mu_B / 2) B.sigma and orbital mu_B L.B terms
    "field": {"B": [0.0, 0.0, 0.0], "E": [0.0, 0.0, 0.0], "peierls": True, "zeeman": True, "orbital_zeeman": True,
              "g": 2.00231930436},
    # field_sweep: T(E) for |B| from B_min to B_max (n values) along "direction" ("out-of-plane", "in-plane",
    # "transport" or [x, y, z]); the rest of "field" (E, peierls, zeeman) applies at every step
    "field_sweep": {"B_min": 0.0, "B_max": 10.0, "n": 11, "direction": "out-of-plane"},
    "lead_bands": {"nk": 201},            # lead_bands: the lead's band structure with the field
    # sc_conductance / sc_map: superconducting contacts, their field, gate and sweep (sc_jobs.SC_DEFAULTS); the
    # field of these calculations is superconductivity.B_T (with a g-tensor), not "field"
    "superconductivity": {},
    # transfer_curve: Id(Vg) at fixed Vds (the transfer characteristic of an FET).
    # gate_E_per_Vg (V/Å per V_gate) defines the gate coupling as an electric field perpendicular to the
    # transport axis (e.g. [0, 0, 0.02564] for a vertical field at 0.02564 V/Å per gate volt in BLG).
    # The on-site shift at site r is U_i = -dot(gate_E_per_Vg, r_i) × Vg (eV).  For a bilayer with
    # interlayer spacing d (Å) and capacitive coupling γ (eV/V), set gate_E_per_Vg along the stacking
    # axis with magnitude γ / d (e.g. 0.08590 / 3.35 = 0.02564 for BLG on SiO₂, d_ox=10Å, ε_r=3.9).
    "transfer_curve": {
        "Vg_start": 0.0,           # start gate voltage (V)
        "Vg_stop": 1.0,            # stop gate voltage (V)
        "n_Vg": 11,                # number of gate voltage points (2 or more)
        "gate_E_per_Vg": [0.0, 0.0, 0.0],  # V/Å per V_gate; set only the stacking-axis component
        "bias_V": 0.01,            # drain-source bias Vds (V); should be << kT/e for linear-response SW
        "temperature_K": 300.0,    # lattice temperature for the Fermi window
        "mu_eV": 0.0,              # chemical potential (Fermi level, eV)
        "dE_eV": 0.001,            # energy grid spacing (eV) for the Fermi-window integral
    },
    # scf_transfer_curve: SCF-NEGF transfer characteristic Id(Vg) at fixed Vds.
    # Uses the self-consistent Poisson-NEGF loop (scf.SelfConsistent) with one gate swept
    # over Vg_start..Vg_stop.  electrostatics.gates[gate_index] is overridden at each step;
    # the quantum capacitance is thus included, giving the correct subthreshold slope for BLG.
    "scf_transfer_curve": {
        "Vg_start": 0.0,           # start gate voltage (V)
        "Vg_stop": 1.0,            # stop gate voltage (V)
        "n_Vg": 11,                # number of gate-voltage points (2 or more)
        "bias_V": 0.01,            # drain-source bias Vds (V)
        "gate_index": 0,           # index into electrostatics.gates[] for the swept gate
        "dE_eV": 0.002,            # Fermi-window energy grid spacing (eV)
    },
}
MAX_FIELD_POINTS = 2001
MAX_ENERGY_POINTS = 100000


def _merged(spec: dict) -> dict:
    out = copy.deepcopy(DEFAULTS)
    for k, v in (spec or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = copy.deepcopy(v)
    out["cells"] = {int(a): int(n) for a, n in (out.get("cells") or {}).items()}
    return out


def validate_spec(spec: dict):
    """(normalised spec, [problems]): defaults filled in, cells keyed by int axis, every problem listed."""
    s = _merged(spec)
    errs = []
    m = s.get("model") or {}
    if not (m.get("file") or (m.get("project") and m.get("seed"))):
        errs.append("model: give {'file': ...} or {'project': ..., 'seed': ...}")
    if s["calculation"] not in CALCULATIONS:
        errs.append(f"calculation must be one of {CALCULATIONS}")
    if s["transport_axis"] not in (0, 1, 2):
        errs.append("transport_axis must be 0, 1 or 2")
    if int(s["length"]) < 1:
        errs.append("length must be at least 1 cell")
    if int(s["lead_cells"]) < 1:
        errs.append("lead_cells must be at least 1")
    for a, n in s["cells"].items():
        if a not in (0, 1, 2) or a == s["transport_axis"]:
            errs.append(f"cells: axis {a} is not a transverse axis")
        if n < 1:
            errs.append(f"cells: axis {a} needs at least 1 cell")
    if s["supercell"] is not None:
        M = np.asarray(s["supercell"])
        if M.shape not in ((3, 3), (3,)) or not np.all(M == np.round(M)):
            errs.append("supercell: a 3x3 integer matrix (or 3 integers)")
        elif abs(round(np.linalg.det(np.diag(M) if M.shape == (3,) else M))) < 1:
            errs.append("supercell: the matrix is singular")
    if s["spin"] not in ("auto", "off"):
        errs.append("spin must be 'auto' or 'off'")
    if s["calculation"] in SCF_CALCULATIONS:
        from .scf import merged_es, validate_es
        s["electrostatics"] = merged_es(s.get("electrostatics"))
        errs += validate_es(s["electrostatics"])
    if s["calculation"] in SC_CALCULATIONS:
        from .sc_jobs import merged_sc, validate_sc
        s["superconductivity"] = merged_sc(s.get("superconductivity"))
        try:
            length = int(s["length"])
        except (TypeError, ValueError):
            length = 0
        errs += validate_sc(s["superconductivity"], s["calculation"], length)
    f = s["field"]
    try:
        for key in ("B", "E"):
            f[key] = [float(x) for x in f[key]]
            if len(f[key]) != 3 or not np.all(np.isfinite(f[key])):
                raise ValueError
        f["g"] = float(f["g"])
    except (TypeError, ValueError):
        errs.append("field: B (tesla) and E (V/Å) are [x, y, z]; g is a number")
    if s["calculation"] == "field_sweep":
        fs = s["field_sweep"]
        try:
            if not (2 <= int(fs["n"]) <= MAX_FIELD_POINTS) or float(fs["B_max"]) == float(fs["B_min"]):
                errs.append(f"field_sweep: B_max != B_min and 2 <= n <= {MAX_FIELD_POINTS}")
            if not (isinstance(fs["direction"], str) and fs["direction"] in FIELD_DIRECTIONS) and \
                    not (len(fs["direction"]) == 3 and np.linalg.norm(np.asarray(fs["direction"], float)) > 0):
                errs.append(f"field_sweep: direction is one of {FIELD_DIRECTIONS} or [x, y, z]")
        except (TypeError, ValueError, KeyError):
            errs.append("field_sweep: B_min, B_max (tesla), n and direction")
    if s["calculation"] == "lead_bands" and not (2 <= int(s["lead_bands"]["nk"]) <= 5001):
        errs.append("lead_bands: 2 <= nk <= 5001")
    if s["calculation"] in ("transmission", "scf", "field_sweep"):
        e = s["energies"]
        if not (e["max"] > e["min"]) or not (2 <= int(e["n"]) <= MAX_ENERGY_POINTS):
            errs.append(f"energies: need max > min and 2 <= n <= {MAX_ENERGY_POINTS}")
    if s["calculation"] in ("iv", "scf_iv"):
        iv = s["iv"]
        if not (iv["bias_max"] > iv["bias_min"]) or not (2 <= int(iv["n"]) <= 2001):
            errs.append("iv: need bias_max > bias_min and 2 <= n <= 2001")
        if iv["temperature_K"] < 0 or iv["dE"] <= 0:
            errs.append("iv: temperature_K >= 0 and dE > 0")
        if iv["mode"] not in ("rigid", "linear"):
            errs.append("iv: mode must be 'rigid' or 'linear'")
    if s["calculation"] == "transfer_curve":
        tc = s["transfer_curve"]
        try:
            n_vg = int(tc["n_Vg"])
            if n_vg < 2 or n_vg > MAX_FIELD_POINTS:
                errs.append(f"transfer_curve: 2 <= n_Vg <= {MAX_FIELD_POINTS}")
            if float(tc["bias_V"]) == 0.0:
                errs.append("transfer_curve: bias_V must be non-zero")
            if float(tc["temperature_K"]) < 0:
                errs.append("transfer_curve: temperature_K >= 0")
            if float(tc["dE_eV"]) <= 0:
                errs.append("transfer_curve: dE_eV > 0")
            e_per_vg = [float(x) for x in tc["gate_E_per_Vg"]]
            if len(e_per_vg) != 3:
                raise ValueError
            s["transfer_curve"]["gate_E_per_Vg"] = e_per_vg
            if not np.any(np.abs(e_per_vg) > 0):
                errs.append("transfer_curve: gate_E_per_Vg must have at least one non-zero component")
        except (TypeError, ValueError, KeyError):
            errs.append("transfer_curve: n_Vg (int), Vg_start/stop, bias_V, temperature_K, dE_eV, "
                        "gate_E_per_Vg ([x,y,z] in V/Å per V_gate) are required")
    if s["calculation"] == "scf_transfer_curve":
        from .scf import merged_es, validate_es
        s["electrostatics"] = merged_es(s.get("electrostatics"))
        errs += validate_es(s["electrostatics"])
        tc = s["scf_transfer_curve"]
        try:
            n_vg = int(tc["n_Vg"])
            if n_vg < 2 or n_vg > MAX_FIELD_POINTS:
                errs.append(f"scf_transfer_curve: 2 <= n_Vg <= {MAX_FIELD_POINTS}")
            if float(tc["bias_V"]) == 0.0:
                errs.append("scf_transfer_curve: bias_V must be non-zero")
            if float(tc["dE_eV"]) <= 0:
                errs.append("scf_transfer_curve: dE_eV > 0")
            gate_idx = int(tc["gate_index"])
            if gate_idx < 0:
                errs.append("scf_transfer_curve: gate_index must be >= 0")
            ngates = len(s["electrostatics"].get("gates") or [])
            if ngates == 0:
                errs.append("scf_transfer_curve: electrostatics.gates must have at least one gate")
            elif gate_idx >= ngates:
                errs.append(f"scf_transfer_curve: gate_index {gate_idx} out of range ({ngates} gate(s))")
        except (TypeError, ValueError, KeyError):
            errs.append("scf_transfer_curve: n_Vg (int), Vg_start/stop, bias_V, dE_eV, gate_index are required; "
                        "also requires electrostatics with at least one gate")
    return s, errs


FIELD_DIRECTIONS = ("out-of-plane", "in-plane", "in-plane-2", "transport")


def field_vector(model, spec: dict, magnitude: float, direction) -> list:
    """A field of ``magnitude`` (T) along ``direction``: "out-of-plane" / "in-plane" / "in-plane-2" (of a 2D
    material, prayoga_tb.bands.plane_axes; z / x / y for 3D), "transport" (along the device), or [x, y, z]."""
    if isinstance(direction, str):
        if direction == "transport":
            u = np.asarray(model.lattice[int(spec["transport_axis"])], float)
        else:
            from prayoga_tb.bands import field_direction
            u = field_direction(model, direction)
    else:
        u = np.asarray(direction, float)
    return (float(magnitude) * u / np.linalg.norm(u)).tolist()


def field_model(model, field: dict):
    """The model with the field's Zeeman terms (prayoga_tb modifiers) when the field asks for them."""
    if field and field.get("zeeman", True) and np.any(np.asarray(field.get("B", (0, 0, 0)), float)):
        from prayoga_tb import apply
        return apply(model, [{"kind": "zeeman", "B": [float(x) for x in field["B"]], "g": float(field.get(
            "g", 2.00231930436)), "spin": True, "orbital": bool(field.get("orbital_zeeman", True))}])
    return model


def device_field(field: dict):
    """The part of a field the device builder takes (system.device(field=...)), or None for no field."""
    if not field:
        return None
    B = np.asarray(field.get("B", (0, 0, 0)), float)
    E = np.asarray(field.get("E", (0, 0, 0)), float)
    peierls = bool(field.get("peierls", True))
    if not ((peierls and np.any(B)) or np.any(E)):
        return None
    return {"B": B.tolist(), "E": E.tolist(), "peierls": peierls}


def load_model(spec: dict, log=print) -> SKModel:
    """The model of a spec: a model file of any kind (prayoga_tb.load_model), or an SKFitter project's fit."""
    m = spec["model"]
    if m.get("file"):
        from prayoga_tb import load_model as load_any
        return load_any(m["file"])
    from .sources import model_from_project
    return model_from_project(m["project"], m["seed"], log=log)


def device_model(model: SKModel, spec: dict) -> SKModel:
    return model.supercell(spec["supercell"]) if spec.get("supercell") is not None else model


def device_orbitals(model: SKModel, spec: dict) -> int:
    """Orbitals (with spin) in the scattering region: the number the plan limits are checked against."""
    s, _ = validate_spec(spec)
    if s["calculation"] in SC_CALCULATIONS:
        from .sc_jobs import sc_device_orbitals
        return sc_device_orbitals(model, s)
    dm = device_model(field_model(model, s["field"]), s)          # a Zeeman field makes a spinless model spinful
    cells = int(s["length"])
    for a in range(3):
        if a != s["transport_axis"]:
            cells *= int(s["cells"].get(a, 1))
    return cells * sum(dm.norbs(i) for i in range(dm.n_sites))


def model_hash(model: SKModel) -> str:
    return hashlib.sha256(json.dumps(model.to_dict(), sort_keys=True).encode()).hexdigest()[:16]


def _versions() -> dict:
    from . import __version__
    out = {"prayoga_negf": __version__, "kwant": None, "numpy": np.__version__, "solver": None,
           "python": platform.python_version(), "platform": platform.platform()}
    try:                                       # a calculation without a device (S-I-S tunnelling) needs no Kwant
        import kwant
        from kwant.solvers import default
        out.update(kwant=kwant.__version__, solver=default.smodule.__name__.rsplit(".", 1)[-1])
    except ImportError:
        pass
    return out


def _write_csv(path, header, cols):
    np.savetxt(path, np.column_stack(cols), delimiter=",", header=",".join(header), comments="")


def _figure():
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    return Figure(figsize=(6.4, 4.2), dpi=150)


def run_job(spec: dict, out_dir: str, progress=None, cancelled=None, log=print, run_id: str | None = None) -> dict:
    """Run one NEGF Transport job; returns the result dict (also written as result.json).
    progress(done, total) is called as energies / biases are finished; cancelled() -> True stops the job
    (raises Cancelled)."""
    s, errs = validate_spec(spec)
    if errs:
        raise ValueError("Invalid NEGF job:\n  " + "\n  ".join(errs))
    from .observables import iv_curve, ldos, spin_degeneracy, transmission
    from .system import device

    def check():
        if cancelled is not None and cancelled():
            raise Cancelled("Stopped by the user")

    t0 = time.time()
    run_id = run_id or datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + f"-{s['calculation']}"
    out = os.path.join(out_dir, run_id)
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "spec.json"), "w", encoding="utf-8") as fh:
        json.dump(s, fh, indent=1, default=str)

    model = load_model(s, log=log)
    if s["calculation"] in SC_CALCULATIONS:
        from .sc_jobs import run_sc_job
        return run_sc_job(s, model, out, run_id, t0, progress, cancelled, log)
    if s["calculation"] == "field_sweep":
        return _run_field_sweep(s, model, out, run_id, t0, progress, cancelled, check, log)
    if s["calculation"] == "transfer_curve":
        return _run_transfer_curve(s, model, out, run_id, t0, progress, cancelled, check, log)
    if s["calculation"] == "scf_transfer_curve":
        return _run_scf_transfer_curve(s, model, out, run_id, t0, progress, cancelled, check, log)
    fmodel = field_model(model, s["field"])
    dm = device_model(fmodel, s)
    dfield = device_field(s["field"])
    if s["calculation"] in SCF_CALCULATIONS:
        from .scf_jobs import run_scf
        result = {"run_id": run_id, "name": s["name"], "calculation": s["calculation"], "spec": s,
                  "model": {"hash": model_hash(model), "source": model.source, "n_sites": model.n_sites,
                            "spinful": model.spinful, "soc": model.soc, "magnetic": model.is_magnetic,
                            "non_orthogonal": model.non_orthogonal},
                  "device": {"orbitals": device_orbitals(model, s)},
                  "spin_degeneracy": 1 if dm.spinful else 2, "versions": _versions(), "files": {}}
        run_scf(s, dm, out, result, progress=progress, cancelled=cancelled, log=log)
        result["seconds"] = round(time.time() - t0, 3)
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=1, default=str)
        result["files"]["result"] = "result.json"
        result["out_dir"] = out
        log(f"[NEGF] {s['calculation']} finished in {result['seconds']} s -> {out}")
        return result
    spin = s["spin"] == "auto" and collinear_spin(dm)
    potential = s["calculation"] == "iv" and s["iv"]["mode"] == "linear"
    builder, _ = device(dm, s["transport_axis"], s["length"], s["cells"], s["lead_cells"], potential=potential,
                        conserve_spin=None if spin else False, field=dfield)
    fsyst = builder.finalized()
    log(f"[NEGF] device: {len(fsyst.sites)} sites, {device_orbitals(model, s)} orbitals, "
        f"{'spin-resolved' if spin else 'spin-summed' if dm.spinful else 'spin-degenerate'}")
    check()
    result = {"run_id": run_id, "name": s["name"], "calculation": s["calculation"], "spec": s,
              "model": {"hash": model_hash(model), "source": model.source, "n_sites": model.n_sites,
                        "spinful": model.spinful, "soc": model.soc, "magnetic": model.is_magnetic,
                        "non_orthogonal": model.non_orthogonal},
              "device": {"sites": len(fsyst.sites), "orbitals": device_orbitals(model, s)},
              "spin_degeneracy": spin_degeneracy(dm), "versions": _versions(), "files": {}}

    if s["calculation"] == "transmission":
        e = s["energies"]
        E = np.linspace(e["min"], e["max"], int(e["n"]))
        r = transmission(fsyst, dm, E, spin=spin, progress=progress, cancelled=cancelled)
        if spin:
            T, ch = r["T"], r["channels"]
            cols, head = [E, T, ch, r["T_up"], r["T_down"]], ["E_minus_EF_eV", "T", "channels", "T_up", "T_down"]
            result["T_up"], result["T_down"] = r["T_up"].tolist(), r["T_down"].tolist()
        else:
            T, ch = r
            cols, head = [E, T, ch], ["E_minus_EF_eV", "T", "channels"]
        result.update({"E": E.tolist(), "T": T.tolist(), "channels": ch.tolist()})
        _write_csv(os.path.join(out, "transmission.csv"), head, cols)
        fig = _figure()
        ax = fig.add_subplot(111)
        ax.plot(E, T, color="#2e213e", lw=1.4, label="total")
        if spin:
            ax.plot(E, r["T_up"], color="#c0392b", lw=1.0, label="spin up")
            ax.plot(E, r["T_down"], color="#2471a3", lw=1.0, label="spin down")
            ax.legend(frameon=False)
        ax.set_xlabel("E − E$_F$ (eV)")
        ax.set_ylabel("Transmission T(E)")
        ax.set_title(s["name"] or "Transmission")
        ax.grid(True, ls=":", alpha=0.6)
        fig.tight_layout()
        save_fig(fig, os.path.join(out, "transmission.png"))
        result["files"].update({"csv": "transmission.csv", "png": "transmission.png"})

    elif s["calculation"] == "lead_bands":
        from .observables import lead_bands
        k, Eb = lead_bands(fsyst, dm, nk=int(s["lead_bands"]["nk"]))
        result.update({"k": k.tolist(), "bands": Eb.tolist(), "field": s["field"]})
        _write_csv(os.path.join(out, "lead_bands.csv"), ["k_per_A"] + [f"band_{n}" for n in range(Eb.shape[1])],
                   [k] + [Eb[:, n] for n in range(Eb.shape[1])])
        fig = _figure()
        ax = fig.add_subplot(111)
        ax.plot(k, Eb, color="#2e213e", lw=0.8)
        e = s["energies"]
        ax.set_ylim(e["min"], e["max"])
        ax.set_xlabel("k along the lead (1/Å)")
        ax.set_ylabel("E − E$_F$ (eV)")
        B = s["field"]["B"]
        ax.set_title((s["name"] or "Lead bands") + (f"  B = {np.linalg.norm(B):g} T" if np.any(B) else ""))
        ax.grid(True, ls=":", alpha=0.6)
        fig.tight_layout()
        save_fig(fig, os.path.join(out, "lead_bands.png"))
        result["files"].update({"csv": "lead_bands.csv", "png": "lead_bands.png"})

    elif s["calculation"] == "iv":
        iv = s["iv"]
        V = np.linspace(iv["bias_min"], iv["bias_max"], int(iv["n"]))
        kT = 8.617333262e-5 * float(iv["temperature_K"])
        kw = {}
        if iv["mode"] == "linear":
            from .leads import LeadCache
            t = s["transport_axis"]
            proj = [float(np.dot(site.pos, dm.lattice[t]) / np.linalg.norm(dm.lattice[t])) for site in fsyst.sites]
            lo, hi = min(proj), max(proj)
            axis = dm.lattice[t] / np.linalg.norm(dm.lattice[t])
            kw = {"lead_cache": LeadCache(fsyst, dm),
                  "transport_coordinate": lambda site: (float(np.dot(site.pos, axis)) - lo) / max(hi - lo, 1e-12)}
        r = iv_curve(fsyst, dm, V, mu=float(iv["mu"]), kT=kT, dE=float(iv["dE"]), mode=iv["mode"],
                     progress=progress, cancelled=cancelled, **kw)
        result.update({"V": r["V"].tolist(), "I": r["I"].tolist(), "G": r["G"].tolist(), "mode": iv["mode"],
                       "mu": iv["mu"], "temperature_K": iv["temperature_K"]})
        _write_csv(os.path.join(out, "iv.csv"), ["V_volt", "I_ampere", "dIdV_siemens"], [r["V"], r["I"], r["G"]])
        fig = _figure()
        ax = fig.add_subplot(111)
        ax.plot(V, r["I"] * 1e6, color="#2e213e", lw=1.4, marker="o", ms=3)
        ax.set_xlabel("Bias V (V)")
        ax.set_ylabel("Current I (µA)")
        ax.set_title((s["name"] or "I–V") + f"  ({iv['mode']} drop, not self-consistent)")
        ax.grid(True, ls=":", alpha=0.6)
        fig.tight_layout()
        save_fig(fig, os.path.join(out, "iv.png"))
        result["files"].update({"csv": "iv.csv", "png": "iv.png"})

    else:                                                            # ldos
        energy = float(s["ldos"]["energy"])
        pos, rho = ldos(fsyst, dm, energy, transport_axis=s["transport_axis"])
        result.update({"energy": energy, "positions": pos.tolist(), "ldos": rho.tolist()})
        _write_csv(os.path.join(out, "ldos.csv"), ["x_A", "y_A", "z_A", "ldos_per_eV"],
                   [pos[:, 0], pos[:, 1], pos[:, 2], rho])
        spread = [np.ptp(pos[:, a]) for a in range(3)]
        x, y = sorted(range(3), key=lambda a: -spread[a])[:2]
        fig = _figure()
        ax = fig.add_subplot(111)
        sc = ax.scatter(pos[:, x], pos[:, y], c=rho, s=18, cmap="magma")
        fig.colorbar(sc, ax=ax, label="LDOS (states / eV)")
        ax.set_xlabel(f"{'xyz'[x]} (Å)")
        ax.set_ylabel(f"{'xyz'[y]} (Å)")
        ax.set_aspect("equal")
        ax.set_title((s["name"] or "LDOS") + f" at E − E_F = {energy:g} eV")
        fig.tight_layout()
        save_fig(fig, os.path.join(out, "ldos.png"))
        result["files"].update({"csv": "ldos.csv", "png": "ldos.png"})

    result["seconds"] = round(time.time() - t0, 3)
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1, default=str)
    result["files"]["result"] = "result.json"
    result["out_dir"] = out
    log(f"[NEGF] {s['calculation']} finished in {result['seconds']} s -> {out}")
    return result


def _run_field_sweep(s, model, out, run_id, t0, progress, cancelled, check, log) -> dict:
    """T(E) at every field strength of s["field_sweep"] (a map T(B, E): Landau levels, quantum Hall plateaus,
    Zeeman-split channels). One device is built per field value (the field is part of the hoppings)."""
    from .observables import spin_degeneracy, transmission
    from .system import device
    fs = s["field_sweep"]
    Bs = np.linspace(float(fs["B_min"]), float(fs["B_max"]), int(fs["n"]))
    e = s["energies"]
    E = np.linspace(e["min"], e["max"], int(e["n"]))
    T, CH, TU, TD = [], [], [], []
    spin_any = False
    total = len(Bs) * len(E)
    for nb, b in enumerate(Bs):
        check()
        field = {**s["field"], "B": field_vector(model, s, b, fs["direction"])}
        dm = device_model(field_model(model, field), s)
        spin = s["spin"] == "auto" and collinear_spin(dm)
        builder, _ = device(dm, s["transport_axis"], s["length"], s["cells"], s["lead_cells"],
                            conserve_spin=None if spin else False, field=device_field(field))
        fsyst = builder.finalized()

        def prog(done, _tot, nb=nb):
            if progress:
                progress(nb * len(E) + done, total)
        r = transmission(fsyst, dm, E, spin=spin, progress=prog, cancelled=cancelled)
        if spin:
            spin_any = True
            T.append(r["T"]), CH.append(r["channels"]), TU.append(r["T_up"]), TD.append(r["T_down"])
        else:
            T.append(r[0]), CH.append(r[1])
        log(f"[NEGF] field sweep: B = {b:g} T done ({nb + 1}/{len(Bs)})")
    T, CH = np.array(T), np.array(CH)
    direction = field_vector(model, s, 1.0, fs["direction"])
    result = {"run_id": run_id, "name": s["name"], "calculation": "field_sweep", "spec": s,
              "model": {"hash": model_hash(model), "source": model.source, "n_sites": model.n_sites,
                        "spinful": model.spinful, "soc": model.soc, "magnetic": model.is_magnetic,
                        "non_orthogonal": model.non_orthogonal},
              "device": {"orbitals": device_orbitals(model, s)}, "spin_degeneracy": spin_degeneracy(dm),
              "versions": _versions(), "files": {}, "B": Bs.tolist(), "direction": direction, "E": E.tolist(),
              "T": T.tolist(), "channels": CH.tolist()}
    if spin_any and len(TU) == len(Bs):
        result["T_up"], result["T_down"] = np.array(TU).tolist(), np.array(TD).tolist()
    header = ["B_tesla"] + [f"T(E={x:.6g})" for x in E]
    np.savetxt(os.path.join(out, "field_sweep.csv"), np.column_stack([Bs, T]), delimiter=",",
               header=",".join(header), comments="")
    fig = _figure()
    ax = fig.add_subplot(111)
    im = ax.pcolormesh(E, Bs, T, shading="nearest", cmap="viridis")
    fig.colorbar(im, ax=ax, label="T")
    ax.set_xlabel("E − E$_F$ (eV)")
    ax.set_ylabel("B (T)")
    ax.set_title((s["name"] or "Transmission in a magnetic field"))
    fig.tight_layout()
    save_fig(fig, os.path.join(out, "field_sweep.png"))
    result["files"].update({"csv": "field_sweep.csv", "png": "field_sweep.png"})
    result["seconds"] = round(time.time() - t0, 3)
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1, default=str)
    result["files"]["result"] = "result.json"
    result["out_dir"] = out
    log(f"[NEGF] field_sweep finished in {result['seconds']} s -> {out}")
    return result



def _run_transfer_curve(s, model, out, run_id, t0, progress, cancelled, check, log) -> dict:
    """Id(Vg) at fixed Vds: the FET transfer characteristic and subthreshold swing.

    For each gate voltage, field.E is set to gate_E_per_Vg × Vg, creating a
    position-dependent on-site potential U_i = -dot(E, r_i) (same mechanism as a
    regular NEGF field calculation).  One Kwant device is rebuilt per Vg (same
    pattern as _run_field_sweep); the Landauer current at fixed Vds is then integrated
    over the Fermi window.

    Subthreshold swing:
        SW [V/dec] = |Vg_stop − Vg_start| / |log10(I_stop) − log10(I_start)|
    """
    from .density import KB_EV
    from .observables import bias_grid, landauer_current, spin_degeneracy, transmission
    from .system import device

    tc = s["transfer_curve"]
    n_Vg = int(tc["n_Vg"])
    Vg_arr = np.linspace(float(tc["Vg_start"]), float(tc["Vg_stop"]), n_Vg)
    e_per_vg = np.asarray(tc["gate_E_per_Vg"], dtype=float)   # V/Å per V_gate
    Vds = float(tc["bias_V"])
    kT = KB_EV * float(tc["temperature_K"])
    mu = float(tc["mu_eV"])
    dE = float(tc["dE_eV"])

    E = np.array(bias_grid(mu, Vds, kT, dE))
    mu_left = mu + abs(Vds) / 2.0
    mu_right = mu - abs(Vds) / 2.0

    currents = []   # absolute value of Landauer current (A) at each Vg

    total = n_Vg * len(E)
    for nv, Vg in enumerate(Vg_arr):
        check()
        E_vec = (e_per_vg * Vg).tolist()          # V/Å at this gate voltage
        field = {**s["field"], "E": E_vec}
        dm = device_model(field_model(model, field), s)
        builder, _ = device(dm, s["transport_axis"], s["length"], s["cells"], s["lead_cells"],
                            conserve_spin=None, field=device_field(field))
        fsyst = builder.finalized()

        def prog(done, _tot, nv=nv):
            if progress:
                progress(nv * len(E) + done, total)

        r = transmission(fsyst, dm, E, progress=prog, cancelled=cancelled)
        T_E = r[0]   # transmission as a function of energy (spin summed)

        I = landauer_current(E, T_E, mu_left, mu_right, kT, dm)
        currents.append(I)
        log(f"[NEGF] transfer_curve: Vg = {Vg:.4f} V  I = {I:.4e} A  ({nv + 1}/{n_Vg})")

    currents = np.array(currents)

    # log10 current — protect against zero / negative (can happen at extreme off-state)
    I_abs = np.abs(currents)
    I_abs_safe = np.where(I_abs > 0, I_abs, np.nan)
    log10_I = np.log10(I_abs_safe)

    # subthreshold swing — first-to-last points (same convention as the BLG BCFET reference)
    dVg = float(Vg_arr[-1] - Vg_arr[0])
    dlog = float(np.nansum([log10_I[-1]]) - np.nansum([log10_I[0]]))
    SW = abs(dVg / dlog) if dlog != 0.0 else float("inf")

    result = {
        "run_id": run_id, "name": s["name"], "calculation": "transfer_curve", "spec": s,
        "model": {"hash": model_hash(model), "source": model.source, "n_sites": model.n_sites,
                  "spinful": model.spinful, "soc": model.soc, "magnetic": model.is_magnetic,
                  "non_orthogonal": model.non_orthogonal},
        "device": {"orbitals": device_orbitals(model, s)},
        "versions": _versions(), "files": {},
        "Vg_V": Vg_arr.tolist(),
        "I_A": currents.tolist(),
        "log10_I": np.where(np.isfinite(log10_I), log10_I, None).tolist(),
        "subthreshold_swing_V_per_dec": SW,
        "mu_eV": mu, "Vds_V": Vds, "kT_eV": kT,
    }

    # --- CSV ---
    header = "Vg_V,log10_I,I_A"
    rows = np.column_stack([Vg_arr,
                            np.where(np.isfinite(log10_I), log10_I, np.nan),
                            currents])
    np.savetxt(os.path.join(out, "transfer_curve.csv"), rows, delimiter=",",
               header=header, comments="")
    result["files"]["csv"] = "transfer_curve.csv"

    # --- PNG ---
    fig = _figure()
    ax = fig.add_subplot(111)
    valid = np.isfinite(log10_I)
    ax.plot(Vg_arr[valid], log10_I[valid], color="C0", lw=1.5)
    ax.set_xlabel("$V_g$ (V)")
    ax.set_ylabel(r"$\log_{10}(I_d)$")
    title = s["name"] or "Transfer curve (I$_d$ vs $V_g$)"
    ax.set_title(title)
    if np.isfinite(SW):
        ax.annotate(f"SW = {SW:.2f} V/dec", xy=(0.05, 0.05), xycoords="axes fraction",
                    fontsize=9, va="bottom")
    fig.tight_layout()
    save_fig(fig, os.path.join(out, "transfer_curve.png"))
    result["files"]["png"] = "transfer_curve.png"

    result["seconds"] = round(time.time() - t0, 3)
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1, default=str)
    result["files"]["result"] = "result.json"
    result["out_dir"] = out
    log(f"[NEGF] transfer_curve finished in {result['seconds']} s, SW = {SW:.3g} V/dec -> {out}")
    return result



def _run_scf_transfer_curve(s, model, out, run_id, t0, progress, cancelled, check, log) -> dict:
    """SCF-NEGF transfer characteristic Id(Vg) at fixed Vds.

    Uses the self-consistent Poisson-NEGF loop (scf.SelfConsistent): the Poisson grid is
    built once; at each gate-voltage step the swept gate's voltage is overridden via
    ``sc.solve(bias_V, gate_voltages=[...])``.  The converged potential is then used to
    compute the Landauer current at the given drain-source bias.

    Warm starting: each Vg step seeds its SCF from the previous step's converged potential
    (U0, W0), so convergence is fast across the sweep.

    Subthreshold swing:
        SW [V/dec] = |Vg_stop − Vg_start| / |log10(I_stop) − log10(I_start)|
    """
    from .density import KB_EV
    from .observables import bias_grid, landauer_current, transmission
    from .scf import SelfConsistent
    from .scf_jobs import Cancelled as ScfCancelled

    tc = s["scf_transfer_curve"]
    es = s["electrostatics"]
    n_Vg = int(tc["n_Vg"])
    Vg_arr = np.linspace(float(tc["Vg_start"]), float(tc["Vg_stop"]), n_Vg)
    Vds = float(tc["bias_V"])
    gate_idx = int(tc["gate_index"])
    dE = float(tc["dE_eV"])

    # Base gate voltages from the electrostatics spec; gate_idx will be overridden each step
    base_gate_voltages = [float(g.get("voltage", 0.0)) for g in (es.get("gates") or [])]

    dm = device_model(field_model(model, s["field"]), s)
    dev = {"transport_axis": s["transport_axis"], "length": s["length"], "cells": s["cells"],
           "lead_cells": s["lead_cells"], "field": device_field(s.get("field"))}

    log(f"[NEGF] scf_transfer_curve: building self-consistent device ({n_Vg} Vg points, Vds = {Vds:+.4f} V) ...")
    sc = SelfConsistent(dm, dev, es, log=log)
    log(f"[NEGF] scf_transfer_curve: Poisson grid {list(sc.grid.shape)}, {sc.n_sites} sites")

    kT = sc.kT
    mu = sc.mu

    # Energy grid for the Fermi-window integral (same for all Vg because Vds is fixed)
    E_grid = np.array(bias_grid(mu, Vds, kT, dE))
    mu_left = mu + abs(Vds) / 2.0
    mu_right = mu - abs(Vds) / 2.0

    currents = []
    scf_summaries = []
    prev_U = None
    prev_W = None

    try:
        for nv, Vg in enumerate(Vg_arr):
            check()
            gate_voltages = list(base_gate_voltages)
            gate_voltages[gate_idx] = float(Vg)

            def it_prog(it, err, nv=nv):
                if progress is not None:
                    progress(nv * int(es.get("max_iter", 60)) + it,
                             n_Vg * int(es.get("max_iter", 60)))

            r = sc.solve(Vds, gate_voltages=gate_voltages, U0=prev_U, W0=prev_W,
                         progress=it_prog, cancelled=cancelled)
            if not r["converged"]:
                log(f"[NEGF] scf_transfer_curve: Vg = {Vg:.4f} V NOT converged "
                    f"({r['iterations']} iter, max|dU| = {r['history'][-1]['max_dU_meV']:.3f} meV)")
            else:
                log(f"[NEGF] scf_transfer_curve: Vg = {Vg:.4f} V converged in {r['iterations']} iter")
            prev_U = r["U"]
            prev_W = r.get("W")

            # Landauer current with the SCF potential
            T_E, _ = transmission(sc.fsyst, dm, E_grid,
                                   params={"V": sc.potential_function(r["U"])}, cancelled=cancelled)
            I = landauer_current(E_grid, T_E, mu_left, mu_right, kT, dm)
            currents.append(I)
            log(f"[NEGF] scf_transfer_curve: Vg = {Vg:.4f} V  I = {I:.4e} A  ({nv + 1}/{n_Vg})")
            scf_summaries.append({
                "Vg_V": float(Vg), "converged": bool(r["converged"]),
                "iterations": int(r["iterations"]),
                "max_dU_meV": float(r["history"][-1]["max_dU_meV"]) if r["history"] else None,
            })
    except ScfCancelled as exc:
        from .observables import Cancelled as NegfCancelled
        raise NegfCancelled(str(exc)) from None

    currents = np.array(currents)
    I_abs = np.abs(currents)
    I_abs_safe = np.where(I_abs > 0, I_abs, np.nan)
    log10_I = np.log10(I_abs_safe)

    dVg = float(Vg_arr[-1] - Vg_arr[0])
    dlog = float(np.nansum([log10_I[-1]]) - np.nansum([log10_I[0]]))
    SW = abs(dVg / dlog) if dlog != 0.0 else float("inf")

    result = {
        "run_id": run_id, "name": s["name"], "calculation": "scf_transfer_curve", "spec": s,
        "model": {"hash": model_hash(model), "source": model.source, "n_sites": model.n_sites,
                  "spinful": model.spinful, "soc": model.soc, "magnetic": model.is_magnetic,
                  "non_orthogonal": model.non_orthogonal},
        "device": {"sites": sc.n_sites, "orbitals": device_orbitals(model, s),
                   "poisson_grid": list(sc.grid.shape)},
        "electrostatics": {"gates": sc.gates, "dielectrics": sc.dielectrics,
                           "x_ends": list(sc.x_ends),
                           "extent": [list(map(float, sc.extent[0])), list(map(float, sc.extent[1]))]},
        "versions": _versions(), "files": {},
        "Vg_V": Vg_arr.tolist(),
        "I_A": currents.tolist(),
        "log10_I": np.where(np.isfinite(log10_I), log10_I, None).tolist(),
        "subthreshold_swing_V_per_dec": SW,
        "mu_eV": mu, "Vds_V": Vds, "kT_eV": float(kT),
        "gate_index": gate_idx,
        "scf": scf_summaries,
    }

    # --- CSV ---
    rows = np.column_stack([Vg_arr,
                            np.where(np.isfinite(log10_I), log10_I, np.nan),
                            currents])
    np.savetxt(os.path.join(out, "transfer_curve.csv"), rows, delimiter=",",
               header="Vg_V,log10_I,I_A", comments="")
    result["files"]["csv"] = "transfer_curve.csv"

    # Convergence CSV
    conv_rows = np.column_stack([
        Vg_arr[:len(scf_summaries)],
        [int(s_["converged"]) for s_ in scf_summaries],
        [s_["iterations"] for s_ in scf_summaries],
        [s_["max_dU_meV"] if s_["max_dU_meV"] is not None else np.nan for s_ in scf_summaries],
    ])
    np.savetxt(os.path.join(out, "convergence.csv"), conv_rows, delimiter=",",
               header="Vg_V,converged,iterations,max_dU_meV", comments="")
    result["files"]["convergence"] = "convergence.csv"

    # --- PNG ---
    fig = _figure()
    ax = fig.add_subplot(111)
    valid = np.isfinite(log10_I)
    ax.plot(Vg_arr[valid], log10_I[valid], color="C0", lw=1.5)
    ax.set_xlabel("$V_g$ (V)")
    ax.set_ylabel(r"$\log_{10}(I_d)$")
    title = s["name"] or "SCF Transfer curve ($I_d$ vs $V_g$)"
    ax.set_title(title)
    if np.isfinite(SW):
        ax.annotate(f"SW = {SW:.2f} V/dec", xy=(0.05, 0.05), xycoords="axes fraction",
                    fontsize=9, va="bottom")
    fig.tight_layout()
    save_fig(fig, os.path.join(out, "transfer_curve.png"))
    result["files"]["png"] = "transfer_curve.png"

    result["seconds"] = round(time.time() - t0, 3)
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1, default=str)
    result["files"]["result"] = "result.json"
    result["out_dir"] = out
    log(f"[NEGF] scf_transfer_curve finished in {result['seconds']} s, SW = {SW:.3g} V/dec -> {out}")
    return result


# == for the web workspace: what the model is, and what the device looks like (no Kwant needed) ================
def model_summary(model: SKModel) -> dict:
    """The model in a few numbers, for choosing a device (cell, sites, orbitals, spin)."""
    return {
        "hash": model_hash(model), "n_sites": model.n_sites, "species": model.species,
        "formula": "".join(f"{el}{model.species.count(el) if model.species.count(el) > 1 else ''}"
                           for el in dict.fromkeys(model.species)),
        "orbitals": [model.norbs(i) for i in range(model.n_sites)],
        "orbitals_per_cell": sum(model.norbs(i) for i in range(model.n_sites)),
        "site_orbitals": model.site_orbitals,
        "spinful": model.spinful, "soc": model.soc, "magnetic": model.is_magnetic,
        "non_orthogonal": model.non_orthogonal, "n_neighbors": model.n_neighbors,
        "lattice": model.lattice.tolist(), "lengths": np.linalg.norm(model.lattice, axis=1).round(4).tolist(),
        "frac_coords": model.frac_coords.round(6).tolist(), "source": model.source,
        "spin_resolved_possible": collinear_spin(model),
        "kind": getattr(model, "kind", "sk"), "reach": model.reach,
        "n_hoppings": getattr(model, "n_hoppings", None),
        "warnings": list((model.source or {}).get("wannier90", {}).get("warnings", []))
        + list(getattr(model, "warnings", None) or []),
        # phase M2c: the modifiers of a modified model, and what the band-edge tools need
        "modifiers": list(getattr(model, "modifiers", None) or []),
        "two_d": _two_d(model), "valleys": _valleys(model),
    }


def _two_d(model) -> bool:
    try:
        from prayoga_tb.bands import plane_axes
        return bool(plane_axes(model)["two_d"])
    except Exception:                                     # noqa: BLE001 - informational only
        return False


def _valleys(model) -> dict:
    try:
        from prayoga_tb.bands import suggest_valleys
        return suggest_valleys(model)
    except Exception:                                     # noqa: BLE001 - informational only
        return {}


def device_geometry(model: SKModel, spec: dict, max_sites: int = 20000) -> dict:
    """Atom positions of the device a spec describes - scattering region plus one lead unit on each side - with
    the region of each atom, for drawing it before anything is computed. ``errors`` lists what is wrong with the
    spec's device part (the model reference is not needed here)."""
    s, errs = validate_spec({**spec, "model": {"file": "-"}})
    out = {"errors": errs}
    if errs:
        return out
    dm = device_model(model, s)
    t = s["transport_axis"]
    span = int(s["lead_cells"])
    reach = int(dm.reach[t])
    if reach > span:
        return {"errors": [f"This model's hoppings reach {reach} cells along a{t + 1}: set the lead unit to at least "
                           f"{reach} cells."], "min_lead_cells": reach}
    ranges = {a: range(int(s["cells"].get(a, 1))) for a in range(3) if a != t}
    regions = (("left lead", range(-span, 0)), ("device", range(int(s["length"]))),
               ("right lead", range(int(s["length"]), int(s["length"]) + span)))
    cart = dm.cart_coords
    pos, species, region = [], [], []
    total = 0
    for name, tr in regions:
        r = dict(ranges)
        r[t] = tr
        for n0 in r[0]:
            for n1 in r[1]:
                for n2 in r[2]:
                    shift = np.array([n0, n1, n2]) @ dm.lattice
                    for i in range(dm.n_sites):
                        total += 1
                        if len(pos) < max_sites:
                            pos.append((cart[i] + shift).round(4).tolist())
                            species.append(dm.species[i])
                            region.append(name)
    out.update({
        "orbitals": device_orbitals(model, s), "sites_total": total, "truncated": total > len(pos),
        "positions": pos, "species": species, "region": region, "cell": dm.lattice.round(6).tolist(),
        "transport_axis": t, "transport_vector": (dm.lattice[t] * int(s["length"])).round(4).tolist(),
        "cell_sites": dm.n_sites, "spin_resolved": bool(s["spin"] == "auto" and collinear_spin(dm)),
    })
    out.update(_frame_view(dm, s, np.array(pos), region, spec.get("electrostatics")))
    return out


def _frame_view(dm: SKModel, s: dict, pos, region, es_in):
    """The drawn atoms in the device frame of the electrostatics (x along transport from the first atom of the
    scattering region, y across, z normal), and - with electrostatics settings - their gates, dielectrics and
    the Poisson grid's size."""
    from .poisson import device_frame, grid_axes
    from .scf import gate_boxes, merged_es, validate_es
    if not len(pos):
        return {}
    R = device_frame(dm.lattice, s["transport_axis"])
    F = pos @ R.T
    dev = np.array([r == "device" for r in region])
    origin = F[dev].min(axis=0) if dev.any() else F.min(axis=0)
    F = F - origin
    lo, hi = F[dev].min(axis=0), F[dev].max(axis=0)
    out = {"frame_positions": F.round(4).tolist(), "frame_extent": [lo.round(4).tolist(), hi.round(4).tolist()]}
    if es_in is None:
        return out
    es = merged_es(es_in)
    errs = validate_es(es)
    info = {"errors": errs}
    if not errs:
        gates, diel = gate_boxes(es, (lo, hi))
        period = float(np.linalg.norm(dm.lattice[s["transport_axis"]])) * max(1, int(s["lead_cells"]))
        x_ends = (-period / 2, float(hi[0]) + period / 2)
        axes = grid_axes(F[dev], x_ends, float(es["grid"]), float(es["vacuum"]),
                         [d["box"] for d in diel] + [g["box"] for g in gates])
        info.update({"gates": gates, "dielectrics": diel, "x_ends": list(x_ends),
                     "grid_shape": [len(a) for a in axes], "grid_points": int(np.prod([len(a) for a in axes])),
                     "grid_bounds": [[float(a[0]), float(a[-1])] for a in axes]})
    out["electrostatics"] = info
    return out
