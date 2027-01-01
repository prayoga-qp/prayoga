# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""docs/guide/RECIPES.md against the code: every field table (marked <!-- fields: NAME -->) lists exactly the fields
the readers accept - the QE recipe (prayoga_dft.qe), the Wannier recipe (prayoga_wannier.recipe), the SKFitter recipe
(prayoga_sk.recipe, with its skfitter.toml key map) and the Properties recipe (prayoga_properties.recipe, with the
calculators and their engines). A field added to the code without the
guide, or left in the guide after the code dropped it, fails here. The SKFitter set-up's tables are checked in
server/tests/test_guide_skfitter_setup.py (they need the server package). The page's examples are checked too."""
import os
import re

import pytest
import yaml

import _paths

import prayoga_dft.qe as Q
import prayoga_dft.qe_phonons as PH
import prayoga_properties as P
from prayoga_properties import recipe as R
import prayoga_sk.recipe as SR
import prayoga_wannier.recipe as W

GUIDE = os.path.join(_paths.ROOT, "docs", "guide", "RECIPES.md")
TEXT = open(GUIDE, encoding="utf-8").read()


def tables(text: str) -> dict:
    """{marker: [[cell, ...], ...]} - the rows (header and separator left out) of the table after each
    <!-- fields: marker --> line."""
    out = {}
    for m in re.finditer(r"<!-- fields: ([a-z0-9_.]+) -->\n((?:\|.*\n)+)", text):
        rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in m.group(2).strip().splitlines()]
        out[m.group(1)] = rows[2:]
    return out


def names(cell: str) -> set:
    return set(re.findall(r"`([^`]+)`", cell))


def first_column(rows) -> set:
    return set().union(*(names(r[0]) for r in rows))


TABLES = tables(TEXT)
SOURCE_QE = open(Q.__file__, encoding="utf-8").read()
SOURCE_PH = open(os.path.join(os.path.dirname(Q.__file__), "qe_phonons.py"), encoding="utf-8").read()


def tuple_before(source: str, marker: str) -> set:
    """The string tuple of the `if k not in (...)` just before `marker` in the source (the reader's own list)."""
    i = source.index(marker)
    m = list(re.finditer(r"not in \(([^)]*)\)", source[:i]))[-1]
    return set(re.findall(r'"([^"]+)"', m.group(1)))


def full_qe():
    r = Q.load_template("hbn")
    r["hubbard"] = {"projector": "ortho-atomic", "u": {"B-2p": 1.0}, "source": "test",
                    "v": [{"pair": ["B-2p", "N-2p"], "shell": 1, "value": 0.5}]}
    n, issues = Q.normalize(r)
    assert not [i for i in issues if i.level == "error"]
    return n


def test_every_table_is_found():
    want = {"qe", "qe.structure", "qe.structure.lattice", "qe.species", "qe.hubbard", "qe.occupations",
            "qe.electrons", "qe.scf", "qe.convergence", "qe.bands", "qe.projwfc", "qe.dos", "qe.spin_texture", "qe.spin_texture.map",
            "qe.relax", "qe.relax.cell", "qe.phonons", "qe.extra", "wannier", "wannier.source", "wannier.windows", "wannier.scdm",
            "wannier.postw90", "wannier.extra", "properties", "properties.source", "properties.calculation",
            "properties.check", "properties.calculators", "skfitter", "skfitter.source", "skfitter.model",
            "skfitter.fit", "skfitter.start", "skfitter.quantities", "skfitter.setup", "skfitter.options"}
    assert set(TABLES) == want


def test_qe_recipe_fields():
    n = full_qe()
    m = re.search(r"known = \{([^}]*)\}", SOURCE_QE)
    assert first_column(TABLES["qe"]) == set(re.findall(r'"([^"]+)"', m.group(1))) == set(n)
    expect = {
        "qe.structure": set(n["structure"]),
        "qe.structure.lattice": tuple_before(SOURCE_QE, 'out.err("lattice.unknown_field"'),
        "qe.species": tuple_before(SOURCE_QE, 'out.err("species.unknown_field"'),
        "qe.hubbard": set(n["hubbard"]),
        "qe.occupations": set(n["occupations"]),
        "qe.electrons": set(n["electrons"]),
        "qe.scf": set(n["scf"]),
        "qe.bands": set(n["bands"]),
        "qe.projwfc": set(Q.DEFAULTS["projwfc"]),
        "qe.dos": tuple_before(SOURCE_QE, 'out.err("dos.unknown_field"'),
        "qe.spin_texture": tuple_before(SOURCE_QE, 'out.err("spin_texture.unknown_field", f"spin_texture.{k}"'),
        "qe.spin_texture.map": tuple_before(SOURCE_QE, 'out.err("spin_texture.unknown_field", f"spin_texture.map.'),
        "qe.relax": tuple_before(SOURCE_QE, 'out.err("relax.unknown_field", f"relax.{k}"'),
        "qe.relax.cell": set(Q.CELL_DEFAULTS),
        "qe.phonons": set(PH.COMMON_FIELDS + PH.DFPT_FIELDS + PH.FD_FIELDS),
    }
    for marker, want in expect.items():
        assert first_column(TABLES[marker]) == want, marker
    extra = {r[0].strip("`"): names(r[1]) for r in TABLES["qe.extra"]}
    assert extra == {nl: set(keys) for nl, keys in Q.EXTRA_KEYS.items()}


def test_qe_reader_refuses_what_the_guide_does_not_list():
    r = Q.load_template("hbn")
    r["zz_not_a_field"] = 1
    r["electrons"] = {"zz_not_a_field": 1}
    codes = {i.code for i in Q.normalize(r)[1]}
    assert {"unknown_field", "electrons.unknown_field"} <= codes


def wannier_full():
    r = {"format": W.FORMAT, "version": 1, "seed": "x", "source": {"dft_run": "job"}, "mesh": [2, 2, 2],
         "projections": {"Si": ["sp3"]}, "windows": {"outer": [-5.0, 5.0], "frozen": [-5.0, 0.0]},
         "postw90": {"keep_files": True}}
    n, issues = W.normalize(r)
    assert not [i for i in issues if i.level == "error"], issues
    return n


def test_wannier_recipe_fields():
    n = wannier_full()
    assert first_column(TABLES["wannier"]) == set(n) == set(W.FIELDS)
    assert first_column(TABLES["wannier.source"]) == set(W.SOURCES)
    src = open(W.__file__, encoding="utf-8").read()
    assert first_column(TABLES["wannier.windows"]) == {"outer", "frozen", "projectability"}
    assert re.search(r'for key in \("outer", "frozen"\)', src) and 'win.get("projectability")' in src
    m = re.search(r"set\(scdm\) - \{([^}]*)\}", src)
    assert first_column(TABLES["wannier.scdm"]) == set(re.findall(r'"([^"]+)"', m.group(1)))
    assert first_column(TABLES["qe.convergence"]) == set(Q.LADDER_KEYS)
    assert first_column(TABLES["wannier.postw90"]) == set(W.POSTW90_FLAGS)
    assert names(TABLES["wannier.extra"][0][1]) == set(W.EXTRA_KEYWORDS)
    assert set(W.DEFAULTS["iterations"]) == {"disentangle", "localise"}             # named in the top table
    assert set(W.DEFAULTS["options"]) == {"use_ws_distance", "guiding_centres"}


def test_properties_recipe_fields():
    assert first_column(TABLES["properties"]) == set(R.TOP_KEYS)
    assert first_column(TABLES["properties.source"]) == set(R.SOURCE_KEYS)
    assert first_column(TABLES["properties.calculation"]) == set(R.CALC_KEYS)
    assert first_column(TABLES["properties.check"]) == set(R.CHECK_KEYS)
    rows = {r[0].strip("`"): (r[1], tuple(e.strip() for e in r[2].split(","))) for r in TABLES["properties.calculators"]}
    assert rows == {c.id: (c.family, tuple(c.engines)) for c in P.calculators()}


def test_skfitter_recipe_fields():
    assert first_column(TABLES["skfitter"]) == set(SR.FIELDS)
    src = {r[0].strip("`"): names(r[1]) for r in TABLES["skfitter.source"]}
    assert set(src) == set(SR.SOURCE_FIELDS)
    assert set().union(*(set(k) for k in SR.FILE_KEYS.values())) <= src["files"]
    assert src["extra"] - {"[dft.extra]"} == set(SR.EXTRA_FIELDS)
    for marker, keys in (("skfitter.model", SR.MODEL_KEYS), ("skfitter.fit", SR.FIT_KEYS)):
        rows = TABLES[marker]
        assert first_column(rows) == set(keys), marker
        for r in rows:                                     # the set-up (workflow) names, where the row gives them
            if names(r[1]):
                assert names(r[1]) == {keys[k] for k in names(r[0])}, (marker, r)
    assert first_column(TABLES["skfitter.start"]) == set(SR.START_FIELDS)
    assert first_column(TABLES["skfitter.quantities"]) == set(SR.QUANTITIES)


def blocks(heading: str) -> list:
    part = TEXT.split(f"## {heading}", 1)[1].split("\n## ", 1)[0]
    return [yaml.safe_load(b) for b in re.findall(r"```yaml\n(.*?)```", part, re.S)]


def test_the_examples_on_the_page_read():
    qe = blocks("Quantum ESPRESSO recipe")[0]
    assert not [i for i in Q.normalize(qe)[1] if i.level == "error"]
    wan = blocks("Wannier recipe")[0]                            # its source is set by the step it runs from
    assert {i.code for i in W.normalize(wan)[1] if i.level == "error"} == {"source"}
    folder = os.path.join(_paths.ROOT, "examples", "wannier", "wannier-iron-soc")
    real = W.load_recipe(os.path.join(folder, "recipe.json"))
    assert W.normalize(wan)[0] == W.normalize(real)[0]           # the page shows the illustrative project's recipe
    prop = blocks("Properties recipe")[0]
    file = R.load_recipe(os.path.join(folder, "properties_recipe.yaml"))
    assert (prop["name"], prop["source"]) == (file["name"], file["source"])
    assert prop["calculations"][0]["check"] == file["calculations"][0]["check"]
    first = file["calculations"][0]
    assert {k: first["inputs"][k] for k in prop["calculations"][0]["inputs"]} == prop["calculations"][0]["inputs"]
    sk = blocks("SKFitter recipe")[0]                              # Graphene-on-hBN's, shortened
    folder = os.path.join(_paths.ROOT, "examples", "skfitter", "graphene-on-hbn")
    assert not [i for i in SR.check_recipe(sk, base_dir=folder) if i.level == "error"]
    real = SR.load_recipe(os.path.join(folder, "skfitter_recipe.yaml"))
    assert SR.normalize(sk, folder)["model"] == SR.normalize(real, folder)["model"]
    assert {k: real["fit"][k] for k in sk["fit"]} == sk["fit"]
    assert (sk["seed"], sk["source"]["files"], sk["start"]) == (real["seed"], real["source"]["files"], real["start"])
    by_q = {c["quantity"]: c for c in real["checks"]}
    assert all((c["value"], c["abs"]) == (by_q[c["quantity"]]["value"], by_q[c["quantity"]]["abs"])
               for c in sk["checks"])


def test_links_and_footer():
    for target in re.findall(r"\]\((\.\./[^)#]+)", TEXT):
        assert os.path.isfile(os.path.normpath(os.path.join(os.path.dirname(GUIDE), target))), target
    img = re.search(r'<img src="([^"]+)"', TEXT).group(1)
    assert os.path.isfile(os.path.normpath(os.path.join(os.path.dirname(GUIDE), img)))
