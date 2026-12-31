# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The D-4 pilot (tools/dft_pilot/run_surfaces.py): its cases, and dry runs on a test site - the real cases stop at
the build (the stand-in library has no Al, Cu or Pt files, said in the report); a diamond case with O and CO plans
every run (slab, adsorbates, the clean slab, the gas references with one cutoff) and each passes the checks."""
import importlib.util
import json
import os

import pytest

from conftest import ROOT
from test_dft_web import advanced, qe  # noqa: F401,F811  (fixtures)

PILOT = os.path.join(ROOT, "tools", "dft_pilot", "run_surfaces.py")


def _pilot():
    spec = importlib.util.spec_from_file_location("run_surfaces", PILOT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_cases():
    P = _pilot()
    assert list(P.CASES) == ["al111", "cu111", "pt111_o", "pt111_co"]
    assert P.CASES["pt111_o"]["checks"]["lowest"] == "o_fcc"


def test_dry_run(qe, client, advanced, capsys):
    from prayoga_server.main import app
    P = _pilot()
    email = client.get("/api/me", headers=advanced).json()["email"]
    assert P.main(["--user", email, "--dry-run"], app=app) == 0
    out = capsys.readouterr().out
    assert "Al(111)" in out and "CO on Pt(111)" in out
    with pytest.raises(SystemExit):
        P.main(["--user", email, "--only", "nope"], app=app)


def test_plan_with_adsorbates(qe, client, advanced, capsys):
    from prayoga_server.main import app
    P = _pilot()
    a = 3.5668
    P.CASES = {"c111": {"name": "C(111)", "bulk": f"C\n1.0\n0 {a / 2} {a / 2}\n{a / 2} 0 {a / 2}\n{a / 2} {a / 2} 0\nC\n2\n"
                        "Direct\n0 0 0\n0.25 0.25 0.25\n", "miller": [1, 0, 0], "layers": 4, "supercell": [2, 2],
                        "fix": "bottom", "fixed_layers": 2,
                        "adsorbates": {"o_top": [{"species": "O", "site": "ontop-1"}],
                                       "co_top": [{"species": "CO", "site": "ontop-1"}]},
                        "refs": ["O", "CO"], "checks": {}, "experiment": "-"}}
    email = client.get("/api/me", headers=advanced).json()["email"]
    assert P.main(["--user", email, "--dry-run"], app=app) == 0
    out = capsys.readouterr().out
    data = json.loads(out.split("```json\n")[1].split("\n```")[0])
    row = data["rows"][0]
    assert row["status"] == "checked", row.get("error")
    assert [x["seed"] for x in row["runs"]] == ["s_c111_o_top", "s_c111_co_top", "s_c111_clean", "s_c111_ref_o",
                                                "s_c111_ref_co"]
    assert any(n.startswith("cutoffs ") for n in row["notes"])


def test_builder(tmp_path):
    """make_surface_examples.py: a zip of four 'runs' (the hBN files standing in) -> an illustrative project folder
    the server loads, with the other site, the clean slab and the reference as extra runs."""
    import zipfile
    import prayoga_dft.qe as Q
    hbn = os.path.join(ROOT, "examples", "skfitter", "hbn-valley")
    if not os.path.isfile(os.path.join(hbn, "qe_bands.xml")):
        pytest.skip("no hBN example data")
    spec = importlib.util.spec_from_file_location("mse", os.path.join(ROOT, "tools", "dft_pilot",
                                                                     "make_surface_examples.py"))
    M = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(M)
    zp = tmp_path / "x.zip"
    rec = Q.load_template("hbn")
    with zipfile.ZipFile(zp, "w") as z:
        for seed in ("s_pt111_co_co_top", "s_pt111_co_co_fcc", "s_pt111_co_clean", "s_pt111_co_ref_co"):
            for name in ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up"):
                z.write(os.path.join(hbn, name), f"pt111_co/{seed}/{name}")
            z.writestr(f"pt111_co/{seed}/qe_potential.json", json.dumps({"work_function": {"work_function_eV": 5.8}}))
            z.writestr(f"pt111_co/{seed}/recipe.json", json.dumps(rec))
            z.writestr(f"pt111_co/{seed}/summary.json", json.dumps({"qe": {"total_energy_eV": -1.0}}))
        z.writestr("pt111_co/results.json", json.dumps({
            "adsorption": {"co_top": {"adsorption_eV": -1.604}, "co_fcc": {"adsorption_eV": -1.743}},
            "summary": ["co_top: E_ads -1.604 eV", "co_fcc: E_ads -1.743 eV"]}))
    out = tmp_path / "examples" / "dft"
    assert M.main([str(zp), "--out", str(out)]) == 0
    d = out / "dft-surf-pt111-co"
    ex = json.loads((d / "example.json").read_text())
    assert ex["seed"] == "s_pt111_co_co_top" and ex["check"].startswith("PBE error reproduced: CO in the fcc hollow")
    assert [r["title"] for r in ex["runs"]] == ["CO in the fcc hollow", "Clean slab (reference)", "CO molecule"]
    assert "qe_potential.json" in ex["files"] and not any("projwfc" in f for r in ex["runs"] for f in r["files"])
    assert "## Against experiment" in (d / "GUIDE.md").read_text()
    from prayoga_server import examples as E
    found = [e for e in E._load(str(tmp_path / "examples")) if e["id"] == "dft-surf-pt111-co"]
    assert found and E.dft_seed(found[0], 0) == "s_pt111_co_co_fcc" and "qe_potential.json" in E.dft_files(found[0])
