# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Phase B part 2: the set-up and optimiser options of SKFitter 1.1 / 1.1.1 in the web - spin-orbit coupling per
family or symmetry subshell (soc_orbitals), extra (non-atomic) basis sites (extra_sites), magnetic site classes and
exchange per class (site_classes, exchange, moment_tol, site_moments), gap weighting, overlap floor and tolerance.
normalize_cfg / check_fit_options pass them through checked and refuse unknown keys by name."""
import pytest

from prayoga_server.entitlements import builtin_plan_values, effective_limits
from prayoga_server.products import skfitter as K

ADV = effective_limits(builtin_plan_values("advanced"))
SMALL = {"method": "ls", "n_starts": 1, "refine_max_nfev": 3, "seed": 0}


def submit(client, h, project, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params}).json()


def open_example(client, h, example_id):
    p = client.post(f"/api/examples/{example_id}/open", headers=h).json()
    mem = p["settings"]["skfitter"]
    dft = submit(client, h, p["id"], "skfitter.dft", {"dft": {"code": mem["code"], "files": mem["files"]}, "seed": mem["seed"]})
    assert dft["status"] == "succeeded", dft
    return p, mem, dft


@pytest.fixture
def adv(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    return alice


BASE = {"orbital_config": {"Mo": ["dz2", "d_e2", "d_e1"], "S": ["pxy", "pz"]}, "magnetic_orbitals": {}, "n_bands_below": 4,
        "n_bands_above": 2, "n_neighbors": 3, "symprec": 1e-3, "fit_eta": False, "fixed_eta": 2.5, "include_soc": True,
        "non_orthogonal": False}


# -- normalize_cfg ------------------------------------------------------------------------------------------------
def test_unknown_setup_keys_are_refused_by_name(env):
    with pytest.raises(ValueError, match="unknown set-up option.*bogus"):
        K.normalize_cfg(dict(BASE, bogus=1), ["Mo", "S"])
    out = K.normalize_cfg(BASE, ["Mo", "S"])                  # the defaults: no new key appears (old signatures stay)
    assert not {"soc_orbitals", "extra_sites", "site_classes", "exchange", "moment_tol", "site_moments"} & set(out)


def test_soc_orbitals_are_checked_against_the_orbitals(env):
    out = K.normalize_cfg(dict(BASE, soc_orbitals={"Mo": ["d_e2", "d_e1"], "S": ["p"]}), ["Mo", "S"])
    assert out["soc_orbitals"] == {"Mo": ["d_e2", "d_e1"], "S": ["p"]}
    assert "soc_orbitals" not in K.normalize_cfg(dict(BASE, soc_orbitals={"Mo": []}), ["Mo", "S"])
    for bad, msg in (({"Mo": ["f"]}, "no f orbitals"), ({"Mo": ["d_t2g"]}, "not one of its orbital groups"),
                     ({"S": ["s"]}, "only p, d and f"), ({"Fe": ["d"]}, "not in the model"), (["d"], "an object")):
        with pytest.raises(ValueError, match=msg):
            K.normalize_cfg(dict(BASE, soc_orbitals=bad), ["Mo", "S"])
    with pytest.raises(ValueError, match="spin-orbit coupling is off"):
        K.normalize_cfg(dict(BASE, include_soc=False, soc_orbitals={"Mo": ["d_e1"]}), ["Mo", "S"])


def test_extra_sites(env):
    cfg = dict(BASE, include_soc=False, orbital_config={**BASE["orbital_config"], "X": ["s"]},
               extra_sites={"X": [[0, 0, 0.5]]})
    out = K.normalize_cfg(cfg, ["Mo", "S"])
    assert out["extra_sites"] == {"X": [[0.0, 0.0, 0.5]]} and out["orbital_config"]["X"] == ["s"]
    meta = {"sites": [{"symbol": "Mo"}, {"symbol": "S"}, {"symbol": "S"}], "magnetic": False}
    assert K.model_dim(meta, out) == K.model_dim(meta, K.normalize_cfg(BASE | {"include_soc": False}, ["Mo", "S"])) + 1
    for bad, msg in (({"S": [[0, 0, 0]]}, "element of the DFT cell|must not be an element"),
                     ({"X": [[0, 0]]}, "three numbers"), ({"X": [[0, 0, 9]]}, "between -2 and 2"), ([[0, 0, 0]], "an object")):
        with pytest.raises(ValueError, match=msg):
            K.normalize_cfg(dict(cfg, extra_sites=bad), ["Mo", "S"])
    with pytest.raises(ValueError, match="choose their orbitals"):
        K.normalize_cfg(dict(cfg, orbital_config={**cfg["orbital_config"], "X": []}), ["Mo", "S"])
    with pytest.raises(ValueError, match="orbital_config must list"):          # orbitals for a site that is not there
        K.normalize_cfg(dict(cfg, extra_sites={}), ["Mo", "S"])


def test_site_classes_and_exchange(env):
    out = K.normalize_cfg(dict(BASE, site_classes="magnetic", exchange="class", moment_tol=0.2, site_moments=[1, -1, 0]),
                          ["Mo", "S"], 3)
    assert (out["site_classes"], out["exchange"], out["moment_tol"], out["site_moments"]) == ("magnetic", "class", 0.2,
                                                                                               [1.0, -1.0, 0.0])
    plain = K.normalize_cfg(dict(BASE, site_classes="structure", exchange="global", moment_tol=0.05), ["Mo", "S"])
    assert not {"site_classes", "exchange", "moment_tol"} & set(plain)            # defaults are not stored
    assert K.normalize_cfg(dict(BASE, exchange="class"), ["Mo", "S"])["exchange"] == "class"   # per structural class
    for bad, msg in (({"site_classes": "spin"}, "site_classes must be"), ({"exchange": "site"}, "exchange must be"),
                     ({"site_classes": "magnetic", "moment_tol": 0}, "moment tolerance"),
                     ({"site_classes": "magnetic", "moment_tol": "x"}, "must be a number"),
                     ({"site_moments": [1, 2, 3]}, "only with magnetic site classes"),
                     ({"site_classes": "magnetic", "site_moments": [1, 2]}, "2 given, the DFT cell has 3"),
                     ({"site_classes": "magnetic", "site_moments": ["a", 1, 2]}, "one number")):
        with pytest.raises(ValueError, match=msg):
            K.normalize_cfg(dict(BASE, **bad), ["Mo", "S"], 3)


# -- check_fit_options --------------------------------------------------------------------------------------------
def test_fit_options(env):
    o = K.check_fit_options({"gap_weight": "5", "gap_scale": 0.05, "gap_window": 0.5, "gap_min": 0.005, "gap_max": 0.5,
                             "tolerance": "1e-12", "overlap_floor": "0.02"}, ADV)
    assert o["gap_weight"] == 5.0 and o["tolerance"] == 1e-12 and o["overlap_floor"] == 0.02
    assert K.check_fit_options({"overlap_floor": ""}, ADV)["overlap_floor"] is None     # SKFitter's default 0.05
    assert K.check_fit_options({"overlap_floor": 0}, ADV)["overlap_floor"] == 0.0        # off
    for bad, msg in (({"workers": 4}, "unknown fit option.*workers"), ({"gap_weight": -1}, "gap weight"),
                     ({"gap_weight": 1, "gap_min": 0.5, "gap_max": 0.1}, "smallest gap"),
                     ({"gap_weight": 1, "gap_scale": 0}, "scale"), ({"spin_weight": 1, "spin_window": 0}, "spin weighting"),
                     ({"tolerance": 1}, "tolerance"), ({"overlap_floor": 1.5}, "overlap floor"), ({"overlap_floor": -0.1}, "overlap floor"),
                     ({"gap_weight": "x"}, "must be numbers"), ({"gap_weight": float("nan")}, "finite")):
        with pytest.raises(ValueError, match=msg):
            K.check_fit_options(bad, ADV)


def test_forms_list_the_model_options(client, alice):
    f = client.get("/api/skfitter/forms", headers=alice).json()
    assert f["model_options"]["site_classes"]["values"] == ["structure", "magnetic"]
    assert f["model_options"]["exchange"]["default"] == "global"
    assert "gap_weight" in f["fit_options"]


# -- the options in the jobs --------------------------------------------------------------------------------------
def test_soc_per_subshell_in_the_model(client, adv):
    p, mem, dft = open_example(client, adv, "mos2-TMDC-2D")
    ref = {"dft": dft["result"]["dft"], "elements": ["Mo", "S"]}
    base = submit(client, adv, p["id"], "skfitter.model", dict(ref, cfg=mem["cfg"]))
    sub = submit(client, adv, p["id"], "skfitter.model", dict(ref, cfg=dict(mem["cfg"], soc_orbitals={"Mo": ["d_e2", "d_e1"]})))
    assert base["status"] == sub["status"] == "succeeded", (base, sub)
    lam = lambda m: sorted(k for k in m["result"]["param_keys"] if k.startswith("lambda_"))   # noqa: E731
    assert lam(base) == ["lambda_Mo_d", "lambda_S_p"]
    got = lam(sub)                     # blocks with a listed subshell get their own λ; S is not listed: no λ
    assert {"lambda_Mo_d_e1", "lambda_Mo_d_e2", "lambda_Mo_d_e1_d_e2"} <= set(got), got
    assert "lambda_Mo_d" not in got and not any(k.startswith("lambda_S") for k in got)
    assert sub["result"]["cfg"]["soc_orbitals"] == {"Mo": ["d_e2", "d_e1"]}


def test_extra_site_in_the_model_and_fit(client, adv):
    p, mem, dft = open_example(client, adv, "hbn-valley")
    cfg = dict(mem["cfg"], non_orthogonal=False, orbital_config={**mem["cfg"]["orbital_config"], "X": ["pz"]},
               extra_sites={"X": [[0.0, 0.0, 0.0]]})
    ref = {"dft": dft["result"]["dft"], "elements": ["B", "N"], "cfg": cfg}
    m = submit(client, adv, p["id"], "skfitter.model", ref)
    assert m["status"] == "succeeded", m
    keys = m["result"]["param_keys"]
    assert m["result"]["info"]["base_dim"] == 3
    assert any("_X_" in k for k in keys) and any(k.startswith("v_") and "X_pz" in k for k in keys), keys
    fit = submit(client, adv, p["id"], "skfitter.fit", dict(ref, opts=SMALL, initial={}, bounds={}, seed="x"))
    assert fit["status"] == "succeeded", fit
    assert fit["result"]["cfg"]["extra_sites"] == {"X": [[0.0, 0.0, 0.0]]}


def test_magnetic_classes_and_exchange_per_class(client, adv):
    """MnTe (altermagnet): the two Mn are related by an operation times time reversal - one magnetic class; with
    site moments of a ferrimagnet they split. Exchange per class: delta_spin_orbit<n>_Mn_d, and a start value written
    for the global delta_spin_Mn_d (the illustrative project's) fills every class."""
    p, mem, dft = open_example(client, adv, "MnTe-altermagnet")
    sites = [s["symbol"] for s in dft["result"]["meta"]["sites"]]
    ref = {"dft": dft["result"]["dft"], "elements": ["Mn", "Te"]}
    cfg = dict(mem["cfg"], site_classes="magnetic", exchange="class")
    m = submit(client, adv, p["id"], "skfitter.model", dict(ref, cfg=cfg))
    assert m["status"] == "succeeded", m
    r = m["result"]
    assert r["info"]["exchange"] == "class" and r["info"]["site_classes"] and r["site_class_lines"]
    mn = [row for row in r["info"]["site_classes"] if row.get("element") == "Mn"]
    assert len(mn) == 1, r["info"]["site_classes"]                                   # up and down Mn: one class
    cls = r["exchange_classes"]["delta_spin_Mn_d"]
    assert cls and all(k.startswith("delta_spin_orbit") and k in r["param_keys"] for k in cls)
    # a ferrimagnet: two Mn moments of different size -> two classes, two Δ
    moments = [4.5 if s == "Mn" and i == sites.index("Mn") else (-3.5 if s == "Mn" else 0.0) for i, s in enumerate(sites)]
    fm = submit(client, adv, p["id"], "skfitter.model", dict(ref, cfg=dict(cfg, site_moments=moments)))
    assert fm["status"] == "succeeded", fm
    assert len(fm["result"]["exchange_classes"]["delta_spin_Mn_d"]) == 2
    # the fit takes the global start value for every class
    fit = submit(client, adv, p["id"], "skfitter.fit", dict(ref, cfg=dict(cfg, site_moments=moments), opts=SMALL,
                                                             initial={"delta_spin_Mn_d": 3.25},
                                                             bounds={"delta_spin_Mn_d": [3.0, 3.5]}, seed="m"))
    assert fit["status"] == "succeeded", fit
    rows = {row["key"]: row for row in fit["result"]["rows"]}
    for k in fm["result"]["exchange_classes"]["delta_spin_Mn_d"]:
        assert rows[k]["initial"] == pytest.approx(3.25) and (rows[k]["lo"], rows[k]["hi"]) == (3.0, 3.5)
    # parameters on the lattice: Δ per class
    pm = client.post("/api/skfitter/parammap", headers=adv, json={"job_id": dft["id"], "fit_job_id": fit["id"]}).json()
    keys = {e["key"] for s in pm["sites"] for e in s["exchange"]}
    assert keys == set(fm["result"]["exchange_classes"]["delta_spin_Mn_d"]), pm["sites"]


def test_fit_with_gap_weight_overlap_floor_and_tolerance(client, adv):
    p, mem, dft = open_example(client, adv, "graphene-basic")
    ref = {"dft": dft["result"]["dft"], "elements": ["C"], "cfg": mem["cfg"]}                # non-orthogonal
    opts = dict(SMALL, gap_weight=5, overlap_floor=0.05, tolerance=1e-8)
    fit = submit(client, adv, p["id"], "skfitter.fit", dict(ref, opts=opts, initial={}, bounds={}, seed="g"))
    assert fit["status"] == "succeeded", fit
    assert fit["result"]["opts"]["gap_weight"] == 5 and fit["result"]["opts"]["overlap_floor"] == 0.05
    bad = client.post("/api/jobs", headers=adv, json={"kind": "skfitter.fit", "project_id": p["id"], "params": dict(
        ref, opts=dict(SMALL, spin_weight=1), initial={}, bounds={}, seed="g")})
    assert bad.status_code == 422 and "spin texture" in bad.text
    bad = client.post("/api/jobs", headers=adv, json={"kind": "skfitter.model", "project_id": p["id"], "params": dict(
        ref, cfg=dict(mem["cfg"], extra_cfg_key=1))})
    assert bad.status_code == 422 and "extra_cfg_key" in bad.text
