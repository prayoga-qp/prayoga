# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Recursive Green's functions (RGF) on a Kwant device, for the self-consistent loop and the LDOS.

The charge density needs G(z) = (z S - H - P - Sigma_L(z) - Sigma_R(z))^-1 at complex energies (the equilibrium
contour) and columns of G at real energies (the bias window). Kwant's solvers give G only between leads, so the
density is computed here, on the same finalised system:

* the scattering region is cut into blocks along the transport direction (one or more transport cells per block,
  enough that only neighbouring blocks are coupled), so G is found in O(blocks x width^3);
* lead self-energies: at real energies Kwant's mode solver (``kwant.physics.selfenergy``, exact); at complex
  energies Sancho-Rubio decimation of the same lead cell (checked against Kwant in the tests). A lead held at
  potential u: Sigma_u(z) = Sigma_0(z - u).

Non-orthogonal fits (the overlap S of the SK fit): Kwant holds H - E S through the parameter E_S (system.py),
so H and S are read back from the finalised system (H at E_S = 0, S = 1 + H(E_S=0) - H(E_S=1)). The solver uses
z S - H everywhere, a local potential u enters as P = (u S + S u) / 2 (u on the diagonal: the usual u for an
orthogonal fit), and densities are Mulliken populations n_i = Re (rho S)_ii, which add up to the number of
electrons. This is patch P1 of the design done in the wrapper - Kwant itself is not changed: its transmission
already works with E_S, and everything that needs S beyond that (density, LDOS, self-consistency) is here.
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as sp

SR_TOL = 1e-12
SR_MAX_IT = 200
ROUND = 12


def surface_green_A(A00, A01, A10, tol=SR_TOL, max_it=SR_MAX_IT):
    """Surface Green's function of a semi-infinite chain of cells given A = z S - H: A00 on each cell, A01 from the
    surface cell to the next, A10 back (Lopez Sancho, Lopez Sancho & Rubio 1985). Converges for Im z > 0 and
    outside the bands."""
    es, e = A00.astype(complex), A00.astype(complex)
    a, b = A01.astype(complex), A10.astype(complex)
    for _ in range(max_it):
        g = np.linalg.inv(e)
        agb, bga = a @ g @ b, b @ g @ a
        es = es - agb
        e = e - agb - bga
        a, b = -(a @ g @ a), -(b @ g @ b)
        if max(np.abs(a).max(), np.abs(b).max()) < tol:
            break
    return np.linalg.inv(es)


def surface_green(z, h, a, b, tol=SR_TOL, max_it=SR_MAX_IT):
    """Orthogonal form: on-site block h, coupling a (H01) from the surface cell to the next, b = H10."""
    n = h.shape[0]
    return surface_green_A(z * np.eye(n) - h, -a, -b, tol, max_it)


def _sym(u, S):
    """(u S + S u) / 2 for diagonal u given as vectors u (rows) and u (columns)."""
    return 0.5 * (u[0][:, None] + u[1][None, :]) * S


class Lead:
    """One lead of the device: its cell, its coupling (and overlaps), and the device orbitals it attaches to."""

    def __init__(self, ilead, sys_lead, iface_orbs, params=None, non_orthogonal=False):
        self.index = ilead
        self.kwant_lead = sys_lead
        self.params = dict(params or {})
        self.non_orthogonal = bool(non_orthogonal)
        p0 = {**self.params, "E_S": 0.0} if non_orthogonal else self.params
        self.h = np.asarray(sys_lead.cell_hamiltonian(params=p0), dtype=complex)
        self.V = np.asarray(sys_lead.inter_cell_hopping(params=p0), dtype=complex)  # (cell, iface)
        nc, ni = self.V.shape
        if non_orthogonal:
            p1 = {**self.params, "E_S": 1.0}
            self.Sc = np.eye(nc) + (self.h - np.asarray(sys_lead.cell_hamiltonian(params=p1))).real
            self.SV = (self.V - np.asarray(sys_lead.inter_cell_hopping(params=p1))).real
        else:
            self.Sc = np.eye(nc)
            self.SV = np.zeros((nc, ni))
        # the interface sites belong to the neighbouring cell: their copies in the cell give the columns of the
        # cell-to-cell coupling (H[cell n, cell n-1])
        sites = list(sys_lead.sites)
        ncell = sys_lead.cell_size
        cell_index = {s: i for i, s in enumerate(sites[:ncell])}
        offs = np.concatenate([[0], np.cumsum([s.family.norbs for s in sites[:ncell]])]).astype(int)
        cols = []
        for s in sites[ncell:]:
            c = cell_index[sys_lead.symmetry.to_fd(s)]
            cols.extend(range(offs[c], offs[c + 1]))
        self.cols = np.array(cols, dtype=int)
        self.Vf = np.zeros((nc, nc), complex)
        self.Vf[:, cols] = self.V
        self.SVf = np.zeros((nc, nc))
        self.SVf[:, cols] = self.SV
        self.orbs = np.asarray(iface_orbs, dtype=int)          # device orbitals of the interface, Kwant's order
        self._cache = {}

    def blocks(self, onsite=None):
        """(h, Vf) of the lead cell with an extra on-site potential per cell orbital (P = (u S + S u) / 2)."""
        if onsite is None:
            return self.h, self.Vf
        u = np.asarray(onsite, dtype=float)
        return self.h + _sym((u, u), self.Sc), self.Vf + _sym((u, u), self.SVf)

    def sigma(self, z, shift=0.0, onsite=None, tag=None):
        """Sigma(z) on the interface orbitals, the lead held at potential ``shift`` (eV). ``onsite``: an extra
        on-site potential per orbital of the lead cell (a mean-field Hubbard term, spin channel ``tag`` - the
        cache key, so one tag must always mean the same onsite)."""
        w = complex(z) - shift
        key = (round(w.real, ROUND), round(w.imag, ROUND), tag)
        hit = self._cache.get(key)
        if hit is None:
            h, Vf = self.blocks(onsite)
            V = Vf[:, self.cols]
            if abs(w.imag) < 1e-12:                             # real energy: Kwant's mode solver (exact)
                from kwant.physics import selfenergy
                # flat band (the zigzag edge state at E = 0) / band edge: retried a hair above, as observables._retry.
                # Kwant reports these as a LinAlgError or, depending on the LAPACK build (MKL on Windows), as a
                # RuntimeError "Found a mode with zero or close to zero velocity".
                for e in (w.real, w.real + 1e-7, w.real + 1e-5, w.real + 1e-4):
                    try:
                        hit = np.asarray(selfenergy(h - e * self.Sc, V - e * self.SV), dtype=complex)
                        break
                    except np.linalg.LinAlgError:
                        continue
                    except RuntimeError as exc:
                        if not any(word in str(exc) for word in ("velocity", "propagating")):
                            raise
                if hit is None:
                    raise np.linalg.LinAlgError(f"lead self-energy at E = {w.real}")
            else:
                A00 = w * self.Sc - h
                A10 = w * self.SVf - Vf                         # cell n+1 -> n is H[n+1, n] = Vf
                A01 = w * self.SVf.T - Vf.conj().T
                g = surface_green_A(A00, A01, A10)
                M = V - w * self.SV                             # -A[cell 0, interface]
                Mbar = V - np.conj(w) * self.SV
                hit = Mbar.conj().T @ g @ M
            self._cache[key] = hit
        return hit

    def surface(self, z, shift=0.0, onsite=None, tag=None):
        """(g, M, Mbar) at z: the lead's surface Green's function and the couplings A[cell 0, interface] = -M(z),
        A[interface, cell 0] = -Mbar^+ - what the Mulliken populations of the interface orbitals need (their
        overlap with the lead). Real energies are taken a hair above the axis (1e-9 eV)."""
        w = complex(z) - shift
        if abs(w.imag) < 1e-12:
            w = w + 1e-9j
        key = ("g", round(w.real, ROUND), round(w.imag, ROUND), tag)
        hit = self._cache.get(key)
        if hit is None:
            h, Vf = self.blocks(onsite)
            V = Vf[:, self.cols]
            g = surface_green_A(w * self.Sc - h, w * self.SVf.T - Vf.conj().T, w * self.SVf - Vf)
            hit = (g, V - w * self.SV, V - np.conj(w) * self.SV)
            self._cache[key] = hit
        return hit

    def bloch(self, k, onsite=None):
        """(H(k), S(k)) of the periodic lead (k in radians per lead period)."""
        h, Vf = self.blocks(onsite)
        H = h + Vf * np.exp(-1j * k) + Vf.conj().T * np.exp(1j * k)
        S = self.Sc + self.SVf * np.exp(-1j * k) + self.SVf.T * np.exp(1j * k)
        return H, S

    def spectrum_bounds(self, nk=16):
        lo, hi = np.inf, -np.inf
        for k in np.linspace(-np.pi, np.pi, nk):
            H, S = self.bloch(k)
            ev = np.linalg.eigvalsh(H) if not self.non_orthogonal else _geig(H, S)
            lo, hi = min(lo, ev.min()), max(hi, ev.max())
        return lo - 0.5, hi + 0.5


def _geig(H, S):
    import scipy.linalg as sla
    return sla.eigh(H, S, eigvals_only=True)


class BlockDevice:
    """A finalised two-terminal Kwant device as a block-tridiagonal matrix along the transport axis.

    ``fsyst`` must come from ``system.device`` (site tags are lattice cells; ``transport_axis`` the axis of the
    leads); ``params`` are Kwant parameters for the base Hamiltonian (a device built with ``potential=True`` is
    evaluated with V = 0; the self-consistent potential is added here, per site). ``non_orthogonal``: the
    system carries H - E_S S (a non-orthogonal fit); H and S are read back from it."""

    def __init__(self, fsyst, transport_axis: int, params=None, non_orthogonal: bool = False):
        params = dict(params or {})
        if "V" not in params:
            params["V"] = lambda site: 0.0
        self.fsyst = fsyst
        self.t = int(transport_axis)
        self.non_orthogonal = bool(non_orthogonal)
        sites = list(fsyst.sites)
        norbs = np.array([s.family.norbs for s in sites], dtype=int)
        self.site_offsets = np.concatenate([[0], np.cumsum(norbs)]).astype(int)
        self.n_orbs = int(self.site_offsets[-1])
        self.norbs = norbs
        self.orb_site = np.repeat(np.arange(len(sites)), norbs)
        self.positions = np.array([s.pos for s in sites], dtype=float)
        if non_orthogonal:
            H = sp.csr_matrix(fsyst.hamiltonian_submatrix(sparse=True, params={**params, "E_S": 0.0}))
            H1 = sp.csr_matrix(fsyst.hamiltonian_submatrix(sparse=True, params={**params, "E_S": 1.0}))
            S = (sp.identity(self.n_orbs, format="csr") + (H - H1)).real.tocsr()
            S.eliminate_zeros()
        else:
            H = sp.csr_matrix(fsyst.hamiltonian_submatrix(sparse=True, params=params))
            S = sp.identity(self.n_orbs, format="csr")
        self.H, self.S = H, S
        cell = np.array([s.tag[self.t] for s in sites], dtype=int)
        cell -= cell.min()
        orb_cell = np.repeat(cell, norbs)
        coo = (abs(H) + abs(S)).tocoo()
        reach = int(np.abs(orb_cell[coo.row] - orb_cell[coo.col]).max()) if coo.nnz else 0
        self.leads = []
        lead_params = {kk: v for kk, v in params.items() if kk not in ("V", "E_S")}
        for k, lead in enumerate(fsyst.leads):
            iface = fsyst.lead_interfaces[k]
            orbs = np.concatenate([np.arange(self.site_offsets[i], self.site_offsets[i + 1]) for i in iface])
            self.leads.append(Lead(k, lead, orbs, params=lead_params, non_orthogonal=non_orthogonal))
        iface_reach = max([int(np.ptp(orb_cell[L.orbs])) + 1 for L in self.leads] or [1])
        size = max(1, reach, iface_reach)
        ncell = int(cell.max()) + 1
        nblocks = max(1, ncell // size)                         # the last block takes the remainder
        bidx = np.minimum(orb_cell // size, nblocks - 1)
        self.blocks = [np.flatnonzero(bidx == b) for b in range(nblocks)]
        self.block_of = bidx
        self.pos_in_block = np.empty(self.n_orbs, dtype=int)
        for blk in self.blocks:
            self.pos_in_block[blk] = np.arange(len(blk))
        self.Hd = [H[blk][:, blk].toarray() for blk in self.blocks]
        self.Hc = [H[self.blocks[b]][:, self.blocks[b + 1]].toarray() for b in range(nblocks - 1)]
        self.Sd = [S[blk][:, blk].toarray().real for blk in self.blocks]
        self.Sc_ = [S[self.blocks[b]][:, self.blocks[b + 1]].toarray().real for b in range(nblocks - 1)]
        if coo.nnz and np.abs(bidx[coo.row] - bidx[coo.col]).max() > 1:
            raise ValueError("RGF: couplings reach beyond neighbouring blocks")
        for L in self.leads:
            b = set(bidx[L.orbs].tolist())
            if len(b) != 1 or (b != {0} and b != {nblocks - 1}):
                raise ValueError("RGF: a lead interface is not inside an end block")
            L.block = b.pop()
            L.local = self.pos_in_block[L.orbs]

    # -- helpers --------------------------------------------------------------------------------------------------
    def spectrum_bounds(self, U=None):
        """Lower / upper bounds of the spectrum (device and leads), with potential U."""
        if self.non_orthogonal:
            lo, hi = np.inf, -np.inf
            for L in self.leads:
                a, b = L.spectrum_bounds()
                lo, hi = min(lo, a), max(hi, b)
            if not np.isfinite(lo):
                import scipy.linalg as sla
                ev = sla.eigh(self.H.toarray(), self.S.toarray(), eigvals_only=True)
                lo, hi = ev.min(), ev.max()
            lo, hi = lo - 2.0, hi + 2.0                         # device states below the leads' bands
        else:
            absrow = np.asarray(abs(self.H).sum(axis=1)).ravel()
            d = self.H.diagonal().real
            lo, hi = (d - (absrow - abs(d))).min(), (d + (absrow - abs(d))).max()
            for L in self.leads:
                a, b = L.spectrum_bounds()
                lo, hi = min(lo, a), max(hi, b)
        if U is not None and len(U):
            lo, hi = lo + min(0.0, float(np.min(U))), hi + max(0.0, float(np.max(U)))
        return float(lo), float(hi)

    def site_to_orb(self, values_per_site):
        return np.repeat(np.asarray(values_per_site, dtype=float), self.norbs)

    def orb_to_site(self, values_per_orb):
        return np.add.reduceat(np.asarray(values_per_orb), self.site_offsets[:-1])

    # -- the solver -----------------------------------------------------------------------------------------------
    def _A(self, z, U_orb, shifts, lead_onsite=None, tag=None):
        """Blocks of A = z S - H - P - Sigma: diagonal blocks, A[n, n+1] and A[n+1, n]; and the self-energies."""
        A, off, offT = [], [], []
        u = np.zeros(self.n_orbs) if U_orb is None else np.asarray(U_orb, dtype=float)
        for b, blk in enumerate(self.blocks):
            ub = u[blk]
            if self.non_orthogonal:
                a = z * self.Sd[b] - self.Hd[b] - _sym((ub, ub), self.Sd[b])
            else:
                a = -self.Hd[b].astype(complex)
                a[np.diag_indices_from(a)] += z - ub
            A.append(a.astype(complex))
        for b in range(len(self.blocks) - 1):
            if self.non_orthogonal:
                P = self.Hc[b] + _sym((u[self.blocks[b]], u[self.blocks[b + 1]]), self.Sc_[b])
                off.append(z * self.Sc_[b] - P)
                offT.append(z * self.Sc_[b].T - P.conj().T)
            else:
                off.append(-self.Hc[b].astype(complex))
                offT.append(-self.Hc[b].conj().T.astype(complex))
        sig = []
        for k, (L, sh) in enumerate(zip(self.leads, shifts)):
            s = L.sigma(z, sh, None if lead_onsite is None else lead_onsite[k], tag)
            A[L.block][np.ix_(L.local, L.local)] -= s
            sig.append(s)
        return A, off, offT, sig

    def green(self, z, U_orb=None, shifts=None, columns=False, lead_onsite=None, tag=None, blocks=False):
        """G(z) of the device: its diagonal (all orbitals); with ``columns=True``, for every lead k the columns
        G[:, interface of k] as a full (n_orbs, n_iface_k) array; with ``blocks=True`` also the blocks
        (G[n, n], G[n, n+1], G[n+1, n]) that the Mulliken populations of a non-orthogonal fit need.
        Returns (diag, cols, sigmas) or, with blocks, (diag, cols, sigmas, (Gd, Gu, Gl))."""
        shifts = list(shifts) if shifts is not None else [0.0] * len(self.leads)
        A, off, offT, sig = self._A(z, U_orb, shifts, lead_onsite, tag)
        N = len(A)
        gL = [None] * N
        gL[0] = np.linalg.inv(A[0])
        for n in range(1, N):
            gL[n] = np.linalg.inv(A[n] - offT[n - 1] @ gL[n - 1] @ off[n - 1])
        G = [None] * N
        G[N - 1] = gL[N - 1]
        for n in range(N - 2, -1, -1):
            G[n] = gL[n] + gL[n] @ off[n] @ G[n + 1] @ offT[n] @ gL[n]
        diag = np.empty(self.n_orbs, dtype=complex)
        for blk, g in zip(self.blocks, G):
            diag[blk] = np.diagonal(g)
        cols = None
        if columns:
            cols = []
            for L in self.leads:
                c = np.zeros((self.n_orbs, len(L.orbs)), dtype=complex)
                if L.block == N - 1:                                # last column: G[n, N] = -gL[n] A[n,n+1] G[n+1, N]
                    cur = G[N - 1][:, L.local]
                    c[self.blocks[N - 1]] = cur
                    for n in range(N - 2, -1, -1):
                        cur = -gL[n] @ off[n] @ cur
                        c[self.blocks[n]] = cur
                else:                                               # first column, with right-connected gR
                    gR = [None] * N
                    gR[N - 1] = np.linalg.inv(A[N - 1])
                    for n in range(N - 2, -1, -1):
                        gR[n] = np.linalg.inv(A[n] - off[n] @ gR[n + 1] @ offT[n])
                    cur = G[0][:, L.local]
                    c[self.blocks[0]] = cur
                    for n in range(1, N):
                        cur = -gR[n] @ offT[n - 1] @ cur
                        c[self.blocks[n]] = cur
                cols.append(c)
        if not blocks:
            return diag, cols, sig
        Gu = [-gL[n] @ off[n] @ G[n + 1] for n in range(N - 1)]     # G[n, n+1]
        Gl = [-G[n + 1] @ offT[n] @ gL[n] for n in range(N - 1)]    # G[n+1, n]
        lead_terms = []                                             # G[interface, lead cell 0], G[lead cell 0, interface]
        for k, (L, sh) in enumerate(zip(self.leads, shifts)):
            g, M, Mbar = L.surface(z, sh, None if lead_onsite is None else lead_onsite[k], tag)
            GII = G[L.block][np.ix_(L.local, L.local)]
            lead_terms.append((GII @ Mbar.conj().T @ g, g @ M @ GII))
        return diag, cols, sig, (G, Gu, Gl, lead_terms)

    def mulliken_from_blocks(self, Xd, Xu, Xl, Xlead=()):
        """n_i = Re (rho S)_ii with rho = -(X - X^+) / (2 pi i) for X = int G(z) f(z) dz in blocks; ``Xlead``:
        per lead (X[interface, lead cell 0], X[lead cell 0, interface]) for the overlap with the leads."""
        n = np.zeros(self.n_orbs)
        N = len(self.blocks)
        c = -1.0 / (2j * np.pi)
        rd = [c * (x - x.conj().T) for x in Xd]
        ru = [c * (Xu[b] - Xl[b].conj().T) for b in range(N - 1)]   # rho[n, n+1]
        rl = [c * (Xl[b] - Xu[b].conj().T) for b in range(N - 1)]   # rho[n+1, n]
        for b, blk in enumerate(self.blocks):
            v = np.einsum("ij,ji->i", rd[b], self.Sd[b])
            if b < N - 1:
                v = v + np.einsum("ij,ji->i", ru[b], self.Sc_[b].T)
            if b > 0:
                v = v + np.einsum("ij,ji->i", rl[b - 1], self.Sc_[b - 1])
            n[blk] = v.real
        for L, (XI0, X0I) in zip(self.leads, Xlead):                 # overlap of the interface with the leads
            rho_I0 = -(XI0 - X0I.conj().T) / (2j * np.pi)
            n[L.orbs] += np.real(np.einsum("ij,ji->i", rho_I0, L.SV))
        return n

    def window_weights(self, cols, sig, z=None, shifts=None, lead_onsite=None, tag=None):
        """Per lead k: the spectral density n_i of G Gamma_k G^+ / (2 pi) per unit energy (Mulliken; for a
        non-orthogonal fit with the interface orbitals' overlap with the leads, which needs z, shifts, ...)."""
        out = []
        surf = []
        if self.non_orthogonal:
            shifts = list(shifts) if shifts is not None else [0.0] * len(self.leads)
            surf = [L.surface(z, sh, None if lead_onsite is None else lead_onsite[m], tag)
                    for m, (L, sh) in enumerate(zip(self.leads, shifts))]
        for k, (c, s) in enumerate(zip(cols, sig)):
            gam = 1j * (s - s.conj().T)
            cg = c @ gam
            if self.non_orthogonal:
                Sc = self.S @ c
                for L, (g, M, _) in zip(self.leads, surf):
                    Sc[L.orbs] += L.SV.T @ (g @ M @ c[L.orbs])  # psi on lead cell 0 = g M psi(interface)
            else:
                Sc = c
            w = np.real(np.einsum("ik,ik->i", cg, Sc.conj())) / (2 * np.pi)
            if self.non_orthogonal:
                # the source lead's own states on its cell 0 (g< = i f a, a = i (g - g^+)): + G_II M^+ a S_V / 2 pi
                L = self.leads[k]
                g, M, _ = surf[k]
                a = 1j * (g - g.conj().T)
                GII = c[L.orbs]
                w[L.orbs] += np.real(np.einsum("ij,ji->i", GII @ M.conj().T @ a, L.SV)) / (2 * np.pi)
            out.append(w)
        return out

    def ldos(self, E, U_orb=None, shifts=None, lead_onsite=None, tag=None):
        """LDOS per orbital at a real energy, from the leads' scattering states: sum_k diag(G Gamma_k G^+ S)/2pi
        (states / eV; Mulliken for a non-orthogonal fit; bound states are not included, as in kwant.ldos)."""
        _, cols, sig = self.green(complex(E), U_orb, shifts, columns=True, lead_onsite=lead_onsite, tag=tag)
        return sum(self.window_weights(cols, sig, complex(E), shifts, lead_onsite, tag))

    def transmission(self, E, U_orb=None, shifts=None, lead_in=0, lead_out=1, lead_onsite=None, tag=None):
        """Caroli formula T = Tr[Gamma_out G Gamma_in G^+] (equal to Kwant's scattering-matrix T; also for
        spin channels with mean-field Hubbard terms and for potentials on non-orthogonal fits)."""
        _, cols, sig = self.green(complex(E), U_orb, shifts, columns=True, lead_onsite=lead_onsite, tag=tag)
        Lout = self.leads[lead_out]
        g_in = 1j * (sig[lead_in] - sig[lead_in].conj().T)
        g_out = 1j * (sig[lead_out] - sig[lead_out].conj().T)
        Goi = cols[lead_in][Lout.orbs]                              # G[out iface, in iface]
        return float(np.real(np.trace(g_out @ Goi @ g_in @ Goi.conj().T)))
