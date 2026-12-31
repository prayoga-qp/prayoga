# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Write examples/properties/<id>/properties_recipe.yaml from each illustrative project's example.json: its model
(the model file next to it, with its SHA-256, or the textbook model) and its calculations, in order, with every input
and engine written out (prayoga_properties.recipe.normalize) and the notes. Regression checks (CHECKS) are the values
the slow example tests assert.

    python tools/properties_examples/make_recipes.py            # (re)write every recipe
    python tools/properties_examples/make_recipes.py --check    # exit 1 when a recipe is not what this would write

Run from the repository root with the packages importable (pip install . or tests/_paths.py's folders).
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXAMPLES = os.path.join(ROOT, "examples", "properties")
NAME = "properties_recipe.yaml"
HEADER = ("# Made by tools/properties_examples/make_recipes.py from example.json: change example.json (or CHECKS there)\n"
          "# and run the tool again rather than editing this file.\n")
REGRESSION = "PRAYOGA main f9a1839: slow example tests (Windows and Linux, 18-21 Nov 2026)"


def sigma_at_ef(value, rel=None, abs_=None):
    return {"quantity": "sigma", "at": {"efermi": 0.0}, "value": value,
            **({"rel": rel} if rel is not None else {"abs": abs_}), "kind": "regression", "source": REGRESSION}


REGRESSION_CHAIN = "PRAYOGA 1.0, 10 Dec 2026: the model of examples/skfitter/graphene-on-hbn/skfitter_recipe.yaml"
CHECKS = {                                     # example -> calculator -> checks (the slow tests' numbers)
    "props-iron-ahc": {"geometric.ahc": [sigma_at_ef(-607.6, rel=0.03)]},
    "props-iron-ahc-qe": {"geometric.ahc": [sigma_at_ef(-629.3, rel=0.05)]},
    "props-platinum-shc": {"geometric.shc": [sigma_at_ef(1300.0, rel=0.05)]},
    "props-platinum-shc-qe": {"geometric.shc": [sigma_at_ef(2110.0, rel=0.05)]},
    "props-mos2-layer": {"geometric.shc": [sigma_at_ef(0.0, abs_=1.0)]},
    # the last step of the recipe chain QE -> SKFitter -> Properties (the model the SKFitter recipe made, 10 Dec 2026)
    "props-graphene-on-hbn": {"geometric.chern": [
        {"quantity": "occupied.C", "value": 0.0, "abs": 1e-3, "kind": "regression", "source": REGRESSION_CHAIN},
        {"quantity": "occupied.C_K", "value": -0.718, "abs": 0.01, "kind": "regression", "source": REGRESSION_CHAIN}]},
}


def recipe_of(folder: str) -> dict:
    from prayoga_properties import recipe as R
    with open(os.path.join(folder, "example.json"), encoding="utf-8") as fh:
        ex = json.load(fh)
    model = ex["model"]
    if isinstance(model, dict):
        source = {"textbook": {"name": model["textbook"], "params": model.get("params") or {}}}
    else:
        source = {"model": model, "model_sha256": R.file_sha256(os.path.join(folder, model))}
    checks = CHECKS.get(ex["id"], {})
    calcs = []
    for c in ex["calculations"]:
        item = {"calculator": c["calculator"], "inputs": c.get("inputs") or {}}
        if c.get("engine"):
            item["engine"] = c["engine"]
        if c.get("note"):
            item["note"] = c["note"]
        if c["calculator"] in checks:
            item["check"] = checks[c["calculator"]]
        calcs.append(item)
    return R.normalize({"format": R.FORMAT, "version": R.VERSION, "name": ex["name"], "source": source,
                        "calculations": calcs})


def text_of(folder: str) -> str:
    from prayoga_properties import recipe as R
    return HEADER + R.dump_recipe(recipe_of(folder))


def main(argv=None) -> int:
    check = "--check" in (argv if argv is not None else sys.argv[1:])
    stale = []
    for d in sorted(os.listdir(EXAMPLES)):
        folder = os.path.join(EXAMPLES, d)
        if not os.path.isfile(os.path.join(folder, "example.json")):
            continue
        text, path = text_of(folder), os.path.join(folder, NAME)
        old = open(path, encoding="utf-8").read().replace("\r\n", "\n") if os.path.isfile(path) else None
        if old != text:
            stale.append(d)
            if not check:
                with open(path, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(text)
    print(("stale: " if check else "written: ") + (", ".join(stale) or "none"))
    return 1 if check and stale else 0


if __name__ == "__main__":
    for sub in ("compat", "tb", "dft", "properties", "wannier", "negf", "skfitter"):
        p = os.path.join(ROOT, sub)
        if p not in sys.path:
            sys.path.insert(0, p)
    sys.exit(main())
