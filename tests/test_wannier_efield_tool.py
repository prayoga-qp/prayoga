# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The DFT-in-a-field comparison tool (tools/wannier_efield/compare_bilayer.py, phase W4f): the inputs it writes for
Quantum ESPRESSO's sawtooth field (tefield, edir 3, eamp in Hartree atomic units, the drop in the vacuum), the path
through K and the gap measure. The comparison itself needs QE and takes ~15 min (docs/WANNIER.md "W4f")."""
import importlib.util
import os
import re

import numpy as np

import _paths

SPEC = importlib.util.spec_from_file_location(
    "compare_bilayer", os.path.join(_paths.ROOT, "tools", "wannier_efield", "compare_bilayer.py"))
C = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(C)

SCF = """&CONTROL
  calculation = 'scf'
  prefix = 'blg'
  outdir = './qe_scratch'
/
&SYSTEM
  ibrav = 4
  nat = 4
  occupations = 'smearing'
  smearing = 'mv'
  degauss = 0.01
  nbnd = 24
/
&ELECTRONS
  conv_thr = 1e-9
/
ATOMIC_SPECIES
  C 12.011 C.UPF
K_POINTS automatic
  12 12 1 0 0 0
"""


def kv(text, key):
    m = re.search(rf"(?im)^\s*{key}\s*=\s*(.+)$", text)
    return m.group(1).strip() if m else None


def test_field_inputs():
    t = C.field_input(SCF, "bands", 0.2, C.path_points())
    assert kv(t, "calculation") == "'bands'" and kv(t, "tefield") == ".true." and kv(t, "edir") == "3"
    assert np.isclose(float(kv(t, "eamp")) * C.AU_V_PER_A, 0.2) and float(kv(t, "emaxpos")) == 0.95
    assert kv(t, "diago_full_acc") == ".true." and "K_POINTS crystal" in t and "automatic" not in t
    n = int(t.split("K_POINTS crystal\n")[1].split("\n")[0])
    assert n == len(C.path_points())
    s = C.field_input(SCF, "scf", 0.1, outdir="./scr", insulator=True)
    assert kv(s, "smearing") == "'gaussian'" and float(kv(s, "degauss")) == 0.0005
    assert kv(s, "outdir") == "'./scr'" and "36 36 1 0 0 0" in s


def test_path_and_gaps():
    k = C.path_points()
    assert np.allclose(k[len(k) // 2], [1 / 3, 1 / 3, 0])                 # K in the middle
    B = np.array([[-1, -0.1, 0.1, 1], [-1, -0.2, 0.3, 1], [-1, -0.05, 0.05, 1.0]])
    assert C.gaps(B, 1) == (0.5, 0.1)
    E = np.array([[-20.0, 5.9, 6.0, 6.2, 6.3, 9.0]])
    assert np.allclose(C.pz_bands(E, 6.1), [[-0.2, -0.1, 0.1, 0.2]])
