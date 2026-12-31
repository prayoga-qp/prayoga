# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Inputs of the WannierBerri engine shared by the Berry-curvature, AHC and SHC calculators."""
from __future__ import annotations

from ..core.inputs import Choice, Number, NumberList
from ..engines import wb_symmetry


class SymmetrizeChoice(Choice):
    """wb_symmetrize: auto | off, and "on" (symmetrise or fail). While symmetrisation is switched off
    (engines/wb_symmetry.py) "auto" runs unsymmetrised with a note and "on" is refused with the reason."""

    def __init__(self):
        super().__init__("Symmetrise (WannierBerri)", "auto", [], advanced=True)

    @property
    def options(self):
        if wb_symmetry.available():
            return [("auto", "auto (w90 route: the run's magnetic group)"), ("off", "off")]
        return [("auto", "auto (not symmetrised in this version: irrep's licence)"), ("off", "off")]

    @options.setter
    def options(self, value):
        pass

    @property
    def help(self):
        if wb_symmetry.available():
            return ("WannierBerri engine only: real-space symmetrisation from the run's projections, atoms and magnetic "
                    "moments.")
        return f"WannierBerri engine only. Not available in this version: {wb_symmetry.REASON}."

    @help.setter
    def help(self, value):
        pass

    def check(self, value, name):
        v = self.default if value is None else value
        if v == "on":
            if not wb_symmetry.available():
                raise ValueError(f"{name}: 'on' is not available - {wb_symmetry.REASON}")
            return "auto"
        return super().check(v, name)

SPIN_CURRENT = {
    "spin_current": Choice("Spin current (WannierBerri w90)", "auto", [
        ("auto", "auto (Ryoo with the run's .sHu / .sIu, else Qiao)"), ("qiao", "Qiao et al. 2018"),
        ("ryoo", "Ryoo et al. 2019 (needs .sHu / .sIu)")], advanced=True,
        help="WannierBerri engine, w90 route; the tb route and the native engine use 1/2{σ, v}."),
}

class CompareChoice(Choice):
    """wb_compare; its "symmetry" mode names the switch when symmetrisation is off (it then runs the plain
    calculation and warns)."""

    def __init__(self):
        super().__init__("Compare (WannierBerri)", "off", [], advanced=True,
                         help="WannierBerri engine only. native: a code check (equal to numerical accuracy); terms: the "
                              "size of the position-matrix and spin-current terms; symmetry: the part of the model "
                              "that breaks its magnetic group (e.g. EuMn2Bi2's P·T artefact).")

    @property
    def options(self):
        sym = "symmetrised vs not (w90)" if wb_symmetry.available() else "symmetrised vs not (not in this version)"
        return [("off", "off"), ("native", "native vs WannierBerri tb"), ("terms", "WannierBerri tb vs w90"),
                ("symmetry", sym)]

    @options.setter
    def options(self, value):
        pass


WB_INPUTS = {
    "wb_route": Choice("WannierBerri route", "auto", [("auto", "auto (w90 when the run kept its postw90 files)"),
                                                      ("tb", "tb (tight-binding approximation)"),
                                                      ("w90", "w90 (the run's files: full position matrices)")],
                       advanced=True, help="WannierBerri engine only."),
    "wb_compare": CompareChoice(),
    "wb_symmetrize": SymmetrizeChoice(),
}

WB_KEYS = tuple(WB_INPUTS)                 # the WannierBerri-only inputs (not recorded for the other engines)


class FftBatch(NumberList):
    """wb_fft_batch: WannierBerri's FFT batch (NKFFT, three counts that divide the mesh), or none. With adaptive
    refinement the result depends on the batch (WannierBerri refines whole shifted batches), so a refined run's batch
    is part of the calculation: pinned here, else WannierBerri's own choice from the run's k-grid - refused, never
    changed, when it does not fit the memory. Without refinement every batch gives the same result."""

    def __init__(self):
        super().__init__("FFT batch (WannierBerri, refined runs)", None, min=1, max_len=3, advanced=True,
                         help="WannierBerri engine only: three counts dividing the k-mesh, e.g. 16, 16, 6. Refined "
                              "results depend on it by a few S/cm; empty: WannierBerri's own from the run's k-grid. "
                              "Recorded in every result (engine_info.memory.batch).")

    def check(self, value, name):
        if value is None or (isinstance(value, (list, tuple)) and len(value) == 0):
            return None
        v = super().check(value, name)
        if len(v) != 3 or any(x != int(x) or x < 1 for x in v):
            raise ValueError(f"{name}: three positive integers (counts that divide the k-mesh), or none")
        return [int(x) for x in v]


class EnergyList(NumberList):
    """wb_symmetry_energies: energies (E − E_F, eV) the symmetry check's warning looks at besides its window."""

    def __init__(self):
        super().__init__("Symmetry check: more energies (E − E_F)", None, unit="eV", max_len=50, advanced=True,
                         help="WannierBerri engine, w90 route: energies the symmetry check's warning also looks at "
                              "(a recipe adds its checks' energies). Empty: the window only.")

    def check(self, value, name):
        if value is None or (isinstance(value, (list, tuple)) and len(value) == 0):
            return None
        return sorted(set(super().check(value, name)))


WB_STATIC_INPUTS = {                                 # AHC and SHC (the grid calculations) only
    "wb_fft_batch": FftBatch(),
    "wb_symmetry_window": Number("Symmetry check window (± around E_F)", 0.5, unit="eV", min=0, advanced=True,
                                 help="WannierBerri engine, w90 route: the symmetry check warns about forbidden "
                                      "components only within this distance of E_F (and at the energies below); the "
                                      "largest values outside it are reported in a note."),
    "wb_symmetry_energies": EnergyList(),
}
WB_STATIC_KEYS = tuple(WB_STATIC_INPUTS)
