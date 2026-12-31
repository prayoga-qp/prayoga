# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Mean-field Hubbard U for the self-consistent loop (Phase 2c): collinear magnetism such as the edge moments of
zigzag graphene ribbons.

Every orbital feels the opposite spin's occupation of the same orbital:

    H_up = H + U (n_down - n0_down),     H_down = H + U (n_up - n0_up)

(n0: the non-magnetic flat-band occupation, so the non-magnetic state carries no Hubbard potential; at half
filling this is the usual U (n - 1/2)). U is given per element; it acts within each orbital, which is the
Hubbard model for one-orbital-per-atom fits (graphene p_z) and the simplest choice otherwise.

Spin channels: for a spin-degenerate fit the two spins are solved as two copies of the model; for a spin-doubled
collinear fit (magnetic, no spin-orbit coupling) the Hubbard potential couples the up and down orbitals of each
site (up orbitals first, as in system.spin_conservation_law). Spin-orbit fits are refused (that needs
non-collinear mean field).

Leads: the semi-infinite leads are the same ribbon, so their magnetic state is solved first, as a periodic
system with k-points (``lead_mean_field``), and the device starts from it; the leads keep that state while the
device is solved. With ``lead_magnetism: false`` the leads stay non-magnetic.

Method as in O. V. Yazyev, Rep. Prog. Phys. 73, 056501 (2010) (mean-field Hubbard model of graphene
nanostructures).
"""
from __future__ import annotations

import zlib

import numpy as np

from .density import fermi

HUB_DEFAULTS = {"U": 0.0, "seed": "auto", "lead_magnetism": True, "k_points": 96, "seed_moment": 0.2}
SEEDS = ("auto", "staggered", "ferro", "random", "none")


def merged_hubbard(h: dict | None) -> dict:
    out = dict(HUB_DEFAULTS)
    out.update(h or {})
    return out


def hubbard_active(h: dict | None) -> bool:
    if not h:
        return False
    U = h.get("U", 0.0)
    return any(float(v) > 0 for v in U.values()) if isinstance(U, dict) else float(U) > 0


def validate_hubbard(h: dict) -> list:
    errs = []
    U = h.get("U", 0.0)
    vals = list(U.values()) if isinstance(U, dict) else [U]
    try:
        if any(float(v) < 0 for v in vals):
            errs.append("hubbard: U must be >= 0 eV")
    except (TypeError, ValueError):
        errs.append("hubbard: U is a number or {element: number}")
    if h.get("seed") not in SEEDS:
        errs.append(f"hubbard: seed must be one of {SEEDS}")
    if not 8 <= int(h.get("k_points", 96)) <= 2000:
        errs.append("hubbard: k_points between 8 and 2000")
    return errs


def sublattice_colors(model):
    """+1 / -1 per site of the model's cell if its nearest-neighbour bonds form a bipartite lattice (graphene's
    A and B sublattices), else None."""
    bonds = model.bonds
    if not bonds:
        return None
    d = np.array([np.linalg.norm(b["d_vec"]) for b in bonds])
    nn = [b for b, x in zip(bonds, d) if x <= d.min() * (1 + 1e-3)]
    color = {}
    for start in range(model.n_sites):
        if start in color:
            continue
        color[start] = 1
        stack = [start]
        while stack:
            i = stack.pop()
            for b in nn:
                if b["i"] != i:
                    continue
                j = b["j"]
                if j == i:
                    return None
                if j not in color:
                    color[j] = -color[i]
                    stack.append(j)
                elif color[j] == color[i]:
                    return None
    return np.array([color[i] for i in range(model.n_sites)])


def _stable_random(key) -> float:
    return np.random.default_rng(zlib.crc32(repr(key).encode())).uniform(-1, 1)


class OrbitalSpins:
    """Per orbital of a list of Kwant sites: its element's U, and (spin-doubled fits) its spin and partner."""

    def __init__(self, model, sites, U):
        names = {f"{sp}{i}": (sp, i) for i, sp in enumerate(model.species)}
        norbs = [s.family.norbs for s in sites]
        species = np.repeat([names[s.family.name][0] for s in sites], norbs)
        colors = sublattice_colors(model)
        self.colors = None if colors is None else np.repeat([colors[names[s.family.name][1]] for s in sites], norbs)
        if isinstance(U, dict):
            self.U = np.array([float(U.get(sp, 0.0)) for sp in species])
        else:
            self.U = np.full(len(species), float(U))
        self.spinful = model.spinful
        self.n = len(species)
        if self.spinful:
            spin, partner = [], []
            off = 0
            for no in norbs:
                h = no // 2
                spin += [1] * h + [-1] * h
                partner += [off + h + i for i in range(h)] + [off + i for i in range(h)]
                off += no
            self.spin = np.array(spin)
            self.partner = np.array(partner)

    @property
    def channels(self):
        """(tag, weight) of the spin channels: two copies of a spin-degenerate model, or the spin-doubled model."""
        return [("spin", 1)] if self.spinful else [("up", 1), ("down", 1)]

    def potential(self, n, n0):
        """Hubbard potential per channel from occupations per channel (arrays (channels, orbitals))."""
        if self.spinful:
            return np.array([self.U * (n[0][self.partner] - n0[0][self.partner])])
        return np.array([self.U * (n[1] - n0[1]), self.U * (n[0] - n0[0])])

    def moments(self, n):
        """n_up - n_down per orbital (in Bohr magnetons)."""
        if self.spinful:                       # on the up orbital of each pair; 0 on the down one
            return np.where(self.spin > 0, n[0] - n[0][self.partner], 0.0)
        return n[0] - n[1]

    def seed(self, n0, kind: str, amount: float, keys=None):
        """Starting occupations: a small moment on every orbital with U > 0 - staggered on the two sublattices of
        a bipartite lattice (the mean-field ground state of graphene), ferromagnetic, or random (reproducible:
        drawn per orbital ``key``, so leads and device agree); "auto" = staggered where possible."""
        if kind == "none":
            return np.array(n0, dtype=float)
        if kind == "auto":
            kind = "staggered" if self.colors is not None else "random"
        if kind == "staggered" and self.colors is None:
            raise ValueError("A staggered start needs a bipartite lattice (nearest neighbours on two sublattices).")
        if kind == "random":
            if keys is None:
                keys = list(range(self.n))
            d = np.array([_stable_random(k) for k in keys])
        elif kind == "staggered":
            d = self.colors.astype(float)
        else:
            d = np.ones(self.n)
        d = amount / 2 * d * (self.U > 0)
        n = np.array(n0, dtype=float)
        if self.spinful:
            up = self.spin > 0
            n[0] = n[0] + np.where(up, d, 0.0) - np.where(~up, d[self.partner], 0.0)
        else:
            n[0], n[1] = n[0] + d, n[1] - d
        return n


def _periodic_density(lead, onsites, mu, kT, nk):
    """Occupation per orbital of the periodic lead, per channel (onsite potential per channel; Mulliken
    populations for a non-orthogonal fit)."""
    ks = 2 * np.pi * (np.arange(nk) + 0.5) / nk - np.pi
    out = []
    for w in onsites:
        acc = np.zeros(len(lead.h))
        for k in ks:
            H, S = lead.bloch(k, w)
            if lead.non_orthogonal:                    # H c = E S c, c^+ S c = 1; Mulliken populations
                import scipy.linalg as sla
                e, v = sla.eigh(H, S)
                acc += (np.real(v.conj() * (S @ v)) * fermi(e, mu, kT)).sum(axis=1)
            else:
                e, v = np.linalg.eigh(H)
                acc += (np.abs(v) ** 2 * fermi(e, mu, kT)).sum(axis=1)
        out.append(acc / nk)
    return np.array(out)


def lead_mean_field(lead, spins: OrbitalSpins, mu: float, kT: float, nk: int = 96, seed: str = "random",
                    amount: float = 0.2, keys=None, tol: float = 1e-6, max_iter: int = 400, log=None):
    """The self-consistent mean-field state of a periodic lead. Returns dict with W (Hubbard potential per
    channel per cell orbital), n, n0 (non-magnetic), moments, iterations, converged."""
    from .scf import Anderson
    nch = len(spins.channels)
    zero = [np.zeros(len(lead.h))] * nch
    n0 = _periodic_density(lead, zero, mu, kT, nk)
    n = spins.seed(n0, seed, amount, keys)
    W = spins.potential(n, n0)
    mixer = Anderson(0.5, 8, 1.0)
    converged = False
    for it in range(1, max_iter + 1):
        n = _periodic_density(lead, list(W), mu, kT, nk)
        F = spins.potential(n, n0) - W
        err = float(np.abs(F).max())
        if err < tol:
            W = W + F
            converged = True
            break
        W = mixer.step(W.ravel(), F.ravel()).reshape(W.shape)
    if log:
        log(f"[Hubbard] lead {lead.index}: {'converged' if converged else 'NOT converged'} in {it} iterations, "
            f"max |m| = {np.abs(spins.moments(n)).max():.4f} muB")
    return {"W": W, "n": n, "n0": n0, "moments": spins.moments(n), "iterations": it, "converged": converged}
