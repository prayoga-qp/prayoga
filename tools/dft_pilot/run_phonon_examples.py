# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Phonons by DFPT (plan P3, part 5): the three illustrative recipes - Si, MgO and bcc Fe - run through the server the
way a user's runs go, into the user's DFT project "Phonon examples" (made if missing), and checked against
experiment. A run that already succeeded there is not run again (--rerun [seeds]); a run in parts is followed to its
last part.

- ph_si:  Si (diamond), dft-si's cell, files and cutoffs (SSSP efficiency, 30 / 240 Ry) and path, with **fixed
          occupations** (an insulator: fewer bands, and epsilon_inf with Born charges ~ 0), SCF k-mesh 8 x 8 x 8,
          conv_thr 1e-12, q-mesh 4 x 4 x 4 (2 x 2 x 2 interpolates badly between L, U, W and K).
- ph_mgo: MgO (rock salt), dft-mgo's cell, files (SSSP efficiency PAW), cutoffs (50 / 400 Ry) and path, fixed
          occupations, SCF k-mesh 8 x 8 x 8, conv_thr 1e-12, tr2_ph 1e-16 (polar), q-mesh 4 x 4 x 4: epsilon_inf, the
          Born charges and the LO-TO splitting at Gamma (q2r.x / matdyn.x's non-analytic term).
- ph_fe:  bcc Fe, ferromagnetic, dft-fe's cell, file (pslibrary PAW) and cutoffs (90 / 1080 Ry) and path; a magnetic
          metal: smearing (Marzari-Vanderbilt 0.02 Ry), SCF k-mesh 16 x 16 x 16, conv_thr 1e-12, q-mesh 4 x 4 x 4, no
          epsilon_inf (dielectric auto: off with smearing).

The structures are the experimental lattices of dft-si / dft-mgo / dft-fe, not relaxed with PBE (the recipes'
phonon note says so): PBE's own lattice constants differ by about 1 %, which moves the frequencies by a few per cent.

For each run (its last part): the frequencies at the labelled points of the path (Gamma after the acoustic sum rule;
for MgO also the LO mode next to Gamma), epsilon_inf and the Born charges, imaginary modes, and ph.x's time against
the Check's estimate (prayoga_dft.qe_phonons.q_work: k-points per q x modes). Validation against experiment (neutron
scattering; MgO's epsilon_inf and Z* from optics) within the tolerances below; regression against the stack's runs once
they exist (REGRESSION, filled from the first runs).

Runs inside the API container:

    docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/run_phonon_examples.py api:/tmp/run_phonon_examples.py
    docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/run_uv_examples.py api:/tmp/run_uv_examples.py   # fd_nio_uv only
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/run_phonon_examples.py --user you@example.org --dry-run

A calibration run, not an example (only with --only ph_ni): ph_ni - fcc Ni, ferromagnetic, SSSP efficiency's GBRV
ultrasoft file (dft-nio-uv's, 50 / 400 Ry), smearing (MV 0.02 Ry), SCF k-mesh 16 x 16 x 16, q-mesh 2 x 2 x 2 (Gamma,
X and L computed): a second magnet for ph.x's time (prayoga_dft.qe_phonons.time_factor: 1 + 0.14 m^2). ph_co (--only
ph_co) - hcp Co (a 2.507, c 4.070 Angstrom), ferromagnetic (about 1.6 Bohr magnetons), SSSP efficiency's GBRV file at
50 / 400 Ry, MV 0.02 Ry, SCF 16 x 16 x 10, q-mesh 2 x 2 x 2 (Gamma, M, A, L): the middle of the fit; timing only.

A comparison run (only with --only fd_si; P4): fd_si - ph_si's recipe (cell, file, cutoffs, fixed occupations) by
finite displacements (phonopy: the default supercell, 2 x 2 x 2 of the cubic cell = 64 atoms, with X and L on its
q-grid - 3 x 3 x 3, 54 atoms, interpolated them: X TA 12 % low on the stack; nac auto: epsilon_inf and the Born charges
from ph.x at Gamma), checked against experiment and against the stack's DFPT run of ph_si (within max(5 cm-1, 2 %)).
Every run's report gives the lowest frequency near Gamma (noisy supercell forces show as small imaginary acoustic
modes there).

More comparison runs (P4's examples; --only): fd_mgo - ph_mgo's recipe on 2 x 2 x 2 of the cubic cell (64 atoms; PAW,
the LO-TO term from ph.x at Gamma) against ph_mgo's DFPT run; fd_nio_uv - NiO with U+V (ph.x cannot), 2 x 2 x 2 of the
cubic cell (64 atoms, 8.35 Angstrom, a magnet; the LO-TO term from published DFT+U+V values, NIO_NAC; not an example
of 1.0.0 - its first stack run, 22 Dec, took 5 x the Check's time and stopped in the force step; 1.0.x); fd_fe - bcc Fe on 3 x 3 x 3 of the cubic cell (54 atoms; expensive). Each finite-
displacement report gives the Check's memory estimate of a supercell's SCF beside pw.x's own.

Options: --only ph_si,ph_mgo,ph_fe,ph_ni,ph_co,fd_si,fd_mgo,fd_nio_uv,fd_fe, --dry-run (the Check only: queue, processes, ph.x's time, the parts),
--rerun [seeds], --project NAME, --poll. The report goes to standard output and is saved in the project as
phonon_report_<time>.md, the results as phonon_examples.json (export_phonon_examples.py picks them up).
"""
import argparse
import copy
import datetime
import json
import os
import sys
import time
from typing import Optional

for _d in (os.getcwd(), "/app"):
    if os.path.isdir(os.path.join(_d, "prayoga_server")) and _d not in sys.path:
        sys.path.insert(0, _d)

PROJECT = "Phonon examples"
THZ = 33.35641                                           # cm-1 per THz

FCC_PATH = [[0.0, 0.0, 0.0, 23, "G"], [0.5, 0.0, 0.5, 12, "X"], [0.5, 0.25, 0.75, 8, "W"], [0.375, 0.375, 0.75, 25, "K"],
            [0.0, 0.0, 0.0, 20, "G"], [0.5, 0.5, 0.5, 14, "L"], [0.625, 0.25, 0.625, 8, "U"], [0.5, 0.25, 0.75, 17, "W"],
            [0.5, 0.5, 0.5, 14, "L"], [0.375, 0.375, 0.75, 1, "K"], [0.625, 0.25, 0.625, 8, "U"], [0.5, 0.0, 0.5, 1, "X"]]
BCC_PATH = [[0.0, 0.0, 0.0, 32, "G"], [0.5, -0.5, 0.5, 23, "H"], [0.0, 0.0, 0.5, 23, "N"], [0.0, 0.0, 0.0, 28, "G"],
            [0.25, 0.25, 0.25, 28, "P"], [0.5, -0.5, 0.5, 1, "H"], [0.25, 0.25, 0.25, 16, "P"], [0.0, 0.0, 0.5, 1, "N"]]
HCP_PATH = [[0.0, 0.0, 0.0, 30, "G"], [0.5, 0.0, 0.0, 17, "M"], [1 / 3, 1 / 3, 0.0, 35, "K"], [0.0, 0.0, 0.0, 25, "G"],
            [0.0, 0.0, 0.5, 30, "A"], [0.5, 0.0, 0.5, 17, "L"], [1 / 3, 1 / 3, 0.5, 1, "H"]]

# Experiment (cm-1). Si: neutron scattering, Nilsson & Nelin, Phys. Rev. B 6, 3777 (1972), 296 K; Raman at Gamma.
# MgO (22 Dec 2026, Sundeep, from the papers): TO 396 at Gamma from He et al., Phys. Rev. B 89, 064305 (2014), Table
# VII (experiment, their ref. 35; LO 710 there). Sangster, Peckham & Saunderson, J. Phys. C 3, 1026 (1970), doi
# 10.1088/0022-3719/3/5/017: Table 1, neutron LO at room temperature, no point at Gamma - along (qqq) 2 pi / a, q =
# 0.05 22.12 +- 0.20 THz, 0.10 21.73 +- 0.25 (724.8 +- 8.3 cm-1: checked, a fifth of the way from Gamma to L), 0.20
# 20.72, 0.30 19.87, 0.40 18.40 +- 0.15; X (1, 0, 0) 16.61 +- 0.20 THz (554.0 +- 6.7 cm-1: checked); Table 4
# "Experiment" epsilon_inf 2.9565, epsilon_0 9.86. Sangster does not tabulate the TO mode (its infrared frequency is
# Peckham, Proc. Phys. Soc. 90, 654 (1967)), and its Z is a shell-model charge, not Z*. (Hofmeister, Keppel & Speck,
# MNRAS 345, 16 (2003): n = 1.736, n^2 = 3.01.) Z* is not measured: 1.96 is derived from 396 / 710 / 3.0 through the
# LO-TO relation (omega_LO^2 - omega_TO^2 = Z*^2 e^2 / (eps0 epsilon_inf mu V), a = 4.212 Angstrom); 1.95-1.99 over
# the measured values. (Before: TO 401 - not Sangster's - and LO 725 compared at the point next to Gamma.)
# Fe: neutron scattering, Minkiewicz, Shirane & Nathans, Phys. Rev. 162, 528 (1967), 296 K: H 8.55 THz, P 6.35 THz
# (each triply degenerate); N's three branches 4.5, 6.4 and 9.2 THz.
# Ni (calibration only): neutron scattering, Birgeneau, Cordes, Dolling & Woods, Phys. Rev. 136, A1359 (1964), Table I,
# 296 K, a = 3.5239 Angstrom, about 2 % precision (checked against the paper, 22 Dec 2026): X TA 6.27 +- 0.10, LA 8.55
# +- 0.13 THz; L TA 4.24 +- 0.06, LA 8.88 +- 0.17 THz. W (6.21, 7.49 THz) is not on the 2 x 2 x 2 q-mesh: not used.
# The paper finds Ni about 1.24 x Cu across the dispersion: NI_OVER_CU, against the stack's Cu run below.
EXPERIMENT = {
    "ph_si": {"G": [518.0], "X": [150.0, 411.0, 464.0], "L": [114.0, 379.0, 420.0, 490.0]},
    "ph_mgo": {"G_TO": 396.0, "LO_GL_0.2": 724.8, "X_LO": 554.0, "epsilon_inf": 2.96, "born_mg": 1.96},
    "ph_fe": {"H": [8.55 * THZ], "P": [6.35 * THZ], "N": [4.5 * THZ, 6.4 * THZ, 9.2 * THZ]},
    "ph_ni": {"X": [6.27 * THZ, 8.55 * THZ], "L": [4.24 * THZ, 8.88 * THZ]},
    "ph_co": {},                                         # timing only: no reference checked yet (frequencies reported)
}
EXPERIMENT["fd_si"] = EXPERIMENT["ph_si"]
EXPERIMENT["fd_mgo"] = EXPERIMENT["ph_mgo"]
EXPERIMENT["fd_fe"] = EXPERIMENT["ph_fe"]
EXPERIMENT["fd_nio_uv"] = {}                              # P4 only (U+V): no DFPT to compare; timing and memory
# Sangster et al. (1970) Table 1, the neutron LO along (qqq) 2 pi / a (THz; q -> fraction 2q of Gamma -> L): the points
# other than 0.10 (checked) as reference lines
SANGSTER_LO_111 = {0.05: 22.12, 0.10: 21.73, 0.20: 20.72, 0.30: 19.87, 0.40: 18.40}
NI_OVER_CU = 1.24
# the stack's Cu run (22 Dec 2026, dft-cu's recipe, q 2 x 2 x 2; cm-1): X TA / LA, L TA / LA
CU_STACK = {"X": [172.6, 246.0], "L": [117.0, 250.7]}
# Validation: within max(TOL_CM1, TOL_REL x the measured value) for frequencies (PBE at the experimental lattice:
# a few per cent), and these for epsilon_inf / Z* (PBE overestimates epsilon_inf by ~5-10 %).
TOL_CM1, TOL_REL = 15.0, 0.08
TOL = {"epsilon_inf": {"ph_mgo": 0.35, "fd_mgo": 0.35}, "born_mg": 0.15}
# What semilocal DFT is not expected to reproduce, kept as a reference line (not a check) and checked by regression on
# the stack's run: Si's epsilon_inf - PBE overestimates it through the gap error (the stack's 14.03 against 11.9
# measured). The earlier "13.6 +- 1.0 against LDA / GGA DFPT" had no source and is gone (22 Dec 2026).
NOT_CHECKED = {"ph_si": {"epsilon_inf": (11.9, "experiment 11.9; PBE overestimates it (the gap error): regression "
                                              "only")}}
NOT_CHECKED["fd_si"] = NOT_CHECKED["ph_si"]
DFT_REFERENCE = {}                                       # (none since 22 Dec 2026)
# Finite displacements against DFPT (plan P4: the same frequencies within about 2 % or 5 cm-1): the run -> the DFPT
# run whose regression points it is checked against.
CROSS = {"fd_si": "ph_si", "fd_mgo": "ph_mgo", "fd_fe": "ph_fe"}
CROSS_TOL_CM1, CROSS_TOL_REL = 5.0, 0.02
NEAR_GAMMA = 0.15                                        # "near Gamma": within this fraction of the next segment
# Fe's soft modes - N TA1 and P - which the stack's PBE run gives 16 % and 10 % above experiment (the N point is
# "particularly challenging for all functionals", arXiv 2107.11850; GGA DFPT agrees well overall, Dal Corso & de
# Gironcoli, Phys. Rev. B 62, 273 (2000) - a point-by-point comparison with it is still to be made): reported against
# experiment, checked only by regression. Indices into EXPERIMENT's list for the point.
SOFT = {"ph_fe": {"N": [0], "P": [0]}, "fd_fe": {"N": [0], "P": [0]}}
# Regression on the stack's runs of 21 Dec 2026 (QE 7.5, 4 processes, runner 88cf605): the frequencies at the labelled
# points (cm-1, after the sum rule), epsilon_inf, Z*(Mg) with charge neutrality.
REGRESSION_TOL = {"cm1": 3.0, "epsilon_inf": 0.05, "born_mg": 0.03}
REGRESSION = {
    "ph_si": {"points": {"G": [514.1], "X": [139.4, 409.5, 461.2], "L": [106.1, 373.4, 413.3, 489.8]}, "epsilon_inf": 14.027},
    "ph_mgo": {"points": {"G": [396.5, 701.1], "X": [286.7, 420.6, 449.8, 550.2]}, "epsilon_inf": 3.122, "born_mg": 1.955,
               "lo_gl_02": 696.0},
    "ph_fe": {"points": {"H": [286.9], "N": [174.6, 210.9, 295.4], "P": [233.3]}},
}
# ... and the finite-displacement runs of 22 Dec 2026 (runner 9961f08, 4 processes; 2 x 2 x 2 of the cubic cell)
REGRESSION["fd_si"] = {"points": {"G": [514.1], "X": [140.8, 409.9, 461.5], "L": [108.0, 373.3, 413.7, 490.0]},
                       "epsilon_inf": 14.027}
REGRESSION["fd_mgo"] = {"points": {"G": [396.7, 701.2], "X": [286.7, 420.6, 449.9, 550.1]}, "epsilon_inf": 3.122,
                        "born_mg": 1.955, "lo_gl_02": 695.7}


def recipes():
    """seed -> (title, recipe)."""
    a_si, a_mgo, a_fe = 2.7155, 2.106, 1.43325
    si = {"format": "prayoga-qe-recipe", "version": 1, "name": "Si (diamond) phonons, DFPT",
          "description": "Si at the experimental lattice (dft-si's cell), fixed occupations; phonons by DFPT on a 4 x 4 "
                         "x 4 q-mesh: dispersion, DOS, Gamma, epsilon_inf.",
          "structure": {"lattice": {"ibrav": 0, "vectors": [[0.0, a_si, a_si], [a_si, 0.0, a_si], [a_si, a_si, 0.0]]},
                        "positions": "crystal", "atoms": [["Si", 0.5, 0.5, 0.5], ["Si", 0.75, 0.75, 0.75]]},
          "species": {"Si": {"pseudo": "Si.pbe-n-rrkjus_psl.1.0.0.UPF"}}, "spin": "none",
          "cutoffs": {"ecutwfc": 30, "ecutrho": 240}, "occupations": {"kind": "fixed"},
          "scf": {"kmesh": [8, 8, 8]}, "electrons": {"conv_thr": 1e-12},
          "bands": {"nbnd": "auto", "path": {"units": "crystal_b", "points": copy.deepcopy(FCC_PATH)}},
          "protocol": {"name": "balanced", "library": "SSSP 1.3.0 PBE efficiency"},
          "phonons": {"qmesh": [4, 4, 4]}}
    mgo = {"format": "prayoga-qe-recipe", "version": 1, "name": "MgO (rock salt) phonons, DFPT",
           "description": "MgO at the experimental lattice (dft-mgo's cell), fixed occupations; phonons by DFPT on a 4 x "
                          "4 x 4 q-mesh with epsilon_inf, the Born charges and the LO-TO splitting.",
           "structure": {"lattice": {"ibrav": 0, "vectors": [[0.0, a_mgo, a_mgo], [a_mgo, 0.0, a_mgo], [a_mgo, a_mgo, 0.0]]},
                         "positions": "crystal", "atoms": [["Mg", 0.0, 0.0, 0.0], ["O", 0.5, 0.5, 0.5]]},
           "species": {"Mg": {"pseudo": "Mg.pbe-n-kjpaw_psl.0.3.0.UPF"}, "O": {"pseudo": "O.pbe-n-kjpaw_psl.0.1.UPF"}},
           "spin": "none", "cutoffs": {"ecutwfc": 50, "ecutrho": 400}, "occupations": {"kind": "fixed"},
           "scf": {"kmesh": [8, 8, 8]}, "electrons": {"conv_thr": 1e-12},
           "bands": {"nbnd": "auto", "path": {"units": "crystal_b", "points": copy.deepcopy(FCC_PATH)}},
           "protocol": {"name": "balanced", "library": "SSSP 1.3.0 PBE efficiency"},
           "phonons": {"qmesh": [4, 4, 4], "tr2_ph": 1e-16}}
    fe = {"format": "prayoga-qe-recipe", "version": 1, "name": "Fe (bcc, ferromagnetic) phonons, DFPT",
          "description": "bcc Fe at the experimental lattice (dft-fe's cell), collinear ferromagnet, smearing; phonons "
                         "of a magnetic metal by DFPT on a 4 x 4 x 4 q-mesh.",
          "structure": {"lattice": {"ibrav": 0, "vectors": [[-a_fe, a_fe, a_fe], [a_fe, -a_fe, a_fe], [a_fe, a_fe, -a_fe]]},
                        "positions": "crystal", "atoms": [["Fe", 0.0, 0.0, 0.0]]},
          "species": {"Fe": {"pseudo": "Fe.pbe-spn-kjpaw_psl.0.2.1.UPF", "starting_magnetization": 0.5}},
          "spin": "collinear", "cutoffs": {"ecutwfc": 90, "ecutrho": 1080},
          "occupations": {"kind": "smearing", "smearing": "mv", "degauss": 0.02},
          "scf": {"kmesh": [16, 16, 16]}, "electrons": {"conv_thr": 1e-12},
          "bands": {"nbnd": "auto", "path": {"units": "crystal_b", "points": copy.deepcopy(BCC_PATH)}},
          "protocol": {"name": "balanced", "library": "SSSP 1.3.0 PBE efficiency"},
          "phonons": {"qmesh": [4, 4, 4]}}
    return {"ph_si": ("Si: phonons of a covalent crystal", si), "ph_mgo": ("MgO: a polar crystal, LO-TO splitting", mgo),
            "ph_fe": ("bcc Fe: a magnetic metal", fe)}


def comparison_recipes():
    """seed -> (title, recipe) of the finite-displacement runs compared with DFPT (--only): not examples."""
    si = copy.deepcopy(recipes()["ph_si"][1])
    si["name"] = "Si (diamond) phonons, finite displacements"
    si["description"] = ("ph_si's recipe by finite displacements (phonopy; the default supercell; epsilon_inf and the "
                         "Born charges from ph.x at Gamma): against ph_si's DFPT run.")
    si["phonons"] = {"method": "finite_displacement", "nac": "auto"}
    out = {"fd_si": ("Si: finite displacements against DFPT", si)}
    conv = [[-2, 2, 2], [2, -2, 2], [2, 2, -2]]           # fcc: 2 x 2 x 2 of the cubic cell (64 atoms)
    mgo = copy.deepcopy(recipes()["ph_mgo"][1])
    mgo["name"] = "MgO (rock salt) phonons, finite displacements"
    mgo["description"] = ("ph_mgo's recipe by finite displacements: 2 x 2 x 2 of the cubic cell (64 atoms, 8.4 Angstrom; "
                          "G, X, W, L on its q-grid - the default 4 x 4 x 4, 128 atoms, would take about 6 x as "
                          "long), epsilon_inf and the Born charges from ph.x at Gamma: against ph_mgo's DFPT run; PAW.")
    mgo["phonons"] = {"method": "finite_displacement", "supercell": conv, "nac": "auto"}
    out["fd_mgo"] = ("MgO: finite displacements against DFPT (PAW, LO-TO)", mgo)
    try:                                                 # dft-nio-uv's recipe: run_uv_examples.py beside this one
        import run_uv_examples as RU
    except ImportError:
        RU = None
    if RU is None:
        out["fd_nio_uv"] = None                          # main() says what is missing when it is asked for
        return out | {"fd_fe": _fd_fe()}
    nio = copy.deepcopy(RU.recipes()["nio_uv"][1])
    nio.pop("relax", None)
    nio["name"] = "NiO (AFM-II), DFT+U+V phonons, finite displacements"
    nio["description"] = ("NiO with U+V (dft-nio-uv's recipe), which ph.x cannot do: finite displacements on 2 x 2 x 2 of "
                          "the cubic cell (64 atoms, 8.35 Angstrom to the nearest image, the AFM order kept; G, X, W, L "
                          "on its q-grid - 2 x 2 x 2 of the AFM cell reached only 5.9); ultrasoft Ni, a magnet. "
                          "conv_thr 1e-12 for the forces. The LO-TO term from published DFT+U+V values (NIO_NAC: "
                          "ph.x has no electric field with U+V).")
    nio["electrons"]["conv_thr"] = 1e-12
    nio["phonons"] = {"method": "finite_displacement", "supercell": NIO_CUBIC_222,
                      "nac": {"epsilon": [[NIO_NAC["epsilon"] if i == j else 0.0 for j in range(3)] for i in range(3)],
                              "born": [[[z if i == j else 0.0 for j in range(3)] for i in range(3)]
                                       for z in (NIO_NAC["z"], NIO_NAC["z"], -NIO_NAC["z"], -NIO_NAC["z"])]}}
    out["fd_nio_uv"] = ("NiO, U+V: finite displacements only (a magnet)", nio)
    out["fd_fe"] = _fd_fe()
    return out


# NiO's cubic cell in the AFM cell's vectors (rows; the cell [-A,A,0], [0,-A,A], [A,A,2A]): 2 x 2 x 2 of it, 64 atoms
NIO_CUBIC_222 = [[-3, -2, 1], [1, -2, 1], [1, 2, 1]]
# The LO-TO term for fd_nio_uv (ph.x cannot do U+V's electric field): epsilon_inf and the Born charge (isotropic: the
# cubic values; the AFM order's small anisotropy left out) from W. Yang, B. G. Jang, Y.-W. Son, S.-H. Jhi, J. Phys.:
# Condens. Matter 34, 295601 (2022), doi:10.1088/1361-648X/ac6c69 (arXiv:2205.02972), Table 4: DFT+U+V (their
# self-consistent U and V, finite fields) Z* 2.16, epsilon_inf 5.41; experiment there Z* 2.2, epsilon_inf 5.7.
# R. Newman, R. M. Chrenko, Phys. Rev. 114, 1507 (1959): epsilon_inf 5.4 (LO / TO 0.076 / 0.044 eV).
NIO_NAC = {"epsilon": 5.41, "z": 2.16,
           "source": "W. Yang et al., J. Phys.: Condens. Matter 34, 295601 (2022), Table 4 (DFT+U+V)"}


def _fd_fe():
    fe = copy.deepcopy(recipes()["ph_fe"][1])
    fe["name"] = "Fe (bcc, ferromagnetic) phonons, finite displacements"
    fe["description"] = ("ph_fe's recipe by finite displacements: 3 x 3 x 3 of the cubic cell (54 atoms; G and H on its "
                         "q-grid). Expensive at Fe's cutoffs (90 / 1080 Ry): the Check estimates hours and tens of GB - "
                         "pw.x's own memory estimate comes at its start-up, so a run cancelled then already tests the "
                         "memory model on a magnetic PAW supercell.")
    fe["phonons"] = {"method": "finite_displacement", "supercell": [[0, 3, 3], [3, 0, 3], [3, 3, 0]]}
    return ("bcc Fe: finite displacements (expensive; a magnetic PAW supercell)", fe)


def calibration_recipes():
    """seed -> (title, recipe) of the runs for ph.x's time model only (--only): not examples."""
    a = 3.5239 / 2                                       # fcc Ni, a = 3.5239 Angstrom (Birgeneau et al., 296 K)
    ni = {"format": "prayoga-qe-recipe", "version": 1, "name": "Ni (fcc, ferromagnetic) phonons, DFPT",
          "description": "fcc Ni at the experimental lattice, collinear ferromagnet, smearing; phonons by DFPT on a 2 x "
                         "2 x 2 q-mesh (Gamma, X, L): a second spin-polarised case for ph.x's time.",
          "structure": {"lattice": {"ibrav": 0, "vectors": [[0.0, a, a], [a, 0.0, a], [a, a, 0.0]]},
                        "positions": "crystal", "atoms": [["Ni", 0.0, 0.0, 0.0]]},
          "species": {"Ni": {"pseudo": "ni_pbe_v1.4.uspp.F.UPF", "starting_magnetization": 0.5}},
          "spin": "collinear", "cutoffs": {"ecutwfc": 50, "ecutrho": 400},
          "occupations": {"kind": "smearing", "smearing": "mv", "degauss": 0.02},
          "scf": {"kmesh": [16, 16, 16]}, "electrons": {"conv_thr": 1e-12},
          "bands": {"nbnd": "auto", "path": {"units": "crystal_b", "points": copy.deepcopy(FCC_PATH)}},
          "protocol": {"name": "balanced", "library": "SSSP 1.3.0 PBE efficiency"},
          "phonons": {"qmesh": [2, 2, 2]}}
    a, c = 2.507, 4.070                                  # hcp Co at room temperature (Angstrom)
    co = {"format": "prayoga-qe-recipe", "version": 1, "name": "Co (hcp, ferromagnetic) phonons, DFPT",
          "description": "hcp Co at the experimental lattice, collinear ferromagnet, smearing; phonons by DFPT on a 2 x "
                         "2 x 2 q-mesh (Gamma, M, A, L): a magnet of about 1.6 Bohr magnetons per atom for ph.x's time.",
          "structure": {"lattice": {"ibrav": 0, "vectors": [[a, 0.0, 0.0], [-a / 2, a * 3 ** 0.5 / 2, 0.0], [0.0, 0.0, c]]},
                        "positions": "crystal", "atoms": [["Co", 1 / 3, 2 / 3, 0.25], ["Co", 2 / 3, 1 / 3, 0.75]]},
          "species": {"Co": {"pseudo": "Co_pbe_v1.2.uspp.F.UPF", "starting_magnetization": 0.5}},
          "spin": "collinear", "cutoffs": {"ecutwfc": 50, "ecutrho": 400},
          "occupations": {"kind": "smearing", "smearing": "mv", "degauss": 0.02},
          "scf": {"kmesh": [16, 16, 10]}, "electrons": {"conv_thr": 1e-12},
          "bands": {"nbnd": "auto", "path": {"units": "crystal_b", "points": copy.deepcopy(HCP_PATH)}},
          "protocol": {"name": "balanced", "library": "SSSP 1.3.0 PBE efficiency"},
          "phonons": {"qmesh": [2, 2, 2]}}
    return {"ph_ni": ("fcc Ni: calibration (spin-polarised)", ni), "ph_co": ("hcp Co: calibration (about 1.6 Bohr "
                                                                          "magnetons)", co)}


def rerun_reason(old: dict, row: dict) -> Optional[str]:
    """Why the project's earlier run (a job) of a seed is not this one, or None: another recipe, or the same recipe
    with another supercell (a finite-displacement default that changed since)."""
    was = (((old.get("result") or {}).get("qe") or {}).get("phonons") or {}).get("supercell")
    if not same_recipe((old.get("params") or {}).get("recipe"), row["recipe"]):
        return f"the recipe changed since run {old['id']}"
    if row.get("supercell") and was and was != row["supercell"]:
        return f"run {old['id']} had the supercell {was}, the Check now chooses {row['supercell']}"
    return None


def memory_line(row: dict, ph_summary: dict) -> Optional[str]:
    """The Check's memory estimate of a displaced supercell's SCF against pw.x's own "Estimated total dynamical RAM"
    (both the arrays alone: the processes' own memory comes on top of each) - a test of the factor for the
    pseudopotential type (prayoga_dft.qe_phonopy.SUPERCELL_MEMORY_FACTORS: fd_si ultrasoft, fd_mgo PAW)."""
    pw = ph_summary.get("pw_memory_mb")
    est = row.get("memory_arrays_mb")
    if not pw or not est:
        return None
    return (f"memory (a displaced supercell's SCF, the arrays): the Check {est / 1024:.2f} GB, pw.x's own estimate "
            f"{pw / 1024:.2f} GB on {ph_summary.get('supercell_nprocs') or '?'} processes - Check / pw.x {est / pw:.2f}")


def same_recipe(a, b) -> bool:
    """The same recipe, field for field (key order aside)."""
    return a is not None and json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def procs(n) -> str:
    return f"{n} process{'' if n == 1 else 'es'}"


def log(msg):
    print(msg, file=sys.stderr, flush=True)


class Api:
    def __init__(self, client):
        self.c = client

    def call(self, method, path, body=None):
        r = self.c.request(method, "/api" + path, json=body)
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail")
            except ValueError:
                detail = r.text
            raise RuntimeError(f"{method} {path}: {r.status_code} {detail}")
        return r.json() if r.content else None


def client_for(email, app=None):
    from fastapi import Depends
    from fastapi.testclient import TestClient
    from prayoga_server.auth import current_user
    from prayoga_server.db import get_db, session_factory
    from prayoga_server.models import User
    if app is None:
        from prayoga_server.main import app
    with session_factory()() as s:
        if s.query(User).filter(User.email == email).first() is None:
            raise SystemExit(f"no user {email} on this site: log in once on the web page first")

    def me(db=Depends(get_db)):
        return db.query(User).filter(User.email == email).first()
    app.dependency_overrides[current_user] = me
    return TestClient(app)


def project_id(api, name):
    for p in api.call("GET", "/projects"):
        if p.get("product") == "dft" and p.get("name") == name:
            return p["id"]
    return api.call("POST", "/projects", {"product": "dft", "name": name})["id"]


# ------------------------------------------------------------------------------------------------ analysis
def at_points(ph: dict) -> dict:
    """label -> the frequencies (cm-1, sorted, rounded) at the first point of the dispersion with that label ("K|U"
    gives K and U the same point); Gamma from the result's gamma (after the acoustic sum rule)."""
    d = ph.get("dispersion") or {}
    xs, br = d.get("x") or [], d.get("branches") or []
    out = {}
    for t in d.get("ticks") or []:
        hits = [k for k, x in enumerate(xs) if abs(x - t["x"]) < 1e-9]
        for j, lab in enumerate(str(t["label"]).split("|")):
            lab = "G" if lab in ("G", "Γ", "Gamma") else lab
            if lab in out or not hits:
                continue
            k = hits[min(j, len(hits) - 1)]
            out[lab] = sorted(round(b[k], 1) for b in br)
    g = (ph.get("gamma") or {}).get("frequencies_cm1")
    if g:
        out["G"] = sorted(round(v, 1) for v in g)
    return out


def near_gamma(ph: dict, frac: float = NEAR_GAMMA) -> Optional[dict]:
    """The lowest frequency near Gamma on the path: every point within ``frac`` of the neighbouring segment's length
    of a Gamma tick, Gamma itself included (cm-1; negative = imaginary). {"min_cm1", "x", "points"} or None."""
    d = ph.get("dispersion") or {}
    xs, br, ticks = d.get("x") or [], d.get("branches") or [], d.get("ticks") or []
    tx = [t["x"] for t in ticks]
    best, pts = None, 0
    for t in ticks:
        if not any(p in ("G", "Γ", "Gamma") for p in str(t["label"]).split("|")):
            continue
        others = [abs(x - t["x"]) for x in tx if abs(x - t["x"]) > 1e-9]
        reach = frac * (min(others) if others else 1.0)
        for k, x in enumerate(xs):
            if abs(x - t["x"]) <= reach + 1e-12:
                pts += 1
                for b in br:
                    if best is None or b[k] < best["min_cm1"]:
                        best = {"min_cm1": round(b[k], 2), "x": x}
    if best is not None:
        best["points"] = pts
    return best


def lo_near_gamma(ph: dict):
    """The highest branch at the point next to the first Gamma of the path: the LO mode with the non-analytic term."""
    d = ph.get("dispersion") or {}
    xs, br = d.get("x") or [], d.get("branches") or []
    g = next((t["x"] for t in d.get("ticks") or [] if "G" in str(t["label"]).split("|")), None)
    if g is None or not br:
        return None
    k = next((i for i, x in enumerate(xs) if abs(x - g) < 1e-9), None)
    if k is None or k + 1 >= len(xs):
        return None
    return round(max(b[k + 1] for b in br), 1)


def top_along(ph: dict, start: str, end: str, frac: float):
    """The highest branch a fraction ``frac`` of the way along the path's first start -> end segment (linear between
    the path's points): MgO's LO at (0.1, 0.1, 0.1) 2 pi / a is 0.2 of Gamma -> L."""
    d = ph.get("dispersion") or {}
    xs, br, ticks = d.get("x") or [], d.get("branches") or [], d.get("ticks") or []
    for a, b in zip(ticks, ticks[1:]):
        if start in str(a["label"]).split("|") and end in str(b["label"]).split("|"):
            xq = a["x"] + frac * (b["x"] - a["x"])
            for k in range(len(xs) - 1):
                if xs[k] <= xq <= xs[k + 1] and xs[k + 1] > xs[k]:
                    f0, f1 = max(c[k] for c in br), max(c[k + 1] for c in br)
                    return round(f0 + (f1 - f0) * (xq - xs[k]) / (xs[k + 1] - xs[k]), 1)
    return None


def acoustic_free(values, n=3):
    """The modes above the acoustic ones (Gamma: drop the three zero modes)."""
    return sorted(values)[n:]


def analyse(seed: str, ph: dict, summary: dict) -> tuple:
    """(ok, lines, numbers) of one run's phonons (GET /dft/runs/{job}/phonons) and run summary (result["qe"])."""
    from prayoga_dft.qe_phonons import born_asr
    pts = at_points(ph)
    exp = EXPERIMENT[seed]
    g = dict(ph.get("gamma") or {})
    if g.get("born") and not g.get("born_raw"):          # a result from before the charge-neutrality sum rule
        g["born_raw"], g["born"] = g["born"], born_asr(g["born"])
    eps = g.get("epsilon")
    n = {"points": pts, "imaginary": ph.get("imaginary"), "asr_applied": g.get("asr_applied"),
         "raw_gamma": g.get("raw_frequencies_cm1"),
         "epsilon_inf": round(sum(eps[i][i] for i in range(3)) / 3, 3) if eps else None,
         "born": [{"atom": b["atom"], "zxx": round(b["Z"][0][0], 3)} for b in g.get("born") or []],
         "lo_near_gamma": lo_near_gamma(ph), "near_gamma": near_gamma(ph),
         "lo_gl_02": top_along(ph, "G", "L", 0.2),
         "ph_seconds": ((summary or {}).get("steps") or {}).get("phonons", {}).get("seconds")}
    lines, ok = [], ph.get("imaginary") is None
    soft = SOFT.get(seed) or {}

    def fmt(x, like=None):
        scale = abs(like if like is not None else x or 0)
        return "-" if x is None else f"{x:.1f}" if scale >= 20 else f"{x:.3f}"

    def check(name, got, want, tol, kind="validation", counts=True):
        nonlocal ok
        good = got is not None and abs(got - want) <= tol
        if counts:
            ok = ok and good
        lines.append(f"{kind}: {name} {fmt(got, want)} against {fmt(want)} ± {fmt(tol, want)} - "
                     f"{'OK' if good else 'OUTSIDE'}")

    def tol(v):
        return max(TOL_CM1, TOL_REL * v)
    for lab, want in exp.items():
        if lab in ("epsilon_inf", "born_mg", "G_TO", "G_LO", "LO_GL_0.2", "X_LO"):
            continue
        got = pts.get(lab)
        if got is None:
            lines.append(f"validation: no point {lab} on the path")
            ok = False
            continue
        vals = acoustic_free(got) if lab == "G" else got
        if lab in ("H", "P"):                            # bcc Fe: one triply degenerate mode
            vals = [sum(got) / len(got)]
        elif len(want) < len(vals):                      # the measured branches: the distinct ones, low to high
            uniq = []
            for v in vals:
                if not uniq or abs(v - uniq[-1]) > 3.0:
                    uniq.append(v)
            vals = uniq[-len(want):] if lab == "G" else uniq[:len(want)] if len(uniq) >= len(want) else vals
        for i, (w, v) in enumerate(zip(want, vals)):
            if i in soft.get(lab, []):                    # a mode plain PBE stiffens: experiment as a reference
                lines.append(f"reference (not a check): {lab} {w:.0f} cm-1 mode {v:.1f}, {100 * (v - w) / w:+.0f} % against "
                             "experiment - a soft mode semilocal DFT gets stiffer; checked by regression")
                continue
            check(f"{lab} {w:.0f} cm-1 mode", v, w, tol(w))
    if seed in ("ph_mgo", "fd_mgo"):
        to = (acoustic_free(pts.get("G") or [0, 0, 0]) or [None])[0]
        check("TO at Gamma", to, exp["G_TO"], tol(exp["G_TO"]))
        check("LO at (0.1, 0.1, 0.1) 2pi/a (Sangster)", n["lo_gl_02"], exp["LO_GL_0.2"], tol(exp["LO_GL_0.2"]))
        check("LO at X (Sangster)", max(pts.get("X") or [0.0]) or None, exp["X_LO"], tol(exp["X_LO"]))
        refs = []
        for q, thz in SANGSTER_LO_111.items():
            got = top_along(ph, "G", "L", 2 * q)
            if got is not None and q != 0.10:
                refs.append(f"q {q:.2f} {got:.1f} against {thz * THZ:.1f} ({100 * (got - thz * THZ) / (thz * THZ):+.1f} %)")
        if refs:
            lines.append("reference (not a check): LO along (qqq) 2pi/a, Sangster's Table 1: " + "; ".join(refs))
        mg = next((b["zxx"] for b in n["born"] if b["atom"] == 1), None)     # with charge neutrality
        check("Z*(Mg)", mg, exp["born_mg"], TOL["born_mg"])
    if seed == "ph_ni":                                  # Ni ~ 1.24 x Cu (Birgeneau et al.): against the stack's Cu
        for lab, cu in CU_STACK.items():
            got = [v for v in (pts.get(lab) or [])]
            uniq = []
            for v in got:
                if not uniq or abs(v - uniq[-1]) > 3.0:
                    uniq.append(v)
            if len(uniq) == len(cu):
                lines.append(f"reference (not a check): {lab} Ni / Cu " + ", ".join(
                    f"{v / c:.2f}" for v, c in zip(uniq, cu)) + f" (the paper: about {NI_OVER_CU:g})")
    nref = (NOT_CHECKED.get(seed) or {}).get("epsilon_inf")
    if nref and n["epsilon_inf"] is not None:
        lines.append(f"reference (not a check): epsilon_inf {fmt(n['epsilon_inf'])}, "
                     f"{100 * (n['epsilon_inf'] - nref[0]) / nref[0]:+.0f} % against {nref[1]}")
    elif "epsilon_inf" in exp:
        check("epsilon_inf", n["epsilon_inf"], exp["epsilon_inf"], TOL["epsilon_inf"][seed])
    if seed == "ph_si" and n["born"]:
        zraw = max(abs(b["Z"][i][i]) for b in g.get("born_raw") or g["born"] for i in range(3))
        zmax = max(abs(b["zxx"]) for b in n["born"])
        lines.append(f"Born charges of Si: |Z*| {zmax:.3f} with charge neutrality (ph.x's own up to {zraw:.3f}; 0 by "
                     "symmetry)")
    ref = CROSS.get(seed)
    for lab, want in (((REGRESSION.get(ref) or {}).get("points") or {}).items() if ref else ()):
        got = pts.get(lab)
        vals = []
        for v in (acoustic_free(got) if lab == "G" else got) or []:
            if not vals or abs(v - vals[-1]) > 3.0:
                vals.append(v)
        if len(vals) != len(want):
            ok = False
            lines.append(f"against DFPT: {lab} has {len(vals)} distinct frequencies, {ref} {len(want)} - OUTSIDE")
            continue
        for w, v in zip(want, vals):
            check(f"{lab} {w:.1f} cm-1 ({ref}, DFPT)", v, w, max(CROSS_TOL_CM1, CROSS_TOL_REL * w), "against DFPT")
    ng = n["near_gamma"]
    if ng:
        lines.append(f"near Gamma: lowest frequency {ng['min_cm1']:.2f} cm-1 (at x {ng['x']:.4f}, over {ng['points']} "
                     "points)" + (" - imaginary: noisy supercell forces? (conv_thr, k-mesh, displacement)"
                                  if ng["min_cm1"] < -1.0 else ""))
    reg = REGRESSION.get(seed) or {}
    for lab, want in (reg.get("points") or {}).items():
        got = pts.get(lab)
        vals = []
        for v in (acoustic_free(got) if lab == "G" else got) or []:
            if not vals or abs(v - vals[-1]) > 3.0:
                vals.append(v)
        for w, v in zip(want, vals if len(vals) == len(want) else []):
            check(f"{lab} {w:.1f} cm-1", v, w, REGRESSION_TOL["cm1"], "regression")
        if len(vals) != len(want):
            ok = False
            lines.append(f"regression: {lab} has {len(vals)} distinct frequencies, the stack run {len(want)} - OUTSIDE")
    for key in ("epsilon_inf", "born_mg", "lo_gl_02"):
        if key in reg:
            got = (n["epsilon_inf"] if key == "epsilon_inf" else n["lo_gl_02"] if key == "lo_gl_02"
                   else next((b["zxx"] for b in n["born"] if b["atom"] == 1), None))
            check(key, got, reg[key], REGRESSION_TOL["cm1" if key == "lo_gl_02" else key], "regression")
    lines.insert(0, "at the labelled points (cm-1): " + "; ".join(f"{k} {', '.join(f'{v:.1f}' for v in vs)}"
                                                                   for k, vs in pts.items())
                 + (f"; imaginary down to {ph['imaginary']['min_cm1']} cm-1" if ph.get("imaginary") else "; no imaginary modes")
                 + (f"; epsilon_inf {n['epsilon_inf']}" if n["epsilon_inf"] else ""))
    return ok, lines, n


def last_part(api, pid, job, poll):
    """The job that holds the phonons: the job itself, or - for a run in parts - its last part (followed through the
    project's runs: each part names the one it continues)."""
    while True:
        pp = (job.get("result") or {}).get("phonon_part") or {}
        if job["status"] != "succeeded" or not pp or pp.get("final"):
            return job
        nxt = None
        for r in api.call("GET", f"/dft/projects/{pid}/runs"):
            j = api.call("GET", f"/jobs/{r['job_id']}")
            if (j.get("params") or {}).get("phonon_continue") == job["id"]:
                nxt = j
                break
        if nxt is None:
            stopped = (job.get("result") or {}).get("phonons_stopped")
            if stopped:
                job = dict(job, status="failed", error=stopped)
                return job
            time.sleep(poll)
            job = api.call("GET", f"/jobs/{job['id']}")
            continue
        while nxt["status"] not in ("succeeded", "failed", "cancelled"):
            time.sleep(poll)
            nxt = api.call("GET", f"/jobs/{nxt['id']}")
        log(f"    part {(nxt.get('params') or {}).get('phonon_part', {}).get('index')}: {nxt['status']}")
        job = nxt


def save(pid, user_email, name, data, content_type):
    from prayoga_server.db import session_factory
    from prayoga_server.models import StoredFile, User, new_id
    from prayoga_server.storage import get_storage, object_key
    with session_factory()() as s:
        u = s.query(User).filter(User.email == user_email).one()
        fid = new_id()
        key = object_key(u.id, pid, fid, name)
        get_storage().put_bytes(key, data, content_type)
        s.add(StoredFile(id=fid, owner_id=u.id, project_id=pid, kind="input", name=name, key=key, size=len(data),
                         content_type=content_type, status="ready"))
        s.commit()


def main(argv=None, app=None):
    ap = argparse.ArgumentParser(description="Phonons by DFPT: the Si, MgO and Fe examples (P3 part 5)")
    ap.add_argument("--user", required=True)
    ap.add_argument("--only", default="", help="runs, comma separated: " + ",".join(
        {**recipes(), **calibration_recipes(), **comparison_recipes()}))
    ap.add_argument("--project", default=PROJECT)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rerun", nargs="?", const="all", default="")
    ap.add_argument("--poll", type=float, default=30.0)
    ap.add_argument("--no-save", action="store_true")
    args = ap.parse_args(argv)
    wanted = [x for x in args.only.split(",") if x]
    extra = {**calibration_recipes(), **comparison_recipes()}
    if "fd_nio_uv" in wanted and extra.get("fd_nio_uv") is None:
        raise SystemExit("fd_nio_uv takes dft-nio-uv's recipe from run_uv_examples.py: copy it into the container beside "
                         "this script (docker compose ... cp tools/dft_pilot/run_uv_examples.py api:/tmp/)")
    runs = {**recipes(), **{k: v for k, v in extra.items() if k in wanted}}   # calibration and comparison: when asked for
    unknown = set(wanted) - set(runs)
    if unknown:
        raise SystemExit(f"unknown run(s): {', '.join(sorted(unknown))}")
    from prayoga_server.config import get_settings
    s = get_settings()
    api = Api(client_for(args.user, app))
    status = api.call("GET", "/dft")
    if not status["allowed"]:
        raise SystemExit(f"{args.user} may not run Quantum ESPRESSO here")
    if not status["available"] and not args.dry_run:
        raise SystemExit("Quantum ESPRESSO is not available on this server")
    pid = project_id(api, args.project)
    done = {}
    for r in api.call("GET", f"/dft/projects/{pid}/runs"):
        if r["status"] == "succeeded" and r["seed"] not in done and not (r.get("phonon_part") or {}).get("index", 1) > 1:
            done[r["seed"]] = r["job_id"]
    rows, total = [], 0.0
    for seed, (title, rec) in runs.items():
        if wanted and seed not in wanted:
            continue
        chk = api.call("POST", "/dft/check", {"recipe": rec, "project_id": pid})
        if not chk.get("ok"):
            raise SystemExit(f"{seed}: " + "; ".join(i["message"] for i in chk["issues"] if i["level"] == "error"))
        for i in chk.get("issues", []):
            if i["level"] == "warning" or i["code"] == "phonons.parts":
                log(f"    {seed} {i['level']}: {i['message'][:240]}")
        lane, plan = chk.get("lane") or {}, chk.get("phonons") or {}
        total += lane.get("seconds") or 0.0
        rows.append({"seed": seed, "title": title, "recipe": rec, "queue": lane.get("queue"), "nprocs": lane.get("nprocs"),
                     "estimate_s": lane.get("seconds"), "ph_estimate_s": plan.get("seconds"), "parts": plan.get("parts"),
                     "q_irreducible": plan.get("q_irreducible"), "perturbations": plan.get("perturbations"),
                     "supercell": plan.get("supercell"), "memory_mb": plan.get("memory_mb"),
                     "memory_arrays_mb": plan.get("memory_arrays_mb"), "method": plan.get("method"),
                     "supercell_atoms": plan.get("supercell_atoms"), "displacements": plan.get("displacements")})
        if plan.get("method") == "finite_displacement":
            log(f"  {seed}: supercell {plan.get('supercell')} ({plan.get('supercell_atoms')} atoms), "
                f"{plan.get('displacements')} displaced supercell(s), about {(plan.get('seconds_each') or 0) / 60:.1f} min "
                f"each; the whole run {(lane.get('seconds') or 0) / 60:.0f} min on {procs(lane.get('nprocs'))} "
                f"({lane.get('label')}); parts {plan.get('parts')}")
        else:
            log(f"  {seed}: {plan.get('q_irreducible')} q-points, <= {plan.get('perturbations')} perturbations; ph.x "
                f"about {(plan.get('seconds') or 0) / 60:.0f} min, the whole run {(lane.get('seconds') or 0) / 60:.0f} "
                f"min on {procs(lane.get('nprocs'))} ({lane.get('label')}); parts {plan.get('parts')}")
    if not args.dry_run:
        for row in rows:
            seed = row["seed"]
            again = args.rerun == "all" or seed in args.rerun.split(",")
            job = None
            if seed in done and not again:                  # the project's earlier run - if it ran this recipe
                old = api.call("GET", f"/jobs/{done[seed]}")
                row["rerun"] = rerun_reason(old, row)
                if not row["rerun"]:
                    job = old
                    log(f"  {seed}: the project's run {old['id']} of this recipe (--rerun {seed} to run it again)")
                if job is None:
                    log(f"  {seed}: {row['rerun']}: running it again")
            if job is None:
                while True:
                    try:
                        job = api.call("POST", "/jobs", {"kind": "dft.qe", "project_id": pid,
                                                         "params": {"recipe": row["recipe"], "seed": seed}})
                        break
                    except RuntimeError as exc:
                        if " 403 " not in str(exc) and " 429 " not in str(exc):
                            raise
                        log(f"  {seed}: waiting for a free job slot ({str(exc)[:120]})")
                        time.sleep(args.poll)
                log(f"  {seed}: job {job['id']} on queue {job.get('queue')}")
            last = ""
            while job["status"] not in ("succeeded", "failed", "cancelled"):
                time.sleep(args.poll)
                job = api.call("GET", f"/jobs/{job['id']}")
                msg = f"{job['status']} {round(100 * (job.get('progress') or 0))} % {job.get('message') or ''}"
                if msg != last:
                    log(f"  {seed}: {msg}")
                    last = msg
            job = last_part(api, pid, job, args.poll)
            res = job.get("result") or {}
            row.update(job_id=job["id"], status=job["status"], seconds=(res.get("qe") or {}).get("seconds"))
            if job["status"] != "succeeded":
                row["error"] = (job.get("error") or "")[:300]
                continue
            try:
                ph = api.call("GET", f"/dft/runs/{job['id']}/phonons")
                row["ok"], row["summary"], row["numbers"] = analyse(seed, ph, res.get("qe") or {})
                mem_line = memory_line(row, (res.get("qe") or {}).get("phonons") or {})
                if mem_line:
                    row["summary"].append(mem_line)
                log(f"  {seed}: {'OK' if row['ok'] else 'CHECK'}:\n    " + "\n    ".join(row["summary"]))
            except Exception as exc:  # noqa: BLE001
                row["status"], row["error"] = "error", str(exc)
                log(f"  {seed}: error: {exc}")
        results = {"runs": [{k: v for k, v in r.items() if k != "recipe"} for r in rows], "experiment": EXPERIMENT,
                   "tolerance": {"cm1": TOL_CM1, "relative": TOL_REL, **TOL}, "regression": REGRESSION,
                   "not_checked": NOT_CHECKED, "soft": SOFT}
        if not args.no_save:
            save(pid, args.user, "phonon_examples.json", json.dumps(results, indent=1).encode(), "application/json")
    when = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [f"# Phonon examples: {s.public_url or 'this site'}", "",
             f"{when}, user {args.user}, project \"{args.project}\"; estimated {total / 3600:.2f} h in all", "",
             "| Run | Validation | Queue | q-points or supercells | ph.x or supercell SCFs estimated (min) | "
             "Run real / estimated (min) | Status |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        chk = ("OK" if r.get("ok") else "OUTSIDE (see below)" if r.get("summary")
               else "not run (dry run)" if args.dry_run else "-")
        fd = r.get("method") == "finite_displacement"
        what = (f"{r.get('displacements')} x {r.get('supercell_atoms')} atoms" if fd else f"{r['q_irreducible']} q-points")
        lines.append(f"| {r['title']} | {chk} | {r['queue']}, {procs(r['nprocs'])} | {what} | "
                     f"{(r.get('ph_estimate_s') or 0) / 60:.1f} ({'pw.x, supercells' if fd else 'ph.x'}) | "
                     f"{(r.get('seconds') or 0) / 60:.1f} / "
                     f"{(r.get('estimate_s') or 0) / 60:.1f} | "
                     f"{r.get('status', 'Check passed (dry run)' if args.dry_run else 'checked')}"
                     f"{(': ' + r['error']) if r.get('error') else ''}{(' (run again: ' + r['rerun'] + ')') if r.get('rerun') else ''} |")
    for r in rows:
        if r.get("summary"):
            lines += ["", f"**{r['title']}**", ""] + [f"    {x}" for x in r["summary"]]
    text = "\n".join(lines) + "\n"
    print(text)
    if not args.no_save and not args.dry_run:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M")
        save(pid, args.user, f"phonon_report_{stamp}.md", text.encode(), "text/markdown")
    return 0


if __name__ == "__main__":
    sys.exit(main())
