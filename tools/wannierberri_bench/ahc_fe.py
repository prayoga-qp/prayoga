# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The anomalous Hall conductivity of bcc Fe (moment along z) from a Wannier run's postw90 files, against the
literature: σ_xy at E_F on a mesh with WannierBerri (w90 route, adaptive refinement, symmetrised with the run's group
when --qe-recipe is given) and, with --postw90, by postw90.x on the same files.

    python tools/wannierberri_bench/ahc_fe.py RUN_DIR fe --efermi 18.0067 --mesh 60 --refine 2 \
        [--qe-recipe examples/wannier/wannier-iron-soc/dft/recipe.json] [--postw90 /opt/qe/bin/postw90.x]

Reference: Wang, Yates, Souza, Vanderbilt, PRB 74, 195118 (2006): σ_xy ≈ 750 S/cm (their Wannier interpolation on a
converged mesh with adaptive refinement; check the exact value before quoting). Use a converged Wannierisation (8^3 or
more): on a 4^3 one the AHC is far from it and symmetry-forbidden components are large (σ_yz ~ 1000 S/cm unsymmetrised
on Prayoga's 4^3 test run).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in ("tb", "properties", "skfitter", "wannier"):
    sys.path.insert(0, os.path.join(ROOT, p))

REFERENCE = 750.0                # S/cm, Wang et al. 2006 (approximate)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("run_dir")
    ap.add_argument("seed")
    ap.add_argument("--efermi", type=float, required=True, help="absolute E_F (eV)")
    ap.add_argument("--mesh", type=int, default=60)
    ap.add_argument("--refine", type=int, default=0, help="WannierBerri adaptive refinement iterations")
    ap.add_argument("--qe-recipe", help="the DFT run's QE recipe (JSON): symmetrise with its magnetic group")
    ap.add_argument("--projections", default="Fe:s;p;d")
    ap.add_argument("--postw90")
    a = ap.parse_args()
    from prayoga_properties.engines import wannierberri as wbe
    from prayoga_properties.engines import wbremote            # WannierBerri runs in prayoga-wb (the driver)
    w90 = {"dir": a.run_dir, "seed": a.seed, "efermi": 0.0}

    class K:
        D = None
    with wbremote.session(K, route="w90", w90=w90) as s:
        K.D = s.num_wann
        info = {"symmetrised": False, "note": "no --qe-recipe"}
        if a.qe_recipe:
            sym = wbe.symmetry_from_recipes({"projections": {"expert": a.projections.split(",")}},
                                            json.load(open(a.qe_recipe)))
            info = s.apply_symmetry(sym)
        sig, mesh, _ = s.ahc((a.mesh,) * 3, np.array([a.efermi]), refine=a.refine,
                             symmetrize=bool(info.get("symmetrised")))
    print(f"WannierBerri ({mesh[0]}^3, refinement {a.refine}, "
          f"{'symmetrised: ' + str(info.get('group')) if info.get('symmetrised') else 'not symmetrised: ' + str(info.get('note'))}): "
          f"σ_yz, σ_zx, σ_xy = {', '.join(f'{v:.1f}' for v in sig[0])} S/cm")
    print(f"σ_xy / reference ({REFERENCE:g} S/cm): {sig[0, 2] / REFERENCE:.3f}")
    if a.postw90:
        from prayoga_properties.engines import postw90 as P9
        P9.PROGRAM = a.postw90
        with P9.Postw90Session(w90) as p:
            v = p.ahc((a.mesh,) * 3, np.array([a.efermi]))
        print(f"postw90.x ({a.mesh}^3, no refinement, not symmetrised): σ_yz, σ_zx, σ_xy = "
              f"{', '.join(f'{x:.1f}' for x in v[0])} S/cm")


if __name__ == "__main__":
    main()
