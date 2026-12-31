# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The uniform electric field of the Wannier model (prayoga_tb modifier ``efield``, phase W4d) against Quantum
ESPRESSO in a field (``tefield``, a sawtooth potential across the vacuum): AB-stacked bilayer graphene, whose gap at K
is opened by a perpendicular field.

    python tools/wannier_efield/compare_bilayer.py --out runs/blg --library <pseudo dir> --np 2
    python tools/wannier_efield/compare_bilayer.py --out runs/blg --reuse      # the comparison again (no QE runs)

1. Route A (prayoga_wannier.run): SCF of the bilayer at zero field, then the four p_z Wannier functions with their
   position matrices r(R) (the _tb.dat).
2. DFT in a field, two ways, along M-K-Γ:
   * bare: a band run (pw.x 'bands') with tefield on the zero-field charge density - the Kohn-Sham Hamiltonian plus
     the sawtooth, no response of the electrons: the same thing the model's efield is;
   * screened: an SCF with tefield, then the band run - the electrons screen the field.
3. The model at the same fields: full position matrices, and the orbital centres only.

Written: ``comparison.json`` (per field: the gaps at K and the smallest along the path, the largest band
difference of the model against the bare DFT after aligning the mid-gap at K, and the largest difference of the
field-induced shifts of the states - the zero-field interpolation error taken out) and ``comparison.png`` if matplotlib
is there. Fields in V/Å; QE's eamp is in Hartree atomic units (51.422 V/Å).
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import subprocess
import sys

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for p in ("wannier", "tb", "skfitter", "negf"):
    sys.path.insert(0, os.path.join(ROOT, p))

AU_V_PER_A = 51.42206747                  # 1 Hartree / (e bohr) in V/Å
A_LAT, C_LAT, D_LAYER = 2.46, 20.0, 3.35  # Å
FIELDS = [0.0, 0.05, 0.1, 0.2, 0.3]       # V/Å
INSULATOR_MESH = 36                       # the screened SCF: k-mesh with a narrow smearing

QE = {"format": "prayoga-qe-recipe", "version": 1, "name": "AB bilayer graphene",
      "structure": {"lattice": {"ibrav": 4, "a": A_LAT, "c": C_LAT}, "positions": "crystal",
                    "atoms": [["C", 1 / 3, 2 / 3, 0.5 - D_LAYER / 2 / C_LAT],      # bottom layer
                              ["C", 2 / 3, 1 / 3, 0.5 - D_LAYER / 2 / C_LAT],
                              ["C", 2 / 3, 1 / 3, 0.5 + D_LAYER / 2 / C_LAT],      # top: one atom above the other
                              ["C", 0.0, 0.0, 0.5 + D_LAYER / 2 / C_LAT]]},        # layer's B, one above a hexagon
      "species": {"C": {"mass": 12.011, "pseudo": "C.pbe-n-kjpaw_psl.1.0.0.UPF"}}, "spin": "none",
      "cutoffs": {"ecutwfc": 45, "ecutrho": 360},
      "occupations": {"kind": "smearing", "smearing": "mv", "degauss": 0.01},
      "electrons": {"conv_thr": 1e-9, "mixing_beta": 0.3}, "scf": {"kmesh": [12, 12, 1], "nbnd": 24},
      "bands": {"nbnd": 24, "path": {"units": "crystal_b", "points": [[0, 0, 0, 20, "G"], [0.5, 0, 0, 12, "M"],
                                                                     [1 / 3, 1 / 3, 0, 24, "K"], [0, 0, 0, 1, "G"]]}},
      "projwfc": {"deltae": 0.05, "lsym": False}}
RECIPE = {"format": "prayoga-wannier-recipe", "version": 1, "seed": "blg", "mesh": [18, 18, 1],
          "projections": {"C": ["pz"]}, "num_bands": 24, "windows": {"outer": [-25.0, 15.0], "frozen": [-2.5, 2.5]},
          "iterations": {"disentangle": 4000, "localise": 1000}}


def path_points(n_side=30, frac=0.25):
    """M-K-Γ, dense near K: the last `frac` of M-K and the first of K-Γ."""
    M, K, G = np.array([0.5, 0, 0]), np.array([1 / 3, 1 / 3, 0]), np.zeros(3)
    t = np.linspace(0, 1, n_side + 1)
    a = [K + (M - K) * frac * (1 - s) for s in t]               # M' -> K
    b = [K + (G - K) * frac * s for s in t[1:]]                 # K -> Γ'
    return np.array(a + b)


def edit_namelist(text, name, values):
    m = re.search(rf"(&{name}\b)(.*?)(\n\s*/\s*\n)", text, re.I | re.S)
    body = m.group(2)
    for k, v in values.items():
        body, n = re.subn(rf"(?im)^\s*{k}\s*=.*$", f"  {k} = {v}", body)
        if not n:
            body += f"\n  {k} = {v}"
    return text[:m.start()] + m.group(1) + body + m.group(3) + text[m.end():]


def field_input(scf_in, calc, E, kpts=None, outdir=None, insulator=False):
    """scf.in turned into calc ('scf' / 'bands') with a sawtooth field E (V/Å) along z, dropping in the vacuum
    (0.95 to 1.0 of the cell); bands: on the k-points given (crystal). insulator: a 7 meV Gaussian smearing on a
    36x36 mesh (the gapped bilayer; a smearing wider than the gap would screen it like a metal)."""
    t = re.sub(r"(calculation\s*=\s*)['\"]\w+['\"]", rf"\1'{calc}'", scf_in, flags=re.I)
    ctl = {"tefield": ".true.", "verbosity": "'high'"}
    if outdir:
        ctl["outdir"] = f"'{outdir}'"
    t = edit_namelist(t, "CONTROL", ctl)
    t = edit_namelist(t, "SYSTEM", {"edir": 3, "emaxpos": 0.95, "eopreg": 0.05,
                                    "eamp": f"{E / AU_V_PER_A:.10f}", "nbnd": 24})
    if calc == "bands":
        t = edit_namelist(t, "ELECTRONS", {"diago_full_acc": ".true."})
    if insulator:                                         # fixed occupations do not converge (states cross E_F
        t = edit_namelist(t, "SYSTEM", {"smearing": "'gaussian'", "degauss": 0.0005})   # near K): 7 meV of smearing
        if kpts is None:
            from prayoga_wannier.qe import _replace_kpoints
            t = _replace_kpoints(t, f"K_POINTS automatic\n  {INSULATOR_MESH} {INSULATOR_MESH} 1 0 0 0\n")
    if kpts is not None:
        from prayoga_wannier.qe import _replace_kpoints
        card = "K_POINTS crystal\n" + f"{len(kpts)}\n" + "".join(f"  {k[0]:.10f} {k[1]:.10f} {k[2]:.10f} 1\n"
                                                                for k in kpts)
        t = _replace_kpoints(t, card)
    return t


def read_xml_bands(path):
    """(nk, nbnd) eV and E_F (eV) from a pw.x data-file-schema.xml."""
    import xml.etree.ElementTree as ET
    r = ET.parse(path).getroot()
    HA = 27.211386245988
    E = [np.array(ks.find("eigenvalues").text.split(), float) * HA for ks in r.iter("ks_energies")]
    ef = r.find(".//band_structure/fermi_energy")
    if ef is None:                                          # fixed occupations: the highest occupied level
        ef = r.find(".//band_structure/highestOccupiedLevel")
    return np.array(E), (float(ef.text) * HA if ef is not None else None)


def run_pw(dft_dir, name, text, np_, pw):
    with open(os.path.join(dft_dir, name + ".in"), "w") as fh:
        fh.write(text)
    cmd = (["mpirun", "-np", str(np_)] if np_ > 1 else []) + [pw, "-in", name + ".in"]
    with open(os.path.join(dft_dir, name + ".out"), "w") as out:
        subprocess.run(cmd, cwd=dft_dir, stdout=out, stderr=subprocess.STDOUT, check=True)


def pz_bands(E, ef, n=4):
    """The n bands closest to E_F at every k (the p_z bands of the bilayer near K), relative to ef."""
    rel = np.asarray(E) - ef
    out = []
    for e in rel:
        idx = np.argsort(np.abs(e))[:n]
        out.append(np.sort(e[idx]))
    return np.array(out)


def gaps(B, iK):
    """Gap at K (between bands 2 and 3 of 4) and the smallest along the path."""
    g = B[:, 2] - B[:, 1]
    return float(g[iK]), float(g.min())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="runs/blg")
    ap.add_argument("--library", default=os.environ.get("PRAYOGA_WANNIER_PSEUDO"))
    ap.add_argument("--np", type=int, default=2)
    ap.add_argument("--bin", default="", help="folder of pw.x, pw2wannier90.x, wannier90.x (default: PATH)")
    ap.add_argument("--reuse", action="store_true", help="only redo the comparison from the runs in --out")
    ap.add_argument("--screened-only", action="store_true", help="redo only the self-consistent runs in the field")
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    exe = lambda p: os.path.join(a.bin, p) if a.bin else p  # noqa: E731
    wdir = os.path.join(out, "wannier")
    dft_dir = os.path.join(wdir, "dft")
    kpts = path_points()
    iK = len(kpts) // 2
    scf_in = open(os.path.join(dft_dir, "scf.in")).read() if os.path.exists(os.path.join(dft_dir, "scf.in")) else ""
    if a.screened_only:
        screened(dft_dir, out, scf_in, kpts, a.np, exe("pw.x"))
    elif not a.reuse:
        import prayoga_wannier as W
        from prayoga_dft.qe_library import PseudoLibrary
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(out)
        rec = {**copy.deepcopy(RECIPE), "source": {"qe_recipe": QE}}
        progs = {p: [exe(p)] for p in ("pw.x", "projwfc.x", "pw2wannier90.x", "wannier90.x")}
        r = W.run(rec, wdir, library=PseudoLibrary([a.library]), nprocs=a.np, programs=progs, keep_scratch=True,
                  progress=lambda f, m: print(f"  {f:4.2f} {m}", flush=True) if int(f * 100) % 10 == 0 else None)
        print("Wannier: Ω", r.summary["quality"]["blg"]["spreads"]["Total"], "Å²", flush=True)
        scf_in = open(os.path.join(dft_dir, "scf.in")).read()
        prefix = re.search(r"prefix\s*=\s*'([^']+)'", scf_in).group(1)
        outdir = re.search(r"outdir\s*=\s*'([^']+)'", scf_in).group(1)
        for E in FIELDS:                                   # bare: the zero-field density, the field added
            run_pw(dft_dir, f"bare_{E:g}", field_input(scf_in, "bands", E, kpts), a.np, exe("pw.x"))
            shutil.copyfile(os.path.join(dft_dir, outdir, prefix + ".save", "data-file-schema.xml"),
                            os.path.join(out, f"bare_{E:g}.xml"))
        screened(dft_dir, out, scf_in, kpts, a.np, exe("pw.x"))
    compare(out, wdir, kpts, iK)


def screened(dft_dir, out, scf_in, kpts, np_, pw):
    """SCF in the field (its own scratch, narrow smearing), then the band run: the screened field."""
    prefix = re.search(r"prefix\s*=\s*'([^']+)'", scf_in).group(1)
    outdir = re.search(r"outdir\s*=\s*'([^']+)'", scf_in).group(1)
    for E in FIELDS[1:]:
        sd = f"./scr_{E:g}"
        shutil.copytree(os.path.join(dft_dir, outdir), os.path.join(dft_dir, sd[2:]), dirs_exist_ok=True)
        run_pw(dft_dir, f"scf_{E:g}", field_input(scf_in, "scf", E, outdir=sd, insulator=True), np_, pw)
        run_pw(dft_dir, f"scr_{E:g}", field_input(scf_in, "bands", E, kpts, outdir=sd, insulator=True), np_, pw)
        shutil.copyfile(os.path.join(dft_dir, sd[2:], prefix + ".save", "data-file-schema.xml"),
                        os.path.join(out, f"screened_{E:g}.xml"))
        shutil.rmtree(os.path.join(dft_dir, sd[2:]), ignore_errors=True)


def compare(out, wdir, kpts, iK):
    from prayoga_tb import TBModel, apply
    from prayoga_wannier.quality import model_bands
    s = json.load(open(os.path.join(wdir, "wannier_summary.json")))
    ef0 = s["efermi_eV"]
    m = TBModel.load(os.path.join(wdir, "blg_model.json"))
    bare_m = TBModel.from_dict({**m.to_dict(), "matrices": {}})
    rows, zero = [], {}
    for E in FIELDS:
        Eb, _ = read_xml_bands(os.path.join(out, f"bare_{E:g}.xml"))
        dft = pz_bands(Eb, ef0)
        mid = 0.5 * (dft[iK, 1] + dft[iK, 2])
        row = {"E_V_per_A": E, "bare": dict(zip(("gap_K", "gap_min"), gaps(dft, iK)))}
        for name, mod in (("model", m), ("centres_only", bare_m)):
            mm = apply(mod, [{"kind": "efield", "E": [0, 0, E]}]) if E else mod
            B = np.sort(model_bands(mm, kpts), axis=1)
            B = B[:, :4] if B.shape[1] == 4 else B
            row[name] = dict(zip(("gap_K", "gap_min"), gaps(B, iK)))
            Bm = B - 0.5 * (B[iK, 1] + B[iK, 2]) + mid       # the sawtooth's constant offset removed
            row[name]["max_band_diff_vs_bare"] = float(np.abs(Bm - dft).max())
            if E == 0:
                zero[name], zero["dft"] = Bm, dft
            # the field's effect alone (the zero-field interpolation error taken out): the shift of every state
            row[name]["max_shift_diff_vs_bare"] = float(np.abs((Bm - zero[name]) - (dft - zero["dft"])).max())
        f = os.path.join(out, f"screened_{E:g}.xml")
        if os.path.exists(f):
            Es, efs = read_xml_bands(f)
            sc = pz_bands(Es, efs if efs is not None else ef0)
            row["screened"] = dict(zip(("gap_K", "gap_min"), gaps(sc, iK)))
        rows.append(row)
        print(json.dumps(row), flush=True)
    res = {"system": "AB bilayer graphene, d = 3.35 Å, p_z Wannier functions (18x18x1)", "fields": rows,
           "efermi_eV": ef0, "path": "M' - K - Γ' (a quarter of each side)", "iK": iK}
    with open(os.path.join(out, "comparison.json"), "w") as fh:
        json.dump(res, fh, indent=1)
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(5.5, 4))
        x = [r["E_V_per_A"] for r in rows]
        for key, lab, st in (("bare", "DFT, bare field (tefield on the zero-field density)", "ko-"),
                             ("screened", "DFT, self-consistent (screened)", "ks--"),
                             ("model", "Wannier model, full r(R)", "C1^-"),
                             ("centres_only", "Wannier model, centres only", "C0v:")):
            y = [r[key]["gap_min"] * 1000 if key in r else (0.0 if r["E_V_per_A"] == 0 else np.nan) for r in rows]
            ax.plot(x, y, st, label=lab)
        ax.set_xlabel("E (V/Å)")
        ax.set_ylabel("smallest gap near K (meV)")
        ax.legend(fontsize=7)
        fig.tight_layout()
        fig.savefig(os.path.join(out, "comparison.png"), dpi=130)
    except Exception as exc:  # noqa: BLE001
        print("no plot:", exc)


if __name__ == "__main__":
    main()
