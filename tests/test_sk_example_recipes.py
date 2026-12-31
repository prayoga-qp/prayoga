# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Every Slater-Koster illustrative project has its SKFitter recipe (examples/skfitter/<id>/skfitter_recipe.yaml),
the one tools/skfitter_examples/make_references.py recipes makes from example.json and reference_report.json, and it
checks clean against the example's files (their SHA-256 included). The slow example test runs these recipes
(server/tests/test_examples.py::test_example_end_to_end)."""
import importlib.util
import os

import pytest

import _paths
from prayoga_sk import recipe as R

ROOT = _paths.ROOT
EXAMPLES = os.path.join(ROOT, "examples", "skfitter")
IDS = sorted(d for d in os.listdir(EXAMPLES) if os.path.isfile(os.path.join(EXAMPLES, d, "example.json")))
spec = importlib.util.spec_from_file_location("make_references", os.path.join(ROOT, "tools", "skfitter_examples",
                                                                              "make_references.py"))
MR = importlib.util.module_from_spec(spec)
spec.loader.exec_module(MR)


def test_fourteen_examples():
    assert len(IDS) == 14


@pytest.mark.parametrize("ex_id", IDS)
def test_example_recipe_is_current_and_clean(ex_id):
    path = os.path.join(EXAMPLES, ex_id, MR.RECIPE)
    with open(path, encoding="utf-8") as f:
        assert f.read() == MR.recipe_text(ex_id), f"{ex_id}: run tools/skfitter_examples/make_references.py recipes"
    assert R.check_recipe(path, base_dir=os.path.dirname(path)) == []
    rec = R.load_recipe(path)
    kinds = {c["quantity"] for c in rec["checks"]}
    assert {"errors_meV.rmse", "n_params", "edges_eV.dft.gap"} <= kinds
