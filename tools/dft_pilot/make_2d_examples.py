# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Build the 2D illustrative projects (examples/dft/dft-2d-<case>/) from the export of their runs
(tools/dft_pilot/export_2d_examples.py -> build/twod-examples.zip):

    python tools/dft_pilot/make_2d_examples.py build/twod-examples.zip [--out examples/dft]

Each folder holds the run the project shows at the top and the other runs in sub-folders (example.json "runs"), so
that they open together and can be compared; every file over 200 kB gzipped; the projections kept for the run shown
only (weights to 4 places); example.json and GUIDE.md from the text below with the numbers of the runs (the band
edges read by run_2d_examples.py, saved as twod_<case>.json).
"""
import argparse
import gzip
import json
import os
import shutil
import sys
import zipfile

GZIP_ABOVE = 200_000
RUN_FILES = ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_projwfc_down", "provenance.json")
TITLES = {"mono": "Monolayer", "bi": "Bilayer (2H stacking)", "bulk": "Bulk (2H)",
          "mos2": "MoS2 with spin-orbit coupling", "mose2": "MoSe2 with spin-orbit coupling",
          "ws2": "WS2 with spin-orbit coupling", "wse2": "WSe2 with spin-orbit coupling",
          "wse2_nosoc": "WSe2 without spin-orbit coupling",
          "bi3r_soc": "3R bilayer with spin-orbit coupling", "bi2h_soc": "2H bilayer with spin-orbit coupling",
          "bi3r": "3R bilayer", "bi2h": "2H bilayer"}
EXP_GAP = {"mono": 1.9, "bi": 1.6, "bulk": 1.29}
EXP_SPLIT = {"mos2": 0.15, "mose2": 0.20, "ws2": 0.40, "wse2": 0.43}

CASES = {
    "mos2_layers": {
        "id": "dft-2d-mos2-layers", "order": 13, "main": "bi", "name": "MoS2 from one layer to the bulk",
        "material": "MoS2: monolayer (3 atoms), bilayer (6 atoms, 2H stacking) and bulk 2H (6 atoms)",
        "speciality": ["2D", "Layers", "Direct and indirect gap", "Band edges"],
        "summary": "Why a single layer of MoS2 glows and the bulk crystal does not: adding layers moves the valence "
                   "band top from K to Γ and makes the gap indirect, while the gap at K hardly changes.",
        "experiment_text": "photoluminescence (Mak et al. 2010; Splendiani et al. 2010): the monolayer has a direct gap "
                           "(optical, about 1.9 eV) and glows strongly; the bilayer is indirect (about 1.6 eV); the "
                           "bulk is indirect, 1.29 eV",
        "tries": [{"id": "soc", "title": "The bilayer with spin-orbit coupling", "about": "The 2H bilayer has "
                   "inversion symmetry, so every band stays spin-degenerate - yet the valence band at K still splits "
                   "(by about 0.17 eV): spin-orbit coupling and the coupling between the layers together.",
                   "change": {"spin": "soc"}},
                  {"id": "dos", "title": "With the density of states", "about": "Where the S p and Mo d states lie "
                   "in the bilayer.", "change": {"dos": True}}],
    },
    "mos2_stacking": {
        "id": "dft-2d-mos2-stacking", "order": 15, "main": "bi3r_soc", "name": "MoS2 bilayers: how stacking decides the spin",
        "material": "MoS2 bilayers (6 atoms) in 2H and 3R stacking, each with and without spin-orbit coupling",
        "speciality": ["2D", "Stacking", "Inversion symmetry", "Spin-orbit coupling", "Valleys"],
        "summary": "The same two layers, stacked two ways: rotated (2H) the bilayer has an inversion centre and every "
                   "band stays spin-degenerate; shifted (3R) it has none, and the spin-split, valley-locked bands of the "
                   "monolayer survive.",
        "experiment_text": "spin-resolved photoemission finds spin-split, spin-polarised valence bands at K in 3R MoS2 "
                           "(Suzuki et al. 2014), none in 2H; 3R bilayers give a strong second-harmonic signal, 2H "
                           "bilayers almost none (inversion symmetry); the two stackings have nearly the same gap",
        "tries": [{"id": "kmesh", "title": "A denser k-mesh (18 × 18 × 1)", "about": "Do the splittings of 3R, and the "
                   "degeneracy of 2H, depend on the SCF mesh? (They should not: the degeneracy is exact by symmetry.)",
                   "change": {"set": {"scf.kmesh": [18, 18, 1]}}},
                  {"id": "dos", "title": "With the density of states", "about": "The Mo d and S p character of the "
                   "bands near the gap.", "change": {"dos": True}}],
    },
    "tmd_soc": {
        "id": "dft-2d-tmd-soc", "order": 14, "main": "wse2", "name": "TMD monolayers: spin-orbit coupling and valleys",
        "material": "MoS2, MoSe2, WS2 and WSe2 monolayers (3 atoms each) with spin-orbit coupling; WSe2 without it",
        "speciality": ["2D", "Spin-orbit coupling", "Valleys", "Fully relativistic", "Family trend"],
        "summary": "The valence band at K splits by spin-orbit coupling - 0.15 eV in MoS2, three times more in WSe2: "
                   "the spin-valley locking behind valleytronics, compared across the four classic TMD monolayers.",
        "experiment_text": "the splitting of the A and B excitons (optical absorption and reflectance), about 0.15 eV "
                           "(MoS2), 0.20 eV (MoSe2), 0.40 eV (WS2) and 0.43 eV (WSe2); all four monolayers have a "
                           "direct gap at K (bright photoluminescence)",
        "tries": [{"id": "strain", "title": "1 % larger (all lengths × 1.01)", "about": "In PBE the conduction band "
                   "minima at K and at Λ lie within a few tens of meV: does stretching move the minimum back to K and "
                   "make the gap direct? (The cell's height and the vacuum grow too; only the in-plane change "
                   "matters.)", "change": {"scale": 1.01}},
                  {"id": "dos", "title": "With the density of states", "about": "The W d and Se p character of the "
                   "split bands.", "change": {"dos": True}}],
    },
}


def check_line(case, res):
    b = res.get("bands") or {}
    if case == "mos2_layers":
        if not all(k in b for k in ("mono", "bi", "bulk")):
            return "-"
        good = b["mono"]["direct"] and not b["bi"]["direct"] and not b["bulk"]["direct"] and \
            b["mono"]["gap_eV"] > b["bi"]["gap_eV"] > b["bulk"]["gap_eV"]
        return (f"{'OK' if good else 'CHECK'}: monolayer {b['mono']['gap_eV']:.2f} eV direct at K; bilayer "
                f"{b['bi']['gap_eV']:.2f} eV and bulk {b['bulk']['gap_eV']:.2f} eV indirect (Γ → Λ); experiment "
                f"1.9 / 1.6 / 1.29 eV")
    if case == "mos2_stacking":
        if not all(k in b for k in ("bi3r_soc", "bi2h_soc", "bi3r", "bi2h")):
            return "-"
        s3 = max(b["bi3r_soc"]["vb_pair_split_max_eV"], b["bi3r_soc"]["cb_pair_split_max_eV"])
        s2 = max(b["bi2h_soc"]["vb_pair_split_max_eV"], b["bi2h_soc"]["cb_pair_split_max_eV"])
        good = s2 <= 0.005 and s3 >= 0.010
        return (f"{'OK' if good else 'CHECK'}: with spin-orbit coupling 2H stays spin-degenerate (pairs within "
                f"{s2 * 1000:.0f} meV), 3R splits (up to {s3 * 1000:.0f} meV); gaps {b['bi2h']['gap_eV']:.2f} (2H) and "
                f"{b['bi3r']['gap_eV']:.2f} eV (3R)")
    keys = ("mos2", "mose2", "ws2", "wse2")
    if not all(k in b for k in keys):
        return "-"
    good = all(abs(b[k]["vb_split_K_eV"] - EXP_SPLIT[k]) <= 0.05 for k in keys)
    return (f"{'OK' if good else 'CHECK'}: valence-band splitting at K " +
            ", ".join(f"{TITLES[k].split()[0]} {b[k]['vb_split_K_eV']:.3f}" for k in keys) +
            " eV against " + ", ".join(f"{EXP_SPLIT[k]:.2f}" for k in keys) + " eV (A - B excitons)")


def guide(case, meta, res, runs):
    b = res.get("bands") or {}
    L = [f"# {meta['name']}", "", meta["summary"], "", "## What was run", ""]
    for r in runs:
        L.append(f"- **{r['title']}** ({r['atoms']} atoms){': ' + r['note'] if r.get('note') else ''}")
    L += ["", "## Against experiment", "", f"Experiment: {meta['experiment_text']}.", "",
          f"This project: {check_line(case, res)}.", ""]
    if case == "mos2_layers":
        L += ["| | Gap | Valence top | Conduction bottom | Gap at K | E_v(K) − E_v(Γ) | Experiment |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
        for k in ("mono", "bi", "bulk"):
            x = b.get(k) or {}
            if not x:
                continue
            L.append(f"| {TITLES[k]} | {x['gap_eV']:.3f} eV ({'direct' if x['direct'] else 'indirect'}) | {x['vbm_at']} "
                     f"| {x['cbm_at']} | {x.get('gap_at_K_eV', 0):.3f} eV | {x.get('ev_K_minus_G_eV', 0):+.3f} eV | "
                     f"{EXP_GAP[k]} eV |")
        mono, bi, bulk = (b.get(k) or {} for k in ("mono", "bi", "bulk"))
        L += ["", "## What it shows", "",
              "- **The gap at K barely moves** "
              f"({mono.get('gap_at_K_eV', 0):.2f} → {bi.get('gap_at_K_eV', 0):.2f} → {bulk.get('gap_at_K_eV', 0):.2f} eV). "
              "The states at K are Mo d orbitals lying in the plane, held inside each layer: a neighbouring layer "
              "hardly touches them.",
              "- **The valence band at Γ rises** "
              f"(E_v(K) − E_v(Γ) goes {mono.get('ev_K_minus_G_eV', 0):+.2f} → {bi.get('ev_K_minus_G_eV', 0):+.2f} → "
              f"{bulk.get('ev_K_minus_G_eV', 0):+.2f} eV). The state at Γ has Mo d_z² and S p_z character, sticking out of "
              "the layer: two layers couple, their Γ states split, and the upper one becomes the valence band top. "
              "The conduction band at Λ (about half-way from Γ to K) drops for the same reason.",
              "- **So the gap turns indirect** (Γ → Λ) from two layers on, and shrinks. An indirect gap needs a "
              "phonon to emit light; that is why the monolayer's photoluminescence is about 10⁴ times brighter than "
              "the bulk's, the observation that started the field (Mak et al. 2010).",
              "", "## Lessons", "",
              "- PBE gives all three gaps too small (the band-gap problem), but the trend and the change from direct "
              "to indirect are right. The monolayer's 1.9 eV is an *optical* gap: its excitons are bound by about "
              "0.5 eV, so the electronic gap is about 2.4 eV, which semi-local DFT misses even more.",
              "- All three use the experimental bulk structure, the bilayer's layers as far apart as in the bulk "
              "(6.15 Å between the Mo planes). PBE alone binds the layers hardly at all: relaxing the bilayer or the "
              "bulk would need a van der Waals correction (for example DFT-D3), or the layers drift apart and the "
              "gaps grow back towards the monolayer's.",
              "- One cutoff for the three runs (the balanced protocol, SSSP), the same k-mesh in the plane: the "
              "differences come from the layers, not the settings."]
    elif case == "mos2_stacking":
        L += ["| | Gap | Valence top → conduction bottom | Gap at K | Valence at K (meV from its top) | Largest pair "
              "splitting, valence / conduction | At the CBM |", "| --- | --- | --- | --- | --- | --- | --- |"]
        for k in ("bi2h", "bi3r", "bi2h_soc", "bi3r_soc"):
            x = b.get(k) or {}
            if not x:
                continue
            soc = k.endswith("_soc")
            L.append(f"| {TITLES[k]} | {x['gap_eV']:.3f} eV | {x['vbm_at']} → {x['cbm_at']} | {x.get('gap_at_K_eV', 0):.3f} eV | "
                     + (f"{', '.join(f'{round(v * 1000) + 0:+d}' for v in x.get('vb_top4_K_eV') or [])} | "
                        f"{x['vb_pair_split_max_eV'] * 1000:.0f} / {x['cb_pair_split_max_eV'] * 1000:.0f} meV | "
                        f"{x['cbm_pair_split_eV'] * 1000:.0f} meV |" if soc else "- | - | - |"))
        r3, r2 = b.get("bi3r_soc") or {}, b.get("bi2h_soc") or {}
        L += ["", "## What it shows", "",
              "- **Two ways to stack two layers.** In 2H (natural MoS2) the upper layer is rotated by 180°: the "
              "bilayer has an inversion centre (space group P-3m1). In 3R it is shifted instead: both layers point the "
              "same way and there is no inversion centre (P3m1). Without spin-orbit coupling the two give nearly the "
              f"same bands and gaps ({b.get('bi2h', {}).get('gap_eV', 0):.2f} and {b.get('bi3r', {}).get('gap_eV', 0):.2f} eV, both "
              "indirect Γ → Λ).",
              "- **With spin-orbit coupling, symmetry decides.** Time reversal alone gives E(k, ↑) = E(−k, ↓); "
              "inversion adds E(k, ↑) = E(−k, ↑). Together they make every band doubly degenerate at every k - in 2H "
              f"the pairs stay within {max(r2.get('vb_pair_split_max_eV', 0), r2.get('cb_pair_split_max_eV', 0)) * 1000:.0f} meV "
              "along the whole path. In 3R there is no inversion, and the pairs split: up to "
              f"{r3.get('vb_pair_split_max_eV', 0) * 1000:.0f} meV in the valence and {r3.get('cb_pair_split_max_eV', 0) * 1000:.0f} meV "
              f"in the conduction band ({r3.get('cbm_pair_split_eV', 0) * 1000:.0f} meV at the conduction minimum at Λ).",
              "- **At K the two stackings differ even in energy.** The four highest valence states at K, from the top: "
              f"2H {', '.join(f'{round(v * 1000) + 0:+d}' for v in r2.get('vb_top4_K_eV') or [])} meV - two degenerate pairs; "
              f"3R {', '.join(f'{round(v * 1000) + 0:+d}' for v in r3.get('vb_top4_K_eV') or [])} meV - four separate levels. "
              "In 3R each layer keeps the monolayer's spin-orbit ladder (the spin-up and spin-down bands about 0.145 "
              "eV apart), and the two layers' ladders are offset from each other: P3m1 is a polar group, the two "
              "layers are not equivalent, and an interlayer dipole shifts one layer's bands against the other's - the "
              "same polarity that makes rhombohedral bilayers sliding ferroelectrics in experiment. In 2H the "
              "layers are equivalent by inversion and each pair joins spin-up of one layer with spin-down of the "
              "other, so the K valley carries no net spin.",
              "- **The spin is in the spin texture.** Which state carries which spin is not in the energies: the "
              "illustrative project *Spin texture of bilayers: stacking decides* colours these bands by ⟨σz⟩ (bands.x). "
              "In 3R the two highest valence states at K both have σz ≈ −1 (one from each layer), reversed at K′ - the K "
              "valley is spin-polarised, as spin-resolved photoemission finds (Suzuki et al. 2014); in 2H every state is "
              "a degenerate pair, shown grey: the spin of one state is not defined.",
              "", "## Lessons", "",
              "- Stacking is a design parameter: 3R keeps the monolayer's valley physics in thicker crystals (and a "
              "strong second-harmonic response, which grows with the number of layers), while 2H cancels it layer by "
              "layer.",
              "- The layers sit at each polytype's bulk spacing (6.147 Å in 2H, 6.123 Å in 3R), not relaxed: PBE alone "
              "hardly binds the layers (a van der Waals correction would be needed to relax them).",
              "- The four runs use PseudoDojo (the fully relativistic files with spin-orbit coupling) at one cutoff, "
              "so that only the stacking and the coupling differ."]
    else:
        L += ["| | Gap | Valence top → conduction bottom | Gap at K | Valence splitting at K | Conduction splitting at K "
              "| Experiment (A − B) |", "| --- | --- | --- | --- | --- | --- | --- |"]
        for k in ("mos2", "mose2", "ws2", "wse2", "wse2_nosoc"):
            x = b.get(k) or {}
            if not x:
                continue
            soc = k != "wse2_nosoc"
            L.append(f"| {TITLES[k]} | {x['gap_eV']:.3f} eV | {x['vbm_at']} → {x['cbm_at']} | {x.get('gap_at_K_eV', 0):.3f} eV | "
                     + (f"{x['vb_split_K_eV']:.3f} eV | {abs(x['cb_split_K_eV']) * 1000:.0f} meV | {EXP_SPLIT[k]:.2f} eV |"
                        if soc else "- (spin-degenerate) | - | |"))
        ws2, wse2 = b.get("ws2") or {}, b.get("wse2") or {}
        dk = {k: (b[k].get("gap_at_K_eV", 0) - b[k]["gap_eV"]) * 1000 for k in ("ws2", "wse2") if k in b}
        L += ["", "## What it shows", "",
              "- **The valence band at K splits** into two spin-polarised bands. The top of the valence band at K is "
              "made of the metal's d orbitals with angular momentum ±2 in the plane: the spin-orbit coupling of the "
              "heavy atom acts on them fully. Going from Mo (4d) to W (5d) triples the splitting; going from S to Se "
              "adds a little.",
              "- **Spin-valley locking.** Without inversion symmetry the splitting at K and at K′ (the other corner, "
              "not on this path) is opposite: the upper valence band is spin-up at K and spin-down at K′. Circularly "
              "polarised light excites one valley only - the basis of valleytronics. The illustrative project *Spin "
              "texture: locked valleys and a broken mirror* runs WSe2 along Γ-K-M-K′-Γ with the spin texture: the top "
              "valence state has ⟨σz⟩ −0.998 at K and +0.998 at K′.",
              "- **The conduction band at K splits much less** (a few to a few tens of meV): its states are mostly "
              "d_z², with no angular momentum along z. In the Mo compounds the lower conduction band has the same "
              "spin as the upper valence band (the lowest exciton is bright); in the W compounds it has the opposite "
              "spin (the lowest exciton is dark) (Kormányos et al. 2015). The sign is not in the band energies, but the "
              "spin texture shows it: in WSe2 the lower conduction band at K has ⟨σz⟩ +0.88, opposite to the top "
              "valence band's −1.00, and the one 41 meV above it −0.97.",
              f"- **Spin-orbit coupling lowers the gap** of WSe2 by {res.get('wse2_gap_drop_eV', 0):.3f} eV: the upper "
              "valence band at K rises by about half the splitting, and the conduction band minimum drops too.",
              "", "## Lessons", "",
              "- The valence splittings agree with experiment to within 0.03 eV for every material: spin-orbit "
              "splittings are a strength of DFT, unlike gaps.",
              "- **WS2 and WSe2 come out indirect** (K → Λ) in PBE with spin-orbit coupling: the conduction band "
              "minimum at Λ lies "
              + " and ".join(f"{v:.0f} meV ({TITLES[k].split()[0]})" for k, v in dk.items())
              + " below the one at K. Experiment finds both monolayers direct (bright photoluminescence). The K - Λ "
              "order depends on a few tens of meV: on the lattice constant (strain), the functional and many-body "
              "corrections (GW makes them direct). Read such small differences with care; *Try this* stretches the "
              "lattice.",
              "- Spin-orbit coupling needs fully relativistic pseudopotentials: these runs take PseudoDojo's FR files "
              "(the scalar-relativistic library chosen, its FR companion used for the spin-orbit runs). The run "
              "without spin-orbit coupling uses the same family's SR files at the same cutoffs, so that only the "
              "coupling differs.",
              "- Each spin-orbit run is non-collinear (two-component spinors): about twice the bands, several times "
              "the time of the scalar run (here 7 minutes against 2 on 24 processes)."]
    L += ["", "## Where to look", "",
          "- **Bands**: hover over the bands at K and Γ to read the energies; the run summary gives the gap and where "
          "it is.",
          "- **Compare**: in the run history tick two or three of these runs and press Compare to overlay their "
          "bands.",
          "- **Projections**: the orbital character of each band (the run shown).", "",
          "The structures are the experimental bulk ones (no relaxation): read as a structure file, balanced "
          "protocol, as a user would run them.", ""]
    return "\n".join(L)


def fix_labels(res):
    """Results saved by a run script piped through a console that turned Γ and Λ into "??" (PowerShell): put them
    back ("?? (0.52 of the way from ?? to K)" is Λ on Γ-K; a lone "??" is Γ)."""
    import re

    def fix(v):
        if isinstance(v, dict):
            return {k: fix(x) for k, x in v.items()}
        if isinstance(v, list):
            return [fix(x) for x in v]
        if isinstance(v, str) and "??" in v:
            v = re.sub(r"\?\? \(([\d.]+) of the way from \?\? to K\)", r"Λ (\1 of the way from Γ to K)", v)
            return v.replace("??", "Γ")
        return v
    return fix(res)


def round_projections(data: bytes, decimals: int = 4) -> bytes:
    out = []
    for ln in data.decode("utf-8", "replace").split("\n"):
        p = ln.split()
        if len(p) == 3 and p[0].isdigit() and p[1].isdigit():
            try:
                out.append(f"{int(p[0]):8d}{int(p[1]):8d}{float(p[2]):20.{decimals}f}")
                continue
            except ValueError:
                pass
        out.append(ln)
    return "\n".join(out).encode()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("zip")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "..", "examples", "dft"))
    args = ap.parse_args(argv)
    z = zipfile.ZipFile(args.zip)
    names = z.namelist()
    for case, meta in CASES.items():
        seeds = sorted({n.split("/")[1] for n in names if n.startswith(case + "/") and n.count("/") >= 2})
        if not seeds:
            continue
        res = json.loads(z.read(f"{case}/results.json")) if f"{case}/results.json" in names else {}
        res = fix_labels(res)
        role = lambda s: s[len(f"t_{case}_"):]  # noqa: E731
        out = os.path.join(args.out, meta["id"])
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(out)
        main_seed = next((s for s in seeds if role(s) == meta["main"]), seeds[0])
        rank = list(TITLES)
        order = [main_seed] + sorted((s for s in seeds if s != main_seed), key=lambda s: rank.index(role(s)))
        runs_meta, example_runs, main_files = [], [], []
        for seed in order:
            r = role(seed)
            sub = "" if seed == main_seed else r
            d = os.path.join(out, sub)
            os.makedirs(d, exist_ok=True)
            blobs = {n: z.read(f"{case}/{seed}/{n}") for n in RUN_FILES if f"{case}/{seed}/{n}" in names}
            summary = json.loads(z.read(f"{case}/{seed}/summary.json"))
            recipe = json.loads(z.read(f"{case}/{seed}/recipe.json"))
            if seed != main_seed:
                blobs.pop("qe_projwfc_up", None)
                blobs.pop("qe_projwfc_down", None)
            for n in ("qe_projwfc_up", "qe_projwfc_down"):
                if n in blobs:
                    blobs[n] = round_projections(blobs[n])
            files = []
            for n, data in blobs.items():
                if len(data) > GZIP_ABOVE:
                    with gzip.open(os.path.join(d, n + ".gz"), "wb", compresslevel=9) as fh:
                        fh.write(data)
                    files.append(os.path.join(sub, n + ".gz").replace("\\", "/"))
                else:
                    with open(os.path.join(d, n), "wb") as fh:
                        fh.write(data)
                    files.append(os.path.join(sub, n).replace("\\", "/"))
            with open(os.path.join(d, "recipe.json"), "w", encoding="utf-8") as fh:
                json.dump(recipe, fh, indent=1)
            with open(os.path.join(d, "summary.json"), "w", encoding="utf-8") as fh:
                json.dump(summary, fh, indent=1)
            title = TITLES.get(r, r)
            runs_meta.append({"title": title, "atoms": len(recipe["structure"]["atoms"]), "note": recipe.get("name")})
            if seed == main_seed:
                main_files = files
            else:
                example_runs.append({"seed": seed, "title": title, "recipe": f"{sub}/recipe.json",
                                     "run": f"{sub}/summary.json", "files": files})
        ex = {"id": meta["id"], "order": meta["order"], "name": meta["name"], "material": meta["material"],
              "speciality": meta["speciality"], "summary": meta["summary"], "seed": main_seed,
              "recipe": "recipe.json", "run": "summary.json", "files": main_files,
              "reference": f"Experiment: {meta['experiment_text']}", "check": check_line(case, res),
              "tries": meta["tries"], "runs": example_runs}
        with open(os.path.join(out, "example.json"), "w", encoding="utf-8") as fh:
            json.dump(ex, fh, indent=1, ensure_ascii=False)
        with open(os.path.join(out, "GUIDE.md"), "w", encoding="utf-8") as fh:
            fh.write(guide(case, meta, res, runs_meta))
        size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(out) for f in fs)
        print(f"{meta['id']}: {len(order)} runs, {size / 1e6:.1f} MB - {ex['check']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
