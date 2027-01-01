# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The SCF convergence ladder (a QE recipe's ``convergence``, 1.0.x): an SCF that reaches a noise floor above its
conv_thr is stopped and accepted at a looser level instead of running to electron_maxstep and failing.

    convergence:
      max_iterations: 300                    # pw.x electron_maxstep (with scf_must_converge = .false.)
      accept: [1.0e-8, 1.0e-7, 1.0e-6]       # Ry, looser than conv_thr
      stall: {iterations: 40, factor: 10}    # the default when left out

The runner (prayoga_dft.qe_run) reads pw.x's output as it grows; after each iteration it asks ``stalled``: has the
best estimated accuracy of the last ``iterations`` iterations improved ``factor`` times on the best before them? If
not, it stops pw.x through the <prefix>.EXIT soft exit. Stopped there or at max_iterations, ``decide`` accepts the
tightest level the median accuracy over the tail meets - the stalled window (the last ``iterations`` iterations) or,
at max_iterations, the last 50 (none met: the run fails as before) - and records the total energy over the same tail
as the run's energy and its uncertainty:

- spread: max - min over the last 20 iterations;
- mean and standard deviation over the tail - the stalled window (the last ``iterations`` iterations) when the
  ladder stopped the SCF, else the last 50;
- for an SCF pw.x converged itself: only over the iterations below the loosest accept level, and only when there
  are at least 10 of them (otherwise mean, std and spread are left out).

The runs this was made for (magnetic metals and semiconductors with spin-orbit coupling, conv_thr 1e-9): below 1e-6
Ry by iteration ~20, then a floor of 1e-8 to 1e-6 Ry for 280 iterations (4-10 h each). With the defaults the ladder
stops them near iteration 60 and accepts 1e-6 Ry; the tail means give an anisotropy energy as the difference of two
runs.
"""
from __future__ import annotations

import re
import statistics
from typing import Mapping, Optional, Sequence

RY_EV = 13.605693122994
SPREAD_OF = 20                      # the energy spread: the last 20 iterations
TAIL_DEFAULT = 50                   # the tail's mean and std when the SCF was not stopped on a stall
CONVERGED_MIN = 10                  # a converged SCF: statistics only over >= 10 iterations below the loosest level

_ITER = re.compile(r"^\s*iteration #\s*(\d+)")
_ENERGY = re.compile(r"^\s*!?\s*total energy\s*=\s*([-+0-9.eEdD]+)\s*Ry")
_ACC = re.compile(r"estimated scf accuracy\s*<\s*([-+0-9.eEdD]+)\s*Ry")


def sci(x) -> str:
    """A level or an accuracy with 3 significant digits ("1.04e-06", "1.00e-06"): so a median just above a level does
    not print as that level (L5: "1e-06" against 1e-06)."""
    return "?" if x is None else f"{float(x):.2e}"


def _f(x: str) -> float:
    return float(x.replace("D", "E").replace("d", "e"))


def history(text: str) -> list:
    """pw.x's SCF iterations in an output: [{"iteration", "energy_Ry", "accuracy_Ry"}] (the "total energy =" line of
    each iteration, not the Harris-Foulkes estimate; an iteration without both is left out)."""
    out, cur = [], None
    for line in text.splitlines():
        m = _ITER.match(line)
        if m:
            if cur and cur.get("energy_Ry") is not None and cur.get("accuracy_Ry") is not None:
                out.append(cur)
            cur = {"iteration": int(m.group(1)), "energy_Ry": None, "accuracy_Ry": None}
            continue
        if cur is None:
            continue
        m = _ENERGY.match(line)
        if m and "Harris" not in line:
            cur["energy_Ry"] = _f(m.group(1))
            continue
        m = _ACC.search(line)
        if m:
            cur["accuracy_Ry"] = _f(m.group(1))
    if cur and cur.get("energy_Ry") is not None and cur.get("accuracy_Ry") is not None:
        out.append(cur)
    return out


def stalled(accuracies: Sequence[float], iterations: int, factor: float) -> bool:
    """True when the best of the last ``iterations`` accuracies is not ``factor`` times better than the best before
    them (and there is a 'before')."""
    acc = [a for a in accuracies if a is not None and a > 0]
    if len(acc) <= iterations:
        return False
    return min(acc[-iterations:]) > min(acc[:-iterations]) / factor


def level(accuracies: Sequence[float], levels: Sequence[float], window: int) -> tuple:
    """(the tightest level the median of the last ``window`` accuracies meets or None, that median). The whole stalled
    window, not its last few iterations: a floor that drifts up a little at the end (e.g. 2.4-7.6e-7 Ry for 33
    iterations, then 1.1-1.3e-6 for the last 7) is judged by where it sat."""
    acc = [a for a in accuracies if a is not None and a > 0][-int(window):]
    if not acc:
        return None, None
    med = statistics.median(acc)
    for lv in sorted(levels):
        if med <= lv:
            return lv, med
    return None, med


def energy_stats(energies_Ry: Sequence[float], tail_from: Optional[int] = None) -> dict:
    """The energy over the tail: {"energy_eV" (the last), "spread_meV" (max - min of the last 20), "mean_eV",
    "std_meV" (sample standard deviation), "tail_iterations"}; the tail is energies[tail_from:] or the last 50."""
    e = [x for x in energies_Ry if x is not None]
    if not e:
        return {}
    last = e[-SPREAD_OF:]
    tail = e[tail_from:] if tail_from is not None else e[-TAIL_DEFAULT:]
    tail = tail or e[-1:]
    std = statistics.stdev(tail) if len(tail) > 1 else 0.0
    return {"energy_eV": round(e[-1] * RY_EV, 8), "spread_meV": round((max(last) - min(last)) * RY_EV * 1e3, 4),
            "mean_eV": round(statistics.fmean(tail) * RY_EV, 8), "std_meV": round(std * RY_EV * 1e3, 4),
            "tail_iterations": len(tail)}


def decide(hist: Sequence[Mapping], ladder: Mapping, conv_thr: float, stopped: str) -> dict:
    """The ladder's verdict on an SCF that did not converge to conv_thr: {"target_Ry", "accepted_Ry" (None: not
    accepted - the run fails), "median_Ry" and "median_iterations" (the median accuracy over the tail and the tail's
    length), "iterations", "stopped" ("stall" | "max_iterations"), the energy statistics}. The tail: the stalled
    window (stall.iterations) or, at max_iterations, the last 50. ``stopped``: why pw.x ended."""
    acc = [h["accuracy_Ry"] for h in hist]
    window = int(ladder["stall"]["iterations"]) if stopped == "stall" else TAIL_DEFAULT
    lv, med = level(acc, ladder["accept"], window)
    tail_from = -window
    out = {"target_Ry": float(conv_thr), "accepted_Ry": lv, "median_Ry": med,
           "median_iterations": min(window, len([a for a in acc if a is not None and a > 0])), "iterations": len(hist),
           "stopped": stopped, "stall": dict(ladder["stall"]), "accept": list(ladder["accept"])}
    out.update(energy_stats([h["energy_Ry"] for h in hist], tail_from))
    return out


def converged_record(hist: Sequence[Mapping], ladder: Mapping, conv_thr: float) -> dict:
    """The record of an SCF pw.x converged itself (the ladder was not needed). The energy statistics (mean, std,
    spread) are taken only over the iterations below the loosest accept level - the early iterations of a converging
    SCF are not a noise floor - and only when there are at least CONVERGED_MIN of them; otherwise they are left out
    (the last energy is kept)."""
    out = {"target_Ry": float(conv_thr), "accepted_Ry": float(conv_thr), "iterations": len(hist),
           "stopped": "converged", "accept": list(ladder["accept"])}
    loosest = max(ladder["accept"])
    settled = [h["energy_Ry"] for h in hist
               if h.get("accuracy_Ry") is not None and h["accuracy_Ry"] < loosest and h.get("energy_Ry") is not None]
    if len(settled) >= CONVERGED_MIN:
        out.update(energy_stats(settled, 0))
    else:
        last = [h["energy_Ry"] for h in hist if h.get("energy_Ry") is not None]
        if last:
            out["energy_eV"] = round(last[-1] * RY_EV, 8)
    return out


def warning(rec: Mapping) -> str:
    """The run's warning for an accepted level."""
    why = (f"no {rec['stall']['factor']:g} x improvement in {rec['stall']['iterations']} iterations"
           if rec["stopped"] == "stall" else "max_iterations reached")
    txt = (f"SCF: accepted at {sci(rec['accepted_Ry'])} Ry (target {sci(rec['target_Ry'])} Ry): the median estimated "
           f"accuracy of the last {rec['median_iterations']} iterations was {sci(rec['median_Ry'])} Ry after "
           f"{rec['iterations']} iterations (stopped: {why})")
    if rec.get("spread_meV") is not None:
        txt += (f"; total energy {energy_text(rec)}, spread {rec['spread_meV']:.3g} meV over the last "
                f"{min(SPREAD_OF, rec['iterations'])} iterations")
    return txt


def energy_text(rec: Mapping) -> str:
    """'mean +- std meV over N iterations', as the run card shows it."""
    return (f"{rec['mean_eV']:.6f} eV +- {rec['std_meV']:.3g} meV (mean +- std over {rec['tail_iterations']} "
            "iterations)")


def failed_text(rec: Mapping) -> str:
    """Why the ladder did not accept: for the run's error message."""
    med = rec.get("median_Ry")
    return (f"the convergence ladder accepted no level: the median estimated accuracy of the last "
            f"{rec.get('median_iterations')} iterations was {sci(med)} Ry" if med is not None
            else "the SCF printed no accuracy") + \
        f" (levels {', '.join(sci(x) for x in rec['accept'])} Ry; target {sci(rec['target_Ry'])} Ry)"
