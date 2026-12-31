# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Hopping transport: conductivity of carriers that hop between localised states (defect levels, small polarons),
from the tight-binding model's site energies and transfer integrals.

Sites (input ``sites``):
  levels  each atom's on-site levels (eigenvalues of its on-site block) inside the energy window; the transfer
          integral between level a of atom i and level b of atom j in cell R is J = u_aᴴ H_ij(R) u_b.
  states  the states inside the window (defect or in-gap states), localised by Pipek–Mezey in a supercell of the
          model (input supercell, default 3×3×3; per spin channel when the spin is a basis label), so that the images
          of a state are separate sites; each bond's J = Σ c_a(T)ᵀ H(T' + R - T) c_b(T') from the model's H(R) - also
          between a state and its own image in the next supercell. The network is solved on the supercell.

Rates for a hop i → j with ΔE = ε_j − ε_i:
  marcus            w = (2π/ħ) |J|² (4πλkT)^(-1/2) exp[-(ΔE + λ)² / 4λkT]       (non-adiabatic small polaron)
  miller_abrahams   w = ν₀ exp(-2r/ξ) min(1, exp(-ΔE/kT))                        (J not used; pairs within r_max)

Linear response (Miller–Abrahams resistor network, exact for the master equation at low field with Fermi
statistics): G_ij = g e f_i (1 - f_j) w_ij / kT (symmetric by detailed balance). A field E in a periodic cell drives
I_ij = G_ij (E·d_ij + φ_i - φ_j); Kirchhoff's law fixes the periodic potentials φ and the current density
J = (1/V) Σ_bonds I_ij d_ij gives σ_ab = J_a / E_b (percolation included).
Seebeck: transport-energy estimate S = -(E_tr - μ)/eT, E_tr the conductance-weighted hop energy (Heikes' formula for
one level).

Moved here from SKFitter's unreleased dev-1.1 branch (skfitter.properties.boltzmann.hopping); SKFitter 1.1 does not
ship it. Native engine only; works on any model (SK fit with extra sites, Wannier model, textbook).
"""
from __future__ import annotations

import numpy as np

from .. import register
from ..core.calculator import Calculator, Cost, Requires, Result
from ..core.inputs import Choice, EnergyGrid, Mesh, Number, NumberList
from ..services.occupation import spin_degeneracy
from ..services.units import HBAR_EVS, KB_EV
from .transport import COMPONENTS, E_CHARGE, _pick


# -- sites ---------------------------------------------------------------------------------------------------------
def _log_f(x):
    """log f and log (1 - f) of the Fermi function at x = (ε - μ)/kT."""
    return -np.logaddexp(0.0, x), -np.logaddexp(0.0, -x)


def level_sites(model, kernel, e_min, e_max):
    """Atomic on-site levels in [e_min, e_max]: (energies, positions (Å), (site, vector) per level)."""
    if kernel.non_orthogonal:
        raise ValueError("sites = 'levels' needs an orthogonal model (use sites = 'states')")
    o = kernel.offsets
    i0 = int(np.flatnonzero((kernel.R == 0).all(axis=1))[0])
    eps, pos, ref = [], [], []
    cart = np.asarray(model.cart_coords, float)
    for s in range(model.n_sites):
        h = kernel.HR[i0][o[s]:o[s + 1], o[s]:o[s + 1]]
        w, U = np.linalg.eigh(0.5 * (h + h.conj().T))
        for a in np.flatnonzero((w >= e_min) & (w <= e_max)):
            eps.append(w[a]); pos.append(cart[s]); ref.append((s, U[:, a]))
    return np.array(eps, float), np.array(pos, float).reshape(-1, 3), ref


def _pipek_mezey(C, atom_of, n_atoms, sweeps=200, tol=1e-10):
    """Real orbitals C (D, N) rotated to maximise Σ_A Σ_a Q_A(aa)², Q_A(ab) = Σ_{μ∈A} C_μa C_μb."""
    C = C.copy()
    N = C.shape[1]
    if N < 2:
        return C
    atom_of = np.asarray(atom_of)

    def q(x):                                                  # Σ over each atom's orbitals (O(D), no dense map)
        return np.bincount(atom_of, weights=x, minlength=n_atoms)
    for _ in range(sweeps):
        change = 0.0
        for s in range(N - 1):
            for t in range(s + 1, N):
                qss, qtt, qst = q(C[:, s] ** 2), q(C[:, t] ** 2), q(C[:, s] * C[:, t])
                A = np.sum(qst ** 2 - 0.25 * (qss - qtt) ** 2)
                B = np.sum(qst * (qss - qtt))
                if np.hypot(A, B) < 1e-14:
                    continue
                th = 0.25 * np.arctan2(B, -A)
                if abs(th) < 1e-12:
                    continue
                c, sn = np.cos(th), np.sin(th)
                cs, ct = C[:, s].copy(), C[:, t].copy()
                C[:, s], C[:, t] = c * cs + sn * ct, -sn * cs + c * ct
                change = max(change, abs(th))
        if change < tol:
            break
    return C


AMBIGUOUS_MAX = 5e-4     # states mode: weight on atoms half a supercell away (an even supercell can put ~1e-3 there)


def _cells(M):
    """The cells T (n, 3) of a diagonal supercell M (3 integers), T_a = 0 … M_a - 1."""
    return np.array(np.meshgrid(*[np.arange(int(m)) for m in M], indexing="ij")).reshape(3, -1).T


def state_sites(model, kernel, e_min, e_max, supercell=(3, 3, 3)):
    """Localised hopping states of the supercell ``supercell`` (diagonal, 3 integers) of the model.

    The supercell's Γ eigenstates in [e_min, e_max] are the model's Bloch states at the k-points that fold onto its Γ
    (k = (i/M1, j/M2, l/M3) in reduced units): built from those, never as a dense supercell Hamiltonian. Their span is
    made real (H(Γ) is real without spin-orbit coupling) and localised by Pipek–Mezey (per spin channel when spin is a
    basis label), so the images of one state in the cells of the supercell become separate states. Each state is then
    unwrapped around its centre: every atom of the supercell is taken at the image nearest to the state, which gives
    the state as amplitudes c(T, ν) on the model's orbitals ν in primitive cells T. The transfer integral to state b in
    the supercell image n is J_ab(n) = Σ_{T,T'} c_a(T)ᵀ H(T' + M n - T) c_b(T') with the model's real-space H(R), so
    every bond - also to a state's own image - has its own J.

    Returns a dict: eps (state energies, eV), pos (centres, Å), lattice (supercell), M, coeffs (per state: {T: c}),
    spread (per state: the weight farther than 0.4 of the supercell's smallest height from the centre), spin."""
    if kernel.non_orthogonal:
        raise ValueError("sites = 'states' needs an orthogonal model (its transfer integrals come from H(R))")
    from ..services import kspace
    M = np.array(kspace.effective_mesh(model, list(supercell)), int)
    Lp = np.asarray(model.lattice, float)
    Ls = M[:, None] * Lp
    cells = _cells(M)
    nc, D, ns = len(cells), kernel.D, model.n_sites
    rec = 2 * np.pi * np.linalg.inv(Lp).T
    kf = cells / M[None, :]
    kc = kf @ rec
    H = kernel.H(kc)
    if np.abs(H[0].imag).max() > 1e-8 * max(1.0, np.abs(H[0]).max()):
        raise ValueError("sites = 'states' needs a real H(Γ) (no spin-orbit coupling)")
    spin = None
    if model.spinful and getattr(model, "spin_matrices", None) is None:
        spin = np.concatenate([[x["spin"] for x in model.orbital_info(i)] for i in range(ns)])
        if None in set(spin):
            spin = None
    up = (spin == "up").astype(float) if spin is not None else None
    tpos = cells @ Lp                                                    # (nc, 3) cell origins
    E_all, Psi, chan = [], [], []
    for q in range(nc):
        E, U = np.linalg.eigh(0.5 * (H[q] + H[q].conj().T))
        sel = np.flatnonzero((E >= e_min) & (E <= e_max))
        for a in sel:
            ph = np.exp(1j * (tpos @ kc[q]))[:, None] * np.exp(1j * (kernel.centres @ kc[q]))[None, :]
            Psi.append((ph * U[:, a][None, :]).reshape(-1) / np.sqrt(nc))
            E_all.append(E[a])
            chan.append(0 if up is None else int((np.abs(U[:, a]) ** 2 * up).sum() <= 0.5))
    n = len(E_all)
    if n == 0:
        return {"eps": np.zeros(0), "pos": np.zeros((0, 3)), "lattice": Ls, "M": M, "coeffs": [], "spread": [],
                "ambiguous": [], "spin": []}
    Psi, E_all, chan = np.array(Psi).T, np.array(E_all), np.array(chan)        # Psi: (nc D, n)
    atom_of = (np.arange(nc)[:, None] * ns + kernel.site_of[None, :]).reshape(-1)
    cols, chans = [], []
    for c in sorted(set(chan)):
        g = np.flatnonzero(chan == c)
        A = np.concatenate([Psi[:, g].real, Psi[:, g].imag], axis=1)
        Uv, sv, _ = np.linalg.svd(A, full_matrices=False)
        if len(g) < len(sv) and sv[len(g)] > 1e-6 * sv[0] or sv[len(g) - 1] < 1e-6 * sv[0]:
            raise ValueError("the states in the window are not closed under k -> -k (a degenerate set is cut by the "
                             "window): move e_min / e_max off the bands' edges")
        cols.append(_pipek_mezey(Uv[:, :len(g)], atom_of, nc * ns))
        chans += [c] * len(g)
    C = np.concatenate(cols, axis=1)                                            # (nc D, n), real
    P = Psi.conj().T @ C                                                        # (n, n)
    Hs = (P.conj().T @ (E_all[:, None] * P)).real
    W = np.zeros((nc * ns, n))
    np.add.at(W, atom_of, C ** 2)
    cart = (tpos[:, None, :] + np.asarray(model.cart_coords, float)[None, :, :]).reshape(-1, 3)
    inv = np.linalg.inv(Ls)
    h = abs(np.linalg.det(Ls)) / np.linalg.norm(np.cross(Ls[[1, 2, 0]], Ls[[2, 0, 1]]), axis=1)
    pos, coeffs, spread, ambiguous = [], [], [], []
    for a in range(n):
        r0 = cart[int(np.argmax(W[:, a]))]
        df = (cart - r0) @ inv
        shift = -np.rint(df).astype(int)                                        # supercell image of each atom
        rel = (df + shift) @ Ls                                                 # atoms around the state, Å
        w = W[:, a] / W[:, a].sum()
        centre = r0 + w @ rel
        pos.append(centre)
        far = np.linalg.norm(rel - (centre - r0), axis=1) > 0.4 * h.min()
        spread.append(float(w[far].sum()))
        # atoms half a supercell away along an axis: their two images are equally near, so the state's amplitude
        # there cannot be put on one side (an even supercell with the partner state there: J of that bond uncertain)
        half = np.any(np.abs(np.abs(df + shift) - 0.5) < 1e-3, axis=1)
        ambiguous.append(float(w[half].sum()))
        Tprim = np.repeat(cells, ns, axis=0) + shift * M[None, :]              # primitive cell of each atom image
        cmat = C[:, a].reshape(nc, D)
        st = {}
        for A_ in np.flatnonzero(W[:, a] > 1e-14):
            q, sidx = divmod(int(A_), ns)
            T = tuple(int(x) for x in Tprim[A_])
            v = st.get(T)
            if v is None:
                v = st[T] = np.zeros(D)
            sl = slice(kernel.offsets[sidx], kernel.offsets[sidx + 1])
            v[sl] = cmat[q, sl]
        coeffs.append(st)
    return {"eps": np.diag(Hs).copy(), "pos": np.array(pos).reshape(-1, 3), "lattice": Ls, "M": M,
            "coeffs": coeffs, "spread": spread, "ambiguous": ambiguous, "spin": chans}


def state_transfer(kernel, st, I, J, D):
    """J_ab(n) for the pairs (I, J, D) of state_sites' states (D: centre-to-centre vectors in Å). H is applied to
    each state once - (H c_b)(T) = Σ_T' H(T' - T) c_b(T') over the model's cells R - and J_ab(n) = Σ_T c_a(T) ·
    (H c_b)(T - M n), b's image n supercells away."""
    M, Ls = st["M"], st["lattice"]
    inv = np.linalg.inv(Ls)
    pos = st["pos"]
    Rs = [tuple(int(x) for x in r) for r in kernel.R]
    hc = {}

    def applied(b):
        if b not in hc:
            Ts = list(st["coeffs"][b])
            Cb = np.array([st["coeffs"][b][T] for T in Ts]).T                         # (D, nT)
            out = {}
            HC = kernel.HR @ Cb                                                        # (nR, D, nT)
            for k, R in enumerate(Rs):
                for t, T2 in enumerate(Ts):
                    T = (T2[0] - R[0], T2[1] - R[1], T2[2] - R[2])
                    v = out.get(T)
                    if v is None:
                        out[T] = HC[k, :, t].copy()
                    else:
                        v += HC[k, :, t]
            hc[b] = out
        return hc[b]
    out = np.zeros(len(I))
    for x, (i, j) in enumerate(zip(I, J)):
        if st["spin"] and st["spin"][i] != st["spin"][j]:
            continue                                                            # collinear spins do not mix
        n = np.rint((D[x] - (pos[j] - pos[i])) @ inv).astype(int) * M
        h = applied(int(j))
        tot = 0.0 + 0.0j
        for T, ca in st["coeffs"][i].items():
            v = h.get((T[0] - n[0], T[1] - n[1], T[2] - n[2]))
            if v is not None:
                tot += ca @ v
        out[x] = abs(tot)
    return out


def pairs(pos, lattice, r_max):
    """(i, j, d) with |d| ≤ r_max, d = pos_j + n·L - pos_i over the cells n; each pair once (i < j, or i = j with the
    first non-zero component of n positive)."""
    L = np.asarray(lattice, float)
    h = abs(np.linalg.det(L)) / np.linalg.norm(np.cross(L[[1, 2, 0]], L[[2, 0, 1]]), axis=1)
    reach = [int(np.ceil(r_max / x)) + 1 for x in h]
    I, J, D = [], [], []
    iu = np.triu_indices(len(pos), 1)
    for n in np.ndindex(*(2 * r + 1 for r in reach)):
        n = np.array(n) - reach
        d = pos[None, :, :] + n @ L - pos[:, None, :]
        r = np.linalg.norm(d, axis=2)
        m = np.zeros(r.shape, bool)
        m[iu] = True
        first = n[np.flatnonzero(n)[0]] if n.any() else 0
        if first > 0:
            np.fill_diagonal(m, True)
        m &= (r <= r_max) & (r > 1e-6)
        ii, jj = np.nonzero(m)
        I.append(ii); J.append(jj); D.append(d[ii, jj])
    return np.concatenate(I).astype(int), np.concatenate(J).astype(int), np.concatenate(D).reshape(-1, 3)


# -- rates and the network -----------------------------------------------------------------------------------------
def log_rates(dE, kT, kind, J=None, lam=0.5, nu0=1e13, xi=2.0, r=None):
    """log w (1/s) for hops with energy change dE (eV)."""
    if kind == "marcus":
        with np.errstate(divide="ignore"):
            return (np.log(2 * np.pi / HBAR_EVS) + 2 * np.log(np.abs(J)) - 0.5 * np.log(4 * np.pi * lam * kT)
                    - (dE + lam) ** 2 / (4 * lam * kT))
    return np.log(nu0) - 2 * r / xi - np.maximum(dE, 0.0) / kT


def network_sigma(eps, I, J, D, logw_ij, mu, kT, volume_A3, g, weight=None):
    """σ (3, 3) in S/m and the conductance-weighted hop energy (eV) of the hopping network at μ, kT.
    logw_ij: log rate of the hop I → J. weight: per-bond energy for the transport energy (default mean)."""
    x = (eps - mu) / kT
    lf, l1f = _log_f(x)
    lG = np.log(g * E_CHARGE / kT) + lf[I] + l1f[J] + logw_ij                 # G = g e f(1-f) w / kT[eV]  (S)
    G = np.exp(lG)
    G = np.where(np.isfinite(G), G, 0.0)
    n = len(eps)
    dm = D * 1e-10                                                                          # m
    keep = G > 0
    if not keep.any():
        return np.zeros((3, 3)), float("nan")
    Ik, Jk, Gk, dk = I[keep], J[keep], G[keep], dm[keep]
    from scipy.sparse import coo_matrix
    from scipy.sparse.linalg import spsolve
    off = Ik != Jk
    rows = np.concatenate([Ik[off], Jk[off], Ik[off], Jk[off]])
    cols = np.concatenate([Ik[off], Jk[off], Jk[off], Ik[off]])
    vals = np.concatenate([Gk[off], Gk[off], -Gk[off], -Gk[off]])
    Lap = coo_matrix((vals, (rows, cols)), shape=(n, n)).tocsr()
    diag = Lap.diagonal()
    reg = 1e-10 * np.where(diag > 0, diag, 1.0)
    Lap = Lap + coo_matrix((reg, (np.arange(n), np.arange(n))), shape=(n, n)).tocsr()
    sig = np.zeros((3, 3))
    for b in range(3):
        rhs = np.zeros(n)
        np.add.at(rhs, Ik[off], -Gk[off] * dk[off, b])
        np.add.at(rhs, Jk[off], Gk[off] * dk[off, b])
        phi = spsolve(Lap.tocsc(), rhs) if n > 1 else np.zeros(n)
        cur = Gk * (dk[:, b] + phi[Ik] - phi[Jk])
        sig[:, b] = (cur[:, None] * dk).sum(axis=0) / (volume_A3 * 1e-30)
    ebar = 0.5 * (eps[Ik] + eps[Jk]) if weight is None else weight[keep]
    return sig, float((Gk * ebar).sum() / Gk.sum())


def mu_for_carriers(eps, n_target, kT, g):
    """μ with g Σ f(ε - μ) = n_target (electrons per cell in the hopping states)."""
    lo, hi = eps.min() - 50 * kT - 1.0, eps.max() + 50 * kT + 1.0
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        n = g * np.exp(_log_f((eps - mid) / kT)[0]).sum()
        lo, hi = (mid, hi) if n < n_target else (lo, mid)
    return 0.5 * (lo + hi)


def _fit(x, y):
    ok = np.isfinite(y)
    if ok.sum() < 2:
        return float("nan"), float("nan")
    A = np.vstack([x[ok], np.ones(ok.sum())]).T
    (a, b), res, *_ = np.linalg.lstsq(A, y[ok], rcond=None)
    ss = ((y[ok] - y[ok].mean()) ** 2).sum()
    return float(a), float(1 - (res[0] / ss if len(res) and ss > 0 else 0.0))


@register
class HoppingTransport(Calculator):
    id = "boltzmann.hopping"
    title = "Hopping transport"
    help = ("Conductivity of carriers hopping between localised states (defect levels, small polarons): site energies "
            "and transfer integrals from the model, Marcus or Miller–Abrahams rates, solved as a resistor network "
            "(exact low-field master equation, percolation included). Gives σ(T), the activation energy, Mott "
            "variable-range-hopping fit and a Seebeck estimate. For band-like carriers use Boltzmann transport.")
    formula = (r"w_{ij} = \frac{2\pi}{\hbar}|J_{ij}|^2\frac{1}{\sqrt{4\pi\lambda k T}}"
               r"e^{-(\Delta E_{ij}+\lambda)^2/4\lambda kT},\quad G_{ij} = \frac{e^2}{kT} f_i(1-f_j)\,w_{ij}")
    requires = Requires(dims=(1, 2, 3))
    inputs = {
        "sites": Choice("Hopping sites", "levels", [("levels", "atomic on-site levels in the window"),
                                                    ("states", "localised Γ eigenstates in the window (supercell)")]),
        "supercell": Mesh("Supercell for the states (states mode)", (3, 3, 3), max_per_axis=6,
                          help="The states are localised in this supercell of the model, so the images of a state "
                               "in its cells are separate hopping sites; their transfer integrals come from H(R). "
                               "Odd sizes: in an even one a neighbour half a supercell away has two equally near "
                               "images (a warning then)."),
        "e_min": Number("Window from", -1.0, unit="eV"),
        "e_max": Number("Window to", 1.0, unit="eV"),
        "rates": Choice("Hopping rate", "marcus", [("marcus", "Marcus (small polaron, uses J)"),
                                                   ("miller_abrahams", "Miller–Abrahams (ν₀, ξ)")]),
        "reorganisation": Number("Reorganisation energy λ (Marcus)", 0.5, unit="eV", min=1e-4),
        "nu0": Number("Attempt frequency ν₀ (Miller–Abrahams)", 1e13, unit="1/s", min=0),
        "xi": Number("Localisation length ξ (Miller–Abrahams)", 2.0, unit="Å", min=1e-3),
        "r_max": Number("Largest hop distance", 6.0, unit="Å", min=0.1),
        "against": Choice("Against", "carriers", [("carriers", "carriers in the hopping states"),
                                                  ("mu", "chemical potential μ")]),
        "carriers": NumberList("Carriers (electrons in the hopping states)", (0.5,), max_len=101),
        "carriers_unit": Choice("Carriers unit", "fraction", [("fraction", "fraction of the states filled"),
                                                              ("cell", "per cell"), ("cm3", "per cm³")]),
        "mu": EnergyGrid("Chemical potentials μ", (-0.5, 0.5, 51)),
        "temperatures": NumberList("Temperatures", (200, 300, 400, 500, 600), unit="K", min=1),
        "component": Choice("Component", "average", COMPONENTS),
        "j_min": Number("Smallest transfer integral kept (Marcus)", 1e-5, unit="eV", min=0, advanced=True),
        "max_sites": Number("Largest number of sites", 4000, integer=True, min=1, advanced=True),
    }

    def cost(self, model, p):
        D = sum(model.norbs(i) for i in range(model.n_sites))
        nc = int(np.prod(p.get("supercell") or (1, 1, 1))) if p.get("sites") == "states" else 1
        return Cost(nc, D, nc * 1e-6 * D ** 3 + 0.5)                   # states: one H(k) per cell of the supercell

    def run(self, ctx, model, p):
        K = ctx.kernel
        res = Result()
        warnings = res.warnings
        g = spin_degeneracy(model)
        L = np.asarray(model.lattice, float)
        volume = abs(np.linalg.det(L))
        T = np.asarray(sorted(set(p["temperatures"])), float)
        kind = p["rates"]
        ctx.progress(0.05, "sites")
        ncell = 1
        if p["sites"] == "levels":
            eps, pos, ref = level_sites(model, K, p["e_min"], p["e_max"])
        else:
            st = state_sites(model, K, p["e_min"], p["e_max"], p["supercell"])
            eps, pos, L = st["eps"], st["pos"], st["lattice"]
            ncell = int(np.prod(st["M"]))
            volume = abs(np.linalg.det(L))
            wide = [a for a, x in enumerate(st["spread"]) if x > 0.05]
            if wide:
                warnings.append(f"States mode: {len(wide)} of {len(eps)} states keep more than 5 % of their weight far "
                                f"from their centre (beyond 0.4 of the supercell): they are not localised within the "
                                f"{'×'.join(str(int(x)) for x in st['M'])} supercell - use a larger one, or a narrower "
                                f"window.")
            amb = max(st["ambiguous"]) if st["ambiguous"] else 0.0
            if amb > AMBIGUOUS_MAX:
                warnings.append(f"States mode: up to {100 * amb:.2g} % of a state's weight lies on atoms half a "
                                f"supercell away, where its two images are equally near - the transfer integrals of "
                                f"bonds to states there are uncertain (the two images can give values several times apart for "
                                f"one bond). Use an odd supercell along the periodic axes (e.g. 3×3×3).")
        n = len(eps)
        if n == 0:
            raise ValueError(f"no hopping states between {p['e_min']} and {p['e_max']} eV")
        if n > p["max_sites"]:
            raise ValueError(f"{n} hopping states: more than max_sites = {p['max_sites']} (narrow the window)")
        I, J, D = pairs(pos, L, p["r_max"])
        r = np.linalg.norm(D, axis=1)
        if p["sites"] == "levels":
            Rmap = {tuple(x): k for k, x in enumerate(K.R)}
            inv = np.linalg.inv(L)
            cart = np.asarray(model.cart_coords, float)
            o = K.offsets
            Jt = np.zeros(len(I), complex)
            for b, (i, j) in enumerate(zip(I, J)):
                si, ui = ref[i]
                sj, uj = ref[j]
                Rv = tuple(int(x) for x in np.rint((cart[si] + D[b] - cart[sj]) @ inv))
                k = Rmap.get(Rv)
                if k is not None:
                    Jt[b] = ui.conj() @ K.HR[k][o[si]:o[si + 1], o[sj]:o[sj + 1]] @ uj
            Jt = np.abs(Jt)
        else:
            Jt = state_transfer(K, st, I, J, D)
        if kind == "marcus":
            keep = Jt >= max(p["j_min"], 1e-300)
            I, J, D, r, Jt = I[keep], J[keep], D[keep], r[keep], Jt[keep]
        if len(I) == 0:
            raise ValueError("no hops: raise r_max, lower j_min or widen the window")
        dE = eps[J] - eps[I]
        # one bond per pair: G_ij = g e f_i (1 - f_j) w_ij / kT equals G_ji (detailed balance)
        wtr = None if kind == "marcus" else np.maximum(eps[I], eps[J])

        if p["against"] == "mu":
            xs = np.linspace(p["mu"]["min"], p["mu"]["max"], p["mu"]["n"])
            x_label, n_cell = "μ − E_F (eV)", None
        else:
            xs = np.asarray(p["carriers"], float)
            unit = p["carriers_unit"]
            n_cell = xs * g * n if unit == "fraction" else (xs * volume * 1e-24 if unit == "cm3" else xs * ncell)
            if np.any(n_cell < 0) or np.any(n_cell > g * n):
                raise ValueError(f"carriers must lie between 0 and {g * n} electrons per cell (all states filled)")
            x_label = {"fraction": "filling of the hopping states", "cell": "electrons per cell",
                       "cm3": "electrons per cm³"}[unit]
        nx = len(xs)
        sig = np.zeros((nx, len(T), 3, 3))
        see = np.full((nx, len(T)), np.nan)
        mus = np.zeros((nx, len(T)))
        filled = np.zeros((nx, len(T)))
        for j, t in enumerate(T):
            kT = KB_EV * t
            lw = log_rates(dE, kT, kind, J=Jt, lam=p["reorganisation"], nu0=p["nu0"], xi=p["xi"], r=r)
            for i in range(nx):
                mu = xs[i] if n_cell is None else mu_for_carriers(eps, n_cell[i], kT, g)
                mus[i, j] = mu
                filled[i, j] = g * np.exp(_log_f((eps - mu) / kT)[0]).sum()
                s_, etr = network_sigma(eps, I, J, D, lw, mu, kT, volume, g, wtr)
                sig[i, j] = 0.5 * (s_ + s_.T)
                see[i, j] = -(etr - mu) / t
            ctx.progress(0.1 + 0.85 * (j + 1) / len(T), f"T = {t:g} K")
            ctx.check()

        comp = p["component"]
        name = "av" if comp == "average" else comp
        sc = _pick(sig, comp)
        lab = [f"T = {t:g} K" for t in T]
        res.curve(f"Hopping conductivity σ_{name}", xs, x_label, [(l_, sc[:, j]) for j, l_ in enumerate(lab)], "S/m")
        res.curve("Seebeck coefficient (transport-energy estimate)", xs, x_label,
                  [(l_, 1e6 * see[:, j]) for j, l_ in enumerate(lab)], "μV/K")
        pick = np.unique(np.linspace(0, nx - 1, min(nx, 6)).round().astype(int))
        with np.errstate(divide="ignore"):
            res.curve("Arrhenius plot", 1000.0 / T, "1000 / T (1/K)",
                      [(f"x = {xs[i]:g}", np.log10(np.maximum(sc[i], 1e-300))) for i in pick], "log10 σ (S/m)")
        holes = g * n - filled
        rows = []
        for i in range(nx):
            with np.errstate(divide="ignore"):
                lns = np.log(sc[i])
            ea, r2a = _fit(-1.0 / (KB_EV * T), lns)
            eat, _ = _fit(-1.0 / (KB_EV * T), lns + np.log(T))
            slope, r2v = _fit(T ** -0.25, lns)
            T0 = slope ** 4 if np.isfinite(slope) and slope < 0 else float("nan")
            nc = min(filled[i, -1], holes[i, -1]) / (volume * 1e-24)
            mob = sc[i, -1] / (E_CHARGE * nc * 1e6) * 1e4 if nc > 0 else float("nan")
            rows.append([float(xs[i]), float(mus[i, -1]), float(sc[i, -1]), ea, r2a, eat, T0, r2v, mob])
        res.table(f"Activation (fits over {T.min():g}–{T.max():g} K; σ, μ and mobility at {T.max():g} K)",
                  ["x", "μ (eV)", "σ (S/m)", "E_a from σ (eV)", "R² (Arrhenius)", "E_a from σT (eV)",
                   "Mott T₀ (K)", "R² (T^-1/4)", "mobility (cm²/Vs)"], rows)
        Jm = np.median(Jt) if kind == "marcus" else float("nan")
        where = (f"{n} in the {'×'.join(str(int(x)) for x in st['M'])} supercell ({n / ncell:g} per cell)"
                 if p["sites"] == "states" else f"{n} per cell")
        res.summary = [("hopping states", f"{where} ({p['sites']}), {eps.min():.3f} … {eps.max():.3f} eV"),
                       ("pairs", f"{len(I)} within {p['r_max']:g} Å" +
                        (f", median |J| {1e3 * Jm:.3g} meV" if kind == "marcus" else "")),
                       ("rates", "Marcus, λ = %g eV" % p["reorganisation"] if kind == "marcus" else
                        "Miller–Abrahams, ν₀ = %g /s, ξ = %g Å" % (p["nu0"], p["xi"])),
                       (f"σ_{name} at {lab[-1]}, x = {xs[0]:g}", f"{sc[0, -1]:.4g} S/m")]
        res.notes.append("Non-interacting carriers on fixed localised states (no Coulomb correlation between them), "
                         "low-field linear response. Marcus rates are the non-adiabatic limit (|J| ≪ λ).")
        if p["sites"] == "states":
            res.notes.append("States mode: the window's states localised in the supercell (Pipek–Mezey); each bond's "
                             "transfer integral from the model's H(R), the network solved on the supercell.")
        res.data = {"x": xs, "mu": mus, "temperatures": T, "sigma": sig, "seebeck": see,
                    "electrons_in_states": filled, "site_energies": eps, "site_positions": pos,
                    "pairs": int(len(I)), "transfer_integrals": Jt if kind == "marcus" else None}
        return res
