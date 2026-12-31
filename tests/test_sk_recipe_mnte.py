# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""SKFitter's examples/mnte as an SKFitter recipe (tests/data/skfitter_mnte/README.md): the stored recipe is the
skfitter.toml's conversion (from_toml) plus its checks; run (slow) it starts from the published parameters and must
give SKFitter's reported errors (validation) and the model gap of the reference run (regression)."""
import os

import pytest

import _paths
from prayoga_sk import recipe as R

DIR = os.path.join(_paths.ROOT, "tests", "data", "skfitter_mnte")
RECIPE = os.path.join(DIR, "skfitter_recipe.yaml")
SLOW = os.environ.get("PRAYOGA_SLOW_EXAMPLES") == "1"


def test_recipe_is_the_toml_conversion():
    stored = R.load_recipe(RECIPE)
    rec, notes = R.from_toml(os.path.join(DIR, "skfitter.toml"))
    assert {k: v for k, v in stored.items() if k != "checks"} == rec and not notes
    assert [c["quantity"] for c in stored["checks"]] == ["errors_meV.rmse", "errors_meV.symmetry_points",
                                                          "errors_meV.near_fermi_1eV", "edges_eV.dft.gap",
                                                          "edges_eV.tb.gap"]
    assert not R.check_recipe(RECIPE, base_dir=DIR)                       # files present, no issue at all


@pytest.mark.skipif(not SLOW, reason="slow (about 3 min): set PRAYOGA_SLOW_EXAMPLES=1")
def test_mnte_recipe_run(tmp_path):
    from prayoga_sk.run import run_recipe
    res = run_recipe(RECIPE, base_dir=DIR, out_dir=str(tmp_path / "out"))
    assert all(c["passed"] for c in res["checks"]), [c["message"] for c in res["checks"]]
    assert res["data"]["n_params"] == 63
