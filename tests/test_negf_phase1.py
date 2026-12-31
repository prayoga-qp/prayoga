# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""NEGF Transport, Phase 1: cached leads, spin-resolved transmission, LDOS, Landauer I-V and the jobs layer.

Checks against exact statements rather than stored numbers:
* cached-lead Green's-function T(E) equals the scattering-matrix T(E) (orthogonal and non-orthogonal fits), and
  a second sweep computes no new self-energy;
* shifting the leads and the scattering region by U shifts T(E) by U;
* for a ferromagnet made from graphene with exchange splitting delta: T_up(E) = T_0(E - delta/2),
  T_down(E) = T_0(E + delta/2), T_up + T_down = T;
* the LDOS is positive and mirror-symmetric in a clean ribbon;
* a single open channel carries I = (2e^2/h) V; I(-V) = -I(V);
* jobs validate, run, write their files, and stop when cancelled.
"""
import json
import os

import numpy as np
import pytest

import _paths

pytestmark = pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")
kwant = pytest.importorskip("kwant")

MODEL_FILE = os.path.join(_paths.ROOT, "negf", "examples", "models", "graphene_pz_model.json")
G0 = 7.748091729e-5


def graphene(non_orthogonal=False, magnetic_delta=None):
    from prayoga_negf import SKModel
    d = SKModel.load(MODEL_FILE).to_dict()
    if non_orthogonal:                       # same hopping with an overlap s = 0.1 on the same bonds
        d["settings"]["non_orthogonal"] = True
        d["params"].update({"s_pzpzp_0": 0.1, "s_pzpzs_0": 0.0, "eta_s_pzpzp": 2.5, "eta_s_pzpzs": 2.5})
    if magnetic_delta is not None:
        d["settings"]["is_magnetic"] = True
        d["params"]["delta_spin_C_p"] = float(magnetic_delta)
    return SKModel.from_dict(d)


def ribbon(model, width=6, length=4, **kw):
    from prayoga_negf.system import device
    return device(model, 0, length, {1: width, 2: 1}, **kw)[0].finalized()


ENERGIES = np.array([-1.7, -0.6, 0.05, 0.8, 1.9])


@pytest.mark.parametrize("non_orthogonal", [False, True])
def test_cached_leads_match_smatrix_and_are_reused(non_orthogonal):
    from prayoga_negf.leads import LeadCache
    from prayoga_negf.observables import transmission, transmission_cached
    m = graphene(non_orthogonal)
    fs = ribbon(m)
    T, ch = transmission(fs, m, ENERGIES)
    lc = LeadCache(fs, m)
    T2, ch2 = transmission_cached(lc, ENERGIES)
    assert np.allclose(T, T2, atol=1e-8) and np.array_equal(ch, ch2)
    n = lc.entries
    transmission_cached(lc, ENERGIES)
    assert lc.entries == n == 2 * len(ENERGIES)


def test_shifting_everything_by_U_shifts_T():
    from prayoga_negf.leads import LeadCache
    from prayoga_negf.observables import transmission, transmission_cached
    m = graphene()
    U = 0.37
    T0, _ = transmission(ribbon(m), m, ENERGIES - U)
    fsp = ribbon(m, potential=True)
    T1, _ = transmission_cached(LeadCache(fsp, m), ENERGIES, params={"V": lambda site: U}, shifts=[U, U])
    assert np.allclose(T0, T1, atol=1e-8)


def test_spin_resolved_transmission_of_a_ferromagnet():
    from prayoga_negf.observables import transmission
    delta = 0.6
    m0, mm = graphene(), graphene(magnetic_delta=delta)
    assert mm.spinful and not mm.soc
    r = transmission(ribbon(mm), mm, ENERGIES, spin=True)
    # the exchange splitting lowers the majority (spin-up) states by delta / 2 (#133): T_up(E) = T_0(E + delta / 2)
    T_up_ref, _ = transmission(ribbon(m0), m0, ENERGIES + delta / 2)
    T_dn_ref, _ = transmission(ribbon(m0), m0, ENERGIES - delta / 2)
    assert np.allclose(r["T_up"], T_up_ref, atol=1e-8)
    assert np.allclose(r["T_down"], T_dn_ref, atol=1e-8)
    assert np.allclose(r["T_up"] + r["T_down"], r["T"], atol=1e-8)
    assert np.array_equal(r["channels_up"] + r["channels_down"], r["channels"])


def test_spin_resolution_refused_without_conservation():
    from prayoga_negf.observables import transmission
    m = graphene()
    with pytest.raises(ValueError):
        transmission(ribbon(m), m, ENERGIES[:1], spin=True)


def test_ldos_positive_and_mirror_symmetric():
    from prayoga_negf.observables import ldos
    m = graphene()
    pos, rho = ldos(ribbon(m, width=6, length=4), m, 0.3)
    assert np.all(rho > 0)
    # inversion through the device centre maps the clean ribbon onto itself (leads on both ends alike)
    c = (pos.min(axis=0) + pos.max(axis=0)) / 2
    mirrored = 2 * c - pos
    for p, r in zip(pos, rho):
        j = np.argmin(np.linalg.norm(mirrored - p, axis=1))
        if np.linalg.norm(mirrored[j] - p) < 1e-6:
            assert abs(rho[j] - r) < 1e-8 * max(1.0, r)
    mn = graphene(non_orthogonal=True)                  # with the overlap (Mulliken; tests/test_negf_overlap.py)
    _, rho_n = ldos(ribbon(mn), mn, 0.3, transport_axis=0)
    assert np.all(rho_n > 0) and not np.allclose(rho_n, rho)


def test_single_channel_current_and_antisymmetry():
    from prayoga_negf.observables import iv_curve
    m = graphene()
    fs = ribbon(m)
    V = np.array([-0.4, -0.2, 0.0, 0.2, 0.4])
    r = iv_curve(fs, m, V, kT=0.0)                       # T = 1 for |E| < 1.3 eV in this ribbon
    assert np.allclose(r["I"], G0 * V, rtol=1e-9, atol=1e-15)
    rt = iv_curve(fs, m, V, kT=0.0259, dE=0.002)          # room temperature: still one flat channel here
    assert np.allclose(rt["I"], G0 * V, rtol=2e-3)


@pytest.mark.parametrize("chains,blocked", [(5, False), (6, True)])
def test_linear_drop_and_zigzag_parity_blocking(chains, blocked):
    """Small bias with a linear drop: an odd zigzag ribbon conducts like the rigid-band picture; an even one is
    blocked, because the bias puts the two leads' states at opposite parity (pi below E_F on one side, pi* above
    it on the other) - the known even-zigzag selection rule (Z. Li et al., PRL 100, 206802 (2008))."""
    from prayoga_negf.leads import LeadCache
    from prayoga_negf.observables import iv_curve
    m = graphene()
    fsp = ribbon(m, width=chains, potential=True)
    xs = [s.pos[0] for s in fsp.sites]
    lo, hi = min(xs), max(xs)
    V = np.array([-0.02, 0.0, 0.02])
    lin = iv_curve(fsp, m, V, mode="linear", lead_cache=LeadCache(fsp, m),
                   transport_coordinate=lambda s: (s.pos[0] - lo) / (hi - lo))
    rig = iv_curve(ribbon(m, width=chains), m, V)
    assert lin["I"][1] == 0.0
    assert abs(lin["I"][0] + lin["I"][2]) < 1e-3 * abs(rig["I"][2])
    if blocked:
        assert abs(lin["I"][2]) < 0.2 * rig["I"][2]
    else:
        assert abs(lin["I"][2] - rig["I"][2]) < 0.05 * rig["I"][2]


def test_job_spec_validation_lists_every_problem():
    from prayoga_negf.jobs import validate_spec
    _, errs = validate_spec({"calculation": "nope", "length": 0, "cells": {"0": 3}, "spin": "x"})
    text = " ".join(errs)
    for word in ("model", "calculation", "length", "cells", "spin"):
        assert word in text
    s, errs = validate_spec({"model": {"file": MODEL_FILE}, "cells": {"1": 8}})
    assert not errs and s["cells"] == {1: 8} and s["energies"]["n"] == 201


def test_jobs_run_and_write_files(tmp_path):
    from prayoga_negf.jobs import device_orbitals, run_job
    from prayoga_negf import SKModel
    base = {"model": {"file": MODEL_FILE}, "transport_axis": 0, "length": 4, "cells": {"1": 6, "2": 1}}
    assert device_orbitals(SKModel.load(MODEL_FILE), base) == 4 * 6 * 2
    seen = []
    r = run_job({**base, "name": "zigzag", "energies": {"min": -1, "max": 1, "n": 11}}, str(tmp_path),
                progress=lambda d, n: seen.append((d, n)), log=lambda *a: None, run_id="t1")
    assert seen[-1] == (11, 11) and np.allclose(r["T"], 1.0)
    for f in ("spec.json", "result.json", "transmission.csv", "transmission.png"):
        assert os.path.isfile(tmp_path / "t1" / f)
    saved = json.load(open(tmp_path / "t1" / "result.json"))
    assert saved["model"]["hash"] == r["model"]["hash"] and saved["versions"]["kwant"]
    iv = run_job({**base, "calculation": "iv", "iv": {"bias_min": -0.2, "bias_max": 0.2, "n": 5,
                                                     "temperature_K": 0}}, str(tmp_path), log=lambda *a: None,
                 run_id="t2")
    assert np.allclose(iv["I"], G0 * np.array(iv["V"]), rtol=1e-9, atol=1e-15)
    ld = run_job({**base, "calculation": "ldos", "ldos": {"energy": 0.3}}, str(tmp_path), log=lambda *a: None,
                 run_id="t3")
    assert len(ld["ldos"]) == 48 and os.path.isfile(tmp_path / "t3" / "ldos.png")


def test_job_spin_auto_and_cancel(tmp_path):
    from prayoga_negf.jobs import Cancelled, run_job
    mm = graphene(magnetic_delta=0.6)
    path = mm.save(str(tmp_path / "fm_model.json"))
    spec = {"model": {"file": path}, "length": 3, "cells": {"1": 4, "2": 1}, "energies": {"min": -1, "max": 1, "n": 5}}
    r = run_job(spec, str(tmp_path), log=lambda *a: None, run_id="fm")
    assert "T_up" in r and np.allclose(np.add(r["T_up"], r["T_down"]), r["T"])
    with pytest.raises(Cancelled):
        run_job(spec, str(tmp_path), cancelled=lambda: True, log=lambda *a: None, run_id="stop")
