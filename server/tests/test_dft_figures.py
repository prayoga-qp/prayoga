# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Figures of a DFT run (products/dft.figure_views): the band structure (spin up and down for a magnet), the density
of states per element and the spin texture along the path - every plot of a run's result - from the illustrative
projects' kept files (silicon, iron), and a spin texture written in the file's format; drawn as PNG + SVG. (An opened
illustrative project's run gets its figures zip: test_dft_examples.)"""
import gzip
import json
import os
import shutil

import pytest

from conftest import ROOT

EX = os.path.join(ROOT, "examples", "dft")


def _files(name, tmp_path):
    d = os.path.join(EX, name)
    if not os.path.isfile(os.path.join(d, "recipe.json")):
        pytest.skip(f"no {name} example")
    out = {}
    for f in ("qe_bands.xml", "qe_dos.json"):
        for src in (os.path.join(d, f), os.path.join(d, f + ".gz")):
            if os.path.isfile(src):
                dst = tmp_path / f
                with (gzip.open(src, "rb") if src.endswith(".gz") else open(src, "rb")) as a, open(dst, "wb") as b:
                    shutil.copyfileobj(a, b)
                out[f] = str(dst)
    rec = json.load(open(os.path.join(d, "recipe.json"), encoding="utf-8"))
    summ = json.load(open(os.path.join(d, "summary.json"), encoding="utf-8"))["qe"]
    return out, rec, summ


@pytest.mark.parametrize("name,lsda", [("dft-si", False), ("dft-fe", True)])
def test_every_plot_of_a_run_gets_a_figure(name, lsda, tmp_path):
    from prayoga_core.figures import render_view
    from prayoga_server.products import dft as D
    files, rec, summ = _files(name, tmp_path)
    views = D.figure_views(files, rec, summ, "run")
    assert [st for st, _ in views] == ["run_1_band_structure", "run_2_density_of_states"]
    bands, dos = (v for _, v in views)
    assert bands["ticks"] and [s_["name"] for s_ in bands["sets"]] == (["spin up", "spin down"] if lsda else [None])
    names = [s_["name"] for s_ in dos["series"]]
    assert names[0] == ("Total up" if lsda else "Total") and len(names) == (4 if lsda else 2)
    for st, v in views:
        paths = render_view(v, str(tmp_path / st), footer="PRAYOGA · Quantum ESPRESSO run")
        assert [os.path.basename(p) for p in paths] == [f"{st}.png", f"{st}.svg"]


def test_spin_texture_figure(tmp_path):
    import numpy as np
    from prayoga_core.figures import render_view
    from prayoga_server.products import dft as D
    nk, nb = 30, 4
    E = (np.linspace(-1, 1, nk)[:, None] * np.arange(1, nb + 1)[None, :] - 0.5).tolist()
    sz = np.cos(np.linspace(0, 3, nk))[:, None].repeat(nb, axis=1).round(3).tolist()
    tex = {"format": "prayog-qe-spin-texture", "version": 2, "layout": "path", "x": np.linspace(0, 2, nk).tolist(),
           "ticks": [[0, "Γ"], [2, "K"]], "energies_eV": E, "fermi_eV": 0.0, "sz": sz,
           "pairs": {"by_k": [[[1, 2]]] + [[] for _ in range(nk - 1)]}}
    p = tmp_path / "qe_spin_texture.json"
    p.write_text(json.dumps(tex))
    views = D.figure_views({"qe_spin_texture.json": str(p)}, {"name": "t"}, {"fermi_energy_eV": 0.0}, "run")
    assert [st for st, _ in views] == ["run_3_spin_texture_sz"]
    v = views[0][1]
    assert v["colors"]["values"][0][0] is None and v["colors"]["values"][1][0] is not None    # the pair at Γ: grey
    assert render_view(v, str(tmp_path / "t"))


def test_slab_potential_figure(tmp_path):
    from prayoga_core.figures import render_view
    from prayoga_server.products import dft as D
    w = {"profile": {"z_A": [0, 5, 10, 15, 20], "v_eV": [4.0, -5, -6, -5, 4.0], "c_A": 20},
         "work_function": {"fermi_eV": -1.0, "plateaus": {"top": {"from_A": 17, "to_A": 20, "level_eV": 4.0},
                                                         "bottom": {"from_A": 0, "to_A": 3, "level_eV": 4.0}}}}
    p = tmp_path / "qe_potential.json"
    p.write_text(json.dumps(w))
    views = D.figure_views({"qe_potential.json": str(p)}, {}, {}, "slab")
    assert [st for st, _ in views] == ["slab_4_potential"]
    assert [ln["name"] for ln in views[0][1]["lines"]] == ["planar average", "Fermi level", "vacuum, top",
                                                           "vacuum, bottom"]
    assert render_view(views[0][1], str(tmp_path / "pot"))
