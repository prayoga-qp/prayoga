# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The WannierBerri engine as Properties uses it: a session on the separate program prayoga-wb (wbdriver/,
GPL-2.0-or-later), the only way PRAYOGA runs WannierBerri (the in-process engine was removed in step 6 of
wannierberri-separate-process-plan.md, 28 Nov 2026; PRAYOGA_WB_BACKEND=inprocess is refused with that reason).

* ``session(kernel, check=..., route=, w90=, spin=, matrices=, mesh=)``: a context manager giving a RemoteSession
  (symmetrise, ahc, shc, tabulate, berry_curvature, spin_berry; files, memory, symmetry, cached, efermi, output).
  ``check`` is the job's cancel / time-limit check: it goes into every request (the driver stops the request; one
  that does not stop is killed with its process group).
* ``status(refresh=False)``: {ok, version, flavour, message, driver} for the registry and the forms. The driver's own
  status when this process runs one; otherwise ``python -m prayoga_wb status``, a program that exits at once, so the
  API never keeps a driver running only to answer this.

PRAYOGA's side does what needs PRAYOGA's own formats: writing the model's files (wbclient.write_tb_inputs), the route
and spin-current rules, the symmetrisation input from the recipes and the moment check (engines.wannierberri). The
driver does every WannierBerri call. Arrays cross as .npy files in a temporary folder of this process.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading

import numpy as np

REMOVED_BACKEND = ("PRAYOGA_WB_BACKEND={b}: the in-process WannierBerri engine was removed in PRAYOGA v1.0 (WannierBerri is "
                   "GPL-2.0-only and runs only in the separate program prayoga-wb); unset PRAYOGA_WB_BACKEND")
_STATUS: dict = {}
_STATUS_LOCK = threading.Lock()
NOT_INSTALLED = ("prayoga-wb, the separate WannierBerri program, is not available here: install it next to "
                 "prayoga-core (pip install ./wbdriver from a PRAYOGA checkout, or pip install prayoga-wb)")


def backend() -> str:
    """Always "driver"; an old PRAYOGA_WB_BACKEND (inprocess) is refused with the reason."""
    b = (os.environ.get("PRAYOGA_WB_BACKEND") or "driver").strip().lower()
    if b != "driver":
        raise ValueError(REMOVED_BACKEND.format(b=b))
    return b


# -- status ----------------------------------------------------------------------------------------------------------
def _properties_message(st: dict) -> dict:
    st = dict(st)
    if not st.get("ok") and st.get("message"):
        st["message"] = st["message"].replace("SKFitter needs", "Properties needs")
    return st


def _driver_status() -> dict:
    from . import wbclient as W
    d = W._DRIVER
    if d is not None and W._DRIVER_PID == os.getpid() and d.alive():
        try:
            r = d.request("status", timeout=W.START_TIMEOUT_S)
            return _merge(r["engine"], r.get("version"), r.get("protocol"))
        except W.DriverError:
            pass
    python = os.environ.get("PRAYOGA_WB_PYTHON") or sys.executable
    try:
        here = tempfile.mkdtemp(prefix="prayoga-wb-status-")       # its working folder (WannierBerri 26.x's log)
        try:
            p = subprocess.run([python, "-m", "prayoga_wb", "status"], env=W._child_env(), capture_output=True,
                               timeout=W.START_TIMEOUT_S, cwd=here)
        finally:
            shutil.rmtree(here, ignore_errors=True)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "version": None, "flavour": None, "driver": None, "message": f"{NOT_INSTALLED} ({exc})."}
    text = p.stdout.decode("utf-8", "replace").strip()
    try:
        r = json.loads(text[text.index("{"):])
    except ValueError:
        err = p.stderr.decode("utf-8", "replace").strip().splitlines()
        return {"ok": False, "version": None, "flavour": None, "driver": None,
                "message": f"{NOT_INSTALLED} ({err[-1] if err else 'exit code ' + str(p.returncode)})."}
    return _merge(r.get("engine") or {}, r.get("version"), r.get("protocol"))


def _merge(eng: dict, version, protocol) -> dict:
    from . import wbclient as W
    st = {"ok": bool(eng.get("ok")), "version": eng.get("version"), "flavour": eng.get("flavour"),
          "message": eng.get("message") or "", "driver": version,
          "einsum": eng.get("einsum") or {"mode": "WannierBerri default", "patched_modules": 0,
                                          "reason": f"prayoga-wb {version} does not report it"},
          "threads": eng.get("threads")}
    if protocol != W.PROTOCOL:
        st.update(ok=False, message=f"prayoga-wb {version} speaks protocol {protocol}, this PRAYOGA protocol "
                                    f"{W.PROTOCOL}: install the prayoga-wb of the same version")
    return _properties_message(st)


def status(refresh: bool = False) -> dict:
    """{ok, version (WannierBerri's), flavour, message, driver (prayoga-wb's version)}."""
    try:
        b = backend()
    except ValueError as exc:
        return {"ok": False, "version": None, "flavour": None, "driver": None, "message": str(exc)}
    with _STATUS_LOCK:
        if refresh or b not in _STATUS:
            _STATUS[b] = _driver_status()
        return dict(_STATUS[b])


# -- sessions --------------------------------------------------------------------------------------------------------
@contextlib.contextmanager
def session(kernel, *, check=None, **kw):
    """A WannierBerri session on prayoga-wb (module docstring)."""
    backend()
    with RemoteSession(kernel, check=check, **kw) as s:
        yield s


def _error(exc):
    """A driver error as the exception Properties raises: NotEnoughMemory keeps its type (a ValueError), the others
    become ValueError with the driver's message (the job's own message, not an internal error)."""
    from . import wannierberri as wbe
    from . import wbclient as W
    text = str(exc)
    for prefix in ("NotEnoughMemory: ", "ValueError: ", "NotAvailable: "):
        if text.startswith(prefix):
            text = text[len(prefix):]
    if isinstance(exc, W.DriverError) and exc.kind == "NotEnoughMemory":
        return wbe.NotEnoughMemory(text)
    if isinstance(exc, (W.DriverStopped, W.DriverUnavailable)):
        return RuntimeError(text)
    return ValueError(text)


W90_KEYS = ("dir", "zip", "seed", "cache", "efermi")


class RemoteSession:
    """The model (route tb) or its Wannier run's files (route w90) as a system loaded in prayoga-wb. Input and output
    files in a temporary folder of this process."""

    def __init__(self, kernel, mesh=None, *, route: str = "tb", w90=None, spin: bool = False, log=None, matrices=None,
                 check=None):
        from . import wbclient as W
        st = status()
        if not st["ok"]:
            raise ValueError(st["message"] or "WannierBerri is not available.")
        self.kernel, self.route, self.w90 = kernel, route, w90 or {}
        self.check = check
        self.driver = W.driver()
        self._tmp = tempfile.mkdtemp(prefix="prayoga-wbc-")
        self.dir = self._tmp
        self.output = ""
        self.memory = None
        self.refined = None                                 # the last static run's refined K-points (driver)
        self.symmetry = {"symmetrised": False, "group": None, "note": None}
        self.efermi = 0.0
        self.key = None
        self._n = 0
        self._pid = None
        try:
            if route == "w90":
                self.files = {"mesh": None, "error": 0.0}
                w = {k: self.w90[k] for k in W90_KEYS if self.w90.get(k) is not None}
                for k in ("dir", "zip", "cache"):             # the driver runs in a folder of its own
                    if w.get(k):
                        w[k] = os.path.abspath(w[k])
                args = {"route": "w90", "w90": w}
            else:
                self.files = W.write_tb_inputs(kernel, self.dir, mesh=mesh, spin=spin)
                args = {"route": "tb", "tb": self.files["tb"], "centres": self.files["centres"],
                        "spin": self.files["spin"]}
            r = self._request("load", matrices=list(matrices) if matrices is not None else None, **args)
        except BaseException:
            shutil.rmtree(self._tmp, ignore_errors=True)
            raise
        self.key, self.num_wann, self.cached = r["key"], r["num_wann"], r["cached"]
        self.cache_built_by = r.get("cache_built_by")  # w90: the WannierBerri that built the cache ("" = 1.x, before)
        self.cache_info = r.get("cache_info")          # w90: read / built, by which WannierBerri, rebuilt from what
        self._pid = self.driver.proc.pid                 # the driver that holds the system
        self.real_lattice = r.get("real_lattice")
        if route == "w90":
            self.efermi = float(self.w90.get("efermi") or 0.0)
        self.output += r.get("output") or ""

    def _gone(self) -> bool:
        """The driver that loaded this session's system has stopped (killed, crashed, out of memory)."""
        p = self.driver.proc
        return p is None or p.pid != self._pid or p.poll() is not None

    def _request(self, op, progress=None, check=None, **args):
        from . import wbclient as W
        if op != "load" and self._gone():               # never start a new driver for a system it does not have
            p = self.driver.proc
            raise RuntimeError(W.stop_message(p.poll() if p is not None and p.pid == self._pid else None)
                               + " - this calculation's system was in it")
        try:
            return self.driver.request(op, progress=progress, check=check or self.check, **args)
        except W.DriverError as exc:
            raise _error(exc) from None

    def _path(self, name):
        self._n += 1
        return os.path.join(self.dir, f"{self._n:03d}_{name}.npy")

    # -- symmetrisation (PRAYOGA decides and describes; the driver symmetrises, when its switch is on) ---------------
    def symmetrise(self, how: str = "auto") -> dict:
        from . import wb_symmetry
        if how == "off":
            self.symmetry = {"symmetrised": False, "group": None, "note": "symmetrisation off"}
            return self.symmetry
        if self.route != "w90":
            self.symmetry = {"symmetrised": False, "group": None, "note": "not symmetrised (tb route)"}
            return self.symmetry
        if not wb_symmetry.available():                    # PRAYOGA v1.0: never symmetrised (irrep's licence)
            self.symmetry = {"symmetrised": False, "group": None, "note": wb_symmetry.not_applied(how)}
            return self.symmetry
        self.symmetry = self.apply_symmetry(self.w90.get("symmetry") or {})
        return self.symmetry

    def apply_symmetry(self, sym: dict) -> dict:
        """Symmetrise the loaded system (when the switches allow): never raises; a refusal leaves the system as it was and
    says why."""
        from . import wannierberri as wbe
        base = {"symmetrised": False, "group": None, "note": None, "spinor_order": wbe.SPINOR_ORDER,
                "atom_names": "elements (moments tell the sublattices apart)"}
        if sym.get("unusable"):
            return {**base, "note": f"not symmetrised: {sym['unusable']}"}
        if not sym.get("proj"):
            return {**base, "note": "not symmetrised: the run's projections are not known"}
        if sym.get("num_wann") and int(sym["num_wann"]) != int(self.num_wann):
            return {**base, "note": f"not symmetrised: the projections give {sym['num_wann']} functions, the run has "
                                    f"{self.num_wann}"}
        moments = wbe.moment_check(sym["magmom"], sym["final_moments"]) if sym.get("final_moments") and \
            sym.get("magmom") and len(sym["final_moments"]) == len(sym["magmom"]) else None
        base["moments"] = moments or {"final": None, "warning": None,
                                      "note": "the converged moments are not known: the starting ones are assumed"}
        try:
            group = wbe.describe_group(sym, self.real_lattice)
        except Exception as exc:  # noqa: BLE001
            group = {"text": None, "error": str(exc)}
        plain = {k: sym[k] for k in ("proj", "positions", "atom_name", "soc", "magmom", "order") if k in sym}
        try:
            r = self._request("symmetrise", key=self.key, sym=json.loads(json.dumps(plain, default=_plain)))
        except Exception as exc:  # noqa: BLE001  (the result stands unsymmetrised, and says so)
            return {**base, "note": f"not symmetrised: {exc}"}
        self.key = r.get("key") or self.key
        self.output += r.get("output") or ""
        return {**base, "symmetrised": True, "group": group.get("text"), "group_info": group,
                "reordered": bool(sym.get("order")), "proj": list(sym["proj"])}

    # -- calculations ----------------------------------------------------------------------------------------------
    CHUNK = 64

    def tabulate(self, k_frac, name: str, shape: tuple, kwargs_formula=None, degen=None, progress=None, check=None):
        k_frac = np.asarray(k_frac, float).reshape(-1, 3)
        kf, out = self._path("k"), self._path(name.lower())
        np.save(kf, k_frac)
        r = self._request("tabulate", key=self.key, k=kf, name=name, shape=list(shape), kwargs_formula=kwargs_formula,
                          degen=degen, out=out, check=check,
                          progress=(lambda f, _t: progress(f)) if progress else None)
        self.output += r.get("output") or ""
        data = np.load(out)
        if data.shape != (len(k_frac), self.kernel.D) + tuple(shape):
            raise ValueError(f"WannierBerri returned a {name} array of shape {data.shape} for {len(k_frac)} "
                             f"k-points and {self.kernel.D} bands.")
        return data

    def berry_curvature(self, k_frac, component, progress=None, check=None):
        axis = {"x": 0, "y": 1, "z": 2}[component]
        return self.tabulate(k_frac, "BerryCurvature", (3,), progress=progress, check=check)[:, :, axis]

    def spin_berry(self, k_frac, spin_current="simple", degen=None, progress=None, check=None):
        from .wannierberri import SPIN_BERRY_SCALE
        t = self.tabulate(k_frac, "SpinBerry", (3, 3, 3), kwargs_formula={"spin_current_type": spin_current},
                          degen=degen, progress=progress, check=check)
        return t * SPIN_BERRY_SCALE

    def _static(self, name, nk, efermi, *, kT=0.0, degen=1e-4, refine=0, symmetrize=False, spin_current=None,
                batch=None):
        out = self._path(name.lower())
        r = self._request("static", key=self.key, name=name, nk=[int(x) for x in nk],
                          efermi=[float(x) for x in np.asarray(efermi, float)], kT=float(kT), degen=float(degen),
                          refine=int(refine), symmetrize=bool(symmetrize), spin_current=spin_current, out=out,
                          batch=None if batch is None else [int(x) for x in batch])
        self.output += r.get("output") or ""
        m = r.get("memory")
        if m is not None and m.get("budget") is None:
            m["budget"] = float("inf")                     # JSON has no infinity: "unknown" budget
        self.memory = m
        self.refined = {"batches": r.get("refined_batches") or [], "record": r.get("refined_record")}
        return np.load(out), tuple(int(x) for x in r["mesh"]), r.get("unit_note")

    def ahc(self, nk, efermi, *, kT=0.0, degen=1e-4, refine=0, symmetrize=False, batch=None):
        """(σ_yz, σ_zx, σ_xy (n_E, 3) in S/cm, the k-mesh WannierBerri used, a note on its units or None)."""
        return self._static("AHC", nk, efermi, kT=kT, degen=degen, refine=refine, symmetrize=symmetrize, batch=batch)

    def shc(self, nk, efermi, *, spin_current="simple", kT=0.0, degen=1e-4, refine=0, symmetrize=False, batch=None):
        """The spin Hall tensor sigma[E, current, field, spin] in (hbar/e) S/cm with the native sign; mesh; note."""
        return self._static("SHC", nk, efermi, kT=kT, degen=degen, refine=refine, symmetrize=symmetrize,
                            spin_current=spin_current, batch=batch)

    def close(self):
        from . import wbclient as W
        if self.key is not None and not self._gone():
            try:
                self.driver.request("release", key=self.key, timeout=60)
            except W.DriverError:
                pass
            self.key = None
        shutil.rmtree(self._tmp, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def _plain(x):
    if isinstance(x, np.ndarray):
        return x.tolist()
    if isinstance(x, np.generic):
        return x.item()
    raise TypeError(type(x).__name__)
