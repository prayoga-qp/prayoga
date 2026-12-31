# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The numbers the user guides (docs/guide/) quote from the illustrative projects are the projects' own: each fact is
a text in the guide and the text it comes from in an example's files (GUIDE.md, example.json, a recipe). A changed
example (or guide) fails here until both say the same. Skipped where the examples are not in the checkout."""
import os

import pytest

import _paths

ROOT = _paths.ROOT
GUIDE = os.path.join(ROOT, "docs", "guide")
EX = os.path.join(ROOT, "examples")

FACTS = [   # (guide, text in the guide, example file, text in it)
    ("PROPERTIES.md", "6√3 t2 ≈ **1.04 eV**", "properties/props-haldane/GUIDE.md", "6√3 t2 ≈ **1.04 eV**"),
    ("PROPERTIES.md", "**C = −1**; each valley carries about −½", "properties/props-haldane/GUIDE.md", "**C = −1**; each valley carries about −½"),
    ("PROPERTIES.md", "σ_xy = +1 e²/h", "properties/props-haldane/GUIDE.md", "σ_xy = +1 e²/h"),
    ("PROPERTIES.md", "(1.64 / 0.44 eV)", "properties/props-haldane/GUIDE.md", "(1.64 / 0.44 eV)"),
    ("PROPERTIES.md", "3√3 t2 = 0.52 eV", "properties/props-haldane/GUIDE.md", "0.52 eV"),
    ("PROPERTIES.md", "t1 = −2.7 eV, t2 = 0.1 eV, φ = 90°, M = 0", "properties/props-haldane/example.json",
     "t1 = −2.7 eV, t2 = 0.1 eV, φ = 90°, M = 0"),
    ("PROPERTIES.md", "**−750 ± 10 S/cm**", "wannier/wannier-iron-soc/properties_recipe.yaml", "value: -750.0"),
    ("PROPERTIES.md", "−629.35", "wannier/wannier-iron-soc/properties_recipe.yaml", "value: -629.35"),
    ("PROPERTIES.md", "C = 2, σ_xy = −2 e²/h", "properties/props-graphene-qah/example.json", "C = 2"),
    ("DFT.md", "**0.575 eV, indirect**", "dft/dft-si/GUIDE.md", "0.575 eV"),
    ("DFT.md", "about 85 % of\nthe way to X", "dft/dft-si/GUIDE.md", "about 85 % of the way to X"),
    ("DFT.md", "a 38 s run on 4 processes", "dft/dft-si/GUIDE.md", "7.5 on 4 processes"),
    ("DFT.md", "Si.pbe-n-rrkjus_psl.1.0.0.UPF, cutoffs 30 / 240 Ry, an 11 × 11 × 11 SCF mesh, 12\nbands", "dft/dft-si/GUIDE.md", "| Cutoffs | 30 / 240 Ry |"),
    ("DFT.md", "measured 1.17 eV", "dft/dft-si/GUIDE.md", "Experiment 1.17 eV"),
    ("DFT.md", "(2.25 μB per atom)", "dft/dft-fe/summary.json", "\"total_magnetization\": 2.25"),
    ("WANNIER.md", "**18 × 18 × 1**", "wannier/wannier-graphene-pz/GUIDE.md", "| Mesh | 18 × 18 × 1 |"),
    ("WANNIER.md", "outer **−25 … 15 eV**", "wannier/wannier-graphene-pz/GUIDE.md", "| Outer window | −25 … 15 eV |"),
    ("WANNIER.md", "frozen **E_F ± 2.5 eV**", "wannier/wannier-graphene-pz/GUIDE.md", "| Frozen window | E_F ± 2.5 eV |"),
    ("WANNIER.md", "Graphene: **24 meV** along the path", "wannier/wannier-graphene-pz/GUIDE.md", "agree to 24 meV along the"),
    ("WANNIER.md", "two equal functions of **1.44 Å²**", "wannier/wannier-graphene-pz/GUIDE.md", "two equal functions of 1.44 Å²"),
    ("WANNIER.md", "from 2.8 eV to below 1 meV at about 26 Å", "wannier/wannier-graphene-pz/GUIDE.md", "below 1 meV at about 26 Å"),
    ("NEGF.md", "**T = 1 from −1.33 to 1.33 eV**", "negf/negf-zigzag-ribbon/GUIDE.md", "**T = 1 from −1.33 to 1.33 eV.**"),
    ("NEGF.md", "**3 (from 1.33 eV), 5 (from 2.06 eV), 7 (from 2.54 eV)**", "negf/negf-zigzag-ribbon/GUIDE.md",
     "3 (from 1.33 eV), 5 (from 2.06 eV), 7 (from 2.54 eV)"),
    ("NEGF.md", "width **8 cells** along a2\n(8 chains, 16 atoms)", "negf/negf-zigzag-ribbon/GUIDE.md", "8 cells along a2 (8 zigzag chains, 16 atoms)"),
    ("NEGF.md", "±0.27 μB", "negf/negf-zigzag-magnetism/example.json", "±0.27 μB"),
    ("SKFITTER.md", "a gap of **32 meV** at K", "skfitter/graphene-on-hbn/GUIDE.md", "a gap of **32 meV** at K"),
    ("SKFITTER.md", "**4 meV** near E_F, gap at K **33 meV** (DFT 32)", "skfitter/graphene-on-hbn/GUIDE.md",
     "**4 meV** near E_F, gap at K **33 meV** (DFT 32)"),
    ("SKFITTER.md", "Weights: bands near E_F × 10 (within 1 eV), high-symmetry points × 10",
     "skfitter/graphene-on-hbn/GUIDE.md", "Weights: bands near E_F × 10 (within 1 eV), high-symmetry points × 10"),
    ("SKFITTER.md", "**pz** on B, N and both C", "skfitter/graphene-on-hbn/GUIDE.md", "B, N, C: **pz**"),
    ("SKFITTER.md", "about **140 meV**", "skfitter/MnTe-altermagnet/GUIDE.md", "about **140 meV**"),
    ("SKFITTER.md", "**δ(Mn, d) ≈ 7 eV**", "skfitter/MnTe-altermagnet/GUIDE.md", "**δ(Mn, d) ≈ 7 eV**"),
    ("RECIPES.md", "{quantity: errors_meV.rmse, value: 137.57, abs: 20.64", "skfitter/MnTe-altermagnet/skfitter_recipe.yaml",
     "value: 137.57\n  abs: 20.64"),
    ("RECIPES.md", "{quantity: edges_eV.dft.gap, value: 1.2443, abs: 0.001", "skfitter/MnTe-altermagnet/skfitter_recipe.yaml",
     "value: 1.2443\n  abs: 0.001"),
    ("RECIPES.md", "initial: {e_orbit0_Mn_s: 6.0, delta_spin_Mn_d: 4.0}", "skfitter/MnTe-altermagnet/skfitter_recipe.yaml",
     "e_orbit0_Mn_s: 6.0\n    delta_spin_Mn_d: 4.0"),
    ("RECIPES.md", "sha256: {vasprun: 63d03a7f05a1", "skfitter/MnTe-altermagnet/skfitter_recipe.yaml", "vasprun: 63d03a7f05a1"),
]


@pytest.mark.parametrize("guide, said, source, there", FACTS, ids=[f"{g}:{s[:30]}" for g, s, _, _ in FACTS])
def test_guide_numbers_are_the_examples(guide, said, source, there):
    with open(os.path.join(GUIDE, guide), encoding="utf-8") as fh:
        assert said in fh.read(), f"{guide} no longer says {said!r}: update FACTS with the guide"
    path = os.path.join(EX, source)
    if not os.path.isfile(path):
        pytest.skip(f"examples/{source} not in this checkout")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if path.endswith(".json"):                          # the same text whether the file escapes non-ASCII or not
        import json
        text = json.dumps(json.loads(text), ensure_ascii=False)
    assert there in text, f"examples/{source} no longer says {there!r}: the guide {guide} quotes it"
