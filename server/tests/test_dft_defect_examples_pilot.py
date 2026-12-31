# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The runs of the defect illustrative projects (tools/dft_pilot/run_defect_examples.py): its cases, the pairing of
a vacancy's neighbours, a dry run on a test site (the stand-in library has no Al, Si or N files: those stop at the
build, said in the report)."""
import importlib.util
import os

import pytest

from conftest import ROOT
from test_dft_web import advanced, qe  # noqa: F401,F811  (fixtures)

PILOT = os.path.join(ROOT, "tools", "dft_pilot", "run_defect_examples.py")


def _pilot():
    spec = importlib.util.spec_from_file_location("run_defect_examples", PILOT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_cases_and_pairing():
    import prayoga_dft.qe_structure as QS
    import prayoga_dft.qe_defects as D
    P = _pilot()
    assert list(P.CASES) == ["al_v", "si_v", "si_v216", "nv", "cu_v"] and P.CASES["cu_v"]["optional"]
    assert P.CASES["si_v216"]["optional"]
    assert P.qsuffix(0) == "q0" and P.qsuffix(1) == "qp1" and P.qsuffix(-1) == "qm1"
    host, _ = QS.recipe_from_structure(P.CASES["si_v"]["host"], "POSCAR")
    labels = [o["label"] for o in D.supercell_options(host, 7, 128)["options"]]
    assert "conventional 2 x 2 x 2" in labels
    v, _, _ = D.make_defect(host, [[2, 0, 0], [0, 2, 0], [0, 0, 2]], [{"kind": "vacancy", "site": 1}])
    spread, d = P.pairing(v)
    assert len(d) == 6 and spread < 1e-6                        # Td: the four neighbours all 3.84 A apart
    j, _, _ = D.make_defect(host, [[2, 0, 0], [0, 2, 0], [0, 0, 2]], [{"kind": "vacancy", "site": 1}], relax={},
                            distort={"amplitude": 0.2})
    assert P.pairing(j)[0] > 0.05


def test_dry_run(qe, client, advanced, capsys):
    from prayoga_server.main import app
    P = _pilot()
    email = client.get("/api/me", headers=advanced).json()["email"]
    assert P.main(["--user", email, "--dry-run"], app=app) == 0
    out = capsys.readouterr().out
    assert "Vacancy in aluminium" in out and "NV- centre in diamond" in out and "copper" not in out
    assert any(p["name"] == "Defect illustrative projects" for p in client.get("/api/projects", headers=advanced).json())
    with pytest.raises(SystemExit):
        P.main(["--user", email, "--only", "nope"], app=app)


def test_builder(tmp_path):
    """make_defect_examples.py: a zip of two runs (the hBN files standing in) -> an illustrative project folder the
    server loads, with the host run as an extra run."""
    import importlib.util as U
    import json
    import zipfile
    import prayoga_dft.qe as Q
    from conftest import ROOT as R
    hbn = os.path.join(R, "examples", "skfitter", "hbn-valley")
    if not os.path.isfile(os.path.join(hbn, "qe_bands.xml")):
        pytest.skip("no hBN example data")
    spec = U.spec_from_file_location("mde", os.path.join(R, "tools", "dft_pilot", "make_defect_examples.py"))
    M = U.module_from_spec(spec)
    spec.loader.exec_module(M)
    zp = tmp_path / "x.zip"
    rec = Q.load_template("hbn")
    with zipfile.ZipFile(zp, "w") as z:
        for seed in ("ex_al_v_q0", "ex_al_v_host"):
            for name in ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up"):
                z.write(os.path.join(hbn, name), f"al_v/{seed}/{name}")
            z.writestr(f"al_v/{seed}/recipe.json", json.dumps(rec))
            z.writestr(f"al_v/{seed}/summary.json", json.dumps({"qe": {"gap_eV": 0.0}}))
        z.writestr("al_v/results.json", json.dumps({"formation": {"charges": [{"q": 0, "formation_at_vbm_eV": 0.66}]},
                                                    "summary": ["q = +0: E_f = 0.660 eV"]}))
    out = tmp_path / "examples" / "dft"
    assert M.main([str(zp), "--out", str(out)]) == 0
    d = out / "dft-def-al-v"
    ex = json.loads((d / "example.json").read_text())
    assert ex["check"] == "OK: E_f = 0.66 eV against 0.67 eV" and ex["seed"] == "ex_al_v_q0"
    assert ex["runs"][0]["title"] == "Host reference" and ex["runs"][0]["files"][0].startswith("host/")
    assert "qe_projwfc_up.gz" in ex["files"] or "qe_projwfc_up" in ex["files"]
    assert (d / "host" / "recipe.json").is_file() and "0.66 eV" in (d / "GUIDE.md").read_text()
    from prayoga_server import examples as EX
    found = [e for e in EX._load(str(tmp_path / "examples")) if e["id"] == "dft-def-al-v"]
    assert found and EX.dft_seed(found[0], 0) == "ex_al_v_host" and EX.dft_files(found[0], 0)
