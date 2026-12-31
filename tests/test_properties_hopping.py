# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Hopping transport (boltzmann.hopping): the resistor network against closed forms (ordered cubic lattice with
Miller–Abrahams and Marcus rates, a disordered ring = conductances in series), Heikes' Seebeck, localised Γ states
of a supercell equal to the atomic levels, and the fits. Moved from SKFitter dev-1.1."""
import numpy as np
import pytest

import _paths  # noqa: F401 - the source folders
import prayoga_properties as P
from prayoga_tb import textbook
from prayoga_tb import TBModel
from prayoga_properties.services.units import HBAR_EVS, KB_EV

Q = 1.602176634e-19
T_, A_ = 0.05, 3.0


def _run(model, **p):
    d = P.run(model, "boltzmann.hopping", p)["data"]
    return {k: np.asarray(v) if isinstance(v, list) else v for k, v in d.items()}


def _G(c, w, T, g=2):
    return g * Q * c * (1 - c) * w / (KB_EV * T)


@pytest.fixture(scope="module")
def cubic():
    return textbook.cubic_s(t=T_, a=A_)


def test_ordered_cubic_miller_abrahams(cubic):
    d = _run(cubic, rates="miller_abrahams", nu0=1e12, xi=2.0, r_max=3.5, carriers=[0.3], temperatures=[300.0])
    s = d["sigma"][0, 0]
    expect = _G(0.3, 1e12 * np.exp(-2 * A_ / 2.0), 300.0) / (A_ * 1e-10)
    assert s[0, 0] == pytest.approx(expect, rel=1e-6)
    assert np.allclose(np.diag(s), s[0, 0], rtol=1e-9) and abs(s[0, 1]) < 1e-9 * s[0, 0]
    assert d["pairs"] == 3


def test_ordered_cubic_marcus_and_heikes(cubic):
    lam, T = 0.4, 400.0
    d = _run(cubic, rates="marcus", reorganisation=lam, r_max=3.5, carriers=[0.2], temperatures=[T])
    kT = KB_EV * T
    w = 2 * np.pi / HBAR_EVS * T_ ** 2 / np.sqrt(4 * np.pi * lam * kT) * np.exp(-lam / (4 * kT))
    assert d["sigma"][0, 0, 0, 0] == pytest.approx(_G(0.2, w, T) / (A_ * 1e-10), rel=1e-6)
    heikes = -(KB_EV) * np.log((1 - 0.2) / 0.2)                              # V/K, electrons
    assert d["seebeck"][0, 0] == pytest.approx(heikes, rel=1e-6)


def _ring(eps, a=3.0, t=0.05):
    n = len(eps)
    hops = {(i, (i + 1) % n, (1 if i == n - 1 else 0, 0, 0)): np.array([[-t]], complex) for i in range(n)}
    return TBModel(lattice=np.diag([n * a, 30.0, 30.0]), species=["X"] * n,
                   frac_coords=[[i / n, 0, 0] for i in range(n)], site_orbitals=[["s"]] * n,
                   onsite=[np.array([[e]], complex) for e in eps], hoppings=hops, orbital_l=[[0]] * n)


def test_disordered_ring_is_conductances_in_series():
    rng = np.random.default_rng(3)
    eps = rng.uniform(-0.1, 0.1, 7)
    m = _ring(eps)
    T, mu, lam = 300.0, 0.02, 0.3
    d = _run(m, rates="marcus", reorganisation=lam, r_max=3.5, against="mu", mu={"min": mu, "max": mu, "n": 1},
             temperatures=[T])
    kT = KB_EV * T
    f = 1 / (1 + np.exp((eps - mu) / kT))
    G = []
    for i in range(7):
        j = (i + 1) % 7
        w = 2 * np.pi / HBAR_EVS * 0.05 ** 2 / np.sqrt(4 * np.pi * lam * kT) * np.exp(-(eps[j] - eps[i] + lam) ** 2
                                                                                       / (4 * lam * kT))
        G.append(2 * Q * f[i] * (1 - f[j]) * w / kT)
    expect = 7 * 3.0 / (30.0 * 30.0 * 1e-10 * np.sum(1 / np.array(G)))
    assert d["sigma"][0, 0, 0, 0] == pytest.approx(expect, rel=1e-6)
    assert abs(d["sigma"][0, 0, 1, 1]) < 1e-12 * expect


def test_states_mode_localises_to_the_atoms(cubic):
    sc = cubic.supercell(np.eye(3, dtype=int) * 3)
    p = dict(rates="marcus", reorganisation=0.4, r_max=3.5, carriers=[0.3], temperatures=[300.0])
    lev = _run(cubic, **p)
    st = _run(sc, sites="states", e_min=-1.0, e_max=1.0, supercell=[1, 1, 1], **p)
    assert len(st["site_energies"]) == 27
    assert np.allclose(st["site_energies"], 0.0, atol=1e-8)
    assert st["sigma"][0, 0, 0, 0] == pytest.approx(lev["sigma"][0, 0, 0, 0], rel=1e-5)


def test_activation_energy_of_marcus(cubic):
    lam = 0.6
    r = P.run(cubic, "boltzmann.hopping", dict(rates="marcus", reorganisation=lam, r_max=3.5, carriers=[0.5],
                                               temperatures=[250, 300, 350, 400, 450]))
    tab = [v for v in r["views"] if v.get("type") == "table"][0]
    ea_sigT = tab["rows"][0][5]
    assert ea_sigT == pytest.approx(lam / 4, rel=0.15)                      # σT ∝ T^-1/2 e^(-λ/4kT)


def test_states_mode_one_state_per_cell(cubic):
    """One state per cell: its images are separate sites in the supercell, each bond with its own J = t from H(R) -
    also the bond to its own image in the next supercell (H(Γ) gave |on-site energy| there: a defect
    supercell's median |J| came out at the on-site energy). σ equals the atomic levels' for any supercell."""
    p = dict(rates="marcus", reorganisation=0.4, r_max=3.5, carriers=[0.3], temperatures=[300.0])
    lev = _run(cubic, sites="levels", e_min=-1.0, e_max=1.0, **p)
    assert lev["pairs"] == 3 and np.allclose(lev["transfer_integrals"], T_)
    for M in ([1, 1, 1], [2, 2, 2], [3, 1, 2]):
        st = _run(cubic, sites="states", e_min=-1.0, e_max=1.0, supercell=M, **p)
        assert len(st["site_energies"]) == int(np.prod(M))
        assert st["pairs"] == 3 * int(np.prod(M))
        assert np.allclose(st["transfer_integrals"], T_, rtol=1e-8)
        assert np.allclose(st["sigma"][0, 0], lev["sigma"][0, 0], rtol=1e-6)


def test_states_mode_two_states_and_both_images(cubic):
    """A 2 x 1 x 1 cell: the two states couple through two images at 3 Å, now two bonds of J = t each (H(Γ) folded
    them into one bond of 2t), and each couples to its own images along y and z. No warnings; σ = the cubic lattice's."""
    sc = cubic.supercell([[2, 0, 0], [0, 1, 0], [0, 0, 1]])
    p = dict(rates="marcus", reorganisation=0.4, r_max=3.5, carriers=[0.3], temperatures=[300.0])
    r = P.run(sc, "boltzmann.hopping", dict(sites="states", e_min=-1.0, e_max=1.0, supercell=[1, 1, 1], **p))
    assert r["warnings"] == []
    d = r["data"]
    assert d["pairs"] == 6
    assert np.allclose(np.asarray(d["transfer_integrals"]), T_, rtol=1e-8)
    lev = _run(cubic, sites="levels", e_min=-1.0, e_max=1.0, **p)
    assert np.allclose(np.asarray(d["sigma"])[0, 0], lev["sigma"][0, 0], rtol=1e-6)


def test_states_mode_warns_about_spread_states(cubic):
    """A slice through the middle of a band (a metal's states at one energy): they cannot be localised in the
    supercell, and the run says so."""
    r = P.run(cubic, "boltzmann.hopping", dict(sites="states", e_min=-2.1 * T_,
                                               e_max=-1.9 * T_, supercell=[4, 4, 4], rates="marcus", reorganisation=0.4,
                                               r_max=3.5, carriers=[0.3], temperatures=[300.0]))
    assert any("not localised" in w for w in r["warnings"])


def test_states_mode_supercell_half_way_warning():
    """An even supercell puts a state's neighbour half a supercell away: the state's tail on the atoms there can be
    on either side. Two s levels per cell (a chain, gap 2v, hopping t): 2 cells warn and give J = 0.039 / 0.101 for
    one 0.070 bond; 5 cells do not warn, and J equals the Fourier transform of the lower band's E(k) to 1e-3."""
    a, t, v = 3.0, 0.4, 1.0
    m = TBModel(lattice=np.diag([2 * a, 30.0, 30.0]), species=["X", "Y"], frac_coords=[[0, 0, 0], [0.5, 0, 0]],
                site_orbitals=[["s"], ["s"]], onsite=[np.array([[-v]], complex), np.array([[v]], complex)],
                hoppings={(0, 1, (0, 0, 0)): np.array([[-t]], complex), (1, 0, (1, 0, 0)): np.array([[-t]], complex)},
                orbital_l=[[0], [0]])
    p = dict(sites="states", e_min=-2.0, e_max=0.0, rates="marcus", reorganisation=0.4, r_max=7.0, carriers=[0.3],
             temperatures=[300.0])
    even = P.run(m, "boltzmann.hopping", dict(supercell=[2, 1, 1], **p))
    odd = P.run(m, "boltzmann.hopping", dict(supercell=[5, 1, 1], **p))
    assert any("half a supercell" in w for w in even["warnings"])
    assert not any("half a supercell" in w for w in odd["warnings"])
    # lower band E(k) = -sqrt(v² + 4t² cos²(ka)): its nearest-neighbour J(2a) from the Fourier transform
    k = np.arange(400) / 400 * 2 * np.pi / (2 * a)
    E = -np.sqrt(v ** 2 + 4 * t ** 2 * np.cos(k * a) ** 2)
    J1 = abs(np.mean(E * np.cos(k * 2 * a)))
    Jodd = np.asarray(odd["data"]["transfer_integrals"])
    assert np.allclose(Jodd, J1, rtol=1e-3)


def test_states_mode_default_supercell_is_odd(cubic):
    """The default supercell is 3×3×3 (odd: no neighbour half a supercell away)."""
    assert P.get("boltzmann.hopping").inputs["supercell"].default == [3, 3, 3]
    r = P.run(cubic, "boltzmann.hopping", dict(sites="states", e_min=-1.0, e_max=1.0, rates="marcus",
                                               reorganisation=0.4, r_max=3.5, carriers=[0.3], temperatures=[300.0]))
    assert len(r["data"]["site_energies"]) == 27 and r["warnings"] == []
