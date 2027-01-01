# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Result diagnostic (a): the symmetry check of an unsymmetrised WannierBerri AHC / SHC (engines/wb_diagnostics.py).

The magnetic point group from spglib (no irrep), the components it forbids (AHC: an axial vector odd under T; SHC: the
intrinsic, T-even spin Hall conductivity - primed operations act as unprimed ones, no exchange of current and field),
the largest forbidden value and the residual |σ − Pσ|, in engine_info, the summary, a warning when large, the data
(for recipe checks of kind "symmetry") and the web view.

Rules checked here on groups with known answers: m_x (EuMn2Bi2 O2: 13 allowed / 14 forbidden, σ^z_zz forbidden, AHC
σ_yz only), fcc Pt with time reversal (AHC forbidden, SHC only the six ε-like components, one number), bcc Fe magnetised
along z (AHC σ_xy only), EuMn2Bi2 O0 (−3m': the ten components of the symmetrised O0 test of 13 Nov). The real-data
check of the T rule (EuMn2Bi2 O0 / O1 / O3 tensors, residual 1-3 near E_F under this rule, 20-200 under the others) is
recorded in docs/PROPERTIES.md; end to end here: a w90-route Haldane AHC from the committed cache (the model breaks
the time reversal its structure has: flagged), the tb route (not checked, with the reason), bcc Fe from real Wannier90
files (opt-in, PRAYOGA_WB_FE_W90; Wannier functions from a 3×3×3 grid that break 4/mm'm': flagged)."""
import json
import os
import shutil
import sys

import numpy as np
import pytest

import _paths

from prayoga_properties.engines import wb_diagnostics as D

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "fixtures", "wb_regression", "haldane_w90_cache")
HAS_WB = _paths.has("wannierberri")
needs_wb = pytest.mark.skipif(not HAS_WB, reason="needs prayoga-wb with WannierBerri (pip install ./wbdriver)")
I3 = np.eye(3)
MX = np.diag([-1.0, 1.0, 1.0])
FCC = 3.92 / 2 * np.array([[0, 1, 1], [1, 0, 1], [1, 1, 0]])
BCC = 2.87 / 2 * np.array([[-1, 1, 1], [1, -1, 1], [1, 1, -1]])


def _allowed(ops, kind):
    P = D.projector(ops, kind)
    fb = D.forbidden_components(P)
    names = D.AHC_NAMES if kind == "ahc" else [D.shc_name(i) for i in range(27)]
    return sorted(names[i] for i in range(P.shape[0]) if i not in fb), P


def test_mirror_x_the_eumn2bi2_o2_group():
    shc, P = _allowed([(I3, False), (MX, False)], "shc")
    assert len(shc) == 13 and "σ^z_zz" not in shc and "σ^z_xy" in shc and "σ^x_xx" in shc
    assert _allowed([(I3, False), (MX, False)], "ahc")[0] == ["σ_yz"]           # O2's AHC: σ_yz only


def test_fcc_pt_with_time_reversal():
    g = D.magnetic_point_group(FCC, [[0, 0, 0]], ["Pt"], [[0, 0, 0]])
    assert g["n"] == 96 and g["primed"] == 48 and g["T"] and g["P"] and g["PT"]
    assert _allowed(g["operations"], "ahc")[0] == []                            # no AHC with time reversal
    shc, P = _allowed(g["operations"], "shc")
    assert shc == sorted(["σ^z_xy", "σ^z_yx", "σ^x_yz", "σ^x_zy", "σ^y_zx", "σ^y_xz"])
    assert np.linalg.matrix_rank(P, tol=1e-9) == 1                              # one number: σ^z_xy = −σ^z_yx = ...
    t = np.zeros(27)
    t[np.ravel_multi_index((0, 1, 2), (3, 3, 3))] = 1.0                          # σ^z_xy alone is not invariant
    inv = P @ t
    assert np.isclose(inv[np.ravel_multi_index((1, 0, 2), (3, 3, 3))], -inv[np.ravel_multi_index((0, 1, 2), (3, 3, 3))])


@pytest.mark.parametrize("mz", [2.2, -2.2])
def test_bcc_fe_magnetised_along_z(mz):
    g = D.magnetic_point_group(BCC, [[0, 0, 0]], ["Fe"], [[0, 0, mz]])
    assert g["n"] == 16 and g["primed"] == 8 and not g["T"]
    assert _allowed(g["operations"], "ahc")[0] == ["σ_xy"]
    assert len(_allowed(g["operations"], "shc")[0]) == 6


def test_eumn2bi2_o0_is_the_symmetrised_pattern():
    """O0 (moments along z, C-AFM, P·T): 12 operations, 6 primed; AHC all forbidden; SHC the ten components the
    symmetrised O0 run of 13 Nov had (σ^z_xy = −σ^z_yx; σ^x_yz = −σ^y_xz; σ^x_zy = −σ^y_zx; σ^x_xx = −σ^x_yy = −σ^y_xy =
    −σ^y_yx) - the T-even rule with no exchange of current and field reproduces irrep's symmetrisation."""
    import test_properties_wannierberri as T
    from prayoga_properties.engines import wannierberri as wbe
    s = wbe.symmetry_from_recipes({"projections": {"expert": T.EUMN2BI2_LINES}}, T._eumn2bi2_qe())
    g = D.magnetic_point_group(s["lattice"], s["positions"], s["elements"], s["magmom"])
    assert g["n"] == 12 and g["primed"] == 6 and g["PT"] and not g["P"]
    assert _allowed(g["operations"], "ahc")[0] == []
    shc, P = _allowed(g["operations"], "shc")
    assert shc == sorted(["σ^z_xy", "σ^z_yx", "σ^x_yz", "σ^y_xz", "σ^x_zy", "σ^y_zx", "σ^x_xx", "σ^x_yy", "σ^y_xy",
                          "σ^y_yx"])
    assert np.linalg.matrix_rank(P, tol=1e-9) == 4                               # four independent numbers


def _sym_o0():
    import test_properties_wannierberri as T
    from prayoga_properties.engines import wannierberri as wbe
    return wbe.symmetry_from_recipes({"projections": {"expert": T.EUMN2BI2_LINES}}, T._eumn2bi2_qe())


def test_the_check_finds_a_forbidden_spike_and_its_energy():
    s = _sym_o0()
    g = D.magnetic_point_group(s["lattice"], s["positions"], s["elements"], s["magmom"])
    P = D.projector(g["operations"], "shc")
    rng = np.random.default_rng(0)
    E = np.linspace(-0.5, 0.5, 11)
    t = (rng.normal(size=(11, 27)) * 100) @ P.T                                  # an invariant tensor at every E
    c = D.check("shc", t.reshape(11, 3, 3, 3), E, s)
    assert c["checked"] and not c["flagged"] and c["residual"]["value"] < 1e-9 * c["allowed_scale"]
    assert len(c["forbidden"]) == 17 and c["moments_from"].startswith("the starting moments")
    assert "T-even" in c["assumption"] and "not covered" in c["rule"]
    i = np.ravel_multi_index((2, 2, 2), (3, 3, 3))                               # σ^z_zz, forbidden
    t[3, i] = 0.5 * c["allowed_scale"]
    c = D.check("shc", t.reshape(11, 3, 3, 3), E, s)
    assert c["flagged"] and c["max_forbidden"]["component"] == "σ^z_zz" and np.isclose(c["max_forbidden"]["efermi"], E[3])
    assert "σ^z_zz" in D.warning(c, "(ħ/e) S/cm")
    rows = dict(D.summary_rows(c, "(ħ/e) S/cm"))
    assert "17 of 27 components" in rows["symmetry check: forbidden"]


def test_final_and_starting_moments_are_both_used_and_reported():
    """The converged moments decide the group when the run has them; if the starting ones give another group, both are
    reported (here the final moments turned from z to x: another group)."""
    s = _sym_o0()
    E = np.array([0.0])
    t = np.zeros((1, 3, 3, 3))
    same = D.check("shc", t, E, {**s, "final_moments": s["magmom"]})
    assert same["moments_from"].startswith("the converged") and same["other_group"]["same"]
    turned = [[m[2], 0.0, 0.0] for m in s["magmom"]]                            # moments along x
    other = D.check("shc", t, E, {**s, "final_moments": turned})
    assert other["moments_from"].startswith("the converged") and other["other_group"]["same"] is False
    assert other["other_group"]["forbidden"] != other["forbidden"]
    rows = dict(D.summary_rows(other, "(ħ/e) S/cm"))
    assert "not the same" in rows["symmetry check: other group"]
    assert other["mag_symprec_muB"] == D.MAG_SYMPREC == 0.05


def test_a_pt_antiferromagnets_leftover_ahc_is_not_flagged():
    """P·T forbids every AHC component, so there is no allowed scale: the absolute floor (10 S/cm) decides. EuMn2Bi2 O0
    / O1 / O3 leave up to 0.1 / 1.3 / 1.6 S/cm near E_F (7.5 over ±1.5 eV): reported, not flagged; 50 S/cm is."""
    s = _sym_o0()
    E = np.array([-0.1, 0.0, 0.1])
    small = np.array([[0.0, 0.0, 7.5], [0.0, 0.0, -0.012], [0.0, 0.0, 0.002]])
    c = D.check("ahc", small, E, s)
    assert c["allowed"] == [] and c["allowed_scale"] == 0 and not c["flagged"] and D.warning(c, "S/cm") is None
    assert c["max_forbidden"]["component"] == "σ_xy" and np.isclose(c["max_forbidden"]["value"], 7.5)
    assert "10" in c["flag_rule"]
    big = small.copy()
    big[1, 2] = 50.0
    assert D.check("ahc", big, E, s)["flagged"]


def _o0_like_ahc(E):
    """A P·T AHC shaped like EuMn2Bi2 O0's at aa04415 (σ_xy 0.4 at E_F, ~5.9 at the window's edge, −31 at −1.49 eV)."""
    return np.stack([np.zeros_like(E), np.zeros_like(E),
                     0.4 + 5.5 * np.minimum(E ** 2 / 0.25, 1.0) - 37.0 * np.exp(-((E + 1.49) / 0.006) ** 2)],
                    axis=1)


def test_the_warning_looks_at_the_window_only():
    """Sundeep's O0 run at aa04415: the whole-grid maximum of a P·T AHC (−31.4 S/cm at the grid's edge, −1.49 eV) is
    reported in a note, not a warning; within ±0.5 eV (5.9) it is below the floor."""
    s = _sym_o0()
    E = np.round(np.linspace(-1.5, 1.5, 301), 6)
    c = D.check("ahc", _o0_like_ahc(E), E, s, energies=[0.0, 0.16])
    assert c["checked"] and not c["flagged"] and D.warning(c, "S/cm") is None
    assert c["in_window"]["worst"] < 10 and c["window"]["points"] == 101 and c["window"]["energies_eV"] == [0.0, 0.16]
    assert c["note_outside"] and np.isclose(c["outside_window"]["efermi"], -1.49)
    assert c["outside_window"]["component"] == "σ_xy" and c["outside_window"]["value"] < -30
    n = D.note(c, "S/cm")
    assert n and "not a warning" in n and "σ_xy" in n
    assert np.isclose(c["max_forbidden"]["efermi"], -1.49)                 # the whole-grid maximum is still reported
    rows = dict(D.summary_rows(c, "S/cm"))
    assert "not flagged" in rows["symmetry check: window"] and "+0.16" in rows["symmetry check: window"]
    wide = D.check("ahc", _o0_like_ahc(E), E, s, window=1.5)                # the whole grid as the window: flagged
    assert wide["flagged"] and not wide["note_outside"]
    named = D.check("ahc", _o0_like_ahc(E), E, s, energies=[-1.49])         # a recipe check names that energy
    assert named["flagged"] and np.isclose(named["in_window"]["efermi"], -1.49)


def test_o2_like_artefacts_inside_the_window_stay_flagged():
    """EuMn2Bi2 O2 (m_x): σ^z_zz 138 at −0.31 and 169 at −0.44 eV (degen 1e-3) are inside ±0.5 eV: flagged."""
    g = {"operations": [(I3, False), (MX, False)], "n": 2, "primed": 0, "text": "m_x"}
    E = np.round(np.linspace(-1.5, 1.5, 301), 6)
    t = np.zeros((len(E), 3, 3, 3))
    t[:, 0, 1, 2] = 34.0                                                    # σ^z_xy, allowed
    t[:, 1, 0, 2] = -30.0
    zz = t[:, 2, 2, 2]
    zz[np.isclose(E, -0.31)], zz[np.isclose(E, -0.44)] = 138.0, -169.0
    c = D.check("shc", t, E, None, group=g, energies=[0.0, 0.16])
    assert c["flagged"] and c["in_window"]["component"] == "σ^z_zz" and np.isclose(c["in_window"]["efermi"], -0.44)
    assert "σ^z_zz" in D.warning(c, "(ħ/e) S/cm") and not c["note_outside"]
    zz[:] = 0.0
    zz[np.isclose(E, 1.11)] = 500.0                                          # only far from E_F: a note
    c = D.check("shc", t, E, None, group=g)
    assert not c["flagged"] and c["note_outside"] and c["outside_window"]["component"] == "σ^z_zz"


def test_a_recipe_adds_its_check_energies():
    """A WannierBerri AHC / SHC in a recipe: the energies its checks name join wb_symmetry_energies."""
    from prayoga_properties import recipe as R
    from prayoga_tb.textbook import haldane
    rec = {"format": R.FORMAT, "version": R.VERSION, "source": {"model": "haldane_model.json"},
           "calculations": [{"calculator": "geometric.ahc", "engine": "wannierberri",
                             "inputs": {"mesh": [6, 6, 1], "wb_symmetry_energies": [-0.3]},
                             "check": [{"quantity": "sigma", "at": {"efermi": 0.16}, "value": 1, "abs": 1,
                                        "source": "this test"},
                                       {"quantity": "sigma", "at": {"efermi": 0.0}, "value": 1, "abs": 1,
                                        "source": "this test"}]},
                            {"calculator": "geometric.ahc", "engine": "native", "inputs": {"mesh": [6, 6, 1]},
                             "check": [{"quantity": "sigma", "at": {"efermi": 0.0}, "value": 1, "abs": 1,
                                        "source": "this test"}]}]}
    issues = R.check_recipe(rec, model=haldane(t2=0.1, M=0.1), engine_check=lambda e: None)
    assert not [i for i in issues if i.level == "error"], issues
    norm = R.normalize(rec)
    wb, nat = norm["calculations"]
    assert wb["inputs"]["wb_symmetry_energies"] == [-0.3, 0.0, 0.16] and wb["inputs"]["wb_symmetry_window"] == 0.5
    assert "wb_symmetry_energies" not in nat["inputs"]                       # the native engine has no such check


# -- the runs on the Windows stack (opt-in: the result zips are not in the repository) ---------------------------------
O0_ZIP = os.environ.get("PRAYOGA_EUMN2BI2_O0_RESULT_ZIP")          # the O0 result zip (o0_aa04415.zip)
O2_SHC_ZIP = os.environ.get("PRAYOGA_EUMN2BI2_O2_SHC_ZIP")         # the O2 SHC result zip (o2_shc_48_1e-3.zip)


def _result(zpath, name):
    import zipfile
    with zipfile.ZipFile(zpath) as z:
        member = next(n for n in z.namelist() if n.endswith(name))
        return json.loads(z.read(member))


@pytest.mark.skipif(not (O0_ZIP and os.path.isfile(O0_ZIP)), reason="set PRAYOGA_EUMN2BI2_O0_RESULT_ZIP (o0_aa04415.zip)")
def test_eumn2bi2_o0_ahc_at_aa04415_is_not_flagged():
    """The stored curves of the O0 recipe run at aa04415 (flagged there: no window yet): judged again, not flagged
    (5.9 within ±0.5 eV), the grid's edge (−31.4 at −1.49 eV) a note; the SHC stays unflagged."""
    d = _result(O0_ZIP, "1_geometric_ahc.json")
    sc = d["data"]["symmetry_check"]
    j = D.judge(d["data"]["efermi"], sc["forbidden_max"], sc["residual"], sc["allowed_scale"], energies=[0.0, 0.16])
    assert not j["flagged"] and j["in_window"]["worst"] < 10 and j["note_outside"]
    assert np.isclose(j["outside_window"]["efermi"], -1.49) and j["outside_window"]["worst"] > 30
    s = _result(O0_ZIP, "2_geometric_shc.json")
    sc = s["data"]["symmetry_check"]
    j = D.judge(s["data"]["efermi"], sc["forbidden_max"], sc["residual"], sc["allowed_scale"], energies=[0.0, 0.16])
    assert not j["flagged"] and not j["note_outside"]


@pytest.mark.skipif(not (O2_SHC_ZIP and os.path.isfile(O2_SHC_ZIP)),
                    reason="set PRAYOGA_EUMN2BI2_O2_SHC_ZIP (o2_shc_48_1e-3.zip)")
def test_eumn2bi2_o2_shc_1e3_is_flagged():
    """The O2 SHC at degen 1e-3 (step 7 rerun, 48x48x12): m_x forbids σ^z_zz; 169 at −0.44 eV and 138 at −0.31 eV are
    inside the window: flagged, σ^z_zz named."""
    d = _result(O2_SHC_ZIP, "1_geometric_shc.json")
    E = np.asarray(d["data"]["efermi"], float)
    t = np.asarray(d["data"]["tensor"], float).reshape(len(E), 3, 3, 3)
    g = {"operations": [(I3, False), (MX, False)], "n": 2, "primed": 0, "text": "m_x"}
    c = D.check("shc", t, E, None, group=g, energies=[0.0, 0.16])
    assert c["flagged"] and c["in_window"]["component"] == "σ^z_zz"
    assert np.isclose(c["in_window"]["efermi"], -0.44, atol=0.006) and abs(c["in_window"]["value"]) > 160
    k = int(np.argmin(np.abs(E + 0.31)))
    assert abs(t[k, 2, 2, 2]) > 130


def test_no_structure_no_check():
    c = D.check("ahc", np.zeros((2, 3)), [0.0, 0.1], None)
    assert not c["checked"] and "not known" in c["why_not"]


def test_a_recipe_symmetry_check():
    """kind: symmetry is a bound (value 0, abs) on symmetry_check.*: over the grid, or at an energy."""
    from prayoga_properties import recipe as R
    good = {"quantity": "symmetry_check.forbidden_max_all", "value": 0, "abs": 10, "kind": "symmetry"}
    assert R.checks_of([good])[0]["kind"] == "symmetry"
    for bad in ({**good, "quantity": "sigma"}, {**good, "value": 1}, {k: v for k, v in good.items() if k != "abs"}):
        with pytest.raises(ValueError):
            R.checks_of([{**bad, **({"rel": 0.1} if "abs" not in bad else {})}])
    result = {"data": {"efermi": [-0.1, 0.0, 0.1], "symmetry_check": {"forbidden_max": [1.0, 2.0, 30.0],
                                                                     "forbidden_max_all": 30.0}}}
    assert not R.evaluate_check(good, result)["passed"]
    at = {**good, "quantity": "symmetry_check.forbidden_max", "at": {"efermi": 0.0}}
    r = R.evaluate_check(at, result)
    assert r["passed"] and r["got"] == 2.0


# -- end to end (the driver) -------------------------------------------------------------------------------------------
def _haldane_w90(tmp_path):
    from prayoga_tb.textbook import haldane
    m = haldane(t2=0.1, M=0.1)
    cache = str(tmp_path / "cache")
    shutil.copytree(CACHE, cache)
    sym = {"positions": np.asarray(m.frac_coords, float).tolist(), "elements": ["C", "C"], "labels": ["C", "C"],
           "magmom": [[0, 0, 0], [0, 0, 0]], "lattice": np.asarray(m.lattice, float).tolist()}
    return m, {"cache": cache, "seed": "toy", "efermi": 0.0, "symmetry": sym}


@needs_wb
def test_a_w90_ahc_that_breaks_its_structures_symmetry_is_flagged(tmp_path):
    """The Haldane model breaks the time reversal of its structure (two C atoms, no moments: the group has T, so no
    AHC is allowed): its ~190 S/cm AHC is reported as forbidden, with a warning; the data carry the per-energy values a
    recipe check reads."""
    import prayoga_properties as P
    m, w90 = _haldane_w90(tmp_path)
    r = P.run(m, "geometric.ahc", {"mesh": [12, 12, 1], "energies": {"min": -0.5, "max": 0.5, "n": 3},
                                   "smearing": 0, "refine": False, "wb_route": "w90", "component": "z"},
              engine="wannierberri", w90=w90)
    c = r["engine_info"]["symmetry_check"]
    assert r["engine_info"]["route"] == "w90" and c["checked"] and c["flagged"] and c["allowed"] == []
    assert "with T" in c["group"] and abs(c["max_forbidden"]["value"]) > 50
    assert any(w.startswith("Symmetry check:") for w in r["warnings"])
    assert any(k == "symmetry check: group" for k, _ in r["summary"])
    d = r["data"]["symmetry_check"]
    assert len(d["forbidden_max"]) == len(r["data"]["efermi"]) and d["forbidden_max_all"] == max(d["forbidden_max"])
    json.dumps(r["engine_info"])                                                 # plain data (stored as JSON)


@needs_wb
def test_the_tb_route_says_why_it_is_not_checked():
    import prayoga_properties as P
    from prayoga_tb.textbook import haldane
    r = P.run(haldane(t2=0.1, M=0.1), "geometric.ahc", {"mesh": [6, 6, 1], "energies": {"min": 0, "max": 0, "n": 1}},
              engine="wannierberri")
    c = r["engine_info"]["symmetry_check"]
    assert not c["checked"] and "tb route" in c["why_not"] and "symmetry_check" not in r["data"]


FE_W90 = os.environ.get("PRAYOGA_WB_FE_W90")


@needs_wb
@pytest.mark.skipif(not (FE_W90 and os.path.isfile(os.path.join(FE_W90, "Fe.chk"))),
                    reason="set PRAYOGA_WB_FE_W90 to WannierBerri's tests/data/Fe_Wannier90")
def test_bcc_fe_real_files(tmp_path):
    """bcc Fe from WannierBerri's test files (QE magnetisation −2.31 μB along z): the group is 4/mm'm' (16
    operations, 8 primed - the group WannierBerri's own tests impose, C4z, C2x·T and I), AHC σ_xy only. These Wannier
    functions come from a 3×3×3 k grid and break that symmetry strongly: unsymmetrised, σ_zx is −600 S/cm next to
    σ_xy 300-600 (24³-32³, kT 0.1 eV), which is why WannierBerri always symmetrises this system. The check flags it."""
    from prayoga_properties.engines import wbremote
    sys.path.insert(0, os.path.join(HERE, "fixtures", "wb_regression"))
    import make_wb_regression as M

    class K:
        D = 18
    sym = {"positions": [[0, 0, 0]], "elements": ["Fe"], "labels": ["Fe"], "magmom": [[0, 0, -2.3]]}
    with wbremote.session(K, route="w90", w90={"dir": FE_W90, "seed": "Fe", "efermi": M.FE_EFERMI,
                                                "cache": str(tmp_path / "c")}, matrices=["Ham", "AA"]) as s:
        lat = s.real_lattice
        a, _, _ = s.ahc([8, 8, 8], [-0.2, 0.0, 0.2])
    c = D.check("ahc", a, [-0.2, 0.0, 0.2], sym, lat)
    assert c["checked"] and c["allowed"] == ["σ_xy"] and c["operations"] == 16 and c["primed"] == 8
    assert c["flagged"] and c["max_forbidden"]["component"] in ("σ_yz", "σ_zx"), c
    assert "other_group" not in c
