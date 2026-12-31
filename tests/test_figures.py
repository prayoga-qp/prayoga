# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Figures for the downloads (prayoga_core.figures): every view type renders to a 300 dpi PNG and an SVG with its
title, axis labels and the traceability footer, with no missing glyphs; tables give no figure; Properties' results
written with figures have one figure per plotted view, named as its CSV, and the recipe CLI's --figures writes them."""
import glob
import os
import warnings

import numpy as np
import pytest

import _paths

pytestmark = pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")

X = np.linspace(-2, 2, 101).tolist()
VIEWS = {
    "curve": {"type": "curve", "title": "Density of states", "x": {"label": "E − E_F (eV)", "values": X},
              "series": [{"name": "total", "values": np.exp(-np.square(X)).tolist()},
                         {"name": "⟨σz⟩ up", "values": (0.5 * np.exp(-np.square(X))).tolist(), "axis": 2}]
              + [{"name": f"band {b}", "values": np.cos(np.array(X) + b).tolist()} for b in range(12)],
              "y_label": "states / eV / cell", "y2_label": "σ (S/cm)", "bands_from": 2, "marker_x": 0.0},
    "curve_short": {"type": "curve", "title": "Seebeck vs T", "x": {"label": "T (K)", "values": [100, 200, 300]},
                    "series": [{"name": "S", "values": [10.0, 20.0, None], "error": [1.0, 2.0, 0.0]}],
                    "y_label": "S (μV/K)"},
    "bands": {"type": "bands", "title": "Band structure", "x": X,
              "energies": [[np.cos(x) - 1, np.cos(x) + 1] for x in X], "ticks": [[-2, "Γ"], [0, "X"], [2, "K′|U"]],
              "y_label": "E − E_F (eV)", "window": [-3, 3]},
    "map": {"type": "map", "title": "Berry curvature", "kx": np.repeat(X[::10], 11).tolist(),
            "ky": np.tile(X[::10], 11).tolist(), "values": np.sin(np.arange(121)).tolist(), "label": "Ω (Å²)",
            "symmetric": True, "outline": [[-2, -2], [2, -2], [2, 2], [-2, 2], [-2, -2]]},
    "lines": {"type": "lines", "title": "Fermi lines", "lines": [{"name": "band 3", "x": [0, 1, 0], "y": [1, 0, -1]},
                                                                 {"name": "band 4 (2)", "x": [0, 2], "y": [2, 0]},
                                                                 {"name": "band 4", "x": [0, 3], "y": [3, 0]}],
              "x_label": "kx (1/Å)", "y_label": "ky (1/Å)", "outline": [[0, 0], [1, 0], [0, 0]],
              "cell": [[0, 0], [2, 0], [0, 0]], "equal_aspect": True},
    "heatmap": {"type": "heatmap", "title": "Conductance map", "x": {"label": "V_bias (mV)", "values": [-1, 0, 1]},
                "y": {"label": "V_gate (mV)", "values": [0, 5]}, "z": [[0.1, 0.5, 0.1], [0.2, 1.0, None]],
                "label": "G (e²/h)"},
}


@pytest.mark.parametrize("kind", sorted(VIEWS))
def test_every_view_type_renders(tmp_path, kind):
    from PIL import Image
    from prayoga_core import figures as FG
    foot = FG.footer(calculation="Test", recipe="NiO", model="0123456789abcdef0123", project="p", run="job-1")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        paths = FG.render_view(VIEWS[kind], str(tmp_path / kind), footer=foot)
    assert [os.path.basename(p) for p in paths] == [f"{kind}.png", f"{kind}.svg"]
    assert not [w for w in caught if "missing from" in str(w.message) or "Glyph" in str(w.message)], \
        [str(w.message) for w in caught]
    img = Image.open(paths[0])
    assert round(img.info["dpi"][0]) == 300 and img.size[0] >= 1500
    svg = open(paths[1], encoding="utf-8").read()
    assert VIEWS[kind]["title"] in svg and "recipe NiO" in svg and "model 0123456789abcdef" in svg and "run job-1" in svg


def test_tables_give_no_figure(tmp_path):
    from prayoga_core import figures as FG
    assert FG.render_view({"type": "table", "title": "t", "headers": ["a"], "rows": [[1]]}, str(tmp_path / "t")) == []
    assert not os.listdir(tmp_path)


def test_line_styles_differ_for_greyscale():
    from prayoga_core import figures as FG
    styles = [FG._style(i, 10) for i in range(10)]
    assert len({str(s["linestyle"]) for s in styles}) == 10 and len({s["marker"] for s in styles}) == 10


def _results():
    import prayoga_properties as P
    from prayoga_tb import textbook as T
    yield P.run(T.cubic_s(), "electronic.dos", {"mesh": [8, 8, 8]})
    yield P.run(T.cubic_s(), "electronic.bands", {"dk": 0.1})
    yield P.run(T.mos2_three_band(), "electronic.edges", {})
    yield P.run(T.haldane(M=0.1), "geometric.berry_curvature", {"mode": "map", "nk": 12})
    yield P.run(T.mos2_three_band(), "electronic.fermi_lines", {"energy": 0.5, "nk": 24})


def test_properties_figures_match_the_csv_views(tmp_path):
    import prayoga_properties as P
    from prayoga_core import figures as FG
    kinds = set()
    for i, r in enumerate(_results()):
        out = tmp_path / f"r{i}"
        saved = P.save_result(r, str(out), f"{i + 1}_{r['calculator']['id'].replace('.', '_')}", figures=True)
        from prayoga_properties.core.runner import _slug
        stem = f"{i + 1}_{r['calculator']['id'].replace('.', '_')}"
        plot_csv = sorted(str(out / f"{stem}_{n + 1}_{_slug(v['title'])}") for n, v in enumerate(r["views"])
                          if FG.plotted(v))
        assert {c[:-4] for c in saved["csv"]} >= set(plot_csv)
        stems = sorted({p.rsplit(".", 1)[0] for p in saved["figures"]})
        assert stems == plot_csv, (r["calculator"]["id"], stems, plot_csv)
        assert len(saved["figures"]) == 2 * len(stems)
        kinds |= {v["type"] for v in r["views"]}
        svg = open([p for p in saved["figures"] if p.endswith(".svg")][0], encoding="utf-8").read() if stems else ""
        if stems:
            assert r["calculator"]["title"] in svg and f"model {r['model']['hash']}" in svg
    assert {"curve", "bands", "map", "lines", "table"} <= kinds


def test_recipe_cli_figures(tmp_path):
    """prayoga-properties run <recipe> --figures writes the PNG and SVG next to the CSVs."""
    from prayoga_properties import recipe as R
    from prayoga_tb import textbook as T
    model = tmp_path / "model.json"
    T.cubic_s().save(str(model))
    rec = tmp_path / "recipe.yaml"
    rec.write_text("format: prayoga-properties-recipe\nversion: 1\nname: cubic test\nsource:\n  model: model.json\n"
                   "calculations:\n- calculator: electronic.dos\n  inputs: {mesh: [6, 6, 6]}\n"
                   "- calculator: electronic.bands\n", encoding="utf-8")
    out = tmp_path / "out"
    rc = R.main(["run", str(rec), "--out", str(out), "--figures"])
    assert rc in (0, None)
    pngs = sorted(os.path.basename(p) for p in glob.glob(str(out / "*.png")))
    csvs = sorted(os.path.basename(p)[:-4] for p in glob.glob(str(out / "*.csv")))
    assert pngs and sorted(p[:-4] for p in pngs) == csvs
    assert "recipe cubic test" in open(glob.glob(str(out / "*.svg"))[0], encoding="utf-8").read()


def test_save_figure_for_plots_drawn_elsewhere(tmp_path):
    """NEGF Transport draws its own plots: save_figure writes them as the renderer does (PNG 300 dpi + SVG, footer),
    and its context's footer reaches them (prayoga_negf.figures_ctx)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from PIL import Image
    from prayoga_core.figures import save_figure
    from prayoga_negf.figures_ctx import FOOTER, save_fig
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    paths = save_figure(fig, str(tmp_path / "transmission.png"), footer="PRAYOGA · NEGF Transport: transmission")
    assert [os.path.basename(p) for p in paths] == ["transmission.png", "transmission.svg"]
    assert round(Image.open(paths[0]).info["dpi"][0]) == 300
    assert "NEGF Transport: transmission" in open(paths[1], encoding="utf-8").read()
    token = FOOTER.set("PRAYOGA · run abc")
    try:
        p2 = save_fig(fig, str(tmp_path / "iv.png"))
    finally:
        FOOTER.reset(token)
        plt.close(fig)
    assert "run abc" in open(p2[1], encoding="utf-8").read()
