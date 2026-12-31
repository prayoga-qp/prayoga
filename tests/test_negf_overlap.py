# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""NEGF Transport with non-orthogonal fits: the overlap S in the density, the LDOS, the self-consistent loop and
Hubbard U (patch P1 of the design, done in the wrapper - Kwant is not changed).

Checks against exact statements for graphene p_z with an overlap s = 0.1 on the nearest-neighbour bonds:
* H and S read back from Kwant's H - E_S S: the RGF T(E) equals Kwant's (E_S route); Sancho-Rubio equals Kwant's
  lead self-energy; a potential enters as (u S + S u) / 2, so a uniform shift of device and leads by U shifts
  T(E) and the density by exactly U (which a potential on the diagonal alone would not do);
* Mulliken populations: a closed flake's contour density equals its generalised eigenstates' populations and
  adds up to the electron count; the bias-window integral matches the contour; every cell of an open ribbon,
  ends included (overlap with the leads), has the populations of the periodic ribbon (k-points);
* LDOS: the RGF Mulliken LDOS equals a dense (E S - H - Sigma)^-1 calculation inside, and, next to the
  leads (overlap with the lead's own states included), the same sites of a longer ribbon;
* self-consistency and Hubbard U run for the non-orthogonal fit (Thomas-Fermi linear response within 2 %,
  antiferromagnetic edge moments with the device equal to the leads' state), and the jobs that refused
  non-orthogonal fits before (LDOS, linear drop, scf, scf_iv) now run.
"""
import os

import numpy as np
import pytest

import _paths

pytestmark = pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")
kwant = pytest.importorskip("kwant")

MODEL_FILE = os.path.join(_paths.ROOT, "negf", "examples", "models", "graphene_pz_model.json")
KT = 0.0259


def graphene_s(s=0.1):
    from prayoga_negf import SKModel
    d = SKModel.load(MODEL_FILE).to_dict()
    d["settings"]["non_orthogonal"] = True
    d["params"].update({"s_pzpzp_0": s, "s_pzpzs_0": 0.0, "eta_s_pzpzp": 2.5, "eta_s_pzpzs": 2.5})
    return SKModel.from_dict(d)


def block_device(model, length=5, width=4, lead_cells=1, leads=("left", "right")):
    from prayoga_negf.rgf import BlockDevice
    from prayoga_negf.system import device
    fs = device(model, 0, length, {1: width, 2: 1}, lead_cells=lead_cells, potential=True, leads=leads)[0].finalized()
    return fs, BlockDevice(fs, 0, non_orthogonal=True)


@pytest.mark.parametrize("lead_cells", [1, 2])
def test_transmission_and_self_energy(lead_cells):
    fs, bd = block_device(graphene_s(), lead_cells=lead_cells)
    assert abs(bd.S.diagonal() - 1).max() < 1e-12 and abs(bd.S - bd.S.T).max() < 1e-12 and bd.S.nnz > bd.n_orbs
    for E in (-1.3, 0.4, 2.1):
        Tk = kwant.smatrix(fs, E, params={"V": lambda s: 0.0, "E_S": E}).transmission(1, 0)
        assert abs(Tk - bd.transmission(E)) < 1e-9
    L = bd.leads[0]
    assert np.abs(L.sigma(0.37 + 1e-8j) - L.sigma(0.37)).max() < 1e-5 * np.abs(L.sigma(0.37)).max()


def test_uniform_shift_needs_the_overlap():
    from prayoga_negf.density import equilibrium_density
    fs, bd = block_device(graphene_s())
    u = 0.3
    Uo = np.full(bd.n_orbs, u)
    for E in (-0.8, 0.5):
        Tk = kwant.smatrix(fs, E - u, params={"V": lambda s: 0.0, "E_S": E - u}).transmission(1, 0)
        assert abs(bd.transmission(E, Uo, [u, u]) - Tk) < 1e-9
    n = equilibrium_density(bd, 0.4, KT, U_orb=Uo, shifts=[u, u])
    assert np.abs(n - equilibrium_density(bd, 0.4 - u, KT)).max() < 1e-7


def test_mulliken_populations():
    import scipy.linalg as sla
    from prayoga_negf.density import equilibrium_density, fermi, window_density
    from prayoga_negf.hubbard import _periodic_density
    _, closed = block_device(graphene_s(), length=4, width=3, leads=())
    H, S = closed.H.toarray(), closed.S.toarray()
    ev, c = sla.eigh(H, S)
    exact = (np.real(c.conj() * (S @ c)) * fermi(ev, 0.3, KT)).sum(axis=1)
    n = equilibrium_density(closed, 0.3, KT)
    assert np.abs(n - exact).max() < 1e-7 and abs(n.sum() - fermi(ev, 0.3, KT).sum()) < 1e-6
    fs, bd = block_device(graphene_s())
    n1, n2 = equilibrium_density(bd, 0.4, KT), equilibrium_density(bd, 0.2, KT)
    assert np.abs(n2 + window_density(bd, [0.4, 0.4], KT, 0.2, dE=0.001) - n1).max() < 5e-5
    L = bd.leads[0]
    bulk = _periodic_density(L, [None], 0.4, KT, 400)[0]
    cell = {(s.family.name, s.tag[1]): i for i, s in enumerate(list(L.kwant_lead.sites)[:L.kwant_lead.cell_size])}
    pairs = [(i, cell[(s.family.name, s.tag[1])]) for i, s in enumerate(fs.sites)]      # every cell, ends included
    assert max(abs(n1[i] - bulk[j]) for i, j in pairs) < 1e-7


def test_ldos_with_the_overlap():
    """Interior orbitals: a dense (E S - H - Sigma)^-1 calculation; the orbitals next to the leads (whose Mulliken
    LDOS includes the overlap with the lead): the same sites inside a longer clean ribbon."""
    from prayoga_negf.observables import ldos
    fs, bd = block_device(graphene_s())
    E = 0.37
    _, _, sig = bd.green(E, columns=True)
    A = E * bd.S.toarray() - bd.H.toarray()
    for L, s in zip(bd.leads, sig):
        A[np.ix_(L.orbs, L.orbs)] -= s
    G = np.linalg.inv(A)
    rho = sum(G[:, L.orbs] @ (1j * (s - s.conj().T)) @ G[:, L.orbs].conj().T for L, s in zip(bd.leads, sig)) / (2 * np.pi)
    dense = np.real(np.diag(rho @ bd.S.toarray()))
    l1 = bd.ldos(E)
    inner = np.array([0 < s.tag[0] < 4 for s in fs.sites])
    assert np.abs(l1 - dense)[inner].max() < 1e-10
    fs2, bd2 = block_device(graphene_s(), length=17)
    where = {(s.family.name, s.tag[0], s.tag[1]): i for i, s in enumerate(fs2.sites)}
    l2 = bd2.ldos(E)[[where[(s.family.name, s.tag[0] + 6, s.tag[1])] for s in fs.sites]]
    assert np.abs(l1 - l2).max() < 1e-9
    pos, rho_site = ldos(fs, graphene_s(), E, transport_axis=0)
    assert np.allclose(rho_site, l1) and np.all(rho_site > 0)


def test_self_consistency_and_hubbard_for_non_orthogonal_fits():
    from prayoga_negf.scf import SelfConsistent
    es = {"mu": 0.6, "gates": [{"side": "below", "distance": 10.0, "voltage": 0.05}], "vacuum": 4}
    sc = SelfConsistent(graphene_s(), {"transport_axis": 0, "length": 10, "cells": {"1": 4, "2": 1}}, es)
    r = sc.solve()
    assert r["converged"] and r["dn"].sum() > 0
    n, d = sc.n_sites, 0.01

    def at_mu(x):
        sc.mu += x
        v = sc.site_density(np.zeros(n), 0.0)
        sc.mu -= x
        return v
    rho = (at_mu(d) - at_mu(-d)) / (2 * d)
    phi_ext = sc.grid.at_sites(sc.grid.solve(np.zeros(n), 0, 0))
    resp = np.array([sc.grid.at_sites(sc.grid.solve(np.eye(n)[i], 0, 0)) for i in range(n)]).T - phi_ext[:, None]
    U_tf = np.linalg.solve(np.eye(n) + resp @ np.diag(rho), -phi_ext)
    assert abs(r["dn"].sum() / (-rho * U_tf).sum() - 1) < 0.02
    hub = SelfConsistent(graphene_s(), {"transport_axis": 0, "length": 4, "cells": {"1": 6, "2": 1}},
                         {"poisson": False, "hubbard": {"U": 2.7}, "tol_meV": 0.1})
    rh = hub.solve()
    y = hub.frame_positions[:, 1]
    lo, hi = rh["moments"][y < 0.5], rh["moments"][y > y.max() - 0.5]
    assert rh["iterations"] == 1 and np.allclose(lo, -hi, atol=1e-6) and abs(lo[0]) > 0.1


def test_jobs_accept_non_orthogonal_fits(tmp_path):
    from prayoga_negf.jobs import run_job
    path = graphene_s().save(str(tmp_path / "gs_model.json"))
    base = {"model": {"file": path}, "length": 4, "cells": {"1": 4, "2": 1}}
    ld = run_job({**base, "calculation": "ldos", "ldos": {"energy": 0.3}}, str(tmp_path), log=lambda *a: None, run_id="ld")
    assert len(ld["ldos"]) == 32 and min(ld["ldos"]) > 0
    iv = run_job({**base, "calculation": "iv", "iv": {"bias_min": -0.1, "bias_max": 0.1, "n": 3, "mode": "linear"}},
                 str(tmp_path), log=lambda *a: None, run_id="iv")
    assert iv["I"][1] == 0.0 and iv["I"][2] > 0
    es = {"mu": 0.3, "vacuum": 4, "gates": [{"side": "below", "distance": 4, "voltage": 0.5}]}
    sc = run_job({**base, "calculation": "scf", "electrostatics": es, "energies": {"min": -1, "max": 1, "n": 5}},
                 str(tmp_path), log=lambda *a: None, run_id="scf")
    assert sc["scf"]["converged"] and len(sc["T"]) == 5
    sv = run_job({**base, "calculation": "scf_iv", "electrostatics": es,
                  "iv": {"bias_min": -0.1, "bias_max": 0.1, "n": 3, "dE": 0.004}}, str(tmp_path),
                 log=lambda *a: None, run_id="sv")
    assert sv["I"][1] == 0.0 and sv["I"][2] > 0 and abs(sv["I"][0] + sv["I"][2]) < 0.05 * sv["I"][2]


def test_lead_selfenergy_steps_off_a_zero_velocity_mode(monkeypatch):
    """At E = 0 the zigzag lead's edge band is flat. Depending on the LAPACK build Kwant reports it as a LinAlgError
    or (MKL, Windows) as a RuntimeError 'zero or close to zero velocity': both must make the RGF lead self-energy
    retry a hair above, as the Kwant observables do (test_jobs_accept_non_orthogonal_fits failed on Windows)."""
    import kwant.physics
    fs, bd = block_device(graphene_s())
    lead = bd.leads[0]
    real = kwant.physics.selfenergy
    calls = []

    def flaky(h, V):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("Found a mode with zero or close to zero velocity.")
        return real(h, V)
    monkeypatch.setattr(kwant.physics, "selfenergy", flaky)
    got = lead.sigma(0.0)
    h, Vf = lead.blocks()
    e = 1e-7
    want = real(h - e * lead.Sc, Vf[:, lead.cols] - e * lead.SV)
    assert len(calls) == 2 and np.allclose(got, want)

    def broken(h, V):
        raise RuntimeError("something else")
    monkeypatch.setattr(kwant.physics, "selfenergy", broken)
    with pytest.raises(RuntimeError, match="something else"):
        lead.sigma(0.25)
