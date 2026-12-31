# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""PRAYOGA's side of the WannierBerri boundary: start, reuse, cancel and stop the separate program prayoga-wb.

WannierBerri is GPL-2.0-only and is never imported into PRAYOGA. prayoga-wb (wbdriver/, GPL-2.0-or-later) runs it in
its own process; this module talks to it only through JSON lines on the program's standard input / output
(prayoga_wb.protocol - the format is restated here, nothing is imported from it) and files.

* One driver per PRAYOGA process (a Celery worker child, the API in eager mode, a script), started on first use and
  reused by the next requests; a driver that has died is replaced by a new one on the next request.
* ``request(op, ..., progress=, check=)``: sends one request and waits for its end. ``progress(fraction, text)`` gets
  the driver's progress lines; ``check()`` is PRAYOGA's job check (it raises when the job is cancelled or out of
  time): when it raises, the driver is asked to stop the request ("cancel"); if it has not ended the request within
  ``grace_s`` (default 10 s), the driver is killed with its whole process group (POSIX: killpg; Windows: taskkill /T
  /F on a process started in a new process group) and the original exception is raised.
* A driver that exits mid-request fails that request only: DriverStopped("The WannierBerri driver stopped (exit code
  N / signal S)"), with "most likely out of memory" for SIGKILL / exit 137.
* The driver's standard error (WannierBerri's own output) goes to ``log_path`` (the job's log folder) or is dropped.
* Which interpreter: PRAYOGA_WB_PYTHON (another venv) or this one. Where prayoga_wb is: installed (pip install
  ./wbdriver), or the repository's wbdriver/ folder (a source checkout; PRAYOGA_WB_PATH overrides), put on the
  child's PYTHONPATH only.
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from typing import Callable, Optional

PROTOCOL = 1                    # the protocol version this PRAYOGA speaks (prayoga_wb.PROTOCOL must match)
GRACE_S = 10.0                  # how long a cancelled request may take to end before the driver is killed
START_TIMEOUT_S = 120.0         # first start can import numpy / numba / WannierBerri
_REPO_WBDRIVER = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "wbdriver"))


class DriverError(RuntimeError):
    """A request ended with an error from the driver; ``kind`` is its type (BadRequest, NotAvailable, ...)."""

    def __init__(self, message: str, kind: str = "Failed"):
        super().__init__(message)
        self.kind = kind


class DriverStopped(DriverError):
    """The driver process ended (crashed, killed, out of memory) before the request did."""

    def __init__(self, message: str):
        super().__init__(message, "Stopped")


class DriverUnavailable(DriverError):
    """prayoga-wb cannot be started here (not installed, wrong protocol)."""

    def __init__(self, message: str):
        super().__init__(message, "NotAvailable")


def _child_env(extra: Optional[dict] = None) -> dict:
    env = dict(os.environ)
    path = os.environ.get("PRAYOGA_WB_PATH") or (_REPO_WBDRIVER if os.path.isdir(os.path.join(_REPO_WBDRIVER, "prayoga_wb"))
                                                 else None)
    if path:
        env["PYTHONPATH"] = path + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONUNBUFFERED"] = "1"
    n = driver_threads({**os.environ, **(extra or {})})    # BLAS / OpenMP threads of the driver (one job each)
    if n:                                                   # 0: inherit this process's settings unchanged
        for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
            env[k] = str(n)
    env.update(extra or {})
    return env


def driver_threads(env: Optional[dict] = None) -> int:
    """PRAYOGA_WB_THREADS: the BLAS / OpenMP threads of each WannierBerri driver, i.e. of each WannierBerri job
    (default 1, so that WORKER_CONCURRENCY jobs use WORKER_CONCURRENCY cores; more speeds up the basis rotations).
    0 = inherit: the driver gets this process's OMP / OPENBLAS / MKL_NUM_THREADS as they are (unset: the libraries'
    default) - for comparisons with recorded numbers, since the thread count changes BLAS rounding and so, where
    refinement batches tie, a refined total."""
    try:
        n = int((env if env is not None else os.environ).get("PRAYOGA_WB_THREADS") or 1)
    except ValueError:
        n = 1
    return 0 if n == 0 else max(1, n)


def stop_message(code: Optional[int]) -> str:
    """How a driver's exit is described: exit code or signal, and the likely cause of a SIGKILL."""
    if code is None:
        return "The WannierBerri driver stopped"
    if code < 0:
        try:
            name = signal.Signals(-code).name
        except ValueError:
            name = f"signal {-code}"
        text = f"The WannierBerri driver stopped ({name})"
        killed = -code == getattr(signal, "SIGKILL", 9)
    else:
        text = f"The WannierBerri driver stopped (exit code {code})"
        killed = code == 137
    if killed:
        text += ": most likely out of memory (WORKER_MEMORY)"
    return text


class Driver:
    """One prayoga-wb process and the requests to it (one at a time)."""

    def __init__(self, python: Optional[str] = None, log_path: Optional[str] = None, env: Optional[dict] = None,
                 grace_s: float = GRACE_S, start_timeout: float = START_TIMEOUT_S):
        self.python = python or os.environ.get("PRAYOGA_WB_PYTHON") or sys.executable
        self.log_path, self.extra_env = log_path, env
        self.grace_s, self.start_timeout = grace_s, start_timeout
        self.proc: Optional[subprocess.Popen] = None
        self.cwd: Optional[str] = None                  # its working folder: private, removed when it stops
        self.info: dict = {}
        self._waiting: dict = {}
        self._lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._start_lock = threading.Lock()
        self._ready = threading.Event()
        self._log = None

    # -- life ------------------------------------------------------------------------------------------------------
    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self) -> dict:
        """Start the driver and check it speaks this protocol; returns its status. Threads that ask at once (an eager
        worker's jobs) get one driver: the first starts it, the others wait for it."""
        with self._start_lock:
            if self.alive():
                return self.info
            return self._start()

    def _start(self) -> dict:
        kw = {}
        if os.name == "nt":
            kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        else:
            kw["start_new_session"] = True                # its own process group: killed as one
        self._log = open(self.log_path, "ab") if self.log_path else subprocess.DEVNULL
        self._ready.clear()
        self._drop_cwd()                                 # a driver that died on its own left its folder
        self.cwd = tempfile.mkdtemp(prefix="prayoga-wb-run-")   # whatever lands in the current folder stays there
        try:
            self.proc = subprocess.Popen([self.python, "-m", "prayoga_wb", "serve"], stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=self._log, env=_child_env(self.extra_env),
                                         cwd=self.cwd, bufsize=0, **kw)
        except OSError as exc:
            raise DriverUnavailable(f"prayoga-wb cannot be started with {self.python}: {exc}") from exc
        threading.Thread(target=self._read, args=(self.proc,), name="prayoga-wb-client", daemon=True).start()
        deadline = time.monotonic() + self.start_timeout
        while not self._ready.wait(0.1):
            if self.proc.poll() is not None:
                code = self.proc.returncode
                self.proc = None
                raise DriverUnavailable(f"prayoga-wb did not start ({stop_message(code)}): install it next to "
                                        "prayoga-core (pip install ./wbdriver, or pip install prayoga-wb); its log: "
                                        f"{self.log_path or 'not kept'}")
            if time.monotonic() > deadline:
                self.kill()
                raise DriverUnavailable(f"prayoga-wb did not answer within {self.start_timeout:g} s")
        if self.info.get("protocol") != PROTOCOL:
            got = self.info.get("protocol")
            self.close()
            raise DriverUnavailable(f"prayoga-wb {self.info.get('version')} speaks protocol {got}, this PRAYOGA "
                                    f"protocol {PROTOCOL}: install the prayoga-wb of the same version")
        return self.info

    def close(self, timeout: float = 5.0) -> None:
        """Ask the driver to exit; kill it if it does not."""
        if not self.alive():
            self._cleanup()
            return
        try:
            self._send({"id": "shutdown", "op": "shutdown"})
            self.proc.stdin.close()
            self.proc.wait(timeout)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            self.kill()
        self._cleanup()

    def kill(self) -> None:
        """Kill the driver and everything it started (its process group). Only that driver's own folder and log are
        cleaned up: a kill from another thread (a watchdog) can end after the job has already started a new driver,
        whose folder must stay (it once removed it, and WannierBerri's import in the new driver failed: Errno 2)."""
        p, cwd, log = self.proc, self.cwd, self._log
        if p is None:
            return
        if p.poll() is None:
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, timeout=30)
                else:
                    os.killpg(p.pid, signal.SIGKILL)
            except (OSError, subprocess.SubprocessError):
                pass
            try:
                p.kill()
            except OSError:
                pass
            try:
                p.wait(30)
            except subprocess.TimeoutExpired:
                pass
        if log not in (None, subprocess.DEVNULL):      # this driver's log and folder only (a new driver may be starting)
            try:
                log.close()
            except OSError:
                pass
            if self._log is log:
                self._log = None
        if cwd:
            shutil.rmtree(cwd, ignore_errors=True)
            if self.cwd == cwd:
                self.cwd = None

    def _cleanup(self) -> None:
        if self._log not in (None, subprocess.DEVNULL):
            try:
                self._log.close()
            except OSError:
                pass
        self._log = None
        self._drop_cwd()

    def _drop_cwd(self) -> None:
        if self.cwd and (self.proc is None or self.proc.poll() is not None):
            shutil.rmtree(self.cwd, ignore_errors=True)
            self.cwd = None

    # -- messages --------------------------------------------------------------------------------------------------
    def _send(self, message: dict) -> None:
        data = json.dumps(message, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii") + b"\n"
        with self._send_lock:
            self.proc.stdin.write(data)
            self.proc.stdin.flush()

    def _read(self, proc: subprocess.Popen) -> None:
        for line in iter(proc.stdout.readline, b""):
            try:
                msg = json.loads(line.decode("utf-8"))
            except ValueError:
                continue                                  # cannot happen: stdout is the protocol's alone
            if msg.get("event") == "ready":
                self.info = {k: msg.get(k) for k in ("protocol", "version", "pid")}
                self._ready.set()
                continue
            with self._lock:
                q = self._waiting.get(msg.get("id"))
            if q is not None:
                q.put(msg)
        with self._lock:                                  # the driver's output closed: it has stopped
            for q in self._waiting.values():
                q.put(None)

    def request(self, op: str, progress: Optional[Callable[[float, str], None]] = None,
                check: Optional[Callable[[], None]] = None, timeout: Optional[float] = None, **args) -> dict:
        """Send one request and wait for its end: its result, or DriverError / DriverStopped. See the module."""
        if not self.alive():
            self.start()
        rid = uuid.uuid4().hex
        q: "queue.Queue" = queue.Queue()
        with self._lock:
            self._waiting[rid] = q
        try:
            try:
                self._send({"id": rid, "op": op, **args})
            except (OSError, ValueError) as exc:
                raise DriverStopped(stop_message(self.proc.poll() if self.proc else None)) from exc
            deadline = None if timeout is None else time.monotonic() + timeout
            next_check = 0.0
            while True:
                try:
                    msg = q.get(timeout=0.2)
                except queue.Empty:
                    msg = False
                if msg is None:                           # the driver stopped
                    try:
                        self.proc.wait(5)
                    except subprocess.TimeoutExpired:
                        pass
                    raise DriverStopped(stop_message(self.proc.poll()))
                now = time.monotonic()
                if now >= next_check:                     # the job check every 0.2 s, busy with progress or not
                    next_check = now + 0.2
                    if check is not None:
                        try:
                            check()
                        except BaseException:
                            self._cancel(rid, q)
                            raise
                    if deadline is not None and now > deadline:
                        self._cancel(rid, q)
                        raise DriverError(f"prayoga-wb did not answer {op} within {timeout:g} s", "Timeout")
                if msg is False:
                    continue
                if "progress" in msg:
                    if progress is not None:
                        progress(float(msg["progress"]), msg.get("text") or "")
                    continue
                if msg.get("ok"):
                    return msg.get("result") or {}
                err = msg.get("error") or {}
                raise DriverError(err.get("message") or "prayoga-wb failed", err.get("type") or "Failed")
        finally:
            with self._lock:
                self._waiting.pop(rid, None)

    def _cancel(self, rid: str, q: "queue.Queue") -> None:
        """Ask the driver to stop request ``rid``; kill it when the request has not ended within grace_s."""
        try:
            self._send({"id": rid + "-cancel", "op": "cancel", "target": rid})
        except (OSError, ValueError):
            self.kill()
            return
        deadline = time.monotonic() + self.grace_s
        while time.monotonic() < deadline:
            try:
                msg = q.get(timeout=0.2)
            except queue.Empty:
                continue
            if msg is None or "ok" in msg:                # ended (cancelled, done or stopped)
                return
        self.kill()


# -- one driver per process ---------------------------------------------------------------------------------------
_DRIVER: Optional[Driver] = None
_DRIVER_PID: Optional[int] = None
_GLOBAL_LOCK = threading.Lock()


def log_path() -> str:
    """Where this process's driver writes WannierBerri's own output: PRAYOGA_WB_LOG_DIR (else the temporary folder)
    /prayoga-wb-<pid>.log, appended to (one file per worker process; a driver restarted by the same process adds to
    it)."""
    import tempfile
    folder = os.environ.get("PRAYOGA_WB_LOG_DIR") or tempfile.gettempdir()
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, f"prayoga-wb-{os.getpid()}.log")


def driver(**kw) -> Driver:
    """This process's driver (a new one after a fork: a child never uses its parent's pipes)."""
    global _DRIVER, _DRIVER_PID
    with _GLOBAL_LOCK:
        if _DRIVER is None or _DRIVER_PID != os.getpid():
            kw.setdefault("log_path", log_path())
            _DRIVER, _DRIVER_PID = Driver(**kw), os.getpid()
        return _DRIVER


def shutdown() -> None:
    """Stop this process's driver (Celery worker_process_shutdown, atexit)."""
    global _DRIVER
    with _GLOBAL_LOCK:
        d, _DRIVER = _DRIVER, None
    if d is not None and _DRIVER_PID == os.getpid():
        d.close()


def status() -> dict:
    """The driver's status ({protocol, version, wannierberri: {ok, version, message}, symmetrisation, ...}), or
    {"ok": false, "message"} when it cannot be started."""
    try:
        return {"ok": True, **driver().request("status", timeout=START_TIMEOUT_S)}
    except DriverError as exc:
        return {"ok": False, "message": str(exc)}


# -- the inputs of a "load" request (PRAYOGA's side: the model's files; no WannierBerri here) ----------------------
def spin_blocks(kernel):
    """The model's sigma(R) for the tb route, as WannierBerri's SS_R takes it: (R vectors (n, 3), blocks (n, D, D, 3)).
    The spinor Wannier functions' own sigma(R) at every R where it is not zero (Kernel._spin_R), else the basis'
    sigma at R = 0 (as PRAYOGA's in-process engine set it before v1.0)."""
    import numpy as np
    D = kernel.D
    if kernel._spin_blocks:
        per_axis = [kernel._spin_R(np.eye(3)[a]) for a in range(3)]
        Rs, blocks = [], []
        for r, R in enumerate(kernel.R):
            if any(np.any(per_axis[a][r]) for a in range(3)):
                b = np.zeros((D, D, 3), complex)
                for a in range(3):
                    if np.any(per_axis[a][r]):
                        b[:, :, a] = per_axis[a][r]
                Rs.append([int(x) for x in R])
                blocks.append(b)
        return np.asarray(Rs, int).reshape(-1, 3), np.asarray(blocks, complex).reshape(-1, D, D, 3)
    ops = kernel.spin_operators()
    if ops is None:
        raise ValueError("This model has no spin (spinless): no spin operator.")
    return np.zeros((1, 3), int), np.stack(ops, axis=-1)[None]


def write_tb_inputs(kernel, directory: str, mesh=None, spin: bool = False, seed: str = "model") -> dict:
    """The files of a tb-route "load" request in ``directory``: ``<seed>_tb.dat`` (+ ``_centres.xyz``, for people),
    ``centres.npy`` (the exact centres the driver hands to WannierBerri) and, with ``spin``, ``spin.npz``. Returns
    {tb, centres, spin, mesh, error} (mesh / error: a non-orthogonal model's sampling, as write_tb says)."""
    import numpy as np
    from . import wannierberri as wbe                   # PRAYOGA's _tb.dat writer (no WannierBerri import)
    files = wbe.write_tb(kernel, directory, seed, mesh)
    centres = os.path.join(directory, "centres.npy")
    np.save(centres, np.asarray(files["centres"], float))
    out = {"tb": files["tb"], "centres": centres, "spin": None, "mesh": files["mesh"], "error": files["error"]}
    if spin:
        R, blocks = spin_blocks(kernel)
        out["spin"] = os.path.join(directory, "spin.npz")
        np.savez(out["spin"], R=R, blocks=blocks)
    return out


import atexit  # noqa: E402

atexit.register(shutdown)
