# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""prayoga-wb's engine without PRAYOGA: the batch planning (the numbers of PRAYOGA's tests of its former in-process copy),
the -df/dE smoothing, a stoppable call, the system cache, the kept systems, the symmetrisation switch. The comparison
with the numbers recorded when PRAYOGA still had its in-process engine is PRAYOGA's tests/test_wb_regression.py."""
import importlib.util
import os
import threading
import time
import types

import numpy as np
import pytest

from prayoga_wb import SYMMETRISATION, engine as E

HAS_WB = importlib.util.find_spec("wannierberri") is not None
needs_wb = pytest.mark.skipif(not HAS_WB, reason="needs WannierBerri")


def test_the_fft_batch_is_chosen_to_fit_the_memory():
    shc, ahc = E.BATCH_ARRAYS["SHC:qiao"], E.BATCH_ARRAYS["AHC"]
    wb_own = ([1, 1, 1], [24, 24, 6])
    kw = dict(nkfft_min=[13, 13, 5], num_wann=128, system_bytes=3.4e9, wb_choice=wb_own)
    a = E.plan_grid([24, 24, 6], arrays=ahc, budget=30e9, **kw)
    assert a["fits"] and a["nkfft"] == [24, 24, 6] and a["note"] is None and not a["adjusted"]
    p = E.plan_grid([24, 24, 6], arrays=shc, budget=30e9, **kw)
    assert p["fits"] and p["mesh"] == [24, 24, 6] and np.prod(p["nkfft"]) == 1152 and "24×24×6" in p["note"]
    free21 = E.plan_grid([24, 24, 6], arrays=shc, budget=21e9, **kw)
    assert free21["nkfft"] == [12, 12, 6] and free21["batch_bytes"] < 21e9 < free21["bytes"]
    none = E.plan_grid([24, 24, 6], arrays=shc, budget=0.01e9, **kw)
    assert not none["fits"] and none["smallest"] == none["nkfft"]
    assert issubclass(E.NotEnoughMemory, ValueError)


# The asked mesh, exactly (end to end: PRAYOGA's tests/test_wb_exact_mesh.py).
def test_plan_grid_keeps_the_asked_mesh():
    arrays = E.BATCH_ARRAYS["SHC:simple"]
    # the Windows O0 case: WannierBerri's own choice is one 13x13x5 batch for a 6x6x3 mesh; no budget limit
    p = E.plan_grid([6, 6, 3], [13, 13, 5], 72, arrays, 0.82e9, float("inf"), wb_choice=([1, 1, 1], [13, 13, 5]))
    assert p["fits"] and p["mesh"] == [6, 6, 3] and p["nkfft"] == [6, 6, 3] and not p["adjusted"]
    # many meshes, recommended grids and budgets: always the asked mesh, exact batches
    rng = np.random.default_rng(1)
    for _ in range(300):
        nk = rng.integers(1, 30, 3)
        rec = rng.integers(1, 16, 3)
        div = np.maximum(np.rint(nk / rec), 1).astype(int)          # WannierBerri's kind of choice: rounded
        budget = float(rng.choice([float("inf"), 1e9, 1e7, 1e5]))
        p = E.plan_grid(nk, rec, int(rng.integers(2, 80)), arrays, 1e8, budget, wb_choice=(div, rec))
        assert p["mesh"] == nk.tolist() and not p["adjusted"], (nk, rec, p)
        assert (np.asarray(p["nkfft"]) * np.asarray(p["nkdiv"]) == nk).all()
        if p["fits"]:
            assert p["batch_bytes"] <= budget
    with pytest.raises(ValueError, match="cannot run the 6×6×3 mesh exactly"):
        E.plan_grid([6, 6, 3], [3, 3, 3], 8, arrays, 0.0, 1e12, symmetric=lambda f: False)


def test_a_grid_on_another_mesh_is_refused():

    class G:
        dense = np.array([13, 13, 5])
    with pytest.raises(ValueError, match="13×13×5 mesh, not the 6×6×3 asked"):
        E.exact_mesh(G(), [6, 6, 3])
    G.dense = np.array([6, 6, 3])
    E.exact_mesh(G(), [6, 6, 3])


def test_the_memory_budget_is_known_without_proc_meminfo(monkeypatch):
    """Windows and macOS have no /proc/meminfo: the budget came out unknown (infinite), so any batch "fitted"."""
    monkeypatch.delenv("PRAYOGA_WB_MEMORY_GB", raising=False)
    real_open = open

    def no_proc(path, *a, **k):
        if str(path).startswith(("/proc/", "/sys/fs/cgroup")):
            raise OSError("not here")
        return real_open(path, *a, **k)
    monkeypatch.setattr("builtins.open", no_proc)
    st = E.memory_state()
    assert st["source"] == "the machine's available memory" and 0 < st["budget"] < float("inf")
    assert E.available_memory() > 0


def test_eumn2bi2_o2_v4_fits_in_6_gb():
    p = E.plan_grid([48, 48, 12], [15, 15, 5], 128, E.BATCH_ARRAYS["AHC"], 3.28e9, 6e9 - 3.28e9,
                    symmetric=lambda f: f[0] == f[1], wb_choice=([3, 3, 2], [16, 16, 6]))
    assert p["fits"] and p["mesh"] == [48, 48, 12] and p["nkfft"] == [12, 12, 2] and p["nkdiv"] == [4, 4, 6]


def test_fermi_smoothing_and_the_fine_grid():
    mu = np.linspace(-1, 1, 41)
    stair = (mu > 0).astype(float)[:, None]
    assert np.allclose(E.fermi_smooth(mu, stair, 0.0, mu), stair)
    fine = E.fine_grid(np.array([-0.2, 0.2]), 0.05)
    assert fine[0] <= -0.2 - 10 * 0.05 + 1e-12 and np.allclose(np.diff(fine), np.diff(fine)[0])
    with pytest.raises(ValueError, match="points"):
        E.fine_grid(np.array([-5.0, 5.0]), 1e-5)


def test_a_long_call_stops_when_cancelled():
    class Stop(Exception):
        pass
    asked = time.monotonic() + 0.4

    def check():
        if time.monotonic() > asked:
            raise Stop("cancelled")
    t0 = time.monotonic()
    with pytest.raises(Stop):
        with E.interruptible(check, every=0.1):
            while time.monotonic() - t0 < 30:
                sum(range(1000))
    assert time.monotonic() - t0 < 5


def test_the_memory_budget_can_be_set(monkeypatch):
    monkeypatch.setenv("PRAYOGA_WB_MEMORY_GB", "12")
    assert E.memory_budget() == (12e9, "PRAYOGA_WB_MEMORY_GB")


def test_kept_systems():
    s = E.Systems(keep=1)
    for k in ("a", "b"):
        s.items[k] = E.Loaded(k, "tb")
    s.items["a"].in_use = 1                                   # in use: never dropped
    assert s.evict() == [] and set(s.items) == {"a", "b"}
    assert s.evict(room=1) == ["b"]                           # a new system needs the room
    s.items["a"].in_use = 0
    assert s.evict() == [] and set(s.items) == {"a"}          # one released system is kept
    s.clear()
    assert not s.items


def test_symmetrisation_is_refused_while_switched_off():
    assert SYMMETRISATION is False
    ctx = types.SimpleNamespace(req={"key": "x", "sym": {}})
    with pytest.raises(E.NotAvailable, match="irrep"):
        E.op_symmetrise(ctx)


@needs_wb
def test_the_cache_keeps_the_fft_grid_and_reads_only_what_is_needed(tmp_path):
    """The w90 cache (same folders and marker files as PRAYOGA's former in-process engine): built from a two-band toy
    _tb.dat here, read back with the recommended grid and only the matrices asked for."""
    tb = tmp_path / "toy_tb.dat"
    lines = ["toy", " 1 0 0", " 0 1 0", " 0 0 10", " 2", " 3", "    1    1    1"]
    blocks = {(0, 0, 0): [[0.1, -1.0], [-1.0, -0.1]], (1, 0, 0): [[0.0, -1.0], [0.0, 0.0]],
              (-1, 0, 0): [[0.0, 0.0], [-1.0, 0.0]]}
    for R, h in blocks.items():
        lines += ["", f" {R[0]} {R[1]} {R[2]}"] + [f" {m + 1} {n + 1} {h[m][n]:.6f} 0.0" for n in range(2) for m in range(2)]
    for R in blocks:
        lines += ["", f" {R[0]} {R[1]} {R[2]}"] + [f" {m + 1} {n + 1} 0 0 0 0 0 0" for n in range(2) for m in range(2)]
    tb.write_text("\n".join(lines) + "\n")
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        system = E.compat.system_tb(str(tb), np.array([[0.0, 0, 0], [0.5, 0, 0]]), berry=True)
    ham = system.get_R_mat("Ham")
    system.set_R_mat("SS", np.zeros(ham.shape + (3,), complex))
    system._NKFFT_recommended = np.array([2, 1, 1])
    cache = str(tmp_path / "c")
    system.save_npz(cache)
    E._save_nkfft(system, cache)
    open(os.path.join(cache, "done"), "w").close()
    got, cached = E.w90_system({"cache": cache}, matrices=E.r_matrices(None))
    assert cached and set(got._XX_R) == {"Ham", "AA"} and list(got.NKFFT_recommended) == [2, 1, 1]


def test_plan_batch_takes_the_batch_or_refuses():
    """The rules of PRAYOGA's tests/test_wb_fft_batch.py (end to end there): a pinned FFT batch is taken exactly
    or refused - refined results depend on it."""
    a = E.BATCH_ARRAYS["AHC"]
    p = E.plan_batch([48, 48, 12], [16, 16, 6], 128, a, 3.3e9, 1e12)
    assert p["nkfft"] == [16, 16, 6] and p["nkdiv"] == [3, 3, 2] and p["mesh"] == [48, 48, 12] and p["fits"]
    assert not E.plan_batch([48, 48, 12], [16, 16, 6], 128, a, 3.3e9, 1e9)["fits"]
    with pytest.raises(ValueError, match="does not divide"):
        E.plan_batch([48, 48, 12], [15, 15, 5], 128, a, 0, 1e12)
    with pytest.raises(ValueError, match="symmetry"):
        E.plan_batch([48, 48, 12], [16, 8, 6], 128, a, 0, 1e12, symmetric=lambda f: f[0] == f[1])


def test_an_unreadable_cache_is_set_aside_and_recorded(tmp_path):
    import json
    cache = tmp_path / "c"
    cache.mkdir()
    (cache / "done").write_text("")                              # a cache without the saved k-grid
    info = E.set_aside(str(cache))
    assert info["reason"].startswith("no saved k-grid") and not cache.exists()
    assert (tmp_path / info["old_copy"] / "done").exists()
    cache.mkdir()
    info2 = E.set_aside(str(cache))                              # only the newest stale copy is kept
    assert info2["reason"].startswith("incomplete")
    assert sorted(d.name for d in tmp_path.iterdir() if ".stale-" in d.name) == [info2["old_copy"]]
    assert E.set_aside(str(tmp_path / "nothing")) is None
    cache.mkdir()
    (cache / "done").write_text("wannierberri 26.11\n")
    (cache / E.REBUILT_FILE).write_text(json.dumps(info2))
    got = E.cache_info(str(cache), False)
    assert got["built_by"] == "26.11" and got["rebuilt"] == info2 and got["cached"] is False


def test_uniform_energies():
    """T = 0 static runs need a uniform Fermi-energy grid (WannierBerri bins at ceil((E - E0) / dE)): a uniform list is
    kept as it is; an uneven one (Properties' linspace with E_F = 0 added) runs on the coarsest uniform grid holding
    every point; energies with no common spacing are refused with the way out."""
    import numpy as np
    import pytest
    from prayoga_wb.engine import uniform_energies
    E = np.linspace(-1, 0.5, 4)
    g, i = uniform_energies(E)
    assert g is E and i is None
    for E, n in ((np.union1d(np.linspace(-2, 2, 200), [0.0]), 399), (np.union1d(np.linspace(-1, 1, 4), [0.0]), 7),
                 ([-1.0, 0.0, 0.5], 4), ([0.0, 0.1, 0.1, 0.2], 3),
                 (np.union1d(np.linspace(-0.2, 0.2, 4), [0.0]), 7),       # the EuMn2Bi2 O0 test's grid
                 (np.union1d(np.linspace(0.5, 5.5, 5), [0.0]), 23),      # E_F below the range (step 0.25)
                 (np.union1d(np.linspace(-5.5, -0.5, 5), [0.0]), 23)):   # E_F above it
        g, i = uniform_energies(E)
        assert len(g) == n and np.allclose(g[i], E, atol=1e-12) and np.allclose(np.diff(g), g[1] - g[0])
    with pytest.raises(ValueError, match="kT > 0"):
        uniform_energies([0.0, 1.0, 2 ** 0.5])


def test_the_memory_advice_names_what_binds():
    """EuMn2Bi2 O2 SHC at batch 16x16x6 (27 Nov): the worker had 50 GB, used 8.5; the machine's available memory bound
    the budget (36.5 GB), and the refusal said "give the worker at least about 50 GB (WORKER_MEMORY=50g)" - the limit it
    already had. A limit is named only when the limit binds, and always above the current one."""
    gib = 2 ** 30
    b = E.batch_bytes(16 * 16 * 6, 128, E.BATCH_ARRAYS["SHC:qiao"])
    assert abs(b - 37.0e9) < 0.1e9
    machine = E.memory_advice({"limit": 50 * gib, "used": 8.5 * gib, "available": 36.5e9 / E.MEMORY_FRACTION}, b)
    assert "WORKER_MEMORY" not in machine and "not what stops it" in machine and "40.6 GB available" in machine
    limit = E.memory_advice({"limit": 40 * gib, "used": 8.5 * gib, "available": 100 * gib}, b)
    assert "WORKER_MEMORY=50g" in limit and "machine" not in limit                 # 8.5 + 37.0e9 / 0.85 = 49.0 GiB
    both = E.memory_advice({"limit": 40 * gib, "used": 8.5 * gib, "available": 30 * gib}, b)
    assert "WORKER_MEMORY=50g" in both and "and the machine must have" in both
    edge = E.memory_advice({"limit": 49 * gib, "used": 48.9 * gib, "available": None}, 0.2e9)
    assert "WORKER_MEMORY=50g" in edge                                            # never the limit it already has


def test_the_largest_batch_that_fits_is_suggested():
    shc = E.BATCH_ARRAYS["SHC:qiao"]
    assert E.largest_batch([48, 48, 12], [16, 16, 6], 128, shc, 36.5e9) == [12, 16, 6]     # 1152 k-points, 27.8 GB
    assert E.largest_batch([48, 48, 12], [16, 16, 6], 128, shc, 40e9) == [16, 16, 6]
    assert E.largest_batch([48, 48, 12], [16, 16, 6], 128, shc, 1e6) is None
    sym = E.largest_batch([48, 48, 12], [16, 16, 6], 128, shc, 36.5e9, symmetric=lambda f: f[0] == f[1])
    assert sym == [24, 24, 2]                                                    # equal in-plane counts: 1152 too
