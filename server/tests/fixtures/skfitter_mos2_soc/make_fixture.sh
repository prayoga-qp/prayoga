#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
# The MoS2 spin-texture fixture: monolayer MoS2 with spin-orbit coupling (fully relativistic PseudoDojo 0.4 PBE
# norm-conserving pseudopotentials of deploy/pseudo: copy Mo.dojo04-pbe-fr.upf and S.dojo04-pbe-fr.upf here), one SCF,
# the bands along G-K-M-K'-G and bands.x with lsigma = the spin texture <S_x,y,z> of every state (qe_spin, .1 .2 .3).
# Quantum ESPRESSO 7.6 (conda-forge).
set -e
export OMP_NUM_THREADS=1
R=${RUN:-"mpirun -np 2"}
$R pw.x -in scf.in > qe_scf.out
$R pw.x -in qe_bands.in > bands.out
cp tmp/mos2.save/data-file-schema.xml qe_bands.xml
$R bands.x -in bands_spin.in > bands_spin.out
rm -rf tmp bands.out bands_spin.out qe_spin.gnu *.upf
