# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""WannierBerri runs exactly the k-mesh asked, or refuses: never another one.

WannierBerri's own grid choice (autoNK) rounds a mesh to whole FFT batches of at least its recommended grid (the span
of the R vectors, or a w90 cache's prayoga_nkfft_recommended.json): the EuMn2Bi2 O0 model's 6x6x3 became one 13x13x5
batch, a 7x7x1 mesh of a 3x3 supercell 8x8x1. The engines took that choice whenever its batch fitted the memory budget,
which on Windows (no /proc/meminfo: budget unknown) was always; native ran the asked mesh, so the comparison failed
(Windows, 25 Nov 2026). Now only batches that divide the mesh are used, a grid on another mesh is refused before it
runs, the comparisons record both meshes, and the budget is read on Windows and macOS too.
"""
import os

import numpy as np
import pytest

import _paths  # noqa: F401

HAS_WB = _paths.has("wannierberri")
needs_wb = pytest.mark.skipif(not HAS_WB, reason="needs WannierBerri (pip install ./wbdriver)")

SUPER = [[3, 0, 0], [0, 3, 0], [0, 0, 1]]
MESHES = [[2, 2, 1], [7, 7, 1], [5, 3, 1]]       # below the recommended 3x3x1; rounded to 8x8x1; uneven


@pytest.fixture
def backend():
    """The driver (the only backend since step 6), started afresh with this test's PRAYOGA_WB_MEMORY_GB."""
    from prayoga_properties.engines import wbclient
    wbclient.shutdown()
    yield "driver"
    wbclient.shutdown()


@needs_wb
@pytest.mark.parametrize("budget", ["1e6", None], ids=["no-limit", "machine"])
@pytest.mark.parametrize("calc", ["geometric.ahc", "geometric.shc"])
def test_the_recorded_mesh_is_the_asked_one(backend, calc, budget, monkeypatch):
    """End to end: requested mesh = mesh in the result = mesh of the memory plan = both meshes of the comparison,
    and WannierBerri equals native there; with no memory limit (as Windows had) and with the machine's."""
    import prayoga_properties as P
    from prayoga_tb import textbook as T
    import test_properties_wannierberri as W
    if budget:
        monkeypatch.setenv("PRAYOGA_WB_MEMORY_GB", budget)
    m = (T.haldane(t2=0.3, M=0.2) if calc == "geometric.ahc" else W._spinor_model_with_offsite_spin()).supercell(SUPER)
    for mesh in MESHES:
        r = P.run(m, calc, {"mesh": mesh, "energies": {"min": -1, "max": 1, "n": 5}, "smearing": 0, "refine": False,
                            "wb_compare": "native"}, engine="wannierberri")
        i, nk = r["engine_info"], [int(v) for v in r["data"]["nk"]]
        assert nk == mesh and i["memory"]["mesh"] == mesh
        c = i["compare"]
        assert c["same_mesh"] and c["mesh"] == mesh and c["mesh_other"] == mesh
        scale = max(1.0, float(np.abs(r["data"]["sigma"]).max()))
        assert c["max_abs_diff"] < 1e-6 * scale, (mesh, c)
        assert any("on the same " + "×".join(map(str, mesh)) + " mesh" in str(v) for v in r["summary"])


@needs_wb
def test_a_recommended_fft_file_does_not_change_the_mesh(tmp_path, backend, monkeypatch):
    """A w90 cache keeps WannierBerri's recommended grid in prayoga_nkfft_recommended.json; one larger than the mesh
    (9x9x1 for a 4x4x1 mesh: WannierBerri alone would run 9x9x1) still gives the asked mesh and the same numbers as the
    model's own tb route. The cache: tests/fixtures/wb_regression/haldane_w90_cache (Haldane t2 0.1, M 0.1), its
    recommended grid rewritten."""
    import json
    import shutil
    from prayoga_properties.engines import wbremote
    from prayoga_properties.services.bloch import Kernel
    from prayoga_tb import textbook
    monkeypatch.setenv("PRAYOGA_WB_MEMORY_GB", "1e6")
    cache = str(tmp_path / "c")
    shutil.copytree(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "wb_regression",
                                 "haldane_w90_cache"), cache)
    with open(os.path.join(cache, "prayoga_nkfft_recommended.json"), "w") as fh:
        json.dump([9, 9, 1], fh)
    E = np.linspace(-1, 1, 5)
    K = Kernel(textbook.haldane(t2=0.1, M=0.1))
    with wbremote.session(K) as s:
        plain, mesh_plain, _ = s.ahc([4, 4, 1], E)
    with wbremote.session(K, route="w90", w90={"cache": cache, "seed": "toy", "efermi": 0.0},
                          matrices=["Ham", "AA"]) as s:
        assert s.cached
        got, mesh, _ = s.ahc([4, 4, 1], E)
        assert s.memory["recommended"] == [9, 9, 1] and s.memory["mesh"] == [4, 4, 1]
    assert tuple(mesh) == tuple(mesh_plain) == (4, 4, 1)
    assert np.allclose(got, plain, rtol=0, atol=1e-9 * np.abs(plain).max())
