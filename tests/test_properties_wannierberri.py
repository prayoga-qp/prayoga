# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Properties (phase M3e): the WannierBerri engine of geometric.berry_curvature and geometric.ahc against native.

The model goes to WannierBerri as a Wannier90 _tb.dat (exact H(R); position operator diagonal at the orbital centres,
the native gauge), written by PRAYOGA and read by prayoga-wb, the separate program that runs WannierBerri (since step 6
of wannierberri-separate-process-plan.md the only way: PRAYOGA's in-process engine is gone). With the driver: the same
numbers as native on the same k-points (Haldane; bcc Fe with SOC). Without it: refusals and the registry status. The
driver's own rules (memory planning, caches, cancel, units) are tested in wbdriver/tests; the numbers recorded from the
in-process engine in tests/test_wb_regression.py.
"""
import os

import numpy as np
import pytest

import _paths

HAS_WB = _paths.has("wannierberri")             # the driver's environment (by default this interpreter's)
needs_wb = pytest.mark.skipif(not HAS_WB, reason="needs prayoga-wb with WannierBerri (pip install ./wbdriver)")
needs_irrep = pytest.mark.skipif(not _paths.has("irrep"), reason="needs irrep (the test extra; never in a release)")


@pytest.fixture
def P():
    import prayoga_properties
    from prayoga_properties import engines
    engines.status(refresh=True)
    yield prayoga_properties
    engines._STATUS.clear()


@pytest.fixture(scope="module")
def haldane():
    from prayoga_tb.textbook import haldane
    return haldane(t2=0.1, M=0.1)


# -- with WannierBerri ---------------------------------------------------------------------------------------------
@needs_wb
def test_ahc_matches_native(P, haldane):
    inp = {"mesh": [60, 60, 1], "energies": {"min": -1, "max": 0.5, "n": 4}, "refine": False, "smearing": 0}
    a = P.run(haldane, "geometric.ahc", inp)
    b = P.run(haldane, "geometric.ahc", inp, engine="wannierberri")
    assert b["engine"] == "wannierberri" and b["versions"]["wannierberri"]
    assert np.allclose(a["data"]["efermi"], b["data"]["efermi"])
    assert np.max(np.abs(np.subtract(a["data"]["sigma"], b["data"]["sigma"]))) < 1e-5     # S/cm, ~190 S/cm
    assert b["warnings"] == [] and any("WannierBerri" in n for n in b["notes"])
    assert b["cost_estimate"]["seconds"] >= 2.5 > a["cost_estimate"]["seconds"]     # its start-up is counted
    c = P.run(haldane, "geometric.ahc", {**inp, "smearing": 0.05, "refine": True}, engine="wannierberri")
    i = c["engine_info"]                                   # kT and the adaptive refinement now go to WannierBerri
    assert c["warnings"] == [] and i["kT"] == 0.05 and i["refinement"] == 3 and i["route"] == "tb"
    if str(i["version"]).startswith("26.") and i.get("driver"):    # the einsum path and the threads, in every result
        assert i["einsum"] == "numpy path" and i["threads"] >= 1
    d = P.run(haldane, "geometric.ahc", {**inp, "smearing": 0.05, "refine": True}, engine="native")
    assert np.max(np.abs(np.subtract(c["data"]["sigma"], d["data"]["sigma"]))) < 0.01 * 193     # two refinements


@needs_wb
@pytest.mark.parametrize("mode", ["path", "map"])
def test_berry_curvature_matches_native(P, haldane, mode):
    inp = {"mode": mode, "nk": 16, "dk": 0.02}
    a = P.run(haldane, "geometric.berry_curvature", inp)
    b = P.run(haldane, "geometric.berry_curvature", inp, engine="wannierberri")
    oa, ob = np.array(a["data"]["omega"]), np.array(b["data"]["omega"])
    assert oa.shape == ob.shape and np.max(np.abs(oa)) > 1.0
    assert np.max(np.abs(oa - ob)) < 1e-7 * np.max(np.abs(oa))
    assert [v["type"] for v in a["views"]] == [v["type"] for v in b["views"]]


@needs_wb
@pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")
def test_iron_with_soc(P):
    from test_properties_regression import _fitter, _model
    m = _model(_fitter("iron-magnetic", seed=2, include_soc=True))
    inp = {"mesh": [6, 6, 6], "energies": {"min": -1, "max": 1, "n": 11}, "smearing": 0, "refine": False}
    a = np.array(P.run(m, "geometric.ahc", inp)["data"]["sigma"])
    b = np.array(P.run(m, "geometric.ahc", inp, engine="wannierberri")["data"]["sigma"])
    assert np.max(np.abs(a)) > 1.0 and np.max(np.abs(a - b)) < 1e-6 * np.max(np.abs(a))
    a = P.run(m, "geometric.berry_curvature", {"dk": 0.08, "n_occupied": 8})["data"]["omega"]
    b = P.run(m, "geometric.berry_curvature", {"dk": 0.08, "n_occupied": 8}, engine="wannierberri")["data"]["omega"]
    assert np.max(np.abs(np.subtract(a, b))) < 1e-6 * np.max(np.abs(a))


@pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")
def test_non_orthogonal_model_is_sampled(tmp_path):
    from test_properties import GRAPHENE
    from prayoga_tb import SKModel
    from prayoga_properties.services.bloch import Kernel
    from prayoga_properties.engines import wannierberri as wbe
    d = SKModel.load(GRAPHENE).to_dict()
    d["settings"]["non_orthogonal"] = True
    d["params"].update({"s_pzpzp_0": 0.1, "s_pzpzs_0": 0.0, "eta_s_pzpzp": 2.5, "eta_s_pzpzs": 2.5})
    files = wbe.write_tb(Kernel(SKModel.from_dict(d)), str(tmp_path))
    assert files["mesh"] == [12, 12, 1] and files["error"] < 1e-6
    assert "12×12×1" in wbe.sampled_note(files)
    lines = open(files["tb"]).read().split("\n")
    assert int(lines[4]) == 2 and int(lines[5]) > 1                       # num_wann, nR


def test_written_model_is_exact(tmp_path, haldane):
    from prayoga_properties.services.bloch import Kernel
    from prayoga_properties.engines import wannierberri as wbe
    K = Kernel(haldane)
    files = wbe.write_tb(K, str(tmp_path))
    assert files["mesh"] is None and files["error"] == 0.0
    blocks, _ = wbe._hr_blocks(K)
    assert wbe.band_error(K, blocks) < 1e-12
    assert len((tmp_path / "model_centres.xyz").read_text().splitlines()) == 2 + K.D


# -- without it ------------------------------------------------------------------------------------------------------
def test_engine_refused_when_missing(P, haldane, monkeypatch, tmp_path):
    """prayoga-wb cannot be started (an interpreter without site-packages and an empty PRAYOGA_WB_PATH): the engine is
    refused, and the message says how to install it."""
    import venv
    from prayoga_properties import engines
    from prayoga_properties.engines import wbclient, wbremote
    monkeypatch.setattr(wbremote, "_STATUS", {})              # this test's statuses are not kept for the next ones
    venv.create(str(tmp_path / "bare"), with_pip=False, system_site_packages=False)
    exe = tmp_path / "bare" / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PRAYOGA_WB_PYTHON", str(exe))
    monkeypatch.setenv("PRAYOGA_WB_PATH", str(empty))
    monkeypatch.delenv("PYTHONPATH", raising=False)
    wbclient.shutdown()                           # a driver left running by earlier tests would answer the status
    expect = "prayoga-wb"
    st = engines.status(refresh=True)
    assert st["native"]["ok"] and not st["wannierberri"]["ok"]
    assert expect in P.registry()["engines"]["wannierberri"]["message"]
    assert "pip install ./wbdriver" in st["wannierberri"]["message"]
    with pytest.raises(ValueError, match=expect):
        P.run(haldane, "geometric.ahc", {"mesh": [4, 4, 1]}, engine="wannierberri")
    with pytest.raises(ValueError, match="not available"):
        P.run(haldane, "geometric.chern", {}, engine="wannierberri")
    desc = {c["id"]: c["engines"] for c in P.registry()["calculators"]}
    assert desc["geometric.ahc"] == ["native", "wannierberri", "postw90"] and desc["geometric.chern"] == ["native"]


def test_status_message_names_properties():
    """The driver's status speaks of SKFitter's shim ("SKFitter needs ..."): Properties' registry says Properties."""
    from prayoga_properties.engines import wbremote
    st = wbremote._properties_message({"ok": False, "version": "1.4", "flavour": None,
                                       "message": "SKFitter needs WannierBerri 1.5 or later."})
    assert st["message"] == "Properties needs WannierBerri 1.5 or later."


@needs_wb
def test_sessions_in_threads_leave_the_working_directory_alone(P, haldane, tmp_path, monkeypatch):
    """An eager worker runs jobs in threads: two WannierBerri runs at once must not chdir (it is process-wide) and
    write nothing into the working directory."""
    import os
    import threading
    monkeypatch.chdir(tmp_path)
    inp = {"mesh": [12, 12, 1], "energies": {"min": 0, "max": 0, "n": 1}, "smearing": 0, "refine": False}
    out, errors = [], []

    def go():
        try:
            out.append(P.run(haldane, "geometric.ahc", inp, engine="wannierberri")["data"]["sigma"][0])
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
    threads = [threading.Thread(target=go) for _ in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors and len(out) == 3 and max(out) - min(out) < 1e-9
    assert os.getcwd() == str(tmp_path) and os.listdir(tmp_path) == []


# -- routes, spin current, SHC and spin Berry curvature (WannierBerri routes tb / w90) --------------------------------
def _spinor_model_with_offsite_spin():
    """Kane-Mele with off-site σ(R) blocks (as a Wannier model's spin matrices have): the tb route must take σ(R) at
    every R, not only the on-site Pauli matrices."""
    from prayoga_tb import textbook as T
    from prayoga_tb.model import TBModel
    km = T.kane_mele(lam_so=0.1, lam_v=0.05)
    rng = np.random.default_rng(1)
    pauli = np.stack([np.array([[0, 1], [1, 0]], complex), np.array([[0, -1j], [1j, 0]]),
                      np.diag([1.0, -1.0]).astype(complex)])
    spin = {(i, i, (0, 0, 0)): pauli for i in range(2)}
    for key in list(km._hop)[:4]:
        spin[key] = 0.05 * (rng.normal(size=(3, 2, 2)) + 1j * rng.normal(size=(3, 2, 2)))
    return TBModel(lattice=km.lattice, species=km.species, frac_coords=km.frac_coords,
                   site_orbitals=[km.orbital_labels(i) for i in range(2)], onsite=[km.onsite(i) for i in range(2)],
                   hoppings=dict(km._hop), spinful=True, soc=True, kind="wannier", matrices={"spin": spin})


def test_route_choice_and_spin_current_rules():
    from prayoga_properties.engines import wannierberri as wbe
    assert wbe.choose_route("auto", None) [0] == "tb" and "did not keep" in wbe.choose_route("auto", None)[1]
    assert wbe.choose_route("tb", {"zip": "x"}) == ("tb", None)
    assert wbe.choose_route("auto", {"zip": "x", "spin": True}, spin=True) == ("w90", None)
    route, why = wbe.choose_route("auto", {"zip": "x", "spin": False}, spin=True)
    assert route == "tb" and ".spn" in why and "tight-binding approximation" in why
    route, why = wbe.choose_route("auto", {"zip": "x", "unusable": "the model carries modifiers"})
    assert route == "tb" and "modifiers" in why
    with pytest.raises(ValueError, match="route w90"):
        wbe.choose_route("w90", None)
    assert wbe.spin_current_type("auto", "tb", None) == "simple"
    with pytest.raises(ValueError, match="needs the w90 route"):
        wbe.spin_current_type("qiao", "tb", None)
    assert wbe.spin_current_type("auto", "w90", {"ryoo": True}) == "ryoo"
    assert wbe.spin_current_type("auto", "w90", {"ryoo": False}) == "qiao"
    assert wbe.spin_current_type("qiao", "w90", {"ryoo": True}) == "qiao"        # like for like with postw90
    with pytest.raises(ValueError, match="norm-conserving"):
        wbe.spin_current_type("ryoo", "w90", {"ryoo": False})


def test_fermi_smoothing_of_a_staircase():
    """σ(μ, T) = ∫ σ_0(E) (−df/dE)(E − μ) dE for a T = 0 staircase σ_0 equals Σ_n f(E_n − μ) Ω_n."""
    from prayoga_properties.engines import wannierberri as wbe
    from prayoga_properties.services.occupation import fermi
    rng = np.random.default_rng(0)
    En, Om = rng.uniform(-1, 1, 300), rng.normal(size=300)
    mu, kT = np.linspace(-0.5, 0.5, 7), 0.05
    fine = wbe.fine_grid(mu, kT)
    assert np.diff(fine).max() <= kT / 100 + 1e-12 and fine[0] <= mu[0] - 10 * kT
    stair = np.array([Om[En <= e].sum() for e in fine])
    exact = np.array([(fermi(En, m, kT) * Om).sum() for m in mu])
    got = wbe.fermi_smooth(fine, stair, kT, mu)
    assert np.abs(got - exact).max() < 2e-3 * np.abs(Om).sum() / 30
    assert np.allclose(wbe.fermi_smooth(mu, exact, 0.0, mu), exact)            # kT = 0: values as they are
    with pytest.raises(ValueError, match="points"):
        wbe.fine_grid(np.array([-5.0, 5.0]), 1e-5)


@needs_wb
def test_shc_tb_route_equals_native(P):
    """WannierBerri's tb route (the model's σ(R) at all R as SS_R, simple spin current) gives native's σ^s_αβ: exactly
    at kT = 0 (spin x and z, so the off-site σ(R) count), within 2e-4 of the value at kT > 0 (the T = 0 sum on a fine
    grid convolved with −df/dE)."""
    m = _spinor_model_with_offsite_spin()
    base = {"mesh": [24, 24, 1], "energies": {"min": -0.3, "max": 0.3, "n": 2}, "refine": False}
    for spin in ("x", "z"):
        r = P.run(m, "geometric.shc", {**base, "spin": spin, "smearing": 0, "wb_compare": "native"},
                  engine="wannierberri")
        nat = np.array(r["views"][0]["series"][1]["values"])
        assert "native" in r["views"][0]["series"][1]["name"]
        assert np.allclose(r["data"]["sigma"], nat, rtol=1e-9, atol=1e-9), (spin, r["data"]["sigma"], nat)
    info = r["engine_info"]
    assert info["route"] == "tb" and info["spin_current"] == "simple" and info["kT"] == 0
    assert info["compare"]["with"] == "native"
    assert info["compare"]["max_abs_diff"] < 1e-8 * max(1.0, np.abs(r["data"]["sigma"]).max())
    assert any("σ(R) at all R" in n for n in r["notes"])
    assert np.asarray(r["data"]["tensor"]).shape == (3, 3, 3, 3)
    r = P.run(m, "geometric.shc", {**base, "smearing": 0.05, "wb_compare": "native"}, engine="wannierberri")
    assert r["engine_info"]["compare"]["max_abs_diff"] < 2e-4 * np.abs(r["data"]["sigma"]).max()
    assert "-df/dE" in r["engine_info"]["kT_method"]


@needs_wb
def test_spin_berry_tb_route_equals_native(P):
    m = _spinor_model_with_offsite_spin()
    for spin in ("x", "z"):
        r = P.run(m, "geometric.spin_berry", {"spin": spin, "dk": 0.05, "wb_compare": "native"}, engine="wannierberri")
        assert r["engine"] == "wannierberri" and r["engine_info"]["route"] == "tb"
        assert r["engine_info"]["compare"]["max_abs_diff"] < 1e-7 * max(1.0, np.abs(r["data"]["total"]).max())
    with pytest.raises(ValueError, match="needs the w90 route"):
        P.run(m, "geometric.spin_berry", {"spin_current": "ryoo"}, engine="wannierberri")
    with pytest.raises(ValueError, match="postw90 files"):
        P.run(m, "geometric.shc", {"wb_route": "w90", "mesh": [8, 8, 1]}, engine="wannierberri")
    with pytest.raises(ValueError, match="Fermi-energy scan only"):
        P.run(m, "geometric.shc", {"mode": "temperature", "mesh": [8, 8, 1]}, engine="wannierberri")


@needs_wb
def test_w90_route_falls_back_with_the_reason(P):
    """A run whose files are not the model's own (or without .spn for SHC): tb, with a warning naming the
    approximation."""
    m = _spinor_model_with_offsite_spin()
    r = P.run(m, "geometric.shc", {"mesh": [12, 12, 1], "energies": {"min": 0, "max": 0, "n": 1}, "refine": False},
              engine="wannierberri", w90={"zip": "nowhere.zip", "seed": "x", "spin": True,
                                         "unusable": "the project's model is not the Wannier run's own model"})
    assert r["engine_info"]["route"] == "tb"
    assert any("tight-binding approximation" in w and "not the Wannier run's own" in w for w in r["warnings"])


O0_MODEL = os.environ.get("PRAYOGA_EUMN2BI2_O0_MODEL")


@needs_wb
@pytest.mark.skipif(not (O0_MODEL and os.path.isfile(O0_MODEL)),
                    reason="set PRAYOGA_EUMN2BI2_O0_MODEL to the EuMn2Bi2 O0 Wannier model (<seed>_model.json)")
def test_eumn2bi2_o0_shc_tb_route_equals_native(P):
    """Real data: σ^z_xy of the EuMn2Bi2 O0 Wannier model (72 spinor functions, its σ(R) from the .spn) from
    WannierBerri's tb route equals native on a small mesh, with the degeneracy threshold the P·T pairs need."""
    from prayoga_tb import load_model
    m = load_model(O0_MODEL)
    r = P.run(m, "geometric.shc", {"mesh": [6, 6, 3], "energies": {"min": -0.2, "max": 0.2, "n": 4}, "smearing": 0,
                                   "refine": False, "degen_thresh": 0.01, "wb_route": "tb", "wb_compare": "native"},
              engine="wannierberri")
    i = r["engine_info"]
    assert i["route"] == "tb" and i["degen_thresh"] == 0.01
    assert i["compare"]["max_abs_diff"] < 1e-6 * max(1.0, np.abs(r["data"]["sigma"]).max()), i["compare"]


# -- symmetrisation: projections by element, the Wannier90 order, the magnetic group ---------------------------------
def _eumn2bi2_qe(mn1_atoms=(2, 3)):
    """EuMn2Bi2 as in the paper's QE recipe (10 atoms; Eu A-type and Mn Néel along z, labels Eu1/Eu2, Mn1/Mn2).
    mn1_atoms: which of the four Mn sites carry the label Mn1 (O3 puts it on the 3rd and 6th atoms)."""
    t, h = 2.0 / 3.0, 1.0 / 3.0
    sites = [("Eu1", 0, 0, 0.99975862), ("Eu2", 0, 0, 0.50024131), ("Mn", t, h, 0.18952713), ("Mn", t, h, 0.689739),
             ("Mn", h, t, 0.31047265), ("Mn", h, t, 0.81026135), ("Bi", t, h, 0.37425304), ("Bi", t, h, 0.87424988),
             ("Bi", h, t, 0.12574678), ("Bi", h, t, 0.62575009)]
    atoms = [[("Mn1" if i in mn1_atoms else "Mn2") if s[0] == "Mn" else s[0], *s[1:]] for i, s in enumerate(sites)]
    sp = {"Eu1": {"pseudo": "Eu.upf", "starting_magnetization": 0.8, "angle1": 0},
          "Eu2": {"pseudo": "Eu.upf", "starting_magnetization": 0.8, "angle1": 180},
          "Mn1": {"pseudo": "Mn.upf", "starting_magnetization": 0.6, "angle1": 0},
          "Mn2": {"pseudo": "Mn.upf", "starting_magnetization": 0.6, "angle1": 180}, "Bi": {"pseudo": "Bi.upf"}}
    return {"format": "prayog-qe-recipe", "version": 1, "spin": "soc", "species": sp,
            "structure": {"lattice": {"ibrav": 0, "vectors": [[4.8021625, 0, 0], [-2.40108125, 4.158794718100989, 0],
                                                               [0, 0, 15.83736709]]},
                          "positions": "crystal", "atoms": atoms}}


EUMN2BI2_LINES = ["Eu1:d;f", "Eu2:f;d", "Mn1:s;d", "Mn2:s;d", "Bi:s;p"]


def test_expert_projections_go_by_element_in_wannier90_order():
    from prayoga_properties.engines import wannierberri as wbe
    s = wbe.symmetry_from_recipes({"projections": {"expert": EUMN2BI2_LINES}}, _eumn2bi2_qe())
    assert "unusable" not in s, s
    assert s["proj"] == ["Eu:d;f", "Mn:s;d", "Bi:s;p"]          # "f;d" in the order Wannier90 uses (by l)
    assert s["atom_name"] == ["Eu", "Eu", "Mn", "Mn", "Mn", "Mn", "Bi", "Bi", "Bi", "Bi"]
    assert s["labels"][:2] == ["Eu1", "Eu2"] and s["magmom"][1] == [0.0, 0.0, -0.8] and s["soc"]
    assert s["num_wann"] == 2 * (2 * 12 + 4 * 6 + 4 * 4) and s["order"] is None    # O0: already element-grouped
    # O3: Mn1 on the 3rd and 6th atoms - Wannier90 puts them first; the functions are reordered for WannierBerri
    s3 = wbe.symmetry_from_recipes({"projections": {"expert": EUMN2BI2_LINES}}, _eumn2bi2_qe((2, 5)))
    eu, mn = 2 * 12, 12                                           # spinor functions per Eu (d f), per Mn (s d)
    w90_mn = [2, 5, 3, 4]                                         # Wannier90's Mn order: Mn1 lines, then Mn2
    start = {a: 2 * eu + k * mn for k, a in enumerate(w90_mn)}
    assert s3["order"][2 * eu:2 * eu + 4 * mn] == [j for a in (2, 3, 4, 5) for j in range(start[a], start[a] + mn)]
    assert sorted(s3["order"]) == list(range(s3["num_wann"]))
    # projections by element (no expert lines) on labelled atoms
    s = wbe.symmetry_from_recipes({"projections": {"Eu": ["d", "f"], "Mn": ["s", "d"], "Bi": ["s", "p"]}}, _eumn2bi2_qe())
    assert s["proj"] == ["Eu:d;f", "Mn:s;d", "Bi:s;p"] and s["order"] is None


@pytest.mark.parametrize("lines, why", [
    (["Eu1:d;f", "Eu2:d", "Mn1:s;d", "Mn2:s;d", "Bi:s;p"], "different orbitals"),
    (["Eu1:d;f", "Eu2:d;f", "Mn1:s;d", "Bi:s;p"], "not every Mn atom"),
    (["Eu1:d;f:z=1,0,0", "Eu2:d;f", "Mn1:s;d", "Mn2:s;d", "Bi:s;p"], "rotated local axes"),
    (["f=0,0,0:s", "Eu1:d;f"], "by its position"),
    (["Eu1:l=2", "Eu2:d;f"], "l= / mr="),
])
def test_projections_that_cannot_be_symmetrised_say_why(lines, why):
    from prayoga_properties.engines import wannierberri as wbe
    s = wbe.symmetry_from_recipes({"projections": {"expert": lines}}, _eumn2bi2_qe())
    assert why in s["unusable"]


@needs_irrep
def test_eumn2bi2_group_by_element_has_PT_by_label_not():
    """Element names with the moments: the group of the magnetic structure, with P·T (12 operations). With the labels
    as atom names no operation may exchange Eu1 and Eu2, so inversion and P·T are lost (6 operations)."""
    from prayoga_properties.engines import wannierberri as wbe
    s = wbe.symmetry_from_recipes({"projections": {"expert": EUMN2BI2_LINES}}, _eumn2bi2_qe())
    lat = np.array(_eumn2bi2_qe()["structure"]["lattice"]["vectors"])
    g = wbe.describe_group(s, lat)
    assert g["PT"] and not g["P"] and g["operations"] == 12, g
    by_label = wbe.describe_group({**s, "atom_name": s["labels"]}, lat)
    assert not by_label["PT"] and by_label["operations"] == 6


@pytest.fixture
def symmetrisation_on(monkeypatch):
    """The symmetrisation switch on (engines/wb_symmetry.py): PRAYOGA v1.0 ships it off (irrep's licence); the code
    behind it stays tested so that it can come back by setting the switch."""
    from prayoga_properties.engines import wb_symmetry
    monkeypatch.setattr(wb_symmetry, "AVAILABLE", True)         # the driver's own switch stays off: it refuses


def _faked_w90_session(K, sym):
    """A tb-route session on the driver presented as a w90 one with ``sym`` as the run's symmetry (no postw90 files
    needed)."""
    from prayoga_properties.engines import wbremote
    s = wbremote.RemoteSession(K, spin=True)
    s.route, s.w90 = "w90", {"symmetry": sym}
    return s


@needs_wb
def test_symmetrisation_switch(monkeypatch):
    """v1.0 (switch off): auto runs unsymmetrised and the note says why (irrep's licence); "on" is refused with the
    reason; off stays off; a tb route says tb route. PRAYOGA's switch on: the request goes to the driver, whose own
    switch is off - it refuses, and the result stands unsymmetrised with the driver's reason."""
    from prayoga_properties.engines import wb_symmetry
    from prayoga_properties.geometric.wb_inputs import WB_INPUTS
    from prayoga_properties.services.bloch import Kernel
    assert wb_symmetry.AVAILABLE is False                          # shipped off
    m = _spinor_model_with_offsite_spin()
    K = Kernel(m)
    sym = {"proj": ["C:pz"], "atom_name": ["C", "C"], "positions": np.asarray(m.frac_coords).tolist(),
           "magmom": [[0, 0, 0.0], [0, 0, 0.0]], "soc": True, "spinor": True, "num_wann": 4}
    with _faked_w90_session(K, sym) as s:
        info = s.symmetrise("auto")
    assert not info["symmetrised"] and "irrep" in info["note"] and "GPL-2.0-only" in info["note"], info
    with _faked_w90_session(K, sym) as s:
        assert s.symmetrise("off")["note"] == "symmetrisation off"
    from prayoga_properties.engines import wbremote
    with wbremote.RemoteSession(K, spin=True) as s:
        assert s.symmetrise("auto")["note"] == "not symmetrised (tb route)"
    with pytest.raises(ValueError, match="irrep"):
        WB_INPUTS["wb_symmetrize"].check("on", "wb_symmetrize")
    assert WB_INPUTS["wb_symmetrize"].check("auto", "wb_symmetrize") == "auto"   # old recipes still load
    assert "not in this version" in dict(WB_INPUTS["wb_compare"].options)["symmetry"]
    monkeypatch.setattr(wb_symmetry, "AVAILABLE", True)
    with _faked_w90_session(K, sym) as s:
        info = s.symmetrise("auto")
    assert not info["symmetrised"] and "not symmetrised" in info["note"] and "irrep" in info["note"], info
    assert WB_INPUTS["wb_symmetrize"].check("on", "wb_symmetrize") == "auto"


def test_symmetrize_on_is_refused_in_a_recipe(P):
    """A Properties recipe or API call with wb_symmetrize: on is refused with the reason (not a bare "one of")."""
    from prayoga_properties import recipe as R
    rec = {"format": "prayoga-properties-recipe", "version": 1, "source": {"textbook": {"name": "haldane"}},
           "calculations": [{"calculator": "geometric.ahc", "engine": "wannierberri",
                             "inputs": {"wb_symmetrize": "on"}}]}
    with pytest.raises(Exception, match="irrep"):
        R.normalize(rec)


SCF_NONCOLLINEAR = """
     iteration #  1
 ==============================================================================
     atom number    1 relative position :    0.0000   0.0000   0.0000
     charge :    14.404049  (integrated on a sphere of radius 0.413)
     magnetization :          0.100000   -0.000000    1.900000
     magnetization/charge:   -0.000000   -0.000000    0.155989
 ==============================================================================
     atom number    1 relative position :    0.0000   0.0000   0.0000
     charge :    14.404049  (integrated on a sphere of radius 0.413)
     magnetization :         -0.000000   -0.000000    2.246869
     magnetization/charge:   -0.000000   -0.000000    0.155989
     polar coord.: r, theta, phi [deg] :     2.246869    0.000000  360.000000
     atom number    2 relative position :    0.5000   0.5000   0.5000
     charge :    14.404049  (integrated on a sphere of radius 0.413)
     magnetization :          1.100000    0.000000   -1.900000
"""
SCF_COLLINEAR = """
     Magnetic moment per site  (integrated on atomic sphere of radius R)
     atom   1 (R=0.290)  charge= 13.6000  magn=  4.5800  constr=    0.0000
     atom   2 (R=0.290)  charge= 13.6000  magn= -4.5900  constr=    0.0000
     atom   3 (R=0.290)  charge= 13.6000  magn=  0.0100  constr=    0.0000
"""


def test_final_moments_and_their_check_against_the_starting_ones():
    from prayoga_properties.engines import wannierberri as wbe
    nc = wbe.final_moments(SCF_NONCOLLINEAR, 2)                 # the last block of each atom
    assert nc == [[-0.0, -0.0, 2.2469], [1.1, 0.0, -1.9]]
    assert wbe.final_moments(SCF_COLLINEAR, 3) == [[0, 0, 4.58], [0, 0, -4.59], [0, 0, 0.01]]
    assert wbe.final_moments("no spin here", 2) is None
    ok = wbe.moment_check([[0, 0, 0.5], [0, 0, -0.5]], [[0, 0, 4.58], [0, 0, -4.59]])
    assert ok["warning"] is None and ok["max_angle_deg"] == 0.0
    c = wbe.moment_check([[0, 0, 0.5], [0, 0, -0.5]], nc)       # atom 2 turned by 30°
    assert c["moved"] == [1] and abs(c["angles_deg"][1] - 30.07) < 0.1 and "atom(s) 2 (30°)" in c["warning"]
    flip = wbe.moment_check([[0, 0, 0.5], [0, 0, 0]], [[0, 0, -4.5], [0, 0, 2.0]])     # reversed; one appeared
    assert flip["moved"] == [0] and flip["appeared"] == [1] and "not set at the start" in flip["warning"]
    small = wbe.moment_check([[0, 0, 0.5]], [[0.05, 0, 0]])       # below MOMENT_MIN: no direction to check
    assert small["angles_deg"] == [None] and small["warning"] is None


@needs_wb
def test_symmetrisation_records_the_moment_check(symmetrisation_on):
    """With PRAYOGA's switch on, the moment check is made and recorded before the request goes to the driver (which
    refuses while its own switch is off)."""
    from prayoga_properties.services.bloch import Kernel
    m = _spinor_model_with_offsite_spin()
    sym = {"proj": ["C:pz"], "atom_name": ["C", "C"], "positions": np.asarray(m.frac_coords).tolist(),
           "magmom": [[0, 0, 0.0], [0, 0, 0.0]], "soc": True, "spinor": True, "num_wann": 4,
           "final_moments": [[0, 0, 1.0], [0, 0, 0.0]]}
    with _faked_w90_session(Kernel(m), sym) as s:
        info = s.apply_symmetry(sym)
    assert info["moments"]["appeared"] == [0] and info["moments"]["warning"] and not info["symmetrised"]
    with _faked_w90_session(Kernel(m), sym) as s:
        info = s.apply_symmetry({k: v for k, v in sym.items() if k != "final_moments"})
    assert "starting ones are assumed" in info["moments"]["note"]
