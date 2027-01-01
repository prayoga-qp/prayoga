# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Writes the synthetic SCF traces of tests/test_qe_ladder.py (made up here, not taken from any run).

Each trace is what the ladder reads from pw.x: iteration, total energy (Ry) and estimated SCF accuracy (Ry). The
shapes are those of stalled spin-orbit SCFs: the accuracy falls to a noise floor and then wanders on it; the energy
settles with a scatter that grows with the mixing. The numbers are chosen so that the stall rule (40 iterations,
factor 10) stops each trace near iteration 60 and the 40-iteration median accepts a known level:

- toy_a_300.csv / toy_a_100_first.csv: system A, quiet tail (small mixing) / noisy tail (large mixing, first try);
- toy_b_c_300.csv / toy_b_a_300.csv: system B with its moments along c / along a; the "a" energy lies 0.65 meV lower;
- toy_b_c_100_first.csv: system B's first try, floor near 8e-8 Ry (accepts 1e-7);
- toy_drift_54.csv: a floor that drifts up at the end, 54 iterations: the stall rule stops it at the last one, the
  median of the last 10 is 1.04e-6 Ry (misses 1e-6), the median over the 40-iteration window 6.7e-7 Ry (accepts it).

    python tests/data/scf_ladder/make_traces.py
"""
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
RY_MEV = 13.605693122994e3


def shape(rng, n, start, best_at, best, floor, floor_spread):
    """Accuracies: a geometric fall from `start` to `best` at iteration `best_at`, then a log-uniform floor."""
    fall = np.geomspace(start, best, best_at) * np.exp(rng.uniform(-0.3, 0.3, best_at))
    fall[-1] = best
    rest = floor * np.exp(rng.uniform(-floor_spread, floor_spread, n - best_at))
    return np.concatenate([fall, np.maximum(rest, best * 1.2)])


def energies(rng, acc, e0, noise_meV):
    """The energy approaches e0 (Ry) as the accuracy falls, with a scatter of noise_meV on the floor."""
    return e0 + 0.5 * acc + rng.normal(0.0, noise_meV / RY_MEV, len(acc))


def write(name, acc, e, note):
    with open(os.path.join(HERE, name), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"# synthetic trace (tests/data/scf_ladder/make_traces.py): {note}\n")
        fh.write("iteration,total_energy_Ry,estimated_accuracy_Ry\n")
        for i, (en, a) in enumerate(zip(e, acc), 1):
            fh.write(f"{i},{en:.8f},{a:.8E}\n")


def main():
    rng = np.random.default_rng(2027)
    e_a, e_b = -612.34567890, -433.21098765
    acc = shape(rng, 300, 1.2, 20, 4.0e-7, 7.0e-7, 0.55)
    write("toy_a_300.csv", acc, energies(rng, acc, e_a, 0.01), "system A, small mixing, 300 iterations")
    acc = shape(rng, 100, 1.2, 20, 4.0e-7, 7.5e-7, 0.6)
    write("toy_a_100_first.csv", acc, energies(rng, acc, e_a, 0.6), "system A, first try, large mixing")
    acc_c = shape(rng, 300, 1.0, 21, 1.6e-7, 3.0e-7, 0.5)
    write("toy_b_c_300.csv", acc_c, energies(rng, acc_c, e_b, 0.05), "system B, moments along c")
    acc_a = shape(rng, 300, 1.0, 21, 1.8e-7, 3.2e-7, 0.5)
    write("toy_b_a_300.csv", acc_a, energies(rng, acc_a, e_b - 0.65 / RY_MEV, 0.05),
          "system B, moments along a (0.65 meV lower)")
    acc = shape(rng, 100, 1.0, 20, 4.0e-8, 7.0e-8, 0.5)
    write("toy_b_c_100_first.csv", acc, energies(rng, acc, e_b, 0.1), "system B, first try, floor near 8e-8 Ry")

    # the drifting floor: iterations 1-14 fall to 2e-6; 15-54 the stalled window (median 6.7e-7 over 40), of which the
    # last 10 have a median of 1.04e-6
    fall = list(np.geomspace(1.07, 5.0e-6, 13)) + [2.0e-6]
    last10 = [5.0e-7, 6.0e-7, 7.0e-7, 9.0e-7, 1.04e-6, 1.04e-6, 1.1e-6, 1.2e-6, 1.3e-6, 1.15e-6]
    below = list(np.round(np.geomspace(2.4e-7, 6.5e-7, 17), 9))
    above = list(np.round(np.geomspace(6.9e-7, 9.5e-7, 11), 9))
    middle = below + [6.7e-7, 6.7e-7] + above
    rng.shuffle(middle)
    acc = np.array(fall + middle + last10)
    write("toy_drift_54.csv", acc, energies(rng, acc, e_b, 0.05), "a floor that drifts up at the end, 54 iterations")


if __name__ == "__main__":
    main()
