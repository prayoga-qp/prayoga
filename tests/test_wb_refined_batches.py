# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""A refined WannierBerri run through the driver says which K-points (whole FFT batches) its adaptive refinement
divided - per iteration, with the contribution that chose them - and the record reaches the result's engine_info
(refined_batches). Unrefined runs record none. The numbers are not changed by recording (tests/test_wb_regression.py
compares them with the numbers recorded from the in-process engine)."""
import os
import time

import numpy as np
import pytest

import _paths

pytestmark = pytest.mark.skipif(not _paths.has("wannierberri"), reason="needs WannierBerri")


@pytest.fixture
def drv(tmp_path):
    from prayoga_properties.engines import wbclient as W
    d = W.Driver(log_path=str(tmp_path / "wb.log"), grace_s=10.0)
    yield d
    d.kill()


def _haldane_key(drv, tmp_path):
    from prayoga_properties.engines import wbclient as W
    from prayoga_properties.services.bloch import Kernel
    from prayoga_tb.textbook import haldane
    K = Kernel(haldane(t2=0.1, M=0.1))
    os.makedirs(tmp_path / "in", exist_ok=True)
    f = W.write_tb_inputs(K, str(tmp_path / "in"), mesh=None, spin=False)
    return drv.request("load", route="tb", tb=f["tb"], centres=f["centres"], spin=f["spin"])["key"]


def test_the_refined_batches_are_recorded(drv, tmp_path):
    key = _haldane_key(drv, tmp_path)
    E = [-1.0, -0.5, 0.0, 0.5]
    r = drv.request("static", key=key, name="AHC", nk=[24, 24, 1], efermi=E, kT=0.05, refine=3, degen=1e-4,
                    out=str(tmp_path / f"a{time.monotonic_ns()}.npy"))
    assert r["refined_record"] == "recorded"
    b = r["refined_batches"]
    assert b and {x["after_iteration"] for x in b} == {0, 1, 2}             # chosen after each of the 3 passes
    for x in b:
        assert x["max"] > 0 and len(x["shift"]) == 3 and len(x["size"]) == 3 and x["nkfft"] == r["memory"]["nkfft"]
        assert x["level"] <= x["after_iteration"]                          # a level-L point exists from pass L on
        assert all(0 <= s < 1 for s in x["shift"])
    u = drv.request("static", key=key, name="AHC", nk=[24, 24, 1], efermi=E, kT=0.0, refine=0, degen=1e-4,
                    out=str(tmp_path / f"b{time.monotonic_ns()}.npy"))
    assert u["refined_batches"] == [] and u["refined_record"] == "no refinement"


def test_the_record_reaches_engine_info(monkeypatch):
    import prayoga_properties as P
    from prayoga_properties import engines
    from prayoga_tb.textbook import haldane
    engines.status(refresh=True)
    inp = {"mesh": [24, 24, 1], "energies": {"min": -1, "max": 0.5, "n": 4}, "smearing": 0.05, "refine": True}
    r = P.run(haldane(t2=0.1, M=0.1), "geometric.ahc", inp, engine="wannierberri")
    ei = r["engine_info"]
    assert ei["refinement"] == 3 and ei["refined_record"] == "recorded" and ei["refined_batches"]
    assert max(np.max(x["max"]) for x in ei["refined_batches"]) > 0
    r0 = P.run(haldane(t2=0.1, M=0.1), "geometric.ahc", {**inp, "refine": False}, engine="wannierberri")
    assert "refined_batches" not in r0["engine_info"]
