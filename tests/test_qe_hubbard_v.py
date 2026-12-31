# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""DFT+U+V in the QE recipe (prayoga_dft.hubbard_v): hubbard.v rules -> pw.x V lines in QE's numbering of the 3x3x3
supercell, checked against pw.x's own neighbour table (NiO AFM-II, 4 atoms: fixtures/qe_hubbard_v/
nio_pw76_v_table.txt, printed by pw.x 7.6 for 'U Ni1-3d / Ni2-3d 6.2' and the Ni -> O V lines); the recipe checks;
the import of V lines as rules; and every recipe without V writing the same pw.x input as before (golden hashes of 83
templates and illustrative recipes, made at main 832b881). Slow (pw.x and the NiO pseudopotentials in
PRAYOGA_NIO_PSEUDO): a one-iteration pw.x run whose table equals the pairs written."""
import glob
import hashlib
import json
import os
import shutil
import subprocess

import numpy as np
import pytest

import _paths

import prayoga_dft.hubbard_v as H
import prayoga_dft.qe as Q

ROOT = _paths.ROOT
FIX = os.path.join(ROOT, "tests", "fixtures", "qe_hubbard_v")
NIO = os.path.join(ROOT, "examples", "dft", "dft-nio", "recipe.json")


def nio(**hub):
    r = {"format": "prayog-qe-recipe", "version": 1, "name": "NiO AFM-II",
         "structure": {"lattice": {"ibrav": 0, "vectors": [[-2.0885, 2.0885, 0.0], [0.0, -2.0885, 2.0885],
                                                           [2.0885, 2.0885, 4.177]]},
                       "positions": "crystal", "atoms": [["Ni1", 0, 0, 0], ["Ni2", 0.5, 0, 0.5],
                                                         ["O", 0.25, 0.5, 0.25], ["O", 0.75, 0.5, 0.75]]},
         "species": {"Ni1": {"pseudo": "ni_pbe_v1.4.uspp.F.UPF", "starting_magnetization": 0.5},
                     "Ni2": {"pseudo": "ni_pbe_v1.4.uspp.F.UPF", "starting_magnetization": -0.5},
                     "O": {"pseudo": "O.pbe-n-kjpaw_psl.0.1.UPF"}},
         "spin": "collinear", "cutoffs": {"ecutwfc": 30, "ecutrho": 240},
         "occupations": {"kind": "smearing", "smearing": "mv", "degauss": 0.01}, "scf": {"kmesh": [2, 2, 2]},
         "bands": {"nbnd": 40, "path": {"units": "crystal_b", "points": [[0, 0, 0, 5, "G"], [0.5, 0, 0, 1, "X"]]}},
         "hubbard": {"projector": "ortho-atomic", "u": {"Ni1-3d": 6.2, "Ni2-3d": 6.2}, **hub}}
    return r


V_NIO = [{"pair": ["Ni1-3d", "O-2p"], "shell": 1, "value": 1.0}, {"pair": ["Ni2-3d", "O-2p"], "shell": 1, "value": 1.0}]


def test_supercell_numbering_is_qes():
    order = H.supercell_order(4)
    assert order[:4] == [(0, (0, 0, 0)), (1, (0, 0, 0)), (2, (0, 0, 0)), (3, (0, 0, 0))]
    assert order[4] == (0, (-1, -1, -1)) and order[8] == (0, (-1, -1, 0)) and len(order) == 4 * 27
    assert order[4 + 13 * 4] == (0, (0, 0, 1))                 # (0, 0, 0) left out: (0, 0, 1) is block 13


def test_nio_pairs_equal_pw_x_table():
    n, issues = Q.normalize(nio(v=V_NIO))
    assert not Q.errors(issues)
    pairs = H.v_pairs(n)
    assert len(pairs) == 24 and {round(d, 4) for *_, d in pairs} == {2.0885}          # 6 O per Ni, both ways
    assert [p[:4] for p in pairs[:2]] == [("Ni1-3d", "O-2p", 1, 3), ("Ni1-3d", "O-2p", 1, 8)]
    table = open(os.path.join(FIX, "nio_pw76_v_table.txt"), encoding="utf-8").read()
    got = H.read_v_table(table)
    assert {k for k, (d, v) in got.items() if v[0]} == {(i, j) for _, _, i, j, _, _ in pairs}
    assert all(abs(d - 2.0885) < 1e-4 for d, _ in got.values())
    assert H.compare_with_run(n, table) == []
    n2, _ = Q.normalize(nio(v=[dict(V_NIO[0], value=1.5), V_NIO[1]]))
    assert any("pw.x has 1.0 eV, the recipe 1.5 eV" in m for m in H.compare_with_run(n2, table))


def test_pw_input_has_the_v_lines_after_the_u_lines():
    files = Q.render_inputs(nio(v=V_NIO, source="test values"), prefix="nio", outdir="./tmp", pseudo_dir="./")
    card = files["scf.in"].split("HUBBARD {ortho-atomic}\n")[1].split("K_POINTS")[0].splitlines()
    assert card[:2] == ["  U Ni1-3d 6.2", "  U Ni2-3d 6.2"] and card[2] == "  V Ni1-3d O-2p 1 3 1.0"
    assert sum(ln.startswith("  V ") for ln in card) == 24 and "  V O-2p Ni1-3d 3 1 1.0" in card
    assert files["qe_bands.in"].count("\n  V ") == 24 and "HUBBARD" not in files["projwfc.in"]


def test_recipe_checks():
    def codes(**hub):
        return {(i.level, i.code) for i in Q.check_recipe(nio(**hub))}
    assert ("note", "hubbard.v") in codes(v=V_NIO) and not any(c[0] == "error" for c in codes(v=V_NIO))
    assert ("warning", "hubbard.v.split") in codes(v=V_NIO[:1])                       # Ni2 has U, no V
    assert ("error", "hubbard.v.pairs") in codes(v=[{"pair": ["Ni1-3d", "O-2p"], "cutoff": 1.5, "value": 1}])
    far = [{"pair": ["Ni1-3d", "Ni2-3d"], "cutoff": 9.0, "value": 0.1}]
    msg = [i.message for i in Q.check_recipe(nio(v=far)) if i.code == "hubbard.v.pairs"][0]
    assert "beyond the 3x3x3 supercell" in msg
    assert ("error", "hubbard.v.reach") in codes(v=[{"pair": ["Ni1-3d", "O-2p"], "shell": 1, "cutoff": 2, "value": 1}])
    assert ("error", "hubbard.v.unknown_field") in codes(v=[dict(V_NIO[0], i=1)])
    assert ("error", "hubbard.manifold") in codes(v=[{"pair": ["Fe-3d", "O-2p"], "shell": 1, "value": 1}])
    assert ("error", "hubbard.unknown_field") in codes(v=V_NIO, J0={"Ni1-3d": 1})
    r = nio(v=V_NIO)
    r["hubbard"]["projector"] = "norm-atomic"
    r["relax"] = {}
    assert ("error", "hubbard.projector") in {(i.level, i.code) for i in Q.check_recipe(r)}
    n, _ = Q.normalize(nio(v=V_NIO, source="arXiv 2205.02972"))
    assert n["hubbard"]["source"] == "arXiv 2205.02972" and n["hubbard"]["v"][0] == V_NIO[0]
    only_v = nio(v=V_NIO)
    only_v["hubbard"]["u"] = {}
    assert not Q.errors(Q.check_recipe(only_v))                                       # V alone: a valid card


def test_import_reads_v_lines_as_rules():
    scf = Q.render_inputs(nio(v=V_NIO), prefix="nio", outdir="./tmp", pseudo_dir="./")["scf.in"]
    rec, issues = Q.recipe_from_pw_inputs(scf)
    assert rec["hubbard"]["v"] == V_NIO and not [i for i in issues if "hubbard" in i.code]
    one_way = "\n".join(ln for ln in scf.splitlines() if not ln.startswith("  V O-2p"))
    assert Q.recipe_from_pw_inputs(one_way)[0]["hubbard"]["v"] == V_NIO              # one direction (QE's input)
    odd = scf.replace("  V Ni1-3d O-2p 1 3 1.0\n", "")                               # not a whole shell
    rec, issues = Q.recipe_from_pw_inputs(odd)
    assert any(i.code == "import.hubbard_v" for i in issues) and any("cutoff" in r for r in rec["hubbard"]["v"])


def _golden_hashes(rec):
    rec = json.loads(json.dumps(rec))
    if not (rec.get("bands") or {}).get("nbnd") or rec["bands"].get("nbnd") == "auto":
        rec.setdefault("bands", {})["nbnd"] = 40
    if (rec.get("dos") or {}).get("nbnd") == "auto":
        rec["dos"]["nbnd"] = 40
    files = Q.render_inputs(rec, prefix="golden", outdir="./tmp", pseudo_dir="./pseudo")
    return {k: hashlib.sha256(v.encode()).hexdigest() for k, v in sorted(files.items())}


def test_recipes_without_v_write_the_same_input_as_before():
    """Golden: every template and illustrative QE recipe (none has V) gives byte for byte the pw.x inputs of
    main 832b881 (before DFT+U+V); folders missing in this checkout are skipped."""
    golden = json.load(open(os.path.join(FIX, "golden_inputs.json"), encoding="utf-8"))
    checked = 0
    for name, want in golden.items():
        if name.startswith("template:"):
            rec = Q.load_template(name.split(":", 1)[1])
        else:
            path = os.path.join(ROOT, *name.split("/"))
            if not os.path.isfile(path):
                continue
            rec = Q.load_recipe(path)
        assert _golden_hashes(rec) == want, name
        checked += 1
    assert checked >= sum(k.startswith("template:") for k in golden) > 0


PSEUDO = os.environ.get("PRAYOGA_NIO_PSEUDO")


@pytest.mark.skipif(not (shutil.which("pw.x") and PSEUDO and os.path.isfile(os.path.join(
    PSEUDO or "", "ni_pbe_v1.4.uspp.F.UPF"))), reason="pw.x and PRAYOGA_NIO_PSEUDO (ni_pbe_v1.4.uspp.F.UPF, "
                                                     "O.pbe-n-kjpaw_psl.0.1.UPF)")
def test_pw_x_reads_the_pairs_written(tmp_path):
    """U on Ni and O, V Ni-O from the published set's shape: one SCF iteration (low cutoffs) - pw.x accepts the card
    and its neighbour table is the pairs written (both directions)."""
    r = nio(v=[dict(V_NIO[0], value=3.15), dict(V_NIO[1], value=3.15)])
    r["hubbard"]["u"] = {"Ni1-3d": 7.65, "Ni2-3d": 7.65, "O-2p": 2.52}
    r["electrons"] = {"conv_thr": 1e-6}
    scf = Q.render_inputs(r, prefix="nio", outdir="./tmp", pseudo_dir=PSEUDO)["scf.in"]
    scf = scf.replace("&ELECTRONS\n", "&ELECTRONS\n  electron_maxstep = 1\n")
    (tmp_path / "scf.in").write_text(scf, encoding="utf-8")
    out = subprocess.run(["pw.x", "-in", "scf.in"], cwd=tmp_path, capture_output=True, text=True, timeout=1200,
                         env={**os.environ, "OMP_NUM_THREADS": "1"}).stdout
    assert "JOB DONE" in out, out[-2000:]
    n, _ = Q.normalize(r)
    assert H.compare_with_run(n, out) == []
    assert len(H.read_v_table(out)) >= 24


def test_rules_follow_species_split_and_removal():
    assert H.relabel_rules([V_NIO[0]], {"Ni1": "Ni", "Ni2": "Ni", "O": "O"}) == []          # Ni1 no longer a source
    rules = H.relabel_rules([{"pair": ["Ni-3d", "O-2p"], "shell": 1, "value": 3.15}], {"Ni1": "Ni", "Ni2": "Ni", "O": "O"})
    assert rules == [{"pair": ["Ni1-3d", "O-2p"], "shell": 1, "value": 3.15},
                     {"pair": ["Ni2-3d", "O-2p"], "shell": 1, "value": 3.15}]
    from prayoga_dft.qe_defects import _keep_hubbard
    out = {"hubbard": {"projector": "atomic", "u": {"Ni1-3d": 6}, "v": rules}}
    _keep_hubbard(out, {"Ni1": {}, "O": {}})                       # Ni2 gone (e.g. a defect cell without it)
    assert out["hubbard"]["v"] == rules[:1] and out["hubbard"]["u"] == {"Ni1-3d": 6}
    n, _ = Q.normalize(nio(v=V_NIO + [{"pair": ["Ni1-3d", "O-2p"], "cutoff": 1.0, "value": 1}]))
    rows = H.rule_summary(n)
    assert rows[0] == {"pairs": 12, "distances": [2.0885], "error": None} and "nearest is 2.088" in rows[2]["error"]


def test_hubbard_moments_from_the_scf_output():
    """The moments on the Hubbard projectors: the last occupation block of each Hubbard atom (pw.x 7.5)."""
    import prayoga_dft.qe_run as R
    text = ""
    for it, (m1, up) in enumerate(((1.70, 4.95), (1.64613, 4.96845))):
        text += ("     =================== HUBBARD OCCUPATIONS ===================\n"
                 "     ------------------------ ATOM    1 ------------------------\n"
                 f"     Tr[ns(  1)] (up, down, total) =   {up:.5f}  {up - m1:.5f}  {2 * up - m1:.5f}\n"
                 f"     Atomic magnetic moment for atom   1 = {m1:10.5f}\n     SPIN  1\n"
                 "     Tr[ns(  3)] (up, down, total) =   2.37860  2.37860  4.75719\n"
                 "     Atomic magnetic moment for atom   3 =  -0.00000\n")
    norm = {"hubbard": {"projector": "ortho-atomic"},
            "structure": {"atoms": [{"species": "Ni1"}, {"species": "Ni2"}, {"species": "O"}, {"species": "O"}]}}
    h = R.hubbard_moments(text, norm)
    assert [(a["atom"], a["label"], a["moment"]) for a in h["atoms"]] == [(1, "Ni1", 1.64613), (3, "O", -0.0)]
    assert h["projector"] == "ortho-atomic" and "ortho-atomic" in h["definition"]
    assert R.hubbard_moments("no Hubbard here") is None
    out = os.path.join(ROOT, "examples", "dft", "dft-nio", "qe_scf.out")
    if os.path.isfile(out):                              # dft-nio (U 6.2 eV on Ni 3d): 1.714 on the projectors
        h = R.hubbard_moments(open(out, encoding="utf-8", errors="replace").read())
        assert [round(a["moment"], 3) for a in h["atoms"]] == [1.714, -1.714]
