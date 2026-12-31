# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Build the TMD defect illustrative projects (examples/dft/dft-def-tmd-<case>/) from the export of their runs
(tools/dft_pilot/export_tmd_defect_examples.py -> build/tmd-defect-examples.zip):

    python tools/dft_pilot/make_tmd_defect_examples.py build/tmd-defect-examples.zip [--out examples/dft]

Each folder holds the run the project shows at the top and the other runs (the other defects, the host references)
in sub-folders (example.json "runs"), so that the Defect levels tab finds each defect's host; every file over 200 kB
gzipped; the projections kept for the run shown only (each run's defect states file holds what the tabs need);
example.json and GUIDE.md from the text below with the levels the run script read (tmd_defects_<case>.json).
"""
import argparse
import gzip
import json
import os
import shutil
import sys
import zipfile

GZIP_ABOVE = 200_000
RUN_FILES = ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_projwfc_down", "qe_defect_states.json",
             "qe_relaxed.yaml", "provenance.json")
TITLES = {"td_mos2_vs": "S vacancy, monolayer", "td_mos2_host": "Monolayer host reference",
          "td_mos2_os": "O on an S site, monolayer", "td_mos2bi_vs": "S vacancy, bilayer (outer face)",
          "td_mos2bi_host": "Bilayer host reference", "td_ws2_vs": "WS2: S vacancy", "td_ws2_host": "WS2 host reference",
          "td_mose2_vse": "MoSe2: Se vacancy", "td_mose2_host": "MoSe2 host reference",
          "td_wse2_vse": "WSe2: Se vacancy", "td_wse2_host": "WSe2 host reference"}
SUB = {"td_mos2_host": "host", "td_mos2_os": "o_s", "td_mos2bi_vs": "bilayer", "td_mos2bi_host": "bilayer_host",
       "td_ws2_host": "host", "td_mose2_vse": "mose2", "td_mose2_host": "mose2_host", "td_wse2_vse": "wse2",
       "td_wse2_host": "wse2_host"}
# the 2H bilayer's valence top at K lies this far below its top at Gamma (dft-2d-mos2-layers: E_v(K) - E_v(G))
BILAYER_K_BELOW_G = 0.343

CASES = {
    "mos2": {
        "id": "dft-def-tmd-mos2", "order": 27, "main": "td_mos2_vs",
        "name": "MoS2: S vacancy or oxygen? Monolayer and bilayer",
        "material": "MoS2, 5 x 5 supercells: monolayer S vacancy (74 atoms), O on an S site (75), bilayer S vacancy "
                    "(149), with the host references",
        "speciality": ["Defect", "2D", "Defect levels", "Oxygen", "Bilayer", "Photodetector traps"],
        "summary": "The S vacancy puts an empty Mo-d level deep in the gap - a trap for electrons; O on the same site "
                   "puts none, which is how STM tells them apart. In the bilayer the level stays put while the gap "
                   "shrinks around it.",
        "experiment_text": "STM and nc-AFM (Barja et al. 2019): many chalcogen-site defects of TMD layers are O "
                           "substitutions with no in-gap state, while true vacancies show deep in-gap states; S "
                           "vacancies are the commonest point defect in STEM; PBE puts the vacancy's empty level about "
                           "0.5 eV below the conduction band",
        "keys": ["mos2_vs", "mos2_os", "mos2bi_vs"],
        "tries": [{"id": "kmesh", "title": "A denser k-mesh (4 × 4 × 1)", "about": "Does the level move with a finer "
                   "SCF mesh? (Hardly: a 5 × 5 supercell's bands are nearly flat.)",
                   "change": {"set": {"scf.kmesh": [4, 4, 1]}}},
                  {"id": "dos", "title": "With the density of states", "about": "The vacancy's levels as peaks in "
                   "the gap of the supercell's DOS.", "change": {"dos": True}}],
    },
    "family": {
        "id": "dft-def-tmd-family", "order": 28, "main": "td_ws2_vs",
        "name": "Chalcogen vacancies across the TMD family",
        "material": "WS2, MoSe2 and WSe2 monolayers, 5 x 5 supercells (74 atoms each), each with its host reference",
        "speciality": ["Defect", "2D", "Defect levels", "Family trend", "Transition metal d"],
        "summary": "The same vacancy in WS2, MoSe2 and WSe2: an empty, doubly degenerate metal-d level about 0.5 eV "
                   "below the conduction band every time - the pattern of the whole family, and the starting point "
                   "for spin-orbit coupling, which splits it in the W compounds.",
        "experiment_text": "STS on S vacancies in WS2 (Schuler et al. 2019): two empty in-gap states, split by "
                           "spin-orbit coupling (about 0.25 eV); PBE without spin-orbit coupling gives one doubly "
                           "degenerate level",
        "keys": ["ws2_vs", "mose2_vse", "wse2_vse"],
        "tries": [{"id": "kmesh", "title": "A denser k-mesh (4 × 4 × 1)", "about": "Does the level move with a finer "
                   "SCF mesh?", "change": {"set": {"scf.kmesh": [4, 4, 1]}}},
                  {"id": "dos", "title": "With the density of states", "about": "The W-d level in the gap of the DOS.",
                   "change": {"dos": True}}],
    },
}
NAMES = {"mos2_vs": "MoS2 monolayer, S vacancy", "mos2_os": "MoS2 monolayer, O on an S site",
         "mos2bi_vs": "MoS2 bilayer, S vacancy", "ws2_vs": "WS2, S vacancy", "mose2_vse": "MoSe2, Se vacancy",
         "wse2_vse": "WSe2, Se vacancy"}


def summarise(lv: dict) -> dict:
    """The gap levels of a defect: their energies from the VBM, below the CBM, occupation, character."""
    gap = lv.get("gap_eV")
    g = [x for x in lv.get("levels") or [] if x.get("where") == "gap"]
    out = {"gap": gap, "n": len(g), "moment": abs((lv.get("moments") or {}).get("total") or 0.0)}
    if g:
        e = [x["energy_eV"] for x in g]
        out.update(e_lo=min(e), e_hi=max(e), below_cbm=gap - sum(e) / len(e) if gap else None,
                   empty=all((x.get("occupation") or 0) <= 0.05 for x in g),
                   char=", ".join(f"{c['element']}-{c['l']} {c['share']:.0%}" for c in g[0]["character"][:2]),
                   loc=g[0]["localisation"])
    return out


def check_line(case, res):
    s = {k: summarise((r or {}).get("levels") or {}) for k, r in res.items()}
    if case == "mos2":
        v, o, b = s.get("mos2_vs", {}), s.get("mos2_os", {}), s.get("mos2bi_vs", {})
        if not v.get("n") or "n" not in o or not b.get("n"):
            return "-"
        good = v["empty"] and o["n"] == 0 and b["empty"]
        return (f"{'OK' if good else 'CHECK'}: V_S - an empty {v['char'].split(' ')[0]} level {v['below_cbm']:.2f} eV "
                f"below the CBM (monolayer), {b['below_cbm']:.2f} eV (bilayer); O_S - no level in the gap")
    keys = CASES[case]["keys"]
    if not all(s.get(k, {}).get("n") for k in keys):
        return "-"
    good = all(s[k]["empty"] for k in keys)
    return (f"{'OK' if good else 'CHECK'}: an empty metal-d level below the CBM by " +
            ", ".join(f"{s[k]['below_cbm']:.2f} eV ({NAMES[k].split(',')[0]})" for k in keys))


def guide(case, meta, res, runs):
    s = {k: summarise((r or {}).get("levels") or {}) for k, r in res.items()}
    L = [f"# {meta['name']}", "", meta["summary"], "", "## What was run", ""]
    for r in runs:
        L.append(f"- **{r['title']}** ({r['atoms']} atoms){': ' + r['note'] if r.get('note') else ''}")
    L += ["", "## Against experiment", "", f"Experiment: {meta['experiment_text']}.", "",
          f"This project: {check_line(case, res)}.", "",
          "| Defect | Host gap | Levels in the gap (from the VBM) | Below the CBM | Occupation | Character | On the defect | "
          "Relaxation |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for k in meta["keys"]:
        x, r = s.get(k) or {}, res.get(k) or {}
        rel = r.get("relax") or {}
        relax = (f"{rel.get('bfgs_steps')} steps, {rel.get('energy_change_eV', 0):+.2f} eV, largest move "
                 f"{rel.get('max_displacement_A', 0):.2f} Å" if rel else "-")
        if not x:
            continue
        if x.get("n"):
            L.append(f"| {NAMES[k]} | {x['gap']:.2f} eV | {x['n']} at {x['e_lo']:.2f} - {x['e_hi']:.2f} eV | "
                     f"{x['below_cbm']:.2f} eV | {'empty' if x['empty'] else 'partly filled'} | {x['char']} | "
                     f"{x['loc']:.0%} | {relax} |")
        else:
            L.append(f"| {NAMES[k]} | {x['gap']:.2f} eV | none | - | - | - | - | {relax} |")
    if case == "mos2":
        v, b = s.get("mos2_vs", {}), s.get("mos2bi_vs", {})
        L += ["", "## What it shows", "",
              "- **The vacancy's level.** Removing an S atom leaves three Mo dangling bonds. They form a filled a1 "
              "state (inside the valence band in PBE) and an empty, doubly degenerate e level deep in the gap: the "
              f"two states {abs(v.get('e_hi', 0) - v.get('e_lo', 0)) * 1000:.0f} meV apart at "
              f"{v.get('e_lo', 0):.2f} eV, mostly Mo d on the three Mo next to the vacancy. No moment: the e level is "
              "empty.",
              "- **Oxygen heals it.** O has the same valence as S and binds the three Mo: no level in the gap. "
              "Many \"vacancies\" in microscope images are such O substitutions (Barja et al. 2019); the in-gap "
              "state is what tells them apart in STS.",
              "- **In the bilayer the level stays, the gap moves.** The level sits "
              f"{b.get('e_lo', 0):.2f} eV above the bilayer's valence top - but that top is now at Γ, "
              f"{BILAYER_K_BELOW_G:.2f} eV above the valence band at K (see \"MoS2 from one layer to the bulk\"). "
              f"Measured from the K valley, the level is at about {b.get('e_lo', 0) + BILAYER_K_BELOW_G:.2f} eV, close "
              f"to the monolayer's {v.get('e_lo', 0):.2f} eV: the Mo-d level follows the K-valley states, which a "
              "second layer hardly touches, while the Γ states that set the bilayer's gap move up.",
              "", "## For photodetectors", "",
              "- An empty level 0.4 - 0.6 eV below the conduction band is an electron trap. Trapped electrons escape "
              "slowly (thermal emission from 0.4 - 0.6 eV takes microseconds to milliseconds at room temperature), "
              "which gives the high "
              "gain and the slow response of MoS2 phototransistors.",
              "- O on the S site removes the trap: one reason why mild oxygen treatments speed up MoS2 "
              "photodetectors.",
              "", "## Limits", "",
              "- PBE levels and gaps: the gap is too small and the level's distance from the bands is approximate "
              "(hybrid functionals move it). Neutral defects only here; charge transition levels in 2D need a charge "
              "correction the module does not make yet.",
              "- Each defect was relaxed at Γ (its own run), then run at 3 × 3 × 1 from the relaxed positions; the "
              "bilayer relaxed the atoms within 7 Å of the vacancy. Layers at the experimental structure."]
    else:
        L += ["", "## What it shows", "",
              "- **One pattern for the family.** In every material the vacancy leaves an empty, doubly degenerate "
              "level of the metal's d orbitals (with some chalcogen p) about 0.5 eV below the conduction band; the "
              "monolayer MoS2 vacancy (\"MoS2: S vacancy or oxygen?\") is the fourth member.",
              "- **Where it sits follows the host.** Selenides have smaller gaps than sulfides and W compounds larger "
              "ones than Mo; the level keeps roughly its distance from the conduction band.",
              "- **Spin-orbit coupling is next.** The level is made of metal d orbitals with angular momentum, so "
              "spin-orbit coupling splits it - strongly in the W compounds. STS on WS2 vacancies sees two empty "
              "in-gap states about 0.25 eV apart (Schuler et al. 2019); these runs, without spin-orbit coupling, "
              "show one doubly degenerate level. Defect levels with spin-orbit coupling are the module's next step.",
              "", "## Limits", "",
              "- PBE without spin-orbit coupling; neutral defects only; levels from Kohn-Sham energies (hybrid "
              "functionals and charge transition levels would refine them).",
              "- Each vacancy relaxed at Γ (its own run), then run at 3 × 3 × 1 from the relaxed positions; the "
              "layers at the experimental structure, 5 × 5 supercells (periodic images about 16 Å apart)."]
    L += ["", "## Where to look", "",
          "- **Defect levels**: the levels in the gap against the host's band edges, their occupation and character "
          "(the host reference is a run of this project).",
          "- **Relaxation**: how far each atom moved.",
          "- **Bands**: the flat defect bands in the gap of the folded supercell bands.", "",
          "The defect supercells were made with the Defects tab's builder from the experimental layer (balanced "
          "protocol), as a user would make them.", ""]
    return "\n".join(L)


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
        seeds = [n.split("/")[1] for n in names if n.startswith(case + "/") and n.count("/") >= 2]
        seeds = list(dict.fromkeys(seeds))
        if not seeds:
            continue
        res = {k: json.loads(z.read(f"{case}/results_{k}.json")) for k in meta["keys"]
               if f"{case}/results_{k}.json" in names}
        out = os.path.join(args.out, meta["id"])
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(out)
        main_seed = meta["main"] if meta["main"] in seeds else seeds[0]
        order = [main_seed] + [s for s in seeds if s != main_seed]
        runs_meta, example_runs, main_files = [], [], []
        for seed in order:
            sub = "" if seed == main_seed else SUB.get(seed, seed)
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
                    files.append(f"{sub}/{n}.gz" if sub else f"{n}.gz")
                else:
                    with open(os.path.join(d, n), "wb") as fh:
                        fh.write(data)
                    files.append(f"{sub}/{n}" if sub else n)
            with open(os.path.join(d, "recipe.json"), "w", encoding="utf-8") as fh:
                json.dump(recipe, fh, indent=1)
            with open(os.path.join(d, "summary.json"), "w", encoding="utf-8") as fh:
                json.dump(summary, fh, indent=1)
            title = TITLES.get(seed, seed)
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
