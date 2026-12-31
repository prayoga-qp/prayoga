# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Build the defect illustrative projects (examples/dft/dft-def-<case>/) from the export of their runs
(tools/dft_pilot/export_defect_examples.py -> build/defect-examples.zip):

    python tools/dft_pilot/make_defect_examples.py build/defect-examples.zip [--out examples/dft]

Each folder holds the run the project shows (the defect, in its first charge state) at the top, the other runs in
sub-folders (other charge states, the host reference, the element references: example.json "runs"), every file
over 200 kB gzipped; older runs get their total energy and a current defect states file; the projections are kept
for the run shown only (weights to 4 places) - the others' states files hold what the defect tabs need; and example.json and GUIDE.md written from the case's text below with the numbers of the runs
(the "check" line compares them with experiment).
"""
import argparse
import gzip
import io
import json
import os
import posixpath                                  # example.json's paths use '/' on every system
import shutil
import sys
import zipfile

GZIP_ABOVE = 200_000
RUN_FILES = ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_projwfc_down", "qe_dos.json",
             "qe_defect_states.json", "qe_relaxed.yaml", "provenance.json")
TITLES = {"host": "Host reference", "q0": "Neutral", "qp1": "Charge +1", "qm1": "Charge -1", "qp2": "Charge +2",
          "qm2": "Charge -2", "ref_n": "N reference (N2)", "q0_m0": "Neutral, moment fixed at 0 (singlet)",
          "qp1_m1": "Charge +1, moment fixed at 1 uB (spin 1/2)", "ref_mo": "Mo reference (bcc)", "ref_s": "S reference (S8)"}

CASES = {
    "al_v": {
        "order": 21, "name": "Vacancy in aluminium", "material": "Al, fcc: 107 atoms (3 x 3 x 3 conventional cells)",
        "speciality": ["Defect", "Vacancy", "Formation energy", "Metal"],
        "summary": "The textbook vacancy of a simple metal: its formation energy against positron-annihilation and "
                   "dilatometry measurements.",
        "experiment": 0.67, "experiment_text": "E_f = 0.67 eV (positron annihilation, dilatometry: 0.66 - 0.68 eV)",
        "tries": [{"id": "no-relax", "title": "Without the relaxation", "about": "The atoms stay where the perfect "
                   "crystal had them: the formation energy goes up a little - the neighbours of an Al vacancy hardly "
                   "move.", "change": {"unset": ["relax"]}}],
    },
    "si_v": {
        "order": 22, "name": "Vacancy in silicon", "material": "Si, diamond: 63 atoms (2 x 2 x 2 conventional cells)",
        "speciality": ["Defect", "Vacancy", "Charge states", "Transition level", "Finite size"],
        "summary": "Silicon's vacancy, neutral and positive, in a 63-atom cell: its formation energy and its (+/0) "
                   "level against experiment - and what a cell this small cannot show.",
        "limits": "In 63 atoms the vacancy's three t2 levels interact with their periodic images and spread into a "
                  "band of about 0.35 eV, so V+ keeps no moment and neither charge state pairs its neighbours: the "
                  "D2d distortion that EPR finds needs a larger cell, and V+'s spin 1/2 a hybrid functional as well "
                  "(the 215-atom illustrative project, for the Advanced plan, shows both). The energies are already close: the formation energy and the "
                  "level converge faster with the cell than the levels' widths.",
        "experiment": 3.6, "experiment_text": "E_f about 3.6 eV (positron annihilation, 3.6 +- 0.2 eV); V+: spin 1/2 "
                                              "and a tetragonal (D2d) distortion (EPR, Watkins)",
        "tries": [{"id": "wide-smearing", "title": "A wide smearing (0.02 Ry)", "about": "The smearing of a metal: "
                   "the vacancy's electrons spread over its levels by 0.27 eV, more than their splitting - compare "
                   "the levels' occupations and the formation energy.", "change": {"set": {"occupations.degauss": 0.02}}}],
    },
    "si_v216": {
        "order": 26, "name": "Vacancy in silicon (215 atoms)", "plans": ["advanced"],
        "material": "Si, diamond: 215 atoms (3 x 3 x 3 conventional cells), k-mesh 2 x 2 x 2",
        "speciality": ["Defect", "Vacancy", "Jahn-Teller", "Charge states", "Spin", "Large cell"],
        "summary": "Silicon's vacancy in a cell large enough for its levels to stay localised: the formation "
                   "energy, the (+/0) level and the Jahn-Teller pairing of its neighbours match experiment - and the "
                   "spin states show where a semi-local functional stops being reliable.",
        "experiment": 3.6, "experiment_text": "E_f about 3.6 eV (positron annihilation, 3.6 +- 0.2 eV); (+/0) about "
                                              "E_VBM + 0.05 eV; V+: spin 1/2 and a tetragonal (D2d) distortion (EPR, "
                                              "Watkins)",
        "limits": "Spin: EPR finds V0 a singlet and V+ a spin 1/2. With the total moment free, PBE gives V0 1.44 uB "
                  "and V+ 0.23 uB; with the moment fixed at the EPR values, 0 and 1 uB (the runs 'moment fixed'), the energy is only "
                  "10 - 13 meV higher - less than the smearing (27 meV) and the accuracy of the functional. PBE does "
                  "not tell these spin states apart: its self-interaction error spreads the vacancy's hole over too "
                  "many atoms, so the levels sit too close together; a hybrid functional (HSE) localises it. The "
                  "energies and the distortion do not depend on this: the formation energy is within the experimental "
                  "error, the (+/0) level within 0.1 eV, and the four neighbours pair up (D2d) in both charge states. "
                  "Cost: about 75 h on 24 cores (each charge state relaxed at Gamma, then a 2 x 2 x 2 run from the "
                  "relaxed positions; the moment-fixed runs at the same positions) - for the Advanced plan's atoms "
                  "and time.",
        "tries": [],
    },
    "nv": {
        "order": 23, "name": "NV- centre in diamond", "material": "C, diamond: 127 atoms (4 x 4 x 4 cells) with N and a "
                                                              "vacancy, charge -1",
        "speciality": ["Defect", "Complex", "Charged", "Spin triplet", "Quantum emitter"],
        "summary": "The nitrogen-vacancy centre: a spin triplet with its spin on the three carbons next to the "
                   "vacancy, as EPR measures it, and its levels in diamond's gap.",
        "experiment": 2.0, "experiment_text": "S = 1 (2 Bohr magnetons); most of the spin on the three C next to the "
                                              "vacancy (EPR hyperfine)",
        "tries": [{"id": "no-spin", "title": "Without spins", "about": "The same centre without spin polarisation: "
                   "the e levels are half filled and the energy is higher than the triplet's.",
                   "change": {"set": {"spin": "none"}}}],
    },
    "cu_v": {
        "order": 24, "name": "Vacancy in copper", "material": "Cu, fcc: 107 atoms (3 x 3 x 3 conventional cells)",
        "speciality": ["Defect", "Vacancy", "Formation energy", "Metal", "Known PBE error"],
        "summary": "Copper's vacancy: PBE gives a formation energy about 20 % below experiment - a known error of the "
                   "functional for the vacancy's inner surface.",
        "experiment": 1.28, "experiment_text": "E_f = 1.28 eV (positron annihilation); PBE usually 1.0 - 1.1 eV",
        "tries": [],
    },
    "mos2_vs": {
        "order": 25, "name": "Sulfur vacancy in MoS2", "material": "MoS2 monolayer: 47 atoms (4 x 4 x 1 cells)",
        "speciality": ["Defect", "Vacancy", "2D", "Chemical potentials", "Defect levels"],
        "summary": "The commonest defect of MoS2 layers (seen in electron microscopy): its formation energy from the "
                   "Mo-rich to the S-rich limit, and its empty Mo-d levels in the gap.",
        "experiment": None, "experiment_text": "the most common point defect of MoS2 layers in STEM; published PBE: "
                                               "about 1.2 - 1.5 eV (Mo-rich) and 2.5 - 3.0 eV (S-rich)",
        "tries": [],
    },
}


def _formation(res, q=0):
    f = res.get("formation") or {}
    return next((c["formation_at_vbm_eV"] for c in f.get("charges") or [] if c["q"] == q), None)


def _energy(z, key):
    import re
    m = re.findall(r"^!\s+total energy\s+=\s+(-?[0-9.]+)\s+Ry", z.read(key).decode("utf-8", "replace"), re.M)
    return float(m[-1]) * 13.605693122994 if m else None


def mos2_limits(z, names):
    """MoS2 V_S's formation energy at the Mo- and S-rich limits from the four runs' SCF energies (the D-2 / D-3
    pilots' runs, made before the runs recorded their energy)."""
    e = {s: _energy(z, f"mos2_vs/{s}/qe_scf.out") for s in ("d2_mos2_vs", "d2_host_mos2", "d3_ref_mo", "d3_ref_s")}
    if None in e.values():
        return {}
    cells = (json.loads(z.read("mos2_vs/d2_host_mos2/recipe.json")).get("defect") or {}).get("cells") or 16
    mu_mo, mu_s = e["d3_ref_mo"], e["d3_ref_s"] / 8
    e_fu = e["d2_host_mos2"] / cells
    dh = e_fu - mu_mo - 2 * mu_s
    s_rich = e["d2_mos2_vs"] - e["d2_host_mos2"] + mu_s
    mo_rich = e["d2_mos2_vs"] - e["d2_host_mos2"] + (e_fu - mu_mo) / 2
    return {"limits": {"S": round(s_rich, 4), "Mo": round(mo_rich, 4)}, "formation_enthalpy_eV": round(dh, 4),
            "summary": [f"S-rich: E_f = {s_rich:.3f} eV", f"Mo-rich: E_f = {mo_rich:.3f} eV",
                        f"MoS2 formation enthalpy {dh:.3f} eV per formula unit (experiment -2.9 eV)"]}


def check_line(case, meta, res):
    """One line: the result against experiment."""
    if case in ("al_v", "cu_v", "si_v", "si_v216"):
        e = _formation(res, 0)
        if e is None:
            return "no formation energy"
        exp = meta["experiment"]
        tag = "OK" if abs(e - exp) <= (0.1 if case == "al_v" else 0.4) else "PBE"
        line = f"{tag}: E_f = {e:.2f} eV against {exp:.2f} eV"
        if case in ("si_v", "si_v216"):
            pair = next((x for x in (res.get("formation") or {}).get("all_pairs") or []
                         if {x.get("from_q"), x.get("to_q")} == {1, 0}), None)
            if pair is not None:
                line += f"; (+/0) at E_VBM {pair['energy_eV']:+.2f} eV (experiment +0.05)"
            p = (res.get("pairs") or {}).get("1") or []
            lv = ((res.get("levels") or {}).get("1") or {}).get("moments") or {}
            if p:
                line += (f"; V+ neighbours {p[0]:.2f} - {p[-1]:.2f} A apart "
                         f"({'paired' if p[-1] - p[0] >= 0.08 else 'not paired'})")
            if lv.get("total") is not None:
                line += f", {abs(lv['total']):.2f} uB"
            fm = res.get("fixed_moments") or {}
            if fm:
                line += "; moments fixed at the EPR values: " + ", ".join(
                    f"q = {int(q):+d} {v['e_fixed_minus_free_eV'] * 1000:+.0f} meV" for q, v in sorted(fm.items()))
        return line
    if case == "nv":
        m = ((res.get("levels") or {}).get("-1") or {}).get("moments") or {}
        on_c = sum(s["moment"] for s in m.get("sites") or [] if s["element"] == "C" and s["where"] == "shell 1")
        tag = "OK" if m.get("total") is not None and abs(abs(m["total"]) - 2) < 0.2 else "CHECK"
        return f"{tag}: {abs(m.get('total') or 0):.2f} uB (S = 1); {on_c:.2f} uB on the three C next to the vacancy"
    if case == "mos2_vs":
        lim = res.get("limits") or {}
        return f"OK: E_f {lim.get('Mo', 0):.2f} eV (Mo-rich) to {lim.get('S', 0):.2f} eV (S-rich)" if lim else "-"
    return "-"


def guide(case, meta, res, runs):
    lines = [f"# {meta['name']}", "", meta["summary"], "", "## What was run", ""]
    for r in runs:
        lines.append(f"- **{r['title']}** ({r['atoms']} atoms){': ' + r['note'] if r.get('note') else ''}")
    lines += ["", "## Against experiment", "", f"Experiment: {meta['experiment_text']}.", "",
              f"This project: {check_line(case, meta, res)}.", ""]
    for x in res.get("summary") or []:
        lines.append(f"    {x}")
    if meta.get("limits"):
        lines += ["", "## Limits", "", meta["limits"]]
    lines += ["", "## Where to look", "",
              "- **Formation energy**: the energy against the Fermi level (with the host reference and the element "
              "references, which this project holds as runs of its own).",
              "- **Defect levels**: the defect's states in the gap, their occupation and spin, and the moments.",
              "- **Relaxation**: how far each atom moved.", "",
              "The defect supercell was made with the Defects tab's builder (narrow smearing for a semiconductor, "
              "the host's for a metal), as a user would make it.", ""]
    return "\n".join(lines)


def round_projections(data: bytes, decimals: int = 4) -> bytes:
    """projwfc.x's projections with the weights to ``decimals`` places (the rest of the file as it is): about half
    the size once gzipped, and still more than the plots show."""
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


def refresh(blobs: dict, summary: dict, recipe: dict) -> None:
    """Bring an older run up to date, in place: the SCF total energy in its summary (runs before D-3), and its
    defect states file read again with the current analysis when it is of an older version (from the full
    projections, before they are rounded or dropped)."""
    import re
    import tempfile
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.join(here, "..", "..", "dft"))
    import prayoga_dft.qe_defect_states as DS
    qe = summary.setdefault("qe", {}) or {}
    summary["qe"] = qe
    if qe.get("total_energy_eV") is None and "qe_scf.out" in blobs:
        m = re.findall(r"^!\s+total energy\s+=\s+(-?[0-9.]+)\s+Ry", blobs["qe_scf.out"].decode("utf-8", "replace"),
                       re.M)
        if m:
            qe["total_energy_eV"] = round(float(m[-1]) * 13.605693122994, 6)
    if not isinstance(recipe.get("defect"), dict) or "qe_projwfc_up" not in blobs:
        return
    old = json.loads(blobs["qe_defect_states.json"]) if "qe_defect_states.json" in blobs else {}
    if int(old.get("version") or 0) >= DS.VERSION:
        return
    with tempfile.TemporaryDirectory() as tmp:
        for name in ("qe_bands.xml", "qe_scf.out", "qe_projwfc_up", "qe_projwfc_down"):
            if name in blobs:
                with open(os.path.join(tmp, name), "wb") as fh:
                    fh.write(blobs[name])
        st = DS.defect_states(tmp, recipe, summary=qe)
    blobs["qe_defect_states.json"] = json.dumps(st, separators=(",", ":")).encode()
    qe["defect_states"] = DS.summary_of(st)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("zip")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "..", "examples", "dft"))
    ap.add_argument("--keep-projections", action="store_true", help="keep the other runs' projections too")
    args = ap.parse_args(argv)
    z = zipfile.ZipFile(args.zip)
    names = z.namelist()
    for case, meta in CASES.items():
        seeds = sorted({n.split("/")[1] for n in names if n.startswith(case + "/") and n.count("/") >= 2})
        if not seeds:
            continue
        res = json.loads(z.read(f"{case}/results.json")) if f"{case}/results.json" in names else {}
        if case == "mos2_vs" and not res:
            res = mos2_limits(z, names)
        exid = f"dft-def-{case.replace('_', '-')}"
        out = os.path.join(args.out, exid)
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(out)
        main_seed = next((s for s in seeds if s.endswith(("_q0", "_qm1", "mos2_vs"))), seeds[0])
        order = [main_seed] + [s for s in seeds if s != main_seed]
        runs_meta, example_runs = [], []
        for seed in order:
            sub = "" if seed == main_seed else seed.split("_", 3)[-1] if seed.startswith("ex_") else seed
            d = os.path.join(out, sub)
            os.makedirs(d, exist_ok=True)
            files = []
            blobs = {name: z.read(f"{case}/{seed}/{name}") for name in RUN_FILES if f"{case}/{seed}/{name}" in names}
            summary = json.loads(z.read(f"{case}/{seed}/summary.json"))
            recipe = json.loads(z.read(f"{case}/{seed}/recipe.json"))
            refresh(blobs, summary, recipe)
            if seed != main_seed and not args.keep_projections:
                blobs.pop("qe_projwfc_up", None)          # the states file holds what the defect tabs need
                blobs.pop("qe_projwfc_down", None)
            for name in ("qe_projwfc_up", "qe_projwfc_down"):
                if name in blobs:
                    blobs[name] = round_projections(blobs[name])
            for name, data in blobs.items():
                if len(data) > GZIP_ABOVE:
                    with gzip.open(os.path.join(d, name + ".gz"), "wb", compresslevel=9) as fh:
                        fh.write(data)
                    files.append(posixpath.join(sub, name + ".gz") if sub else name + ".gz")
                else:
                    with open(os.path.join(d, name), "wb") as fh:
                        fh.write(data)
                    files.append(posixpath.join(sub, name) if sub else name)
            with open(os.path.join(d, "recipe.json"), "w", encoding="utf-8") as fh:
                json.dump(recipe, fh, indent=1)
            with open(os.path.join(d, "summary.json"), "w", encoding="utf-8") as fh:
                json.dump(summary, fh, indent=1)
            rec = json.loads(z.read(f"{case}/{seed}/recipe.json"))
            tag = seed.split("_", 3)[-1] if seed.startswith("ex_") else seed
            title = TITLES.get(tag) or ("Host reference" if "host" in seed else
                                        f"{tag.split('_')[-1].capitalize()} reference" if "ref" in seed else tag)
            runs_meta.append({"title": title, "atoms": len(rec["structure"]["atoms"]), "note": rec.get("name")})
            if seed != main_seed:
                example_runs.append({"seed": seed, "title": title, "recipe": posixpath.join(sub, "recipe.json"),
                                     "run": posixpath.join(sub, "summary.json"), "files": files})
            else:
                main_files = files
        ex = {"id": exid, "order": meta["order"], "name": meta["name"], "material": meta["material"],
              "speciality": meta["speciality"], "summary": meta["summary"], "seed": main_seed,
              "recipe": "recipe.json", "run": "summary.json", "files": main_files,
              "reference": f"Experiment: {meta['experiment_text']}", "check": check_line(case, meta, res),
              "tries": meta["tries"], "runs": example_runs}
        if meta.get("plans"):
            ex["plans"] = meta["plans"]
        with open(os.path.join(out, "example.json"), "w", encoding="utf-8") as fh:
            json.dump(ex, fh, indent=1, ensure_ascii=False)
        with open(os.path.join(out, "GUIDE.md"), "w", encoding="utf-8") as fh:
            fh.write(guide(case, meta, res, runs_meta))
        size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(out) for f in fs)
        print(f"{exid}: {len(order)} runs, {size / 1e6:.1f} MB - {ex['check']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
