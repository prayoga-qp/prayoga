# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The off-path k-points of the hBN fixture: a Gamma-centred 18 x 18 grid in the plane, one point of each set of
points equivalent under the hexagonal point group with time reversal (C6v x {1, -1}, reciprocal-lattice translations),
without the points that lie on the path G-K-M-K'-G or on any of its images: 27 points, no two with the same bands
(SKFitter keeps band-equal copies in the fit, so every point can be held out), written to kpts.txt as a K_POINTS
crystal card."""
import itertools

import numpy as np

A = np.array([[1.0, 0.0], [-0.5, np.sqrt(3) / 2]])          # ibrav 4, in units of a
B = np.linalg.inv(A).T                                        # reciprocal vectors (2 pi / a), rows
G, K, M, KP = (np.array(f) @ B for f in ([0, 0], [1 / 3, 1 / 3], [0.5, 0], [2 / 3, -1 / 3]))
SEGMENTS = [(G, K), (K, M), (M, KP), (KP, G)]
ROT = []
for n in range(6):
    t = n * np.pi / 3
    R = np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]])
    ROT += [R, R @ np.diag([1.0, -1.0])]


def distance(p, a, b):
    ab = b - a
    t = np.clip((p - a) @ ab / (ab @ ab), 0.0, 1.0)
    return np.linalg.norm(p - (a + t * ab))


def on_path(p):
    for R, s, g in itertools.product(ROT, (1, -1), itertools.product(range(-1, 2), repeat=2)):
        q = s * (R @ p) + np.array(g) @ B
        if any(distance(q, a, b) < 1e-6 for a, b in SEGMENTS):
            return True
    return False


def canonical(f):
    """The smallest (fractional, rounded) of the images of the point f under the group: one key per star."""
    p = f @ B
    keys = []
    for R, s in itertools.product(ROT, (1, -1)):
        g = (s * (R @ p)) @ np.linalg.inv(B)
        g = (g + 0.5 + 1e-9) % 1 - 0.5 - 1e-9
        keys.append(tuple(np.round(g, 5)))
    return min(keys)


def points(n=18):
    seen, out = set(), []
    for i, j in itertools.product(range(n), repeat=2):
        f = (np.array([i / n, j / n]) + 0.5) % 1 - 0.5
        key = canonical(f)
        if key in seen:
            continue
        seen.add(key)
        if not on_path(f @ B):
            out.append(f)
    return out


if __name__ == "__main__":
    pts = points()
    with open("kpts.txt", "w") as fh:
        fh.write(f"K_POINTS crystal\n{len(pts)}\n" + "".join(f"  {f[0]: .12f} {f[1]: .12f} 0.0 1\n" for f in pts))
    print(len(pts), "k-points")
