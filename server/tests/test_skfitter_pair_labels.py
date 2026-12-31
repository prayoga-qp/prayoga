# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Phase B, audit bugs 2-4: since SKFitter 1.0rc5 the hopping integrals are counted per ELEMENT PAIR
(v_<El1>_<o1>-<El2>_<o2>_<integral>_<n>, each pair with its own shells and its own d0 = its shortest bond). The
lattice views label bonds by pair shell; a per-shell model started from a decay-law fit evaluates each pair's decay
law at that pair's shells (SKFitter's shell_start_from_decay, through /skfitter/paramfile); parameter sets give their
start values and coverage on these names.

hBN (examples/skfitter/hbn-valley) has three pairs with different first shells: B-N 1.446 Å, B-B and N-N 2.504 Å."""

import numpy as np
import pytest


OPTS = {"method": "ls", "n_starts": 1, "refine_max_nfev": 20, "seed": 0}


def submit(client, h, project, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params}).json()


def open_example(client, h, example_id):
    p = client.post(f"/api/examples/{example_id}/open", headers=h).json()
    mem = p["settings"]["skfitter"]
    dft = submit(client, h, p["id"], "skfitter.dft", {"dft": {"code": mem["code"], "files": mem["files"]}, "seed": mem["seed"]})
    assert dft["status"] == "succeeded", dft
    return p, mem, dft


def parse(key):
    from skfitter.core import parse_integral_key
    return parse_integral_key(key)


@pytest.fixture
def hbn(client, alice):
    p, mem, dft = open_example(client, alice, "hbn-valley")
    cfg = dict(mem["cfg"], n_neighbors=5)          # B-B and N-N get a second shell (4.337 Å)
    ref = {"dft": dft["result"]["dft"], "elements": ["B", "N"]}
    return {"p": p, "dft": dft, "cfg": cfg, "ref": ref}


def test_neighbour_view_labels_bonds_by_pair_shell(client, alice, hbn):
    nv = client.post("/api/skfitter/neighbours", headers=alice, json={"job_id": hbn["dft"]["id"], "cfg": hbn["cfg"]}).json()
    assert nv["pair_d0"]["B-N"] == pytest.approx(1.446, abs=2e-3)
    assert nv["pair_d0"]["B-B"] == pytest.approx(2.504, abs=2e-3)
    assert nv["pair_d0"]["N-N"] == pytest.approx(2.504, abs=2e-3)
    bb = [b for b in nv["bonds"] if b["pair"] == "B-B"]
    near, far = [b for b in bb if b["dist"] < 3], [b for b in bb if b["dist"] > 3]
    assert near and all(b["pair_shell"] == 0 and b["shell"] == 2 for b in near)    # global shell 2, its pair's first
    assert far and all(b["pair_shell"] == 1 for b in far)
    bn2 = [b for b in nv["bonds"] if b["pair"] == "B-N" and b["shell"] == 3]
    assert bn2 and all(b["pair_shell"] == 1 for b in bn2)
    for b in nv["bonds"]:                                   # the integrals a bond brings in are of its own pair
        assert b["integrals"] and all(parse(it["key"])["pair"] == b["pair"] for it in b["integrals"])
        assert nv["pair_shells"][b["pair"]][b["pair_shell"]] == pytest.approx(b["dist"], abs=2e-3)
    labels = {it["label"] for b in nv["bonds"] for it in b["integrals"]}
    assert {"B pz–N pz π", "B pz–B pz π", "N pz–N pz π"} <= labels


def test_shell_starts_from_a_decay_fit_use_each_pairs_d0(client, alice, hbn, tmp_path):
    """Bug 2: a per-shell model started from a decay-law fit ("Starting values from a saved fit") gets its per-shell
    integrals from SKFitter's shell_start_from_decay through /skfitter/paramfile, and gives exactly the decay-law
    model's bands (every hBN bond lies on its pair's shell): each pair's own d0 is used. The cell's single d0
    (1.446 Å) would scale the B-B and N-N integrals by (1.446 / 2.504)^η."""
    import shutil

    import skfitter.workflow as J
    from prayoga_server import examples as EX
    p, ref = hbn["p"], hbn["ref"]
    decay_cfg = dict(hbn["cfg"], hopping_mode="decay")
    shell_cfg = dict(hbn["cfg"], hopping_mode="shell")
    fit = submit(client, alice, p["id"], "skfitter.fit", dict(ref, cfg=decay_cfg, opts=OPTS, initial={}, bounds={}, seed="d"))
    assert fit["status"] == "succeeded", fit
    saved = fit["result"]["params"]
    model = submit(client, alice, p["id"], "skfitter.model", dict(ref, cfg=shell_cfg))
    assert model["status"] == "succeeded", model
    env, keys = model["result"]["env"], model["result"]["param_keys"]
    assert env["hopping_mode"] == "shell" and set(env["pair_shells"]) == {"B-B", "B-N", "N-N"}
    pf = client.post("/api/skfitter/paramfile", headers=alice,
                     json={"file_id": fit["result"]["files"]["d_fit.json"], "model_job_id": model["id"]}).json()
    assert pf["ok"] and pf["shell_filled"] > 0, pf
    starts = pf["params"]
    assert set(keys) <= set(starts), sorted(set(keys) - set(starts))       # every per-shell integral has a start
    assert starts["v_B_pz-B_pz_ppp_0"] == pytest.approx(saved["v_B_pz-B_pz_ppp_0"])   # shell 0: the fit's V0 itself
    for pair, key in (("B-N", "B_pz-N_pz_ppp"), ("B-B", "B_pz-B_pz_ppp"), ("N-N", "N_pz-N_pz_ppp")):
        r = env["pair_shells"][pair]                      # each pair: its own shells, d0 = r[0]
        assert len(r) >= 2, (pair, r)
        assert starts[f"v_{key}_1"] == pytest.approx(saved[f"v_{key}_0"] * (r[0] / r[1]) ** saved[f"eta_{key}"])
    # without the model: the file as it is (no per-shell values)
    bare = client.post("/api/skfitter/paramfile", headers=alice, json={"file_id": fit["result"]["files"]["d_fit.json"]}).json()
    assert "shell_filled" not in bare and "v_B_pz-B_pz_ppp_1" not in bare["params"]
    # the per-shell model with these starts has the decay model's bands
    proj = tmp_path / "hbn"
    proj.mkdir()
    ex = EX.get_example("hbn-valley")
    names = J.PROJECT_FILES[ex["code"]]
    for role, path in EX.file_paths(ex).items():
        shutil.copyfile(path, proj / names[role])
    src = J.project_sources(str(proj), ex["code"])
    with J.captured(lambda *a: None):
        J.prepare_project(str(proj), ex["code"], {k: v for k, v in src.items() if k != "code"}, lambda *a: None,
                          lambda *a: None)
        fd = J.build_fitter(decay_cfg, str(proj))
        fs = J.build_fitter(shell_cfg, str(proj))
    e_decay = fd._compute_tb_bands(fd._param_vec_to_dict(np.array([saved[k] for k in fd._get_param_keys()])))
    e_shell = fs._compute_tb_bands(fs._param_vec_to_dict(np.array([starts[k] for k in fs._get_param_keys()], float)))
    assert np.max(np.abs(np.asarray(e_shell) - np.asarray(e_decay))) < 1e-8
    # the global-d0 rule of the old web code would not
    wrong = dict(starts)
    for k in starts:
        q = parse(k)
        if q and q["shell"] and q["pair"] != "B-N":
            eta = saved[f"eta_{q['btype']}" if q["pre"] == "v" else f"eta_s_{q['btype']}"]
            wrong[k] = starts[k] * (env["d0"] / env["pair_shells"][q["pair"]][0]) ** eta
    e_wrong = fs._compute_tb_bands(fs._param_vec_to_dict(np.array([wrong[k] for k in fs._get_param_keys()], float)))
    assert np.max(np.abs(np.asarray(e_wrong) - np.asarray(e_decay))) > 1e-3


def test_parameter_sets_cover_the_pair_names(client, alice, hbn):
    """Bug 4: start values and coverage on the element-pair names; /paramsets (with the model) and /startvalues give
    the same coverage, and a set that has B and N covers most of the hBN model."""
    model = submit(client, alice, hbn["p"]["id"], "skfitter.model", dict(hbn["ref"], cfg=hbn["cfg"]))
    assert model["status"] == "succeeded", model
    keys = model["result"]["param_keys"]
    lst = client.get(f"/api/skfitter/paramsets?elements=B,N&model_job_id={model['id']}", headers=alice).json()
    by = {s["id"]: s for s in lst}
    for set_id in ("dftb-matsci", "dftb-3ob", "harrison", "nist"):
        if set_id not in by:
            continue
        mc = by[set_id]["model_coverage"]
        sv = client.post("/api/skfitter/startvalues", headers=alice,
                         json={"model_job_id": model["id"], "set_id": set_id}).json()
        assert sv["model_coverage"] == mc, set_id
        assert mc["total"] > 0 and set(sv["initial"]) <= set(keys)
        assert {k for k, v in sv["source"].items() if v == "set"} <= set(keys)
        if by[set_id]["coverage"]["missing"] == [] and set_id != "nist":
            assert mc["percent"] >= 50, (set_id, mc)
            taken = [k for k, v in sv["source"].items() if v == "set" and parse(k)]
            assert {parse(k)["pair"] for k in taken} == {"B-B", "B-N", "N-N"}, (set_id, taken)
    assert client.get("/api/skfitter/paramsets?elements=B&model_job_id=nope", headers=alice).status_code == 404
