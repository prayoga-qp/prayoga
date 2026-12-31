# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The common model type (prayoga_tb, phase M1): one interface for SKFitter fits and Wannier90 models.

* prayoga_tb imports with numpy only (no Kwant, Qt, pymatgen or SKFitter until an SK model needs its blocks).
* On every SKFitter illustrative project (random parameters, every key of the model): the SK model passes the
  interface check, and written out as numbers (TBModel of kind "sk") it has the same H(k) and S(k) to 1e-10 eV,
  also after a file round trip (1e-8) and on a supercell.
* Every NEGF illustrative project's model file (SK and Wannier, version 1 files, gzipped) loads with
  prayoga_tb.load_model and passes the check.
* Wannier safeguard: real Wannier90 output (silicon, bismuth with SOC) keeps each function's own centre - away
  from the atoms for silicon's bond-centred sp3 functions - through the model, its file and supercells.
* NEGF Transport gives the same transmission on an SK model and on its written-out copy (orthogonal and
  non-orthogonal), and its jobs read any model file.
"""
import gzip
import json
import os
import subprocess
import sys

import numpy as np
import pytest

import _paths

TOL = 1e-10
DATA = os.path.join(_paths.ROOT, "tests", "data", "wannier90")
NEGF_EXAMPLES = os.path.join(_paths.ROOT, "examples", "negf")
science = pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")


def read(name):
    p = os.path.join(DATA, name)
    if os.path.exists(p + ".gz"):
        with gzip.open(p + ".gz", "rt") as f:
            return f.read()
    with open(p) as f:
        return f.read()


def kpoints(model, n=5, seed=3):
    B = 2 * np.pi * np.linalg.inv(np.asarray(model.lattice)).T
    return np.random.default_rng(seed).normal(size=(n, 3)) @ B


def same_hk(a, b, tol=TOL):
    for k in kpoints(a):
        assert np.abs(a.bloch(k) - b.bloch(k)).max() < tol
        if a.non_orthogonal or b.non_orthogonal:
            assert np.abs(a.bloch(k, overlap=True) - b.bloch(k, overlap=True)).max() < tol


# == the package on its own ======================================================================================
def test_imports_with_numpy_only():
    code = ("import sys, prayoga_tb, prayoga_tb.model, prayoga_tb.io, prayoga_tb.protocol, prayoga_tb.sk\n"
            "m = prayoga_tb.load_model(%r)\n"
            "m.bloch([0.1, 0.2, 0.3]); assert prayoga_tb.check_model(m) == []\n"
            "heavy = sorted(x for x in ('kwant', 'skfitter', 'pymatgen', 'scipy', 'PySide6', 'PyQt6') "
            "if x in sys.modules)\n"
            "print('HEAVY', heavy)\n") % os.path.join(NEGF_EXAMPLES, "negf-silicon-wannier",
                                                       "silicon_w90_model.json.gz")
    env = dict(os.environ, PYTHONPATH=os.path.join(_paths.ROOT, "tb"))
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=120)
    assert r.returncode == 0, r.stderr
    assert "HEAVY []" in r.stdout


def test_files_are_checked():
    from prayoga_tb import TBModel, load_model, model_from_dict
    with pytest.raises(ValueError, match="Not a PRAYOGA model file"):
        model_from_dict({"format": "something-else"})
    m = load_model(os.path.join(NEGF_EXAMPLES, "negf-silicon-wannier", "silicon_w90_model.json.gz"))
    d = m.to_dict()
    for change, msg in (({"version": 3}, "newer than this program"),
                        ({"matrices": {"spin": [1]}}, "spin matrices are malformed"),
                        ({"matrices": {"berry": [1]}}, "berry matrices need a newer"),
                        ({"matrices": {"position": [1]}}, "position matrices are malformed"),
                        ({"modifiers": [{"kind": "zeeman"}]}, "modifiers")):
        with pytest.raises(ValueError, match=msg):
            TBModel.from_dict({**d, **change})
    bad = json.loads(json.dumps(d))
    bad["settings"]["non_orthogonal"] = True
    with pytest.raises(ValueError, match="no overlap blocks"):
        TBModel.from_dict(bad)


def test_check_model_finds_problems():
    from prayoga_tb import TBModel, check_model, load_model
    good = load_model(os.path.join(NEGF_EXAMPLES, "negf-silicon-wannier", "silicon_w90_model.json.gz"))
    assert check_model(good) == []
    key = next(iter(good._hop))
    good._hop[key] = good._hop[key] + 0.5                       # break H(R) = H(-R)^dagger for one pair
    assert any("not Hermitian in real space" in p for p in check_model(good))
    assert check_model(object())[0].startswith("missing from the interface")
    with pytest.raises(ValueError, match="centre offsets"):
        TBModel(lattice=np.eye(3), species=["C"], frac_coords=[[0, 0, 0]], site_orbitals=[["pz"]],
                onsite=[[[0.0]]], hoppings={}, orbital_offsets=[[[0, 0, 0], [0, 0, 1]]])
    with pytest.raises(ValueError, match="even number of orbitals"):
        TBModel(lattice=np.eye(3), species=["C"], frac_coords=[[0, 0, 0]], site_orbitals=[["a", "b", "c"]],
                onsite=[np.zeros((3, 3))], hoppings={}, spinful=True)


def test_reexports_are_the_same_classes():
    import prayoga_negf
    import prayoga_negf.model as NM
    import prayoga_negf.wannier as NW
    import prayoga_tb
    assert prayoga_negf.SKModel is NM.SKModel is prayoga_tb.SKModel
    assert prayoga_negf.TBModel is NW.TBModel is prayoga_tb.TBModel
    assert NW.TB_FORMAT == prayoga_tb.TB_FORMAT and NW.TB_VERSION == 2


# == SK models: the interface, and written out as numbers ========================================================
def _sk_examples():
    import _examples_structure as X
    return X.example_ids()


def _sk_model(example_id):
    import _examples_structure as X
    from test_negf_core import random_params
    from prayoga_tb import SKModel
    f = X.fitter(example_id)
    return SKModel.from_fitter(f, params=random_params(f), source={"example": example_id})


@science
@pytest.mark.parametrize("example_id", _sk_examples())
def test_sk_model_and_its_numbers(example_id):
    from prayoga_tb import TightBindingModel, check_model, model_from_dict
    sk = _sk_model(example_id)
    assert isinstance(sk, TightBindingModel) and check_model(sk) == []
    tb = sk.to_tb_model()
    assert isinstance(tb, TightBindingModel) and check_model(tb) == []
    assert tb.kind == "sk" and tb.non_orthogonal == sk.non_orthogonal and tb.spinful == sk.spinful
    assert [tb.norbs(i) for i in range(tb.n_sites)] == [sk.norbs(i) for i in range(sk.n_sites)]
    assert [tb.orbital_info(i) for i in range(tb.n_sites)] == [sk.orbital_info(i) for i in range(sk.n_sites)]
    for i in range(sk.n_sites):
        assert np.allclose(tb.orbital_centres(i), sk.orbital_centres(i))
        assert all(x["l"] in (0, 1, 2, 3) for x in sk.orbital_info(i))
    assert tb.provenance[0]["step"] == "skfitter fit" and tb.provenance[-1]["step"] == "written out as numbers"
    same_hk(sk, tb)
    same_hk(sk, model_from_dict(json.loads(json.dumps(tb.to_dict()))), tol=1e-8)


@science
@pytest.mark.parametrize("example_id", ["graphene-basic", "iron-magnetic", "platinum-soc"])
def test_supercells_agree(example_id):
    sk = _sk_model(example_id)
    M = [[1, 1, 0], [0, 1, 0], [0, 0, 1]] if example_id == "graphene-basic" else [2, 1, 1]
    a, b = sk.supercell(M), sk.to_tb_model().supercell(M)
    assert a.n_sites == b.n_sites and a.species == b.species and np.allclose(a.frac_coords, b.frac_coords)
    same_hk(a, b)
    assert b.provenance[-1] == {"step": "supercell", "matrix": np.diag(M).tolist() if np.ndim(M) == 1 else M}


# == every model file of the NEGF illustrative projects ==========================================================
def _negf_model_files():
    out = []
    for ex in sorted(os.listdir(NEGF_EXAMPLES)):
        for f in sorted(os.listdir(os.path.join(NEGF_EXAMPLES, ex))):
            if f.endswith(("_model.json", "_model.json.gz")):
                out.append(os.path.join(ex, f))
    return out


@science
@pytest.mark.parametrize("rel", _negf_model_files())
def test_negf_example_models_load_and_check(rel):
    from prayoga_branding.formats import same_format
    from prayoga_tb import check_model, load_model, read_json
    path = os.path.join(NEGF_EXAMPLES, rel)
    raw = read_json(path)
    m = load_model(path)
    assert check_model(m) == []
    # Wannier90 models, the written-out tight-binding chains of the superconducting projects, and SK fits
    assert m.kind == ("wannier" if "w90" in rel else "continuum" if same_format(raw["format"], "prayoga-continuum-model")
                      else "tb" if rel.startswith("negf-sc-") else "sk")
    same_hk(m, m.to_tb_model())
    if same_format(raw["format"], "prayoga-tb-model"):             # either spelling (issue 38)
        assert raw["version"] in (1, 2)                          # version 1 (written before version 2) is still read
        assert m.to_dict()["version"] == 2


# == Wannier safeguard: each function keeps its own centre =======================================================
def _wrapped_equal(a, b, lattice, tol=1e-6):
    """Do two lists of points agree modulo lattice translations (as sets)?"""
    inv = np.linalg.inv(lattice)
    left = [tuple(np.round(((p @ inv) % 1.0) % 1.0, 5)) for p in a]
    right = [tuple(np.round(((p @ inv) % 1.0) % 1.0, 5)) for p in b]
    return sorted(left) == sorted(right)


@science
def test_silicon_wannier_centres_are_kept():
    from prayoga_negf.wannier import from_wannier, parse_centres_xyz
    from prayoga_tb import check_model, model_from_dict
    m = from_wannier(read("silicon_hr.dat"), win=read("silicon.win"), centres=read("silicon_centres.xyz"),
                     hop_cutoff=0.0)
    assert check_model(m) == []
    C = parse_centres_xyz(read("silicon_centres.xyz"))
    ours = np.vstack([m.orbital_centres(i) for i in range(m.n_sites)])
    assert _wrapped_equal(ours, C, m.lattice)
    dist = np.linalg.norm(np.vstack(m.orbital_offsets), axis=1)
    assert dist.min() > 0.5 and np.allclose(dist, dist[0], atol=1e-3)     # bond-centred, not on the atoms
    assert [x["spin"] for x in m.orbital_info(0)] == [None] * 4 and m.provenance[0]["step"] == "wannier90"
    copy = model_from_dict(json.loads(json.dumps(m.to_dict())))
    assert np.allclose(np.vstack([copy.orbital_centres(i) for i in range(copy.n_sites)]), ours, atol=1e-7)
    sc = m.supercell([2, 1, 1])
    big = np.vstack([sc.orbital_centres(i) for i in range(sc.n_sites)])
    assert _wrapped_equal(big, np.vstack([C, C + m.lattice[0]]), sc.lattice)


@science
def test_bismuth_spinor_centres_and_spins():
    from prayoga_negf.wannier import from_wannier, parse_centres_xyz
    from prayoga_tb import check_model
    m = from_wannier(read("bi_hr.dat"), win=read("bi.win"), centres=read("bi_centres.xyz"), wsvec=read("bi_wsvec.dat"),
                     spin="spinor", hop_cutoff=0.0)
    assert check_model(m) == []
    C = parse_centres_xyz(read("bi_centres.xyz"))
    ours = np.vstack([m.orbital_centres(i) for i in range(m.n_sites)])
    assert _wrapped_equal(ours, C, m.lattice)                     # random projections: far from the atoms, kept
    for i in range(m.n_sites):
        n = m.norbs(i)
        assert [x["spin"] for x in m.orbital_info(i)] == ["up"] * (n // 2) + ["down"] * (n // 2)


# == NEGF Transport on the written-out copy ======================================================================
@science
@pytest.mark.parametrize("non_orthogonal", [False, True])
def test_negf_transmission_is_the_same(non_orthogonal):
    pytest.importorskip("kwant")
    from test_negf_core import _graphene_model
    from prayoga_negf.observables import transmission
    from prayoga_negf.system import device
    sk = _graphene_model(non_orthogonal)
    tb = sk.to_tb_model()
    E = [-2.2, -0.9, 0.3, 1.7]
    T = []
    for m in (sk, tb):
        fs = device(m, 0, 4, {1: 3, 2: 1})[0].finalized()
        T.append(np.asarray(transmission(fs, m, E)[0]))
    assert np.abs(T[0] - T[1]).max() < 1e-9 and T[0].max() > 0


@science
def test_negf_jobs_read_any_model_file(tmp_path):
    pytest.importorskip("kwant")
    from test_negf_core import _graphene_model
    from prayoga_negf.jobs import load_model, model_summary
    sk = _graphene_model(True)
    p_sk = sk.save(str(tmp_path / "g_model.json"))
    p_tb = sk.to_tb_model().save(str(tmp_path / "g_tb_model.json"))
    a, b = load_model({"model": {"file": p_sk}}), load_model({"model": {"file": p_tb}})
    assert a.kind == "sk" and type(a).__name__ == "SKModel" and type(b).__name__ == "TBModel"
    sa, sb = model_summary(a), model_summary(b)
    for key in ("n_sites", "species", "orbitals", "spinful", "soc", "non_orthogonal", "reach"):
        assert sa[key] == sb[key], key
