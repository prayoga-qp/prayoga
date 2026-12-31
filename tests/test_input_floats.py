# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Issue 39: reals written into the input files of Wannier90, postw90 and Quantum ESPRESSO must read back as the same
number. The .win writer used six decimals, so the NiO recipe's extra.dis_conv_tol 1e-9 reached wannier90 as 0 (it then
ran every dis_num_iter and PRAYOGA warned "did not converge"). With wannier90.x on PATH, wannier90 3.1 itself reads the
written values (its .wout echoes the tolerances)."""
import os
import re
import shutil
import subprocess

import numpy as np
import pytest

import _paths  # noqa: F401
from prayoga_dft import qe as Q
from prayoga_properties.engines import postw90 as P90
from prayoga_wannier import qe as WQ
from prayoga_wannier import recipe as RC
from prayoga_wannier.importer import win_fermi
from prayoga_wannier.win import float_text, parse_win_keywords, write_win

VALUES = [1e-9, 1e-12, 2.5e-7, 1e3, 0.1, -3.3e-5, 1.234567890123e-9, 12.345678901234, 6.02214076e23]
EXTRA = {"dis_conv_tol": 1e-9, "conv_tol": 1e-12, "ws_distance_tol": 2.5e-7, "hr_cutoff": 1e3, "dis_mix_ratio": 0.1}


def _read_real(text: str) -> float:
    return float(text.replace("d", "e").replace("D", "e"))


def _si():
    lat = np.array([[-2.6988, 0.0, 2.6988], [0.0, 2.6988, 2.6988], [-2.6988, 2.6988, 0.0]])
    frac = np.array([[-0.25, 0.75, -0.25], [0.0, 0.0, 0.0]])
    return {"lattice": lat, "frac": frac, "species": ["Si", "Si"], "labels": ["Si", "Si"], "cart": frac @ lat}


def _si_win(extra=EXTRA):
    norm, issues = RC.normalize({"format": RC.FORMAT, "version": 1, "seed": "si", "source": {"dft_run": "job"},
                                 "mesh": [4, 4, 4], "projections": {"Si": ["sp3"]}, "num_bands": 12,
                                 "windows": {"outer": [-20.0, 17.0], "frozen": [-20.0, 6.4]},
                                 "iterations": {"disentangle": 120, "localise": 50}, "extra": dict(extra)})
    assert not [i for i in issues if i.level == "error"], issues
    return write_win(norm, _si(), efermi=6.123456789012)


@pytest.mark.parametrize("x", VALUES)
def test_every_writer_round_trips(x):
    assert float(float_text(x)) == x                                   # .win keywords
    assert float(P90._real(x)) == x                                    # postw90 keywords
    assert _read_real(WQ._fortran_real(x)) == x                        # pw2wannier90 namelist
    assert _read_real(Q._fortran(x)) == x                              # pw.x namelists
    assert "d" in Q._fortran(1e-9) and "d" in WQ._fortran_real(1e-9)  # Fortran double exponent


def test_win_writer_and_reader_round_trip():
    w = _si_win()
    kw = parse_win_keywords(w)
    for k, v in EXTRA.items():
        assert float(kw[k]) == v, (k, kw[k])
    assert kw["dis_conv_tol"] == "1e-09" and kw["conv_tol"] == "1e-12"
    assert float(kw["dis_froz_max"]) == 6.123456789012 + 6.4            # windows shifted by E_F, not rounded
    assert win_fermi("fermi_energy = 1e-09\n") == 1e-9 and win_fermi("fermi_energy = 6.25d0\n") == 6.25


def test_postw90_lines_keep_every_digit():
    E = np.linspace(-0.5, 0.5, 11) + 1e-9
    kw = dict(ln.split(" = ", 1) for ln in P90.task_lines("ahc", [4, 4, 4], E, adpt=(5, 2.5e-7)) if " = " in ln)
    assert float(kw["fermi_energy_min"]) == E[0] and float(kw["fermi_energy_max"]) == E[-1]
    assert float(kw["berry_curv_adpt_kmesh_thresh"]) == 2.5e-7


@pytest.mark.skipif(shutil.which("wannier90.x") is None, reason="wannier90.x not on PATH")
def test_wannier90_reads_the_written_tolerances(tmp_path):
    (tmp_path / "si.win").write_text(_si_win(), encoding="utf-8")
    subprocess.run(["wannier90.x", "-pp", "si"], cwd=tmp_path, check=True, capture_output=True, timeout=120)
    wout = (tmp_path / "si.wout").read_text(encoding="utf-8", errors="replace")
    tols = [float(x) for x in re.findall(r"Convergence tolerence\s*:\s*([0-9.Ee+-]+)", wout)]
    assert sorted(tols) == pytest.approx(sorted([1e-12, 1e-9]), rel=1e-3), tols   # localisation, disentanglement
    assert re.search(r"Mixing ratio\s*:\s*0\.100", wout)
    assert not os.path.exists(tmp_path / "si.werr")
