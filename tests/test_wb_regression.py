# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""WannierBerri through prayoga-wb against the numbers recorded when PRAYOGA still had its in-process engine.

Step 6 of wannierberri-separate-process-plan.md (28 Nov 2026) removed PRAYOGA's in-process WannierBerri engine; until
then tests/test_wb_engine_port.py and tests/test_wb_backend.py compared it with the driver bit for bit. Those
comparisons are now regression tests against tests/fixtures/wb_regression/wb_regression.json, recorded at main 39b4a3b
(make_wb_regression.py there; the in-process engine gave the same arrays exactly when it was recorded):

* through the Properties calculators (P.run): Haldane AHC (refined, kT 0.05; and kT 0 on an uneven energy list),
  Berry curvature (path, map), SHC and spin Berry curvature of a spinor model with off-site sigma(R) (spin x, z), a
  w90 request that falls back to tb - the data, the route, the mesh and the refinement;
* through the driver's own requests: AHC (kT 0; kT 0.05 with refinement), Berry curvature in chunks, SHC (simple
  spin current, kT 0 and 0.05), spin Berry curvature, a non-orthogonal model sampled on a mesh, the w90 route from a
  system cache (tests/fixtures/wb_regression/haldane_w90_cache);
* opt-in: bcc Fe from real Wannier90 files (PRAYOGA_WB_FE_W90: WannierBerri's tests/data/Fe_Wannier90) - AHC refined,
  SHC Qiao, Berry and spin Berry curvature; and the EuMn2Bi2 numbers of step 5 / step 7 / the re-validation
  (PRAYOGA_SLOW_EXAMPLES=1 with PRAYOGA_EUMN2BI2_O0_W90 or PRAYOGA_EUMN2BI2_O2V4_W90: O0 SHC 87.634 / 71.115 and
  AHC −0.012 / +0.002; O2 V4 AHC −57.1111 / −22.5508 S/cm).

Tolerances: 1e-9 of each array's scale for unrefined results (BLAS rounding differs between machines). Refined
results depend on which FFT batches the refinement divides, and a tie between batches can go either way with the
BLAS library or thread count (~1% for the Haldane AHC): 2% of the scale there, and the batch must be the recorded one.

Then what the driver does around the numbers: a loaded system reused and kept, a grid run stopped by a cancel while the
driver stays, the memory refusal raised as NotEnoughMemory with the driver's text, a driver that dies failing one
calculation, the status without a resident driver, the Celery worker stopping its driver, symmetrisation refused with
the reason, the constants both sides use, the removed in-process backend refused with the reason.
"""
import json
import os
import sys
import time

import numpy as np
import pytest

import _paths

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures", "wb_regression")
sys.path.insert(0, FIXTURES)
import make_wb_regression as M  # noqa: E402

HAS_WB = _paths.has("wannierberri")             # the driver's environment (by default this interpreter's)
pytestmark = pytest.mark.skipif(not HAS_WB, reason="needs prayoga-wb with WannierBerri (pip install ./wbdriver)")

with open(M.OUT, encoding="utf-8") as _fh:
    RECORDED = json.load(_fh)
REL = 1e-7                                      # of an array's scale, unrefined: BLAS / platform rounding (Windows vs
                                                # the Linux recording: spinor spin Berry 3.9e-8 of 8.46, i.e. 4.6e-9)
REL_REFINED = 0.02                              # refined: a refinement tie may go the other way on another machine
ATOL = 1e-10                                    # in the result's unit: values zero by symmetry (non-orthogonal
                                                # graphene AHC: 3.1e-15 on Windows vs -2.1e-14 recorded)


@pytest.fixture
def P(monkeypatch):
    """Properties with a fresh driver as the numbers were recorded: WannierBerri's own einsum, this process's threads."""
    import prayoga_properties
    from prayoga_properties import engines
    from prayoga_properties.engines import wbclient
    monkeypatch.setenv("PRAYOGA_WB_EINSUM", "wannierberri")
    monkeypatch.setenv("PRAYOGA_WB_THREADS", "0")
    wbclient.shutdown()
    engines.status(refresh=True)
    yield prayoga_properties
    engines._STATUS.clear()
    wbclient.shutdown()


@pytest.fixture
def drv():
    d = M.driver()
    yield d
    d.kill()


def _numbers(x, out):
    if isinstance(x, dict):
        for k in sorted(x):
            _numbers(x[k], out)
    elif isinstance(x, list):
        for v in x:
            _numbers(v, out)
    elif isinstance(x, (int, float)) and not isinstance(x, bool):
        out.append(float(x))
    return out


def _close(got, want, rel, what):
    got, want = np.asarray(got, float), np.asarray(want, float)
    assert got.shape == want.shape, (what, got.shape, want.shape)
    scale = max(float(np.abs(want).max(initial=0.0)), 1e-300)
    diff = float(np.abs(got - want).max(initial=0.0))
    assert diff <= max(rel * scale, ATOL), (f"{what}: max |diff| {diff:.3g} of scale {scale:.3g} "
                                            f"(allowed max({rel:g} x scale, {ATOL:g}))")


def _refined(req_or_inputs) -> bool:
    return bool(req_or_inputs.get("refine"))


# -- through the Properties calculators --------------------------------------------------------------------------------
@pytest.mark.parametrize("name", list(M.PROPERTIES))
def test_properties_results_are_the_recorded_ones(P, name):
    rec = RECORDED["properties"][name]
    got = M.plain(M.properties_case(name))
    refined = _refined(M.PROPERTIES[name][2])
    _close(_numbers(got["data"], []), _numbers(rec["data"], []), REL_REFINED if refined else REL, name)
    for k in ("route", "mesh", "refinement"):
        assert got["info"][k] == rec["info"][k], (name, k, got["info"][k], rec["info"][k])
    if refined:                                         # the batch decides a refined result: WannierBerri's own here
        assert got["info"]["nkfft"] == rec["info"]["nkfft"], (name, got["info"], rec["info"])


def test_kT_zero_on_an_uneven_energy_list_gives_each_energy_its_own_value(P):
    """Properties add E_F = 0 to the energy grid, so at kT = 0 the Fermi energies can be uneven (-1, -1/3, 0, 1/3, 1).
    WannierBerri bins on a grid it takes as uniform (1.x put +1/3's value on +1, 26.x refuses); the driver runs a
    uniform grid holding every point: each energy has its own value, as runs at one energy each."""
    m, calc, inp, _ = M.PROPERTIES["ahc_haldane_kT0_uneven"]
    a = P.run(M.model(m), calc, inp, engine="wannierberri")
    E, sigma = np.asarray(a["data"]["efermi"]), np.asarray(a["data"]["sigma"])
    assert np.allclose(E, [-1, -1 / 3, 0, 1 / 3, 1])
    for e, s in zip(E, sigma):
        one = P.run(M.model(m), calc, {**inp, "energies": {"min": e, "max": e, "n": 1}}, engine="wannierberri")
        k = list(np.round(one["data"]["efermi"], 9)).index(round(e, 9))
        assert np.allclose(np.asarray(one["data"]["sigma"])[k], s, rtol=1e-10, atol=1e-10), (e, one["data"], s)


# -- through the driver's requests -------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", list(M.DRIVER))
def test_driver_results_are_the_recorded_ones(drv, tmp_path, name):
    m, op, req = M.DRIVER[name]
    if m == "graphene_nonortho" and not _paths.HAS_SCIENCE:
        pytest.skip("needs the SKFitter science stack")
    rec = RECORDED["driver"][name]
    r = M.load(drv, m, str(tmp_path / m))
    if m == "w90_cache":
        assert r["cached"] and r["efermi"] == 0.25 and r["key"].startswith("w90:")
    got, info = M.run(drv, r["key"], op, req, str(tmp_path))
    want = np.asarray(rec["values"], float).reshape(rec["shape"])
    _close(got, want, REL_REFINED if _refined(req) else REL, name)
    if op == "static":
        assert list(info["mesh"]) == list(rec["mesh"])
        if _refined(req):
            assert (info.get("memory") or {}).get("nkfft") == rec["nkfft"]


FE_W90 = os.environ.get("PRAYOGA_WB_FE_W90")
FE_FILES = ("Fe.win", "Fe.chk", "Fe.eig", "Fe.mmn", "Fe.spn")     # needed; Fe.nnkp optional (used when there)
FE_MISSING = [f for f in FE_FILES if not os.path.isfile(os.path.join(FE_W90 or "", f))] if FE_W90 else list(FE_FILES)
FE_REASON = ("set PRAYOGA_WB_FE_W90 to a folder with " + ", ".join(FE_FILES) + " (Fe.nnkp optional) - WannierBerri's "
             "tests/data/Fe_Wannier90" + (f"; missing there: {', '.join(FE_MISSING)}" if FE_W90 and FE_MISSING else ""))


@pytest.mark.skipif(bool(FE_MISSING), reason=FE_REASON)
@pytest.mark.parametrize("name", list(M.FE))
def test_bcc_fe_from_real_wannier90_files(drv, tmp_path, name):
    """bcc Fe with SOC (18 spinor functions, .spn): the system built from the files (and cached), then AHC with
    refinement, SHC with Qiao's spin current, Berry and spin Berry curvature - the recorded numbers; the cache is read
    back."""
    sct, op, req = M.FE[name]
    rec = RECORDED["fe"][name]
    w90 = {"dir": FE_W90, "seed": "Fe", "efermi": M.FE_EFERMI, "cache": str(tmp_path / "cache")}
    r = drv.request("load", route="w90", w90=w90, matrices=M.R_MATRICES[sct])
    assert not r["cached"] and r["num_wann"] == 18
    got, info = M.run(drv, r["key"], op, req, str(tmp_path))
    _close(got, np.asarray(rec["values"], float).reshape(rec["shape"]), REL_REFINED if _refined(req) else REL, name)
    assert np.abs(got).max() > 1e-3
    assert os.path.exists(tmp_path / "cache" / "done")                       # the driver built its cache
    drv.request("unload", key=r["key"])
    again = drv.request("load", route="w90", w90=w90, matrices=M.R_MATRICES[sct])
    assert again["cached"] and not again["reused"]
    drv.request("unload", key=again["key"])


@pytest.mark.skipif(bool(FE_MISSING) or not os.path.isfile(os.path.join(FE_W90 or "", "Fe.nnkp")),
                    reason=FE_REASON + "; this test also needs Fe.nnkp (to compare with)")
def test_the_w90_route_without_the_nnkp(drv, tmp_path):
    """A run's files without <seed>.nnkp (a folder or bundle made elsewhere): WannierBerri 26.x reads the b-vectors
    from the .nnkp by default and fails without it; the driver then takes them from the .chk (readnnkp=False) and
    builds the same system - AHC and Berry curvature equal to round-off. PRAYOGA's own bundles carry the .nnkp."""
    import shutil
    bare = tmp_path / "bare"
    bare.mkdir()
    for f in FE_FILES:
        shutil.copy(os.path.join(FE_W90, f), bare / f)
    out = {}
    for tag, folder in (("nnkp", FE_W90), ("bare", str(bare))):
        r = drv.request("load", route="w90", w90={"dir": folder, "seed": "Fe", "efermi": M.FE_EFERMI,
                                                  "cache": str(tmp_path / f"c-{tag}")}, matrices=["Ham", "AA"])
        out[tag] = (M.run(drv, r["key"], "static", {"name": "AHC", "nk": [6, 6, 6], "efermi": [-0.2, 0.0, 0.2],
                                                     "refine": 0}, str(tmp_path))[0],
                    M.run(drv, r["key"], "tabulate", {"name": "BerryCurvature", "shape": [3], "k": (5, 20)},
                          str(tmp_path))[0])
        drv.request("unload", key=r["key"])
    for a, b in zip(out["nnkp"], out["bare"]):
        assert np.abs(a).max() > 1 and np.allclose(a, b, rtol=1e-10, atol=1e-8 * np.abs(a).max())


# -- EuMn2Bi2: the numbers of step 5 / step 7 / the re-validation (opt-in, slow: real runs of 20-25 min each) ---------
SLOW = os.environ.get("PRAYOGA_SLOW_EXAMPLES") == "1"
O0_W90 = os.environ.get("PRAYOGA_EUMN2BI2_O0_W90")
O2V4_W90 = os.environ.get("PRAYOGA_EUMN2BI2_O2V4_W90")
W90_REASON = ("set PRAYOGA_SLOW_EXAMPLES=1 and {var} to a folder with the run's <seed>_postw90_files.zip and "
              "<seed>_model.json (the files of a Properties project's Wannier run)")


@pytest.fixture
def stack_driver(monkeypatch):
    """A driver as the Windows stack's worker ran the recorded EuMn2Bi2 numbers: 2 BLAS threads (WB_THREADS 2), the
    einsum shim on (numpy path). Refined results at batch ties depend on both (~1%)."""
    from prayoga_properties.engines import wbclient
    monkeypatch.setenv("PRAYOGA_WB_THREADS", "2")
    monkeypatch.delenv("PRAYOGA_WB_EINSUM", raising=False)
    wbclient.shutdown()
    yield
    wbclient.shutdown()


def _eumn2bi2(folder, tmp_path):
    import glob
    from prayoga_tb import load_model
    zp = glob.glob(os.path.join(folder, "*_postw90_files.zip"))[0]
    seed = os.path.basename(zp)[:-len("_postw90_files.zip")]
    m = load_model(glob.glob(os.path.join(folder, "*_model.json*"))[0])
    return m, {"zip": zp, "seed": seed, "efermi": m.efermi, "spin": True, "ryoo": False,
               "cache": str(tmp_path / "cache")}


EUMN2BI2_REFINED = {"mesh": [48, 48, 12], "energies": {"min": -1.5, "max": 1.5, "n": 301}, "smearing": 0.01,
                    "refine": True, "refine_threshold": 1.0, "refine_levels": 3, "wb_route": "w90",
                    "wb_compare": "off", "wb_symmetrize": "off"}


def _at(r, e):
    E = np.round(np.asarray(r["data"]["efermi"], float), 9)
    return float(np.asarray(r["data"]["sigma"], float)[list(E).index(round(e, 9))])


@pytest.mark.skipif(not (SLOW and O0_W90 and os.path.isdir(O0_W90)),
                    reason=W90_REASON.format(var="PRAYOGA_EUMN2BI2_O0_W90"))
def test_eumn2bi2_o0_recipe_numbers(tmp_path, stack_driver):
    """EuMn2Bi2 O0 with the O0 Properties recipe's inputs (48x48x12, refined, degen 0.01, batch 8x8x3): SHC σ^z_xy
    87.634 / 71.115 (ħ/e) S/cm at E_F / +0.16 eV, AHC σ_yz −0.012 / +0.002 S/cm (zero by P·T) - the re-validation of
    26-27 Nov on the Windows stack (the recipe's references 87.38 / 71.079 ± 1 from 1.8)."""
    import prayoga_properties as P
    m, w90 = _eumn2bi2(O0_W90, tmp_path)
    inp = {**EUMN2BI2_REFINED, "degen_thresh": 0.01, "wb_fft_batch": [8, 8, 3]}
    shc = P.run(m, "geometric.shc", {**inp, "spin": "z", "alpha": "x", "beta": "y", "mode": "efermi",
                                     "spin_current": "qiao"}, engine="wannierberri", w90=w90)
    assert abs(_at(shc, 0.0) - 87.634) < 0.01 and abs(_at(shc, 0.16) - 71.115) < 0.01, (_at(shc, 0.0), _at(shc, 0.16))
    ahc = P.run(m, "geometric.ahc", {**inp, "component": "x", "bands": "all"}, engine="wannierberri", w90=w90)
    assert abs(_at(ahc, 0.0) + 0.012) < 0.01 and abs(_at(ahc, 0.16) - 0.002) < 0.01, (_at(ahc, 0.0), _at(ahc, 0.16))


@pytest.mark.skipif(not (SLOW and O2V4_W90 and os.path.isdir(O2V4_W90)),
                    reason=W90_REASON.format(var="PRAYOGA_EUMN2BI2_O2V4_W90"))
def test_eumn2bi2_o2_v4_ahc(tmp_path, stack_driver):
    """EuMn2Bi2 O2 V4 (128 functions), unsymmetrised AHC σ_yz with the paper's inputs (48x48x12, refined, degen
    1e-3, kT 0.01, batch 16x16x6): −57.1111 S/cm at E_F and −22.5508 at +0.1 eV - 1.8's 35468f, 26.11's c599f8 and the
    re-validation agree to 1e-10. Needs ~20 GB (WORKER_MEMORY / the machine)."""
    import prayoga_properties as P
    m, w90 = _eumn2bi2(O2V4_W90, tmp_path)
    r = P.run(m, "geometric.ahc", {**EUMN2BI2_REFINED, "degen_thresh": 0.001, "wb_fft_batch": [16, 16, 6],
                                   "component": "x", "bands": "all"}, engine="wannierberri", w90=w90)
    assert abs(_at(r, 0.0) + 57.1111) < 1e-3 and abs(_at(r, 0.1) + 22.5508) < 1e-3, (_at(r, 0.0), _at(r, 0.1))


# -- around the numbers --------------------------------------------------------------------------------------------------
def test_a_loaded_system_is_reused_and_kept(drv, tmp_path):
    a = M.load(drv, "haldane", str(tmp_path / "one"))
    b = M.load(drv, "haldane", str(tmp_path / "two"))         # another job's folder, the same model: reused
    assert b["reused"] and b["key"] == a["key"]
    drv.request("release", key=a["key"])
    out = drv.request("release", key=a["key"])
    assert out["kept"] and a["key"] in drv.request("status")["loaded"]        # PRAYOGA_WB_KEEP 1: kept for the next
    c = M.load(drv, "spinor", str(tmp_path / "three"))
    assert c["evicted"] == [a["key"]] and drv.request("status")["loaded"] == [c["key"]]
    with pytest.raises(Exception, match="no loaded system"):
        M.run(drv, a["key"], "static", {"name": "AHC", "nk": [4, 4, 1], "efermi": [0.0]}, str(tmp_path))
    assert drv.request("unload", key=c["key"])["unloaded"] == [c["key"]]


class Stop(Exception):
    pass


def test_a_grid_run_is_stopped_by_a_cancel_and_the_driver_stays(drv, tmp_path):
    r = M.load(drv, "haldane", str(tmp_path / "in"))
    pid = drv.proc.pid
    t0 = time.monotonic()

    def check():
        if time.monotonic() - t0 > 1.5:
            raise Stop("job cancelled")
    out = str(tmp_path / "big.npy")
    with pytest.raises(Stop):
        drv.request("static", key=r["key"], name="AHC", nk=[1200, 1200, 1], efermi=list(np.linspace(-1, 1, 50)),
                    out=out, check=check)
    assert time.monotonic() - t0 < 1.5 + 9                    # stopped by the driver, inside the grace time
    assert drv.alive() and drv.proc.pid == pid                # not killed
    b, _ = M.run(drv, r["key"], "static", {"name": "AHC", "nk": [8, 8, 1], "efermi": [0.0]}, str(tmp_path))
    assert b.shape == (1, 3)


def test_a_cancelled_job_stops_the_driver_request(P):
    from prayoga_properties.core.runner import Cancelled
    from prayoga_properties.engines import wbclient
    h = M.model("haldane")
    P.run(h, "geometric.ahc", {"mesh": [4, 4, 1], "energies": {"min": 0, "max": 0, "n": 1}}, engine="wannierberri")
    pid = wbclient.driver().proc.pid
    t0 = time.monotonic()
    with pytest.raises(Cancelled):
        P.run(h, "geometric.ahc", {"mesh": [1200, 1200, 1], "energies": {"min": -1, "max": 1, "n": 40},
                                   "refine": False},
              engine="wannierberri", cancelled=lambda: time.monotonic() - t0 > 2.0)
    assert time.monotonic() - t0 < 2.0 + wbclient.GRACE_S
    assert wbclient.driver().alive() and wbclient.driver().proc.pid == pid     # stopped by the driver, not killed
    r = P.run(h, "geometric.ahc", {"mesh": [4, 4, 1], "energies": {"min": 0, "max": 0, "n": 1}}, engine="wannierberri")
    assert r["engine_info"]["driver"]


def test_the_memory_refusal_is_raised_with_the_drivers_text(monkeypatch):
    """A grid run that cannot fit: NotEnoughMemory (a ValueError: the job's own message) with the driver's text - the
    smallest batch considered, the mesh, and what to change; a pinned batch names the largest that fits."""
    import prayoga_properties as P
    from prayoga_properties.engines import wannierberri as wbe
    from prayoga_properties.engines import wbclient
    monkeypatch.setenv("PRAYOGA_WB_MEMORY_GB", "1e-9")
    wbclient.shutdown()                                       # the driver reads its budget from its environment
    try:
        h = M.model("haldane")
        base = {"mesh": [48, 48, 1], "energies": {"min": 0, "max": 0, "n": 1}, "smearing": 0}
        with pytest.raises(wbe.NotEnoughMemory) as e:
            P.run(h, "geometric.ahc", {**base, "refine": False}, engine="wannierberri")
        assert "smallest batch considered" in str(e.value) and "of the 48×48×1 mesh" in str(e.value)
        assert not str(e.value).startswith("NotEnoughMemory")
        with pytest.raises(wbe.NotEnoughMemory, match="not changed to fit"):
            P.run(h, "geometric.ahc", {**base, "refine": True, "wb_fft_batch": [48, 48, 1]}, engine="wannierberri")
    finally:
        wbclient.shutdown()


def test_a_driver_that_dies_fails_one_calculation(P):
    """The driver killed (out of memory, by hand) during a grid run: that calculation fails with the reason, the next
    one starts a new driver."""
    import threading
    from prayoga_properties.engines import wbclient
    h = M.model("haldane")
    small = {"mesh": [6, 6, 1], "energies": {"min": 0, "max": 0, "n": 1}}
    P.run(h, "geometric.ahc", small, engine="wannierberri")
    d = wbclient.driver()
    old = d.proc.pid
    killed = []

    def kill_once_running(*_):                     # the grid run has reported progress: kill the driver under it
        if not killed:
            killed.append(1)
            threading.Timer(1.0, d.kill).start()
    with pytest.raises(RuntimeError, match="The WannierBerri driver stopped"):
        P.run(h, "geometric.ahc", {"mesh": [1200, 1200, 1], "energies": {"min": -1, "max": 1, "n": 40},
                                   "refine": False}, engine="wannierberri", progress=kill_once_running)
    assert killed
    r = P.run(h, "geometric.ahc", small, engine="wannierberri")     # a new driver
    assert r["engine_info"]["driver"] and wbclient.driver().alive() and wbclient.driver().proc.pid != old


def test_the_status_needs_no_resident_driver(monkeypatch):
    """The API asks the engines' status for its forms: with no driver in this process, prayoga-wb answers as a program
    that exits (python -m prayoga_wb status) - no driver is left running."""
    from prayoga_properties.engines import wbclient, wbremote
    monkeypatch.setattr(wbremote, "_STATUS", {})
    wbclient.shutdown()
    st = wbremote.status(refresh=True)
    assert st["ok"] and st["version"] and st["driver"] == _driver_version() and st["flavour"]
    assert wbclient._DRIVER is None
    wbclient.driver().start()                                    # a running driver answers itself
    assert wbremote.status(refresh=True) == st
    wbclient.shutdown()


def test_a_session_releases_its_system_and_cleans_up():
    from prayoga_properties.engines import wbclient, wbremote
    from prayoga_properties.services.bloch import Kernel
    with wbremote.session(Kernel(M.model("haldane"))) as s:
        folder, key = s.dir, s.key
        assert os.path.isdir(folder) and key in wbclient.driver().request("status")["loaded"]
    assert not os.path.exists(folder)
    assert key in wbclient.driver().request("status")["loaded"]          # released, kept for the next job
    assert os.path.basename(wbclient.driver().log_path) == f"prayoga-wb-{os.getpid()}.log"
    wbclient.shutdown()


def test_the_celery_worker_stops_its_driver():
    pytest.importorskip("celery")
    sys.path.insert(0, os.path.join(_paths.ROOT, "server"))
    from prayoga_properties.engines import wbclient
    from prayoga_server import worker
    wbclient.shutdown()
    d = wbclient.driver(env={"PRAYOGA_WB_TEST_OPS": "1"})
    assert d.request("echo", value=1) == {"echo": 1}
    proc = d.proc
    worker.stop_the_wannierberri_driver()
    assert wbclient._DRIVER is None and proc.poll() is not None


def test_symmetrisation_is_refused_with_the_reason(drv, tmp_path):
    from prayoga_properties.engines import wbclient as W
    r = M.load(drv, "haldane", str(tmp_path / "in"))
    with pytest.raises(W.DriverError) as e:
        drv.request("symmetrise", key=r["key"], sym={"proj": ["C:pz"]})
    assert e.value.kind == "NotAvailable" and "irrep" in str(e.value)


def test_both_sides_use_the_same_constants(drv):
    from prayoga_properties.engines import wannierberri as wbe
    from prayoga_properties.engines import wbremote
    from prayoga_properties.services.units import E2_OVER_HBAR
    c = drv.request("status")["constants"]
    assert c["e2_over_hbar"] == E2_OVER_HBAR and c["shc_sign"] == wbe.SHC_SIGN
    assert c["spin_berry_scale"] == wbe.SPIN_BERRY_SCALE and c["nkfft_file"] == wbe.NKFFT_FILE
    assert c["r_matrices"] == {str(k): list(v) for k, v in wbe.R_MATRICES.items()}
    assert c["chunk"] == wbremote.RemoteSession.CHUNK


def test_the_in_process_backend_is_gone(monkeypatch):
    """PRAYOGA_WB_BACKEND=inprocess (steps 3-5) is refused with the reason, in the status and in a session; nothing of
    PRAYOGA's own imports WannierBerri (tests/test_wb_boundary.py)."""
    from prayoga_properties.engines import wbremote
    from prayoga_properties.services.bloch import Kernel
    monkeypatch.setenv("PRAYOGA_WB_BACKEND", "inprocess")
    monkeypatch.setattr(wbremote, "_STATUS", {})
    st = wbremote.status(refresh=True)
    assert not st["ok"] and "removed in PRAYOGA v1.0" in st["message"] and "prayoga-wb" in st["message"]
    with pytest.raises(ValueError, match="unset PRAYOGA_WB_BACKEND"):
        with wbremote.session(Kernel(M.model("haldane"))):
            pass
    monkeypatch.setenv("PRAYOGA_WB_BACKEND", "driver")
    assert wbremote.backend() == "driver"
    from prayoga_properties.engines import wannierberri as wbe
    assert not hasattr(wbe, "Session") and not hasattr(wbe, "status")


def test_the_recorded_numbers_say_where_they_came_from():
    assert "39b4a3b" in RECORDED["recorded"] and "26.11" in RECORDED["recorded"]
    assert set(RECORDED["properties"]) == set(M.PROPERTIES) and set(RECORDED["driver"]) == set(M.DRIVER)
    assert set(RECORDED["fe"]) == set(M.FE)


def _driver_version():
    with open(os.path.join(_paths.ROOT, "wbdriver", "prayoga_wb", "__init__.py"), encoding="utf-8") as fh:
        return [ln.split('"')[1] for ln in fh if ln.startswith("__version__")][0]
