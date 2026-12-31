# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Superconductivity in NEGF Transport (prayoga_negf.sc, phase SC0): each check against an exact result.

* BTK: a 1D chain with a barrier against a superconducting lead - the zero-bias Andreev conductance tends to
  2 tau^2 / (2 - tau)^2 (tau = the normal-state transmission) as Delta / bandwidth -> 0; G = 2 G_N without a barrier.
* Particle-hole symmetry: the spectrum of a closed BdG wire is symmetric in E.
* Zeeman gap closing without spin-orbit coupling: the wire's BdG gap is Delta - g mu_B |B| / 2, so the closing
  fields along x, y, z are in the inverse ratio of the g-tensor's components.
* Lutchyn-Oreg wire (Rashba + Zeeman + Delta, mu at the band bottom): topological for V_Z = g mu_B B / 2 > Delta,
  where the zero-bias conductance into the superconducting wire is quantized at 2e^2/h; below, it is small.
* The normal state of the BdG device reproduces NEGF Transport's transmission (spin-degenerate graphene ribbon, a
  non-orthogonal fit, Peierls phases in a field), and an SK model gives the same as its Wannier-format copy.
* Angles: the measurements' convention (phi from Z, theta from X towards Y) and the plane presets.
"""
import os
import warnings

import numpy as np
import pytest

import _paths

pytestmark = pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")
kwant = pytest.importorskip("kwant")

MODELS = os.path.join(_paths.ROOT, "examples", "negf")


def chain(t=-1.0, a=1.0):
    from prayoga_tb.model import TBModel
    return TBModel(lattice=np.diag([a, 20.0, 20.0]), species=["X"], frac_coords=[[0, 0, 0]], site_orbitals=[["s"]],
                   onsite=[np.zeros((1, 1), complex)], hoppings={(0, 0, (1, 0, 0)): np.array([[t]], complex)},
                   kind="tb", orbital_l=[[0]])


def barrier(Z, cell=5):
    return lambda site: Z if site.tag[0] == cell else 0.0


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


@pytest.mark.parametrize("Z", [0.0, 0.5, 1.0])
def test_btk_andreev_conductance(Z):
    from prayoga_negf import sc as S
    f = S.device(chain(), 0, 10, {}, sc_leads=[1])[0].finalized()
    tau, tau_hi = S.andreev_conductance(f, [0.0, 0.5], S.SC(V=barrier(Z)))["G"]
    r = S.andreev_conductance(f, [0.0, 0.5], S.SC(V=barrier(Z), leads={1: S.Contact(delta=0.002)}))
    assert np.allclose(r["N"], 2) and abs(r["G"][0] - 2 * tau ** 2 / (2 - tau) ** 2) < 1e-3
    assert abs(r["G"][1] - tau_hi) < 1e-4 and r["R_he"][1] < 1e-4      # far above the gap: the normal state
    if Z == 0.0:
        assert abs(r["G"][0] - 2.0) < 1e-3


def test_particle_hole_symmetric_spectrum():
    from prayoga_negf import sc as S
    from prayoga_tb import apply
    m = apply(chain(), [{"kind": "rashba", "lam": 0.3, "orbitals": ["s"]}])
    f = S.closed_wire(m, 0, 30, {})[0].finalized()
    p = S.SC(mu=-1.5, B=(0.4, 0.2, 0.7), g=5.0, regions=[S.Region([0, 30], S.Contact(delta=0.1, phase=0.7))])
    E = S.spectrum(f, p)
    assert np.allclose(np.sort(E), np.sort(-E), atol=1e-10)


def test_zeeman_gap_closing_follows_the_g_tensor():
    from prayoga_negf import sc as S
    m, D = chain(), 0.05
    g = np.diag([2.0, 4.0, 8.0])
    for axis in range(3):
        Bc = 2 * D / (g[axis, axis] * S.MU_B)
        for frac in (0.25, 0.5):
            B = np.zeros(3)
            B[axis] = frac * Bc
            gap = S.bdg_gap(m, 0, {}, S.SC(mu=-1.0, B=B, g=g, peierls=False), S.Contact(delta=D), nk=801)
            assert abs(gap - D * (1 - frac)) < 1e-7, (axis, frac, gap)
        B = np.zeros(3)
        B[axis] = 1.05 * Bc
        assert S.bdg_gap(m, 0, {}, S.SC(mu=-1.0, B=B, g=g, peierls=False), S.Contact(delta=D), nk=801) < 1e-3


def test_lutchyn_oreg_zero_bias_peak():
    from prayoga_negf import sc as S
    from prayoga_tb import apply
    t, lam, D = -1.0, 0.25, 0.1
    m = apply(chain(t), [{"kind": "rashba", "lam": lam, "orbitals": ["s"]}])
    mu = -2 * np.hypot(t, lam)                                 # the band bottom
    f = S.device(m, 0, 10, {}, sc_leads=[1])[0].finalized()
    g = 20.0
    G0 = {}
    for vz in (0.5 * D, 2.0 * D):
        B = (2 * vz / (g * S.MU_B), 0.0, 0.0)                  # along the wire, across the Rashba field
        p = S.SC(mu=mu, B=B, g=g, peierls=False, V=barrier(0.8), leads={1: S.Contact(delta=D)})
        G0[vz] = S.andreev_conductance(f, [0.0], p)["G"][0]
    assert abs(G0[2.0 * D] - 1.0) < 1e-6                         # 2e^2/h: the Majorana zero mode
    assert G0[0.5 * D] < 0.2


def test_normal_state_matches_transmission():
    from prayoga_negf import SKModel, sc as S
    from prayoga_negf.observables import transmission
    from prayoga_negf.system import device
    for name in ("negf-zigzag-ribbon/graphene_pz_model.json", "negf-graphene-nonorthogonal/graphene_nonorth_model.json"):
        m = SKModel.load(os.path.join(MODELS, name))
        E = [-0.7, 0.05, 1.1]
        T, _ = transmission(device(m, 0, 3, {1: 4, 2: 1})[0].finalized(), m, E)
        f = S.device(m, 0, 3, {1: 4, 2: 1})[0].finalized()
        r = S.andreev_conductance(f, E, S.SC(), non_orthogonal=m.non_orthogonal)
        assert np.allclose(r["G"], T, atol=1e-8), name           # spinful G in 2e^2/h = T of one spin
        assert np.allclose(r["T_ee"] / 2, T, atol=1e-8)


def test_peierls_in_the_bdg_device():
    from prayoga_negf import SKModel, sc as S
    from prayoga_negf.observables import transmission
    from prayoga_negf.system import device
    m = SKModel.load(os.path.join(MODELS, "negf-zigzag-ribbon/graphene_pz_model.json"))
    B = (0.0, 0.0, 400.0)                                        # strong, perpendicular: Landau levels in a ribbon
    E = [0.2, 0.9]
    T, _ = transmission(device(m, 0, 3, {1: 6, 2: 1}, field={"B": B})[0].finalized(), m, E)
    f = S.device(m, 0, 3, {1: 6, 2: 1})[0].finalized()
    r = S.andreev_conductance(f, E, S.SC(B=B, g=0.0))
    assert np.allclose(r["G"], T, atol=1e-8)


def test_sk_and_wannier_format_agree():
    from prayoga_negf import SKModel, sc as S
    from prayoga_tb.model import TBModel
    sk = SKModel.load(os.path.join(MODELS, "negf-zigzag-ribbon/graphene_pz_model.json"))
    tb = TBModel.from_model(sk)
    p = S.SC(mu=0.3, B=(0.5, 0.0, 1.0), g=2.0, regions=[S.Region([2, 6], S.Contact(delta=0.05))])
    out = [S.andreev_conductance(S.device(m, 0, 8, {1: 3, 2: 1})[0].finalized(), [0.0, 0.03], p)["G"]
           for m in (sk, tb)]
    assert np.allclose(out[0], out[1], atol=1e-8)


def test_angles_and_planes():
    from prayoga_negf import sc as S
    assert np.allclose(S.b_spherical(1, 0, 0), [0, 0, 1])           # phi = 0: along Z (the wire)
    assert np.allclose(S.b_spherical(1, 0, 90), [1, 0, 0])          # theta = 0, phi = 90: X
    assert np.allclose(S.b_spherical(1, 90, 90), [0, 1, 0])         # theta = 90: Y
    assert np.allclose(S.b_in_plane("XY", 2, 90), [0, 2, 0]) and np.allclose(S.b_in_plane("XY", 2, 0), [2, 0, 0])
    assert np.allclose(S.b_in_plane("XZ", 1, 0), [0, 0, 1]) and np.allclose(S.b_in_plane("XZ", 1, 90), [1, 0, 0])
    assert np.allclose(S.b_in_plane("YZ", 1, 90), [0, 1, 0])


def test_gap_of_a_contact_in_field_and_temperature():
    from prayoga_negf import sc as S
    c = S.Contact(delta=3e-4, Tc=4.5, Bc=[2.0, 2.0, 0.5])
    assert c.gap([0, 0, 0], 0.0) == 3e-4 and c.gap([0, 0, 0.5], 0.0) == 0.0 and c.gap([0, 0, 0], 5.0) == 0.0
    assert abs(c.gap([1.0, 0, 0], 0.0) - 3e-4 * np.sqrt(0.75)) < 1e-15
    assert abs(c.gap([0, 0, 0], 2.25) / 3e-4 - np.tanh(1.74)) < 1e-12


def test_thermal_smearing_keeps_the_area():
    from prayoga_negf import sc as S
    E = np.linspace(-1e-3, 1e-3, 401)
    G = (np.abs(E) < 2e-4).astype(float)
    Gs = S.thermal_smear(E, G, 0.5)
    assert abs(Gs.sum() - G.sum()) / G.sum() < 0.02 and Gs.max() < 1.0 and Gs[200] > 0.5
