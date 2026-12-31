# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Build the surface illustrative projects (examples/dft/dft-surf-<case>/) from the export of the D-4 pilot's runs
(tools/dft_pilot/export_surface_examples.py -> build/surface-examples.zip):

    python tools/dft_pilot/make_surface_examples.py build/surface-examples.zip [--out examples/dft]

Each folder holds the run the project shows (the slab, or the first adsorption site) at the top and the other runs
in sub-folders (the oriented bulk, the other site, the clean slab, the gas reference: example.json "runs"), so that
the Work function, Surface energy and Adsorption energy tabs find them; every file over 200 kB gzipped; the
projections kept for the run shown only (weights to 4 places); example.json and GUIDE.md from the case's text below
with the numbers of the runs (the "check" line compares them with experiment).
"""
import argparse
import gzip
import json
import os
import shutil
import sys
import zipfile

GZIP_ABOVE = 200_000
RUN_FILES = ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_projwfc_down", "qe_potential.json",
             "qe_relaxed.yaml", "provenance.json")
TITLES = {"slab": "Slab", "bulk": "Oriented bulk reference", "o_fcc": "O in the fcc hollow", "o_hcp": "O in the hcp hollow",
          "co_top": "CO on top", "co_fcc": "CO in the fcc hollow", "clean": "Clean slab (reference)",
          "ref_o": "O reference (O2)", "ref_co": "CO molecule"}

CASES = {
    "al111": {
        "order": 31, "name": "Al(111): work function and surface energy", "main": "slab",
        "material": "Al(111) slab: 9 layers, 1 x 1, 20 Angstrom of vacuum; the oriented bulk",
        "speciality": ["Surface", "Work function", "Surface energy", "Metal"],
        "summary": "The close-packed face of a simple metal: its work function from the vacuum level of the "
                   "electrostatic potential, and its surface energy against the bulk.",
        "experiment_text": "work function 4.24 - 4.26 eV (photoemission); surface energy 1.14 J/m^2 (liquid-metal "
                           "surface tension, averaged over faces)",
        "wf": 4.25, "gamma": 1.14,
        "lesson": "PBE puts the work function of simple metals 0.1 - 0.2 eV low and their surface energies 20 - 30 % "
                  "below the face-averaged experimental values; Al(111) hardly relaxes.",
        "tries": [{"id": "no-relax", "title": "Without the relaxation", "about": "The bulk-terminated slab: the "
                   "work function and the surface energy barely change - Al(111) hardly relaxes.",
                   "change": {"unset": ["relax"]}}],
    },
    "cu111": {
        "order": 32, "name": "Cu(111): work function and surface energy", "main": "slab",
        "material": "Cu(111) slab: 9 layers, 1 x 1, 20 Angstrom of vacuum; the oriented bulk",
        "speciality": ["Surface", "Work function", "Surface energy", "Transition metal", "Surface state"],
        "summary": "A noble-metal face: its work function and surface energy, and the Shockley surface state in the "
                   "projected bulk gap at Gamma.",
        "experiment_text": "work function 4.94 eV (photoemission); surface energy 1.79 J/m^2 (averaged over faces)",
        "wf": 4.94, "gamma": 1.79,
        "lesson": "The work function within 0.15 eV of experiment; the surface energy about 30 % low, as PBE is known "
                  "to give for the noble metals.",
        "tries": [],
    },
    "pt111_o": {
        "order": 33, "name": "O on Pt(111): the adsorption site", "main": "o_fcc",
        "material": "O on a Pt(111) p(2 x 2) slab (0.25 monolayer): 4 layers, the bottom two fixed, dipole correction",
        "speciality": ["Surface", "Adsorption", "Catalysis", "Dipole correction"],
        "summary": "Atomic oxygen on platinum, the start of every oxidation reaction there: the fcc and hcp hollows "
                   "against the clean slab and 1/2 O2, and the change of the work function.",
        "experiment_text": "O in the fcc hollow at 0.25 ML (LEED, STM); PBE: the fcc hollow below the hcp one by "
                           "about 0.4 - 0.5 eV",
        "site": "o_fcc",
        "lesson": "The site is right, as in the published PBE work; the adsorption energy against 1/2 O2 carries PBE's "
                  "overbinding of O2, so compare sites with each other rather than with desorption energies.",
        "tries": [{"id": "no-dipole", "title": "Without the dipole correction", "about": "The slab's two faces "
                   "differ: without the correction an artificial field crosses the vacuum and the two vacuum levels "
                   "run into each other.", "change": {"unset": ["extra"]}}],
    },
    "pt111_co": {
        "order": 34, "name": "CO on Pt(111): the CO/Pt(111) puzzle", "main": "co_top",
        "material": "CO on a Pt(111) p(2 x 2) slab (0.25 monolayer): 4 layers, the bottom two fixed, dipole correction",
        "speciality": ["Surface", "Adsorption", "Catalysis", "Known PBE error"],
        "summary": "Carbon monoxide on platinum: experiment finds it on top of a Pt atom, while PBE puts it in the "
                   "hollow - the famous \"CO/Pt(111) puzzle\" of semi-local functionals.",
        "experiment_text": "CO on top at low coverage (IR, LEED), about -1.4 to -1.5 eV (thermal desorption); PBE "
                           "prefers the fcc hollow by 0.1 - 0.2 eV (Feibelman et al. 2001)",
        "site": "co_top", "pbe_wrong": True,
        "lesson": "Semi-local functionals put CO's empty 2pi* level too low, which favours the hollow; a hybrid "
                  "functional or DFT+U on C and O restores the top site.",
        "tries": [],
    },
}


def _ads(res, name):
    return ((res.get("adsorption") or {}).get(name) or {}).get("adsorption_eV")


def check_line(case, meta, res):
    if "wf" in meta:
        wf = (res.get("work_function") or {}).get("work_function_eV")
        g = (res.get("surface_energy") or {}).get("relaxed_J_m2")
        if wf is None:
            return "-"
        tag = "OK" if abs(wf - meta["wf"]) <= 0.3 else "PBE"
        return (f"{tag}: work function {wf:.2f} eV against {meta['wf']:.2f} eV"
                + (f"; surface energy {g:.2f} J/m^2 (experiment {meta['gamma']:.2f}, face-averaged)" if g else ""))
    e = {k: v.get("adsorption_eV") for k, v in (res.get("adsorption") or {}).items()}
    if not e:
        return "-"
    low = min(e, key=e.get)
    other = [k for k in e if k != low]
    diff = e[other[0]] - e[low] if other else 0.0
    names = {k: TITLES.get(k, k) for k in e}
    if meta.get("pbe_wrong"):
        tag = "PBE error reproduced" if low != meta["site"] else "OK"
    else:
        tag = "OK" if low == meta["site"] else "CHECK"
    return f"{tag}: {names[low]} lowest ({e[low]:.2f} eV), by {diff:.2f} eV" + \
        "".join(f"; {names[k]} {e[k]:.2f} eV" for k in other)


def guide(case, meta, res, runs):
    lines = [f"# {meta['name']}", "", meta["summary"], "", "## What was run", ""]
    for r in runs:
        lines.append(f"- **{r['title']}** ({r['atoms']} atoms){': ' + r['note'] if r.get('note') else ''}")
    lines += ["", "## Against experiment", "", f"Experiment: {meta['experiment_text']}.", "",
              f"This project: {check_line(case, meta, res)}.", ""]
    for x in res.get("summary") or []:
        lines.append(f"    {x}")
    lines += ["", meta["lesson"], "", "## Where to look", "",
              "- **Work function**: the planar-averaged potential along the normal, the Fermi level and the vacuum "
              "levels (with the dipole correction, one per face).",
              "- **Surface energy** (a clean slab): against the oriented bulk reference, held as a run of this "
              "project." if "wf" in meta else
              "- **Adsorption energy** (a slab with an adsorbate): against the clean slab and the gas reference, "
              "held as runs of this project; open the other site's run to compare.",
              "- **Relaxation**: how far each atom moved.", "",
              "The slabs were made with the Surfaces tab's builder from the bulk crystal (balanced protocol, the "
              "experimental lattice constant), as a user would make them.", ""]
    return "\n".join(lines)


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


def _role(case, seed):
    prefix = f"s_{case}_"
    return seed[len(prefix):] if seed.startswith(prefix) else seed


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
        exid = f"dft-surf-{case.replace('_', '-')}"
        out = os.path.join(args.out, exid)
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(out)
        main_seed = next((s for s in seeds if _role(case, s) == meta["main"]), seeds[0])
        rank = lambda s: (2 if _role(case, s) in ("clean", "bulk") else 3 if _role(case, s).startswith("ref_") else 1)  # noqa: E731
        order = [main_seed] + sorted((s for s in seeds if s != main_seed), key=lambda s: (rank(s), s))
        runs_meta, example_runs, main_files = [], [], []
        for seed in order:
            role = _role(case, seed)
            sub = "" if seed == main_seed else role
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
                    files.append(os.path.join(sub, n + ".gz"))
                else:
                    with open(os.path.join(d, n), "wb") as fh:
                        fh.write(data)
                    files.append(os.path.join(sub, n))
            with open(os.path.join(d, "recipe.json"), "w", encoding="utf-8") as fh:
                json.dump(recipe, fh, indent=1)
            with open(os.path.join(d, "summary.json"), "w", encoding="utf-8") as fh:
                json.dump(summary, fh, indent=1)
            title = TITLES.get(role, role)
            runs_meta.append({"title": title, "atoms": len(recipe["structure"]["atoms"]), "note": recipe.get("name")})
            if seed == main_seed:
                main_files = files
            else:
                example_runs.append({"seed": seed, "title": title, "recipe": os.path.join(sub, "recipe.json"),
                                     "run": os.path.join(sub, "summary.json"), "files": files})
        ex = {"id": exid, "order": meta["order"], "name": meta["name"], "material": meta["material"],
              "speciality": meta["speciality"], "summary": meta["summary"], "seed": main_seed,
              "recipe": "recipe.json", "run": "summary.json", "files": main_files,
              "reference": f"Experiment: {meta['experiment_text']}", "check": check_line(case, meta, res),
              "tries": meta["tries"], "runs": example_runs}
        with open(os.path.join(out, "example.json"), "w", encoding="utf-8") as fh:
            json.dump(ex, fh, indent=1, ensure_ascii=False)
        with open(os.path.join(out, "GUIDE.md"), "w", encoding="utf-8") as fh:
            fh.write(guide(case, meta, res, runs_meta))
        size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(out) for f in fs)
        print(f"{exid}: {len(order)} runs, {size / 1e6:.1f} MB - {ex['check']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
