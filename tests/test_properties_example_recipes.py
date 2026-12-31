# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Every Properties illustrative project has its recipe (examples/properties/<id>/properties_recipe.yaml, written by
tools/properties_examples/make_recipes.py): the same model and calculations as its example.json, written out in
full, up to date with the tool. The slow server test runs the recipes that carry checks. The Wannier illustrative
project wannier-iron-soc has one written by hand (the paper's Fig. 3, issue 37)."""
import importlib.util
import json
import os

import pytest

import _paths

from prayoga_properties import recipe as R

EXAMPLES = os.path.join(_paths.ROOT, "examples", "properties")
FOLDERS = sorted(d for d in os.listdir(EXAMPLES) if os.path.isfile(os.path.join(EXAMPLES, d, "example.json")))
spec = importlib.util.spec_from_file_location("make_recipes", os.path.join(_paths.ROOT, "tools", "properties_examples",
                                                                           "make_recipes.py"))
TOOL = importlib.util.module_from_spec(spec)
spec.loader.exec_module(TOOL)


@pytest.mark.parametrize("name", FOLDERS)
def test_example_recipe(name):
    folder = os.path.join(EXAMPLES, name)
    path = os.path.join(folder, "properties_recipe.yaml")
    text = open(path, encoding="utf-8").read().replace("\r\n", "\n")
    assert text == TOOL.text_of(folder), "stale: run tools/properties_examples/make_recipes.py"
    rec = R.load_recipe(path)
    assert R.normalize(rec) == rec                                          # written out in full
    with open(os.path.join(folder, "example.json"), encoding="utf-8") as fh:
        ex = json.load(fh)
    assert [c["calculator"] for c in rec["calculations"]] == [c["calculator"] for c in ex["calculations"]]
    assert [c.get("note") for c in rec["calculations"]] == [c.get("note") for c in ex["calculations"]]
    if isinstance(ex["model"], str):
        assert rec["source"]["model"] == ex["model"]
        assert rec["source"]["model_sha256"] == R.file_sha256(os.path.join(folder, ex["model"]))
    else:
        assert rec["source"]["textbook"]["name"] == ex["model"]["textbook"]


def test_checks_where_the_slow_tests_have_numbers():
    have = {d for d in FOLDERS for c in R.load_recipe(os.path.join(EXAMPLES, d, "properties_recipe.yaml"))
            ["calculations"] if c.get("check")}
    assert have == set(TOOL.CHECKS)


def test_json_models_are_hashed_by_content(tmp_path):
    import gzip
    a, b, c, d = (tmp_path / n for n in ("a.json", "b.json", "c.json.gz", "d.json"))
    a.write_bytes(b'{"x": 1.5, "y": [1, 2]}\n')
    b.write_bytes(b'{\r\n  "y": [1,2],\r\n  "x": 1.50\r\n}\r\n')                 # other layout, order, line ends
    c.write_bytes(gzip.compress(a.read_bytes()))
    d.write_bytes(b'{"x": 1.5, "y": [1, 3]}')
    assert R.file_sha256(str(a)) == R.file_sha256(str(b)) == R.file_sha256(str(c)) != R.file_sha256(str(d))
    e = tmp_path / "e.dat"
    e.write_bytes(b"not json\r\n")
    import hashlib
    assert R.file_sha256(str(e)) == hashlib.sha256(b"not json\r\n").hexdigest()      # other files: their bytes


def test_wannier_iron_soc_recipe():
    """examples/wannier/wannier-iron-soc/properties_recipe.yaml (Fig. 3 of the paper; issue 37's table value): written
    out in full, on the example's own model (sha256), no errors; the native 60^3 refined AHC checked against
    -750 +- 10 S/cm (validation, issue 37) and the WannierBerri tb 40^3 kT = 0 engine check (regression)."""
    folder = os.path.join(_paths.ROOT, "examples", "wannier", "wannier-iron-soc")
    path = os.path.join(folder, "properties_recipe.yaml")
    rec = R.load_recipe(path)
    assert R.normalize(rec) == rec
    assert rec["source"]["model_sha256"] == R.file_sha256(os.path.join(folder, rec["source"]["model"]))
    assert not [i for i in R.check_recipe(path) if i.level == "error"]
    native, wb = rec["calculations"]
    assert (native["engine"], native["inputs"]["mesh"], native["inputs"]["refine"], native["inputs"]["refine_levels"],
            native["inputs"]["refine_threshold"], native["inputs"]["smearing"]) == ("native", [60] * 3, True, 3, 1.0, 0.01)
    assert native["inputs"]["energies"] == {"min": -0.2, "max": 0.2, "n": 41}
    assert native["check"] == [{"quantity": "sigma", "at": {"efermi": 0.0}, "value": -750.0, "abs": 10.0,
                                "kind": "validation", "source": "issue 37, 30 Nov"}]
    assert (wb["engine"], wb["inputs"]["wb_route"], wb["inputs"]["mesh"], wb["inputs"]["smearing"],
            wb["inputs"]["refine"]) == ("wannierberri", "tb", [40] * 3, 0.0, False)
    assert wb["check"][0]["kind"] == "regression" and wb["check"][0]["abs"] == 1.0
