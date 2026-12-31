# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The messages between PRAYOGA and prayoga-wb (protocol version prayoga_wb.PROTOCOL).

One JSON object per line, UTF-8, ``\\n`` at the end, in both directions; arrays never travel in messages, only the paths
of files in the job's work folder.

From PRAYOGA (requests), one at a time - the driver works on one request and keeps the others in order:

    {"id": "<text>", "op": "<operation>", ...the operation's own keys}
    {"id": "<text>", "op": "cancel", "target": "<id of the running request>"}     (answered at once)

From prayoga-wb:

    {"event": "ready", "protocol": 1, "version": "0.1.0", "pid": 123}             (once, when it can take requests)
    {"id": ..., "progress": 0.0-1.0, "text": "..."}                                 (while a request runs)
    {"id": ..., "ok": true, "result": {...}}                                         (the end of a request)
    {"id": ..., "ok": false, "error": {"type": "<name>", "message": "<text>"}}

Error types: BadRequest (not JSON, no id / op, unknown op), Cancelled, NotEnoughMemory, NotAvailable (e.g.
symmetrisation switched off, WannierBerri not installed), Failed (anything else; the message names the exception).

Operations of protocol 1 (prayoga_wb.engine has their keys):

    status                     versions, WannierBerri, the symmetrisation switch, constants, loaded systems
    load                       route tb (tb, centres, spin files) or w90 (w90: dir | zip, seed, cache, efermi) and the
                               R matrices -> {key, num_wann, cached, efermi, reused}; the same key is reused
    release / unload           the job is done with a system (kept up to PRAYOGA_WB_KEEP) / drop it now
    tabulate                   key, k (.npy), name, shape, kwargs_formula, degen, out (.npy)
    static                     key, name (AHC | SHC), nk, efermi, kT, degen, refine, symmetrize, spin_current, out
    symmetrise                 refused (NotAvailable) while prayoga_wb.SYMMETRISATION is off
    cancel, shutdown

Test operations (echo, sleep, hang, crash, print) exist only with PRAYOGA_WB_TEST_OPS=1.
"""
from __future__ import annotations

import json

ERROR_TYPES = ("BadRequest", "Cancelled", "NotEnoughMemory", "NotAvailable", "Failed")


def encode(message: dict) -> bytes:
    """One message as one line (ASCII-safe JSON, so no encoding question on any platform)."""
    return json.dumps(message, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii") + b"\n"


def decode(line: bytes) -> dict:
    """A line as a message; ValueError when it is not one JSON object."""
    msg = json.loads(line.decode("utf-8").strip())
    if not isinstance(msg, dict):
        raise ValueError("a message is one JSON object")
    return msg


def error(id_, kind: str, message: str) -> dict:
    return {"id": id_, "ok": False, "error": {"type": kind if kind in ERROR_TYPES else "Failed", "message": message}}


def ok(id_, result) -> dict:
    return {"id": id_, "ok": True, "result": result}


def progress(id_, fraction: float, text: str = "") -> dict:
    return {"id": id_, "progress": max(0.0, min(1.0, float(fraction))), "text": text}
