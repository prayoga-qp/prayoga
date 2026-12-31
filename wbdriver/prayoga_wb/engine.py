# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The WannierBerri engine of prayoga-wb: every call into WannierBerri that PRAYOGA's Properties make.

PRAYOGA writes the inputs as files in a job folder and sends a request; this module builds the WannierBerri system,
runs the calculation and writes the arrays back as .npy / .npz files. Two routes, as in PRAYOGA (its engines/
wannierberri.py says which is chosen when):

* ``tb`` - the model as a Wannier90 ``_tb.dat`` written by PRAYOGA, with the orbital centres (``centres.npy``, the
  exact numbers, not the rounded ``_centres.xyz``) and, for spin quantities, the model's sigma(R)
  (``spin.npz``: R vectors and their 3 x D x D blocks), set as SS_R;
* ``w90`` - a Wannier run's postw90 files (a folder or the ``_postw90_files.zip``), the built system cached with
  ``save_npz`` (the same cache folders and marker files as PRAYOGA's in-process engine of before v1.0, so caches
  built before stay valid) and read back with only the R matrices a calculation needs.

Static sums (AHC, SHC) on a uniform grid with the FFT batch chosen to fit the memory (``plan_grid``; NotEnoughMemory
before anything is allocated), kT by convolving the T = 0 sum on a fine grid with -df/dE, adaptive refinement;
tabulated quantities (BerryCurvature, SpinBerry, Energy) at any list of k-points in chunks, with progress.

Loaded systems are kept for the next request (``Systems``: the ones in use, plus up to PRAYOGA_WB_KEEP released ones,
default 1), so the parts of a recipe on the same run do not read the system again.

A long WannierBerri call is stopped by PRAYOGA's "cancel" (the request's cancel flag, looked at every half second by
a watcher thread, raises in the call: ``interruptible``); PRAYOGA kills the driver if that does not end it.

Symmetrisation (System_R.symmetrize) is behind prayoga_wb.SYMMETRISATION, off: the "symmetrise" request is refused
with the reason. The code stays so the switch can come back on.

Most of this module is a copy of the WannierBerri half of PRAYOGA's engines/wannierberri.py (written by IIT Bombay,
its only author, and published here under GPL-2.0-or-later). The two agreed bit for bit on every calculation (the parity
suite, steps 2-5 of wannierberri-separate-process-plan.md); PRAYOGA's in-process copy was then removed (step 6), and
PRAYOGA's tests/test_wb_regression.py compares this engine with the numbers recorded at that point.
"""
from __future__ import annotations

import collections
import contextlib
import ctypes
import hashlib
import io
import multiprocessing
import os
import shutil
import tempfile
import threading

import numpy as np

from . import SYMMETRISATION, SYMMETRISATION_REASON
from . import compat
from . import refinement

E2_OVER_HBAR = 2.434134807e-4        # e²/ħ in siemens (the value PRAYOGA uses: prayoga_properties.services.units)
_LOCK = threading.Lock()


W90_FILES = ("chk", "eig", "mmn", "spn")


SHC_SIGN = 1.0                  # WannierBerri SHC vs native sigma^s_ab (toy model with off-site sigma(R), kT = 0)


SPIN_BERRY_SCALE = 1.0          # WannierBerri SpinBerry (simple) vs native spin_curvature (A^2, Pauli)


# Memory of a grid run. WannierBerri evaluates the mesh in FFT batches (NKFFT k-points at a time; NKdiv batches) and
# holds, for every k-point of a batch, a number of complex num_wann x num_wann arrays: about BATCH_ARRAYS of them.
# Measured (wbdriver/tools/memory_probe.py; EuMn2Bi2, num_wann 128, w90 route, 845 k-points per batch):
# AHC 22.4, SHC Qiao 78.3. Ryoo and the simple spin current are not measured: Ryoo carries SA / SHA (27 components
# each) besides what Qiao has - counted higher; simple has only SS - counted as AHC plus the spin.
BATCH_ARRAYS = {"AHC": 24.0, "SHC:qiao": 80.0, "SHC:ryoo": 110.0, "SHC:simple": 40.0}


MEMORY_SAFETY = 1.15            # on top of the estimate (allocator, the results, Python)


MEMORY_FRACTION = 0.85          # of the memory this process may still use


def ahc_scale(wb) -> tuple:
    """Factor from WannierBerri's AHC to S/cm, read from its constant (e²/ħ per Å: S/m in recent releases, S/cm in
    old ones) rather than from the version number; (factor, note or None)."""
    s_per_cm = E2_OVER_HBAR * 1e8                            # e²/ħ per Å in S/cm
    try:
        from wannierberri import factors
        f = abs(float(factors.factor_ahc))
    except Exception:  # noqa: BLE001
        f = None
    if f:
        for scale in (1.0, 0.01):                            # S/cm, S/m
            if abs(f * scale / s_per_cm - 1.0) < 1e-3:
                return scale, None
    return 0.01, "WannierBerri's AHC unit could not be read from its constants; S/m assumed (divided by 100)."


class _Interrupt(BaseException):
    """Raised inside a running WannierBerri call by interruptible() (a BaseException: no except Exception keeps it)."""


def _async_raise(thread_id: int, exc) -> None:
    ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(thread_id), ctypes.py_object(exc) if exc else None)


@contextlib.contextmanager
def interruptible(check, every: float = 5.0):
    """Make a long WannierBerri call stoppable. A grid run is one call (it runs serially, in this thread) with no
    place for the job's cancel check; a watcher thread calls ``check()`` every ``every`` seconds and, when it raises
    (cancelled, time limit), raises an exception in this thread at its next Python step (WannierBerri loops in
    Python over the k-points, so within seconds). That exception is then re-raised as check()'s own."""
    target = threading.get_ident()
    stop = threading.Event()
    fired = []

    def watch():
        while not stop.wait(every):
            try:
                check()
            except BaseException as exc:  # noqa: BLE001 - whatever stops the job
                fired.append(exc)
                _async_raise(target, _Interrupt)
                return

    watcher = threading.Thread(target=watch, name="wb-cancel-watch", daemon=True)
    watcher.start()
    caught = False
    try:
        yield
    except _Interrupt:
        caught = True
        raise fired[0] from None
    finally:
        stop.set()
        watcher.join()
        if fired and not caught:            # fired just as the call ended: drop the pending exception, still stop
            _async_raise(target, None)
            raise fired[0]


@contextlib.contextmanager
def children_allowed():
    """Let this process start child processes for a moment. A Celery (prefork) job runs in a daemonic process, and
    multiprocessing refuses children there ("daemonic processes are not allowed to have children"); WannierBerri reads
    the .mmn with a multiprocessing.Pool. Its pool is closed before the call returns, so nothing outlives the job."""
    proc = multiprocessing.current_process()
    daemon = proc._config.get("daemon")
    if daemon:
        proc._config["daemon"] = False
    try:
        yield
    finally:
        if daemon:
            proc._config["daemon"] = daemon


NKFFT_FILE = "prayoga_nkfft_recommended.json"


# The R matrices each WannierBerri calculation reads (data_K: Ham and the Berry connection AA, OO derived from AA;
# the spin SS; Qiao's spin current SR, SH, SHR from the .mmn / .spn; Ryoo's SA, SHA from the .sHu / .sIu). A system
# from the cache is read with these only: an AHC run of a run with a .spn does not hold the spin matrices.
R_MATRICES = {None: ("Ham", "AA"), "simple": ("Ham", "AA", "SS"), "qiao": ("Ham", "AA", "SS", "SR", "SH", "SHR"),
              "ryoo": ("Ham", "AA", "SS", "SA", "SHA")}


def r_matrices(spin_current=None):
    """The R matrices a calculation needs: spin_current None (AHC, Berry curvature), "simple", "qiao" or "ryoo"; None
    (all) for anything else."""
    return R_MATRICES.get(spin_current)


def _save_nkfft(system, folder):
    """save_npz does not keep System_w90's NKFFT_recommended (the run's mp_grid); without it a system read back from
    the cache recommends the span of its R vectors (EuMn2Bi2 O2 V4: 15x15x5 instead of 8x8x3), and WannierBerri's
    batches - and PRAYOGA's smallest one - grow with it. Kept beside the cache (null when the system had none); a
    cache without this file is from before and is built again (cache_ready)."""
    import json
    rec = getattr(system, "_NKFFT_recommended", None)
    with open(os.path.join(folder, NKFFT_FILE), "w") as fh:
        json.dump(None if rec is None else [int(x) for x in np.ravel(rec)], fh)


def _restore_nkfft(system, folder):
    import json
    with open(os.path.join(folder, NKFFT_FILE)) as fh:
        rec = json.load(fh)
    if rec is not None:
        system._NKFFT_recommended = np.asarray(rec, int)
    return system


def cache_ready(cache) -> bool:
    """A complete cache of this version: built to the end ("done") and with the run's FFT grid kept."""
    return bool(cache) and os.path.exists(os.path.join(cache, "done")) and os.path.exists(os.path.join(cache, NKFFT_FILE))


def cache_built_by(cache):
    """The WannierBerri version that built a ready cache ("1.8.0", "26.11"); "" for a cache from before the version
    was written into its "done" marker (built by WannierBerri 1.x), None for no cache. Recorded only: 26.x reads the
    caches of 1.8 (checked on Fe; EuMn2Bi2 O2 V4 in step 5 of wannierberri-separate-process-plan.md)."""
    if not cache_ready(cache):
        return None
    with open(os.path.join(cache, "done")) as fh:
        words = fh.read().split()
    return words[1] if len(words) >= 2 and words[0] == "wannierberri" else ""


def _keep_only(system, matrices):
    """Drop the R matrices a calculation does not need from a system just built (all of them went into the cache)."""
    if matrices is None:
        return system
    for key in [k for k in list(getattr(system, "_XX_R", {})) if k not in matrices]:
        system._XX_R.pop(key, None)
    return system


def w90_system(w90: dict, log=None, matrices=None):
    """WannierBerri's System_w90 of a run's postw90 files ({dir or zip, seed, cache}), with Berry, spin and both spin
    currents (Ryoo only when the .sHu / .sIu are there); built once and saved (save_npz) under w90["cache"] when
    given, then loaded from there. ``matrices`` (r_matrices): the R matrices the calculation reads - only these are
    loaded from the cache, and the others are dropped from a system just built. A cache from before the FFT grid was
    kept (no NKFFT_FILE) is removed and built again."""
    wb = compat
    cache = w90.get("cache")
    if cache_ready(cache):
        have = [m for m in matrices if os.path.exists(os.path.join(cache, f"_XX_R_{m}.npz"))] if matrices else None
        return _restore_nkfft(wb.system_from_npz(cache, have), cache), True
    rebuilt = set_aside(cache)                       # an old or broken cache: kept aside (a job building one uses ".part-")
    src = w90.get("dir")
    tmp = None
    if not src:
        import zipfile
        tmp = tempfile.mkdtemp(prefix="prayoga-w90-")
        with zipfile.ZipFile(w90["zip"]) as z:
            names = [n for n in z.namelist() if n.split(".")[-1].lower() in W90_FILES + ("shu", "siu", "nnkp", "win")]
            z.extractall(tmp, names)
        src = tmp
    try:
        files = [x for x in W90_FILES if os.path.exists(os.path.join(src, f"{w90['seed']}.{x}"))]
        if not {"chk", "eig", "mmn"} <= set(files):
            raise ValueError(f"the postw90 files of {w90['seed']} lack the .chk, .eig or .mmn")
        ryoo = all(os.path.exists(os.path.join(src, f"{w90['seed']}.{x}")) for x in ("sHu", "sIu"))
        spin = "spn" in files
        formatted = []
        if spin:
            with open(os.path.join(src, f"{w90['seed']}.spn"), "rb") as fh:
                head = fh.read(64)
            if head and all(32 <= b < 127 or b in (9, 10, 13) for b in head):
                formatted.append("spn")                    # spn_formatted = true (text)
        with children_allowed():                     # the .mmn is read by a process pool, also inside a Celery job
            system = wb.system_w90(src, w90["seed"], files=files + (["shu", "siu"] if ryoo else []), berry=True,
                                   spin=spin, shc_qiao=spin, shc_ryoo=ryoo and spin, formatted=formatted)
        if cache:                                    # built aside, then renamed: two jobs never share a half
            os.makedirs(os.path.dirname(cache) or ".", exist_ok=True)
            part = f"{cache}.part-{os.getpid()}-{threading.get_ident()}"
            try:
                system.save_npz(part)
                _save_nkfft(system, part)
                if rebuilt:                                  # the result says when its cache was rebuilt
                    import json
                    with open(os.path.join(part, REBUILT_FILE), "w") as fh:
                        json.dump(rebuilt, fh)
                with open(os.path.join(part, "done"), "w") as fh:   # the WannierBerri that built it (cache_built_by)
                    fh.write(f"wannierberri {wb.version()}\n")
                os.rename(part, cache)
            except OSError:                          # another job got there first (or the disk is full): no cache
                import shutil
                shutil.rmtree(part, ignore_errors=True)
        return _keep_only(system, matrices), False
    finally:
        if tmp:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)


def fermi_smooth(E_fine: np.ndarray, values: np.ndarray, kT: float, E_out: np.ndarray) -> np.ndarray:
    """The T = 0 Fermi-sea curve on a fine grid -> the curve at temperature kT at E_out: the convolution with
    -df/dE (exact for a Fermi-sea sum: sum_n f(E_n - E_F) X_n = integral X_0(E) (-f')(E - E_F) dE), then linear
    interpolation. kT = 0: interpolation only."""
    v = values.reshape(len(E_fine), -1)
    if kT <= 0:
        return np.stack([np.interp(E_out, E_fine, v[:, j]) for j in range(v.shape[1])], 1).reshape(
            (len(E_out),) + values.shape[1:])
    dE = E_fine[1] - E_fine[0]
    out = np.empty((len(E_out), v.shape[1]))

    def fermi(x):
        return 0.5 * (1.0 - np.tanh(np.clip(0.5 * x, -350, 350)))
    for i, e in enumerate(E_out):
        # each grid value held over its cell [E - dE/2, E + dE/2]: the weight is -df/dE integrated over the cell
        w = fermi((E_fine - 0.5 * dE - e) / kT) - fermi((E_fine + 0.5 * dE - e) / kT)
        out[i] = (w[:, None] * v).sum(0) / max(w.sum(), 1e-300)
    return out.reshape((len(E_out),) + values.shape[1:])


def uniform_energies(E, max_points: int = 200001):
    """Fermi energies for one T = 0 static run: WannierBerri bins each state at ceil((E - E0) / dE) on a grid it
    takes as uniform (26.x refuses an uneven one; 1.x put the values of an uneven list on the wrong energies - e.g.
    Properties' linspace with E_F = 0 added). (grid, index): a uniform list is returned as it is (index None); an
    uneven one becomes the coarsest uniform grid holding every point (for linspace(-2, 2, 200) and 0: 399 points),
    and grid[index] are the asked energies."""
    E = np.asarray(E, float)
    u = np.unique(E)
    if len(u) == len(E) and np.all(np.diff(E) > 0) and (len(E) <= 2 or np.allclose(
            E, E[0] + (E[1] - E[0]) * np.arange(len(E)), rtol=0, atol=1e-9 * (E[1] - E[0]))):
        return E, None
    if len(u) == 1:
        return u, np.zeros(len(E), int)
    span = u[-1] - u[0]
    tol = 1e-9 * max(span, 1.0)
    step = 0.0
    for d in np.diff(u):                                  # a common spacing (Euclid on floats, to within tol)
        a, b = (d, step) if d >= step else (step, d)
        while b > tol:
            a, b = b, a % b
            if b > a - tol:
                b = 0.0
        step = a
    n = int(round(span / step)) + 1 if step > tol else max_points + 1
    if n > max_points:
        raise ValueError("WannierBerri at kT = 0 needs evenly spaced Fermi energies, and these have no common spacing "
                         f"(within {max_points} points): use an energy grid, or kT > 0")
    grid = u[0] + step * np.arange(n)
    index = np.rint((E - u[0]) / step).astype(int)
    if not np.allclose(grid[index], E, rtol=0, atol=max(tol, 1e-6 * step)):
        raise ValueError("WannierBerri at kT = 0 needs evenly spaced Fermi energies: these could not be placed on one")
    return grid, index


def fine_grid(E: np.ndarray, kT: float, max_points: int = 20001) -> np.ndarray:
    """The grid WannierBerri sums on: 10 kT beyond both ends, spacing kT / 100 (the asked spacing if finer) when
    that fits in ``max_points``, otherwise as fine as fits, but never coarser than kT / 20. The convolution error
    shrinks with the spacing: about 1e-4 of the value at kT / 100 (toy model, 24x24 mesh)."""
    E = np.asarray(E, float)
    asked = np.min(np.diff(E)) if len(E) > 1 else 0.01
    lo, hi = E.min() - 10 * kT, E.max() + 10 * kT
    if kT <= 0:
        return E.copy()
    step = min(asked, kT / 100)
    if (hi - lo) / step + 1 > max_points:
        step = (hi - lo) / (max_points - 1)
        if step > min(asked, kT / 20):
            raise ValueError(f"WannierBerri: the energy grid would need more than {max_points} points (kT = {kT:g} eV "
                             f"over {E.max() - E.min():g} eV); use a narrower range or a larger kT")
    n = int(np.ceil((hi - lo) / step)) + 1
    return np.linspace(lo, hi, max(n, 2))


class NotEnoughMemory(ValueError):
    """A WannierBerri run that cannot fit the worker's memory, said before it starts (a ValueError: the job's own
    message, not an internal error)."""


def memory_budget() -> tuple:
    """(bytes this job may still use for a WannierBerri run, where the number comes from): memory_state()'s budget."""
    st = memory_state()
    return st["budget"], st["source"]


def memory_state() -> dict:
    """{budget, source, limit, used, available}: the container's memory limit (cgroup v2 or v1) less what the
    container's processes use now - not counting the file cache, which the kernel gives back - and at most the
    machine's available memory; x MEMORY_FRACTION. Measured after the system is loaded, so the system is already
    counted. limit / used / available (bytes, None when not known) say what would make a batch fit (memory_advice):
    a larger limit helps only while the machine has the memory. PRAYOGA_WB_MEMORY_GB overrides the budget."""
    env = os.environ.get("PRAYOGA_WB_MEMORY_GB")
    if env:
        return {"budget": float(env) * 1e9, "source": "PRAYOGA_WB_MEMORY_GB", "limit": None, "used": None}

    def read(path):
        try:
            with open(path) as fh:
                v = fh.read().strip()
            return None if v in ("max", "") else int(v)
        except (OSError, ValueError):
            return None

    def stat(path, key):
        try:
            with open(path) as fh:
                for ln in fh:
                    k, _, v = ln.partition(" ")
                    if k == key:
                        return int(v)
        except (OSError, ValueError):
            pass
        return 0
    limit, used = read("/sys/fs/cgroup/memory.max"), read("/sys/fs/cgroup/memory.current")
    if used is not None:
        used -= stat("/sys/fs/cgroup/memory.stat", "file")              # page cache (e.g. the npz just read)
    if limit is None:
        limit = read("/sys/fs/cgroup/memory/memory.limit_in_bytes")
        used = read("/sys/fs/cgroup/memory/memory.usage_in_bytes")
        if limit is not None and limit > 1 << 60:              # cgroup v1 "no limit"
            limit = None
        if used is not None:
            used -= stat("/sys/fs/cgroup/memory/memory.stat", "total_cache")
    avail = None
    try:
        with open("/proc/meminfo") as fh:
            info = {ln.split(":")[0]: int(ln.split()[1]) * 1024 for ln in fh if ":" in ln}
        avail = info.get("MemAvailable")
    except (OSError, ValueError, IndexError):
        pass
    if avail is None:
        avail = available_memory()
    if limit is not None:
        used = max(used or 0, 0)
        free = limit - used
        machine = avail is not None and avail < free
        if machine:
            free = avail
        return {"budget": max(free, 0) * MEMORY_FRACTION,
                "source": "the machine's available memory (below the worker's limit)" if machine
                else "the worker's memory limit", "limit": limit, "used": used, "available": avail}
    if avail is not None:
        return {"budget": avail * MEMORY_FRACTION, "source": "the machine's available memory", "limit": None,
                "used": None, "available": avail}
    return {"budget": float("inf"), "source": "unknown", "limit": None, "used": None, "available": None}


def available_memory():
    """The machine's available memory in bytes where /proc/meminfo is missing (Windows, macOS): psutil if installed,
    else GlobalMemoryStatusEx on Windows, else the physical memory (sysconf); None when none answers."""
    try:
        import psutil
        return int(psutil.virtual_memory().available)
    except Exception:  # noqa: BLE001
        pass
    if os.name == "nt":
        try:
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            ms = MS()
            ms.dwLength = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
                return int(ms.ullAvailPhys)
        except Exception:  # noqa: BLE001
            pass
    try:
        return int(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE"))
    except (AttributeError, ValueError, OSError):
        return None


def memory_advice(st: dict, batch: float) -> str:
    """What would make a batch of ``batch`` bytes fit, given memory_state() ``st`` - as a sentence. The batch needs
    batch / MEMORY_FRACTION free; free = min(limit - used, the machine's available memory). So: a worker limit of at
    least used + that (strictly above the current limit; ``used`` already holds the loaded system), and the machine
    (on Docker Desktop: its VM) must have that much available - when the machine is what binds, a larger
    WORKER_MEMORY does not help and the advice says so instead of naming a limit."""
    gib = 2 ** 30
    want = batch / MEMORY_FRACTION
    limit, used, avail = st.get("limit"), st.get("used"), st.get("available")
    if limit is None or used is None:
        if avail is not None:
            return (f"It needs about {want / gib:.1f} GB available on the machine, which has {avail / gib:.1f} GB "
                    "available now: free memory (other jobs, programs) or run it on a machine with more")
        return f"Free about {want / 1e9:.1f} GB more memory"
    raise_limit = used + want > limit
    short = avail is not None and avail < want
    parts = []
    if raise_limit:
        n = max(int(np.ceil((used + want) / gib)), int(limit // gib) + 1)
        parts.append(f"Give the worker at least about {n} GB (WORKER_MEMORY={n}g on a local install; it uses "
                     f"{used / gib:.1f} GB of its {limit / gib:.1f} GB now, the loaded system included)")
    if short:
        lead = "and the machine" if raise_limit else (
            f"The worker's limit is not what stops it ({used / gib:.1f} of {limit / gib:.1f} GB used, the loaded "
            "system included): the machine")
        parts.append(f"{lead} must have about {want / gib:.1f} GB available for the batch, and has "
                     f"{avail / gib:.1f} GB now - stop other jobs or containers, or give the machine (Docker "
                     "Desktop: its VM, e.g. memory= in .wslconfig) more memory")
    return " ".join(parts) if parts else f"Free about {want / 1e9:.1f} GB more memory"


def largest_batch(nk, like, num_wann: int, arrays: float, budget: float, symmetric=None):
    """The largest FFT batch that divides the mesh ``nk``, fits ``budget`` and keeps ``symmetric`` (if given); among
    equally large ones the one shaped most like ``like`` (sum of |log| count ratios), then the first in order. None
    when none fits. Only suggested: with refinement a different batch can change the result."""
    nk = [int(a) for a in nk]
    like = np.asarray(like if like is not None else nk, float)
    best = None
    for a in _divisors(nk[0]):
        for b in _divisors(nk[1]):
            for c in _divisors(nk[2]):
                f = (a, b, c)
                if batch_bytes(a * b * c, num_wann, arrays) > budget or (symmetric is not None and not symmetric(
                        np.asarray(f))):
                    continue
                key = (-(a * b * c), float(np.abs(np.log(np.asarray(f) / like)).sum()), f)
                if best is None or key < best:
                    best = key
    return None if best is None else list(best[2])


def batch_bytes(n_k: int, num_wann: int, arrays: float) -> float:
    """Memory of one FFT batch of n_k k-points: arrays x n_k x num_wann^2 complex numbers, with the safety factor."""
    return MEMORY_SAFETY * arrays * n_k * num_wann * num_wann * 16.0


MAX_BATCHES = 4096               # a batch is at least mesh / MAX_BATCHES k-points (per-batch overhead)


def _divisors(n: int) -> list:
    return [d for d in range(1, n + 1) if n % d == 0]


def plan_grid(nk, nkfft_min, num_wann: int, arrays: float, system_bytes: float, budget: float, symmetric=None,
              wb_choice=None) -> dict:
    """The FFT batch for a grid run of exactly the mesh ``nk``: a batch NKFFT that divides it (NKdiv = nk / NKFFT), so
    WannierBerri runs the mesh asked - never another. Any batch size is exact: WannierBerri folds the R vectors onto
    its FFT grid and adds them. WannierBerri's own choice (``wb_choice``: (NKdiv, NKFFT)) is used only when it gives
    the asked mesh and fits ``budget``: it rounds a mesh to whole batches of at least its recommended grid
    ``nkfft_min`` (the R-vector range), which changed a 6x6x3 mesh into one 13x13x5 batch for the EuMn2Bi2 O0 model.
    Else, among the batches that divide the mesh (down to mesh / MAX_BATCHES k-points), fit ``budget`` and are at
    most twice the recommended grid in size (WannierBerri's own upper end: larger batches only cost memory), the
    largest (fewer batches, faster), then the one shaped most like the recommended grid. symmetric(fft) -> bool
    keeps a symmetrised system's batches. Returns {nkfft, nkdiv, mesh (= nk), batch_bytes, bytes, adjusted (False),
    fits, note, smallest}; no batch fits: fits False, the smallest batch. ValueError when no batch dividing the mesh
    keeps the system's symmetry."""
    nk = np.asarray(nk, int)
    lo = np.maximum(np.asarray(nkfft_min, int), 1)
    symmetric = symmetric or (lambda fft: True)
    x = lambda v: "×".join(str(int(a)) for a in v)  # noqa: E731

    def entry(div, fft):
        fft, div = np.asarray(fft, int), np.maximum(np.asarray(div, int), 1)
        batch = batch_bytes(int(np.prod(fft)), num_wann, arrays)
        return {"nkfft": fft.tolist(), "nkdiv": div.tolist(), "mesh": (fft * div).tolist(), "batch_bytes": batch,
                "bytes": system_bytes + batch}
    own = entry(*wb_choice) if wb_choice is not None else None
    if own is not None and own["mesh"] == nk.tolist() and own["batch_bytes"] <= budget:
        return {**own, "adjusted": False, "fits": True, "note": None, "smallest": None}
    cands = []
    floor = int(np.prod(nk)) / MAX_BATCHES
    for f0 in _divisors(int(nk[0])):                  # exact: the batch divides the mesh
        for f1 in _divisors(int(nk[1])):
            for f2 in _divisors(int(nk[2])):
                if f0 * f1 * f2 >= floor and symmetric(np.asarray((f0, f1, f2), int)):
                    cands.append(entry(nk // np.asarray((f0, f1, f2)), (f0, f1, f2)))
    if not cands:
        raise ValueError(f"WannierBerri cannot run the {x(nk)} mesh exactly: no FFT batch that divides it keeps the "
                         "system's symmetry. Choose a mesh with the symmetry of the lattice (e.g. equal numbers "
                         "along symmetry-related directions).")
    smallest = min(cands, key=lambda e: e["bytes"])
    fits = [e for e in cands if e["batch_bytes"] <= budget]
    if not fits:
        return {**smallest, "adjusted": False, "fits": False, "note": None, "smallest": smallest["nkfft"]}
    cap = int(np.prod(2 * lo))
    sized = [e for e in fits if int(np.prod(e["nkfft"])) <= cap] or [min(fits, key=lambda e: e["bytes"])]

    def shape(e):                                     # how far the batch's shape is from the recommended one
        return round(float(np.max(np.abs(np.log(np.asarray(e["nkfft"], float) / lo)))), 6)
    best = min(sized, key=lambda e: (-int(np.prod(e["nkfft"])), shape(e), [-v for v in e["nkfft"]]))
    note = (f"Memory: WannierBerri's own batches ({x(own['nkfft'])} k-points) would need about "
            f"{own['bytes'] / 1e9:.0f} GB, more than the worker has (about {budget / 1e9:.0f} GB); batches of "
            f"{x(best['nkfft'])} need about {best['bytes'] / 1e9:.0f} GB.") \
        if own is not None and own["mesh"] == nk.tolist() else None
    return {**best, "adjusted": False, "fits": True, "note": note, "smallest": smallest["nkfft"]}

def exact_mesh(grid, nk):
    """Refuse a grid whose mesh is not the asked ``nk`` - before anything is computed. plan_grid only gives exact
    batches; this also covers WannierBerri choosing alone (plan None)."""
    dense = getattr(grid, "dense", None)
    if dense is None:
        return
    got = [int(v) for v in np.asarray(dense).ravel()]
    if got != [int(v) for v in nk]:
        x = lambda v: "\u00d7".join(str(int(a)) for a in v)  # noqa: E731
        raise ValueError(f"WannierBerri would run a {x(got)} mesh, not the {x(nk)} asked; refused, so the result is "
                         "never on another mesh than the one asked. Choose a mesh that is a multiple of an FFT batch "
                         "WannierBerri accepts.")

def plan_batch(nk, fft, num_wann: int, arrays: float, system_bytes: float, budget: float, symmetric=None,
               who: str = "wb_fft_batch") -> dict:
    """The FFT batch ``fft`` for the mesh ``nk`` exactly as given, or refused: it must divide the mesh and keep a
    symmetrised system's symmetry (ValueError); fits False when it needs more than ``budget`` (the caller refuses).
    Never another batch: with adaptive refinement the result depends on the batch (WannierBerri refines its NKdiv
    points, each one a whole shifted FFT batch), so a batch is part of what a refined calculation is."""
    nk = np.asarray(nk, int)
    x = lambda v: "\u00d7".join(str(int(a)) for a in v)  # noqa: E731
    try:
        fft = np.asarray([int(a) for a in fft], int)
    except (TypeError, ValueError):
        raise ValueError(f"{who}: three integers") from None
    if fft.shape != (3,) or (fft < 1).any() or (nk % fft).any():
        raise ValueError(f"{who} {x(fft)} does not divide the {x(nk)} mesh: each of its counts must divide the "
                         "mesh's.")
    if symmetric is not None and not symmetric(fft):
        raise ValueError(f"{who} {x(fft)} does not keep the symmetry of the symmetrised system: choose one that "
                         "does (e.g. equal counts along symmetry-related directions).")
    batch = batch_bytes(int(np.prod(fft)), num_wann, arrays)
    return {"nkfft": fft.tolist(), "nkdiv": (nk // fft).tolist(), "mesh": nk.tolist(), "batch_bytes": batch,
            "bytes": system_bytes + batch, "adjusted": False, "fits": batch <= budget, "note": None, "smallest": None}


def plan_for(sy, nk, arrays: float, batch=None, refine: int = 0):
    """The FFT batch of a grid run of the system ``sy`` on the mesh ``nk`` (always exactly that mesh):
    - ``batch`` given (wb_fft_batch): that batch, or refused - never another one;
    - refinement on, no batch: WannierBerri's own choice (autoNK) from the system's recommended grid (the run's
      k-grid when known, else the span of its R vectors), refused if it does not give the mesh or fit the memory -
      refined results depend on the batch, so it is never changed to fit;
    - no refinement: the memory planner (plan_grid; any batch gives the same result).
    Records rule, recommended (the grid) and recommended_from. None when WannierBerri's grid API is not the one this
    knows and nothing is pinned (it then chooses alone). NotEnoughMemory before anything is allocated."""
    x = lambda v: "\u00d7".join(str(int(a)) for a in v)  # noqa: E731
    nk = [int(a) for a in nk]
    rec = pg = wb_choice = None
    try:
        from wannierberri.grid.grid import determineNK
        rec = np.asarray(sy.NKFFT_recommended, int)
        pg = sy.pointgroup
        wb_choice = determineNK(sy.periodic, None, None, np.asarray(nk, int), rec, pg)
    except Exception:  # noqa: BLE001 - another release
        if batch is None and not refine:
            return None
    if rec is not None:
        rec = np.where(np.asarray(sy.periodic, bool), rec, 1)
    rec_from = ("the run's k-grid" if getattr(sy, "_NKFFT_recommended", None) is not None
                else "the span of the R vectors")
    symmetric = pg.symmetric_grid if pg is not None else None
    num_wann = int(sy.num_wann)
    sys_bytes = float(sum(getattr(v, "nbytes", 0) for v in getattr(sy, "_XX_R", {}).values()))
    st = memory_state()
    budget, source = st["budget"], st["source"]
    if batch is not None:
        p = plan_batch(nk, batch, num_wann, arrays, sys_bytes, budget, symmetric)
        p["rule"] = "wb_fft_batch (pinned)"
    elif refine:
        if wb_choice is None:
            raise ValueError("Adaptive refinement depends on the FFT batch, and WannierBerri's own choice is not "
                             "available here: give wb_fft_batch (counts that divide the mesh).")
        div, fft = (np.asarray(v, int) for v in wb_choice)
        if (div * fft).tolist() != nk:
            raise ValueError(f"Adaptive refinement depends on the FFT batch, and WannierBerri's own one ({x(fft)}, "
                             f"from the recommended grid {x(rec)}) does not divide the {x(nk)} mesh: give "
                             "wb_fft_batch (counts that divide the mesh).")
        p = plan_batch(nk, fft, num_wann, arrays, sys_bytes, budget, symmetric, who="WannierBerri's own batch")
        p["rule"] = f"WannierBerri's own (autoNK) from the recommended grid {x(rec)} ({rec_from}); refinement on"
    else:
        p = plan_grid(nk, rec, num_wann, arrays, sys_bytes, budget, symmetric=symmetric, wb_choice=wb_choice)
        p["rule"] = "memory planner (no refinement: every batch gives the same result)"
    p.update(budget=budget, budget_source=source, system_bytes=sys_bytes, arrays=arrays,
             recommended=None if rec is None else [int(a) for a in rec], recommended_from=rec_from)
    if not p["fits"]:
        more = memory_advice(st, p["batch_bytes"])
        size = (f"({x(p['nkfft'])} k-points of the {x(nk)} mesh, {arrays:.0f} arrays of {num_wann}\u00d7{num_wann} "
                f"per k-point) needs about {p['batch_bytes'] / 1e9:.1f} GB besides the loaded system "
                f"({sys_bytes / 1e9:.1f} GB), and about {budget / 1e9:.1f} GB is free ({source}). {more}")
        if batch is not None or refine:
            alt = largest_batch(nk, p["nkfft"], num_wann, arrays, budget, symmetric)
            smaller = ("; or a smaller wb_fft_batch that divides the mesh - the largest that fits now is "
                       f"{x(alt)} (about {batch_bytes(int(np.prod(alt)), num_wann, arrays) / 1e9:.1f} GB)"
                       if alt is not None else "; no batch dividing the mesh fits now")
            raise NotEnoughMemory(
                f"Not enough memory for WannierBerri: the FFT batch "
                + ("given (wb_fft_batch) " if batch is not None else "of this refined calculation ")
                + size + smaller + ". With adaptive refinement the result depends on the batch (by a few S/cm), so "
                "it is not changed to fit.")
        raise NotEnoughMemory(f"Not enough memory for WannierBerri: even the smallest batch considered {size}; or use "
                              "the tb route or a model with fewer Wannier functions.")
    return p


REBUILT_FILE = "prayoga_rebuilt.json"


def set_aside(cache):
    """A cache that cannot be read (no "done", or no saved k-grid: built before eba989c) is renamed aside to
    <cache>.stale-<UTC time> - the newest one kept, older stale copies of the same cache removed - instead of being
    deleted; returns what to record ({reason, old_copy, at}) or None when there was nothing there."""
    import glob
    import shutil
    import time
    if not cache or not os.path.isdir(cache):
        return None
    reason = ("no saved k-grid (built before the grid was kept)" if os.path.exists(os.path.join(cache, "done"))
              else "incomplete (no done marker)")
    at = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    for old in glob.glob(glob.escape(cache) + ".stale-*"):
        shutil.rmtree(old, ignore_errors=True)
    stale = f"{cache}.stale-{at}"
    try:
        os.rename(cache, stale)
    except OSError:
        shutil.rmtree(cache, ignore_errors=True)
        return {"reason": reason, "old_copy": None, "at": at}
    return {"reason": reason, "old_copy": os.path.basename(stale), "at": at}


def cache_info(cache, cached: bool) -> dict:
    """What a result records of its w90 cache: read (cached) or built now, the WannierBerri that built it ("" = 1.x
    before the version was written), and when it was rebuilt from an unreadable one (old copy kept)."""
    import json
    info = {"cached": bool(cached), "built_by": None, "rebuilt": None}
    if cache and os.path.exists(os.path.join(cache, "done")):
        with open(os.path.join(cache, "done")) as fh:
            words = fh.read().split()
        info["built_by"] = words[1] if len(words) >= 2 and words[0] == "wannierberri" else ""
    if cache and os.path.exists(os.path.join(cache, REBUILT_FILE)):
        try:
            with open(os.path.join(cache, REBUILT_FILE)) as fh:
                info["rebuilt"] = json.load(fh)
        except (OSError, ValueError):
            pass
    return info


class NotAvailable(Exception):
    """Something this driver does not do (symmetrisation switched off, WannierBerri missing)."""


def status() -> dict:
    """{ok, version, flavour, message} of the installed WannierBerri (the shim's)."""
    return compat.status()


def _sha256(path, h=None):
    h = h or hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h


def system_key(req: dict) -> str:
    """Which loaded system a "load" request means: the tb route by the content of its files (written anew in every
    job's folder), the w90 route by its cache folder or its files, with the R matrices it reads."""
    route = req.get("route", "tb")
    mats = ",".join(req.get("matrices") or ["*"])
    if route == "tb":
        h = hashlib.sha256(b"tb")
        for k in ("tb", "centres", "spin"):
            if req.get(k):
                _sha256(req[k], h)
            h.update(b"|")
        return f"tb:{h.hexdigest()[:24]}:{mats}"
    w = req.get("w90") or {}
    where = w.get("cache") or w.get("dir") or w.get("zip")
    return f"w90:{where}:{w.get('seed')}:{mats}"


class Loaded:
    """One WannierBerri system and what was done with it: its output (the printout of every call), the last grid
    run's memory plan, its symmetrisation."""

    def __init__(self, key: str, route: str):
        self.key, self.route = key, route
        self.dir = tempfile.mkdtemp(prefix="prayoga-wb-sys-")        # WannierBerri's own output files
        self.system = None
        self.cached = False
        self.cache_built_by = None                   # w90 route: the WannierBerri version that built its cache
        self.cache_info = None                       # w90 route: cache_info()
        self.efermi = 0.0
        self.output = ""
        self.memory = None
        self.symmetry = {"symmetrised": False, "group": None, "note": None}
        self.in_use = 0

    def call(self, ctx, fn, *a, **kw):
        """One WannierBerri call: stoppable (``interruptible`` with the request's cancel check), its printout kept."""
        buf = io.StringIO()
        with _LOCK:
            try:
                with interruptible(ctx.check if ctx is not None else (lambda: None), every=0.5):
                    with contextlib.redirect_stdout(buf):
                        return fn(*a, **kw)
            finally:
                self.output += buf.getvalue()

    def out(self, name: str) -> str:
        return os.path.join(self.dir, name)

    @property
    def num_wann(self) -> int:
        return int(self.system.num_wann)

    def close(self):
        self.system = None
        shutil.rmtree(self.dir, ignore_errors=True)


class Systems:
    """The loaded systems: every one in use, and up to ``keep`` released ones (least recently used goes first)."""

    def __init__(self, keep: int | None = None):
        if keep is None:
            try:
                keep = int(os.environ.get("PRAYOGA_WB_KEEP", "1"))
            except ValueError:
                keep = 1
        self.keep = max(0, keep)
        self.items: "collections.OrderedDict[str, Loaded]" = collections.OrderedDict()

    def get(self, key: str) -> Loaded:
        s = self.items.get(key)
        if s is None:
            raise KeyError(f"no loaded system {key!r} (load it first; the driver may have been restarted)")
        self.items.move_to_end(key)
        return s

    def released(self):
        return [k for k, s in self.items.items() if s.in_use <= 0]

    def evict(self, room: int = 0) -> list:
        """Drop released systems until at most keep - room of them are left; returns the keys dropped."""
        gone = []
        free = self.released()
        while free and len(free) > max(self.keep - room, 0):
            k = free.pop(0)
            self.items.pop(k).close()
            gone.append(k)
        return gone

    def clear(self):
        for s in self.items.values():
            s.close()
        self.items.clear()


SYSTEMS = Systems()


def _set_spin_tb(loaded: Loaded, spin_file: str):
    """SS_R of a tb system from PRAYOGA's spin.npz (R: (n, 3) int, blocks: (n, D, D, 3)): the model's sigma(R)."""
    sys_ = loaded.system
    with np.load(spin_file) as z:
        Rs, blocks = np.asarray(z["R"], int), np.asarray(z["blocks"], complex)
    D = loaded.num_wann
    SS = np.zeros((sys_.rvec.nRvec, D, D, 3), complex)
    for R, b in zip(Rs, blocks):
        SS[sys_.rvec.iR(tuple(int(x) for x in R))] = b
    sys_.set_R_mat("SS", SS, reset=True)


def op_load(ctx) -> dict:
    """{route, tb, centres, spin | w90: {dir | zip, seed, cache, efermi}, matrices} -> {key, num_wann, cached,
    efermi, reused, evicted, output, real_lattice, cache_built_by}. A system already loaded with the same key is reused."""
    req = ctx.req
    st = status()
    if not st["ok"]:
        raise NotAvailable(st["message"] or "WannierBerri is not available")
    route = req.get("route", "tb")
    if route not in ("tb", "w90"):
        raise ValueError(f"route: tb or w90, not {route!r}")
    key = system_key(req)
    if key in SYSTEMS.items:
        s = SYSTEMS.get(key)
        s.in_use += 1
        return {"key": key, "num_wann": s.num_wann, "cached": s.cached, "efermi": s.efermi, "reused": True,
                "evicted": [], "output": "", "real_lattice": _lattice(s), "cache_built_by": s.cache_built_by,
                "cache_info": s.cache_info}
    evicted = SYSTEMS.evict(room=1)                       # free the memory before the new system is read
    s = Loaded(key, route)
    try:
        if route == "w90":
            w = dict(req.get("w90") or {})
            s.system, s.cached = s.call(ctx, w90_system, w, None, req.get("matrices"))
            s.cache_built_by = cache_built_by(w.get("cache"))
            s.cache_info = cache_info(w.get("cache"), s.cached)
            s.efermi = float(w.get("efermi") or 0.0)
        else:
            centres = np.load(req["centres"]) if req.get("centres") else None
            s.system = s.call(ctx, compat.system_tb, req["tb"], centres, berry=True)
            if req.get("spin"):
                _set_spin_tb(s, req["spin"])
    except BaseException:
        s.close()
        raise
    s.in_use = 1
    SYSTEMS.items[key] = s
    out, s.output = s.output, ""
    return {"key": key, "num_wann": s.num_wann, "cached": s.cached, "efermi": s.efermi, "reused": False,
            "evicted": evicted, "output": out, "real_lattice": _lattice(s), "cache_built_by": s.cache_built_by,
                "cache_info": s.cache_info}


def _lattice(s: Loaded):
    lat = getattr(s.system, "real_lattice", None)
    return None if lat is None else np.asarray(lat, float).tolist()


def op_release(ctx) -> dict:
    """A job is done with a system: it stays loaded for the next one (up to PRAYOGA_WB_KEEP released systems)."""
    key = ctx.req.get("key")
    s = SYSTEMS.items.get(key)
    if s is not None:
        s.in_use = max(0, s.in_use - 1)
    return {"key": key, "kept": key in SYSTEMS.items and key not in SYSTEMS.evict(), "loaded": list(SYSTEMS.items)}


def op_unload(ctx) -> dict:
    """Drop one system now (key) or every released one (no key)."""
    key = ctx.req.get("key")
    if key is None:
        keep, SYSTEMS.keep = SYSTEMS.keep, 0
        try:
            gone = SYSTEMS.evict()
        finally:
            SYSTEMS.keep = keep
        return {"unloaded": gone}
    s = SYSTEMS.items.pop(key, None)
    if s is not None:
        s.close()
    return {"unloaded": [key] if s is not None else []}


def op_symmetrise(ctx) -> dict:
    """System_R.symmetrize with PRAYOGA's symmetrisation input (symmetry_from_recipes): the functions reordered, then
    symmetrised by element with the moments. Refused while prayoga_wb.SYMMETRISATION is off."""
    if not SYMMETRISATION:
        raise NotAvailable(f"symmetrisation is off in this version: {SYMMETRISATION_REASON}")
    s = SYSTEMS.get(ctx.req["key"])
    sym = ctx.req.get("sym") or {}
    if sym.get("order"):
        s.call(ctx, s.system.reorder, list(sym["order"]))
    s.call(ctx, s.system.symmetrize, proj=list(sym["proj"]), positions=np.asarray(sym["positions"], float),
           atom_name=list(sym["atom_name"]), soc=bool(sym.get("soc")),
           magmom=np.asarray(sym["magmom"], float) if sym.get("magmom") is not None else None)
    s.symmetry = {"symmetrised": True, "reordered": bool(sym.get("order")), "proj": list(sym["proj"])}
    # a symmetrised system is another system: under a new key, so a later load of the files never gets it
    new_key = f"{s.key}:symmetrised"
    SYSTEMS.items.pop(s.key, None)
    s.key = new_key
    SYSTEMS.items[new_key] = s
    out, s.output = s.output, ""
    return {**s.symmetry, "key": new_key, "output": out}


CHUNK = 64      # k-points per WannierBerri call: its 1.7 release matches path points to results in O(N²)


def op_tabulate(ctx) -> dict:
    """{key, k (a .npy of fractional k-points, (n, 3)), name, shape, kwargs_formula, degen, out (.npy)}: the
    per-band quantity (n, num_wann, *shape), in chunks of CHUNK points with progress."""
    req = ctx.req
    s = SYSTEMS.get(req["key"])
    k_frac = np.asarray(np.load(req["k"]), float).reshape(-1, 3)
    name, shape = req["name"], tuple(req.get("shape") or ())
    kwargs_formula, degen = req.get("kwargs_formula"), req.get("degen")
    out = []
    for start in range(0, len(k_frac), CHUNK):
        ctx.check()
        part = k_frac[start:start + CHUNK]

        def go(part=part):
            path = compat.path_k_list(s.system, part)
            return np.asarray(compat.tabulate_path(s.system, path, name, fout_name=s.out(name.lower()),
                                                   kwargs_formula=kwargs_formula, degen_thresh=degen), float)
        data = s.call(ctx, go)
        if data.shape != (len(part), s.num_wann) + shape:
            raise ValueError(f"WannierBerri returned a {name} array of shape {data.shape} for {len(part)} k-points "
                             f"and {s.num_wann} bands.")
        out.append(data)
        ctx.progress(min(1.0, (start + len(part)) / max(len(k_frac), 1)), f"{name}: {start + len(part)} of "
                     f"{len(k_frac)} k-points")
    result = np.concatenate(out, axis=0) if out else np.zeros((0, s.num_wann) + shape)
    np.save(req["out"], result)
    text, s.output = s.output, ""
    return {"out": req["out"], "shape": list(result.shape), "output": text}


def plan(s: Loaded, nk, arrays: float, batch=None, refine: int = 0):
    """plan_for on the loaded system (the batch rules there)."""
    return plan_for(s.system, nk, arrays, batch=batch, refine=refine)


def _jsonable(x):
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, np.generic):
        return x.item()
    if isinstance(x, float) and not np.isfinite(x):
        return None
    return x


def op_static(ctx) -> dict:
    """{key, name: AHC | SHC, nk, efermi (relative to the model's E_F; the w90 route adds the run's), kT, degen,
    refine, symmetrize, spin_current (SHC), out (.npy)}: AHC -> sigma (n_E, 3) in S/cm; SHC -> sigma (n_E, 3, 3, 3)
    in (hbar/e) S/cm with the native sign. Returns {out, mesh, memory, unit_note, fine_grid,
    refined_batches (the K-points the refinement divided, prayoga_wb.refinement), refined_record (how / why not)}."""
    req = ctx.req
    s = SYSTEMS.get(req["key"])
    name = req["name"]
    if name not in ("AHC", "SHC"):
        raise ValueError(f"static: AHC or SHC, not {name!r}")
    nk = [int(x) for x in req["nk"]]
    efermi = np.asarray(req["efermi"], float)
    kT, degen, refine = float(req.get("kT") or 0.0), float(req.get("degen", 1e-4)), int(req.get("refine") or 0)
    formula = {"spin_current_type": req.get("spin_current") or "simple"} if name == "SHC" else None
    E_fine, pick = (fine_grid(efermi, kT), None) if kT > 0 else uniform_energies(efermi)
    key = name if name == "AHC" else f"{name}:{formula['spin_current_type']}"
    arrays = BATCH_ARRAYS.get(key, max(BATCH_ARRAYS.values()))
    ctx.progress(0.0, f"{name}: planning the grid")

    def go():
        p = plan(s, nk, arrays, batch=req.get("batch"), refine=refine)
        s.memory = p
        if p is None:
            grid = compat.grid(s.system, list(nk))
        else:
            grid = compat._wb().Grid(s.system, NKFFT=p["nkfft"], NKdiv=p["nkdiv"])
        exact_mesh(grid, nk)
        cls = getattr(compat._wb().calculators.static, name)
        kw = {"Efermi": E_fine + s.efermi, "degen_thresh": degen}
        if formula:
            kw["kwargs_formula"] = formula
        with refinement.recorder(refine > 0) as rec:            # which batches the refinement chose
            res = compat.run(s.system, grid, {name: cls(**kw)}, fout_name=s.out(name.lower()), adpt_num_iter=refine,
                             symmetrize=bool(req.get("symmetrize")))
        return compat.result_array(res, name), getattr(grid, "dense", None), rec
    out, dense, rec = s.call(ctx, go)
    out = np.asarray(out, float).reshape((len(E_fine),) + np.asarray(out).shape[1:])
    if kT > 0:
        out = fermi_smooth(E_fine, out, kT, efermi)
    elif pick is not None:                                # an uneven list, run on a uniform grid holding it
        out = out[pick]
    mesh = [int(x) for x in np.asarray(dense).ravel()] if dense is not None else nk
    scale, note = ahc_scale(compat._wb())
    if name == "AHC":
        sigma = out.reshape(len(efermi), -1) * scale
    else:
        sigma = out.reshape(len(efermi), 3, 3, 3) * scale * SHC_SIGN
    np.save(req["out"], sigma)
    ctx.progress(1.0, f"{name}: done")
    text, s.output = s.output, ""
    return {"out": req["out"], "shape": list(sigma.shape), "mesh": mesh, "memory": _jsonable(s.memory),
            "symmetrised": bool(s.symmetry.get("symmetrised")),
            "unit_note": note, "fine_grid": bool(kT > 0), "output": text,
            "refined_batches": rec["batches"], "refined_record": rec["note"]}


def constants() -> dict:
    """The numbers PRAYOGA must agree with (tests/test_wb_regression.py compares them with its own)."""
    return {"e2_over_hbar": E2_OVER_HBAR, "shc_sign": SHC_SIGN, "spin_berry_scale": SPIN_BERRY_SCALE,
            "batch_arrays": BATCH_ARRAYS, "memory_safety": MEMORY_SAFETY, "memory_fraction": MEMORY_FRACTION,
            "nkfft_file": NKFFT_FILE, "r_matrices": {str(k): list(v) for k, v in R_MATRICES.items()},
            "max_batches": MAX_BATCHES, "chunk": CHUNK}


OPS = {"load": op_load, "release": op_release, "unload": op_unload, "symmetrise": op_symmetrise,
       "tabulate": op_tabulate, "static": op_static}
