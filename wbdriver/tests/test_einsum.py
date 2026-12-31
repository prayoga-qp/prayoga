# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""prayoga_wb.einsum: WannierBerri 26.x's rotations on numpy's einsum path - the same results as WannierBerri's own
cached_einsum (random rotations always; bcc Fe AHC and SHC with real Wannier90 files when PRAYOGA_WB_FE_W90 points
to WannierBerri's tests/data/Fe_Wannier90), reported, switchable, and left alone when the internals change."""
import importlib.util
import os

import numpy as np
import pytest

if importlib.util.find_spec("wannierberri") is None:
    pytest.skip("needs WannierBerri", allow_module_level=True)

from prayoga_wb import compat, einsum  # noqa: E402

wannierberri = compat._wb()          # imported the driver's way (no log files where the tests run); the shim applied
einsum.restore()                     # ... and taken off again at once: pytest imports every test module before running
#                                      any, and other test modules in this process may import wannierberri too - it
#                                      must stay unpatched there (applied per test below)
is26 = str(getattr(wannierberri, "__version__", "")).startswith("26.")
needs26 = pytest.mark.skipif(not is26, reason="the shim patches WannierBerri 26.x only")


@pytest.fixture(autouse=True)
def shim():
    """The shim applied for each test here (as in the driver), and removed after it."""
    einsum.apply()
    yield
    einsum.restore()

ROTATIONS = (                                                    # the contractions of the rotations (26.11)
    ("kba,kbc...,kcd->kad...", [(5, 7, 7), (5, 7, 7, 3), (5, 7, 7)]),
    ("kba,kbc...,kcd->kad...", [(4, 9, 9), (4, 9, 9, 3, 3), (4, 9, 9)]),
    ("kbchi,kba->kchia", [(6, 8, 8, 3, 3), (6, 8, 8)]),
    ("kcha,kcd->kadh", [(6, 8, 3, 8), (6, 8, 8)]),
    ("klms,kmna->klnas", [(3, 6, 6, 3), (3, 6, 6, 3)]),
)


def rel(a, b):
    a, b = np.asarray(a), np.asarray(b)
    return float(np.max(np.abs(a - b)) / max(np.max(np.abs(b)), 1e-300))


@pytest.fixture
def unpatched():
    """WannierBerri's own cached_einsum for the test, the shim again afterwards."""
    einsum.restore()
    yield
    einsum.apply()


@needs26
def test_applied_on_import_and_reported():
    st = einsum.state()
    assert st["mode"] == "numpy path" and st["patched_modules"] > 0, st
    import wannierberri.utility as U
    from wannierberri.data_K import data_K as D
    assert U.cached_einsum is einsum.cached_einsum and D.cached_einsum is einsum.cached_einsum
    s = compat.status()
    assert s["einsum"]["mode"] == "numpy path" and "threads" in s


@needs26
@pytest.mark.parametrize("subscripts,shapes", ROTATIONS)
def test_the_rotations_equal_wannierberris_own(subscripts, shapes):
    rng = np.random.default_rng(len(subscripts))
    ops = [rng.standard_normal(s) + 1j * rng.standard_normal(s) for s in shapes]
    ours = einsum.cached_einsum(subscripts, *ops)
    theirs = einsum.original()(subscripts, *ops)
    assert rel(ours, theirs) <= 1e-12
    assert rel(einsum.cached_einsum(subscripts, *ops), ours) == 0.0              # the cached path: the same


@needs26
def test_switched_off_by_the_environment(monkeypatch):
    einsum.restore()
    monkeypatch.setenv(einsum.ENV, "wannierberri")
    try:
        st = einsum.apply()
        assert st["mode"] == "WannierBerri default" and "PRAYOGA_WB_EINSUM" in st["reason"]
        import wannierberri.utility as U
        assert U.cached_einsum is not einsum.cached_einsum
    finally:
        monkeypatch.delenv(einsum.ENV)
        assert einsum.apply()["mode"] == "numpy path"


@needs26
def test_changed_internals_run_unpatched_and_say_so(monkeypatch):
    einsum.restore()
    import wannierberri.utility as U
    monkeypatch.delattr(U, "cached_einsum")
    st = einsum.apply()
    assert st["mode"] == "WannierBerri default" and "internals changed" in st["reason"]
    monkeypatch.undo()
    assert einsum.apply()["mode"] == "numpy path"


FE = os.environ.get("PRAYOGA_WB_FE_W90")
FE_FILES = ("Fe.chk", "Fe.eig", "Fe.mmn", "Fe.spn")
needs_fe = pytest.mark.skipif(not FE or any(not os.path.isfile(os.path.join(FE, f)) for f in FE_FILES),
                              reason="set PRAYOGA_WB_FE_W90 to WannierBerri's tests/data/Fe_Wannier90")


def _fe_runs(tmp_path):
    """bcc Fe (18 spinor functions): AHC and SHC (Qiao) on 6x6x6 x 2x2x2 with one refinement."""
    wb = compat._wb()
    tmp_path.mkdir(parents=True, exist_ok=True)
    system = compat.system_w90(FE, "Fe", ["mmn", "eig", "chk", "spn"], berry=True, spin=True, shc_qiao=True)
    E = np.linspace(17.0, 19.0, 41)
    out = {}
    for name, calc in (("AHC", wb.calculators.static.AHC(Efermi=E)),
                       ("SHC", wb.calculators.static.SHC(Efermi=E, degen_thresh=1e-3,
                                                         kwargs_formula={"spin_current_type": "qiao"}))):
        grid = wb.Grid(system, NKFFT=[6, 6, 6], NKdiv=[2, 2, 2])
        res = compat.run(system, grid, {name: calc}, fout_name=str(tmp_path / name.lower()), adpt_num_iter=1)
        out[name] = np.array(res.results[name].data)
    return out


@needs26
@needs_fe
def test_fe_ahc_and_shc_equal_unpatched(tmp_path):
    ours = _fe_runs(tmp_path / "ours")
    einsum.restore()
    try:
        theirs = _fe_runs(tmp_path / "theirs")
    finally:
        einsum.apply()
    for name in ("AHC", "SHC"):
        assert np.max(np.abs(theirs[name])) > 0
        assert rel(ours[name], theirs[name]) <= 1e-12, name
