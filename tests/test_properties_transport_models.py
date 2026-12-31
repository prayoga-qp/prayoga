# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Boltzmann and hopping transport are generic: the same numbers on an SK fit (prayog-sk-model) and on its Wannier
twin (the same H(R) written as a wannier90 _hr.dat and read back by prayoga_tb.wannier90), and on an SK model with an
extra (vacancy-like) site carried as a plain TB site."""
import os

import numpy as np
import pytest

import _paths
import prayoga_properties as P

GRAPHENE = os.path.join(_paths.ROOT, "negf", "examples", "models", "graphene_pz_model.json")


def _hr(HR):
    Rs = sorted(HR)
    nw = next(iter(HR.values())).shape[0]
    lines = ["twin", f"{nw:12d}", f"{len(Rs):12d}"]
    deg = ["1"] * len(Rs)
    lines += ["".join(f"{d:>5s}" for d in deg[i:i + 15]) for i in range(0, len(deg), 15)]
    for R in Rs:
        for n in range(nw):
            for m in range(nw):
                v = HR[R][m, n]
                lines.append(f"{R[0]:5d}{R[1]:5d}{R[2]:5d}{m + 1:5d}{n + 1:5d}{v.real:14.8f}{v.imag:14.8f}")
    return "\n".join(lines) + "\n"


def _wout(model):
    lat = model.lattice
    out = [" Lattice Vectors (Ang)"] + [f"   a_{i + 1}  {lat[i][0]:12.6f}{lat[i][1]:12.6f}{lat[i][2]:12.6f}"
                                         for i in range(3)]
    out += ["", " |   Site       Fractional Coordinate          Cartesian Coordinate (Ang)     |",
            " +----------------------------------------------------------------------------+"]
    for i, (sp, f, c) in enumerate(zip(model.species, model.frac_coords, model.cart_coords)):
        out.append(f" | {sp:>3s} {i + 1:3d}   {f[0]:10.5f}{f[1]:10.5f}{f[2]:10.5f}   |  "
                   f"{c[0]:10.5f}{c[1]:10.5f}{c[2]:10.5f}    |")
    out += [" *----------------------------------------------------------------------------*", "", " Final State"]
    for k, c in enumerate(model.cart_coords):
        out.append(f"  WF centre and spread{k + 1:5d}  ( {c[0]:10.6f}, {c[1]:10.6f}, {c[2]:10.6f} )     1.000000")
    out += ["  Sum of centres and spreads ( 0, 0, 0 )   0.0", ""]
    return "\n".join(out)


@pytest.fixture(scope="module")
def pair():
    """(SK graphene p_z, its Wannier twin)."""
    from prayoga_tb import load_model
    from prayoga_tb.wannier90 import from_wannier
    sk = load_model(GRAPHENE)
    n = sk.n_sites
    HR = {(0, 0, 0): np.zeros((n, n), complex)}
    for i in range(n):
        HR[(0, 0, 0)][i, i] = sk.onsite(i)[0, 0]
    for b in sk.bonds:
        HR.setdefault(tuple(b["R"]), np.zeros((n, n), complex))
        HR[tuple(b["R"])][b["i"], b["j"]] += sk.hopping(b["i"], b["j"], b["d_vec"])[0, 0]
    w = from_wannier(_hr(HR), wout=_wout(sk), efermi=0.0, hop_cutoff=1e-9)
    assert w.kind == "wannier"
    return sk, w


def _data(model, calc, p):
    d = P.run(model, calc, p)["data"]
    return {k: np.asarray(v) if isinstance(v, list) else v for k, v in d.items()}


def test_boltzmann_transport_sk_and_wannier_agree(pair):
    sk, w = pair
    p = {"mesh": [36, 36, 1], "mu": {"min": -1.0, "max": 1.0, "n": 5}, "temperatures": [300, 600],
         "n_occupied": 1, "tdf_step": 0.01}
    a, b = _data(sk, "boltzmann.transport", p), _data(w, "boltzmann.transport", p)
    assert np.all(a["sigma"][:, :, 0, 0] > 0)
    assert np.allclose(a["sigma"], b["sigma"], rtol=1e-6, atol=1e-6 * a["sigma"].max())
    assert np.allclose(a["seebeck"], b["seebeck"], rtol=1e-6, atol=1e-12)
    d = _data(sk, "boltzmann.transport", {**p, "against": "doping", "doping": [-0.01, 0.01]})
    assert np.allclose(d["carriers_per_cell"], [[-0.01] * 2, [0.01] * 2], atol=1e-6)


def test_hopping_sk_and_wannier_agree(pair):
    sk, w = pair
    p = {"rates": "marcus", "reorganisation": 0.5, "r_max": 3.0, "carriers": [0.3], "temperatures": [300.0, 400.0]}
    a, b = _data(sk, "boltzmann.hopping", p), _data(w, "boltzmann.hopping", p)
    assert a["pairs"] == b["pairs"] > 0
    assert np.allclose(a["sigma"], b["sigma"], rtol=1e-5, atol=1e-8 * a["sigma"].max())    # centres: 6 decimals


def test_engine_postw90_refuses_the_doping_axis(pair):
    """The native-only inputs are refused by the postw90 engine with the reason (before any postw90.x run)."""
    sk, w = pair
    from prayoga_properties.boltzmann.transport import BoltzmannTransport
    from prayoga_properties.core.runner import Context
    from prayoga_properties.services.bloch import Kernel
    calc = BoltzmannTransport()
    p = calc.check(w, {"against": "doping", "doping": [0.01]})
    with pytest.raises(ValueError, match="native engine"):
        calc.run(Context(Kernel(w), engine="postw90"), w, p)
