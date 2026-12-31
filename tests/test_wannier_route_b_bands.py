# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The band plot of route B (phase W4c): there are no DFT bands along a path, so the model is drawn along the .win's
kpoint_path or, without one, the standard path of the structure (as the DFT module chooses it), with the .eig's
states at the mesh k-points that lie on the path - which the model goes through exactly for isolated bands or inside
the frozen window."""
import os
import re
import shutil

import numpy as np
import pytest

import _paths

from prayoga_wannier import bands as B

DATA = os.path.join(_paths.ROOT, "tests", "data", "wannier90_examples")
needs_w90 = pytest.mark.skipif(shutil.which("wannier90.x") is None, reason="wannier90.x not on PATH")


def test_win_path_with_a_jump():
    win = """begin kpoint_path
L 0.5 0.5 0.5 G 0.0 0.0 0.0
G 0.0 0.0 0.0 X 0.5 0.0 0.5
K 0.375 0.375 0.75 G 0 0 0
end kpoint_path"""
    pts = B.win_path(win)
    assert [p if p is None else p[0] for p in pts] == ["L", "Γ", "X", None, "K", "Γ"]
    assert B.win_path("num_wann = 4") is None


class Cubic:                                              # the little a model needs for the path code
    lattice = np.eye(3) * 2.0
    species = ["Po"]
    frac_coords = np.zeros((1, 3))


def test_mesh_points_on_the_path():
    from prayoga_wannier.kmesh import full_mesh
    k = np.asarray(full_mesh([4, 4, 4]), float)
    E = np.arange(len(k), dtype=float)[:, None] * np.ones((1, 2))
    pts = [("Γ", np.zeros(3)), ("X", np.array([0.5, 0, 0])), ("M", np.array([0.5, 0.5, 0])), ("Γ", np.zeros(3))]
    on = B.mesh_on_path(k, E, pts, Cubic.lattice)
    L = 2 * np.pi / 2.0                                  # |b| = 2π/a
    # Γ-X: k = 0, 1/4, 1/2 (x 0, L/4, L/2); X-M: 3 more points; M-Γ: (1/4,1/4,0) and Γ again
    assert len(on["x"]) == 3 + 2 + 2 and np.isclose(on["x"][1], L / 4)
    assert np.isclose(on["x"][-1], L + L / 2 * np.sqrt(2))
    assert on["x"] == sorted(on["x"])
    idx = [int(e[0]) for e in on["energies"]]
    assert idx[0] == 0 and all(0 <= i < 64 for i in idx)


def test_standard_path_of_silicon():
    pytest.importorskip("pymatgen")

    class Si:
        lattice = np.array([[-2.7155, 0, 2.7155], [0, 2.7155, 2.7155], [-2.7155, 2.7155, 0]])
        species = ["Si", "Si"]
        frac_coords = np.array([[0, 0, 0], [0.25, 0.25, 0.25]])
        def norbs(self, i): return 1                     # noqa: E301,E704
        n_sites = 2
    pts = B.structure_path(Si())
    labels = [p[0] for p in pts if p is not None]
    assert labels[:5] == ["Γ", "X", "W", "K", "Γ"] and "L" in labels
    rec = 2 * np.pi * np.linalg.inv(Si.lattice).T
    X = dict((p[0], p[1]) for p in pts if p is not None)["X"]
    assert np.isclose(np.linalg.norm(X @ rec), 2 * np.pi / 5.431, rtol=1e-3)    # |Γ-X| = 2π/a


@needs_w90
@pytest.mark.parametrize("own_path", [False, True])
def test_route_b_band_plot(tmp_path, own_path):
    import json
    import prayoga_wannier as W
    from prayoga_wannier.quality import model_bands
    files = {k: os.path.join(DATA, f"si11.{k}.gz") for k in ("amn", "mmn", "eig")}
    win = open(os.path.join(DATA, "si11.win"), encoding="utf-8").read()
    if own_path:                                          # the example's (commented) kpoint_path block switched on
        win = re.sub(r"(?m)^!! (begin kpoint_path|end kpoint_path|[A-Z] .*)$", r"\1", win)
    r = W.run_files(win, files, str(tmp_path / "b"), seed="si", efermi=6.5)
    p = json.load(open(r.files["bands"]))
    assert p["dft"]["source"] == ("win" if own_path else "structure")
    pts = p["dft"]["points"]["si"]
    assert len(pts["x"]) >= 5 and len(p["model"]["si"]) == 4
    # the model through the mesh states (isolated valence bands): exact at those k-points
    from prayoga_tb.bands import kpath
    m = r.model()
    path = kpath(m, B.win_path(win) or B.structure_path(m))
    x = np.asarray(path["x"])
    for xx, e in zip(pts["x"], pts["energies"]):
        i = int(np.argmin(np.abs(x - xx)))
        if abs(x[i] - xx) > 1e-6:
            continue
        em = model_bands(m, np.asarray(path["k_frac"])[i:i + 1])[0]
        assert np.abs(np.sort(em) - np.sort(e)[:4]).max() < 1e-3
