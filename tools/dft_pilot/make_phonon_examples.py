# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Build the phonon illustrative projects (examples/dft/dft-ph-si, dft-ph-mgo, dft-ph-fe by DFPT; dft-ph-si-fd,
dft-ph-mgo-fd by finite displacements) from the export of their runs (tools/dft_pilot/export_phonon_examples.py ->
build/phonon-examples.zip) or from runs' downloads (the result's "Download the run" zip, --run seed=zip):

    python tools/dft_pilot/make_phonon_examples.py build/phonon-examples.zip [--out examples/dft]
    python tools/dft_pilot/make_phonon_examples.py --run fd_si=fd_si_qe_runV3.zip --run fd_mgo=fd_mgo_qe_run.zip

Only the seeds in the input are built (--only to choose among them). A finite-displacement project keeps phonopy's
file (qe_phonopy.yaml: the cell, supercell, displacements, forces, NAC) and the supercells' forces and SCF outputs
(qe_fd_forces.zip) instead of ph.x's matrices.

One project per material, each a finished run with its phonons: the run's files (bands, projections, SCF output,
provenance, run zip) and the phonon files - qe_phonons.json (rewritten with the Born charges' charge-neutrality sum
rule, ph.x's own kept as born_raw, for runs made before it), ph.x's matrices with the force constants (qe_ph_dyn.zip),
matdyn.x's <seed>.freq / .freq.gp / .phdos. Files over 200 kB gzipped; projections to 4 places; the user's e-mail
dropped from the provenance copies (the run zip's too). example.json and GUIDE.md from the text below, with the
numbers the run script's analysis reads from the files (run_phonon_examples.analyse).
"""
import argparse
import gzip
import io
import json
import os
import shutil
import sys
import zipfile
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_phonon_examples as RP  # noqa: E402 - the recipes' analysis and its references

GZIP_ABOVE = 200_000
RUN_FILES = ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_projwfc_down", "provenance.json",
             "qe_run.zip", "qe_phonons.json", "qe_ph_dyn.zip", "matdyn.freq", "matdyn.freq.gp", "matdyn.phdos",
             "qe_phonopy.yaml", "qe_fd_forces.zip")
FD_RUN_FILES = ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_projwfc_down", "provenance.json",
                "qe_phonons.json")               # a run zip's own names; <seed>_qe_phonopy.yaml / _qe_fd_forces.zip too
THZ = RP.THZ

# MgO's experiment (22 Dec 2026, Sundeep): the frequencies, the neutron data, epsilon_inf; Z* is derived, not measured
MGO_REF = ("TO at Γ 396 cm⁻¹: He et al., Phys. Rev. B 89, 064305 (2014), Table VII (experiment; LO 710 there). LO by "
           "neutron scattering at room temperature: Sangster, Peckham & Saunderson, J. Phys. C 3, 1026 (1970), Table 1 "
           "- no point at Γ; 21.73 ± 0.25 THz (724.8 cm⁻¹) at q = (0.1, 0.1, 0.1) 2π/a and 16.61 ± 0.20 THz (554.0 "
           "cm⁻¹) at X; ε∞ 2.96 from its Table 4 (experiment; n² = 3.01 from n = 1.736, Hofmeister, Keppel & Speck, "
           "MNRAS 345, 16 (2003)). Z* is not measured: 1.96 is derived from TO 396, LO 710 and ε∞ 3.0 through the "
           "LO-TO relation (1.95-1.99 over the measured values).")

META = {
    "ph_si": {
        "id": "dft-ph-si", "order": 36, "name": "Si phonons: dispersion, DOS and ε∞ by DFPT",
        "material": "Silicon, diamond structure (2 atoms), experimental lattice, fixed occupations",
        "speciality": ["Phonons", "DFPT", "Dispersion", "Phonon DOS", "Dielectric constant"],
        "summary": "The phonon dispersion of silicon along Γ-X-W-K-Γ-L-U-W-L-K|U-X from density-functional "
                   "perturbation theory on a 4 × 4 × 4 q-mesh, its density of states, and ε∞ - against neutron "
                   "scattering.",
        "tries": [
            {"id": "coarse-q", "title": "A coarse 2 × 2 × 2 q-mesh",
             "about": "Three q-points instead of eight, a quarter of ph.x's time: Γ, X and L are still exact, but the "
                      "branches between L, U, W and K wiggle - the force constants reach too few neighbours.",
             "change": {"set": {"phonons.qmesh": [2, 2, 2]}}},
            {"id": "smearing", "title": "Smearing instead of fixed occupations",
             "about": "As a metal would be run: the same frequencies, but ε∞ and the Born charges disappear (ph.x "
                      "computes them for insulators only), and pw.x carries empty bands.",
             "change": {"set": {"occupations": {"kind": "smearing", "smearing": "mv", "degauss": 0.01}}}},
            {"id": "no-asr", "title": "No acoustic sum rule",
             "about": "q2r.x and matdyn.x without the sum rule: the acoustic modes at Γ come out at ph.x's own -14 "
                      "cm⁻¹ instead of 0 - the size of the numerical error the sum rule removes.",
             "change": {"set": {"phonons.asr": "no"}}},
        ],
    },
    "ph_mgo": {
        "id": "dft-ph-mgo", "order": 37, "name": "MgO phonons: LO-TO splitting, Born charges and ε∞",
        "material": "Magnesium oxide, rock salt (2 atoms), experimental lattice, fixed occupations",
        "speciality": ["Phonons", "DFPT", "Polar crystal", "LO-TO splitting", "Born charges"],
        "summary": "A polar crystal: the optical mode at Γ splits into a transverse (TO) and a longitudinal (LO) "
                   "mode through the macroscopic field, which DFPT gets from ε∞ and the Born effective charges. "
                   "Phonons on a 4 × 4 × 4 q-mesh against infrared and neutron data.",
        "tries": [
            {"id": "no-dielectric", "title": "Without ε∞ and the Born charges",
             "about": "dielectric: false - no electric-field perturbation, so no non-analytic term: the LO mode at Γ "
                      "falls onto the TO mode and the dispersion near Γ is wrong.",
             "change": {"set": {"phonons.dielectric": False}}},
            {"id": "loose-tr2", "title": "The default threshold tr2_ph 1e-14",
             "about": "A looser self-consistency threshold for the linear response than this project's 1e-16: "
                      "faster, and here the frequencies move by less than a wavenumber.",
             "change": {"unset": ["phonons.tr2_ph"]}},
        ],
    },
    "ph_fe": {
        "id": "dft-ph-fe", "order": 38, "name": "bcc Fe phonons: a magnetic metal by DFPT",
        "material": "Iron, bcc (1 atom), ferromagnetic, experimental lattice, smearing",
        "speciality": ["Phonons", "DFPT", "Ferromagnet", "Metal", "Known PBE error"],
        "summary": "Phonons of a magnetic metal: spin-polarised DFPT with smearing on a 4 × 4 × 4 q-mesh, against "
                   "neutron scattering - H and the upper branches at N agree, the soft modes (N TA₁, P) come out "
                   "stiffer than measured.",
        "tries": [
            {"id": "coarse-q", "title": "A coarse 2 × 2 × 2 q-mesh",
             "about": "Three q-points instead of eight - minutes instead of more than an hour, but N and P are then "
                      "interpolated rather than computed.",
             "change": {"set": {"phonons.qmesh": [2, 2, 2]}}},
            {"id": "smearing", "title": "Less smearing (0.01 Ry)",
             "about": "The soft N TA₁ mode is sensitive to the smearing of the Fermi surface; a smaller width needs a "
                      "denser k-mesh to stay converged.",
             "change": {"set": {"occupations.degauss": 0.01}}},
        ],
    },
}
META["fd_si"] = {
    "id": "dft-ph-si-fd", "order": 39, "name": "Si phonons by finite displacements (phonopy) against DFPT",
    "material": "Silicon, diamond structure (2 atoms), experimental lattice, fixed occupations",
    "speciality": ["Phonons", "Finite displacements", "phonopy", "Supercell", "DFPT comparison"],
    "summary": "The same silicon as dft-ph-si, by finite displacements: phonopy displaces one atom in a 64-atom "
               "supercell, pw.x computes the forces, and the force constants give the dispersion - within a few "
               "cm⁻¹ of DFPT at Γ, X and L, with ε∞ from ph.x at Γ.",
    "tries": [
        {"id": "small-supercell", "title": "A 3 × 3 × 3 supercell of the primitive cell",
         "about": "54 atoms, a little smaller, but X and L are not on its q-grid: they are interpolated, and the "
                  "transverse acoustic mode at X comes out about 12 % low (122 against DFPT's 139 cm⁻¹).",
         "change": {"set": {"phonons.supercell": [3, 3, 3]}}},
        {"id": "no-nac", "title": "Without ph.x at Γ",
         "about": "nac: off - no ε∞ and Born charges, and in silicon nothing changes in the frequencies: a "
                  "non-polar crystal has no LO-TO splitting. The run is shorter by ph.x's Γ point.",
         "change": {"set": {"phonons.nac": "off"}}},
    ],
}
META["fd_mgo"] = {
    "id": "dft-ph-mgo-fd", "order": 40, "name": "MgO phonons by finite displacements: LO-TO from ph.x at Γ",
    "material": "Magnesium oxide, rock salt (2 atoms), experimental lattice, fixed occupations, PAW",
    "speciality": ["Phonons", "Finite displacements", "phonopy", "LO-TO splitting", "DFPT comparison"],
    "summary": "A polar crystal by finite displacements: two displaced 64-atom supercells give the short-range force "
               "constants, and ε∞ and the Born charges from ph.x at Γ give the LO-TO term - the same TO / LO at Γ as "
               "DFPT (dft-ph-mgo) to 0.2 cm⁻¹.",
    "tries": [
        {"id": "no-nac", "title": "Without the LO-TO term",
         "about": "nac: off - the supercell forces alone: the LO mode at Γ falls onto the TO mode (about 397 "
                  "cm⁻¹ instead of 701), and the optical branches near Γ are wrong.",
         "change": {"set": {"phonons.nac": "off"}}},
        {"id": "bigger-displacement", "title": "A larger displacement (0.03 Å)",
         "about": "Three times phonopy's 0.01 Å: the forces are larger against the SCF's noise but less harmonic; "
                  "here the frequencies move by about a wavenumber.",
         "change": {"set": {"phonons.displacement": 0.03}}},
    ],
}
SEEDS = list(META)
FD_SEEDS = ("fd_si", "fd_mgo")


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


def with_sum_rules(ph: dict) -> dict:
    """qe_phonons.json with the Born charges' charge neutrality (as runs after 22 Dec 2026 write it)."""
    from prayoga_dft.qe_phonons import born_asr
    g = dict(ph.get("gamma") or {})
    if g.get("born") and not g.get("born_raw"):
        g["born_raw"], g["born"] = g["born"], born_asr(g["born"])
    return dict(ph, gamma=g)


def public_provenance(blobs: dict) -> None:
    """The provenance copies without the user's e-mail (the file and the run zip's)."""
    if "provenance.json" not in blobs:
        return
    prov = json.loads(blobs["provenance.json"])
    if isinstance(prov.get("user"), dict):
        prov["user"].pop("email", None)
    blobs["provenance.json"] = json.dumps(prov, indent=1, ensure_ascii=False).encode()
    if "qe_run.zip" in blobs:
        src, buf = zipfile.ZipFile(io.BytesIO(blobs["qe_run.zip"])), io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dst:
            for info in src.infolist():
                data = src.read(info.filename)
                if info.filename == "provenance.json":
                    data = blobs["provenance.json"]
                elif info.filename == "qe_phonons.json" and "qe_phonons.json" in blobs:
                    data = blobs["qe_phonons.json"]
                dst.writestr(info, data)
        blobs["qe_run.zip"] = buf.getvalue()


def _f(v, d=1):
    return "-" if v is None else f"{v:.{d}f}"


def check_line(seed: str, ok: bool, n: dict) -> str:
    p = n["points"]
    if seed == "fd_si":
        return (f"{'OK' if ok else 'CHECK'}: X {', '.join(_f(v) for v in sorted(set(p['X'])))} and L "
                f"{', '.join(_f(v) for v in sorted(set(p['L'])))} cm⁻¹ against dft-ph-si's DFPT run (within max(5 "
                "cm⁻¹, 2 %)) and neutron scattering (within max(15 cm⁻¹, 8 %)); "
                f"ε∞ {_f(n['epsilon_inf'], 2)} from ph.x at Γ; no imaginary modes; regression on the stack run")
    if seed == "fd_mgo":
        mg = next((b["zxx"] for b in n["born"] if b["atom"] == 1), None)
        return (f"{'OK' if ok else 'CHECK'}: TO {_f(sorted(p['G'])[3])} and LO {_f(n['lo_near_gamma'])} cm⁻¹ at Γ and "
                "X against dft-ph-mgo's DFPT run (within max(5 cm⁻¹, 2 %)); TO against 396 (He et al.), LO "
                f"{_f(n['lo_gl_02'])} at (0.1, 0.1, 0.1) 2π/a and {_f(max(p['X']))} at X against Sangster's 724.8 and "
                f"554.0 (within 8 %); ε∞ {_f(n['epsilon_inf'], 2)}, Z*(Mg) {_f(mg, 2)} from ph.x at Γ; regression on "
                "the stack run")
    if seed == "ph_si":
        return (f"{'OK' if ok else 'CHECK'}: Γ {_f(p['G'][-1])} cm⁻¹, X {', '.join(_f(v) for v in sorted(set(p['X'])))}, "
                f"L {', '.join(_f(v) for v in sorted(set(p['L'])))} cm⁻¹ against neutron scattering (within max(15 "
                f"cm⁻¹, 8 %)); ε∞ {_f(n['epsilon_inf'], 2)} by regression only (experiment 11.9: PBE overestimates "
                "it through the gap error); no imaginary modes; regression on the stack run")
    if seed == "ph_mgo":
        mg = next((b["zxx"] for b in n["born"] if b["atom"] == 1), None)
        return (f"{'OK' if ok else 'CHECK'}: TO {_f(sorted(p['G'])[3])} cm⁻¹ at Γ against 396 (He et al.); LO "
                f"{_f(n['lo_gl_02'])} at (0.1, 0.1, 0.1) 2π/a and {_f(max(p['X']))} at X against Sangster's neutron "
                f"724.8 and 554.0 (within 8 %); ε∞ {_f(n['epsilon_inf'], 2)} against 2.96 ± 0.35; Z*(Mg) {_f(mg, 2)} "
                "against 1.96 ± 0.15 (derived, not measured); regression on the stack run")
    return (f"{'OK' if ok else 'CHECK'}: H {_f(p['H'][0])} cm⁻¹ against 285 (8.55 THz) and N "
            f"{_f(sorted(p['N'])[1])} / {_f(sorted(p['N'])[2])} against 213 / 307 (within 8 %); the soft modes N TA₁ "
            f"{_f(sorted(p['N'])[0])} and P {_f(p['P'][0])} cm⁻¹ against 150 and 212 measured - stiffer (semilocal DFT "
            "at N): regression only; no imaginary modes")


def _thz(v):
    return f"{v / THZ:.2f}"


def guide_fd(seed: str, n: dict, summary: dict, recipe: dict) -> str:
    """GUIDE.md of a finite-displacement project."""
    m = META[seed]
    p = n["points"]
    qe = summary.get("qe") or {}
    ph = qe.get("phonons") or {}
    each = ph.get("seconds_per_supercell") or []
    nd = len(each)
    t_sc = f"{_f(sum(each) / nd, 0)} s each" if nd else "-"
    L = [f"# {m['name']}", "", m["summary"], "", "## What was run", ""]
    if seed == "fd_si":
        L += ["dft-ph-si's recipe - the cell at the experimental lattice, Si.pbe-n-rrkjus_psl.1.0.0.UPF (ultrasoft), "
              "30 / 240 Ry, fixed occupations - with **phonons by finite displacements** (phonopy) instead of DFPT. "
              "The default supercell is **2 × 2 × 2 of the cubic cell** (64 atoms, 10.9 Å to the nearest image): "
              "Γ, X, W and L lie on its q-grid, so their frequencies are computed, not interpolated. Silicon's "
              f"symmetry needs **{nd} displaced supercell{'' if nd == 1 else 's'}** (0.01 Å). ε∞ and the Born charges "
              "come from ph.x at Γ on the cell (nac: auto, for an insulator with fixed occupations)."]
    else:
        L += ["dft-ph-mgo's recipe - the PAW files Mg.pbe-n-kjpaw_psl.0.3.0.UPF and O.pbe-n-kjpaw_psl.0.1.UPF, 50 / 400 "
              "Ry, fixed occupations - by finite displacements on **2 × 2 × 2 of the cubic cell** (64 atoms, 8.4 Å; "
              "Γ, X, W, L on its q-grid). The default would be 4 × 4 × 4 of the primitive cell (128 atoms), about six "
              f"times as long. **{nd} displaced supercells** (one Mg, one O). The **LO-TO term** comes from ph.x at "
              "Γ on the cell: ε∞ and the Born charges, which phonopy adds as the non-analytic term."]
    L += ["", f"Quantum ESPRESSO 7.5 and phonopy on {qe.get('nprocs')} processes: the supercell SCF {t_sc}, the whole "
          f"run {_f((qe.get('seconds') or 0) / 60)} min. pw.x's own memory estimate for a supercell: "
          f"{_f((ph.get('pw_memory_mb') or 0) / 1024, 2)} GB.", "", "## The result", ""]
    ref = RP.REGRESSION[RP.CROSS[seed]]["points"]

    def row(lab, name, expt):
        vals = []
        for v in (RP.acoustic_free(p[lab]) if lab == "G" else p[lab]):
            if not vals or abs(v - vals[-1]) > 3.0:
                vals.append(v)
        return f"| {name} | {' / '.join(_f(v) for v in vals)} | {' / '.join(_f(v) for v in ref[lab])} | {expt} |"
    L += ["| Point | Finite displacements (cm⁻¹) | DFPT (cm⁻¹) | Experiment (cm⁻¹) |", "| --- | --- | --- | --- |"]
    if seed == "fd_si":
        L += [row("G", "Γ (optical)", "518"), row("X", "X (TA, LA = LO, TO)", "150 / 411 / 464"),
              row("L", "L (TA, LA, LO, TO)", "114 / 379 / 420 / 490"), "",
              "DFPT: dft-ph-si's run. Experiment: neutron scattering, Nilsson & Nelin, Phys. Rev. B 6, 3777 (1972).", "",
              f"The two methods agree to within 2 cm⁻¹ at every point; ε∞ = {_f(n['epsilon_inf'], 2)} as in dft-ph-si. "
              "The lowest frequency next to Γ is "
              f"{_f((n.get('near_gamma') or {}).get('min_cm1'), 2)} cm⁻¹: no small imaginary acoustic modes, which "
              "noisy supercell forces would show there."]
    else:
        mg = next((b["zxx"] for b in n["born"] if b["atom"] == 1), None)
        L += [row("G", "Γ (TO, LO next to Γ)", "396 / -"), row("X", "X (LO last)", "- / - / - / 554.0"),
              f"| LO at (0.1, 0.1, 0.1) 2π/a | {_f(n['lo_gl_02'])} | {_f(RP.REGRESSION['ph_mgo']['lo_gl_02'])} | "
              "724.8 ± 8.3 |", "",
              "DFPT: dft-ph-mgo's run. Experiment: " + MGO_REF, "",
              f"**LO-TO splitting.** ε∞ {_f(n['epsilon_inf'], 2)} and Z*(Mg) {_f(mg, 2)} from ph.x at Γ, phonopy's "
              f"non-analytic term: LO {_f(n['lo_near_gamma'])} cm⁻¹ next to Γ. The supercells alone give the TO "
              "mode; the “Without the LO-TO term” try shows the LO mode falling onto it."]
    L += ["", f"This project: {check_line(seed, True, n)}.", "", "## Where to look", "",
          "- **Phonons** tab of the result: the dispersion and DOS, the method (finite displacements), the supercell "
          "and its displacements, and ε∞ and the Born charges from ph.x at Γ.",
          "- The run's files: qe_phonons.json, phonopy's own file qe_phonopy.yaml (the cell, supercell, displacements, "
          "forces and NAC - `phonopy-load qe_phonopy.yaml` reads it), and qe_fd_forces.zip (each supercell's forces "
          "and pw.x output).",
          "- **Phonons** tab of the form: Method *finite displacements*, the supercell (with which labelled points "
          "are computed and which interpolated), the LO-TO term, and the time and memory of a supercell's SCF.", ""]
    return "\n".join(L)


def guide(seed: str, n: dict, summary: dict, recipe: dict) -> str:
    if seed in FD_SEEDS:
        return guide_fd(seed, n, summary, recipe)
    m = META[seed]
    p = n["points"]
    qe = summary.get("qe") or {}
    steps = qe.get("steps") or {}
    ph_s = (steps.get("phonons") or {}).get("seconds")
    L = [f"# {m['name']}", "", m["summary"], "", "## What was run", ""]
    lat = "experimental lattice (not relaxed with PBE: PBE's own lattice constant differs by about 1 %, which moves the " \
          "frequencies by a few per cent)"
    if seed == "ph_si":
        L += [f"dft-si's cell at the {lat}, its pseudopotential (Si.pbe-n-rrkjus_psl.1.0.0.UPF, SSSP efficiency) and "
              "cutoffs (30 / 240 Ry), and its band path. **Fixed occupations** - silicon is an insulator - so pw.x "
              "carries only the 4 occupied bands and ph.x also gives ε∞ and the Born charges. SCF k-mesh 8 × 8 × 8, "
              "conv_thr 1e-12 Ry; phonons on a **4 × 4 × 4 q-mesh** (8 q-points after symmetry, 6 modes each, and the "
              "electric field at Γ), tr2_ph 1e-14, acoustic sum rule *crystal*, the phonon DOS on a 20³ mesh."]
    elif seed == "ph_mgo":
        L += [f"dft-mgo's cell at the {lat}, its PAW files (Mg.pbe-n-kjpaw_psl.0.3.0.UPF, O.pbe-n-kjpaw_psl.0.1.UPF) "
              "and cutoffs (50 / 400 Ry) and its band path, with **fixed occupations**. SCF k-mesh 8 × 8 × 8, conv_thr "
              "1e-12 Ry; phonons on a **4 × 4 × 4 q-mesh**, **tr2_ph 1e-16** (a polar crystal), ε∞ and the Born "
              "charges at Γ (dielectric auto: on with fixed occupations), acoustic sum rule *crystal*, the DOS on 20³."]
    else:
        L += [f"dft-fe's cell at the {lat}, its PAW file (Fe.pbe-spn-kjpaw_psl.0.2.1.UPF, semicore 3s 3p) and cutoffs "
              "(90 / 1080 Ry) and its band path. A **collinear ferromagnet** and a **metal**: spin-polarised, "
              "Marzari-Vanderbilt smearing 0.02 Ry, SCF k-mesh 16 × 16 × 16, conv_thr 1e-12 Ry; phonons on a "
              "**4 × 4 × 4 q-mesh** (8 q-points, 3 modes each; no ε∞ - a metal has none), acoustic sum rule "
              f"*crystal*, the DOS on 20³. The moment: {_f(qe.get('total_magnetization'), 2)} μB per atom "
              "(experiment 2.22 μB)."]
    L += ["", f"Quantum ESPRESSO 7.5 on {qe.get('nprocs')} processes: ph.x {_f(ph_s / 60 if ph_s else None)} min, the "
          f"whole run {_f((qe.get('seconds') or 0) / 60)} min.", "", "## The result", ""]
    if seed == "ph_si":
        L += ["| Point | This run (cm⁻¹) | Experiment (cm⁻¹) |", "| --- | --- | --- |",
              f"| Γ (optical) | {_f(p['G'][-1])} | 518 |",
              f"| X (TA, LA = LO, TO) | {' / '.join(_f(v) for v in sorted(set(p['X'])))} | 150 / 411 / 464 |",
              f"| L (TA, LA, LO, TO) | {' / '.join(_f(v) for v in sorted(set(p['L'])))} | 114 / 379 / 420 / 490 |",
              "", "Experiment: neutron scattering, Nilsson & Nelin, Phys. Rev. B 6, 3777 (1972), 296 K.", "",
              f"**ε∞ = {_f(n['epsilon_inf'], 2)}** against 11.9 measured: PBE overestimates it, because it "
              "underestimates the gap - so ε∞ is checked by regression on this run, not against experiment. The Born charges are zero by symmetry in "
              "silicon; ph.x's own values (up to 0.09 on this k-mesh) are made exactly zero by the charge-neutrality "
              "sum rule, as the result view shows."]
    elif seed == "ph_mgo":
        mg = next((b["zxx"] for b in n["born"] if b["atom"] == 1), None)
        L += ["| | This run | Experiment |", "| --- | --- | --- |",
              f"| TO at Γ (cm⁻¹) | {_f(sorted(p['G'])[3])} | 396 |",
              f"| LO at (0.1, 0.1, 0.1) 2π/a (cm⁻¹) | {_f(n['lo_gl_02'])} | 724.8 ± 8.3 |",
              f"| LO at X (cm⁻¹) | {_f(max(p['X']))} | 554.0 ± 6.7 |",
              f"| LO next to Γ (cm⁻¹) | {_f(n['lo_near_gamma'])} | - (no neutron point at Γ) |",
              f"| ε∞ | {_f(n['epsilon_inf'], 2)} | 2.96 |", f"| Z*(Mg) | {_f(mg, 2)} | 1.96 (derived) |",
              "", "Experiment: " + MGO_REF, "",
              "**LO-TO splitting.** At Γ itself a polar crystal's optical mode depends on the direction from which q "
              "goes to zero: the longitudinal mode carries a macroscopic electric field that the transverse modes do "
              f"not. q2r.x and matdyn.x add this non-analytic term from ε∞ and Z*: TO {_f(sorted(p['G'])[3])} cm⁻¹, "
              f"LO {_f(n['lo_near_gamma'])} cm⁻¹ - the jump at Γ in the dispersion. The “Without ε∞ and the Born "
              "charges” try shows what goes missing."]
    else:
        N = sorted(p["N"])
        L += ["| Point | This run (cm⁻¹ / THz) | Experiment (THz) |", "| --- | --- | --- |",
              f"| H | {_f(p['H'][0])} / {_thz(p['H'][0])} | 8.55 |",
              f"| N TA₁, TA₂, L | {' / '.join(_f(v) for v in N)} ({' / '.join(_thz(v) for v in N)} THz) | 4.5 / 6.4 / 9.2 |",
              f"| P | {_f(p['P'][0])} / {_thz(p['P'][0])} | 6.35 |",
              "", "Experiment: neutron scattering, Minkiewicz, Shirane & Nathans, Phys. Rev. 162, 528 (1967), 296 K.", "",
              "**H and the upper branches at N agree with experiment; the soft modes do not.** N TA₁ comes out "
              f"{100 * (N[0] - 150.1) / 150.1:+.0f} % and P {100 * (p['P'][0] - 211.8) / 211.8:+.0f} % above the "
              "measured values. H, N and P are points of the 4 × 4 × 4 q-mesh, so these are ph.x's own values, not "
              "interpolation. The N point is \"particularly challenging for all functionals\" in a comparison of "
              "LDA, PBE and meta-GGA phonons of bcc Fe (arXiv 2107.11850), and N TA₁ is sensitive to the smearing of "
              "the Fermi surface; GGA DFPT with spin polarisation and core corrections reproduces Fe's dispersion "
              "well overall (Dal Corso & de Gironcoli, Phys. Rev. B 62, 273 (2000)). This project checks those two "
              "modes by regression on its own run, not against experiment."]
    L += ["", f"This project: {check_line(seed, True, n)}.", "", "## Where to look", "",
          "- **Phonons** tab of the result: the dispersion with the DOS beside it (cm⁻¹, THz or meV), the frequencies "
          "at Γ with the acoustic sum rule (*ph.x's own* shows them without), and for an insulator ε∞ and the Born "
          "charges.",
          "- The run's files: qe_phonons.json (the dispersion, DOS, Γ), the dynamical matrices and force constants "
          f"(qe_ph_dyn.zip, for your own q2r.x / matdyn.x), matdyn.x's `{seed}.freq`, `{seed}.freq.gp` and "
          f"`{seed}.phdos`; *Download figures* has the dispersion and the DOS as PNG and SVG.",
          "- **Phonons** tab of the form: the q-mesh, tr2_ph, the sum rule, ε∞ / Born charges and the DOS, with ph.x's "
          "estimated time.", ""]
    return "\n".join(L)


def from_run_zip(seed: str, path: str) -> tuple:
    """(blobs, summary, recipe) of a run's download zip (qe_run.json, recipe.yaml, the files; <seed>_ prefixes off)."""
    import yaml
    z = zipfile.ZipFile(path)
    names = {os.path.basename(nm): nm for nm in z.namelist()}
    pre = next((nm[:-len("_qe_phonopy.yaml")] for nm in names if nm.endswith("_qe_phonopy.yaml")), seed)
    blobs = {nm: z.read(names[nm]) for nm in FD_RUN_FILES if nm in names}
    for nm in ("qe_phonopy.yaml", "qe_fd_forces.zip"):
        if f"{pre}_{nm}" in names:
            blobs[nm] = z.read(names[f"{pre}_{nm}"])
    blobs["qe_run.zip"] = open(path, "rb").read()
    qe = json.loads(z.read(names["qe_run.json"]))
    summary = {"seed": seed, "qe": qe, "warnings": list(qe.get("warnings") or []), "phonon_part": None}
    return blobs, summary, yaml.safe_load(z.read(names["recipe.yaml"]))


def from_export(z, seed: str) -> Optional[tuple]:
    names = set(z.namelist())
    if f"{seed}/summary.json" not in names:
        return None
    blobs = {nm: z.read(f"{seed}/{nm}") for nm in RUN_FILES if f"{seed}/{nm}" in names}
    if seed in FD_SEEDS and "qe_run.zip" in blobs:      # an export from before these two were in it: the run zip's
        inner = zipfile.ZipFile(io.BytesIO(blobs["qe_run.zip"]))
        for nm in ("qe_phonopy.yaml", "qe_fd_forces.zip"):
            hit = [x for x in inner.namelist() if os.path.basename(x).endswith(nm)]
            if nm not in blobs and hit:
                blobs[nm] = inner.read(hit[0])
    return blobs, json.loads(z.read(f"{seed}/summary.json")), json.loads(z.read(f"{seed}/recipe.json"))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("zip", nargs="?", help="export_phonon_examples.py's zip")
    ap.add_argument("--run", action="append", default=[], metavar="SEED=ZIP", help="a run's download zip")
    ap.add_argument("--only", help="seeds, comma-separated")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "..", "examples", "dft"))
    args = ap.parse_args(argv)
    inputs = {}
    if args.zip:
        z = zipfile.ZipFile(args.zip)
        for seed in SEEDS:
            got = from_export(z, seed)
            if got:
                inputs[seed] = got
    for item in args.run:
        seed, _, path = item.partition("=")
        if seed not in META or not path:
            raise SystemExit(f"--run {item}: seed=zip with a seed of {', '.join(SEEDS)}")
        inputs[seed] = from_run_zip(seed, path)
    if args.only:
        inputs = {k: v for k, v in inputs.items() if k in args.only.split(",")}
    if not inputs:
        raise SystemExit("nothing to build: give the export zip or --run seed=zip")
    for seed, (blobs, summary, recipe) in inputs.items():
        m = META[seed]
        if "qe_phonons.json" not in blobs or "qe_projwfc_up" not in blobs:
            raise SystemExit(f"{seed}: no phonons or projections in the input")
        ph = with_sum_rules(json.loads(blobs["qe_phonons.json"]))
        blobs["qe_phonons.json"] = json.dumps(ph, separators=(",", ":")).encode()
        public_provenance(blobs)
        for nm in ("qe_projwfc_up", "qe_projwfc_down"):
            if nm in blobs:
                blobs[nm] = round_projections(blobs[nm])
        qph = ((summary.get("qe") or {}).get("phonons") or {})
        if seed in FD_SEEDS and qph:                     # runs before 22 Dec: the supercell's atoms, its SCFs as a step
            qph.setdefault("supercell_atoms", ph.get("supercell_atoms"))
            steps = summary["qe"].setdefault("steps", {})
            if "supercells" not in steps and qph.get("seconds_per_supercell"):
                summary["qe"]["steps"] = {"supercells": {"seconds": round(sum(qph["seconds_per_supercell"]), 1)},
                                          **steps}
        ok, lines, n = RP.analyse(seed, ph, summary.get("qe") or {})
        print(f"{seed}: {'OK' if ok else 'CHECK'}\n    " + "\n    ".join(lines), file=sys.stderr)
        out = os.path.join(args.out, m["id"])
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(out)
        files = []
        for nm, data in blobs.items():
            if len(data) > GZIP_ABOVE and not nm.endswith(".zip"):
                with gzip.open(os.path.join(out, nm + ".gz"), "wb", compresslevel=9) as fh:
                    fh.write(data)
                files.append(nm + ".gz")
            else:
                with open(os.path.join(out, nm), "wb") as fh:
                    fh.write(data)
                files.append(nm)
        with open(os.path.join(out, "recipe.json"), "w", encoding="utf-8") as fh:
            json.dump(recipe, fh, indent=1, ensure_ascii=False)
        with open(os.path.join(out, "summary.json"), "w", encoding="utf-8") as fh:
            json.dump({k: v for k, v in summary.items() if k != "job_id"}, fh, indent=1)
        check = check_line(seed, ok, n)
        ex = {"id": m["id"], "order": m["order"], "name": m["name"], "material": m["material"],
              "speciality": m["speciality"], "summary": m["summary"], "seed": seed, "recipe": "recipe.json",
              "run": "summary.json", "files": files, "reference": REFERENCE[seed], "check": check, "tries": m["tries"]}
        with open(os.path.join(out, "example.json"), "w", encoding="utf-8") as fh:
            json.dump(ex, fh, indent=1, ensure_ascii=False)
        with open(os.path.join(out, "GUIDE.md"), "w", encoding="utf-8") as fh:
            fh.write(guide(seed, n, summary, recipe))
        size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(out) for f in fs)
        print(f"{m['id']}: {size / 1e6:.1f} MB - {check}", file=sys.stderr)
    return 0


REFERENCE = {"ph_si": "Neutron scattering (Nilsson & Nelin 1972); ε∞ 11.9 measured - PBE overestimates it, so ε∞ by "
                      "regression only.",
             "ph_mgo": "He et al. 2014 (TO 396 cm⁻¹); Sangster et al. 1970 (neutron LO 724.8 cm⁻¹ at (0.1, 0.1, 0.1) "
                       "2π/a, 554.0 at X; ε∞ 2.96); Z* 1.96 derived through the LO-TO relation, not measured.",
             "ph_fe": "Neutron scattering (Minkiewicz et al. 1967): H 8.55, P 6.35, N 4.5 / 6.4 / 9.2 THz; the soft "
                      "modes N TA₁ and P by regression only (semilocal DFT at N).",
             "fd_si": "dft-ph-si's DFPT run (within max(5 cm⁻¹, 2 %)); neutron scattering (Nilsson & Nelin 1972).",
             "fd_mgo": "dft-ph-mgo's DFPT run (within max(5 cm⁻¹, 2 %)); He et al. 2014 (TO 396 cm⁻¹); Sangster et "
                       "al. 1970 (neutron LO 724.8 cm⁻¹ at (0.1, 0.1, 0.1) 2π/a, 554.0 at X)."}


if __name__ == "__main__":
    sys.exit(main())
