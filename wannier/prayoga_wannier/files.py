# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Wannier90's files as the engine reads them: the headers of the interface files (checked against the .win before a
run - and, on the server, before a large upload is accepted), and the .wout: live progress while it is written, the
final state, the spread history and whether the iterations converged."""
from __future__ import annotations

import gzip
import os
import re
from typing import Mapping, Optional

from .recipe import Issue, parse_band_list
from .win import parse_win_keywords

_NUM = r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[EeDd][-+]?\d+)?"


def _f(x: str) -> float:
    return float(x.replace("D", "E").replace("d", "e"))


def open_text(path: str):
    """A text file, gzip-compressed or not (the uploads must be gzipped)."""
    with open(path, "rb") as fh:
        gz = fh.read(2) == b"\x1f\x8b"
    return gzip.open(path, "rt", encoding="utf-8", errors="replace") if gz else open(path, encoding="utf-8",
                                                                                      errors="replace")


def open_bytes(path: str):
    """A file's bytes, gunzipped when it is gzip-compressed."""
    with open(path, "rb") as fh:
        gz = fh.read(2) == b"\x1f\x8b"
    return gzip.open(path, "rb") if gz else open(path, "rb")


def _head(path: str, n: int = 2) -> list:
    with open_text(path) as fh:
        return [fh.readline() for _ in range(n)]


def read_header(path: str) -> dict:
    """The sizes in an interface file's header: .mmn {num_bands, num_kpts, nntot}, .amn {num_bands, num_kpts,
    num_wann}, .eig {num_bands, num_kpts} (the whole file: it is small)."""
    name = os.path.basename(path).lower().removesuffix(".gz")
    if name.endswith(".mmn") or name.endswith(".amn"):
        line = _head(path)[1].split()
        try:
            a, b, c = (int(x) for x in line[:3])
        except (ValueError, IndexError):
            raise ValueError(f"{os.path.basename(path)}: line 2 must hold three whole numbers") from None
        return ({"num_bands": a, "num_kpts": b, "nntot": c} if name.endswith(".mmn")
                else {"num_bands": a, "num_kpts": b, "num_wann": c})
    if name.endswith(".eig"):
        nb = nk = 0
        with open_text(path) as fh:
            for line in fh:
                p = line.split()
                if len(p) >= 3:
                    nb, nk = max(nb, int(p[0])), max(nk, int(p[1]))
        return {"num_bands": nb, "num_kpts": nk}
    raise ValueError(f"{os.path.basename(path)}: not an .mmn, .amn or .eig file")


def check_interface(win_text: str, files: Mapping) -> list:
    """Route B: the uploaded interface files against their .win. files: {'mmn': path, 'amn': path, 'eig': path}
    ('eig' may be missing for isolated bands). Errors when the sizes disagree, so a mismatch is caught in seconds."""
    out = []
    kw = parse_win_keywords(win_text)

    def need(key):
        try:
            return int(kw[key])
        except (KeyError, ValueError):
            out.append(Issue("error", f"win.{key}", key, f"the .win file has no whole-number {key}"))
            return None
    nw, nb = need("num_wann"), kw.get("num_bands")
    nb = int(nb) if nb is not None and nb.strip().isdigit() else nw
    try:
        mp = [int(x) for x in kw.get("mp_grid", "").replace(",", " ").split()]
        nk = mp[0] * mp[1] * mp[2]
    except (ValueError, IndexError):
        out.append(Issue("error", "win.mp_grid", "mp_grid", "the .win file has no mp_grid (three whole numbers)"))
        nk = None
    excl = len(parse_band_list(kw.get("exclude_bands"))) if kw.get("exclude_bands") else 0
    for kind in ("mmn", "amn", "eig"):
        path = files.get(kind)
        if not path:                                       # .eig too: the Hamiltonian (write_hr) needs the energies
            out.append(Issue("error", f"files.{kind}", kind, f"the .{kind} file is missing"))
            continue
        try:
            h = read_header(path)
        except (OSError, ValueError, EOFError) as exc:
            out.append(Issue("error", f"files.{kind}", kind, str(exc)))
            continue
        if nb is not None and h["num_bands"] != nb:
            hint = f" (exclude_bands leaves {nb} of {nb + excl})" if excl else ""
            out.append(Issue("error", f"files.{kind}.num_bands", kind,
                             f".{kind} has {h['num_bands']} bands, the .win num_bands = {nb}{hint}"))
        if nk is not None and h["num_kpts"] != nk:
            out.append(Issue("error", f"files.{kind}.num_kpts", kind,
                             f".{kind} has {h['num_kpts']} k-points, the .win mp_grid gives {nk}"))
        select = "select_projections" in kw                # then the .amn holds num_proj >= num_wann projections
        if kind == "amn" and nw is not None and (h["num_wann"] < nw if select else h["num_wann"] != nw):
            out.append(Issue("error", "files.amn.num_wann", kind,
                             f".amn has {h['num_wann']} projections, the .win num_wann = {nw}"
                             + (" (select_projections needs at least as many)" if select else "")))
    return out


# == the .wout =====================================================================================================
_DIS = re.compile(rf"^\s*(\d+)\s+({_NUM})\s+({_NUM})\s+({_NUM})\s+({_NUM})\s+<-- DIS", re.M)
_CONV = re.compile(rf"^\s*(\d+)\s+({_NUM})\s+({_NUM})\s+({_NUM})\s+({_NUM})\s+<-- CONV", re.M)
_ITERS = re.compile(r"Total number of iterations\s*:\s*(\d+)")


class WoutWatch:
    """Reads a growing .wout and gives (fraction of the step, message): disentanglement, then localisation."""

    def __init__(self, path: str, dis_iter: int = 0, num_iter: int = 0, from_end: bool = False):
        """from_end: only what is written from now on (a restart appends to the previous run's .wout)."""
        self.path, self.dis_total, self.num_total = path, dis_iter, num_iter
        self.pos = os.path.getsize(path) if from_end and os.path.exists(path) else 0
        self.buf = ""
        self.dis = self.conv = None

    def update(self) -> tuple:
        try:
            with open(self.path, "r", encoding="utf-8", errors="replace") as fh:
                fh.seek(self.pos)
                new = fh.read()
                self.pos = fh.tell()
        except OSError:
            new = ""
        text = self.buf + new
        cut = text.rfind("\n")
        lines, self.buf = (text[:cut], text[cut + 1:]) if cut >= 0 else ("", text)
        for m in _DIS.finditer(lines):
            self.dis = (int(m.group(1)), _f(m.group(3)))
        for m in _CONV.finditer(lines):
            self.conv = (int(m.group(1)), _f(m.group(4)))
        d_w = 0.4 if self.dis_total else 0.0
        if self.conv:
            i, omega = self.conv
            f = d_w + (1 - d_w) * min(1.0, i / max(1, self.num_total))
            return min(0.99, f), f"localisation: iteration {i}, spread {omega:.4f}"
        if self.dis:
            i, oi = self.dis
            return min(d_w, d_w * i / max(1, self.dis_total)), f"disentanglement: iteration {i}, Omega_I {oi:.4f}"
        return 0.01, "wannier90.x: starting"


def parse_wout_summary(text: str) -> dict:
    """The final state and the history of a finished .wout: version, unit, spreads (I, D, OD, total), per function
    centre + spread, the iteration histories, convergence and the time. (Geometry: prayoga_tb.wannier90.parse_wout.)

    A restart appends its run to the .wout: everything is read from the last run, except the disentanglement, which
    a restart from the .chk does not repeat - it is taken from the last run that did it (``dis_from_previous_run``)."""
    from prayoga_tb.wannier90 import wout_runs
    runs = wout_runs(text)
    s = _wout_run_summary(runs[-1])
    s["runs"] = len(runs)
    s["dis_from_previous_run"] = False
    if not s["disentanglement"]:
        for earlier in reversed(runs[:-1]):
            if _DIS.search(earlier):
                prev = _wout_run_summary(earlier)
                s["disentanglement"], s["dis_converged"] = prev["disentanglement"], prev["dis_converged"]
                s["dis_num_iter"] = prev["dis_num_iter"]
                s["dis_from_previous_run"] = True
                break
    return s


def _wout_run_summary(text: str) -> dict:
    """parse_wout_summary of one run of a .wout."""
    s: dict = {"version": None, "length_unit": "Ang", "finished": False}
    m = re.search(r"Release:\s*([0-9.]+)", text)
    s["version"] = m.group(1) if m else None
    m = re.search(r"Length Unit\s*:\s*(\w+)", text)
    if m:
        s["length_unit"] = "Bohr" if m.group(1).lower().startswith("bohr") else "Ang"
    i = text.rfind("Final State")
    if i >= 0:
        s["finished"] = True
        tail = text[i:]
        s["wannier"] = [{"centre": [_f(m.group(j)) for j in (1, 2, 3)], "spread": _f(m.group(4))}
                        for m in re.finditer(rf"WF centre and spread\s+\d+\s+\(\s*({_NUM}),\s*({_NUM}),\s*({_NUM})\s*\)"
                                             rf"\s+({_NUM})", tail.split("Sum of centres")[0])]
        s["omega"] = {k: _f(v) for k, v in re.findall(rf"Omega (I|D|OD|Total)\s*=\s*({_NUM})", tail)}
    s["disentanglement"] = [{"iter": int(m.group(1)), "omega_i": _f(m.group(3)), "delta": _f(m.group(4))}
                            for m in _DIS.finditer(text)]
    s["localisation"] = [{"iter": int(m.group(1)), "delta": _f(m.group(2)), "gradient": _f(m.group(3)),
                          "omega": _f(m.group(4))} for m in _CONV.finditer(text)]
    iters = [int(x) for x in _ITERS.findall(text)]
    s["num_iter"] = iters[0] if iters else None
    s["dis_num_iter"] = iters[1] if len(iters) > 1 else None
    if s["disentanglement"]:
        s["dis_converged"] = "Disentanglement convergence criteria satisfied" in text
    else:
        s["dis_converged"] = None
    loc = s["localisation"]
    # localisation converged: Wannier90's own "<<< Delta < conv_tol over N iterations >>>" after the first CONV line
    # (with conv_window), or a last change of the spread below 1e-6 (length unit squared)
    first_conv = text.find("<-- CONV")
    s["converged"] = bool(loc) and (abs(loc[-1]["delta"]) < 1e-6
                                    or (first_conv >= 0 and "<<<" in text[first_conv:].split("Final State")[0]))
    m = re.search(rf"Total Execution Time\s+({_NUM})", text)
    s["seconds"] = _f(m.group(1)) if m else None
    m = re.search(r"Exiting\.+\s*\n(.*)", text)
    s["error"] = m.group(1).strip() if m else None
    return s


def wout_error(path: str) -> Optional[str]:
    """Wannier90's own message when it stopped with an error (.werr or the end of the .wout)."""
    for p in (path[:-5] + ".werr" if path.endswith(".wout") else path + ".werr", path):
        if os.path.exists(p):
            text = open(p, encoding="utf-8", errors="replace").read()
            m = re.search(r"Error:?\s*(.+)", text)
            if m:
                return m.group(1).strip()
            m = re.search(r"Exiting\.*\s*\n\s*(\S.*)", text)  # Wannier90 3.x io_error: "Exiting......." + the message
            if m:
                return m.group(1).strip()
    return None
