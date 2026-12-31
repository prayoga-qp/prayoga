# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Figures of a Wannier run (products/wannier.figure_views): every plot of the result step - the model against the
DFT bands, the convergence of the spreads, the decay of the hoppings - for every spin channel, from the illustrative
projects' kept summaries and band plots (a collinear iron run: two channels; silicon: one), drawn as PNG + SVG."""
import json
import os
import types

import pytest

from conftest import ROOT

EX = os.path.join(ROOT, "examples", "wannier")


def _run(name):
    d = os.path.join(EX, name, "wannier")
    if not os.path.isfile(os.path.join(d, "wannier_summary.json")):
        pytest.skip(f"no {name} example")
    s = json.load(open(os.path.join(d, "wannier_summary.json"), encoding="utf-8"))
    p = os.path.join(d, "wannier_bands.json")
    return s, (json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else None), d


@pytest.mark.parametrize("name", ["wannier-iron-spd", "wannier-silicon-sp3", "wannier-copper-ds"])
def test_every_plot_of_a_run_gets_a_figure(name, tmp_path):
    from prayoga_core.figures import render_view
    from prayoga_server.products import wannier as WP
    s, bands, d = _run(name)
    views = WP.figure_views(s, bands)
    seeds = s["seeds"]
    kinds = {(st.rsplit("_", 1)[0], v["type"]) for st, v in views}
    want = 3 * len(seeds) if bands else 2 * len(seeds)
    assert len(views) == want, [st for st, _ in views]
    for st, v in views:
        assert st.endswith(("_1_bands", "_2_convergence", "_3_decay"))
        paths = render_view(v, str(tmp_path / st), footer="PRAYOGA · Wannier functions · run x")
        assert [os.path.basename(p) for p in paths] == [f"{st}.png", f"{st}.svg"]
    if len(seeds) == 2:                                  # collinear: one set per channel, named by the spin
        assert {st for st, _ in views} >= {f"{s['seed']}_up_1_bands", f"{s['seed']}_dn_1_bands"}
        assert any("(spin down)" in v["title"] for _, v in views)
    b = next(v for st, v in views if st.endswith("_1_bands")) if bands else None
    if b is not None:
        assert [x["name"] for x in b["sets"]][-1] == "Wannier model" and b["ticks"]
    assert kinds


def test_save_figures_never_fails_the_run(tmp_path):
    from prayoga_server.products import wannier as WP
    logs = []
    ctx = types.SimpleNamespace(workdir=str(tmp_path), job_id="j", project_id=None, log=logs.append,
                                save_file=lambda *a, **k: "fid")
    res = types.SimpleNamespace(summary={"seed": "x", "seeds": ["x"], "wout": {"x": {"localisation": "bad"}}},
                                files={})
    assert WP.save_figures(ctx, res, {}) is None and logs
