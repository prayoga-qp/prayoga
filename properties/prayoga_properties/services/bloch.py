# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The Bloch kernel: H(k), its k-derivatives, eigenstates and operators of any common model, for many k at once.

    K = Kernel(model)
    H = K.H(k_cart)                    # (n, D, D)  in the orbital-centre gauge (below)
    dH = K.dH(k_cart, 0)               # dH/dk_x (eV Å); K.dH(k_cart, [1, 1, 0]): along any vector
    H, (dx, dy), S = K.H_dH(k_cart, [0, 1], spin="z")   # several at once, sharing the Bloch sum (Hall calculators)
    d2H = K.d2H(k_cart, 0, 1)          # d²H/dk_x dk_y (eV Å²)
    E, U = K.eig(k_cart)               # ascending; U columns in the (Löwdin-)orthonormal basis; cached

Convention (recorded in every result): phases exp(i k·(R + c_j - c_i)) with c the orbital centres (SK orbitals sit on
their atom, Wannier functions keep their own centre). This is SKFitter's convention for SK models, and it is the one
in which the Berry curvature at a k-point is physical; band energies and integrated quantities do not depend on it.

H(R) is gathered once from the model's on-site and hopping blocks (the common interface), so the cost per k is a
sum over the cells R. Orthogonal models get analytic derivatives:
    H = G0,  dH_a = i (G_a + Δ_a∘G0),  d²H_ab = -(G_ab + Δ_b∘G_a + Δ_a∘G_b + Δ_aΔ_b∘G0)
with G_x... = U† (Σ_R R_x... e^{ik·R} H(R)) U, U = diag(e^{ik·c}) and Δ_a[i, j] = c_j,a - c_i,a.
Non-orthogonal models use the Löwdin-orthogonalised H = S^-1/2 H S^-1/2 (as SKFitter and its Wannier export do)
and central finite differences (step ``delta``) for its derivatives.

Spin: ``K.spin(k_cart, n)`` is n·σ(k) for any axis n (Cartesian). A model with spin matrices (spinor Wannier
functions: σ(i, j, R) = <i,0|σ|j,R> from the run's .spn) gets σ(k) = Σ_R σ(i, j, R) e^{ik·(R + c_j - c_i)}: the same
R list, the same orbital centres and the same ``_sum`` as H(k), so J = ½{σ, ∂H} never mixes two gauges. The
Wigner-Seitz degeneracies and images are already in both: the Wannier reader divides H(R) and σ(R) by the same
degeneracies and folds them onto the same images (prayoga_tb.wannier90), and the kernel adds no weights of its own.
Other spinful models: the ideal σ of the basis (each site's spin-up orbitals, then spin-down), the same at every k.
"""
from __future__ import annotations

from collections import OrderedDict

import numpy as np

CHUNK_BYTES = 64 * 2 ** 20
_AXES = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}


def spin_vector(n) -> np.ndarray:
    """A spin axis ("x", "y", "z" or three Cartesian numbers) as a unit vector."""
    v = np.array(_AXES[n] if isinstance(n, str) else n, dtype=float).reshape(3)
    norm = float(np.linalg.norm(v))
    if not np.isfinite(norm) or norm < 1e-12:
        raise ValueError("The spin axis n must be a non-zero vector.")
    return v / norm


EIG_BYTES = 2e8                 # Hamiltonians held at once when only the eigenvalues are wanted


class Kernel:
    def __init__(self, model, delta: float = 1e-4, cache: int = 8):
        self.model = model
        self.delta = float(delta)
        self.lattice = np.asarray(model.lattice, float)
        self.dims = [int(model.norbs(i)) for i in range(model.n_sites)]
        self.offsets = np.concatenate([[0], np.cumsum(self.dims)]).astype(int)
        self.D = int(self.offsets[-1])
        self.site_of = np.repeat(np.arange(model.n_sites), self.dims)
        self.centres = np.concatenate([np.asarray(model.orbital_centres(i), float).reshape(-1, 3)
                                       for i in range(model.n_sites)])
        self.non_orthogonal = bool(getattr(model, "non_orthogonal", False))
        self._gather()
        self.Delta = self.centres[None, :, :] - self.centres[:, None, :]        # (D, D, 3): c_j - c_i
        self.Delta = np.moveaxis(self.Delta, 2, 0)                                # (3, D, D)
        self._cache: OrderedDict = OrderedDict()
        self._cache_size = int(cache)
        self.n_diagonalised = 0

    # -- H(R) ---------------------------------------------------------------------------------------------------
    def _gather(self):
        m, o, D = self.model, self.offsets, self.D
        cart = np.asarray(m.cart_coords, float)
        blocks, sblocks = {}, {}

        def put(store, R, i, j, blk):
            M = store.get(R)
            if M is None:
                M = store[R] = np.zeros((D, D), dtype=complex)
            M[o[i]:o[i + 1], o[j]:o[j + 1]] += blk
        for i in range(m.n_sites):
            put(blocks, (0, 0, 0), i, i, np.asarray(m.onsite(i), complex))
            if self.non_orthogonal:
                put(sblocks, (0, 0, 0), i, i, np.eye(self.dims[i]))
        inv = np.linalg.inv(self.lattice)
        for b in m.bonds:
            i, j, d = int(b["i"]), int(b["j"]), np.asarray(b["d_vec"], float)
            R = b.get("R")
            if R is None:
                R = np.rint((cart[i] + d - cart[j]) @ inv).astype(int)
            R = tuple(int(x) for x in R)
            put(blocks, R, i, j, np.asarray(m.hopping(i, j, d), complex))
            if self.non_orthogonal:
                put(sblocks, R, i, j, np.asarray(m.hopping(i, j, d, overlap=True), complex))
        # spinor Wannier functions: their σ(R) shares H's R list (cells where only σ is non-zero join it with H = 0)
        sm = None if self.non_orthogonal else getattr(m, "spin_matrices", None)
        self._spin_blocks = dict(sm) if sm else None
        for (i, j, R) in (self._spin_blocks or {}):
            R = tuple(int(x) for x in R)
            if R not in blocks:
                blocks[R] = np.zeros((D, D), dtype=complex)
        self.R = np.array(sorted(blocks), dtype=int)
        self.Rcart = self.R @ self.lattice
        self.HR = np.array([blocks[tuple(r)] for r in self.R])
        self.SR = np.array([sblocks.get(tuple(r), np.zeros((D, D), complex)) for r in self.R]) \
            if self.non_orthogonal else None
        self.reach = np.abs(self.R).max(axis=0).tolist() if len(self.R) else [0, 0, 0]
        self._R_index = {tuple(int(x) for x in r): n for n, r in enumerate(self.R)}
        self._spin_R_cache: dict = {}

    def _chunks(self, n, sums: int = 1, arrays: int = 4):
        """k slices of at most CHUNK_BYTES of work arrays: ``sums`` Bloch sums at once (each a phase row of nR and
        a D×D result per k) plus ``arrays`` other D×D arrays per k (the phase, Hermitian parts, products)."""
        per_k = 16 * ((sums + arrays) * self.D * self.D + sums * len(self.R))
        step = min(512, max(1, int(CHUNK_BYTES // per_k)))
        for s in range(0, n, step):
            yield slice(s, min(n, s + step))

    def _sum(self, k, store, weight=None):
        """Σ_R w(R) e^{ik·R} X(R), then the orbital-centre gauge: (n, D, D)."""
        return self._sums(k, store, [weight])[0]

    def _sums(self, k, store, weights, more=()):
        """[Σ_R w(R) e^{ik·R} X(R) for w in weights] (None: w = 1), then [Σ_R e^{ik·R} Y(R) for Y in ``more``] (other
        stores, e.g. σ(R)), all in the orbital-centre gauge and from one phase matrix: one matrix product
        (n, nR) @ (nR, D²) per store, BLAS (the einsum it replaces was ~20x slower on 72 orbitals, 729 R)."""
        n, D = len(k), store.shape[1]
        P = np.exp(1j * (k @ self.Rcart.T))                                   # (n, nR)
        u = np.exp(1j * (k @ self.centres.T))                                  # (n, D)
        phase = u.conj()[:, :, None] * u[:, None, :]
        Ps = [P if w is None else P * w[None, :] for w in weights]
        G = ((Ps[0] if len(Ps) == 1 else np.concatenate(Ps)) @ store.reshape(len(store), -1))
        out = [g * phase for g in G.reshape(len(Ps), n, D, store.shape[2])]
        for Y in more:
            out.append((P @ Y.reshape(len(Y), -1)).reshape(n, D, Y.shape[2]) * phase)
        return out

    @staticmethod
    def _herm(X):
        return 0.5 * (X + X.conj().transpose(0, 2, 1))

    def _orth(self, k):
        """Löwdin-orthogonalised H (orbital-centre gauge) at k (n, 3)."""
        H = self._herm(self._sum(k, self.HR))
        if not self.non_orthogonal:
            return H
        S = self._herm(self._sum(k, self.SR))
        w, V = np.linalg.eigh(S)
        w = np.maximum(w, 1e-10)
        X = (V / np.sqrt(w)[:, None, :]) @ V.conj().transpose(0, 2, 1)
        return self._herm(X @ H @ X)

    # -- public -------------------------------------------------------------------------------------------------
    def H(self, k_cart) -> np.ndarray:
        k = np.asarray(k_cart, float).reshape(-1, 3)
        out = np.empty((len(k), self.D, self.D), complex)
        for s in self._chunks(len(k)):
            out[s] = self._orth(k[s])
        return out

    def dH(self, k_cart, a) -> np.ndarray:
        """∂H/∂k along a: a Cartesian index (0, 1, 2) or any vector v (then v·∇_k H, eV Å per unit of v)."""
        return self.H_dH(k_cart, [a])[1][0]

    def H_dH(self, k_cart, dirs, spin=None):
        """(H, [∂H/∂k along each of ``dirs``], n·σ(k) or None) at once: one phase matrix and one Σ_R e^{ik·R} H(R)
        per chunk, shared by H, every direction and the spin (``spin``: an axis for ``spin``). A direction is a
        Cartesian index or a vector v: G_v = Σ_R (R·v) e^{ik·R} H(R), Δ_v = Σ_a v_a Δ_a,
        ∂_v H = herm(i (G_v + Δ_v∘G0))."""
        k = np.asarray(k_cart, float).reshape(-1, 3)
        vs = [np.eye(3)[d] if np.isscalar(d) else np.asarray(d, float).reshape(3) for d in dirs]
        H = np.empty((len(k), self.D, self.D), complex)
        dHs = [np.empty_like(H) for _ in vs]
        S, SR = None, None
        if spin is not None:
            if self._spin_blocks:                                # σ(R) of spinor Wannier functions: per chunk below
                SR, S = self._spin_R(spin_vector(spin)), np.empty_like(H)
            else:                                                # the basis' σ: the same at every k
                S = self.spin(k, spin)
        weights = [None] + [self.Rcart @ v for v in vs]
        Dvs = [np.tensordot(v, self.Delta, axes=1) for v in vs]
        more = (SR,) if SR is not None else ()
        for s in self._chunks(len(k), sums=len(weights) + len(more)):
            kk = k[s]
            if self.non_orthogonal:
                H[s] = self._orth(kk)
                for out, v in zip(dHs, vs):
                    e = v * self.delta
                    out[s] = (self._orth(kk + e) - self._orth(kk - e)) / (2 * self.delta)
                continue
            G = self._sums(kk, self.HR, weights, more)            # H, every direction and σ: one phase matrix
            H[s] = self._herm(G[0])
            for out, Dv, Gv in zip(dHs, Dvs, G[1:len(weights)]):
                out[s] = self._herm(1j * (Gv + Dv[None] * G[0]))
            if more:
                S[s] = self._herm(G[-1])
        return H, dHs, S

    def d2H(self, k_cart, a: int, b: int) -> np.ndarray:
        k = np.asarray(k_cart, float).reshape(-1, 3)
        out = np.empty((len(k), self.D, self.D), complex)
        for s in self._chunks(len(k), sums=4):
            kk = k[s]
            if self.non_orthogonal:
                ea, eb, h = np.eye(3)[a], np.eye(3)[b], 1e-3
                out[s] = (self._orth(kk + h * (ea + eb)) - self._orth(kk + h * (ea - eb))
                          - self._orth(kk - h * (ea - eb)) + self._orth(kk - h * (ea + eb))) / (4 * h * h)
            else:
                Ra, Rb = self.Rcart[:, a], self.Rcart[:, b]
                G0, Ga, Gb, Gab = self._sums(kk, self.HR, [None, Ra, Rb, Ra * Rb])
                Da, Db = self.Delta[a][None], self.Delta[b][None]
                out[s] = self._herm(-(Gab + Db * Ga + Da * Gb + Da * Db * G0))
        return out

    def eig(self, k_cart, vectors: bool = True):
        """Eigenvalues (n, D) ascending and eigenvectors (n, D, D) (columns); the last few calls are cached."""
        k = np.ascontiguousarray(np.asarray(k_cart, float).reshape(-1, 3))
        key = (k.shape, hash(k.tobytes()), vectors)
        hit = self._cache.get(key)
        if hit is not None:
            self._cache.move_to_end(key)
            return hit
        if vectors:
            val = np.linalg.eigh(self.H(k))
        else:                         # eigenvalues only: H in chunks of about EIG_BYTES (a 744-orbital cell on a 12^3
            n = max(1, int(EIG_BYTES // (16 * self.D * self.D)))         # mesh would otherwise need 14 GB at once)
            val = (np.concatenate([np.linalg.eigvalsh(self.H(k[s:s + n])) for s in range(0, len(k), n)])
                   if len(k) else np.empty((0, self.D)))
        self.n_diagonalised += len(k)
        self._cache[key] = val
        while len(self._cache) > self._cache_size:
            self._cache.popitem(last=False)
        return val

    def energies(self, k_cart) -> np.ndarray:
        return self.eig(k_cart, vectors=False)

    # -- operators ----------------------------------------------------------------------------------------------
    def spin_operators(self):
        """σx, σy, σz (D, D) of the model's basis (spinful models: each site's spin-up orbitals, then spin-down),
        or None for a spinless model. The ideal operator: use ``spin(k, n)``, which takes the σ(R) of spinor Wannier
        functions when the model has them."""
        if not self.model.spinful:
            return None
        ops = [np.zeros((self.D, self.D), complex) for _ in range(3)]
        s = [np.array([[0, 1], [1, 0]]), np.array([[0, -1j], [1j, 0]]), np.array([[1, 0], [0, -1]])]
        for i, n2 in enumerate(self.dims):
            n, o = n2 // 2, self.offsets[i]
            for a in range(3):
                ops[a][o:o + n2, o:o + n2] = np.kron(s[a], np.eye(n))
        return ops

    @property
    def spin_source(self) -> str | None:
        """Where the spin operator comes from: "wannier" (the functions' σ(R)), "basis" (the ideal σ of a basis
        that is spin up / down), "basis-approximate" (spinor Wannier functions without their σ(R): taken as pure
        up / down, approximate), or None for a spinless model."""
        if not self.model.spinful:
            return None
        if self._spin_blocks:
            return "wannier"
        w90 = (getattr(self.model, "source", None) or {}).get("wannier90") or {}
        return "basis-approximate" if w90.get("spin") == "spinor" else "basis"

    def _spin_R(self, n) -> np.ndarray:
        """n·σ(R) (nR, D, D) on the kernel's R list, built once per axis (only the axis asked for)."""
        key = tuple(np.round(n, 12))
        hit = self._spin_R_cache.get(key)
        if hit is not None:
            return hit
        o = self.offsets
        out = np.zeros((len(self.R), self.D, self.D), dtype=complex)
        for (i, j, R), b in self._spin_blocks.items():
            b = np.asarray(b, complex)
            r = self._R_index[tuple(int(x) for x in R)]
            out[r, o[i]:o[i + 1], o[j]:o[j + 1]] += n[0] * b[0] + n[1] * b[1] + n[2] * b[2]
        self._spin_R_cache = {key: out}                      # one axis at a time: as large as H(R)
        return out

    def spin(self, k_cart, n) -> np.ndarray:
        """n·σ(k) (n_k, D, D) for the axis n ("x", "y", "z" or a Cartesian vector, normalised), in the gauge of H(k)."""
        n = spin_vector(n)
        k = np.asarray(k_cart, float).reshape(-1, 3)
        if not self._spin_blocks:
            ops = self.spin_operators()
            if ops is None:
                raise ValueError("This model has no spin (spinless): no spin operator.")
            return np.broadcast_to(n[0] * ops[0] + n[1] * ops[1] + n[2] * ops[2], (len(k), self.D, self.D))
        SR = self._spin_R(n)
        out = np.empty((len(k), self.D, self.D), complex)
        for s in self._chunks(len(k)):
            out[s] = self._herm(self._sum(k[s], SR))
        return out

    def orbital_groups(self, by: str = "element") -> dict:
        """{group name: basis indices}, by "element", "site", "l" (s, p, d, f), "orbital" (label without spin) or
        "spin" (up / down)."""
        m = self.model
        out: dict = {}
        letters = "spdf"
        for i in range(m.n_sites):
            info = m.orbital_info(i)
            for n, x in enumerate(info):
                idx = int(self.offsets[i] + n)
                if by == "element":
                    key = m.species[i]
                elif by == "site":
                    key = f"{m.species[i]}{i + 1}"
                elif by == "l":
                    key = letters[x["l"]] if x.get("l") is not None and 0 <= x["l"] < 4 else "?"
                elif by == "orbital":
                    key = str(x["label"]).rstrip("↑↓")
                elif by == "spin":
                    key = x.get("spin") or "none"
                else:
                    raise ValueError("group by element, site, l, orbital or spin")
                out.setdefault(key, []).append(idx)
        return out
