# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Superconductivity phase SC2: tunnel spectroscopy with BCS-Dynes contacts, Andreev levels and supercurrent, BdG LDOS.

* S-I-S: two BCS superconductors in the weak-coupling limit at T = 0 - the dI/dV edge at Delta_1 + Delta_2 (to the
  bias step, 1 ueV) and G -> G_N far above it; with anisotropic critical fields the edge follows
  sqrt(1 - (B / Bc)^2) per contact along each axis.
* S-I-wire: a BCS contact tunnelling into a chain proximitized by a superconductor (its DOS from the BdG model) -
  the edge at Delta_contact + Delta_wire; in a field the coherence peak splits by -+ g mu_B B / 2 (Zeeman).
* Short S-N-S junction (Beenakker): Andreev levels E = Delta sqrt(1 - tau sin^2(phi / 2)) with tau the normal
  transmission of the barrier, and I(phi) = (e Delta / 2 hbar) tau sin(phi) / sqrt(1 - tau sin^2(phi / 2)) per
  spin-degenerate channel (to O(Delta / E_F)).
* BdG LDOS of a topological wire: the zero-energy states sit at the wire's end.
"""
import json
import os
import warnings

import numpy as np
import pytest

import _paths

pytestmark = pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")


def _has_kwant():
    try:
        import kwant  # noqa: F401
        return True
    except ImportError:
        return False


needs_kwant = pytest.mark.skipif(not _has_kwant(), reason="Kwant is not installed")


def chain(t=-1.0):
    from prayoga_tb.model import TBModel
    return TBModel(lattice=np.diag([1.0, 20.0, 20.0]), species=["X"], frac_coords=[[0, 0, 0]], site_orbitals=[["s"]],
                   onsite=[np.zeros((1, 1), complex)], hoppings={(0, 0, (1, 0, 0)): np.array([[t]], complex)},
                   kind="tb", orbital_l=[[0]])


def model_file(tmp_path, m, name="chain_model.json"):
    p = os.path.join(str(tmp_path), name)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(m.to_dict(), fh)
    return p


def spec(path, calc, sc, length=10):
    return {"model": {"file": path}, "transport_axis": 0, "length": length, "cells": {}, "lead_cells": 1,
            "calculation": calc, "superconductivity": sc}


def edge(V, G):
    V, G = np.asarray(V), np.asarray(G)
    pos = V > 0
    return V[pos][np.argmax(G[pos])]


def local_peaks(V, G, frac=0.2):
    V, G = np.asarray(V), np.asarray(G)
    k = np.where((G[1:-1] > G[:-2]) & (G[1:-1] >= G[2:]) & (G[1:-1] > frac * G.max()))[0] + 1
    return V[k]


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def test_sis_gap_edge_and_normal_limit():
    from prayoga_negf.sc import bcs_dos, tunnel_conductance
    assert np.allclose(bcs_dos([-2.0, 0.1, 2.0], 0.0), 1.0) and bcs_dos([0.1], 0.3)[0] == 0.0
    d1, d2, g = 0.30, 0.25, 1e-4
    E = np.arange(-0.75, 0.75, 2e-4)
    V = np.linspace(0.45, 0.65, 201)                               # 1 ueV steps
    G = tunnel_conductance(V, E, bcs_dos(E, d2, g), d1, g)["G"]
    assert abs(edge(V, G) - (d1 + d2)) <= 1.5e-3
    E = np.arange(-6.5, 6.5, 1e-3)
    Vh = np.array([4.9, 5.0, 5.1])
    assert abs(tunnel_conductance(Vh, E, bcs_dos(E, d2, g), d1, g)["G"][1] - 1.0) < 0.01


def test_sis_job_and_critical_field_tensor(tmp_path):
    from prayoga_negf.jobs import run_job, validate_spec
    sc = {"contacts": [{"name": "PdTe", "delta_meV": 0.3, "Bc_T": [1.0, 1.0, 2.0]},
                       {"name": "wire", "delta_meV": 0.25, "Bc_T": [1.0, 1.0, 2.0]}],
          "left": 0, "right": 1, "method": "tunnel", "peierls": False,
          "tunnel": {"probe_contact": 0, "wire": "bcs", "wire_contact": 1, "gamma_meV": 1e-4, "dE_meV": 0.001},
          "bias": {"min_mV": 0.3, "max_mV": 0.7, "n": 401},
          "sweep": {"variable": "B", "direction": "z", "min": 0.0, "max": 1.0, "n": 2}}
    s, errs = validate_spec(spec("-", "sc_map", sc))
    assert errs == []                                            # two superconducting leads: fine for the tunnel method
    r = run_job(spec(model_file(tmp_path, chain()), "sc_map", sc), str(tmp_path), log=lambda *a: None, run_id="sis")
    edges = [edge(r["V"], g) for g in r["G"]]
    assert abs(edges[0] - 0.55) <= 1.5e-3
    assert abs(edges[1] - 0.55 * np.sqrt(1 - 0.25)) <= 1.5e-3   # B = Bc_z / 2 for both contacts
    assert r["method"] == "tunnel" and r["contact_gaps_meV"][1][0] == pytest.approx(0.3 * np.sqrt(0.75), abs=1e-6)


@needs_kwant
def test_tunnel_into_a_proximitized_wire(tmp_path):
    from prayoga_negf.jobs import run_job
    from prayoga_negf.sc import MU_B
    path = model_file(tmp_path, chain())
    base = {"contacts": [{"name": "probe", "delta_meV": 0.3}, {"name": "S", "delta_meV": 0.2}],
            "left": 1, "right": 1, "regions": [{"cells": [0, 10], "contact": 1}], "method": "tunnel", "peierls": False,
            "tunnel": {"probe_contact": 0, "wire": "bdg", "cells": [4, 6], "gamma_meV": 1e-3, "dE_meV": 0.002},
            "bias": {"min_mV": 0.3, "max_mV": 0.7, "n": 201}}
    r = run_job(spec(path, "sc_conductance", base), str(tmp_path), log=lambda *a: None, run_id="w0")
    assert abs(edge(r["V"], r["G"]) - 0.5) <= 6e-3
    dos = np.array(r["dos"])
    E = np.array(r["dos_E"])
    assert dos[np.abs(E) < 0.15].max() < 1e-6                    # the wire's gap: no states below Delta_wire
    Ez = 2.0 * MU_B * 1e3 * 1.0 / 2                              # g mu_B B / 2 at 1 T, g = 2
    r = run_job(spec(path, "sc_conductance", {**base, "B_T": [1.0, 0, 0], "g": 2.0}), str(tmp_path),
                log=lambda *a: None, run_id="w1")
    peaks = local_peaks(r["V"], r["G"])                          # the coherence peak splits: Delta_c + Delta_w -+ E_Z
    assert min(abs(peaks - (0.5 - Ez))) <= 6e-3 and min(abs(peaks - (0.5 + Ez))) <= 6e-3


@needs_kwant
def test_short_junction_andreev_levels_and_supercurrent(tmp_path):
    from prayoga_negf import sc as S
    from prayoga_negf.jobs import run_job
    m = chain()
    Z = 1.0                                                      # barrier (eV) on the junction cell
    f = S.device(m, 0, 3, {})[0].finalized()
    tau = S.andreev_conductance(f, [0.0], S.SC(V=lambda site: Z if site.tag[0] == 1 else 0.0))["G"][0]
    assert 0.3 < tau < 0.95
    D = 0.1                                                      # coherence length 2|t| / Delta = 20 cells
    sc = {"contacts": [{"name": "S1", "delta_meV": D * 1e3}, {"name": "S2", "delta_meV": D * 1e3}],
          "left": "normal", "right": "normal", "peierls": False,
          "regions": [{"cells": [0, 200], "contact": 0}, {"cells": [200, 401], "contact": 1}],
          "gate": {"cells": [200, 201], "V_meV": Z * 1e3},
          "abs": {"contact": 1, "phase_min_deg": 60, "phase_max_deg": 180, "n": 3, "levels": 4}}
    r = run_job(spec(model_file(tmp_path, m), "sc_abs", sc, length=401), str(tmp_path), log=lambda *a: None, run_id="abs")
    phi = np.radians(r["phase_deg"])
    E_abs = 1e3 * D * np.sqrt(1 - tau * np.sin(phi / 2) ** 2)
    E1 = np.array(r["E_meV"])[:, 0]
    assert np.allclose(E1, E_abs, rtol=5e-3), (E1, E_abs)
    e, hbar = S.E_CHARGE, S.HBAR
    I_th = e * (D * e) / (2 * hbar) * tau * np.sin(phi) / np.sqrt(1 - tau * np.sin(phi / 2) ** 2) * 1e9
    I = np.array(r["I_nA"])
    assert np.allclose(I[:2], I_th[:2], rtol=5e-2), (I, I_th)
    assert abs(I[2]) < 0.02 * abs(I_th[0])                       # I(pi) = 0
    assert r["Ic_nA"] == pytest.approx(np.abs(I).max())


@needs_kwant
def test_bdg_ldos_of_a_topological_wire_peaks_at_its_end(tmp_path):
    from prayoga_negf.jobs import run_job
    from prayoga_negf.sc import MU_B
    from prayoga_tb import apply
    t, lam, D, g = -1.0, 0.25, 0.1, 20.0
    m = apply(chain(t), [{"kind": "rashba", "lam": lam, "orbitals": ["s"]}])
    mu = -2 * np.hypot(t, lam)
    B = 2 * (2.0 * D) / (g * MU_B)                               # V_Z = 2 Delta: topological
    sc = {"contacts": [{"delta_meV": D * 1e3}], "left": "normal", "right": 0, "mu_meV": mu * 1e3, "g": g,
          "B_T": [B, 0, 0], "peierls": False, "regions": [{"cells": [2, 60], "contact": 0}],
          "gate": {"cells": [0, 2], "V_meV": 1500}, "ldos": {"energy_meV": 0.01}}
    r = run_job(spec(model_file(tmp_path, m, "rashba_model.json"), "sc_ldos", sc, length=60), str(tmp_path),
                log=lambda *a: None, run_id="ldos")
    x = np.array(r["positions"])[:, 0]
    rho = np.array(r["ldos"])
    end, middle = rho[(x >= 2) & (x < 12)].sum(), rho[(x >= 30) & (x < 40)].sum()
    assert end > 20 * middle


def test_abs_needs_two_superconductors():
    from prayoga_negf.jobs import validate_spec
    _, errs = validate_spec(spec("-", "sc_abs", {"regions": [{"cells": [0, 5], "contact": 0}], "abs": {"contact": 0}}))
    assert any("two superconducting regions" in e for e in errs)
