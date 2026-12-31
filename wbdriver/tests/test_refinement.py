# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""prayoga_wb.refinement: the K-points WannierBerri's adaptive refinement divides are recorded (iteration, level, shift,
cell, FFT batch, the contribution that chose them), the run is unchanged, WannierBerri is restored afterwards, and
changed internals leave the run alone and say so."""
import importlib.util

import pytest

if importlib.util.find_spec("wannierberri") is None:
    pytest.skip("needs WannierBerri", allow_module_level=True)

from prayoga_wb import compat, einsum, refinement  # noqa: E402

wb = compat._wb()                              # imported the driver's way (no log files where the tests run) ...
einsum.restore()                               # ... without the einsum shim: pytest imports every test module first, and
#                                                other test modules in this pytest process may import wannierberri
#                                                too, and expect it unpatched
import wannierberri.run_grid as RG  # noqa: E402
import wannierberri.grid.Kpoint as KP  # noqa: E402


def test_inactive_records_nothing_and_patches_nothing():
    before = RG.process, {c: vars(c)["divide"] for c in refinement._classes(KP)}
    with refinement.recorder(False) as rec:
        assert RG.process is before[0]
    assert rec == {"batches": [], "note": "no refinement"}


def test_divided_points_are_recorded_and_wannierberri_restored():
    process = RG.process
    divides = {c: vars(c)["divide"] for c in refinement._classes(KP)}
    assert divides, "WannierBerri has no K-point class with divide()"

    class FakeK:
        refinement_level, K, dK, NKFFT, max = 1, [0.25, 0.5, 0.0], [0.5, 0.5, 1.0], [8, 8, 3], [3.0, -7.5]

    cls = next(iter(divides))
    with refinement.recorder(True) as rec:
        assert RG.process is not process
        orig = divides[cls]
        assert vars(cls)["divide"] is not orig
        try:
            cls.divide(FakeK(), None, None)     # the wrapper records, then calls WannierBerri's (which fails on FakeK)
        except Exception:  # noqa: BLE001
            pass
    assert RG.process is process and all(vars(c)["divide"] is f for c, f in divides.items())
    assert rec["note"] == "recorded"
    b = rec["batches"][0]
    assert b["level"] == 1 and b["after_iteration"] == -1 and b["max"] == 7.5 and b["nkfft"] == [8, 8, 3]
    assert b["shift"] == [0.25 / 8, 0.5 / 8, 0.0] and b["size"] == [0.5 / 8, 0.5 / 8, 1.0 / 3]


def test_restored_after_an_error():
    process = RG.process
    with pytest.raises(RuntimeError):
        with refinement.recorder(True):
            raise RuntimeError("run failed")
    assert RG.process is process


def test_changed_internals_leave_the_run_alone(monkeypatch):
    monkeypatch.delattr(RG, "process")
    with refinement.recorder(True) as rec:
        pass
    assert rec["batches"] == [] and rec["note"].startswith("not recorded")
