# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Phase C0: the DFT step's optional files beyond the bands run - band data off the k-path (SKFitter's [dft.extra])
and the spin texture of bands.x (lsigma; [dft] spin) - through the web jobs, on the graphene + spin-orbit demo. The
spin files are written from the bands run's own energies (spin zero: graphene's bands are Kramers pairs), and the
off-path run is the bands run again (SKFitter's own test does the same: then its errors equal the path's)."""
import os

import numpy as np
import pytest

from conftest import ROOT, upload

DATA = os.path.join(ROOT, "examples", "skfitter", "graphene-soc")
FILES = {"qe_xml": "qe_bands.xml", "qe_bands_in": "qe_bands.in", "qe_scf": "qe_scf.out", "qe_projwfc": "qe_projwfc_up"}
pytestmark = pytest.mark.skipif(not all(os.path.isfile(os.path.join(DATA, f)) for f in FILES.values()),
                                reason="no graphene_soc_qe data")
CFG = {"orbital_config": {"C": ["s", "p"]}, "magnetic_orbitals": {}, "n_bands_below": 4, "n_bands_above": 1,
       "n_neighbors": 2, "symprec": 1e-3, "fit_eta": True, "fixed_eta": 2.5, "include_soc": True,
       "non_orthogonal": False, "tb_nelect": None}


def filband(k, values) -> str:
    """A bands.x filband (or lsigma) file: '&plot nbnd=, nks= /', then per k-point its coordinates and values."""
    nk, nb = values.shape
    lines = [f" &plot nbnd={nb:4d}, nks={nk:6d} /"]
    for i in range(nk):
        lines.append("           " + "".join(f"{c:10.6f}" for c in k[i]))
        row = values[i]
        for j in range(0, nb, 10):
            lines.append("".join(f"{v:9.3f}" for v in row[j:j + 10]))
    return "\n".join(lines) + "\n"


def spin_files(shift: float = 0.0) -> dict:
    """{name: bytes} of the spin texture of the graphene bands run (energies + shift eV; spin zero)."""
    from skfitter.workflow import get_skfitter
    d = get_skfitter().read_qe_xml(os.path.join(DATA, "qe_bands.xml"))
    E, k = np.asarray(d["eig_up"], float) + shift, np.asarray(d["kpoints_cart"], float)
    zero = np.zeros_like(E)
    out = {"bands.dat.gnu.dat": filband(k, E)}
    out.update({f"bands.dat.gnu.dat.{i}": filband(k, zero) for i in (1, 2, 3)})
    return {n: t.encode() for n, t in out.items()}


def submit(client, h, project, kind, params):
    r = client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params})
    return r.json() if r.status_code < 300 else {"status": "refused", "error": r.json().get("detail")}


def project_with(client, h, name, spin_shift=None, extra=False):
    project = client.post("/api/projects", headers=h, json={"product": "skfitter", "name": name}).json()["id"]
    ids = {}
    for role, fname in FILES.items():
        with open(os.path.join(DATA, fname), "rb") as fh:
            ids[role] = upload(client, h, project, name=fname, data=fh.read()).json()["id"]
    if spin_shift is not None:
        roles = ("qe_spin", "qe_spin_1", "qe_spin_2", "qe_spin_3")
        for role, (fname, data) in zip(roles, spin_files(spin_shift).items()):
            ids[role] = upload(client, h, project, name=fname, data=data).json()["id"]
    if extra:
        with open(os.path.join(DATA, "qe_bands.xml"), "rb") as fh:
            ids["extra_xml"] = upload(client, h, project, name="extra_bands.xml", data=fh.read()).json()["id"]
    return project, ids


def test_forms_list_the_optional_files(client, alice):
    files = {r["role"]: r for r in client.get("/api/skfitter/forms", headers=alice).json()["files"]["espresso"]}
    assert files["qe_xml"]["group"] == "" and files["qe_xml"]["required"]
    for role in ("qe_spin", "qe_spin_1", "qe_spin_2", "qe_spin_3"):
        assert files[role]["group"] == "spin" and not files[role]["required"]
    for role in ("extra_xml", "extra_bands_in", "extra_projwfc", "extra_spin", "extra_spin_3"):
        assert files[role]["group"] == "extra" and not files[role]["required"]
    assert files["qe_spin_1"]["name"] == "qe_spin.1" and "σx" in files["qe_spin_1"]["label"]


def test_incomplete_sets_are_refused():
    from prayoga_server.products import skfitter as K
    base = {"code": "espresso", "files": {"qe_xml": "a"}}
    with pytest.raises(ValueError, match="all four bands.x files"):
        K.normalize_dft({**base, "files": {"qe_xml": "a", "qe_spin": "b", "qe_spin_1": "c"}}, need_cache=False)
    with pytest.raises(ValueError, match="off the path needs all four"):
        K.normalize_dft({**base, "files": {"qe_xml": "a", "extra_xml": "x", "extra_spin": "b"}}, need_cache=False)
    with pytest.raises(ValueError, match="pw.x XML of the off-path"):
        K.normalize_dft({**base, "files": {"qe_xml": "a", "extra_projwfc": "p"}}, need_cache=False)


def test_cfg_keys_and_checks():
    from prayoga_server.products import skfitter as K
    cfg = K.normalize_cfg(dict(CFG, extra_kpoints={"weight": 2, "holdout": 0.25, "seed": 3}, spin_texture=True), ["C"])
    assert cfg["extra_kpoints"] == {"weight": 2.0, "holdout": 0.25, "seed": 3} and cfg["spin_texture"] is True
    assert "spin_texture" not in K.normalize_cfg(dict(CFG, spin_texture=False), ["C"])
    for bad, msg in (({"weight": -1}, "weight 0"), ({"holdout": 0.95}, "held-out share"), ({"w": 1}, "an object")):
        with pytest.raises(ValueError, match=msg):
            K.normalize_cfg(dict(CFG, extra_kpoints=bad), ["C"])
    dft = {"code": "espresso", "files": {"qe_xml": "a"}}
    with pytest.raises(ValueError, match="no off-path bands run"):
        K.check_side_data(dft, dict(CFG, extra_kpoints={"weight": 1.0}))
    with pytest.raises(ValueError, match="no spin texture files"):
        K.check_side_data(dft, dict(CFG, spin_texture=True))
    with pytest.raises(ValueError, match="scissor"):
        K.check_side_data({"code": "espresso", "files": {"qe_xml": "a", "extra_xml": "x"}},
                          dict(CFG, scissor=0.2, extra_kpoints={"weight": 1.0}))
    with pytest.raises(ValueError, match="scissor"):                     # no setting + the file: fitted (C0 rule)
        K.check_side_data({"code": "espresso", "files": {"qe_xml": "a", "extra_xml": "x"}}, dict(CFG, scissor=0.2))
    K.check_side_data({"code": "espresso", "files": {"qe_xml": "a", "extra_xml": "x"}},
                      dict(CFG, scissor=0.2, extra_kpoints=None))        # read, only checked
    with pytest.raises(ValueError, match="spin weight at 0"):
        K.check_spin_weight(CFG, {"spin_weight": 1.0})
    K.check_spin_weight(dict(CFG, spin_texture=True), {"spin_weight": 1.0})


def test_engine_cfg(tmp_path):
    from prayoga_server.products import skfitter as K
    assert K.engine_cfg(dict(CFG), str(tmp_path)) == CFG                 # no side files: SKFitter's cfg as before
    for name in ("extra_bands.xml", "extra_projwfc_up", "qe_spin"):
        (tmp_path / name).write_text("x")
    out = K.engine_cfg(dict(CFG, extra_kpoints={"weight": 2.0, "holdout": 0.5, "seed": 1}, spin_texture=True),
                       str(tmp_path))
    assert "extra_kpoints" not in out and "spin_texture" not in out
    assert out["extra_data"] == {"xml": str(tmp_path / "extra_bands.xml"), "weight": 2.0, "holdout": 0.5, "seed": 1,
                                 "projwfc": str(tmp_path / "extra_projwfc_up")}
    assert out["spin_data"] == {"code": "espresso", "path": str(tmp_path / "qe_spin")}
    assert "extra_data" not in K.engine_cfg(dict(CFG, extra_kpoints=None), str(tmp_path))   # null: checked, not fitted
    assert K._J().config_signature(out) == K._J().config_signature(CFG)  # saved fits still load


def test_set_ups_from_before_c3_keep_fitting_the_off_path_run(tmp_path):
    """C0 fitted the off-path run whenever its file was there. A set-up or saved fit from then without the
    extra_kpoints key (or with a weight above 0) is fitted as before - only an explicit null means "only checked"."""
    from prayoga_server.products import skfitter as K
    (tmp_path / "extra_bands.xml").write_text("x")
    old = K.engine_cfg(K.normalize_cfg(dict(CFG), ["C"]), str(tmp_path))
    assert old["extra_data"]["weight"] == 1.0 and old["extra_data"]["holdout"] == 0.0     # C0's defaults
    kept = K.engine_cfg(K.normalize_cfg(dict(CFG, extra_kpoints={"weight": 2.5, "holdout": 0.2, "seed": 4}), ["C"]),
                        str(tmp_path))
    assert (kept["extra_data"]["weight"], kept["extra_data"]["holdout"], kept["extra_data"]["seed"]) == (2.5, 0.2, 4)
    off = K.normalize_cfg(dict(CFG, extra_kpoints=None), ["C"])
    assert off["extra_kpoints"] is None and "extra_data" not in K.engine_cfg(off, str(tmp_path))
    assert "extra_kpoints" not in K.normalize_cfg(dict(CFG), ["C"])         # a missing key stays missing
    assert K.fits_off_path({}) and K.fits_off_path({"extra_kpoints": {"weight": 1}})
    assert not K.fits_off_path({"extra_kpoints": None})


def test_dft_step_reads_and_checks_the_side_files(client, alice):
    project, ids = project_with(client, alice, "graphene side data", spin_shift=0.0, extra=True)
    dft = submit(client, alice, project, "skfitter.dft", {"dft": {"code": "espresso", "files": ids}, "seed": "gr"})
    assert dft["status"] == "succeeded", dft
    res = dft["result"]
    nk, nb = res["meta"]["nk"], res["meta"]["nbands"]
    assert res["spin"]["kpoints"] == nk and res["spin"]["bands"] == nb and res["spin"]["pairs_share"] > 0.9
    assert res["extra"]["kpoints"] == nk and res["extra"]["bands"] == nb
    assert not any("off-path" in w for w in res["warnings"])

    # the model and a short fit with both: the off-path points (a quarter held out) and the spin texture weighted
    ref = {"dft": res["dft"], "elements": res["meta"]["elements"],
           "cfg": dict(CFG, extra_kpoints={"weight": 1.0, "holdout": 0.25, "seed": 0}, spin_texture=True)}
    model = submit(client, alice, project, "skfitter.model", ref)
    assert model["status"] == "succeeded", model
    opts = {"method": "ls", "n_starts": 1, "refine": False, "refine_max_nfev": 20, "seed": 0, "spin_weight": 0.5}
    fit = submit(client, alice, project, "skfitter.fit", dict(ref, opts=opts, initial={}, bounds={}, seed="gr"))
    assert fit["status"] == "succeeded", fit
    rx = fit["result"]["report_extra"]                              # C2: the report panel's off-path / spin parts
    assert set(rx["extra_kpoints"]) == {"fit", "holdout"}
    assert rx["extra_kpoints"]["holdout"]["n_k"] + rx["extra_kpoints"]["fit"]["n_k"] == nk
    assert rx["spin_texture"] == {}         # attached, but graphene's states are all Kramers pairs: none to compare
    text = client.get(f"/api/jobs/{fit['id']}", headers=alice).json().get("log") or ""
    assert "[dft.extra]" in text and "held out" in text and "[dft] spin" in text

    # the spin weight needs the spin texture switched on
    no_spin = dict(ref, cfg=dict(ref["cfg"], spin_texture=False))
    refused = submit(client, alice, project, "skfitter.fit", dict(no_spin, opts=opts, initial={}, bounds={}, seed="gr"))
    assert refused["status"] == "refused" and "spin weight at 0" in str(refused["error"])


def test_dft_step_refuses_a_spin_texture_of_another_run(client, alice):
    project, ids = project_with(client, alice, "graphene wrong spin", spin_shift=0.1)
    dft = submit(client, alice, project, "skfitter.dft", {"dft": {"code": "espresso", "files": ids}, "seed": "gr"})
    assert dft["status"] == "failed"
    assert "Spin texture" in dft["error"] and "differ from the bands run by up to 100 meV" in dft["error"]
