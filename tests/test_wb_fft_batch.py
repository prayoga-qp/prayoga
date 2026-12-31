# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""WannierBerri's FFT batch: pinned (wb_fft_batch), fixed for refined runs, recorded, exported; and w90 caches that
cannot be read are kept aside, not deleted.

Step 5, run A (25 Nov 2026): the EuMn2Bi2 O2 V4 AHC with adaptive refinement gave −57.111 S/cm with 16x16x6 batches
and −58.43 with 8x8x3, on WannierBerri 1.8 and 26.11 alike - WannierBerri refines whole shifted FFT batches, so a
refined result depends on the batch; an unrefined one does not. The batch had come from WannierBerri's own choice on
whatever recommended grid the system carried (the run's k-grid, or the R span of a cache without the saved grid) or
from the memory planner. Now: wb_fft_batch pins it (refused, never changed, when it does not divide the mesh, breaks
the symmetry or does not fit); a refined run without it takes WannierBerri's own choice and is refused rather than
moved when that does not fit; every result records the batch and its rule; recipe export writes it; a refined
comparison runs both sides on the same batch. And the 13 Nov cache without a saved grid was deleted and rebuilt: an
unreadable cache is now renamed <cache>.stale-<time> (one kept) and the result says so.

Since step 6 (the in-process engine removed) everything here runs through prayoga-wb; the planner's and the cache's
own rules are tested in wbdriver/tests/test_wbdriver_engine.py.
"""

import numpy as np
import pytest

import _paths  # noqa: F401

HAS_WB = _paths.has("wannierberri")
needs_wb = pytest.mark.skipif(not HAS_WB, reason="needs WannierBerri (pip install ./wbdriver)")
SUPER = [[3, 0, 0], [0, 3, 0], [0, 0, 1]]


def test_the_input_checks_three_counts_or_none():
    from prayoga_properties.geometric.wb_inputs import FftBatch
    f = FftBatch()
    assert f.check(None, "wb_fft_batch") is None and f.check([], "wb_fft_batch") is None
    assert f.check([16, 16, 6], "wb_fft_batch") == [16, 16, 6]
    for bad in ([1.5, 2, 3], [2, 2], [0, 1, 1]):
        with pytest.raises(ValueError, match="wb_fft_batch"):
            f.check(bad, "wb_fft_batch")


@pytest.fixture
def fresh_driver():
    """The driver reads PRAYOGA_WB_MEMORY_GB from its environment when it starts: a new one for each setting."""
    from prayoga_properties.engines import wbclient
    wbclient.shutdown()
    yield
    wbclient.shutdown()


@needs_wb
def test_the_batch_rules_end_to_end(monkeypatch, fresh_driver):
    """Refined: WannierBerri's own batch, refused (not moved) when it does not fit; pinned: exactly that batch, or
    refused when it does not divide the mesh or does not fit. (The planner's own rules, with the numbers:
    wbdriver/tests/test_wbdriver_engine.py.)"""
    import prayoga_properties as P
    from prayoga_properties.engines import wannierberri as wbe
    from prayoga_properties.engines import wbclient
    from prayoga_tb import textbook as T
    m = T.haldane(t2=0.3, M=0.2).supercell(SUPER)
    base = {"mesh": [12, 12, 1], "energies": {"min": -1, "max": 1, "n": 5}, "smearing": 0.02}
    monkeypatch.setenv("PRAYOGA_WB_MEMORY_GB", "1000")
    own = P.run(m, "geometric.ahc", {**base, "refine": True, "refine_levels": 2}, engine="wannierberri")
    mem = own["engine_info"]["memory"]
    assert mem["batch_rule"].startswith("WannierBerri's own") and mem["mesh"] == [12, 12, 1]
    assert mem["recommended_from"] in ("the run's k-grid", "the span of the R vectors")
    pinned = P.run(m, "geometric.ahc", {**base, "refine": True, "refine_levels": 2, "wb_fft_batch": [4, 4, 1]},
                   engine="wannierberri")["engine_info"]["memory"]
    assert pinned["batch"] == [4, 4, 1] and pinned["batches"] == [3, 3, 1] and pinned["batch_rule"] == "wb_fft_batch (pinned)"
    with pytest.raises(ValueError, match="does not divide"):
        P.run(m, "geometric.ahc", {**base, "refine": True, "wb_fft_batch": [5, 5, 1]}, engine="wannierberri")
    wbclient.shutdown()
    monkeypatch.setenv("PRAYOGA_WB_MEMORY_GB", "1e-9")
    with pytest.raises(wbe.NotEnoughMemory, match="not changed to fit"):
        P.run(m, "geometric.ahc", {**base, "refine": True, "refine_levels": 2}, engine="wannierberri")
    with pytest.raises(wbe.NotEnoughMemory, match="wb_fft_batch"):          # a pinned batch is never changed either
        P.run(m, "geometric.ahc", {**base, "refine": False, "wb_fft_batch": mem["batch"]}, engine="wannierberri")


@pytest.fixture
def backend(fresh_driver):
    """The driver (the only backend since step 6), started afresh with this test's PRAYOGA_WB_MEMORY_GB."""
    yield "driver"


@needs_wb
def test_the_batch_is_recorded_pinned_and_exported(backend, monkeypatch):
    import prayoga_properties as P
    from prayoga_properties import recipe as R
    from prayoga_tb import textbook as T
    monkeypatch.setenv("PRAYOGA_WB_MEMORY_GB", "1000")
    m = T.haldane(t2=0.3, M=0.2).supercell(SUPER)
    base = {"mesh": [8, 8, 1], "energies": {"min": -1, "max": 1, "n": 5}, "smearing": 0.02}
    # unrefined: any pinned batch gives the same result (to rounding)
    u1 = P.run(m, "geometric.ahc", {**base, "refine": False, "wb_fft_batch": [2, 2, 1]}, engine="wannierberri")
    u2 = P.run(m, "geometric.ahc", {**base, "refine": False, "wb_fft_batch": [8, 8, 1]}, engine="wannierberri")
    assert u1["engine_info"]["memory"]["batch"] == [2, 2, 1] and u2["engine_info"]["memory"]["batch"] == [8, 8, 1]
    assert np.allclose(u1["data"]["sigma"], u2["data"]["sigma"], rtol=0, atol=1e-6 * np.abs(u2["data"]["sigma"]).max())
    # refined, pinned: recorded with its rule, kept in the inputs; refined, not pinned: WannierBerri's own, exported
    r = P.run(m, "geometric.ahc", {**base, "refine": True, "refine_levels": 1, "wb_fft_batch": [4, 4, 1]},
              engine="wannierberri")
    mem = r["engine_info"]["memory"]
    assert mem["batch"] == [4, 4, 1] and mem["batch_rule"] == "wb_fft_batch (pinned)" and r["inputs"]["wb_fft_batch"] == [4, 4, 1]
    own = P.run(m, "geometric.ahc", {**base, "refine": True, "refine_levels": 1}, engine="wannierberri")
    assert own["inputs"]["wb_fft_batch"] is None and own["engine_info"]["memory"]["batch_rule"].startswith("WannierBerri's own")
    rec = R.export_recipe([own, u1], source={"project": "current"})
    assert rec["calculations"][0]["inputs"]["wb_fft_batch"] == own["engine_info"]["memory"]["batch"]
    assert rec["calculations"][1]["inputs"].get("wb_fft_batch") == [2, 2, 1]                   # as asked
    again = P.run(m, "geometric.ahc", rec["calculations"][0]["inputs"], engine="wannierberri")  # the recipe reproduces it
    assert np.array_equal(again["data"]["sigma"], own["data"]["sigma"])
    # the native engine does not take the input
    n = P.run(m, "geometric.ahc", {**base, "refine": False}, engine="native")
    assert "wb_fft_batch" not in n["inputs"]


@needs_wb
def test_a_refined_comparison_records_its_batch(backend, monkeypatch):
    import prayoga_properties as P
    from prayoga_tb import textbook as T
    monkeypatch.setenv("PRAYOGA_WB_MEMORY_GB", "1000")
    m = T.haldane(t2=0.3, M=0.2).supercell(SUPER)
    r = P.run(m, "geometric.ahc", {"mesh": [8, 8, 1], "energies": {"min": -1, "max": 1, "n": 5}, "smearing": 0.02,
                                   "refine": True, "refine_levels": 1, "wb_fft_batch": [4, 4, 1],
                                   "wb_compare": "native"}, engine="wannierberri")
    assert r["engine_info"]["compare"]["batch"] == [4, 4, 1]
