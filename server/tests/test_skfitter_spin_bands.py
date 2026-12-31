# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Phase C5: the fit's bands resolved by spin (spin_bands in the fit / load result) - (a) a collinear magnet (MnTe
altermagnet): the model's states sorted by <σz> against the DFT up and down bands (SKFitter's workflow.spin_bands); (b) a spin-orbit model with the DFT
spin texture (fixtures/skfitter_mos2_soc: MoS2 with SOC, bands.x lsigma): <σ> of the model's and the DFT's states,
null where the spin is not defined (degenerate states)."""
import os

import numpy as np
import pytest

from conftest import upload

HERE = os.path.dirname(os.path.abspath(__file__))
MOS2 = os.path.join(HERE, "fixtures", "skfitter_mos2_soc")
FILES = {"qe_xml": "qe_bands.xml", "qe_bands_in": "qe_bands.in", "qe_scf": "qe_scf.out", "qe_spin": "qe_spin",
         "qe_spin_1": "qe_spin.1", "qe_spin_2": "qe_spin.2", "qe_spin_3": "qe_spin.3"}
MOS2_CFG = {"orbital_config": {"Mo": ["dz2", "d_e2", "d_e1"], "S": ["pxy", "pz"]}, "magnetic_orbitals": {},
            "n_bands_below": 4, "n_bands_above": 2, "n_neighbors": 3, "symprec": 1e-3, "fit_eta": False,
            "fixed_eta": 2.5, "include_soc": True, "non_orthogonal": False, "tb_nelect": None}
OPTS = {"method": "ls", "n_starts": 1, "refine_max_nfev": 150, "seed": 0}


def submit(client, h, project, kind, params):
    r = client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params})
    assert r.status_code < 300, r.text
    return r.json()


def arr(a):
    return np.array([[np.nan if v is None else v for v in row] for row in a], float)


def test_collinear_magnet_up_and_down(client, alice):
    p = client.post("/api/examples/MnTe-altermagnet/open", headers=alice).json()
    mem = p["settings"]["skfitter"]
    dft = submit(client, alice, p["id"], "skfitter.dft", {"dft": {"code": mem["code"], "files": mem["files"]}, "seed": "m"})
    assert dft["status"] == "succeeded", dft
    ref = {"dft": dft["result"]["dft"], "elements": dft["result"]["meta"]["elements"], "cfg": mem["cfg"]}
    fit = submit(client, alice, p["id"], "skfitter.fit", dict(ref, opts=OPTS, initial={}, bounds={}, seed="m"))
    assert fit["status"] == "succeeded", fit
    sb = fit["result"]["spin_bands"]
    assert sb["kind"] == "collinear"
    nk = len(fit["result"]["x"])
    for key in ("dft_up", "dft_down", "tb_up", "tb_down"):
        assert sb[key] and all(len(b) == nk for b in sb[key]), key
    # SKFitter's workflow.spin_bands (1.1.4; WORKAROUND S8 gone): the model's states sorted by the sign of <σz>, each
    # spin's bands in energy order, within 0.5 eV of the fitted window - every fitted state is among them
    up, dn = arr(sb["tb_up"]), arr(sb["tb_down"])
    assert np.isfinite(up).all() and np.isfinite(dn).all() and len(up) and len(dn)
    e_tb = arr(fit["result"]["e_tb"])
    both = np.concatenate([up, dn])
    for k in range(nk):
        assert all(np.min(np.abs(both[:, k] - e)) < 2e-4 for e in e_tb[:, k]), k
    # "use saved parameters" gives the same view
    load = submit(client, alice, p["id"], "skfitter.load", dict(ref, param_file=fit["result"]["param_file"], seed="m"))
    assert load["status"] == "succeeded", load
    assert load["result"]["spin_bands"]["tb_up"] == sb["tb_up"]
    from test_skfitter_web import figure_names                      # the Spin card's plot as a figure too
    assert figure_names(client, alice, fit["result"]) == ["m_1_fit_vs_dft", "m_2_fit_progress",
                                                          "m_3_spin_resolved_bands"]


@pytest.fixture
def mos2(client, alice):
    project = client.post("/api/projects", headers=alice, json={"product": "skfitter", "name": "MoS2 SOC"}).json()["id"]
    ids = {}
    for role, name in FILES.items():
        with open(os.path.join(MOS2, name), "rb") as fh:
            ids[role] = upload(client, alice, project, name=name, data=fh.read()).json()["id"]
    dft = submit(client, alice, project, "skfitter.dft", {"dft": {"code": "espresso", "files": ids}, "seed": "mos2"})
    assert dft["status"] == "succeeded", dft
    return project, dft["result"]


def test_the_fixture_has_spins_outside_pairs(client, alice, mos2):
    _, res = mos2
    assert res["meta"]["soc"] and res["spin"]["kpoints"] == res["meta"]["nk"] == 41
    assert 0.3 < res["spin"]["pairs_share"] < 0.6 and res["spin"]["max_norm_near_fermi"] > 0.9


@pytest.mark.slow       # long (whole examples): slow.yml, not the fast checks
def test_spin_texture_of_model_and_dft(client, alice, mos2):
    project, res = mos2
    ref = {"dft": res["dft"], "elements": res["meta"]["elements"], "cfg": dict(MOS2_CFG, spin_texture=True)}
    fit = submit(client, alice, project, "skfitter.fit", dict(ref, opts=dict(OPTS, spin_weight=0.5), initial={}, bounds={},
                                                              seed="mos2"))
    assert fit["status"] == "succeeded", fit
    sb = fit["result"]["spin_bands"]
    assert sb["kind"] == "texture" and len(sb["tb_s"]) == len(sb["dft_s"]) == 3
    nb, nk = len(fit["result"]["e_tb"]), len(fit["result"]["x"])
    assert len(sb["tb_e"]) == len(sb["dft_e"]) == nb and all(len(b) == nk for b in sb["tb_e"])
    dz, tz = arr(sb["dft_s"][2]), arr(sb["tb_s"][2])
    assert np.isfinite(dz).any() and np.nanmax(np.abs(dz)) > 0.9     # the split valence bands at K: σz ±1
    assert np.isnan(dz).any()                                        # degenerate pairs: no defined spin
    assert np.nanmax(np.abs(tz)) <= 1.0 + 1e-6 and np.isfinite(tz).any()
    rx = fit["result"]["report_extra"]["spin_texture"]
    assert "path" in rx and rx["path"]["n_states"] > 0                # compared in the fit report too
    from test_skfitter_web import figure_names, figure_text
    assert figure_names(client, alice, fit["result"]) == ["mos2_1_fit_vs_dft", "mos2_2_fit_progress",
                                                          "mos2_3_spin_texture_model_sz", "mos2_4_spin_texture_dft_sz"]
    assert "of the DFT states" in figure_text(client, alice, fit["result"], "mos2/mos2_4_spin_texture_dft_sz.svg")

