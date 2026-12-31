# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""NEGF Transport, Phase 0 gate: the real-space model and the Kwant systems reproduce SKFitter exactly.

* SKModel blocks give SKFitter's H(k) (and S(k)) on all illustrative projects, with random parameters
  (every on-site, hopping, overlap, eta, lambda and delta_spin key the model has), to 1e-8 eV.
* The periodic Kwant system (kwant.wraparound) gives the same bands.
* The model file round-trips; a supercell folds the bands.
* A pristine ribbon transmits exactly its number of lead channels, also for non-orthogonal fits, and the
  channel count agrees with the ribbon's own band structure computed without Kwant.
"""
import json
import os
import tempfile

import numpy as np
import pytest

import _paths

pytestmark = pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")

TOL = 1e-8


def _examples():
    import _examples_structure as X
    return X.example_ids()


def _fitter(example_id, cfg=None):
    import _examples_structure as X
    return X.fitter(example_id, cfg)


def random_params(fitter, seed=0):
    """Every free parameter of the model at a random value (small overlaps so S stays positive definite)."""
    rng = np.random.default_rng(seed)
    vec = []
    for k in fitter._get_param_keys():
        if k.startswith("s_"):
            vec.append(rng.uniform(-0.03, 0.03))
        elif k.startswith("eta"):
            vec.append(rng.uniform(1.5, 3.5))
        else:
            vec.append(rng.uniform(-1.0, 1.0))
    return fitter._param_vec_to_dict(np.array(vec))


def fitter_bands(fitter, params, k):
    import scipy.linalg as sla
    H = fitter.build_hamiltonian(k, params)
    if fitter.non_orthogonal:
        return sla.eigh(H, fitter.build_overlap_matrix(k, params), eigvals_only=True)
    return np.linalg.eigvalsh(H)


def model_bands(model, k):
    import scipy.linalg as sla
    if model.non_orthogonal:
        return sla.eigh(model.bloch(k), model.bloch(k, overlap=True), eigvals_only=True)
    return np.linalg.eigvalsh(model.bloch(k))


K_POINTS = np.random.default_rng(1).normal(size=(4, 3))


@pytest.mark.parametrize("example_id", _examples())
def test_model_blocks_match_skfitter(example_id):
    from prayoga_negf import SKModel
    f = _fitter(example_id)
    p = random_params(f)
    m = SKModel.from_fitter(f, params=p)
    for k in K_POINTS:
        assert np.abs(fitter_bands(f, p, k) - model_bands(m, k)).max() < TOL


@pytest.mark.parametrize("example_id", _examples())
def test_kwant_bulk_matches_skfitter(example_id):
    pytest.importorskip("kwant")
    from prayoga_negf import SKModel
    from prayoga_negf.system import bulk_bands
    f = _fitter(example_id)
    p = random_params(f, seed=2)
    m = SKModel.from_fitter(f, params=p)
    ek = bulk_bands(m, K_POINTS)
    for k, e in zip(K_POINTS, ek):
        assert np.abs(fitter_bands(f, p, k) - e).max() < TOL


def test_model_file_round_trip():
    from prayoga_negf import SKModel
    f = _fitter("MnTe-altermagnet")
    m = SKModel.from_fitter(f, params=random_params(f))
    with tempfile.TemporaryDirectory() as d:
        path = m.save(os.path.join(d, "mnte_model.json"))
        m2 = SKModel.load(path)
    for k in K_POINTS:
        assert np.abs(m.bloch(k) - m2.bloch(k)).max() < 1e-12
    assert m2.moment_signs == m.moment_signs and m2.spinful


def test_supercell_folds_bands():
    from prayoga_negf import SKModel
    f = _fitter("graphene-basic")
    m = SKModel.from_fitter(f, params=random_params(f))
    sc = m.supercell([1, 2, 1])
    assert sc.n_sites == 2 * m.n_sites
    b = 2 * np.pi * np.linalg.inv(m.lattice).T
    for k in K_POINTS[:2]:
        folded = np.sort(np.concatenate([model_bands(m, k), model_bands(m, k + b[1] / 2)]))
        assert np.abs(model_bands(sc, k) - folded).max() < TOL


def test_from_fitter_converts_legacy_names():
    """A fit saved before SKFitter 1.1 (the graphene baseline: v_pz.pz.p_0) gives the model of the converted names,
    with the same bands as SKFitter's own conversion (no Kwant needed)."""
    import _examples_structure as X
    from prayoga_negf import SKModel
    from skfitter import core as sk
    with open(os.path.join(_paths.BASELINES, "skfitter", "graphene_pz.json"), encoding="utf-8") as fh:
        base = json.load(fh)
    assert sk.has_legacy_hoppings(base["params"])                  # the baseline keeps the old names on purpose
    cfg = dict(X.cfg("graphene-basic"))
    cfg.update(base["cfg"])
    f = _fitter("graphene-basic", cfg)
    m = SKModel.from_fitter(f, params=base["params"])
    assert not sk.has_legacy_hoppings(m.params)
    assert m.params["v_C_pz-C_pz_ppp_0"] == pytest.approx(base["params"]["v_pz.pz.p_0"])
    new = f._param_vec_to_dict(np.array([m.params.get(k, 2.5) for k in f._get_param_keys()]))
    for k in K_POINTS:
        assert np.abs(fitter_bands(f, new, k) - model_bands(m, k)).max() < TOL
        assert np.ptp(model_bands(m, k)) > 0.1                        # the hopping is there (old bug: zero)


def _graphene_model(non_orthogonal):
    """Graphene p_z with physical values: the SKFitter baseline fit (orthogonal), or t = -2.7 eV, s = 0.1."""
    from prayoga_negf import SKModel
    if not non_orthogonal:
        import _examples_structure as X
        with open(os.path.join(_paths.BASELINES, "skfitter", "graphene_pz.json"), encoding="utf-8") as fh:
            base = json.load(fh)
        cfg = dict(X.cfg("graphene-basic"))
        cfg.update(base["cfg"])
        return SKModel.from_fitter(_fitter("graphene-basic", cfg), params=base["params"])
    f = _fitter("graphene-basic")
    values = {"e_orbit0_C_pz": 0.0, "v_C_pz-C_pz_ppp_0": -2.7, "s_C_pz-C_pz_ppp_0": 0.1}   # SKFitter 1.1's names
    keys = f._get_param_keys()
    assert set(values) <= set(keys), f"SKFitter parameter names changed: {keys}"   # a rename must fail here, loudly
    assert all(k.startswith("eta") for k in set(keys) - set(values)), keys        # only the decay exponents default
    return SKModel.from_fitter(f, params=f._param_vec_to_dict(np.array(
        [values.get(k, 2.5) for k in keys])))


def ribbon_channels(model, axis, cells, energy, nk=4001):
    """Open channels of a ribbon at ``energy`` from its own band structure (no Kwant): half the number of
    crossings of E by the bands of H(k) = sum_R H_R exp(i k R) over the cross-section's sites."""
    import scipy.linalg as sla
    ranges = {a: range(int(cells.get(a, 1))) for a in range(3) if a != axis}
    ranges[axis] = range(1)
    cell = [(s, (n0, n1, n2)) for n0 in ranges[0] for n1 in ranges[1] for n2 in ranges[2]
            for s in range(model.n_sites)]
    index = {c: n for n, c in enumerate(cell)}
    dims = [model.norbs(s) for s, _ in cell]
    offs = np.concatenate([[0], np.cumsum(dims)]).astype(int)
    blocks = {}                                  # R along the axis -> (H_R, S_R)
    for (s, tag), a in index.items():
        for b in model.bonds:
            if b["i"] != s:
                continue
            t = np.array(tag) + np.array(b["R"])
            shift = int(t[axis])
            t[axis] = 0
            key = (b["j"], tuple(int(x) for x in t))
            if key not in index:
                continue
            c = index[key]
            H, S = blocks.setdefault(shift, (np.zeros((offs[-1],) * 2, complex), np.zeros((offs[-1],) * 2, complex)))
            H[offs[a]:offs[a + 1], offs[c]:offs[c + 1]] += model.hopping(s, b["j"], b["d_vec"])
            if model.non_orthogonal:
                S[offs[a]:offs[a + 1], offs[c]:offs[c + 1]] += model.hopping(s, b["j"], b["d_vec"], overlap=True)
    onsite = np.zeros((offs[-1],) * 2, complex)
    for n, (s, _) in enumerate(cell):
        onsite[offs[n]:offs[n + 1], offs[n]:offs[n + 1]] = model.onsite(s)
    ks = np.linspace(-np.pi, np.pi, nk)
    E = []
    for k in ks:
        H = onsite + sum(Hr * np.exp(1j * k * r) for r, (Hr, _) in blocks.items())
        S = np.eye(offs[-1]) + sum(Sr * np.exp(1j * k * r) for r, (_, Sr) in blocks.items())
        H = 0.5 * (H + H.conj().T)
        S = 0.5 * (S + S.conj().T)
        E.append(sla.eigh(H, S, eigvals_only=True))
    E = np.array(E) - energy
    crossings = np.sum(np.sign(E[1:]) != np.sign(E[:-1]))
    return crossings // 2


@pytest.mark.parametrize("non_orthogonal", [False, True])
def test_pristine_ribbon_transmits_its_channels(non_orthogonal):
    pytest.importorskip("kwant")
    from prayoga_negf.observables import transmission
    from prayoga_negf.system import device
    m = _graphene_model(non_orthogonal)
    assert m.non_orthogonal == non_orthogonal
    cells = {1: 6, 2: 1}
    fsyst = device(m, 0, 5, cells)[0].finalized()
    energies = np.array([-2.1, -0.9, -0.35, 0.37, 1.1, 2.3])
    T, modes = transmission(fsyst, m, energies)
    assert np.all(modes > 0)
    assert np.abs(T - modes).max() < 1e-6                      # a clean ribbon: every channel transmits
    for E, n in zip(energies, modes):
        assert ribbon_channels(m, 0, cells, E) == n            # Kwant's leads agree with the bands


def test_model_from_saved_skfitter_project():
    """NEGF Transport starts from SKFitter's saved fit: the model file is written once and read back."""
    import skfitter_case as C
    from prayoga_negf.model import model_path
    from prayoga_negf.sources import model_from_project
    if not C.HAS_DATA:
        pytest.skip("graphene example data missing")
    project_dir, dft = C.new_project()
    try:
        res = C.run_fit(project_dir, dft)
        m = model_from_project(project_dir, C.SEED, log=C.quiet)
        assert os.path.isfile(model_path(project_dir, C.SEED))
        f, p = res["fitter"], res["fitter"].opt_params
        for k in K_POINTS[:2]:
            assert np.abs(fitter_bands(f, p, k) - model_bands(m, k)).max() < TOL
        m2 = model_from_project(project_dir, C.SEED, log=C.quiet)      # second time: from the model file
        assert m2.params == m.params
    finally:
        C.remove_project(project_dir)


def test_zigzag_ribbon_textbook_plateaus():
    """Nearest-neighbour graphene (t = -2.7 eV, the bundled example model): a zigzag ribbon has one channel
    around E_F (the edge state), odd plateaus, and T(E) = T(-E)."""
    pytest.importorskip("kwant")
    from prayoga_negf import SKModel
    from prayoga_negf.observables import transmission
    from prayoga_negf.system import device
    m = SKModel.load(os.path.join(_paths.ROOT, "negf", "examples", "models", "graphene_pz_model.json"))
    fsyst = device(m, 0, 4, {1: 8, 2: 1})[0].finalized()
    E = np.array([0.05, 0.6, 1.2, 1.7, 2.3])
    T_plus, _ = transmission(fsyst, m, E)
    T_minus, _ = transmission(fsyst, m, -E)
    assert np.allclose(T_plus[:3], 1.0, atol=1e-6)
    assert np.allclose(T_plus, T_minus, atol=1e-6)
    assert all(int(round(t)) % 2 == 1 for t in T_plus)


@pytest.mark.parametrize("dimer_lines,metallic", [(6, False), (8, True), (10, False)])
def test_armchair_ribbon_metallic_every_third_width(dimer_lines, metallic):
    """Nearest-neighbour armchair ribbons are metallic only when the number of dimer lines is 3p + 2."""
    pytest.importorskip("kwant")
    from prayoga_negf import SKModel
    from prayoga_negf.observables import transmission
    from prayoga_negf.system import device
    m = SKModel.load(os.path.join(_paths.ROOT, "negf", "examples", "models", "graphene_pz_model.json"))
    armchair = m.supercell([[1, 2, 0], [1, 0, 0], [0, 0, 1]])   # transport along a1 + 2 a2, 2 dimer lines a cell
    fsyst = device(armchair, 0, 3, {1: dimer_lines // 2, 2: 1})[0].finalized()
    T, _ = transmission(fsyst, armchair, [0.01])
    assert abs(T[0] - (1.0 if metallic else 0.0)) < 1e-6
