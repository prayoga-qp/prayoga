# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Coulomb blockade of a wire weakly coupled at both ends (phase SC3): constant-interaction rate equations.

The wire is a dot with single-particle levels eps_n (meV, relative to the leads' chemical potential at zero bias) and
a charging energy E_C (= e^2 / C). A many-body state is an occupation of the levels (2^M states for M levels), with

    E(state) = sum_occupied eps_n + (E_C / 2) (N - n_g)^2,      n_g = alpha V_g / E_C + n0

(alpha the gate lever arm). Sequential tunnelling (Gamma << kT, Fermi golden rule) through the left and right
leads, each normal or a BCS-Dynes superconductor (gap Delta(B, T)):

    adding to level n from lead a:     Gamma_a w_a,n  rho_a(x) f(x)           x = E(N+1) - E(N) - mu_a
    removing from level n to lead a:   Gamma_a w_a,n  rho_a(x) (1 - f(x))     x = E(N) - E(N-1) - mu_a

with mu_L = eta V, mu_R = -(1 - eta) V (bias split eta, 0.5 = symmetric; phase SC5: unequal junction
capacitances divide the bias unevenly). The steady state of the master equation gives the current and dI/dV: Coulomb diamonds
in a G(V_g, V) map - their height is the addition energy E_C + level spacing; with superconducting leads the
diamonds open by 2 Delta per superconductor in bias (quasiparticles need Delta on each side).

Levels come from the model (the closed wire's normal-state spectrum, with the field: the g-tensor Zeeman term and
Peierls phases of prayoga_negf.sc), or are entered. ``w_a,n`` = 1 (constant rates) or the level's weight on the first
/ last cell of the wire (rates from the wavefunctions).

Dense levels (phase SC4, :func:`island_current`): a long wire has levels much closer than E_C (a 1 um Te wire: ~0.1
meV), so it charges as a metallic island - orthodox theory: charge states n, E(n) = (E_C / 2)(n - n_g)^2, and through
junction a (conductance G_a, BCS-Dynes lead)

    rate(dE) = (G_a / e^2) Gamma_a(dE),   Gamma_a(dE) = int rho_a(E) f(E) [1 - f(E - dE)] dE

for an electron that costs dE (in: E(n+1) - E(n) - mu_a; out: E(n-1) - E(n) + mu_a). Above the thresholds G tends
to the series conductance of the two junctions; the island's spin (Zeeman) splitting does not move the thresholds of
a dense spectrum. The discrete-level model keeps at most 8 levels and is right when the spacing is large.
"""
from __future__ import annotations

import numpy as np

HBAR_EVS = 6.582119569e-16            # eV s
E_CHARGE = 1.602176634e-19
G0 = 7.748091729e-5                    # 2e^2/h in S
K_B_MEV = 8.617333262e-2               # meV/K
MAX_LEVELS = 8


def _bcs(x, delta, gamma):
    if delta <= 0:
        return np.ones_like(x)
    z = x + 1j * gamma
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.abs(np.real(z / np.sqrt(z * z - delta * delta)))
    return np.where(np.isfinite(r), r, 0.0)


def _fermi(x, kT):
    return 0.5 * (1.0 - np.tanh(x / (2.0 * kT)))


class RateModel:
    """The states and transitions of M levels (built once); ``current`` solves one (n_g, V) point."""

    def __init__(self, eps_meV, E_C: float, wL=None, wR=None):
        self.eps = np.asarray(eps_meV, float)
        M = len(self.eps)
        if not 1 <= M <= MAX_LEVELS:
            raise ValueError(f"rate equations: 1 … {MAX_LEVELS} levels")
        self.M, self.E_C = M, float(E_C)
        self.wL = np.ones(M) if wL is None else np.asarray(wL, float)
        self.wR = np.ones(M) if wR is None else np.asarray(wR, float)
        S = 1 << M
        self.N = np.array([bin(s).count("1") for s in range(S)])
        self.E_single = np.array([sum(self.eps[n] for n in range(M) if s >> n & 1) for s in range(S)])
        src, dst, lev = [], [], []
        for s in range(S):
            for n in range(M):
                if not s >> n & 1:
                    src.append(s), dst.append(s | (1 << n)), lev.append(n)
        self.src, self.dst, self.lev = np.array(src), np.array(dst), np.array(lev)     # additions; removals reversed

    def energies(self, n_g: float) -> np.ndarray:
        return self.E_single + 0.5 * self.E_C * (self.N - n_g) ** 2

    def ground_N(self, n_g: float) -> int:
        return int(self.N[np.argmin(self.energies(n_g))])

    def current(self, n_g, V, T, gL=1.0, gR=1.0, dL=0.0, dR=0.0, dynes=0.01, eta=0.5):
        """Current from the left lead into the dot, in units of e Gamma_0 / hbar (rates gL, gR relative); the bias
        divides as mu_L = eta V, mu_R = -(1 - eta) V."""
        E = self.energies(n_g)
        dE = E[self.dst] - E[self.src]                                   # addition energies of each transition
        kT = max(K_B_MEV * float(T), 1e-4)
        S = len(E)
        W = np.zeros((S, S))
        flows = {}
        for lead, mu, g, d, w in (("L", eta * V, gL, dL, self.wL), ("R", -(1.0 - eta) * V, gR, dR, self.wR)):
            x = dE - mu
            rho = _bcs(x, d, dynes)
            add = g * w[self.lev] * rho * _fermi(x, kT)
            rem = g * w[self.lev] * rho * (1.0 - _fermi(x, kT))
            np.add.at(W, (self.dst, self.src), add)
            np.add.at(W, (self.src, self.dst), rem)
            flows[lead] = (add, rem)
        W[np.diag_indices(S)] = -W.sum(axis=0)
        A = W.copy()
        A[0, :] = 1.0
        b = np.zeros(S)
        b[0] = 1.0
        try:
            P = np.linalg.solve(A, b)
        except np.linalg.LinAlgError:
            P = np.linalg.lstsq(A, b, rcond=None)[0]
        add, rem = flows["L"]
        return float(np.sum(P[self.src] * add) - np.sum(P[self.dst] * rem))


ISLAND_EGRID = np.linspace(-4.0, 4.0, 4001)               # meV: the integration grid of the orthodox rates


def island_gamma(d: float, dynes: float, T: float, dEs) -> np.ndarray:
    """Gamma(dE) (meV) = int rho(E) f(E) [1 - f(E - dE)] dE for an array of costs dE (meV); rho BCS-Dynes (gap d)."""
    kT = max(K_B_MEV * float(T), 1e-4)
    E = ISLAND_EGRID
    r = _bcs(E, d, dynes) * _fermi(E, kT)
    dEs = np.asarray(dEs, float).ravel()
    out = np.empty(len(dEs))
    for a in range(0, len(dEs), 2048):                        # bounded memory
        blk = dEs[a:a + 2048]
        out[a:a + 2048] = np.trapezoid(r[None, :] * (1.0 - _fermi(E[None, :] - blk[:, None], kT)), E, axis=1)
    return out


def island_current(n_g: float, V, E_C: float, dL: float, dR: float, gL: float, gR: float, T: float,
                   dynes: float = 0.01, n_states: int = 4, eta: float = 0.5) -> np.ndarray:
    """Current (units of G x mV: with G_a in 2e^2/h, dI/dV comes out in 2e^2/h) through a dense-level island at
    gate charge ``n_g`` for each bias V (mV): mu_L = eta V, mu_R = -(1 - eta) V (eta 0.5: symmetric); charge states round(n_g) +- n_states."""
    V = np.atleast_1d(np.asarray(V, float))
    n0 = int(np.round(n_g))
    ns = np.arange(n0 - n_states, n0 + n_states + 1)
    E = 0.5 * E_C * (ns - n_g) ** 2
    up = E[1:] - E[:-1]                                       # E(n+1) - E(n)
    K = len(ns)
    rates = []
    for sgn, d, g in ((float(eta), dL, gL), (float(eta) - 1.0, dR, gR)):
        mu = sgn * V[:, None]
        rin = g * island_gamma(d, dynes, T, up[None, :] - mu).reshape(len(V), K - 1)
        rout = g * island_gamma(d, dynes, T, -up[None, :] + mu).reshape(len(V), K - 1)
        rates.append((rin, rout))
    I = np.zeros(len(V))
    lo, hi = np.arange(K - 1), np.arange(1, K)
    for iv in range(len(V)):
        W = np.zeros((K, K))
        for rin, rout in rates:
            W[hi, lo] += rin[iv]
            W[lo, hi] += rout[iv]
        W[np.diag_indices(K)] = -W.sum(axis=0)
        A = W.copy()
        A[0, :] = 1.0
        b = np.zeros(K)
        b[0] = 1.0
        P = np.linalg.solve(A, b)
        rin, rout = rates[0]
        I[iv] = float(np.sum(P[:-1] * rin[iv]) - np.sum(P[1:] * rout[iv]))
    return I


def island_conductance(n_g, V, E_C, dL, dR, gL, gR, T, dynes=0.01, eta=0.5) -> np.ndarray:
    """dI/dV (2e^2/h) of the dense-level island over the bias grid V (mV); bias split ``eta``."""
    V = np.asarray(V, float)
    I = island_current(n_g, V, E_C, dL, dR, gL, gR, T, dynes, eta=eta)
    return np.gradient(I, V) if len(V) > 2 else np.zeros_like(I)


def levels_from_model(model, transport_axis: int, length: int, cells: dict, sc, n_levels: int,
                      non_orthogonal: bool = False):
    """The ``n_levels`` single-particle levels of the closed wire nearest the chemical potential (meV; the field,
    gate and mu of ``sc`` included, no pairing) and each level's weight on the first and last cell (normalized to
    their largest value)."""
    from .sc import closed_wire, normal_state
    if non_orthogonal:
        raise ValueError("Coulomb diamonds from the model: non-orthogonal models are not supported yet - enter the "
                         "levels, or use an orthogonal or Wannier model.")
    fs = closed_wire(model, transport_axis, length, cells)[0].finalized()
    H = fs.hamiltonian_submatrix(params={"sc": normal_state(sc).replace(regions=[], leads={})}, sparse=True).tocsr()
    e_idx, first, last = [], [], []
    off = 0
    for s in fs.sites:
        no = s.family.norbs
        idx = list(range(off, off + no // 2))
        e_idx += idx
        t = s.tag[int(transport_axis)]
        if t == 0:
            first += idx
        if t == int(length) - 1:
            last += idx
        off += no
    if len(e_idx) > 8000:
        raise ValueError(f"Coulomb diamonds: the closed wire has {len(e_idx)} electron orbitals; at most 8000 "
                         "(dense diagonalization) - a shorter wire or a coarser grid, or enter the levels.")
    He = H[e_idx][:, e_idx].toarray()
    w, v = np.linalg.eigh(He)
    pos = {k: n for n, k in enumerate(e_idx)}
    order = np.argsort(np.abs(w))[: int(n_levels)]
    order = np.sort(order)
    fL = [pos[k] for k in first]
    fR = [pos[k] for k in last]
    wL = np.sum(np.abs(v[fL][:, order]) ** 2, axis=0)
    wR = np.sum(np.abs(v[fR][:, order]) ** 2, axis=0)
    norm = max(float(wL.max(initial=0)), float(wR.max(initial=0)), 1e-30)
    return 1e3 * w[order], wL / norm, wR / norm


def diamond_map(rm: RateModel, Vg, V, lever_arm: float, n0: float, T: float, gamma_L_ueV: float, gamma_R_ueV: float,
                dL: float, dR: float, dynes: float, check=None, progress=None, eta: float = 0.5,
                ng_shift: float = 0.0) -> dict:
    """I (nA) and dI/dV (2e^2/h) on the grid V_g (mV) x V (mV); the ground-state charge at zero bias per V_g.
    ``eta`` the bias split; ``ng_shift`` a gate-charge offset added to every n_g (e.g. the field's, B^T Q B)."""
    Vg, V = np.asarray(Vg, float), np.asarray(V, float)
    g0 = max(gamma_L_ueV, gamma_R_ueV) * 1e-6                         # eV
    unit = E_CHARGE * g0 / HBAR_EVS * 1e9                             # e Gamma / hbar in nA
    I = np.zeros((len(Vg), len(V)))
    Nz = []
    for a, vg in enumerate(Vg):
        if check:
            check()
        ng = lever_arm * vg / rm.E_C + n0 + ng_shift
        for b, v in enumerate(V):
            I[a, b] = unit * rm.current(ng, v, T, gamma_L_ueV * 1e-6 / g0, gamma_R_ueV * 1e-6 / g0, dL, dR, dynes,
                                        eta=eta)
        Nz.append(rm.ground_N(ng))
        if progress:
            progress(a + 1, len(Vg))
    G = np.gradient(I, V * 1e-3, axis=1) * 1e-9 / G0 if len(V) > 2 else np.zeros_like(I)
    return {"I_nA": I, "G": G, "N0": Nz}
