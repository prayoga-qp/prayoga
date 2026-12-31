# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The NiO U+V illustrative project's tools (tools/dft_pilot/run_uv_examples.py, make_uv_examples.py): the three
recipes check without errors and the U+V one writes 24 V lines; the band-edge analysis reads dft-nio's files (gap
3.124 eV, O p at the valence band top, Ni s at the conduction band bottom); the project built from an export made of
dft-nio's files opens with its two extra runs, and every "try this" gives a recipe without errors."""
import gzip
import io
import json
import os
import sys
import zipfile

import pytest

from conftest import ROOT

NIO = os.path.join(ROOT, "examples", "dft", "dft-nio")
sys.path.insert(0, os.path.join(ROOT, "tools", "dft_pilot"))


def _nio_files():
    out = {}
    for name in ("qe_bands.xml", "qe_projwfc_up", "qe_projwfc_down", "qe_scf.out"):
        p = os.path.join(NIO, name)
        if os.path.isfile(p + ".gz"):
            with gzip.open(p + ".gz", "rb") as fh:
                out[name] = fh.read()
        elif os.path.isfile(p):
            with open(p, "rb") as fh:
                out[name] = fh.read()
    return out


need_nio = pytest.mark.skipif(len(_nio_files()) < 3, reason="no dft-nio example data")


def test_recipes_check_and_write_v_lines():
    import prayoga_dft.qe as Q
    import run_uv_examples as RU
    from prayoga_dft.hubbard_v import v_pairs
    rs = RU.recipes()
    assert list(rs) == ["nio_u", "nio_uo", "nio_uv"]
    for seed, (_, rec) in rs.items():
        norm, issues = Q.normalize(rec)
        assert not Q.errors(issues), (seed, Q.errors(issues))
    norm = Q.normalize(rs["nio_uv"][1])[0]
    assert len(v_pairs(norm)) == 24                      # 6 O around each of 2 Ni, both directions
    scf = Q.render_inputs(dict(rs["nio_uv"][1], bands=dict(rs["nio_uv"][1]["bands"], nbnd=40)))["scf.in"]
    assert sum(1 for ln in scf.splitlines() if ln.startswith("  V ")) == 24
    assert "2205.02972" in rs["nio_uv"][1]["hubbard"]["source"]
    # dft-nio's own recipe, apart from its name, description and Hubbard section
    with open(os.path.join(NIO, "recipe.json"), encoding="utf-8") as fh:
        nio = json.load(fh)
    mine = dict(rs["nio_u"][1])
    from prayoga_branding.formats import same_format
    assert same_format(mine.pop("format"), nio.pop("format"))       # issue 38: the example has the old marker, written now: the new
    for k in ("name", "description"):
        nio.pop(k, None)
        mine.pop(k, None)
    assert mine == nio


@need_nio
def test_band_edges_of_dft_nio():
    import run_uv_examples as RU
    summ = json.load(open(os.path.join(NIO, "summary.json")))["qe"]
    ok, lines, n = RU.analyse("nio_u", summ, _nio_files())
    assert ok and abs(n["gap_eV"] - 3.124) < 1e-3 and abs(n["path_gap_eV"] - 3.124) < 1e-3
    assert abs(n["moment_sphere_uB"] - 1.681) < 1e-3 and n["direct_gap_eV"] > n["gap_eV"]
    assert abs(n["moment_projected_uB"] - 1.714) < 1e-3                # from qe_scf.out's Hubbard occupations
    assert list(n["vbm"]["character"])[0] == "O p" and list(n["cbm"]["character"])[0] == "Ni s"
    assert 0 < n["ni_d_empty"]["above_cbm_eV"] < 1.5
    assert any("experiment" in x and "gap below" in x for x in lines)
    assert any(x.startswith("regression: Ni moment (Hubbard projectors) 1.714") and x.endswith("OK") for x in lines)


@need_nio
def test_project_built_from_an_export(env, tmp_path, client, alice):
    import prayoga_dft.qe as Q
    import make_uv_examples as MU
    import run_uv_examples as RU
    from prayoga_server import examples as EX
    files = _nio_files()
    summ = json.load(open(os.path.join(NIO, "summary.json")))
    buf = io.BytesIO()
    rows = []
    with zipfile.ZipFile(buf, "w") as z:
        for seed, (title, rec) in RU.recipes().items():
            qe = dict(summ["qe"])
            if seed == "nio_uv":
                qe["hubbard_v"] = {"pairs": 24, "pw_table": 24, "mismatch": []}
            for name, data in files.items():
                z.writestr(f"{seed}/{name}", data)
            for name in ("qe_bands.in", "provenance.json"):
                z.write(os.path.join(NIO, name), f"{seed}/{name}")
            z.writestr(f"{seed}/recipe.json", json.dumps(rec))
            z.writestr(f"{seed}/summary.json", json.dumps(dict(summ, qe=qe)))
            rows.append({"seed": seed, "title": title})
        z.writestr("results.json", json.dumps({"runs": rows}))
    zp = tmp_path / "uv.zip"
    zp.write_bytes(buf.getvalue())
    root = tmp_path / "examples"
    assert MU.main([str(zp), "--out", str(root / "dft")]) == 0
    env(PRAYOGA_EXAMPLES_DIR=str(root))
    ex = EX.get_example("dft-nio-uv")
    assert ex is not None and ex["check"].startswith("CHECK")          # dft-nio's numbers are not the U+V ones
    assert "the 24 V pairs the same as pw.x's table" in ex["check"] and "a reference, not a check" in ex["check"]
    guide = (root / "dft" / "dft-nio-uv" / "GUIDE.md").read_text(encoding="utf-8")
    assert guide.startswith("# ") and "| Experiment | 3.7-4.3 |" in guide and "Hubbard projectors" in guide and guide.count("| DFT+U") == 3
    recipe = EX.dft_recipe(ex)
    assert recipe["hubbard"]["v"] and not Q.errors(Q.normalize(recipe)[1])
    for t in ex["tries"]:
        r, _ = EX.apply_try(recipe, t["change"], None)
        assert r != recipe and not Q.errors(Q.normalize(r)[1]), (t["id"], Q.errors(Q.normalize(r)[1]))
    one = client.get("/api/examples/dft-nio-uv", headers=alice).json()
    assert [x["seed"] for x in one["runs"]] == ["nio_uo", "nio_u"]
    p = client.post("/api/examples/dft-nio-uv/open", headers=alice).json()
    mem = p["settings"]["dft"]
    assert len(mem["extra_jobs"]) == 2
    main = client.get(f"/api/jobs/{mem['job']}", headers=alice).json()
    assert main["status"] == "succeeded", main.get("error")
