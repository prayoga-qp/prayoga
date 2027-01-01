# SCF traces for the convergence ladder (prayoga_dft.qe_ladder)

Synthetic traces, made by `make_traces.py` in this folder (not taken from any run): the iteration, total energy and
estimated SCF accuracy of stalled SCFs, as pw.x prints them. The accuracy falls to a noise floor and wanders on it;
the energy settles with a scatter that grows with the mixing.

| File | Shape |
| --- | --- |
| `toy_a_300.csv` | system A, small mixing, 300 iterations, quiet tail |
| `toy_a_100_first.csv` | system A, first try with large mixing, 100 iterations, noisy tail |
| `toy_b_c_300.csv` | system B, moments along c, 300 iterations |
| `toy_b_a_300.csv` | system B, moments along a, 0.65 meV lower, 300 iterations |
| `toy_b_c_100_first.csv` | system B, first try, floor near 8e-8 Ry, 100 iterations |
| `toy_drift_54.csv` | a floor that drifts up at the end, 54 iterations |

tests/test_qe_ladder.py replays them: with the default stall rule (40 iterations, 10 x) the ladder stops each near
iteration 60 (of 100 or 300); the median accuracy over the 40-iteration stalled window accepts 1e-6 Ry (system B's
first try 1e-7); the tail means of the two system B traces give their 0.65 meV difference through the noise; the
drifting floor misses 1e-6 by the median of its last 10 iterations (1.04e-6) and is accepted by the median over the
whole 40-iteration window (6.7e-7).
