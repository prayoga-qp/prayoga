# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Electrostatics for the self-consistent loop: a finite-difference Poisson solver on a box around the device.

    div( eps_r grad phi ) = - rho / eps_0          phi in volts, rho in e / A^3, lengths in A

Coordinates are the *device frame*: x along the transport direction (x = 0 at the first atom of the scattering
region), y across it in the plane of the first transverse lattice vector, z = x cross y; y = 0 and z = 0 at the
lowest atoms. Gates and dielectrics are boxes in this frame.

Boundaries: the planes half a transport cell before the first and after the last atom are held at the leads'
electrostatic potentials (the leads are metallic and neutral); gate boxes are held at their voltages; every
other outer face has zero normal field (Neumann). Faces between nodes take the harmonic mean of eps_r.

The operator is factorised once (sparse LU) and reused for every iteration of the loop. Charges are spread
onto the grid and potentials read back with the same trilinear (cloud-in-cell) weights.

Written for PRAYOGA instead of using PESCADO: PESCADO is not on PyPI and its repository is not public without
an account (checked 3 Oct 2026), so it fails the first of the design's four checks. The interface
(``PoissonGrid.solve``) keeps the option to swap it in later.
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla

EPS0 = 5.526349406e-3            # vacuum permittivity in e / (V A)


def device_frame(lattice, transport_axis: int):
    """Orthonormal axes (rows) of the device frame for the model's lattice."""
    lattice = np.asarray(lattice, dtype=float)
    t = int(transport_axis)
    e1 = lattice[t] / np.linalg.norm(lattice[t])
    a = [i for i in range(3) if i != t][0]
    v = lattice[a] - (lattice[a] @ e1) * e1
    e2 = v / np.linalg.norm(v)
    e3 = np.cross(e1, e2)
    return np.array([e1, e2, e3])


def _in_box(X, Y, Z, box):
    lo = [box.get(k, (-np.inf, np.inf))[0] for k in "xyz"]
    hi = [box.get(k, (-np.inf, np.inf))[1] for k in "xyz"]
    return (X >= lo[0] - 1e-9) & (X <= hi[0] + 1e-9) & (Y >= lo[1] - 1e-9) & (Y <= hi[1] + 1e-9) \
        & (Z >= lo[2] - 1e-9) & (Z <= hi[2] + 1e-9)


class GridTooLarge(ValueError):
    """The Poisson grid would have more points than allowed (``points``, ``allowed``)."""

    def __init__(self, points: int, allowed: int):
        self.points, self.allowed = int(points), int(allowed)
        super().__init__(f"The electrostatics grid would have {points:,} points; at most {allowed:,} are allowed. "
                         "Use a larger grid spacing, less vacuum, or gates closer to the device.")


def grid_axes(positions, x_ends, spacing=1.0, vacuum=10.0, boxes=()):
    """The grid's node coordinates along x, y, z (see PoissonGrid); ``boxes`` (gates, dielectrics) are taken in."""
    P = np.asarray(positions, dtype=float)
    h = float(spacing)
    x0, x1 = map(float, x_ends)
    nx = max(3, int(round((x1 - x0) / h)) + 1)
    axes = [np.linspace(x0, x1, nx)]
    for a in (1, 2):
        lo, hi = P[:, a].min() - vacuum, P[:, a].max() + vacuum
        for box in boxes:
            rng = box.get("xyz"[a])
            if rng is not None:
                lo = min(lo, float(rng[0]) - h if np.isfinite(rng[0]) else lo)
                hi = max(hi, float(rng[1]) + h if np.isfinite(rng[1]) else hi)
        n = max(2, int(np.ceil((hi - lo) / h)) + 1)
        mid = (lo + hi) / 2
        axes.append(mid + (np.arange(n) - (n - 1) / 2) * h)
    return axes


class PoissonGrid:
    """The grid, its operator, and the mapping between sites and grid nodes.

    positions: site positions in the device frame (A), shape (n, 3); x_ends = (x_left, x_right) of the two
    lead planes; spacing h (A); vacuum: margin around the atoms in y and z (A); eps_r: background relative
    permittivity; dielectrics: [{"box": {"x": [a, b], ...}, "eps_r": e}]; gates: [{"box": ..., "voltage": V}]
    (later boxes win). A box axis left out spans the whole grid."""

    def __init__(self, positions, x_ends, spacing=1.0, vacuum=10.0, eps_r=1.0, dielectrics=(), gates=(),
                 max_points=None):
        P = np.asarray(positions, dtype=float)
        self.positions = P
        boxes = [d["box"] for d in dielectrics or ()] + [g["box"] for g in gates or ()]
        axes = grid_axes(P, x_ends, spacing, vacuum, boxes)
        points = int(np.prod([len(ax) for ax in axes]))
        if max_points is not None and points > int(max_points):
            raise GridTooLarge(points, int(max_points))
        self.axes = axes
        self.shape = tuple(len(a) for a in axes)
        X, Y, Z = np.meshgrid(*axes, indexing="ij")
        eps = np.full(self.shape, float(eps_r))
        for d in dielectrics or ():
            eps[_in_box(X, Y, Z, d["box"])] = float(d["eps_r"])
        self.eps = eps
        dirichlet = np.zeros(self.shape, dtype=bool)
        dirichlet[0], dirichlet[-1] = True, True
        self.gate_masks = []
        for g in gates or ():
            mask = _in_box(X, Y, Z, g["box"])
            mask[0] = mask[-1] = False                     # the lead planes keep the leads' potentials
            self.gate_masks.append(mask)
            dirichlet |= mask
        self.dirichlet = dirichlet
        self.gates = list(gates or ())
        self._build()
        self._weights()

    # -- operator ---------------------------------------------------------------------------------------------
    def _build(self):
        shape, eps, D = self.shape, self.eps, self.dirichlet
        N = int(np.prod(shape))
        idx = np.arange(N).reshape(shape)
        h = [np.diff(a).mean() if len(a) > 1 else 1.0 for a in self.axes]
        rows, cols, vals = [], [], []
        diag = np.zeros(N)
        for ax in range(3):
            if shape[ax] < 2:
                continue
            area = np.prod([h[b] for b in range(3) if b != ax])
            sl_a = [slice(None)] * 3
            sl_b = [slice(None)] * 3
            sl_a[ax], sl_b[ax] = slice(0, -1), slice(1, None)
            ea, eb = eps[tuple(sl_a)], eps[tuple(sl_b)]
            c = (2 * ea * eb / (ea + eb)) * area / h[ax]
            ia, ib = idx[tuple(sl_a)].ravel(), idx[tuple(sl_b)].ravel()
            c = c.ravel()
            rows += [ia, ib]
            cols += [ib, ia]
            vals += [c, c]
            np.add.at(diag, ia, -c)
            np.add.at(diag, ib, -c)
        rows, cols, vals = np.concatenate(rows), np.concatenate(cols), np.concatenate(vals)
        free = ~D.ravel()
        keep = free[rows]                                  # Dirichlet rows become identity
        A = sp.coo_matrix((vals[keep], (rows[keep], cols[keep])), shape=(N, N)).tocsr()
        dvals = np.where(free, diag, 1.0)
        A = A + sp.diags(dvals)
        self.A = A.tocsc()
        self.lu = spla.splu(self.A)
        self.cell_volume = float(np.prod(h))
        self.h = h

    def _weights(self):
        """Trilinear weights from every site to its 8 surrounding nodes (sparse matrix nodes x sites)."""
        P = self.positions
        shape = self.shape
        idx, w = [], []
        frac = []
        for ax in range(3):
            a = self.axes[ax]
            if len(a) == 1:
                frac.append((np.zeros(len(P), int), np.zeros(len(P))))
                continue
            f = (P[:, ax] - a[0]) / (a[1] - a[0])
            f = np.clip(f, 0, len(a) - 1 - 1e-12)
            i0 = np.floor(f).astype(int)
            frac.append((i0, f - i0))
        rows, cols, vals = [], [], []
        for dx in (0, 1):
            for dy in (0, 1):
                for dz in (0, 1):
                    ii = [np.minimum(frac[ax][0] + d, shape[ax] - 1) for ax, d in enumerate((dx, dy, dz))]
                    ww = np.ones(len(P))
                    for ax, d in enumerate((dx, dy, dz)):
                        t = frac[ax][1]
                        ww = ww * (t if d else 1 - t)
                    rows.append(np.ravel_multi_index(ii, shape))
                    cols.append(np.arange(len(P)))
                    vals.append(ww)
        self.W = sp.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
                               shape=(int(np.prod(shape)), len(P))).tocsr()

    # -- solve ------------------------------------------------------------------------------------------------
    def solve(self, site_charge, phi_left: float, phi_right: float, gate_voltages=None):
        """phi on the grid (volts) for charges per site (in e: holes / donors positive), the lead planes at
        phi_left / phi_right and each gate at its voltage (``gate_voltages`` overrides the boxes' own)."""
        q = self.W @ np.asarray(site_charge, dtype=float)
        b = -q / EPS0
        bc = np.zeros(self.shape)
        bc[0], bc[-1] = phi_left, phi_right
        volts = gate_voltages if gate_voltages is not None else [g.get("voltage", 0.0) for g in self.gates]
        for mask, v in zip(self.gate_masks, volts):
            bc[mask] = float(v)
        D = self.dirichlet.ravel()
        b[D] = bc.ravel()[D]
        return self.lu.solve(b).reshape(self.shape)

    def at_sites(self, phi):
        """Grid potential read at the sites (same weights as the charge spreading)."""
        return self.W.T @ phi.ravel()
