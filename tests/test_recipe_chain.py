# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The recipe chain Quantum ESPRESSO -> SKFitter -> Properties on Graphene-on-hBN
(examples/properties/props-graphene-on-hbn/GUIDE.md, "The recipe chain"): the QE recipe graphene_hbn made the DFT
files the SKFitter recipe names by SHA-256; the SKFitter recipe records the model it made (model_sha256), which is the
Properties project's model and what its recipe names (source.model_sha256). The Properties recipe's checks (C = 0, C_K = -0.718) pass on the stored model.
Slow: the chain run again - the SKFitter recipe fits and its checks pass, and the Properties recipe runs on that new
model. On the refit only what the fit determines is checked: C = 0 and C_K = -C_K'. Not C_K itself: the fit matches
band energies and both carbons are species C, so it does not fix which carbon gets the lower on-site energy - the
swapped ordering fits the bands about as well (rmse 72-74 meV either way) and the best of the recipe's starts lands
on either (rc1, 23 Dec 2026: the swapped one, C_K +0.28). The stored model has the carbon above boron lower, as DFT's
projections at K say, and C_K -0.718. The refit's ordering and C_K are printed (pytest -s or -rP), not asserted."""
import json
import os

import pytest

import _paths
from prayoga_sk import recipe as SR

ROOT = _paths.ROOT
SK = os.path.join(ROOT, "examples", "skfitter", "graphene-on-hbn")
PROPS = os.path.join(ROOT, "examples", "properties", "props-graphene-on-hbn")
SLOW = os.environ.get("PRAYOGA_SLOW_EXAMPLES") == "1"


def _sk():
    return SR.normalize(SR.load_recipe(os.path.join(SK, "skfitter_recipe.yaml")), SK)


def test_the_links():
    from prayoga_dft import qe as Q
    from prayoga_properties import recipe as PR
    from prayoga_tb.io import model_file_sha256
    assert Q.load_template("graphene_hbn")["name"] == "Graphene on hBN"          # step 1 (cells: test_qe_recipe)
    sk = _sk()
    assert SR.check_recipe(os.path.join(SK, "skfitter_recipe.yaml"), base_dir=SK) == []   # files and their SHA-256
    pr = PR.load_recipe(os.path.join(PROPS, "properties_recipe.yaml"))
    model = os.path.join(PROPS, pr["source"]["model"])
    assert sk["model_sha256"] == pr["source"]["model_sha256"] == model_file_sha256(model)
    with open(model, encoding="utf-8") as fh:
        src = json.load(fh)["source"]
    assert src["skfitter_recipe"] == sk["name"] and src["recipe_sha256"] == SR.recipe_sha256(sk)
    assert any(c.get("check") for c in pr["calculations"])


def _chern(pr, model_path):
    """The Properties recipe's Chern calculation on a model, its checks left out: ((C, C_K, C_K') of the occupied
    set, the run's warnings)."""
    from prayoga_properties import recipe as PR
    pr = json.loads(json.dumps(pr))
    calc = [c for c in pr["calculations"] if c["calculator"] == "geometric.chern"]
    assert len(calc) == 1
    calc[0].pop("check", None)
    pr["calculations"] = calc
    out = PR.run_recipe(pr, base_dir=PROPS, model_path=model_path)
    occ = out["results"][0]["data"]["occupied"]
    return (occ["C"], occ["C_K"], occ["C_Kp"]), out["warnings"]


def carbon_ordering(model_path) -> float:
    """e(C above B) - e(C in the hollow), eV: the sign of graphene's mass in the model. DFT (qe_projwfc_up) puts the
    valence state at K on the carbon above boron (97.6 %), so a model that agrees with it has this negative."""
    with open(model_path, encoding="utf-8") as fh:
        m = json.load(fh)
    xy = [tuple(round(x % 1.0, 4) % 1.0 for x in f[:2]) for f in m["frac_coords"]]
    b = m["species"].index("B")
    cs = [i for i, el in enumerate(m["species"]) if el == "C"]
    over_b = [i for i in cs if xy[i] == xy[b]]
    assert len(cs) == 2 and len(over_b) == 1, (m["species"], xy)
    hollow = next(i for i in cs if i != over_b[0])
    return m["params"][f"e_site{over_b[0]}_C_pz"] - m["params"][f"e_site{hollow}_C_pz"]


def test_the_stored_model_passes_the_properties_checks():
    from prayoga_properties import recipe as PR
    pr = PR.load_recipe(os.path.join(PROPS, "properties_recipe.yaml"))
    pr["calculations"] = [c for c in pr["calculations"] if c.get("check")]
    out = PR.run_recipe(pr, base_dir=PROPS)
    assert {c["quantity"] for c in out["checks"]} == {"occupied.C", "occupied.C_K"}
    assert all(c["passed"] for c in out["checks"]), out["checks"]
    assert carbon_ordering(os.path.join(PROPS, pr["source"]["model"])) < 0     # the carbon above boron lower, as DFT


@pytest.mark.skipif(not SLOW, reason="slow (about a minute): set PRAYOGA_SLOW_EXAMPLES=1")
def test_the_chain_runs_again(tmp_path):
    from prayoga_properties import recipe as PR
    from prayoga_sk.run import run_recipe
    res = run_recipe(os.path.join(SK, "skfitter_recipe.yaml"), base_dir=SK, out_dir=str(tmp_path / "sk"))
    assert all(c["passed"] for c in res["checks"]), [c["message"] for c in res["checks"]]
    pr = PR.load_recipe(os.path.join(PROPS, "properties_recipe.yaml"))
    (c, c_k, c_kp), warnings = _chern(pr, res["files"]["model"])
    d = carbon_ordering(res["files"]["model"])
    print(f"refit: e(C above B) - e(C in hollow) = {d:+.4f} eV "
          f"({'as DFT' if d < 0 else 'swapped against DFT'}); C = {c:+.4f}, C_K = {c_k:+.4f}, C_K' = {c_kp:+.4f} "
          f"(stored model: C_K -0.718)")
    assert abs(c) < 1e-3
    assert abs(c_k + c_kp) < 1e-3
    if res["model_sha256"] != pr["source"]["model_sha256"]:          # another machine / SKFitter: a warning only
        assert any("not the one the recipe was made with" in w for w in warnings)
