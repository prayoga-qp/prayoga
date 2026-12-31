#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
# The hBN off-path fixture: one SCF, the bands along G-K-M-K'-G and a second bands run at 27 k-points off the path
# (make_kpoints.py), each with projwfc.x - all from the same SCF. Quantum ESPRESSO 7.6 (conda-forge), the pslibrary
# 1.0.0 PAW pseudopotentials of deploy/pseudo (copy B.pbe-n-kjpaw_psl.1.0.0.UPF and N.pbe-n-kjpaw_psl.1.0.0.UPF here).
set -e
export OMP_NUM_THREADS=1
R=${RUN:-"mpirun -np 2"}
python3 make_kpoints.py                     # writes kpts.txt; extra_bands.in carries the same list
$R pw.x -in scf.in > qe_scf.out
$R pw.x -in qe_bands.in > bands.out
cp tmp/hbn.save/data-file-schema.xml qe_bands.xml
$R projwfc.x -in projwfc.in > projwfc.out
cp qe_proj.projwfc_up qe_projwfc_up
$R pw.x -in extra_bands.in > extra_bands.out
cp tmp/hbn.save/data-file-schema.xml extra_bands.xml
$R projwfc.x -in projwfc_extra.in > projwfc_extra.out
cp extra_proj.projwfc_up extra_projwfc_up
rm -rf tmp bands.out extra_bands.out projwfc.out projwfc_extra.out qe_proj.* extra_proj.* kpts.txt *.UPF
