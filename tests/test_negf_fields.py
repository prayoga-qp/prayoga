# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""NEGF Transport in magnetic and electric fields (phase M2b), checked against exact statements.

Graphene p_z (t = -2.7 eV), zigzag ribbons cut along a1:
* Landau levels: the lead (ribbon) bands of a 300 T field have flat levels at E_n = sqrt(2 n e ħ v_F^2 B) (the
  Dirac formula, within 0.5 % on the lattice) - this fixes the size of the Peierls phase (e/ħ).
* Quantum Hall effect: T(E) is exactly 1, 3, 5 between the Landau levels (spinless graphene: 2n + 1).
* Flux periodicity: one flux quantum h/e per hexagon leaves every loop phase a multiple of 2π, so T(E) at
  B and at B + (h/e)/A_hex are equal.
* Gauge invariance: moving the gauge origin changes A by a constant - a pure gauge - and T(E) does not change.
* The leads stay periodic in any field direction: a perfect ribbon transmits exactly its lead modes, also for a
  non-orthogonal fit (the overlaps take the same phases) and with a transverse electric field.
* The electric field adds e E·(r - origin) to every on-site energy; a field along the device is refused.
* Zeeman (spin) through the job: spin-resolved T_up(E) = T0(E - g mu_B B/2), T_down(E) = T0(E + g mu_B B/2).
* Jobs: field_sweep (a T(B, E) map) and lead_bands run and write their files; specs are checked.
"""
import os

import numpy as np
import pytest

import _paths

pytestmark = pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")
kwant = pytest.importorskip("kwant")

GRAPHENE = os.path.join(_paths.ROOT, "negf", "examples", "models", "graphene_pz_model.json")
MU_B = 5.7883818060e-5
FLUX_QUANTUM = 4.135667696e5          # h/e in T Å^2


def graphene():
    from prayoga_tb import load_model
    return load_model(GRAPHENE)


def dirac_levels(model, B, n_max=3):
    b = model.bonds[0]
    t = abs(model.hopping(b["i"], b["j"], b["d_vec"])[0, 0])
    hv = 1.5 * t * np.linalg.norm(b["d_vec"])                   # ħ v_F in eV Å
    lB = np.sqrt(FLUX_QUANTUM / (2 * np.pi * B))               # magnetic length in Å
    return [np.sqrt(2 * n) * hv / lB for n in range(1, n_max + 1)]


def ribbon(model, width=40, length=4, field=None, **kw):
    from prayoga_negf.system import device
    return device(model, 0, length, {1: width, 2: 1}, field=field, **kw)[0].finalized()


def T_of(fs, model, E):
    from prayoga_negf.observables import transmission
    return np.asarray(transmission(fs, model, E)[0])


def test_landau_levels_in_the_ribbon_bands():
    from prayoga_negf.observables import lead_bands
    g = graphene()
    B = 300.0
    k, bands = lead_bands(ribbon(g, field={"B": [0, 0, B]}), g, nk=241)
    E1, E2 = dirac_levels(g, B, 2)
    for En in (E1, E2):
        near = bands[np.abs(bands - En) < 0.03 * En]
        assert near.size > 10                                   # a flat level, many k-points
        assert abs(np.median(near) - En) < 0.005 * En


def test_quantum_hall_plateaus():
    g = graphene()
    B = 300.0
    E1, E2, E3 = dirac_levels(g, B, 3)
    probes = [0.5 * E1, -0.5 * E1, 0.5 * (E1 + E2), 0.5 * (E2 + E3)]
    T = T_of(ribbon(g, field={"B": [0, 0, B]}), g, probes)
    assert np.allclose(T, [1, 1, 3, 5], atol=1e-6)
    T0 = T_of(ribbon(g), g, probes)                             # without the field: not quantised the same way
    assert not np.allclose(T0, [1, 1, 3, 5], atol=1e-3)


def test_flux_quantum_per_hexagon_is_invisible():
    g = graphene()
    A_hex = abs(np.cross(g.lattice[0], g.lattice[1])[2])
    period = FLUX_QUANTUM / A_hex
    E = [-0.7, 0.2, 1.1]
    a = T_of(ribbon(g, width=12, field={"B": [0, 0, 400.0]}), g, E)
    b = T_of(ribbon(g, width=12, field={"B": [0, 0, 400.0 + period]}), g, E)
    assert np.allclose(a, b, atol=1e-8) and period > 7e4


def test_gauge_origin_does_not_matter():
    from prayoga_negf.system import Field
    g = graphene()
    E = [-0.9, 0.35, 1.3]
    T = []
    for origin in ([0, 0, 0], [3.7, -11.2, 0.4]):
        f = Field(B=[0, 0, 250.0], u=g.lattice[0], origin=origin)
        T.append(T_of(ribbon(g, width=16, field=f), g, E))
    assert np.allclose(T[0], T[1], atol=1e-9)


@pytest.mark.parametrize("B", [[0, 0, 200.0], [150.0, 0, 0], [0, 80.0, 120.0]])
def test_perfect_ribbon_transmits_its_modes(B):
    g = graphene()
    fs = ribbon(g, width=10, field={"B": B, "E": [0, 0.02, 0.0]})
    E = [-1.1, -0.3, 0.45, 1.6]
    modes = [fs.leads[0].modes(e)[1].nmodes for e in E]
    assert np.allclose(T_of(fs, g, E), modes, atol=1e-8) and max(modes) > 0


def test_non_orthogonal_fit_in_a_field():
    from prayoga_tb import SKModel
    d = SKModel.load(GRAPHENE).to_dict()
    d["settings"]["non_orthogonal"] = True
    d["params"].update({"s_pzpzp_0": 0.1, "s_pzpzs_0": 0.0, "eta_s_pzpzp": 2.5, "eta_s_pzpzs": 2.5})
    m = SKModel.from_dict(d)
    fs = ribbon(m, width=10, field={"B": [0, 0, 250.0]})
    from prayoga_negf.observables import solver_params
    E = [-0.8, 0.3, 1.2]
    modes = [fs.leads[0].modes(e, params=solver_params(m, e))[1].nmodes for e in E]
    assert np.allclose(T_of(fs, m, E), modes, atol=1e-8)


def test_electric_field_on_site_and_refusals():
    from prayoga_negf.system import Field
    g = graphene()
    Ey = 0.05
    fs = ribbon(g, width=6, length=2, field={"E": [0, Ey, 0]})
    H = fs.hamiltonian_submatrix()
    pos = np.array([s.pos for s in fs.sites])
    origin = pos.mean(axis=0)
    assert np.allclose(np.real(np.diag(H)), Ey * (pos[:, 1] - origin[1]), atol=1e-12)
    with pytest.raises(ValueError, match="across the transport direction"):
        Field(E=[0.01, 0, 0], u=[1, 0, 0])
    with pytest.raises(ValueError, match="across the transport direction"):
        ribbon(g, width=4, field={"E": [0.01, 0, 0]})


def test_zeeman_spin_resolved_through_a_job(tmp_path):
    from prayoga_negf.jobs import run_job
    B, g_e = 40.0, 2.0
    spec = {"model": {"file": GRAPHENE}, "transport_axis": 0, "length": 3, "cells": {1: 6, 2: 1},
            "energies": {"min": -1.0, "max": 1.0, "n": 9},
            "field": {"B": [0, 0, B], "peierls": False, "g": g_e}}
    r = run_job(spec, str(tmp_path), log=lambda *a: None)
    base = run_job({**spec, "field": {}, "energies": {"min": -1.0 - 0.01, "max": 1.0 + 0.01, "n": 2}},
                   str(tmp_path), log=lambda *a: None)
    assert base["spin_degeneracy"] == 2 and r["spin_degeneracy"] == 1
    from prayoga_negf.observables import transmission
    g = graphene()
    E = np.array(r["E"])
    half = 0.5 * g_e * MU_B * B
    fs0 = ribbon(g, width=6, length=3)
    up = np.asarray(transmission(fs0, g, E - half)[0])
    dn = np.asarray(transmission(fs0, g, E + half)[0])
    assert np.allclose(r["T_up"], up, atol=1e-8) and np.allclose(r["T_down"], dn, atol=1e-8)


def test_field_sweep_and_lead_bands_jobs(tmp_path):
    from prayoga_negf.jobs import run_job, validate_spec
    base = {"model": {"file": GRAPHENE}, "transport_axis": 0, "length": 3, "cells": {1: 30, 2: 1},
            "energies": {"min": 0.05, "max": 0.3, "n": 4}, "field": {"zeeman": False}}
    r = run_job({**base, "calculation": "field_sweep",
                 "field_sweep": {"B_min": 250, "B_max": 350, "n": 3, "direction": "out-of-plane"}},
                str(tmp_path), log=lambda *a: None)
    T = np.array(r["T"])
    assert T.shape == (3, 4) and np.allclose(T, 1.0, atol=1e-6)          # below E_1 at every field: T = 1
    assert np.allclose(r["direction"], [0, 0, 1]) and os.path.exists(os.path.join(r["out_dir"], "field_sweep.png"))
    b = run_job({**base, "calculation": "lead_bands", "lead_bands": {"nk": 31}, "field": {"B": [0, 0, 300.0]}},
                str(tmp_path), log=lambda *a: None)
    # 30 cells x 2 sites, doubled for spin by the (default) Zeeman term
    assert np.array(b["bands"]).shape == (31, 120) and os.path.exists(os.path.join(b["out_dir"], "lead_bands.csv"))
    _, errs = validate_spec({**base, "calculation": "field_sweep", "field_sweep": {"n": 1, "direction": "up"}})
    assert any("field_sweep" in e for e in errs)
    _, errs = validate_spec({**base, "field": {"B": [1, 2]}})
    assert any("field:" in e for e in errs)
