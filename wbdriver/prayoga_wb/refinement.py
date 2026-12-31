# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Which k-batches WannierBerri's adaptive refinement chose, recorded for each refined run.

``wannierberri.run`` refines, after each iteration, the K-points (each one a whole shifted FFT batch) whose
contribution is largest, by dividing them (``KpointBZparallel.divide``) into ``adpt_mesh`` (2x2x2) smaller ones. The
choice depends on everything that changes the contributions - the degeneracy threshold, the FFT batch, rounding - so a
refined total can depend on it (claude/eumn2bi2-o2-szzz-investigation.md). WannierBerri returns only the result;
``recorder()`` notes every K-point divided while it is active: the iteration after which it was chosen (0 = after the
first, unrefined pass), its refinement level, the FFT batch ``nkfft``, the shift ``shift`` = K / nkfft and its cell
``size`` = dK / nkfft (reduced coordinates of the zone; ``K``, ``dK`` as WannierBerri keeps them, in units of the FFT
cell) and the contribution that chose it (``max``, WannierBerri's own measure x the point's weight). A K-point's
k-points are an FFT grid over the whole zone, shifted: k = (j + K) / nkfft mod 1, j = 0..nkfft-1 per direction; its
2x2x2 children cover its cell with shifts K + (i + 1/2) dK / 2 - dK / 2 (i = 0, 1). If WannierBerri's internals change (no ``run_grid.process`` or no ``divide`` on its K-point classes),
nothing is patched and the record says why; the run itself is never affected.
"""
from __future__ import annotations

import contextlib

import numpy as np

UNAVAILABLE = "not recorded: WannierBerri's refinement internals are not the expected ones ({})"


def _classes(mod):
    """WannierBerri's K-point classes that define ``divide`` themselves."""
    return [c for c in vars(mod).values() if isinstance(c, type) and "divide" in vars(c)]


def _floats(x):
    return [float(v) for v in np.asarray(x, float).ravel()]


@contextlib.contextmanager
def recorder(active: bool = True):
    """While active, every K-point WannierBerri's refinement divides is appended to ``rec["batches"]``;
    ``rec["note"]`` says how (or why not). Restores WannierBerri afterwards, also on an error."""
    rec = {"batches": [], "note": None}
    if not active:
        rec["note"] = "no refinement"
        yield rec
        return
    try:
        import wannierberri.run_grid as RG
        import wannierberri.grid.Kpoint as KP
        process = RG.process
        classes = _classes(KP)
        if not classes:
            raise AttributeError("no K-point class with divide()")
    except Exception as exc:  # noqa: BLE001
        rec["note"] = UNAVAILABLE.format(exc)
        yield rec
        return
    state = {"iteration": -1}
    originals = {c: vars(c)["divide"] for c in classes}

    def counting_process(*a, **k):
        state["iteration"] += 1
        return process(*a, **k)

    def make_divide(orig):
        def divide(self, *a, **k):
            try:
                rec["batches"].append({
                    "after_iteration": int(state["iteration"]),
                    "level": int(getattr(self, "refinement_level", -1)),
                    "nkfft": [int(v) for v in np.ravel(self.NKFFT)],
                    "shift": _floats(np.asarray(self.K, float) / np.asarray(self.NKFFT, float)),
                    "size": _floats(np.asarray(self.dK, float) / np.asarray(self.NKFFT, float)),
                    "K": _floats(self.K), "dK": _floats(self.dK),
                    "max": float(np.max(np.abs(np.asarray(self.max, float)))),
                })
            except Exception:  # noqa: BLE001  (recording must never break the run)
                pass
            return orig(self, *a, **k)
        return divide

    RG.process = counting_process
    for c, orig in originals.items():
        c.divide = make_divide(orig)
    rec["note"] = "recorded"
    try:
        yield rec
    finally:
        RG.process = process
        for c, orig in originals.items():
            c.divide = orig
