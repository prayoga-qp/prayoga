# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Make the "DFT - Illustrative Projects" (examples/dft/dft-<id>/) from the G-6 pilot runs exported with
export_examples.py: per material the run's files (large ones gzipped), its recipe and summary, example.json (what the
list shows, the reference, "try this") and GUIDE.md (the choices and the lessons of the pilot, written here, with a
table of the run made from its data).

    python3 tools/dft_pilot/make_examples.py build/dft-examples.zip [--out examples/dft]
"""
import argparse
import gzip
import json
import os
import sys
import zipfile

GZIP = ("qe_bands.xml", "qe_projwfc_up", "qe_projwfc_down", "qe_dos.json")
KEEP = ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_projwfc_down", "qe_dos.json", "provenance.json",
        "qe_run.zip")

# per material: name, material, speciality, summary, reference, check (filled from the result), the guide's text and
# "try this" (change: protocol, library, spin, set {path: value}, unset [paths], scale, dos)
M = {
    "si": dict(
        order=1, name="Si - an indirect gap", material="Silicon, diamond structure (2 atoms)",
        speciality=["Semiconductor", "Indirect gap", "Density of states"],
        summary="The textbook semiconductor: an indirect gap from Γ to near X, which PBE makes about half as large as "
                "measured.",
        reference="PBE about 0.6 eV, indirect (Γ → near X); Materials Project mp-149. Experiment 1.17 eV.",
        ref=(0.61, 0.15), direct=False,
        guide="""
**What it shows.** The valence band top is at Γ, the conduction band bottom about 85 % of the way to X, so the gap is
*indirect*. The density of states (DOS tab) shows the gap and the s-like bottom and p-like top of the valence band.

**Choices.** The *balanced* protocol: SSSP efficiency files, their tested cutoffs and a k-mesh with 0.2 Å⁻¹ between
points. Smearing (Marzari-Vanderbilt) works for an insulator too and lets the same recipe run metals; the gap is read
from the band path, not from the smearing.

**Lessons from the pilot.**
- PBE gives 0.58 eV against 1.17 eV measured: the "band-gap problem" of semi-local functionals, not an error of the run.
  Hybrid functionals or GW are needed for a quantitative gap.
- The checks once warned that 30 Ry was "below the 43.7 Ry suggested" by the file's header. SSSP tests its files and
  recommends 30 Ry: the library's tested value now counts, the header's only when no library lists the file.
- The run took longer than estimated (38 s against 23 s): for very short runs the start-up of each program dominates.
""",
        tries=[dict(id="precise", title="Precise protocol", about="SSSP precision files, higher cutoffs, a denser k-mesh "
                    "(0.15 Å⁻¹): the gap should move by only a few meV - the balanced settings were enough.",
                    change={"protocol": "precise"}),
               dict(id="fixed", title="Fixed occupations", about="No smearing, as for a true insulator: the same gap; "
                    "pw.x then needs the exact number of occupied bands.",
                    change={"set": {"occupations": {"kind": "fixed"}}}),
               dict(id="coarse", title="A coarse 2 × 2 × 2 k-mesh", about="Watch the checks warn about the coarse mesh; "
                    "the SCF density and so the gap shift.", change={"set": {"scf.kmesh": [2, 2, 2]}})]),
    "c": dict(
        order=2, name="Diamond - a wide gap", material="Carbon, diamond structure (2 atoms)",
        speciality=["Insulator", "Indirect gap", "Fast"],
        summary="A wide indirect gap, the quickest run of the set: a good first calculation.",
        reference="PBE about 4.1-4.2 eV, indirect; Materials Project mp-66. Experiment 5.48 eV.",
        ref=(4.15, 0.2), direct=False,
        guide="""
**What it shows.** Same structure as silicon, much stronger bonds: a gap of about 4.1 eV in PBE (5.5 eV measured),
indirect like Si's.

**Choices.** Balanced protocol; two atoms and a light element make it a run of seconds.

**Lessons from the pilot.** The estimate was right (12 s against 11 s). Compare it with Si (*Compare* in a project with
both runs): the same band shape, a different scale.
""",
        tries=[dict(id="fast", title="Fast protocol", about="Low cutoffs and a coarse k-mesh: how much does the gap change "
                    "for a run that is twice as fast?", change={"protocol": "fast"}),
               dict(id="precise", title="Precise protocol", about="The converged value, for comparison.",
                    change={"protocol": "precise"})]),
    "gaas": dict(
        order=3, name="GaAs - semicore d and a failing diagonalisation", material="Gallium arsenide, zinc blende (2 atoms)",
        speciality=["Direct gap", "Semicore 3d", "Robust diagonalisation"],
        summary="A direct-gap semiconductor whose bands run needed the slower, robust diagonalisation.",
        reference="PBE (no spin-orbit) 0.4-0.6 eV at the experimental lattice, direct at Γ. Experiment 1.52 eV.",
        ref=(0.5, 0.3), direct=True,
        guide="""
**What it shows.** A direct gap at Γ. The Ga 3d states (about 15 eV below the valence top) are in the valence of the Ga
file; they hybridise with As p and are part of why PBE puts the conduction band too low.

**Choices.** Balanced protocol, no spin-orbit coupling (see *Try this*).

**Lessons from the pilot.**
- The bands run stopped at k-point 23 with pw.x's error *"too many bands are not converged"*: the default Davidson
  diagonalisation did not converge for the empty bands. The runner now runs such a step again with
  `diagonalization = 'cg'` (slower, more robust) and says so in the run's warnings - this run did, which is why it
  took 202 s instead of about 60.
- Before that fix the job stayed "running" for hours: pw.x's output held NUL characters, which the database refused, so
  the failure could not be saved. Program output is now cleaned before it is stored.
""",
        tries=[dict(id="soc", title="With spin-orbit coupling", about="Fully relativistic files: the top of the valence band "
                    "splits (about 0.34 eV measured) and the gap shrinks by about a third of that.",
                    change={"spin": "soc"}),
               dict(id="cg", title="cg from the start", about="diagonalization = 'cg' in the recipe: no failed first try - "
                    "compare the time.", change={"set": {"extra.electrons.diagonalization": "cg"}}),
               dict(id="precise", title="Precise protocol", about="Higher cutoffs and a denser mesh.",
                    change={"protocol": "precise"})]),
    "mgo": dict(
        order=4, name="MgO - the lattice matters", material="Magnesium oxide, rock salt (2 atoms)",
        speciality=["Ionic oxide", "Direct gap", "Lattice constant"],
        summary="An ionic insulator whose gap depends visibly on the lattice constant.",
        reference="PBE about 4.5-4.8 eV at the experimental lattice (4.45 eV at the larger PBE lattice, mp-1265). "
                  "Experiment 7.8 eV.",
        ref=(4.6, 0.35), direct=True,
        guide="""
**What it shows.** A direct gap at Γ between O 2p and Mg 3s states.

**Choices.** The experimental lattice (a = 4.212 Å), not relaxed.

**Lessons from the pilot.**
- Our 4.72 eV first looked too high against the Materials Project's 4.45 eV - but that value is for the PBE lattice
  (4.25 Å, 1 % larger). A smaller lattice gives a larger gap: always compare at the same structure.
- The run was first reported as *indirect*: the band path passes Γ twice, and the check compared positions along the
  path instead of k-points. It now compares the valence top at the conduction minimum's k-point.
""",
        tries=[dict(id="pbe-lattice", title="The PBE lattice (a = 4.25 Å)", about="1 % larger: the gap should drop to "
                    "about the Materials Project's 4.45 eV.", change={"scale": 1.00902}),
               dict(id="precise", title="Precise protocol", about="Converged settings at the experimental lattice.",
                    change={"protocol": "precise"})]),
    "zno": dict(
        order=5, name="ZnO - the d-band problem", material="Zinc oxide, wurtzite (4 atoms)",
        speciality=["Hexagonal", "Direct gap", "Zn 3d"],
        summary="A wide-gap oxide where PBE places the Zn 3d band too high and the gap far too low.",
        reference="PBE about 0.7-0.8 eV, direct at Γ; Materials Project mp-2133. Experiment 3.4 eV.",
        ref=(0.75, 0.3), direct=True,
        guide="""
**What it shows.** A direct gap at Γ in a hexagonal cell (the path Γ-M-K-Γ-A-L-H-A).

**Choices.** Balanced protocol, the experimental lattice and internal parameter u = 0.382.

**Lessons from the pilot.** PBE gives 0.8 eV against 3.4 eV measured, the largest relative error of the set: the Zn 3d
states come out too high, push up the O 2p valence band and close the gap. DFT+U on Zn 3d (or a hybrid functional) is
the usual remedy - see *Try this*.
""",
        tries=[dict(id="u-zn", title="DFT+U on Zn 3d (U = 6 eV)", about="The d band moves down and the gap opens - by how "
                    "much? (No U value is 'right' for Zn; this is an illustration.)",
                    change={"set": {"hubbard": {"projector": "ortho-atomic", "u": {"Zn-3d": 6.0}}}}),
               dict(id="dos", title="With the density of states", about="See where the Zn 3d band sits.",
                    change={"dos": True})]),
    "cu": dict(
        order=6, name="Cu - a metal", material="Copper, fcc (1 atom)",
        speciality=["Metal", "Smearing", "Density of states"],
        summary="A simple metal: bands crossing the Fermi level and a full d band below it.",
        reference="A non-magnetic metal; the d band lies about 2-5 eV below E_F.",
        ref=None, metal=True,
        guide="""
**What it shows.** Bands crossing E_F (no gap), and in the DOS tab the narrow, full 3d band a few eV below E_F with the
broad s band through it.

**Choices.** Smearing is essential for a metal (Marzari-Vanderbilt, 0.01 Ry); the density of states is computed on a
denser k-mesh (0.1 Å⁻¹) in an extra non-self-consistent run.

**Lessons from the pilot.** The DOS runs (pw.x nscf plus projwfc.x) cost about as much as the SCF here; the run-time
estimate includes them.
""",
        tries=[dict(id="dos-fine", title="A finer DOS mesh", about="0.05 Å⁻¹ between k-points: a smoother DOS, a longer run.",
                    change={"dos": {"kspacing": 0.05}}),
               dict(id="fast", title="Fast protocol", about="A coarse mesh and low cutoffs: what changes in the bands and the "
                    "DOS of a metal?", change={"protocol": "fast"})]),
    "fe": dict(
        order=7, name="Fe - a ferromagnet", material="Iron, bcc (1 atom), ferromagnetic",
        speciality=["Ferromagnet", "Collinear spin", "Density of states"],
        summary="Spin-polarised bands and DOS, and a magnetic moment close to experiment.",
        reference="PBE 2.2-2.3 μB per atom (experiment 2.22 μB).",
        ref=None, metal=True, moment=(2.2, 0.15),
        guide="""
**What it shows.** Spin-up and spin-down bands split by about 2 eV; the DOS tab shows the exchange-split d band, and
the run summary the moment (total, absolute and on the atom).

**Choices.** Collinear spin with a starting magnetisation of 0.5 on Fe (Magnetism tab). Without a starting moment pw.x
would stay non-magnetic.

**Lessons from the pilot.** 2.30 μB against 2.22 μB measured - the usual PBE result for iron. The magnetisation is now
read from pw.x's output and shown with each run.
""",
        tries=[dict(id="non-magnetic", title="Non-magnetic", about="No spin polarisation: compare the bands and the DOS at "
                    "E_F (a large DOS at E_F is what makes iron magnetic - the Stoner criterion).",
                    change={"spin": "none"}),
               dict(id="smearing", title="More smearing (0.03 Ry)", about="A broader smearing: faster convergence, does the "
                    "moment change?", change={"set": {"occupations.degauss": 0.03}})]),
    "nio": dict(
        order=8, name="NiO - antiferromagnet with DFT+U", material="Nickel oxide, AFM-II order (4 atoms)",
        speciality=["Antiferromagnet", "DFT+U", "Magnetic cell"],
        summary="A Mott-type insulator that PBE gets nearly metallic: the AFM order and U open the gap.",
        reference="PBE+U (U about 6 eV on Ni 3d): gap about 2.5-3.5 eV, about 1.7 μB per Ni, net zero. "
                  "Experiment 4.3 eV, 1.9 μB.",
        ref=(3.0, 0.8), moment=(1.7, 0.25),
        guide="""
**What it shows.** Antiferromagnetic order of the second kind (AFM-II): ferromagnetic (111) planes of Ni, alternating
in sign. The cell is doubled along [111] (4 atoms), Ni splits into two species Ni1 (+) and Ni2 (−), and the run summary
shows ±1.68 μB on them and zero in total.

**Choices.** DFT+U with U = 6.2 eV on Ni 3d (the Materials Project's value for oxides, ortho-atomic projectors; DFT+U
tab). The pilot gave the 4-atom magnetic cell directly as a structure file ("as given"); in your own runs the
Magnetism tab makes such cells (a supercell, then the antiferromagnetic orders it allows).

**Lessons from the pilot.** A different U projector than the Materials Project's (VASP) gives a somewhat different gap
for the same U - hence the wide tolerance. The estimate (407 s) was close to the real time (472 s) even for this
magnetic DFT+U run.
""",
        tries=[dict(id="no-u", title="Without U", about="Plain PBE: the gap nearly closes and the moments shrink.",
                    change={"unset": ["hubbard"]}),
               dict(id="ferro", title="Ferromagnetic order", about="Both Ni up: a different gap and 2 × 1.7 μB per cell "
                    "- and a higher energy than the antiferromagnet.",
                    change={"set": {"species.Ni1.starting_magnetization": 0.5,
                                    "species.Ni2.starting_magnetization": 0.5}})]),
    "mos2": dict(
        order=9, name="MoS2 - a 2D layer", material="Molybdenum disulfide, monolayer (3 atoms)",
        speciality=["2D", "Vacuum", "Direct gap at K"],
        summary="A monolayer with vacuum: the gap becomes direct at K.",
        reference="PBE (no spin-orbit) about 1.65-1.75 eV, direct at K. Experiment (optical) about 1.9 eV.",
        ref=(1.67, 0.15), direct=True,
        guide="""
**What it shows.** In the monolayer the gap is direct at K (in the bulk it is indirect). One k-point along the vacuum,
the path Γ-M-K-Γ in the plane.

**Choices.** 20 Å between layers (vacuum about 17 Å), the bulk's in-plane lattice (3.16 Å).

**Lessons from the pilot.** 1.79 eV is a little above the usual 1.67-1.75 eV: the gap depends on the lattice constant
and the pseudopotentials (relaxed PBE lattices are slightly larger). With spin-orbit coupling the valence band at K
splits by about 0.15 eV - the "valley" physics of TMDCs (see *Try this*).
""",
        tries=[dict(id="soc", title="With spin-orbit coupling", about="The valence band at K splits by about 0.15 eV.",
                    change={"spin": "soc"}),
               dict(id="dos", title="With the density of states", about="A 2D DOS with steps at the band edges.",
                    change={"dos": True})]),
    "bi2se3": dict(
        order=10, name="Bi2Se3 - spin-orbit and a topological insulator", material="Bismuth selenide (5 atoms)",
        speciality=["Spin-orbit coupling", "Topological insulator", "Large run"],
        summary="Spin-orbit coupling inverts the bands at Γ; a large, slow calculation and what it taught.",
        reference="PBE + spin-orbit about 0.3 eV at the experimental structure (experiment about 0.3 eV).",
        ref=(0.3, 0.15),
        guide="""
**What it shows.** With spin-orbit coupling the Bi p and Se p bands at Γ swap order (band inversion) - Bi2Se3 is a
topological insulator. The gap is small (0.3 eV) and lies at Γ.

**Choices.** Spin-orbit coupling needs fully relativistic files (PseudoDojo FR). To keep the run near 2 hours on 2-4
processes: the *fast* protocol and a short path Z-Γ-L through the gap instead of the full path.

**Lessons from the pilot.**
- The first estimate was 12.7 h and the run ran out of memory. Two causes: fully relativistic files list each orbital
  twice (j = l ± 1/2), which doubled the number of bands (174 instead of 94); and pw.x kept the wavefunctions of all
  k-points in memory. Both are fixed, and the checks now warn when a run looks too long or too large.
- The long, thin rhombohedral cell needs a large FFT grid (120³ at these cutoffs): cost is not only about the number of
  atoms.
""",
        tries=[dict(id="no-soc", title="Without spin-orbit coupling", about="Scalar-relativistic: no band inversion - "
                    "compare the bands at Γ (and the time).", change={"spin": "none"}),
               dict(id="balanced", title="Balanced protocol", about="Converged settings - the checks will warn that it "
                    "takes several hours.", change={"protocol": "balanced"})]),
}


def run_table(recipe: dict, qe: dict) -> str:
    prot = recipe.get("protocol") or {}
    cut = recipe.get("cutoffs") or {}
    km = (recipe.get("scf") or {}).get("kmesh")
    spec = recipe.get("species") or {}
    files = ", ".join(f"{k}: {v.get('pseudo')}" for k, v in spec.items()) if isinstance(spec, dict) else ""
    steps = qe.get("steps") or {}
    rows = [("Protocol", f"{prot.get('name') or '-'} ({prot.get('library') or '-'})"),
            ("Pseudopotentials", files),
            ("Cutoffs", f"{cut.get('ecutwfc')} / {cut.get('ecutrho') or 4 * (cut.get('ecutwfc') or 0)} Ry"),
            ("SCF k-mesh", " × ".join(str(k) for k in km) if km else "from the spacing"),
            ("Spin", recipe.get("spin", "none")),
            ("Bands (path)", str(qe.get("bands"))),
            ("Quantum ESPRESSO", f"{qe.get('qe_version')} on {qe.get('nprocs')} processes"),
            ("Time", f"{qe.get('seconds')} s (" + ", ".join(f"{k} {v.get('seconds')} s" for k, v in steps.items()) + ")")]
    return "| | |\n| --- | --- |\n" + "\n".join(f"| {a} | {b} |" for a, b in rows) + "\n"


def check_line(m: dict, qe: dict) -> str:
    gap = qe.get("gap_eV")
    out = []
    ok = True
    if m.get("ref"):
        ref, tol = m["ref"]
        ok &= gap is not None and abs(gap - ref) <= tol
        out.append(f"{gap:.3f} eV against {ref} ± {tol}" if gap is not None else "no gap")
    if m.get("metal"):
        metal = not gap or bool(qe.get("band_overlap"))
        ok &= metal
        out.append("a metal" if metal else "not a metal")
    if m.get("moment"):
        ref, tol = m["moment"]
        sites = [abs(x) for x in (qe.get("site_moments") or []) if abs(x) > 0.3]
        val = sum(sites) / len(sites) if sites else abs(qe.get("total_magnetization") or 0)
        ok &= abs(val - ref) <= tol
        out.append(f"{val:.2f} μB against {ref} ± {tol}")
    return ("OK: " if ok else "Check: ") + "; ".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("zip")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "..", "examples", "dft"))
    args = ap.parse_args(argv)
    z = zipfile.ZipFile(args.zip)
    names = z.namelist()
    for mid, m in M.items():
        if f"{mid}/summary.json" not in names:
            print(f"{mid}: not in the export, skipped", file=sys.stderr)
            continue
        d = os.path.join(args.out, f"dft-{mid}")
        os.makedirs(d, exist_ok=True)
        recipe = json.loads(z.read(f"{mid}/recipe.json"))
        summary = json.loads(z.read(f"{mid}/summary.json"))
        qe = summary.get("qe") or {}
        files = []
        for name in KEEP:
            if f"{mid}/{name}" not in names:
                continue
            data = z.read(f"{mid}/{name}")
            if name in GZIP:
                with gzip.GzipFile(os.path.join(d, name + ".gz"), "wb", mtime=0) as fh:
                    fh.write(data)
                files.append(name + ".gz")
            else:
                with open(os.path.join(d, name), "wb") as fh:
                    fh.write(data)
                files.append(name)
        with open(os.path.join(d, "recipe.json"), "w", encoding="utf-8") as fh:
            json.dump(recipe, fh, indent=1)
        with open(os.path.join(d, "summary.json"), "w", encoding="utf-8") as fh:
            json.dump({"qe": qe, "meta": summary.get("meta"), "warnings": summary.get("warnings")}, fh, indent=1)
        check = check_line(m, qe)
        ex = {"id": f"dft-{mid}", "order": m["order"], "name": m["name"], "material": m["material"],
              "speciality": m["speciality"], "summary": m["summary"], "seed": summary.get("seed") or f"g6_{mid}",
              "recipe": "recipe.json", "run": "summary.json", "files": files, "reference": m["reference"],
              "check": check, "tries": m["tries"]}
        with open(os.path.join(d, "example.json"), "w", encoding="utf-8") as fh:
            json.dump(ex, fh, indent=1, ensure_ascii=False)
        warn = [w for w in (qe.get("warnings") or [])]
        guide = (f"# {m['name']}\n\n{m['summary']}\n\n**Result:** {check}. **Reference:** {m['reference']}\n"
                 + m["guide"] + "\n## The run\n\n" + run_table(recipe, qe)
                 + ("\nWarnings of the run: " + "; ".join(warn) + "\n" if warn else "")
                 + "\nThe run's inputs and outputs are in *Download the run*; *Provenance* lists the files (with md5) and "
                   "what to cite.\n")
        with open(os.path.join(d, "GUIDE.md"), "w", encoding="utf-8") as fh:
            fh.write(guide)
        size = sum(os.path.getsize(os.path.join(d, f)) for f in os.listdir(d))
        print(f"dft-{mid}: {check} ({size / 1e6:.1f} MB)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
