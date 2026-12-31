# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""A fit made without site classes (or with the global exchange) used with a model whose classes come from the moments
(SKFitter 1.1.1 site_classes = 'magnetic', exchange = 'class'): "Use saved parameters" and "Starting values from a
saved fit" fill the per-class parameters with SKFitter's own SKFitter.class_start (a split class takes its
structural class's on-site energies and Δ, a per-class Δ the global one), so the class model starts from exactly the
bands of the fit it came from.

MnTe (examples/skfitter/MnTe-altermagnet) with the moments of a ferrimagnet (Mn 4.5 / -3.5 μB): the two Mn, one
structural class, split into two magnetic classes."""
import pytest

SMALL = {"method": "ls", "n_starts": 1, "refine_max_nfev": 5, "seed": 0}


def submit(client, h, project, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params}).json()


@pytest.fixture
def mnte(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    p = client.post("/api/examples/MnTe-altermagnet/open", headers=alice).json()
    mem = p["settings"]["skfitter"]
    dft = submit(client, alice, p["id"], "skfitter.dft", {"dft": {"code": mem["code"], "files": mem["files"]},
                                                           "seed": mem["seed"]})
    assert dft["status"] == "succeeded", dft
    sites = [s["symbol"] for s in dft["result"]["meta"]["sites"]]
    first = sites.index("Mn")
    moments = [(4.5 if i == first else -3.5) if s == "Mn" else 0.0 for i, s in enumerate(sites)]
    ref = {"dft": dft["result"]["dft"], "elements": ["Mn", "Te"]}
    # the moment-blind fit: structural classes, one global Δ (a short fit: only the transfer is tested)
    fit = submit(client, alice, p["id"], "skfitter.fit", dict(ref, cfg=mem["cfg"], opts=SMALL, initial={}, bounds={}, seed="mb"))
    assert fit["status"] == "succeeded", fit
    return {"p": p, "mem": mem, "dft": dft, "ref": ref, "moments": moments, "fit": fit["result"], "h": alice}


def _classes(model_result, element):
    """{structural class: [magnetic classes]} of an element (SKFitter's site class table)."""
    out = {}
    for row in model_result["info"]["site_classes"]:
        if row["element"] == element:
            out.setdefault(row["structure_class"], []).append(row["class"])
    return out


@pytest.mark.parametrize("exchange", ["class", "global"])
def test_use_saved_parameters_fills_the_classes(client, mnte, exchange):
    c, h, p, ref = client, mnte["h"], mnte["p"], mnte["ref"]
    cfg = dict(mnte["mem"]["cfg"], site_classes="magnetic", exchange=exchange, site_moments=mnte["moments"])
    model = submit(c, h, p["id"], "skfitter.model", dict(ref, cfg=cfg))
    assert model["status"] == "succeeded", model
    mn = _classes(model["result"], "Mn")
    (struct, cls), = mn.items()
    assert len(cls) == 2 and struct in cls                        # the two Mn: one structural class split in two
    saved = mnte["fit"]["params"]
    load = submit(c, h, p["id"], "skfitter.load", dict(ref, cfg=cfg, param_file=mnte["fit"]["files"]["mb_fit.json"],
                                                        seed="mb"))
    assert load["status"] == "succeeded", (load.get("error"), load.get("log", "")[-1500:])
    r = load["result"]
    assert r["class_start"]["filled"] > 0 and r["class_start"]["file"] == "mb_classes_fit.json"
    assert "SKFitter class_start" in load["log"]
    # the same bands as the moment-blind fit
    assert r["rmse_meV"] == pytest.approx(mnte["fit"]["rmse_meV"], rel=1e-6)
    got = r["params"]
    split = [x for x in cls if x != struct][0]
    for orb in mnte["mem"]["cfg"]["orbital_config"]["Mn"]:     # split-class on-site: the structural class's values
        assert got[f"e_orbit{split}_Mn_{orb}"] == pytest.approx(saved[f"e_orbit{struct}_Mn_{orb}"], abs=1e-12)
        assert got[f"e_orbit{struct}_Mn_{orb}"] == pytest.approx(saved[f"e_orbit{struct}_Mn_{orb}"], abs=1e-12)
    if exchange == "class":                                    # Δ per class: both from the global Δ
        for n in cls:
            assert got[f"delta_spin_orbit{n}_Mn_d"] == pytest.approx(saved["delta_spin_Mn_d"], abs=1e-12)
        assert "delta_spin_Mn_d" not in got
    else:
        assert got["delta_spin_Mn_d"] == pytest.approx(saved["delta_spin_Mn_d"], abs=1e-12)
    # the class model's own file: it loads directly (no class_start), and the export uses it
    again = submit(c, h, p["id"], "skfitter.load", dict(ref, cfg=cfg, param_file=r["param_file"], seed="mbc"))
    assert again["status"] == "succeeded" and "class_start" not in again["result"], again.get("error")
    assert again["result"]["rmse_meV"] == pytest.approx(r["rmse_meV"], rel=1e-9)
    exp = submit(c, h, p["id"], "skfitter.export", dict(ref, cfg=cfg, param_file=r["param_file"], seed="mbc", kmesh=[4, 4, 4]))
    assert exp["status"] == "succeeded", exp.get("error")


def test_starting_values_from_the_saved_fit_fill_the_classes(client, mnte):
    c, h, p, ref = client, mnte["h"], mnte["p"], mnte["ref"]
    cfg = dict(mnte["mem"]["cfg"], site_classes="magnetic", exchange="class", site_moments=mnte["moments"])
    model = submit(c, h, p["id"], "skfitter.model", dict(ref, cfg=cfg))
    assert model["status"] == "succeeded", model
    keys = model["result"]["param_keys"]
    fid = mnte["fit"]["files"]["mb_fit.json"]
    bare = c.post("/api/skfitter/paramfile", headers=h, json={"file_id": fid}).json()
    assert bare["ok"] and "class_filled" not in bare                     # without the model: the file as it is
    pf = c.post("/api/skfitter/paramfile", headers=h, json={"file_id": fid, "model_job_id": model["id"]}).json()
    assert pf["ok"] and pf["class_filled"] > 0, pf
    assert set(keys) <= set(pf["params"]), sorted(set(keys) - set(pf["params"]))     # every parameter has a start
    saved = mnte["fit"]["params"]
    (struct, cls), = _classes(model["result"], "Mn").items()
    split = [x for x in cls if x != struct][0]
    assert pf["params"][f"e_orbit{split}_Mn_d"] == pytest.approx(saved[f"e_orbit{struct}_Mn_d"])
    for n in cls:
        assert pf["params"][f"delta_spin_orbit{n}_Mn_d"] == pytest.approx(saved["delta_spin_Mn_d"])
    # a fit started from these values starts at the moment-blind fit's bands (one evaluation, no step taken)
    fit = submit(c, h, p["id"], "skfitter.fit", dict(ref, cfg=cfg, opts={"method": "ls", "n_starts": 1, "refine": False,
                                                                       "refine_max_nfev": 1, "seed": 0},
                                                     initial={k: pf["params"][k] for k in keys},
                                                     bounds={k: model["result"]["bounds"][k] for k in keys}, seed="cs"))
    assert fit["status"] == "succeeded", fit
    assert fit["result"]["rmse_meV"] <= mnte["fit"]["rmse_meV"] * (1 + 1e-6)


def test_a_fit_of_another_model_is_still_refused(client, mnte):
    """class_start fills classes only: a fit with other settings (here 2 shells instead of 3) is refused as before."""
    c, h, p, ref = client, mnte["h"], mnte["p"], mnte["ref"]
    other = submit(c, h, p["id"], "skfitter.fit", dict(ref, cfg=dict(mnte["mem"]["cfg"], n_neighbors=2), opts=SMALL,
                                                        initial={}, bounds={}, seed="n2"))
    assert other["status"] == "succeeded", other
    cfg = dict(mnte["mem"]["cfg"], site_classes="magnetic", exchange="class", site_moments=mnte["moments"])
    r = c.post("/api/jobs", headers=h, json={"kind": "skfitter.load", "project_id": p["id"], "params": dict(
        ref, cfg=cfg, param_file=other["result"]["files"]["n2_fit.json"], seed="n2")}).json()
    assert r["status"] == "failed" and "different settings" in (r.get("error") or ""), r.get("error")
