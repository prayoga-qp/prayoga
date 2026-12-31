# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Compare the final state of two Wannier90 .wout files (ours against a reference, e.g. a test-suite benchmark).

    python compare_wout.py ours.wout reference.wout [--tol 1e-2]

Prints the number of Wannier functions, the largest difference of a centre coordinate or spread, and the total
spreads; exits 1 when the total spreads differ by more than --tol (in the file's length unit squared).
"""
import argparse
import re
import sys


def final_state(path):
    text = open(path, encoding="utf-8", errors="replace").read()
    i = text.rfind("Final State")
    if i < 0:
        raise SystemExit(f"{path}: no 'Final State' (did wannier90.x finish?)")
    tail = text[i:]
    wfs = [tuple(map(float, m.groups())) for m in re.finditer(
        r"WF centre and spread\s+\d+\s+\(\s*([-\d.]+),\s*([-\d.]+),\s*([-\d.]+)\s*\)\s+([-\d.]+)", tail)]
    omega = {k: float(v) for k, v in re.findall(r"Omega (I|D|OD|Total)\s*=\s*([-\d.]+)", tail)}
    unit = "Bohr^2" if "Bohr^2" in tail else "Ang^2"
    return wfs, omega, unit


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("ours")
    ap.add_argument("reference")
    ap.add_argument("--tol", type=float, default=1e-2, help="largest allowed difference of the total spread")
    a = ap.parse_args(argv)
    w1, o1, u1 = final_state(a.ours)
    w2, o2, u2 = final_state(a.reference)
    if len(w1) != len(w2):
        print(f"different numbers of Wannier functions: {len(w1)} and {len(w2)}")
        return 1
    d = max(max(abs(x - y) for x, y in zip(p, q)) for p, q in zip(w1, w2))
    dt = abs(o1["Total"] - o2["Total"])
    print(f"{len(w1)} WFs  max |d centre or spread| {d:.2e}  Omega_total {o1['Total']:.6f} vs {o2['Total']:.6f} "
          f"({u1})  diff {dt:.2e}  {'OK' if dt <= a.tol else 'DIFFERENT'}")
    return 0 if dt <= a.tol else 1


if __name__ == "__main__":
    sys.exit(main())
