# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Contour lines of a function on a regular grid (marching squares), joined into polylines: Fermi lines on a k-plane.

    lines = contour_lines(Z, level)      # Z (n1, n2) on the grid points (i, j); lines: [array (m, 2) of (i, j)]

The coordinates come back in grid units (fractional i, j); the caller maps them to k. Saddle cells are resolved by
the value at the cell centre (the mean of its corners).
"""
from __future__ import annotations

import numpy as np

# the edges of a cell: 0 bottom (i, j)-(i+1, j), 1 right (i+1, j)-(i+1, j+1), 2 top (i, j+1)-(i+1, j+1),
# 3 left (i, j)-(i, j+1); a case (bits: corner 0 (i, j), 1 (i+1, j), 2 (i+1, j+1), 3 (i, j+1) above the level) ->
# pairs of edges joined by a segment
_CASES = {1: [(3, 0)], 2: [(0, 1)], 3: [(3, 1)], 4: [(1, 2)], 6: [(0, 2)], 7: [(3, 2)], 8: [(2, 3)], 9: [(2, 0)],
          11: [(2, 1)], 12: [(1, 3)], 13: [(1, 0)], 14: [(0, 3)]}


def _segments(Z, level):
    Z = np.asarray(Z, float) - level
    tiny = 1e-12 * max(1.0, float(np.abs(Z).max()))
    Z = np.where(Z == 0.0, tiny, Z)                      # a grid point on the level counts as above it
    n1, n2 = Z.shape
    segs = []
    for i in range(n1 - 1):
        for j in range(n2 - 1):
            c = (Z[i, j], Z[i + 1, j], Z[i + 1, j + 1], Z[i, j + 1])
            case = sum(1 << k for k in range(4) if c[k] > 0)
            if case in (0, 15):
                continue

            def edge(e):
                (a, pa), (b, pb) = {0: ((0, (i, j)), (1, (i + 1, j))), 1: ((1, (i + 1, j)), (2, (i + 1, j + 1))),
                                    2: ((3, (i, j + 1)), (2, (i + 1, j + 1))), 3: ((0, (i, j)), (3, (i, j + 1)))}[e]
                t = c[a] / (c[a] - c[b]) if c[a] != c[b] else 0.5
                return (pa[0] + t * (pb[0] - pa[0]), pa[1] + t * (pb[1] - pa[1]))
            if case in (5, 10):                                      # saddle: decided by the centre
                above = np.mean(c) > 0
                pairs = ([(3, 2), (1, 0)] if above else [(3, 0), (1, 2)]) if case == 5 else \
                    ([(0, 1), (2, 3)] if not above else [(0, 3), (2, 1)])
            else:
                pairs = _CASES[case]
            for e1, e2 in pairs:
                a, b = edge(e1), edge(e2)
                if abs(a[0] - b[0]) + abs(a[1] - b[1]) > 1e-8:     # not a point (a corner on the level)
                    segs.append((a, b))
    return segs


def contour_lines(Z, level: float, digits: int = 9) -> list:
    """The level line(s) of Z as polylines [(m, 2) arrays of grid coordinates (i, j)], joined end to end."""
    segs = _segments(Z, level)
    key = lambda p: (round(p[0], digits), round(p[1], digits))   # noqa: E731
    ends: dict = {}
    for n, (a, b) in enumerate(segs):
        ends.setdefault(key(a), []).append((n, 0))
        ends.setdefault(key(b), []).append((n, 1))
    used = [False] * len(segs)
    lines = []
    for n in range(len(segs)):
        if used[n]:
            continue
        used[n] = True
        line = [segs[n][0], segs[n][1]]
        for forward in (True, False):                                # grow from both ends
            while True:
                tip = line[-1] if forward else line[0]
                nxt = None
                for m, side in ends.get(key(tip), []):
                    if not used[m]:
                        nxt = (m, side)
                        break
                if nxt is None:
                    break
                m, side = nxt
                used[m] = True
                other = segs[m][1 - side]
                if forward:
                    line.append(other)
                else:
                    line.insert(0, other)
        lines.append(np.array(line, float))
    return lines
