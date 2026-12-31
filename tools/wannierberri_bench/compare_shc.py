# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""WannierBerri (Qiao, Ryoo) against postw90.x on the same Wannier90 files: the spin Hall conductivity at E_F on a
mesh, and the k-resolved Fermi-sea spin Berry curvature along a path (where a difference in the method shows k by k,
free of the mesh noise of a Fermi-sea sum).

    python tools/wannierberri_bench/compare_shc.py RUN_DIR SEED --efermi 23.7898 --mesh 25 [--path W,L,G,X,W,G]
        [--nodes "W=0.75,0.5,0.25;L=0.5,0,0;G=0,0,0;X=0.5,0.5,0"] [--ryoo] [--postw90 /opt/qe/bin/postw90.x]

RUN_DIR holds SEED.chk (unformatted, from the same Wannier90 build as the postw90.x), .eig, .mmn, .spn, .win (+ .sHu,
.sIu for --ryoo; written by pw2wannier90.x only with norm-conserving pseudopotentials). Nodes are in reduced
coordinates of the reciprocal lattice (Wannier90's kpoint_path convention).

What it showed (Nov 2026): on Wannier90's own 4^3 Pt test data the two Qiao implementations differ by 1-3% along the
path; on tutorial 29 converged on its 10^3 mesh they agree to 0.2% (σ^z_xy(E_F) on 25^3: postw90 2257, WannierBerri
2250; Ryoo 2292 (ħ/e) S/cm). Compare on converged Wannierisations.

Literature for the converged numbers (check the exact value and its mesh in the paper before quoting):
Pt σ^z_xy at E_F ~2000-2200 (ħ/e) S/cm (Guo et al., PRL 100, 096401 (2008); Qiao et al., PRB 98, 214402 (2018); Ryoo
et al., PRB 99, 235113 (2019)); bcc Fe σ_xy ~750 S/cm (Wang et al., PRB 74, 195118 (2006)) - see ahc_fe.py.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in ("tb", "properties", "skfitter", "wannier"):
    sys.path.insert(0, os.path.join(ROOT, p))


def path_points(win_text: str, nodes: dict, names: list, n_first: int):
    """Wannier90's kpath points (kpath_num_points on the first segment, the others in proportion) and their
    distances, from the cell in the .win (unit_cell_cart, bohr or ang)."""
    lines = [ln.strip() for ln in win_text.splitlines()]
    i = next(k for k, ln in enumerate(lines) if ln.lower().replace(" ", "") == "beginunit_cell_cart")
    unit = 1.0
    rows = []
    for ln in lines[i + 1:]:
        if ln.lower().startswith("end"):
            break
        if ln.lower() in ("bohr", "ang"):
            unit = 0.529177210903 if ln.lower() == "bohr" else 1.0
            continue
        rows.append([float(x) for x in ln.split()])
    A = np.array(rows) * unit
    B = 2 * np.pi * np.linalg.inv(A).T
    segs = list(zip(names[:-1], names[1:]))
    lens = [np.linalg.norm((np.array(nodes[b]) - np.array(nodes[a])) @ B) for a, b in segs]
    k, x, x0 = [], [], 0.0
    for (a, b), L in zip(segs, lens):
        n = max(1, int(round(n_first * L / lens[0])))
        for j in range(n):
            t = j / n
            k.append(np.array(nodes[a]) + t * (np.array(nodes[b]) - np.array(nodes[a])))
            x.append(x0 + t * L)
        x0 += L
    k.append(np.array(nodes[names[-1]], float))
    x.append(x0)
    return np.array(k), np.array(x)


def run_postw90(prog, src, seed, extra):
    d = tempfile.mkdtemp(prefix="p90bench-")
    for ext in ("chk", "eig", "mmn", "spn", "nnkp"):
        f = os.path.join(src, f"{seed}.{ext}")
        if os.path.exists(f):
            os.symlink(os.path.abspath(f), os.path.join(d, f"{seed}.{ext}"))
    from prayoga_properties.engines.postw90 import edit_win
    win = open(os.path.join(src, f"{seed}.win")).read()
    open(os.path.join(d, f"{seed}.win"), "w").write(edit_win(win, extra))
    subprocess.run([prog, seed], cwd=d, check=True, capture_output=True)
    return d


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("run_dir")
    ap.add_argument("seed")
    ap.add_argument("--efermi", type=float, required=True, help="absolute E_F (eV)")
    ap.add_argument("--mesh", type=int, default=25)
    ap.add_argument("--path", default="W,L,G,X,W,G")
    ap.add_argument("--nodes", default="W=0.75,0.5,0.25;L=0.5,0,0;G=0,0,0;X=0.5,0.5,0")
    ap.add_argument("--points", type=int, default=100, help="points on the first path segment")
    ap.add_argument("--ryoo", action="store_true")
    ap.add_argument("--postw90", default=shutil.which("postw90.x") or "postw90.x")
    ap.add_argument("--no-mesh", action="store_true", help="the path only (postw90 on a mesh is slow)")
    a = ap.parse_args()
    from prayoga_properties.engines import postw90 as P9
    from prayoga_properties.engines import wbremote            # WannierBerri runs in prayoga-wb (the driver)
    nodes = {kv.split("=")[0]: [float(x) for x in kv.split("=")[1].split(",")] for kv in a.nodes.split(";")}
    names = a.path.split(",")
    win = open(os.path.join(a.run_dir, f"{a.seed}.win")).read()
    kf, x = path_points(win, nodes, names, a.points)
    # postw90 along the path: kpath_task = shc for xy and yx (spin z), fixed tiny Kubo smearing
    kp = ["kpath = true", "kpath_task = shc", f"kpath_num_points = {a.points}", f"fermi_energy = {a.efermi}",
          "kubo_adpt_smr = false", f"kubo_smr_fixed_en_width = {P9.ETA:g}", "shc_freq_scan = false", "shc_gamma = 3",
          "begin kpoint_path"] + [f"{p} {' '.join(map(str, nodes[p]))}  {q} {' '.join(map(str, nodes[q]))}"
                                  for p, q in zip(names[:-1], names[1:])] + ["end kpoint_path"]
    p90 = {}
    for ab, (al, be) in (("xy", (1, 2)), ("yx", (2, 1))):
        d = run_postw90(a.postw90, a.run_dir, a.seed, kp + [f"shc_alpha = {al}", f"shc_beta = {be}"])
        p90[ab] = np.loadtxt(os.path.join(d, f"{a.seed}-shc.dat"))[:, 1]
        shutil.rmtree(d, ignore_errors=True)
    n = min(len(x), len(p90["xy"]))
    kf, x = kf[:n], x[:n]
    w90 = {"dir": a.run_dir, "seed": a.seed, "efermi": 0.0, "spin": True, "ryoo": a.ryoo}

    class K:
        D = None
    out = {}
    with wbremote.session(K, route="w90", w90=w90, spin=True) as s:
        K.D = s.num_wann
        E = s.tabulate(kf, "Energy", ())
        f = (E <= a.efermi).astype(float)
        for sc in ("qiao",) + (("ryoo",) if a.ryoo else ()):
            om = s.spin_berry(kf, sc)
            out[sc] = {"xy": (f * om[:, :, 0, 1, 2]).sum(1), "yx": (f * om[:, :, 1, 0, 2]).sum(1)}
            if not a.no_mesh:
                t, _, _ = s.shc((a.mesh,) * 3, np.array([a.efermi]), spin_current=sc)
                print(f"WannierBerri-{sc}: σ^z_xy(E_F) = {t[0, 0, 1, 2]:.1f}, σ^z_yx = {t[0, 1, 0, 2]:.1f} (ħ/e) S/cm "
                      f"on {a.mesh}^3, T = 0")

    def cmp(u, v, what):
        m = (abs(u) > 1) | (abs(v) > 1)
        rel = abs(u - v)[m] / np.maximum(abs(u), abs(v))[m]
        print(f"{what}: median rel. difference {np.median(rel):.4f}, 90th percentile {np.percentile(rel, 90):.4f}, "
              f"correlation {np.corrcoef(u, v)[0, 1]:.6f} ({m.sum()} points above 1 Å²)")
    for ab in ("xy", "yx"):
        cmp(p90[ab][:n], out["qiao"][ab], f"path Ω^z_{ab}: postw90 vs WannierBerri-Qiao")
        if a.ryoo:
            cmp(out["ryoo"][ab], out["qiao"][ab], f"path Ω^z_{ab}: WannierBerri-Ryoo vs Qiao")
    if not a.no_mesh:
        for ab, (al, be) in (("xy", (1, 2)), ("yx", (2, 1))):
            d = run_postw90(a.postw90, a.run_dir, a.seed,
                            P9.task_lines("eval_shc", (a.mesh,) * 3, [a.efermi, a.efermi + 0.01],
                                          shc=(al - 1, be - 1, 2)))
            v = np.loadtxt(os.path.join(d, f"{a.seed}-shc-fermiscan.dat"))[0, 2]
            shutil.rmtree(d, ignore_errors=True)
            print(f"postw90 (Qiao, η = {P9.ETA:g} eV): σ^z_{ab}(E_F) = {v:.1f} (ħ/e) S/cm on {a.mesh}^3")
    np.savez("compare_shc.npz", x=x, **{f"p90_{k}": v[:n] for k, v in p90.items()},
             **{f"{sc}_{k}": v for sc, d in out.items() for k, v in d.items()})


if __name__ == "__main__":
    main()
