# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Check the variable-cell relaxation (recipe field relax.cell, pw.x vc-relax) with the real pw.x: bulk Si (PBE, the
server's default library and cutoffs x 1.4 against the Pulay stress) starts 3 % squeezed (a = 5.30 Angstrom) and must
relax to PBE's lattice constant, 5.469 Angstrom (SSSP verification; experiment 5.431), within 0.5 %. Through the
runner, as a user's run: vc-relax, then the SCF and a short band path on the relaxed cell; the relaxed recipe must hold
the final cell (ibrav 0 vectors) and the inputs of the SCF / bands must use it.

Runs inside the small QE worker (4 processes, a few minutes; it does not touch a long run on the main worker):

    docker compose -f deploy/docker-compose.local.yml --profile qe cp tools/qe_checks/vc_relax_si.py worker-qe-small:/tmp/vc_relax_si.py
    docker compose -f deploy/docker-compose.local.yml --profile qe exec -T worker-qe-small python -u /tmp/vc_relax_si.py
"""
import os
import shutil
import sys

import numpy as np

import prayoga_dft.qe as Q
import prayoga_dft.qe_library as L
import prayoga_dft.qe_run as R

WORK = "/tmp/vc_relax_si"
A_PBE, A_EXP, TOL = 5.469, 5.431, 0.005
NPROCS = int(os.environ.get("QE_NPROCS") or os.environ.get("PRAYOGA_QE_NPROCS") or 4)


def main():
    folders = [p for p in os.environ.get("PRAYOGA_QE_PSEUDO_DIRS", '["/srv/pseudo"]').strip("[]").replace('"', "").split(",")
               if p.strip()]
    lib = L.PseudoLibrary([f.strip() for f in folders])
    recipe = {"format": Q.FORMAT, "version": Q.VERSION, "name": "Si, vc-relax check (starts at a = 5.30 Angstrom)",
              "structure": {"lattice": {"ibrav": 2, "celldm": {1: round(5.30 / Q.BOHR_ANGSTROM, 6)}}, "positions": "crystal",
                            "atoms": [["Si", 0.0, 0.0, 0.0], ["Si", 0.25, 0.25, 0.25]]},
              "species": {"Si": {}}, "spin": "none", "occupations": {"kind": "fixed"},
              "scf": {"kmesh": [8, 8, 8]}, "electrons": {"conv_thr": 1e-11},
              "bands": {"nbnd": 8, "path": {"units": "crystal_b", "points": [[0, 0, 0, 10, "G"], [0.5, 0, 0.5, 1, "X"]]}},
              "relax": {"cell": {"cell_dofree": "ibrav", "press_conv_thr": 0.2}, "forc_conv_thr": 1e-4}}
    recipe, notes = L.apply_protocol(recipe, lib, "balanced")
    recipe["electrons"] = dict(recipe.get("electrons") or {}, conv_thr=1e-11)     # tight: stresses
    recipe["scf"] = {k: v for k, v in dict(recipe.get("scf") or {}, kmesh=[8, 8, 8]).items() if k != "conv_thr"}
    wc = float(recipe["cutoffs"]["ecutwfc"])
    recipe["cutoffs"] = {"ecutwfc": round(1.4 * wc), "ecutrho": round(1.4 * float(recipe["cutoffs"].get("ecutrho") or 4 * wc))}
    issues = Q.check_recipe(recipe, lib)
    for i in issues:
        if i.level != "note":
            print(f"  {i.level}: {i.where}: {i.message}")
    if Q.errors(issues):
        sys.exit("the recipe has errors")
    print(f"Si {recipe['species']['Si']['pseudo']}, cutoffs {recipe['cutoffs']}, {NPROCS} MPI processes", flush=True)
    shutil.rmtree(WORK, ignore_errors=True)
    res = R.run_recipe(recipe, WORK, lib, nprocs=NPROCS, log=lambda m: print(m, flush=True), prefix="si")
    cell = res.summary["relax"]["cell"]
    v = np.array(cell["lattice_A"])
    a = float(np.sqrt(2) * np.linalg.norm(v[0]))                     # fcc: each primitive vector is a / sqrt 2
    relaxed = Q.load_recipe(open(res.files[R.RELAXED_FILE]).read())
    lat = relaxed["structure"]["lattice"]
    with open(os.path.join(WORK, "scf.in")) as fh:
        scf_in = fh.read()
    print(f"\nrelaxation: {res.summary['relax']['bfgs_steps']} BFGS steps, volume {cell['volume_change_pct']:+.2f} %, "
          f"final pressure {cell['pressure_kbar']} kbar")
    print(f"a = {a:.4f} Angstrom (start 5.30; PBE {A_PBE}, experiment {A_EXP}); the primitive vectors "
          f"{np.round(v, 5).tolist()}")
    ok = abs(a / A_PBE - 1) <= TOL and lat.get("ibrav") == 0 and "CELL_PARAMETERS" in scf_in \
        and f"{v[0][2]:.6f}"[:6] in scf_in
    print(f"the relaxed recipe: ibrav {lat.get('ibrav')}; the SCF input has the relaxed cell: "
          f"{'CELL_PARAMETERS' in scf_in}; gap along G-X {res.summary.get('gap_eV')}")
    print(("OK" if ok else "CHECK") + f": a within {100 * TOL:.1f} % of PBE's {A_PBE} Angstrom: "
          f"{100 * (a / A_PBE - 1):+.2f} %")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
