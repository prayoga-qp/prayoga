# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""NEGF Transport, Phase 2c: mean-field Hubbard U in the self-consistent loop.

* graphene's two sublattices are found from the nearest-neighbour bonds (and a second-neighbour model is not
  called bipartite by mistake);
* a zigzag ribbon with U = t: the leads' periodic mean-field state has opposite edge moments (antiferromagnetic
  across the ribbon, zero total) and opens a gap at E_F; a device between those leads reproduces the leads'
  state exactly (translation invariance), and with non-magnetic leads the middle of a long device comes within
  1 % of it;
* an armchair ribbon (gapped) stays non-magnetic at small U; a ferromagnetic start gives equal edge moments;
* a spin-doubled copy of the fit gives the same moments as the spin-degenerate fit;
* at U = 0 the spin channels' T(E) through the RGF equals Kwant's;
* jobs: scf / scf_iv with Hubbard U write moments, T_up / T_down and moments.png.
"""
import os

import numpy as np
import pytest

import _paths

pytestmark = pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")
kwant = pytest.importorskip("kwant")

MODEL_FILE = os.path.join(_paths.ROOT, "negf", "examples", "models", "graphene_pz_model.json")
T_EV = 2.7                                       # |t| of the textbook model


def graphene():
    from prayoga_negf import SKModel
    return SKModel.load(MODEL_FILE)


def solve(model, length=4, width=6, **hub):
    from prayoga_negf.scf import SelfConsistent
    sc = SelfConsistent(model, {"transport_axis": 0, "length": length, "cells": {"1": width, "2": 1}},
                        {"poisson": False, "hubbard": {"U": T_EV, **hub}, "tol_meV": 0.1, "max_iter": 200})
    return sc, sc.solve()


def edges(sc, values):
    y = sc.frame_positions[:, 1]
    return values[y < 0.5], values[y > y.max() - 0.5]


def test_sublattices():
    from prayoga_negf.hubbard import sublattice_colors
    c = sublattice_colors(graphene())
    assert sorted(c.tolist()) == [-1, 1]
    rect = graphene().supercell([[1, 2, 0], [1, 0, 0], [0, 0, 1]])
    assert sorted(sublattice_colors(rect).tolist()) == [-1, -1, 1, 1]


def test_zigzag_ribbon_edge_magnetism():
    sc, r = solve(graphene())
    lead = sc.lead_states[0]
    assert lead["converged"] and r["converged"]
    lo, hi = edges(sc, r["moments"])
    assert np.allclose(lo, lo[0]) and np.allclose(hi, -lo[0]) and 0.2 < abs(lo[0]) < 0.35   # AF across the ribbon
    assert abs(r["moments"].sum()) < 1e-6
    assert r["iterations"] == 1                                     # the device already is the leads' state
    T_up, T_dn = sc.channel_transmission(r, [0.0, 0.1, 0.6])
    assert np.allclose(T_up, T_dn, atol=1e-8) and T_up[0] < 1e-6 and T_up[1] < 1e-6 and T_up[2] > 0.99   # a gap


def test_non_magnetic_leads_long_device():
    sc_ref, r_ref = solve(graphene())
    sc, r = solve(graphene(), length=16, lead_magnetism=False)
    x = sc.frame_positions[:, 0]
    mid = np.abs(x - x.max() / 2) < 2.5
    lo, _ = edges(sc, np.where(mid, r["moments"], np.nan))
    ref = abs(edges(sc_ref, r_ref["moments"])[0][0])
    assert np.nanmax(np.abs(np.abs(lo) - ref)) < 0.01 * ref


def test_armchair_stays_non_magnetic_and_ferro_start():
    from prayoga_negf.scf import SelfConsistent
    arm = graphene().supercell([[1, 2, 0], [1, 0, 0], [0, 0, 1]])
    sc = SelfConsistent(arm, {"transport_axis": 0, "length": 4, "cells": {"1": 3, "2": 1}},
                        {"poisson": False, "hubbard": {"U": 1.0}, "tol_meV": 0.1})
    assert np.abs(sc.solve()["moments"]).max() < 1e-5
    sc, r = solve(graphene(), seed="ferro")
    lo, hi = edges(sc, r["moments"])
    assert np.allclose(lo, hi, atol=1e-6) and lo[0] > 0.1


def test_spin_doubled_fit_matches():
    from prayoga_negf import SKModel
    d = graphene().to_dict()
    d["settings"]["is_magnetic"] = True
    d["params"]["delta_spin_C_p"] = 0.0
    _, r1 = solve(graphene())
    sc2, r2 = solve(SKModel.from_dict(d))
    assert sc2.spins.spinful
    assert np.allclose(np.sort(r1["moments"]), np.sort(r2["moments"]), atol=1e-5)


def test_channels_at_zero_U_equal_kwant():
    from prayoga_negf.scf import SelfConsistent
    sc = SelfConsistent(graphene(), {"transport_axis": 0, "length": 4, "cells": {"1": 4, "2": 1}},
                        {"poisson": False, "hubbard": {"U": 1e-9, "lead_magnetism": True}})
    r = sc.solve()
    for E in (-1.0, 0.5):
        Tk = kwant.smatrix(sc.fsyst, E, params={"V": lambda s: 0.0}).transmission(1, 0)
        assert all(abs(T[0] - Tk) < 1e-7 for T in sc.channel_transmission(r, [E]))


def test_hubbard_jobs(tmp_path):
    from prayoga_negf.jobs import run_job, validate_spec
    base = {"model": {"file": MODEL_FILE}, "length": 4, "cells": {"1": 6, "2": 1},
            "electrostatics": {"mu": 0.0, "vacuum": 4, "hubbard": {"U": T_EV}}}
    r = run_job({**base, "calculation": "scf", "energies": {"min": -1, "max": 1, "n": 5}}, str(tmp_path),
                log=lambda *a: None, run_id="scf")
    assert r["hubbard"]["max_moment"] > 0.2 and len(r["T_up"]) == 5 and len(r["moments"]) == len(r["positions"])
    assert os.path.isfile(tmp_path / "scf" / "moments.png")
    iv = run_job({**base, "calculation": "scf_iv", "iv": {"bias_min": -0.1, "bias_max": 0.1, "n": 3, "dE": 0.004}},
                 str(tmp_path), log=lambda *a: None, run_id="iv")
    assert abs(iv["I"][2]) < 1e-9 and len(iv["moments_by_bias"]) == 3            # inside the gap
    _, errs = validate_spec({**base, "calculation": "scf", "electrostatics": {"hubbard": {"U": -1, "seed": "x"}}})
    assert len(errs) == 2
