# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""NEGF Transport, Phase 2: self-consistent NEGF-Poisson.

Exact or textbook checks, layer by layer:
* RGF: the Caroli T(E) on a device with a random potential equals Kwant's scattering-matrix T(E), with leads one
  or two cells long; the Sancho-Rubio self-energy equals Kwant's at real energies;
* density: the contour gives the exact occupations of a closed system (eigenstates), half filling of graphene
  at E_F = 0, translation invariance in a clean ribbon, the bias-window integral matches the contour, and a rigid
  shift of everything equals a shift of mu;
* Poisson: exact finite-difference answers (linear Laplace profile, a charged sheet, a dielectric interface);
* self-consistency: under a distant gate the induced charge agrees with the Thomas-Fermi (local density of
  states) linear response within 2 %; at E_F = 0 a biased symmetric ribbon has an antisymmetric potential;
* jobs: ``scf`` and ``scf_iv`` run, write their files, give I(0) = 0 and a one-channel current 2e^2/h V, and stop
  when cancelled.
"""
import os

import numpy as np
import pytest

import _paths

pytestmark = pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")
kwant = pytest.importorskip("kwant")

MODEL_FILE = os.path.join(_paths.ROOT, "negf", "examples", "models", "graphene_pz_model.json")
G0 = 7.748091729e-5
KT = 0.0259


def graphene():
    from prayoga_negf import SKModel
    return SKModel.load(MODEL_FILE)


def block_device(length=5, width=4, lead_cells=1, leads=("left", "right")):
    from prayoga_negf.rgf import BlockDevice
    from prayoga_negf.system import device
    fs = device(graphene(), 0, length, {1: width, 2: 1}, lead_cells=lead_cells, potential=True,
                leads=leads)[0].finalized()
    return fs, BlockDevice(fs, 0)


@pytest.mark.parametrize("lead_cells", [1, 2])
def test_rgf_transmission_equals_kwant(lead_cells):
    fs, bd = block_device(lead_cells=lead_cells)
    U = np.random.default_rng(1).normal(0, 0.2, len(fs.sites))
    for E in (-1.3, 0.4, 2.1):
        Tk = kwant.smatrix(fs, E, params={"V": lambda s: U[fs.id_by_site[s]]}).transmission(1, 0)
        assert abs(Tk - bd.transmission(E, bd.site_to_orb(U))) < 1e-9


def test_sancho_rubio_self_energy_equals_kwant():
    fs, bd = block_device(lead_cells=2)
    for L in bd.leads:
        ref = L.kwant_lead.selfenergy(0.37)
        sr = L.sigma(0.37 + 1e-8j)
        assert np.abs(sr - ref).max() < 1e-5 * np.abs(ref).max()


def test_contour_gives_exact_occupations_of_a_closed_system():
    from prayoga_negf.density import equilibrium_density, fermi
    _, bd = block_device(length=4, width=3, leads=())
    ev, vec = np.linalg.eigh(bd.H.toarray())
    for kT in (KT, 8.617e-4):                                   # 300 K and 10 K
        exact = (np.abs(vec) ** 2 * fermi(ev, 0.3, kT)).sum(axis=1)
        assert np.abs(equilibrium_density(bd, 0.3, kT) - exact).max() < 1e-7


def test_open_ribbon_density():
    from prayoga_negf.density import equilibrium_density, window_density
    fs, bd = block_device()
    assert np.abs(equilibrium_density(bd, 0.0, KT) - 0.5).max() < 1e-7       # half filling (particle-hole symmetry)
    n1 = equilibrium_density(bd, 0.4, KT)
    tag = {(tuple(s.tag), s.family.name): i for i, s in enumerate(fs.sites)}
    for (t, f), i in tag.items():                                                # clean ribbon: translation invariant
        j = tag.get(((t[0] + 1,) + t[1:], f))
        if j is not None:
            assert abs(n1[i] - n1[j]) < 1e-9
    w = window_density(bd, [0.4, 0.4], KT, 0.2, dE=0.001)                       # real-axis window vs contour
    assert np.abs(equilibrium_density(bd, 0.2, KT) + w - n1).max() < 5e-5
    u = 0.15                                                                     # rigid shift = shift of mu
    shifted = equilibrium_density(bd, 0.4, KT, U_orb=np.full(bd.n_orbs, u), shifts=[u, u])
    assert np.abs(shifted - equilibrium_density(bd, 0.4 - u, KT)).max() < 1e-7


def test_poisson_exact_cases():
    from prayoga_negf.poisson import EPS0, PoissonGrid
    P = np.array([[x, 0, 0] for x in np.linspace(0, 20, 11)])
    g = PoissonGrid(P, (-1, 21), spacing=1.0, vacuum=3)
    phi = g.solve(np.zeros(len(P)), -0.5, 0.5)
    assert np.abs(g.at_sites(phi) - (-0.5 + (P[:, 0] + 1) / 22)).max() < 1e-12
    S = np.array([[10.0, y, z] for y in range(-3, 4) for z in range(-3, 4)], dtype=float)
    g2 = PoissonGrid(S, (-1, 21), spacing=1.0, vacuum=0.0)
    phi = g2.solve(np.full(len(S), 1.0 / len(S)), 0, 0)
    assert abs(phi.max() - 1.0 / 49 * 22 / 4 / EPS0) < 1e-9                     # sheet: sigma L / (4 eps0)
    g3 = PoissonGrid(P, (0, 20), spacing=1.0, vacuum=2, dielectrics=[{"box": {"x": [10.5, 30]}, "eps_r": 4.0}])
    phi = g3.solve(np.zeros(len(P)), 0, 1.0)
    assert abs(phi[10, 0, 0] - 10 * 4 / 51.5) < 1e-12                            # eps 1 | eps 4 interface at 10.5


def test_gated_ribbon_matches_thomas_fermi_linear_response():
    from prayoga_negf.scf import SelfConsistent
    es = {"mu": 0.6, "gates": [{"side": "below", "distance": 10.0, "voltage": 0.05}], "vacuum": 4, "grid": 1.0}
    sc = SelfConsistent(graphene(), {"transport_axis": 0, "length": 10, "cells": {"1": 4, "2": 1}}, es)
    r = sc.solve()
    assert r["converged"] and r["dn"].sum() > 0                                  # a positive gate adds electrons
    n, d = sc.n_sites, 0.01

    def at_mu(x):
        sc.mu += x
        v = sc.site_density(np.zeros(n), 0.0)
        sc.mu -= x
        return v
    rho = (at_mu(d) - at_mu(-d)) / (2 * d)                                       # local DOS per site
    phi_ext = sc.grid.at_sites(sc.grid.solve(np.zeros(n), 0, 0))
    resp = np.array([sc.grid.at_sites(sc.grid.solve(np.eye(n)[i], 0, 0)) for i in range(n)]).T - phi_ext[:, None]
    U_tf = np.linalg.solve(np.eye(n) + resp @ np.diag(rho), -phi_ext)
    assert abs(r["dn"].sum() / (-rho * U_tf).sum() - 1) < 0.02


def test_biased_ribbon_potential_is_antisymmetric_at_charge_neutrality():
    from prayoga_negf.scf import SelfConsistent
    sc = SelfConsistent(graphene(), {"transport_axis": 0, "length": 8, "cells": {"1": 5, "2": 1}},
                        {"mu": 0.0, "vacuum": 4, "dE": 0.002, "tol_meV": 0.05, "max_iter": 120})
    r = sc.solve(0.2)
    assert r["converged"]
    P = sc.frame_positions
    L, Ym = P[:, 0].max(), P[:, 1].max()
    mirror = [int(np.argmin(np.linalg.norm(P - [L - p[0], Ym - p[1], p[2]], axis=1))) for p in P]
    assert np.abs(r["U"] + r["U"][mirror]).max() < 1e-3
    assert r["U"][P[:, 0] < 1].mean() > 0 > r["U"][P[:, 0] > L - 1].mean()     # higher on the +V/2 side


def test_scf_jobs(tmp_path):
    from prayoga_negf.jobs import Cancelled, run_job, validate_spec
    base = {"model": {"file": MODEL_FILE}, "length": 6, "cells": {"1": 4, "2": 1},
            "electrostatics": {"mu": 0.3, "vacuum": 4,
                               "gates": [{"side": "below", "distance": 4, "voltage": 0.5, "eps_r": 3.9, "x": [4, 10]}]}}
    r = run_job({**base, "calculation": "scf", "energies": {"min": -1, "max": 1, "n": 11}}, str(tmp_path),
                log=lambda *a: None, run_id="scf")
    assert r["scf"]["converged"] and r["scf"]["induced_electrons"] > 0
    assert np.allclose(r["T_flat"], 1.0) and len(r["U"]) == len(r["positions"])
    for f in ("sites.csv", "transmission.csv", "profile.csv", "convergence.csv", "potential.png", "charge.png",
              "transmission.png", "convergence.png", "result.json"):
        assert os.path.isfile(tmp_path / "scf" / f)
    iv = run_job({**base, "calculation": "scf_iv", "iv": {"bias_min": -0.1, "bias_max": 0.1, "n": 3, "dE": 0.004}},
                 str(tmp_path), log=lambda *a: None, run_id="iv")
    I = np.array(iv["I"])
    assert I[1] == 0.0 and all(x["converged"] for x in iv["scf"])
    assert np.allclose(I[[0, 2]], G0 * np.array([-0.1, 0.1]), rtol=0.02)        # one open channel
    with pytest.raises(Cancelled):
        run_job({**base, "calculation": "scf"}, str(tmp_path), cancelled=lambda: True, log=lambda *a: None,
                run_id="stop")
    _, errs = validate_spec({**base, "calculation": "scf", "electrostatics": {"temperature_K": 0, "grid": 10,
                                                                             "gates": [{"voltage": 1}]}})
    assert len(errs) == 3
