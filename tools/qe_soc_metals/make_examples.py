# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Make the QE spin-orbit illustrative projects of bcc Fe and fcc Pt (the chain DFT -> Tight Binding -> Properties
inside PRAYOGA, for the SKFitter method paper):

    examples/dft/dft-fe-soc, dft-pt-soc            the finished QE runs (DFT module)
    examples/skfitter/iron-soc-qe, platinum-soc-qe  per-shell Slater-Koster fits to those runs (Tight Binding)

    python3 tools/qe_soc_metals/make_examples.py <project zip> [--out examples]

<project zip> = "Download as zip" of the DFT project that ran the two recipes (results/<seed>_qe_*); runs.json holds
each run's recipe and summary (the job's params.recipe and result), fits.json the fit set-ups (per-shell hoppings,
starting values from a decay-law fit, see README.md). The Properties projects are made afterwards with
tools/properties_examples/make_models.py iron-soc-qe platinum-soc-qe.
"""
import argparse, gzip, json, os, shutil, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
GZIP = ("qe_bands.xml", "qe_projwfc_up")
FILES = ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "provenance.json", "qe_run.zip")


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if isinstance(data, (dict, list)):
        data = json.dumps(data, indent=1, ensure_ascii=False) + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(data)


def copy_run(z, seed, out_dir, gz=GZIP, names=FILES):
    out = []
    for name in names:
        raw = z.read(f"results/{seed}_{name}")
        if name in gz:
            with gzip.GzipFile(os.path.join(out_dir, name + ".gz"), "wb", mtime=0) as fh:
                fh.write(raw)
            out.append(name + ".gz")
        else:
            with open(os.path.join(out_dir, name), "wb") as fh:
                fh.write(raw)
            out.append(name)
    return out


def run_table(recipe, qe):
    sp = recipe["species"]
    st = qe["steps"]
    return "\n".join([
        "| | |", "| --- | --- |",
        "| Pseudopotentials | " + ", ".join(f"{e}: {s['pseudo']}" for e, s in sp.items()) + " |",
        f"| Cutoffs | {recipe['cutoffs']['ecutwfc']} / {recipe['cutoffs']['ecutrho']} Ry |",
        f"| SCF k-mesh | {' × '.join(str(x) for x in recipe['scf']['kmesh'])} |",
        f"| Spin | {recipe['spin']} (non-collinear, spin-orbit coupling) |",
        f"| Bands (path) | {qe['bands']} on {qe['kpoints_path']} k-points |",
        f"| Quantum ESPRESSO | {qe['qe_version']} on {qe['nprocs']} processes |",
        f"| Time | {qe['seconds']} s (scf {st['scf']['seconds']} s, bands {st['bands']['seconds']} s, projwfc "
        f"{st['projwfc']['seconds']} s) |"])


DFT = {
    "fe_soc": dict(
        id="dft-fe-soc", order=11, name="Fe - a ferromagnet with spin-orbit coupling",
        material="Iron, bcc (1 atom), ferromagnetic, moment along z",
        speciality=["Ferromagnet", "Spin-orbit coupling", "Non-collinear", "For the anomalous Hall effect"],
        summary="Fully relativistic bcc iron with its moment along z: the spinor bands a Slater-Koster model of the "
                "anomalous Hall conductivity is fitted to.",
        reference="PBE about 2.2-2.3 μB per atom (experiment 2.22 μB); the bands agree with the VASP data of the "
                  "Iron-Magnetic project to 0.11 eV RMS after a 0.13 eV shift of E_F.",
        check="OK: 2.26 μB against 2.2 ± 0.15",
        what="""**What it shows.** With spin-orbit coupling and the moment along z the up and down bands are no longer
separate: pw.x gives one list of spinor bands. Spin-orbit coupling lifts some degeneracies by 50-70 meV, e.g. the
d levels at Γ. These splittings are what fixes the spin-orbit constant λ(Fe, d) of the tight-binding model
(Tight Binding: *Iron-SOC-QE*).

**Choices.** Fully relativistic PseudoDojo file (Fe.dojo04-pbe-fr.upf, 3s 3p semicore, 16 electrons), 100 / 400 Ry, the
lattice constant of the VASP data of *Iron-Magnetic* (a = 2.840 Å), so the two can be compared; a starting moment of
0.5 along z (Magnetism tab: angles 0, 0). The k-path is the one of the VASP data, 20 points per line.

**Against VASP.** The bands follow the VASP (PAW, collinear) bands of *Iron-Magnetic* to 0.17 eV RMS, 0.11 eV after a
0.13 eV shift of the Fermi level; the minority d bands near E_F lie 0.1-0.3 eV higher. A collinear run with the
PAW file of the *Fe - a ferromagnet* project at the same lattice constant differs from VASP by as much, so the
difference comes from the codes and their files, not from spin-orbit coupling.""",
        tries=[{"id": "in-plane", "title": "Moment in the plane (along x)",
                "about": "The magnetisation along x (angle1 = 90°): the bands change slightly - the magnetic anisotropy.",
                "change": {"set": {"species.Fe.angle1": 90}}},
               {"id": "collinear", "title": "Collinear, no spin-orbit coupling",
                "about": "Up and down bands separately (lsda): compare with the spinor bands and the time.",
                "change": {"spin": "collinear", "unset": ["species.Fe.angle1", "species.Fe.angle2"]}}]),
    "pt_soc": dict(
        id="dft-pt-soc", order=12, name="Pt - strong spin-orbit coupling in a metal",
        material="Platinum, fcc (1 atom)",
        speciality=["Spin-orbit coupling", "Heavy metal", "For the spin Hall effect"],
        summary="Fully relativistic platinum: spin-orbit splittings of several tenths of an eV at E_F, the source of its "
                "large spin Hall conductivity.",
        reference="Agrees with the VASP data of the Platinum-SOC project to 0.09 eV RMS, 0.02 eV after a 0.09 eV shift "
                  "of E_F.",
        check="OK: a metal; the bands match VASP to 16 meV after the E_F shift",
        what="""**What it shows.** The 5d bands of platinum are split by spin-orbit coupling by up to about 1 eV; several
of these split bands cross E_F, which gives platinum its large intrinsic spin Hall conductivity (Tight Binding:
*Platinum-SOC-QE*, then Properties).

**Choices.** Fully relativistic PseudoDojo file (Pt.dojo04-pbe-fr.upf, 5s 5p semicore, 18 electrons), 90 / 360 Ry,
the lattice constant of the VASP data of *Platinum-SOC* (a = 3.943 Å) and its k-path W-L-Γ-X-W-Γ (40 points per line).

**Against VASP.** The bands lie on the VASP (PAW) bands of *Platinum-SOC*: 0.09 eV RMS, 0.016 eV after a rigid shift of
-0.09 eV (the Fermi levels of the two codes differ slightly).""",
        tries=[{"id": "no-soc", "title": "Without spin-orbit coupling",
                "about": "Scalar-relativistic: the d bands at Γ and X stay degenerate - compare the bands near E_F.",
                "change": {"spin": "none"}}]),
}


def make_dft(z, runs, seed, root):
    d = DFT[seed]
    out_dir = os.path.join(root, "dft", d["id"])
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir)
    files = copy_run(z, seed, out_dir)
    r = runs[seed]
    write(os.path.join(out_dir, "recipe.json"), r["recipe"])
    write(os.path.join(out_dir, "summary.json"), r["summary"])
    ex = {"id": d["id"], "order": d["order"], "name": d["name"], "material": d["material"],
          "speciality": d["speciality"], "summary": d["summary"], "seed": seed, "recipe": "recipe.json",
          "run": "summary.json", "files": files, "reference": d["reference"], "check": d["check"], "tries": d["tries"]}
    write(os.path.join(out_dir, "example.json"), ex)
    guide = (f"# {d['name']}\n\n{d['summary']}\n\n**Result:** {d['check']}. **Reference:** {d['reference']}\n\n"
             f"{d['what']}\n\n## The run\n\n{run_table(r['recipe'], r['summary']['qe'])}\n\n"
             "The run's inputs and outputs are in *Download the run*; *Provenance* lists the files (with md5) and what "
             "to cite. *Use in SKFitter* continues with a fit of these bands.\n")
    write(os.path.join(out_dir, "GUIDE.md"), guide)
    return out_dir


MAT = {
    "fe_soc": dict(
        id="iron-soc-qe", order=6.5, name="Iron-SOC-QE", material="Iron (Fe) - BCC, ferromagnetic",
        speciality=["Quantum ESPRESSO files (spin-orbit)", "Non-collinear magnet", "Hoppings per neighbour shell",
                    "λ from spin-orbit splittings", "AHC"],
        summary="QE → Slater-Koster → AHC: a per-shell fit of fully relativistic iron, with λ(Fe, d) from the spin-orbit "
                "splittings of the DFT bands.",
        seed="fe_qe", props="bands with spin weights and the anomalous Hall conductivity",
        calcs=[{"calculator": "electronic.bands", "inputs": {"weights": "spin"}},
               {"calculator": "geometric.ahc", "inputs": {"mesh": [40, 40, 40], "energies": {"min": -2, "max": 2, "n": 201}}}],
        steps={"dft": "The Quantum ESPRESSO files of the DFT project Fe - a ferromagnet with spin-orbit coupling are chosen: press Read the DFT data.",
               "setup": "Fe s, p, d; exchange on s and d; spin-orbit coupling with λ(Fe, d) = 57 meV; 4 shells, hoppings per shell; bands near E_F weighted (30, 1 eV): press Run fit.",
               "result": "About 200 meV overall and 24 meV within 0.5 eV of E_F. Next: properties.",
               "properties": "Continue in Properties: bands with spin weights and the anomalous Hall conductivity (about 630 S/cm at E_F)."}),
    "pt_soc": dict(
        id="platinum-soc-qe", order=5.5, name="Platinum-SOC-QE", material="Platinum (Pt) - FCC",
        speciality=["Quantum ESPRESSO files (spin-orbit)", "Hoppings per neighbour shell", "λ fitted",
                    "SHC within 6% of first principles"],
        summary="QE → Slater-Koster → SHC: a per-shell fit of fully relativistic platinum (28 meV) and a spin Hall "
                "conductivity of about 2100 (ħ/e) S/cm.",
        seed="pt_qe", props="bands with s / p / d weights, the spin Berry curvature and the spin Hall conductivity",
        calcs=[{"calculator": "electronic.bands", "inputs": {"weights": "l"}},
               {"calculator": "geometric.spin_berry", "inputs": {"dk": 0.01}},
               {"calculator": "geometric.shc", "inputs": {"mesh": [40, 40, 40], "energies": {"min": -8, "max": 5, "n": 261}}}],
        steps={"dft": "The Quantum ESPRESSO files of the DFT project Pt - strong spin-orbit coupling in a metal are chosen: press Read the DFT data.",
               "setup": "Pt s, p, d with spin-orbit coupling (λ fitted), the 10 valence spinor bands, 4 shells, hoppings per shell; bands near E_F weighted (10, 1 eV): press Run fit.",
               "result": "About 28 meV overall, 16 meV within 0.5 eV of E_F; λ(Pt, d) near 0.57 eV. Next: properties.",
               "properties": "Continue in Properties: bands, spin Berry curvature and the spin Hall conductivity (about 2100 (ħ/e) S/cm at E_F)."}),
}


def make_materials(z, fits, seed, root):
    d = MAT[seed]
    f = fits["fe" if seed == "fe_soc" else "pt"]
    out_dir = os.path.join(root, "skfitter", d["id"])
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir)
    names = copy_run(z, seed, out_dir, names=("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up"))
    ex = {"id": d["id"], "order": d["order"], "name": d["name"], "material": d["material"],
          "speciality": d["speciality"], "summary": d["summary"], "code": "espresso",
          "files": dict(zip(("qe_xml", "qe_bands_in", "qe_scf", "qe_projwfc"), names)),
          "seed": d["seed"], "cfg": f["cfg"], "opts": f["opts"], "start_set": "harrison", "overrides": f["overrides"],
          "properties_continue": {"what": d["props"], "calculations": d["calcs"]}, "steps": d["steps"]}
    write(os.path.join(out_dir, "example.json"), ex)
    with open(os.path.join(HERE, f"GUIDE_{d['id']}.md"), encoding="utf-8") as fh:
        write(os.path.join(out_dir, "GUIDE.md"), fh.read())
    return out_dir


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("zip")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.dirname(HERE)), "examples"))
    a = ap.parse_args(argv)
    runs = json.load(open(os.path.join(HERE, "runs.json"), encoding="utf-8"))
    fits = json.load(open(os.path.join(HERE, "fits.json"), encoding="utf-8"))
    with zipfile.ZipFile(a.zip) as z:
        for seed in ("fe_soc", "pt_soc"):
            print(make_dft(z, runs, seed, a.out))
            print(make_materials(z, fits, seed, a.out))


if __name__ == "__main__":
    main()
