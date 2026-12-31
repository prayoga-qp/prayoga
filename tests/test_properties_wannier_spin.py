# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Properties: the spin operator of spinor Wannier models (the functions' own sigma(R)) in the spin Hall conductivity,
the spin Berry curvature and the spin colouring of the bands.

* sigma(k) has the phases of H(k): a model whose "spin" blocks are its own H blocks gives sigma(k) = H(k) at any k,
  with the orbital centres off the atoms (the orbital-centre gauge, the same R list).
* A model whose sigma(R) is the on-site Pauli matrix gives the same SHC as the ideal operator (Kane-Mele: -e^2/h).
* A random unitary on each site's spinor basis (H -> V^dagger H V, sigma -> V^dagger sigma V) leaves the SHC unchanged with sigma(R);
  the ideal operator in the rotated basis does not (the test has teeth).
* Any spin axis: n.sigma for n = [1, 1, 1]; the SHC is linear in n.
* Band colouring: degenerate states (Kramers pairs) show their pair's mean spin.
* The iron spin-orbit illustrative example: the lowest band at Gamma has |<sigma_z>| = 0.99 with sigma(R), 0.58 with the
  ideal operator (the s functions mix spin); sigma(k) is Hermitian.
"""
import gzip
import os
import sys

import numpy as np
import pytest

import _paths

sys.path.insert(0, os.path.join(_paths.ROOT, "properties"))
FE_SOC = os.path.join(_paths.ROOT, "examples", "wannier", "wannier-iron-soc", "wannier", "fe_soc_model.json.gz")
PAULI = [np.array([[0, 1], [1, 0]], complex), np.array([[0, -1j], [1j, 0]], complex), np.diag([1.0, -1.0]).astype(complex)]


def _copy(m, *, onsite=None, hops=None, spin=None, offsets=None):
    from prayoga_tb.model import TBModel
    n = m.n_sites
    return TBModel(lattice=m.lattice, species=m.species, frac_coords=m.frac_coords,
                   site_orbitals=[m.orbital_labels(i) for i in range(n)],
                   onsite=onsite if onsite is not None else [m.onsite(i) for i in range(n)],
                   hoppings=hops if hops is not None else dict(m._hop), spinful=m.spinful, soc=m.soc, kind="wannier",
                   source={"wannier90": {"spin": "spinor"}}, orbital_offsets=offsets,
                   matrices={"spin": spin} if spin is not None else None)


def _km(**kw):
    from prayoga_tb import textbook as T
    return T.kane_mele(**kw)


def _shc(m, axis, nk=24, E=(0.0,)):
    from prayoga_properties.geometric import kubo
    from prayoga_properties.services import kspace
    from prayoga_properties.services.bloch import Kernel
    K = Kernel(m)
    acc, n_k, _ = kubo.fermi_sea_sum(K, kspace.reciprocal(m), (nk, nk, 1), "x", "y", np.array(E), 0.0, axis, 256,
                                     1e-4, False)
    return acc / n_k


def _rand_k(n, seed=0):
    return np.random.RandomState(seed).uniform(-2, 2, (n, 3))


def test_sigma_k_has_the_phases_of_h_k():
    """The 'spin' blocks set to H's own blocks: sigma(k) must equal H(k) exactly, centres off the atoms included."""
    from prayoga_properties.services.bloch import Kernel
    km = _km(lam_so=0.1, lam_v=0.2)
    offs = [np.array([[0.1, -0.2, 0.05], [-0.15, 0.1, 0.0]]), np.array([[0.2, 0.1, -0.05], [0.0, -0.1, 0.1]])]
    blocks = {key: np.stack([b] * 3) for key, b in km._hop.items()}
    for i in range(km.n_sites):
        blocks[(i, i, (0, 0, 0))] = np.stack([km.onsite(i)] * 3)
    m = _copy(km, spin=blocks, offsets=offs)
    K = Kernel(m)
    assert K.spin_source == "wannier"
    k = _rand_k(7)
    assert np.abs(K.spin(k, "z") - K.H(k)).max() < 1e-12
    assert np.abs(K.spin(k, [0, 1, 0]) - K.H(k)).max() < 1e-12


def test_onsite_pauli_matrices_give_the_ideal_shc():
    km = _km(lam_so=0.1)
    spin = {(i, i, (0, 0, 0)): np.stack(PAULI) for i in range(km.n_sites)}
    m = _copy(km, spin=spin)
    from prayoga_properties.services.bloch import Kernel
    assert Kernel(km).spin_source == "basis" and Kernel(m).spin_source == "wannier"
    a, b = _shc(km, "z"), _shc(m, "z")
    assert np.abs(a - b).max() < 1e-10 * max(1.0, np.abs(a).max())
    assert np.abs(a).max() > 1e-3


def test_random_unitary_of_the_spinor_basis_keeps_the_shc():
    """H -> V^dagger H V, sigma -> V^dagger sigma V per site: the SHC with sigma(R) is unchanged; the ideal sigma in the rotated basis
    is not (it is right only in the up / down basis)."""
    km = _km(lam_so=0.1, lam_v=0.05)
    rng = np.random.RandomState(3)
    V = []
    for _ in range(km.n_sites):
        q, r = np.linalg.qr(rng.normal(size=(2, 2)) + 1j * rng.normal(size=(2, 2)))
        V.append(q * (np.diag(r) / np.abs(np.diag(r))))
    hops = {(i, j, R): V[i].conj().T @ b @ V[j] for (i, j, R), b in km._hop.items()}
    onsite = [V[i].conj().T @ km.onsite(i) @ V[i] for i in range(km.n_sites)]
    spin = {(i, i, (0, 0, 0)): np.stack([V[i].conj().T @ s @ V[i] for s in PAULI]) for i in range(km.n_sites)}
    rotated = _copy(km, onsite=onsite, hops=hops, spin=spin)
    E = (-0.3, 0.0, 0.3)
    for axis in ("z", "x", [1, 1, 1]):
        ref = _shc(_copy(km, spin={(i, i, (0, 0, 0)): np.stack(PAULI) for i in range(km.n_sites)}), axis, E=E)
        got = _shc(rotated, axis, E=E)
        assert np.abs(got - ref).max() < 1e-9 * max(1.0, np.abs(ref).max()), axis
    ideal_rotated = _shc(_copy(km, onsite=onsite, hops=hops), "z", E=E)
    assert np.abs(ideal_rotated - _shc(km, "z", E=E)).max() > 1e-3 * np.abs(_shc(km, "z", E=E)).max()


def test_any_spin_axis():
    from prayoga_properties.services.bloch import Kernel, spin_vector
    km = _km(lam_so=0.1)
    K = Kernel(km)
    k = _rand_k(3)
    n = np.array([1.0, 1.0, 1.0]) / np.sqrt(3)
    assert np.allclose(K.spin(k, [1, 1, 1]), sum(n[a] * K.spin(k, "xyz"[a]) for a in range(3)))
    assert np.allclose(K.spin(k, [0, 0, 2]), K.spin(k, "z"))
    with pytest.raises(ValueError, match="non-zero"):
        spin_vector([0, 0, 0])
    # the SHC is linear in the axis (with sigma(R) too)
    m = _copy(km, spin={(i, i, (0, 0, 0)): np.stack(PAULI) for i in range(km.n_sites)})
    parts = [_shc(m, a, nk=12) for a in "xyz"]
    v = np.array([1.0, -2.0, 0.5])
    assert np.allclose(_shc(m, list(v), nk=12), sum(v[a] * parts[a] for a in range(3)) / np.linalg.norm(v), atol=1e-12)


def test_shc_and_spin_berry_inputs_take_an_axis():
    import prayoga_properties as P
    km = _km(lam_so=0.1)
    base = {"mesh": [20, 20, 1], "energies": {"min": 0, "max": 0, "n": 1}, "smearing": 0.0}
    z = P.run(km, "geometric.shc", base)
    nz = P.run(km, "geometric.shc", {**base, "spin": "n", "spin_n": [0, 0, 3]})
    assert abs(z["data"]["sigma"][0] - nz["data"]["sigma"][0]) < 1e-10
    assert any("basis orbitals" in n for n in z["notes"])
    with pytest.raises(ValueError, match="non-zero"):
        P.run(km, "geometric.shc", {**base, "spin": "n", "spin_n": [0, 0, 0]})
    sb = P.run(km, "geometric.spin_berry", {"spin": "n", "spin_n": [1, 1, 1], "dk": 0.1})
    assert "[1 1 1]" in str(sb)


def test_band_colouring_shows_the_mean_spin_of_degenerate_states():
    import prayoga_properties as P
    km = _km(lam_so=0.1)                               # inversion and time reversal: every band is a Kramers pair
    r = P.run(km, "electronic.bands", {"dk": 0.1})
    sz = np.asarray(_find(r, "spin_z"))
    assert np.abs(sz).max() < 1e-8                     # each pair (+1, -1) shows its mean
    split = P.run(_km(lam_so=0.1, lam_v=0.2), "electronic.bands", {"dk": 0.1})   # no inversion: split, spin +-1
    assert np.abs(np.asarray(_find(split, "spin_z"))).max() > 0.99


def _find(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            got = _find(v, key)
            if got is not None:
                return got
    elif isinstance(obj, list):
        for v in obj:
            got = _find(v, key)
            if got is not None:
                return got
    return None


@pytest.fixture(scope="module")
def fe_soc(tmp_path_factory):
    if not os.path.exists(FE_SOC):
        pytest.skip("the iron spin-orbit illustrative example is not in this checkout")
    from prayoga_tb.io import load_model
    path = tmp_path_factory.mktemp("fe") / "fe_soc_model.json"
    with gzip.open(FE_SOC, "rb") as f:
        path.write_bytes(f.read())
    return load_model(str(path))


def test_iron_spin_orbit_wannier_spin(fe_soc):
    from prayoga_properties.services.bloch import Kernel
    K = Kernel(fe_soc)
    assert K.spin_source == "wannier"
    k0 = np.zeros((1, 3))
    _, U = K.eig(k0)
    full = np.real(np.einsum("ai,ab,bi->i", U[0].conj(), K.spin(k0, "z")[0], U[0]))
    ideal = np.real(np.einsum("ai,ab,bi->i", U[0].conj(), K.spin_operators()[2], U[0]))
    # the lowest band at Gamma (majority 4s): spin-orbit coupling leaves |<sigma_z>| a little below 1
    assert abs(abs(full[0]) - 0.99) < 0.02, full[0]
    # the ideal operator (functions 1-9 up, 10-18 down) gets the spin of some states at Gamma wrong: the Wannier
    # spinors are not spin-pure in that order (the 15.67 A^2 run: |<sigma_z>| 0.56 for the lowest pair; the issue 37
    # run, shipped since 1 Dec 2026: the sign of the second band flipped)
    assert np.abs(full - ideal).max() > 0.5, (full[:6], ideal[:6])
    S = K.spin(_rand_k(5), [1, 1, 1])
    assert np.abs(S - S.conj().transpose(0, 2, 1)).max() < 1e-12
    for a in "xyz":                                      # Tr of sigma(k) over the bands = Tr sigma(k) (no lost weight)
        Sk = K.spin(k0, a)[0]
        assert abs(np.trace(U[0].conj().T @ Sk @ U[0]) - np.trace(Sk)) < 1e-10


def test_shared_bloch_sum_with_spin_and_small_chunks(fe_soc, monkeypatch):
    """H_dH: σ(k) through the same phase matrix as H equals Kernel.spin; tiny chunks (sized by the number of sums)
    give the same numbers; two equal current directions (vectors) are computed once."""
    from prayoga_properties.geometric import kubo
    from prayoga_properties.services import bloch
    K = bloch.Kernel(fe_soc)
    k = _rand_k(41, seed=4)
    H, (dx, dv), S = K.H_dH(k, [0, [0.2, -0.5, 1.0]], spin=[1, 1, 1])
    assert np.abs(S - K.spin(k, [1, 1, 1])).max() < 1e-12
    monkeypatch.setattr(bloch, "CHUNK_BYTES", 1)          # one k per chunk
    H1, (dx1, dv1), S1 = bloch.Kernel(fe_soc).H_dH(k, [0, [0.2, -0.5, 1.0]], spin=[1, 1, 1])
    assert max(np.abs(a - b).max() for a, b in ((H, H1), (dx, dx1), (dv, dv1), (S, S1))) < 1e-12
    calls = []
    real = K.H_dH
    monkeypatch.setattr(K, "H_dH", lambda kk, dirs, spin=None: calls.append(len(dirs)) or real(kk, dirs, spin))
    Hs, As, Bs = kubo.operators(K, k[:5], "x", "x", "z")
    Hv, Av, Bv = kubo.operators(K, k[:5], [1, 0, 0], [1.0, 0.0, 0.0], "z")
    assert calls == [1, 1] and np.abs(Av - As).max() < 1e-12 and np.abs(Bv - Bs).max() < 1e-12
