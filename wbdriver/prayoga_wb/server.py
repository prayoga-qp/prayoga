# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The service loop of prayoga-wb: ``python -m prayoga_wb serve``.

* Standard output belongs to the protocol only. WannierBerri (and numpy, numba, ...) print to standard output, so at
  start-up the driver keeps a private duplicate of file descriptor 1 for its messages and points descriptor 1 (and
  sys.stdout) at standard error, which PRAYOGA sends to the job's log. Whatever a library prints - through Python or
  from C - ends up in the log and can never corrupt a message.
* Standard input likewise: the protocol reads a private duplicate, and descriptor 0 / sys.stdin read /dev/null (a
  forked worker of WannierBerri's .mmn reader would otherwise wait for ever on the stdin lock the reader thread holds).
* A reader thread takes the lines from standard input: "cancel" is acted on at once (it sets the running request's
  cancel flag); every other request waits in order for the main thread, which runs one request at a time.
* The driver exits on "shutdown", when standard input closes (PRAYOGA has gone) and after PRAYOGA_WB_IDLE_S seconds
  (default 900) without a request.
* Threads: PRAYOGA starts the driver with its own OMP / OPENBLAS / MKL settings in the environment; the driver sets
  none of its own, so numbers are those of the same calculation in PRAYOGA's worker.
"""
from __future__ import annotations

import os
import queue
import sys
import threading
import time
import traceback

from . import PROTOCOL, SYMMETRISATION, SYMMETRISATION_REASON, __version__
from . import engine
from . import protocol as P

DEFAULT_IDLE_S = 900.0


class Cancelled(Exception):
    """The running request was cancelled (PRAYOGA sent "cancel")."""


class BadRequest(Exception):
    pass


class Context:
    """What an operation gets: its request, progress reporting, and the cancel check."""

    def __init__(self, server: "Server", req: dict):
        self.server, self.req, self.id = server, req, req.get("id")
        self.cancelled = threading.Event()

    def progress(self, fraction: float, text: str = "") -> None:
        self.server.send(P.progress(self.id, fraction, text))

    def check(self) -> None:
        """Raise Cancelled when PRAYOGA asked to stop this request (call between pieces of work)."""
        if self.cancelled.is_set():
            raise Cancelled("cancelled")


class Server:
    def __init__(self, out_fd: int, inp, idle_s: float = DEFAULT_IDLE_S, test_ops: bool = False):
        self._out = out_fd
        self._inp = inp
        self._lock = threading.Lock()
        self.idle_s = idle_s
        self.queue: "queue.Queue" = queue.Queue()
        self.running: Context | None = None
        self.cancel_early: set = set()                   # cancels that came before their request started
        self.ops = {"status": self.op_status, **engine.OPS}
        if test_ops:
            self.ops.update({"echo": op_echo, "sleep": op_sleep, "hang": op_hang, "crash": op_crash, "print": op_print,
                             "pool": op_pool})

    # -- messages --------------------------------------------------------------------------------------------------
    def send(self, message: dict) -> None:
        data = P.encode(message)
        with self._lock:
            view = memoryview(data)
            while view:
                n = os.write(self._out, view)
                view = view[n:]

    # -- the reader thread -----------------------------------------------------------------------------------------
    def read_requests(self) -> None:
        for line in iter(self._inp.readline, b""):
            if not line.strip():
                continue
            try:
                req = P.decode(line)
            except ValueError as exc:
                self.send(P.error(None, "BadRequest", f"not a message: {exc}"))
                continue
            if req.get("op") == "cancel":
                target, running = req.get("target"), self.running
                hit = running is not None and running.id == target
                if hit:
                    running.cancelled.set()
                elif target is not None:
                    self.cancel_early.add(target)
                self.send(P.ok(req.get("id"), {"cancelled": hit}))
                continue
            self.queue.put(req)
        self.queue.put(None)                              # standard input closed: PRAYOGA has gone

    # -- the main loop ---------------------------------------------------------------------------------------------
    def serve(self) -> int:
        threading.Thread(target=self.read_requests, name="prayoga-wb-reader", daemon=True).start()
        self.send({"event": "ready", "protocol": PROTOCOL, "version": __version__, "pid": os.getpid()})
        while True:
            try:
                req = self.queue.get(timeout=self.idle_s)
            except queue.Empty:
                log(f"idle for {self.idle_s:g} s: exiting")
                engine.SYSTEMS.clear()
                return 0
            if req is None:
                engine.SYSTEMS.clear()
                return 0
            if req.get("op") == "shutdown":
                engine.SYSTEMS.clear()
                self.send(P.ok(req.get("id"), {"bye": True}))
                return 0
            self.handle(req)

    def handle(self, req: dict) -> None:
        id_, op = req.get("id"), req.get("op")
        if id_ is None or not isinstance(op, str):
            self.send(P.error(id_, "BadRequest", "a request needs an id and an op"))
            return
        fn = self.ops.get(op)
        if fn is None:
            self.send(P.error(id_, "BadRequest", f"unknown op {op!r} (protocol {PROTOCOL}: {', '.join(sorted(self.ops))})"))
            return
        ctx = Context(self, req)
        if id_ in self.cancel_early:
            self.cancel_early.discard(id_)
            ctx.cancelled.set()
        self.running = ctx
        try:
            result = fn(ctx)
        except Cancelled as exc:
            self.send(P.error(id_, "Cancelled", str(exc)))
        except BadRequest as exc:
            self.send(P.error(id_, "BadRequest", str(exc)))
        except Exception as exc:  # noqa: BLE001  (one request fails, the driver stays)
            log(traceback.format_exc())
            kind = type(exc).__name__ if type(exc).__name__ in P.ERROR_TYPES else "Failed"
            self.send(P.error(id_, kind, f"{type(exc).__name__}: {exc}"))
        else:
            self.send(P.ok(id_, result))
        finally:
            self.running = None

    # -- operations ------------------------------------------------------------------------------------------------
    def op_status(self, ctx: Context) -> dict:
        return {"protocol": PROTOCOL, "version": __version__, "pid": os.getpid(),
                "python": sys.version.split()[0], "executable": sys.executable,
                "wannierberri": wannierberri_status(),
                "symmetrisation": bool(SYMMETRISATION),
                "symmetrisation_reason": None if SYMMETRISATION else SYMMETRISATION_REASON,
                "threads": {k: os.environ.get(k) for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")},
                "constants": engine.constants(), "keep": engine.SYSTEMS.keep, "loaded": list(engine.SYSTEMS.items),
                "engine": engine.status(), "forbidden_loaded": forbidden_loaded()}


# Never in this process: irrep (GPL-3.0, cannot be combined with GPL-2.0-only WannierBerri) and ray (WannierBerri 1.x's
# parallel runs). WannierBerri 26.x imports them only for symmetrisation / parallel runs, which prayoga-wb does not do;
# the status reports any that a calculation pulled in (tests/test_wb_boundary.py checks it after real runs).
FORBIDDEN = ("irrep", "ray")


def forbidden_loaded() -> list:
    return sorted(m for m in FORBIDDEN if m in sys.modules)


class _Refuse:
    """An import hook that refuses the FORBIDDEN modules (irrep only while symmetrisation is off). WannierBerri 26.x
    imports irrep's logging whenever irrep is installed (try/except in its __init__), so a development environment
    with irrep (PRAYOGA's test extra) would otherwise load it here; WannierBerri goes on without it."""

    def __init__(self, names):
        self.names = tuple(names)

    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in self.names:
            raise ModuleNotFoundError(f"prayoga-wb does not load {name.split('.')[0]} (docs/LICENSES.md, "
                                      "\"WannierBerri boundary\")", name=name)
        return None


def refuse_forbidden():
    """Install _Refuse (once) before anything imports WannierBerri: the driver program only (python -m prayoga_wb,
    the prayoga-wb script), never a process that merely imports this package (PRAYOGA's tests)."""
    names = [m for m in FORBIDDEN if not (m == "irrep" and SYMMETRISATION)]
    if not any(isinstance(f, _Refuse) for f in sys.meta_path):
        sys.meta_path.insert(0, _Refuse(names))


def wannierberri_status() -> dict:
    """{ok, version, message}: WannierBerri imported here (only here: this is the GPL side)."""
    try:
        from . import compat
        wannierberri = compat._wb()          # imported in a private folder, its logging to standard error
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "version": None, "message": f"WannierBerri cannot be imported: {exc}"}
    return {"ok": True, "version": getattr(wannierberri, "__version__", None), "message": ""}


# -- test operations (PRAYOGA_WB_TEST_OPS=1 only): the process manager's tests -------------------------------------
def op_echo(ctx: Context) -> dict:
    return {"echo": ctx.req.get("value")}


def op_sleep(ctx: Context) -> dict:
    """``seconds`` in ``steps`` pieces, a progress message after each, stopping when cancelled."""
    seconds, steps = float(ctx.req.get("seconds", 1.0)), max(1, int(ctx.req.get("steps", 10)))
    for i in range(steps):
        ctx.check()
        time.sleep(seconds / steps)
        ctx.progress((i + 1) / steps, f"step {i + 1} of {steps}")
    return {"slept": seconds}


def op_hang(ctx: Context) -> dict:
    """Sleep ``seconds`` without looking at the cancel flag (a WannierBerri call that cannot be interrupted)."""
    time.sleep(float(ctx.req.get("seconds", 3600.0)))
    return {"hung": True}


def op_crash(ctx: Context) -> dict:
    os._exit(int(ctx.req.get("code", 3)))


def op_print(ctx: Context) -> dict:
    """Print through Python and straight to descriptor 1, as a library would."""
    text = str(ctx.req.get("text", "noise"))
    print(text)
    sys.stdout.flush()
    os.write(1, (text + "\n").encode())
    return {"printed": text}


def op_pool(ctx: Context) -> dict:
    """A multiprocessing pool, as WannierBerri's .mmn reader starts one (forked workers on Linux)."""
    import multiprocessing
    with multiprocessing.Pool(2) as pool:
        return {"squares": pool.map(_square, range(4))}


def _square(x):
    return x * x


# -- start-up --------------------------------------------------------------------------------------------------------
def log(text: str) -> None:
    sys.stderr.write(f"[prayoga-wb {os.getpid()}] {text}\n")
    sys.stderr.flush()


def _take_stdout() -> int:
    """A private duplicate of descriptor 1 for the protocol; descriptor 1 and sys.stdout then go to standard error."""
    sys.stdout.flush()
    out = os.dup(1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    if hasattr(os, "set_inheritable"):
        os.set_inheritable(out, False)
    return out


def _take_stdin():
    """The protocol's input on a private duplicate of descriptor 0; descriptor 0 and sys.stdin then read /dev/null.

    WannierBerri reads the .mmn with a multiprocessing pool. A forked worker closes sys.stdin first thing, which needs
    the lock of sys.stdin's buffer - held at the moment of the fork by the reader thread waiting for the next request,
    so the worker would wait for ever (and the request with it). The reader uses its own file object instead, which
    no child touches."""
    inp = os.fdopen(os.dup(0), "rb", buffering=0)
    if hasattr(os, "set_inheritable"):
        os.set_inheritable(inp.fileno(), False)
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    sys.stdin = open(os.devnull, "r")
    return inp


def main(argv=None) -> int:
    refuse_forbidden()
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "serve"
    if cmd == "version":
        print(f"prayoga-wb {__version__} (protocol {PROTOCOL})")
        return 0
    if cmd == "status":
        import json
        try:
            eng = engine.status()
        except Exception as exc:  # noqa: BLE001
            eng = {"ok": False, "version": None, "flavour": None, "message": f"WannierBerri support failed ({exc})."}
        sys.stdout.flush()
        out = _take_stdout()                  # only the JSON on standard output (imports may print)
        os.write(out, (json.dumps({"protocol": PROTOCOL, "version": __version__, "wannierberri": wannierberri_status(),
                                   "engine": eng, "symmetrisation": bool(SYMMETRISATION)}) + "\n").encode("ascii"))
        return 0
    if cmd != "serve":
        sys.stderr.write("usage: python -m prayoga_wb serve | status | version\n")
        return 2
    try:
        idle = float(os.environ.get("PRAYOGA_WB_IDLE_S", DEFAULT_IDLE_S))
    except ValueError:
        idle = DEFAULT_IDLE_S
    out = _take_stdout()
    inp = _take_stdin()
    server = Server(out, inp, idle_s=idle if idle > 0 else DEFAULT_IDLE_S,
                    test_ops=os.environ.get("PRAYOGA_WB_TEST_OPS") == "1")
    log(f"prayoga-wb {__version__} (protocol {PROTOCOL}) serving, Python {sys.version.split()[0]}")
    return server.serve()
