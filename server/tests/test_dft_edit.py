# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The DFT module's physics tools on the server (G-3): starting moments per atom, magnetic orders, supercells, DFT+U
suggestions, the special k-points of a cell; and a magnetic DFT+U recipe made with them passes the checks and shows
its moments in the 3D view."""
import os
import sys

import pytest

from conftest import ROOT

TESTS = os.path.join(ROOT, "tests")
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)
from test_dft_web import advanced, qe  # noqa: E402,F401  (fixtures)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="stand-in programs need a POSIX shell")


def ceria_toy():
    """One Ce and one O in a tetragonal cell, with the test library's files: the toy antiferromagnet."""
    from test_qe_edit import square
    r = square(atoms=(("Ce", 0, 0, 0), ("O", 0.5, 0.5, 0.5)))
    r["species"] = {"Ce": {"pseudo": "Ce.pbe-spdn-rrkjus.UPF"}, "O": {"pseudo": "O.paw.pbe.z_6.ld1.psl.v0.1.upf"}}
    r["cutoffs"] = {"ecutwfc": 45, "ecutrho": 360}
    r["hubbard"] = {"projector": "ortho-atomic", "u": {"Ce-4f": 4.5}}
    return r


def test_physics_tools(qe, client, advanced):
    h = advanced
    post = lambda path, body: client.post(f"/api/dft/edit/{path}", headers=h, json=body)   # noqa: E731
    r = ceria_toy()
    sc = post("supercell", {"recipe": r, "matrix": [2, 2, 1]})
    assert sc.status_code == 200, sc.text
    big = sc.json()["recipe"]
    assert len(big["structure"]["atoms"]) == 8 and "2x2x1 supercell" in big["name"]
    assert any("folded" in n for n in sc.json()["notes"])
    orders = post("orders", {"recipe": big, "magnitude": 0.4}).json()
    assert [o["kind"] for o in orders["orders"]] == ["FM", "AFM", "AFM"]
    checker = orders["orders"][1]
    m = post("moments", {"recipe": big, "moments": checker["moments"]})
    assert m.status_code == 200, m.text
    mag = m.json()["recipe"]
    assert sorted(mag["species"]) == ["Ce1", "Ce2", "O"] and mag["spin"] == "collinear"
    assert mag["hubbard"]["u"] == {"Ce1-4f": 4.5, "Ce2-4f": 4.5}
    assert sorted(x["m"] for x in m.json()["moments"]) == [-0.4, -0.4, 0, 0, 0, 0, 0.4, 0.4]
    chk = client.post("/api/dft/check", headers=h, json={"recipe": mag}).json()
    assert chk["ok"], [i for i in chk["issues"] if i["level"] == "error"]
    assert "HUBBARD {ortho-atomic}" in chk["inputs"]["scf.in"] and "U Ce1-4f 4.5" in chk["inputs"]["scf.in"]
    import re
    assert sorted(re.findall(r"starting_magnetization\(\d\) = (\S+)", chk["inputs"]["scf.in"])) == ["-0.4", "0.4"]
    assert "nspin = 2" in chk["inputs"]["scf.in"]
    view = client.post("/api/dft/structure/view", headers=h, json={"recipe": mag}).json()
    assert sorted(s["moment"] for s in view["sites"] if s["symbol"] == "Ce") == [-0.4, -0.4, 0.4, 0.4]

    hub = post("hubbard", {"recipe": mag}).json()["species"]
    assert [(x["species"], x["manifold"], x["u"], x["suggested"]) for x in hub] == [
        ("Ce1", "4f", 4.5, 4.5), ("Ce2", "4f", 4.5, 4.5)]
    k = post("kpoints", {"recipe": r}).json()
    assert {"G", "X", "M"} <= {p["label"] for p in k["points"]} and k["dimensionality"] == "3D"
    assert k["standard"][0][4] == "G"

    # what cannot be done says why
    assert post("supercell", {"recipe": r}).status_code == 422
    bad = post("supercell", {"recipe": r, "matrix": [9, 9, 1]})
    assert bad.status_code == 422 and "At most" in bad.json()["detail"]
    bad = post("moments", {"recipe": r, "moments": [3, 0]})
    assert bad.status_code == 422 and "between -1 and 1" in bad.json()["detail"]
    one = post("orders", {"recipe": r}).json()
    assert [o["kind"] for o in one["orders"]] == ["FM"] and "supercell" in one["notes"][0]


def test_base_plan_can_use_them(qe, client, alice):
    r = ceria_toy()
    assert client.post("/api/dft/edit/hubbard", headers=alice, json={"recipe": r}).status_code == 200


def test_hubbard_v_rules_live_and_kept_through_the_species_split(qe, client, advanced):
    """DFT+U+V in the physics tools: /dft/edit/hubbard_v gives each rule's atom pairs and distances (or what is wrong);
    a supercell and a magnetic order split Ce into Ce1 / Ce2, and the V rule follows (one rule per new label)."""
    h = advanced
    post = lambda path, body: client.post(f"/api/dft/edit/{path}", headers=h, json=body)   # noqa: E731
    r = ceria_toy()
    r["hubbard"]["v"] = [{"pair": ["Ce-4f", "O-2p"], "shell": 1, "value": 1.0},
                         {"pair": ["Ce-4f", "O-2p"], "cutoff": 0.5, "value": 0.5}]
    out = post("hubbard_v", {"recipe": r}).json()
    first, empty = out["rules"]
    assert first["pairs"] > 0 and first["error"] is None and len(first["distances"]) == 1
    assert empty["pairs"] == 0 and "no pair" in empty["error"] and not out["issues"]
    bad = dict(r, hubbard=dict(r["hubbard"], v=[{"pair": ["Ce-4f"], "shell": 1, "value": 1}]))
    assert post("hubbard_v", {"recipe": bad}).json()["issues"]
    r["hubbard"]["v"] = r["hubbard"]["v"][:1]
    big = post("supercell", {"recipe": r, "matrix": [2, 1, 1]}).json()["recipe"]
    assert big["hubbard"]["v"] == r["hubbard"]["v"]
    order = [o for o in post("orders", {"recipe": big, "magnitude": 0.4}).json()["orders"] if o["kind"] == "AFM"][0]
    split = post("moments", {"recipe": big, "moments": order["moments"]}).json()["recipe"]
    assert set(split["species"]) >= {"Ce1", "Ce2"}
    assert sorted(tuple(x["pair"]) for x in split["hubbard"]["v"]) == [("Ce1-4f", "O-2p"), ("Ce2-4f", "O-2p")]
    assert all(x["shell"] == 1 and x["value"] == 1.0 for x in split["hubbard"]["v"])
