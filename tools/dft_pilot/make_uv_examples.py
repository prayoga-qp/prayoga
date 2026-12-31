# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Build the NiO U+V illustrative project (examples/dft/dft-nio-uv/) from the export of its runs
(tools/dft_pilot/export_uv_examples.py -> build/uv-examples.zip):

    python tools/dft_pilot/make_uv_examples.py build/uv-examples.zip [--out examples/dft]

One project, three runs on the same AFM-II cell: DFT+U+V with the published values at the top, DFT+U with U on Ni 3d
and O 2p, and dft-nio's DFT+U (U on Ni 3d only) in sub-folders (example.json "runs"). Every file over 200 kB gzipped;
the projections of all three kept (the band-edge character is the point of the comparison; weights to 4 places); the
run zip (pw.x's inputs, with the V lines) for the U+V run only; example.json and GUIDE.md from the text below with the
numbers the run script read (uv_examples.json).
"""
import argparse
import gzip
import json
import os
import shutil
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_uv_examples as RU  # noqa: E402 - the analysis and the checks of the run script

GZIP_ABOVE = 200_000
RUN_FILES = ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_projwfc_down", "provenance.json",
             "qe_run.zip")
SEEDS = ["nio_uv", "nio_uo", "nio_u"]
TITLES = {"nio_uv": "DFT+U+V (arXiv 2205.02972)", "nio_uo": "DFT+U on Ni 3d and O 2p",
          "nio_u": "DFT+U on Ni 3d (dft-nio)"}
HUBBARD = {"nio_uv": "U Ni 3d 7.65, U O 2p 2.52, V Ni 3d - O 2p 3.15 eV (the 6 O around each Ni)",
           "nio_uo": "U Ni 3d 7.6, U O 2p 3.0 eV", "nio_u": "U Ni 3d 6.2 eV"}

META = {
    "id": "dft-nio-uv", "order": 35,
    "name": "NiO with DFT+U+V: three Hubbard recipes against experiment",
    "material": "Nickel oxide, AFM-II order (4 atoms, experimental lattice), DFT+U and DFT+U+V",
    "speciality": ["Antiferromagnet", "DFT+U", "DFT+U+V", "Charge-transfer insulator", "Magnetic cell"],
    "summary": "The same NiO cell three ways: U on Ni 3d alone, U on Ni 3d and O 2p, and U+V with an inter-site V "
               "between each Ni 3d and its six O 2p neighbours (published values). How the gap, the Ni moment and the "
               "character of the band edges move, against experiment.",
    "experiment_text": "gap 3.7-4.3 eV (optical absorption; photoemission + inverse photoemission, about 4.3 eV), "
                       "Ni moment 1.77-1.90 μB (neutron diffraction); a charge-transfer insulator - the top of the "
                       "valence band mostly O 2p, the empty states above the gap Ni 3d",
    "tries": [
        {"id": "no-v", "title": "Without V (U on Ni 3d and O 2p only)",
         "about": "The same U values without the inter-site term: what V itself does to the gap and the moment.",
         "change": {"unset": ["hubbard.v", "hubbard.source"]}},
        {"id": "no-u-o", "title": "No U on O 2p (U on Ni 3d and V only)",
         "about": "O 2p stays Hubbard-active through the V pairs (pw.x then gives it U = 0): is the U on oxygen or the V "
                  "doing the work?", "change": {"unset": ["hubbard.u.O-2p"]}},
        {"id": "ferro", "title": "Ferromagnetic order",
         "about": "Both Ni up: a different gap and about 2 × 1.8 μB per cell - and a higher energy than the "
                  "antiferromagnet.",
         "change": {"set": {"species.Ni1.starting_magnetization": 0.5, "species.Ni2.starting_magnetization": 0.5}}},
    ],
}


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


def edge_text(chi, top=2):
    return ", ".join(f"{k} {100 * v:.0f} %" for k, v in list((chi or {}).items())[:top]) or "-"


def check_line(n, ok):
    """'OK: ...' or 'CHECK: ...' from the numbers of the three runs (n: seed -> numbers; ok: seed -> the run's checks:
    the U+V gap against the paper, the moments and the other runs against the stack runs of 11 Dec 2026)."""
    uv, uo, u = (n.get(s) or {} for s in SEEDS)
    if not (uv and uo and u):
        return "-"
    good = all(ok.get(s) for s in SEEDS) and (uv.get("hubbard_v") or {}).get("pairs") and \
        not (uv.get("hubbard_v") or {}).get("mismatch")
    gv = RU.VALIDATION["nio_uv"]["gap_eV"]
    tol = RU.REGRESSION["nio_uv"]["moment_projected_uB"][1]
    pub = RU.PUBLISHED["nio_uv"]

    def mom(r):
        return f"{r['moment_sphere_uB']:.2f} / {r['moment_projected_uB']:.2f} μB"
    return (f"{'OK' if good else 'CHECK'}: U+V gap {uv['gap_eV']:.2f} eV (validation: the paper's {gv[0]} ± {gv[1]} "
            f"eV), Ni {mom(uv)} (sphere / Hubbard projectors; regression ± {tol}), the "
            f"{(uv.get('hubbard_v') or {}).get('pairs')} V pairs the same as pw.x's table; U on Ni and O "
            f"{uo['gap_eV']:.2f} eV, {mom(uo)}; U on Ni {u['gap_eV']:.2f} eV, {mom(u)} (regression). The paper's "
            f"{pub['moment_uB']} μB is a reference, not a check (PseudoDojo norm-conserving files, its own projectors)")


def _where(x, lo, hi):
    return "inside" if lo <= x <= hi else "below" if x < lo else "above"


def guide(n, ok):
    g, m = RU.EXPERIMENT["gap_eV"], RU.EXPERIMENT["moment_uB"]
    uv, uo, u = (n.get(s) or {} for s in SEEDS)
    L = [f"# {META['name']}", "", META["summary"], "", "## What was run", "",
         "One cell for all three: NiO's rock salt at the experimental lattice constant (4.177 Å), in the 4-atom "
         "rhombohedral cell of the AFM-II order (ferromagnetic (111) planes, alternating), Ni1 spin up and Ni2 spin "
         "down. dft-nio's settings throughout: SSSP efficiency files - GBRV ultrasoft Ni (ni_pbe_v1.4.uspp.F.UPF) and "
         "pslibrary PAW O (O.pbe-n-kjpaw_psl.0.1.UPF) - 50 / 400 Ry, SCF k-mesh 13 × 14 × 7, ortho-atomic Hubbard "
         "projectors; Quantum ESPRESSO 7.5. Only the Hubbard section differs:", ""]
    for s in SEEDS:
        L.append(f"- **{TITLES[s]}**: {HUBBARD[s]}.")
    L += ["", "The U+V values are the PBE+U+V set of arXiv 2205.02972 (Table 1), computed there self-consistently with "
          "the extended ACBN0 method for PseudoDojo norm-conserving files, Löwdin-orthogonalised atomic projectors "
          "and a = 4.1704 Å; they report 3.79 eV and 1.77 μB. Linear-response or ACBN0 U and V belong to the "
          "pseudopotentials and projectors they were computed with, so here, with other files, they are an "
          "approximation: the gap is checked against the paper's (within 0.5 eV), the moments only against this "
          "project's own runs, and the paper's 1.77 μB is quoted as a reference.", "",
          "The recipe holds the V term as a rule - the manifold pair Ni-3d / O-2p and the first neighbour shell - not "
          "as atom numbers: PRAYOGA writes pw.x's V lines from the structure (both directions, 24 pairs in this cell: "
          "6 O around each of the 2 Ni, and back), and after the SCF compares them with the neighbour table pw.x "
          "prints. The lines are in scf.in in the run zip of the U+V run.", "",
          "**Two Ni moments.** *Sphere*: pw.x's moment integrated in a sphere around the atom (radius 0.292 alat; the "
          "run summary's per-site moments). *Hubbard projectors*: Tr[n↑] − Tr[n↓] of the atom's Hubbard occupation "
          "matrix on the ortho-atomic (Löwdin) projectors, which pw.x prints as \"Atomic magnetic moment for atom\" "
          "and the run summary shows as the moments on the Hubbard projectors. DFT+U(+V) papers usually quote the "
          "second; neither is exactly what neutron diffraction measures.", "",
          "## The comparison", "",
          "| Recipe | Gap (eV) | Smallest direct gap (eV) | Ni moment, sphere (μB) | Ni moment, Hubbard projectors (μB) "
          "| Valence band top | Conduction band bottom | Empty Ni 3d starts above it (eV) |",
          "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for s in SEEDS:
        r = n.get(s) or {}
        if r:
            L.append(f"| {TITLES[s]} | {r['gap_eV']:.2f} | {r['direct_gap_eV']:.2f} | {r['moment_sphere_uB']:.2f} | "
                     f"{r['moment_projected_uB']:.2f} | {edge_text(r['vbm']['character'])} | "
                     f"{edge_text(r['cbm']['character'])} | {(r.get('ni_d_empty') or {}).get('above_cbm_eV', '-')} |")
    L += ["| arXiv 2205.02972, PBE+U+V (other files) | 3.79 | | | 1.77 | | | |",
          f"| Experiment | {g[0]}-{g[1]} | | | {m[0]}-{m[1]} (neutrons) | O 2p (charge transfer) | | |", "",
          "The gap and the edges are read along the band path (dft-nio's path through Γ, X, W, K, L, U); the character "
          "of a state is its projections summed by element and orbital (Ni s is Ni 4s). \"Empty Ni 3d\" is the lowest "
          "empty state that is at least half Ni 3d - the bottom of the upper Hubbard band.", "",
          f"This project: {check_line(n, ok)}.", "", "## What it shows", ""]
    if uv and uo and u:
        L += [f"- **U on Ni 3d alone** (dft-nio) gives {u['gap_eV']:.2f} eV and {u['moment_projected_uB']:.2f} μB "
              f"(Hubbard projectors): the gap {_where(u['gap_eV'], *g)} the experimental range, the moment "
              f"{_where(u['moment_projected_uB'], *m)} it. U pushes the occupied Ni 3d down and the empty Ni 3d up, but "
              "the O 2p states at the top of the valence band feel nothing.",
              f"- **U on O 2p as well** moves the O 2p states down too: {uo['gap_eV']:.2f} eV and "
              f"{uo['moment_projected_uB']:.2f} μB, the gap {_where(uo['gap_eV'], *g)} the experimental range and the "
              f"moment {_where(uo['moment_projected_uB'], *m)} it. The valence band top stays "
              f"{edge_text(uo['vbm']['character'], 1)}: NiO remains a charge-transfer insulator, as photoemission says.",
              f"- **U+V** (the paper's set) against U on Ni and O: V lowers the Ni moment "
              f"({uo['moment_projected_uB']:.2f} → {uv['moment_projected_uB']:.2f} μB on the Hubbard projectors, "
              f"{uo['moment_sphere_uB']:.2f} → {uv['moment_sphere_uB']:.2f} μB in the spheres) and raises the smallest "
              f"direct gap ({uo['direct_gap_eV']:.2f} → {uv['direct_gap_eV']:.2f} eV) at about the same indirect gap "
              f"({uo['gap_eV']:.2f} → {uv['gap_eV']:.2f} eV). V acts on the Ni-O pairs rather than on one atom: it "
              "favours the hybridised Ni 3d - O 2p states, so it works against the on-site U, which localises - less "
              "localised Ni 3d, a smaller moment. (The two recipes also differ in U on O, 2.52 against 3.0 eV; the "
              "\"Without V\" try isolates V.)",
              f"- **Against the paper**: the gap ({uv['gap_eV']:.2f} eV) is {abs(uv['gap_eV'] - 3.79):.2f} eV from its "
              f"3.79 eV, the moment "
              f"({uv['moment_projected_uB']:.2f} μB) below its 1.77 μB. Reproducing its numbers needs its "
              "pseudopotentials (PseudoDojo norm-conserving), or U and V recomputed for these files with hp.x "
              "(linear response, part of Quantum ESPRESSO).",
              "- **The conduction band bottom**: " + "; ".join(
                  f"{TITLES[x]}: {edge_text(r['cbm']['character'], 1)}"
                  + (f", the empty Ni 3d {r['ni_d_empty']['above_cbm_eV']:.2f} eV higher" if r.get("ni_d_empty") else "")
                  for x, r in zip(SEEDS, (uv, uo, u))) + "."
              + (" A dispersive s-like band at Γ lies below the bottom of the empty Ni 3d band: the smallest gap is "
                 "to that band, which absorbs light only weakly. Optical gaps are usually read from the onset of "
                 "strong absorption, into the Ni 3d states, so compare the experimental range with some care - the "
                 "last column says how far the Ni 3d band starts above the band edge."
                 if all(list(r["cbm"]["character"])[:1] == ["Ni s"] for r in (uv, uo, u)) else "")]
    L += ["", "## Lessons", "",
          "- Hubbard values are not universal: they belong to the pseudopotentials and projectors they were computed "
          "with. Write where they come from in the recipe (hubbard.source - the DFT+U tab shows it); for numbers of "
          "your own, compute U and V for your files with hp.x.",
          f"- Say which moment you compare: here the sphere moment is {uv['moment_projected_uB'] - uv['moment_sphere_uB']:.2f} "
          "μB below the one on the Hubbard projectors (the same in all three runs), so compare like with like - a "
          "paper's projected moment with the projected column.",
          "- V between Ni 3d and O 2p needs no U on O 2p in Quantum ESPRESSO: the pair makes O 2p Hubbard-active "
          "(the \"No U on O 2p\" try).",
          "- A magnetic cell splits Ni into Ni1 and Ni2: the V rule is written for both (the DFT+U tab and the "
          "Magnetism tab's split do this).",
          "", "## Where to look", "",
          "- **DFT+U** tab (Physics tools): the U values and the inter-site V table - the manifold pair, the shell, "
          "the value and the atom pairs it gives in this cell.",
          "- The run summary: the gap, both kinds of moment and the V check.",
          "- **Bands** and **Projections**: the O 2p valence band top and the conduction band bottom at Γ, run by run.",
          "- **Compare**: tick the three runs in the run history to overlay their bands.", ""]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("zip")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "..", "examples", "dft"))
    args = ap.parse_args(argv)
    z = zipfile.ZipFile(args.zip)
    names = set(z.namelist())
    numbers, ok = {}, {}                                 # analysed again from the run files (and the run summary)
    for seed in SEEDS:
        files = {nm: z.read(f"{seed}/{nm}") for nm in ("qe_bands.xml", "qe_projwfc_up", "qe_projwfc_down", "qe_scf.out")
                 if f"{seed}/{nm}" in names}
        summ = json.loads(z.read(f"{seed}/summary.json"))
        ok[seed], lines, numbers[seed] = RU.analyse(seed, summ.get("qe"), files)
        print(f"{seed}: {'OK' if ok[seed] else 'CHECK'}\n    " + "\n    ".join(lines), file=sys.stderr)
    out = os.path.join(args.out, META["id"])
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    main_seed = SEEDS[0]
    example_runs, main_files = [], []
    for seed in SEEDS:
        sub = "" if seed == main_seed else seed
        d = os.path.join(out, sub)
        os.makedirs(d, exist_ok=True)
        blobs = {nm: z.read(f"{seed}/{nm}") for nm in RUN_FILES if f"{seed}/{nm}" in names}
        if "provenance.json" in blobs:                   # a public file: the run's user by name, without the e-mail
            prov = json.loads(blobs["provenance.json"])
            if isinstance(prov.get("user"), dict):
                prov["user"].pop("email", None)
            blobs["provenance.json"] = json.dumps(prov, indent=1, ensure_ascii=False).encode()
        if "qe_run.zip" in blobs and "provenance.json" in blobs:   # the run zip's copy too
            import io
            src, buf = zipfile.ZipFile(io.BytesIO(blobs["qe_run.zip"])), io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dst:
                for info in src.infolist():
                    dst.writestr(info, blobs["provenance.json"] if info.filename == "provenance.json"
                                 else src.read(info.filename))
            blobs["qe_run.zip"] = buf.getvalue()
        if "qe_projwfc_up" not in blobs:
            raise SystemExit(f"{seed}: no projections in the export")
        if seed != main_seed:
            blobs.pop("qe_run.zip", None)
        for nm in ("qe_projwfc_up", "qe_projwfc_down"):
            if nm in blobs:
                blobs[nm] = round_projections(blobs[nm])
        summary = json.loads(z.read(f"{seed}/summary.json"))
        recipe = json.loads(z.read(f"{seed}/recipe.json"))
        qe = summary.get("qe") or {}
        if not qe.get("hubbard_moments") and f"{seed}/qe_scf.out" in names:   # runs made before 11 Dec 2026
            import prayoga_dft.qe as Q
            from prayoga_dft.qe_run import hubbard_moments
            hm = hubbard_moments(z.read(f"{seed}/qe_scf.out").decode("utf-8", "replace"), Q.normalize(recipe)[0])
            if hm:
                summary["qe"] = dict(qe, hubbard_moments=hm)
        files = []
        for nm, data in blobs.items():
            if len(data) > GZIP_ABOVE and not nm.endswith(".zip"):
                with gzip.open(os.path.join(d, nm + ".gz"), "wb", compresslevel=9) as fh:
                    fh.write(data)
                files.append(os.path.join(sub, nm + ".gz").replace("\\", "/"))
            else:
                with open(os.path.join(d, nm), "wb") as fh:
                    fh.write(data)
                files.append(os.path.join(sub, nm).replace("\\", "/"))
        with open(os.path.join(d, "recipe.json"), "w", encoding="utf-8") as fh:
            json.dump(recipe, fh, indent=1, ensure_ascii=False)
        with open(os.path.join(d, "summary.json"), "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=1)
        if seed == main_seed:
            main_files = files
        else:
            example_runs.append({"seed": seed, "title": TITLES[seed], "recipe": f"{sub}/recipe.json",
                                 "run": f"{sub}/summary.json", "files": files})
    check = check_line(numbers, ok)
    ex = {"id": META["id"], "order": META["order"], "name": META["name"], "material": META["material"],
          "speciality": META["speciality"], "summary": META["summary"], "seed": main_seed,
          "recipe": "recipe.json", "run": "summary.json", "files": main_files,
          "reference": f"Experiment: {META['experiment_text']}. Published PBE+U+V (arXiv 2205.02972, PseudoDojo "
                       "norm-conserving files and its own projectors - a reference, not a check): 3.79 eV, 1.77 μB.", "check": check, "tries": META["tries"], "runs": example_runs}
    with open(os.path.join(out, "example.json"), "w", encoding="utf-8") as fh:
        json.dump(ex, fh, indent=1, ensure_ascii=False)
    with open(os.path.join(out, "GUIDE.md"), "w", encoding="utf-8") as fh:
        fh.write(guide(numbers, ok))
    size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(out) for f in fs)
    print(f"{META['id']}: {len(SEEDS)} runs, {size / 1e6:.1f} MB - {check}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
