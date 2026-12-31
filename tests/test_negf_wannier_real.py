# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The Wannier90 reader on real Wannier90 output (tests/data/wannier90, from the TBmodels test samples):
bulk silicon (no spin, bond-centred sp3 functions) and bismuth with spin-orbit coupling (spinor, random
projections). The model's bands must equal the bands of the _hr.dat itself, and a perfect wire must transmit
exactly as many channels as its lead has modes."""
import gzip
import os

import numpy as np
import pytest

import _paths

pytestmark = pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")
kwant = pytest.importorskip("kwant")

DATA = os.path.join(_paths.ROOT, "tests", "data", "wannier90")


def read(name):
    p = os.path.join(DATA, name)
    if os.path.exists(p + ".gz"):
        with gzip.open(p + ".gz", "rt") as f:
            return f.read()
    with open(p) as f:
        return f.read()


KF = np.random.default_rng(0).random((8, 3))


def bands(model, kf=KF):
    B = 2 * np.pi * np.linalg.inv(np.asarray(model.lattice)).T
    return np.array([np.linalg.eigvalsh(model.bloch(k @ B)) for k in kf])


@pytest.mark.parametrize("wsvec", [False, True])
def test_silicon_bands_are_exact(wsvec):
    from prayoga_negf.wannier import from_wannier, hr_bands
    hr, ws = read("silicon_hr.dat"), read("silicon_wsvec.dat") if wsvec else None
    m = from_wannier(hr, win=read("silicon.win"), centres=read("silicon_centres.xyz"), wsvec=ws, hop_cutoff=0.0)
    assert m.n_sites == 2 and m.species == ["Si", "Si"] and [m.norbs(i) for i in range(2)] == [4, 4]
    assert np.allclose(bands(m), hr_bands(hr, KF, wsvec=ws), atol=1e-9)
    assert not m.source["wannier90"].get("warnings")          # 0.80 A from the atom is a normal sp3 hybrid


def test_bismuth_spinor_is_paired_and_exact():
    from prayoga_negf.wannier import from_wannier, hr_bands
    hr, ws = read("bi_hr.dat"), read("bi_wsvec.dat")
    logs = []
    m = from_wannier(hr, win=read("bi.win"), centres=read("bi_centres.xyz"), wsvec=ws, spin="spinor",
                     hop_cutoff=0.0, log=logs.append)
    w = m.source["wannier90"]
    assert m.spinful and m.soc and w["spinor_order"] == "interleaved"
    ev = bands(m)
    assert np.allclose(ev, hr_bands(hr, KF, wsvec=ws), atol=1e-9)
    assert np.allclose(bands(m, [[0, 0, 0]])[0][0::2], bands(m, [[0, 0, 0]])[0][1::2], atol=1e-6)   # Kramers at Gamma
    assert w["max_centre_distance_A"] > 2 and w["warnings"] and any("warning" in l for l in logs)


def test_warning_reaches_the_summary():
    from prayoga_negf.jobs import model_summary
    from prayoga_negf.wannier import from_wannier
    m = from_wannier(read("bi_hr.dat"), win=read("bi.win"), centres=read("bi_centres.xyz"), spin="spinor")
    assert model_summary(m)["warnings"] and model_summary(m)["kind"] == "wannier"


@pytest.mark.parametrize("name, kw, E", [
    ("silicon", dict(hop_cutoff=1e-2), [-8.0, -3.0, 0.0, 5.5, 9.0]),
    ("bi", dict(spin="spinor", hop_cutoff=3e-2), [-6.0, -4.0, -3.0, 2.0, 4.0]),
])
def test_perfect_wire_transmits_its_modes(name, kw, E):
    import warnings
    from prayoga_negf.observables import transmission
    from prayoga_negf.system import device
    from prayoga_negf.wannier import from_wannier
    m = from_wannier(read(f"{name}_hr.dat"), win=read(f"{name}.win"), centres=read(f"{name}_centres.xyz"), **kw)
    L = m.reach[0]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fs = device(m, 0, L + 2, {1: 2, 2: 2}, lead_cells=L, conserve_spin=False)[0].finalized()
        T = np.asarray(transmission(fs, m, E)[0])
        modes = [fs.leads[0].modes(e)[1].nmodes for e in E]
    assert np.allclose(T, modes, atol=1e-6) and max(modes) > 0
    if m.soc:
        assert all(n % 2 == 0 for n in modes)                   # Kramers pairs
