# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Issues 42 and 43, on the NiO AFM-II cell (4 atoms, the rhombohedral cell of the DFT run).

42: "auto" bands of a Wannier model follow the DFT run's path when the model records it (as SK fits do); otherwise
the standard path of the crystal carried over to the model's cell - for NiO's AFM cell the fcc path
Γ-X-W-K-Γ-L-U-W-L-K|U-X, through the VBM at (0, 0, ½) on Γ-L, not Γ-X-Y-M-Γ.
43: Wannier functions are named after their projections (w3:dz2) and carry l, so projections on s / p / d work; a
model without names gets a warning with its "?" column. The .win expansion is checked against wannier90.x -pp's
.nnkp (fixtures/w90_projections)."""
import json
import os
import types

import numpy as np
import pytest

import _paths

pytestmark = pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")
FIX = os.path.join(os.path.dirname(__file__), "fixtures", "w90_projections")
A = 2.0885
LAT = np.array([[-A, A, 0.0], [0.0, -A, A], [A, A, 2 * A]])
FRAC = np.array([[0, 0, 0], [0.5, 0, 0.5], [0.25, 0.5, 0.25], [0.75, 0.5, 0.75]])
FCC = ["Γ", "X", "W", "K", "Γ", "L", "U", "W", "L", "K", None, "U", "X"]
NIO_DFT = os.path.join(_paths.ROOT, "examples", "dft", "dft-nio", "recipe.json")


def _labels(path):
    return [None if p is None else p[0] for p in path]


def _on_path(path, k, tol=1e-6):
    """Whether k (fractional) lies on a segment of the path."""
    k = np.asarray(k, float)
    for a, b in zip(path, path[1:]):
        if a is None or b is None:
            continue
        p, q = np.asarray(a[1], float), np.asarray(b[1], float)
        d = q - p
        t = float((k - p) @ d / (d @ d))
        if -tol <= t <= 1 + tol and np.linalg.norm(p + t * d - k) < tol:
            return True
    return False


# ------------------------------------------------------------------------------------------------------ issue 42
@pytest.mark.parametrize("species", [["Ni", "Ni", "O", "O"], ["Ni1", "Ni2", "O", "O"]])
def test_standard_path_of_the_nio_afm_cell(species):
    from prayoga_tb.bands import default_path
    m = types.SimpleNamespace(lattice=LAT, species=species, frac_coords=FRAC, reach=[2, 2, 2])
    path, how = default_path(m, with_source=True)
    assert how == "standard" and _labels(path) == FCC
    assert _on_path(path, [0, 0, -0.5])                  # the VBM (0, 0, ½) up to time reversal: on Γ-L
    if os.path.isfile(NIO_DFT):                          # the same points as the DFT run's own path
        rec = json.load(open(NIO_DFT, encoding="utf-8"))
        dft = {("Γ" if p[4] == "G" else p[4]): p[:3] for p in rec["bands"]["path"]["points"]}
        for p in path:
            if p is not None:
                assert np.allclose(p[1], dft[p[0]]), p


def test_paths_of_other_lattices():
    """Non-standard cells get their crystal's path; a wire keeps Γ-X-Γ; 2D layers stay in the plane."""
    from prayoga_tb.bands import default_path

    def path_of(lat, reach, species=("C",), frac=((0, 0, 0),)):
        m = types.SimpleNamespace(lattice=np.asarray(lat, float), species=list(species),
                                  frac_coords=np.asarray(frac, float), reach=reach)
        return default_path(m, with_source=True)
    p, how = path_of(np.diag([3.0, 3.0, 5.0]), [1, 1, 1])                       # tetragonal
    assert how == "standard" and {"Γ", "X", "M", "Z", "R", "A"} <= set(_labels(p))
    a = 2.87                                                                    # bcc iron, conventional-axes cell
    p, how = path_of([[-a / 2, a / 2, a / 2], [a / 2, -a / 2, a / 2], [a / 2, a / 2, -a / 2]], [1, 1, 1], ["Fe"])
    assert how == "standard" and _labels(p)[:6] == ["Γ", "H", "N", "Γ", "P", "H"]
    p, how = path_of(np.diag([3.0, 4.0, 20.0]), [1, 1, 0])                      # rectangular layer
    assert how == "standard" and all(abs(x[1][2]) < 1e-9 for x in p if x is not None)
    assert set(_labels(p)) == {"Γ", "X", "S", "Y"}
    p, how = path_of(np.diag([3.0, 20.0, 20.0]), [1, 0, 0])                     # a wire
    assert how.startswith("simple") and _labels(p) == ["Γ", "X", "Γ"]


def test_auto_path_note_and_the_recorded_path():
    import prayoga_properties as P
    from prayoga_properties.services import kspace
    m = nio_model(named=True)
    path, how, fallback = kspace.model_path(m, with_source=True)
    assert _labels(path) == FCC and "standard path" in how and not fallback
    r = P.run(m, "electronic.bands", {"dk": 0.05})
    assert any("k-path auto: the standard path" in n for n in r["notes"])
    assert [t[1] for t in r["views"][0]["ticks"]] == ["Γ", "X", "W", "K", "Γ", "L", "U", "W", "L", "K|U", "X"]
    rec = [["Γ", [0, 0, 0]], ["L", [0, 0, -1]], None, ["X", [-0.5, 0.5, -0.5]], ["Γ", [0, 0, 0]]]
    m2 = nio_model(named=True, kpath_points=rec)
    path, how, _ = kspace.model_path(m2, with_source=True)
    assert _labels(path) == ["Γ", "L", None, "X", "Γ"] and "DFT run" in how


def test_runner_paths_from_the_dft_recipe_and_the_win():
    from prayoga_wannier.runner import qe_path, qe_path_points, win_path_points
    from prayoga_wannier.win import write_win
    if not os.path.isfile(NIO_DFT):
        pytest.skip("no dft-nio example")
    rec = json.load(open(NIO_DFT, encoding="utf-8"))
    pts = qe_path_points(rec)
    assert _labels(pts) == FCC
    # the .win's kpoint_path (written from the same recipe) read back: the same points, Γ for G
    lines = ["begin kpoint_path"] + [f"{a} {' '.join(map(str, ka))} {b} {' '.join(map(str, kb))}"
                                     for a, ka, b, kb in qe_path(rec)] + ["end kpoint_path"]
    back = win_path_points("\n".join(lines))
    assert [None if p is None else np.round(p[1], 6).tolist() for p in back] == \
        [None if p is None else np.round(p[1], 6).tolist() for p in pts]
    assert back[0][0] == "Γ"
    assert write_win is not None


# ------------------------------------------------------------------------------------------------------ issue 43
def test_win_expansion_matches_wannier90_pp():
    from prayoga_tb import w90_projections as WP
    win = open(os.path.join(FIX, "nio.win"), encoding="utf-8").read()
    cases = json.load(open(os.path.join(FIX, "nio_pp_cases.json"), encoding="utf-8"))["cases"]
    assert len(cases) >= 10
    for c in cases:
        text = win.split("begin projections")[0] + "begin projections\n" + "\n".join(c["projections"]) + \
            "\nend projections\n" + win.split("end projections")[1] + ("spinors = true\n" if c["spinors"] else "")
        a, b = WP.from_nnkp(c["nnkp"]), WP.from_win(text)
        assert len(a) == c["num_wann"]
        key = [(tuple(np.round(e["frac"], 4)), e["l"], e["mr"], e["spin"]) for e in a]
        assert key == [(tuple(np.round(e["frac"], 4)), e["l"], e["mr"], e["spin"]) for e in b], c["projections"]
    first = WP.from_nnkp(cases[0]["nnkp"])                  # Ni1:d;s -> s first, then dz2, dxz, dyz, dx2-y2, dxy
    assert [e["name"] for e in first[:6]] == ["s", "dz2", "dxz", "dyz", "dx2-y2", "dxy"]
    assert [WP.orbital_l(e) for e in first] == [0] + [2] * 5 + [0] + [2] * 5 + [1] * 6


def write_hr(HR):
    """A seedname_hr.dat of {R: H(R)} (all degeneracies 1)."""
    Rs = sorted(HR)
    nw = next(iter(HR.values())).shape[0]
    lines = ["written by test", f"{nw:12d}", f"{len(Rs):12d}"]
    lines += ["".join(f"{1:5d}" for _ in Rs[i:i + 15]) for i in range(0, len(Rs), 15)]
    for R in Rs:
        for n in range(nw):
            for m in range(nw):
                v = HR[R][m, n]
                lines.append(f"{R[0]:5d}{R[1]:5d}{R[2]:5d}{m + 1:5d}{n + 1:5d}{v.real:12.6f}{v.imag:12.6f}")
    return "\n".join(lines) + "\n"


def _win(projections=True):
    win = ["begin unit_cell_cart", "ang"] + [" ".join(f"{x:.8f}" for x in v) for v in LAT] + ["end unit_cell_cart",
                                                                                          "begin atoms_frac"]
    win += [f"{lab} {f[0]} {f[1]} {f[2]}" for lab, f in zip(["Ni1", "Ni2", "O", "O"], FRAC)] + ["end atoms_frac"]
    if projections:
        win += ["begin projections", "Ni1:s;d", "Ni2:s;d", "O:p", "end projections"]
    return "\n".join(win) + "\n"


def nio_model(named=True, kpath_points=None, spin="collinear"):
    """A NiO-like Wannier model on the AFM-II cell: Ni s, d and O p functions (18 per spin) at their atoms, a
    charge-transfer level scheme (O p below Ni d, Ni s above), weak couplings - built by from_wannier from
    _hr.dat + .win + _centres.xyz as an import would be."""
    from prayoga_tb.wannier90 import from_wannier
    cart = FRAC @ LAT
    centres = [cart[0]] * 6 + [cart[1]] * 6 + [cart[2]] * 3 + [cart[3]] * 3
    lev = np.array([4.0] + [-1.0] * 5 + [4.0] + [-1.0] * 5 + [-3.0] * 6)
    rng = np.random.default_rng(7)

    def hr(shift):
        H0 = np.diag(lev + shift).astype(complex)
        C = 0.05 * rng.standard_normal((18, 18))
        H0 += C + C.T
        out = {(0, 0, 0): H0}
        for R in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):             # couplings along all three directions (3D)
            T = 0.02 * rng.standard_normal((18, 18))
            out[R], out[tuple(-x for x in R)] = T.astype(complex), T.T.astype(complex)
        return out
    xyz = "\n".join([str(len(centres) + 4), "centres"] + [f"X {c[0]:.6f} {c[1]:.6f} {c[2]:.6f}" for c in centres]
                    + [f"{s} {c[0]:.6f} {c[1]:.6f} {c[2]:.6f}" for s, c in zip(["Ni", "Ni", "O", "O"], cart)]) + "\n"
    kw = dict(win=_win(named), centres=xyz, source={"kpath_points": kpath_points} if kpath_points else None)
    if spin == "collinear":
        return from_wannier(write_hr(hr(-0.5)), hr_dn=write_hr(hr(0.5)), spin="collinear", **kw)
    return from_wannier(write_hr(hr(0.0)), **kw)


def test_functions_named_after_their_projections():
    m = nio_model()
    ni = m.orbital_info(0)
    assert [x["label"] for x in ni[:6]] == ["w1:s↑", "w2:dz2↑", "w3:dxz↑", "w4:dyz↑", "w5:dx2-y2↑", "w6:dxy↑"]
    assert [x["l"] for x in ni] == [0, 2, 2, 2, 2, 2] * 2 and ni[6]["spin"] == "down"
    assert [x["l"] for x in m.orbital_info(2)] == [1, 1, 1] * 2
    assert m.source["wannier90"]["projections"] == {"named": True, "off_site": 0}
    back = type(m).from_dict(m.to_dict()) if hasattr(type(m), "from_dict") else None
    if back is not None:
        assert back.orbital_l == m.orbital_l


def test_dos_projections_by_l():
    import prayoga_properties as P
    p = {"mesh": [6, 6, 6], "method": "gaussian", "sigma": 0.1, "energies": {"min": -6, "max": 6, "n": 241},
         "projections": "l"}
    r = P.run(nio_model(), "electronic.dos", p)
    assert [s["name"] for s in r["views"][0]["series"]] == ["total", "s", "d", "p"]
    assert not any("angular momentum" in w for w in r["warnings"])
    # a model without names (no projections block): one "?" column, and a warning that says why
    r = P.run(nio_model(named=False), "electronic.dos", p)
    assert [s["name"] for s in r["views"][0]["series"]] == ["total", "?"]
    assert any("no known angular momentum" in w and "Wannier" in w for w in r["warnings"])
