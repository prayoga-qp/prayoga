# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Transport quantities on a finalised two-terminal device.

Energies are in eV relative to E_F of the fit. For a spin-doubled model (SOC or magnetism) the transmission
counts both spins; otherwise each channel is spin-degenerate and conductance and current carry a factor 2.

* ``transmission``: T(E) and open channels from the scattering matrix; for collinear magnetic models also the
  spin-resolved T_up(E), T_down(E) (``spin=True``).
* ``transmission_cached``: T(E) from the Green's function with cached lead self-energies (leads.py): the
  route for repeated sweeps (bias, gates, the self-consistent loop of Phase 2).
* ``ldos``: local density of states per site (Mulliken, with the overlap, for non-orthogonal fits).
* ``iv_curve``: Landauer current I(V), with a rigid band (T(E) taken at zero bias) or a linear potential drop
  across the scattering region (T recomputed at every bias). Both are not self-consistent: Phase 2 replaces
  the assumed drop by the Poisson solution.
* ``lead_bands``: the band structure of a lead (ribbon, wire), with the device's field (Landau levels, edge
  states).
"""
from __future__ import annotations

import numpy as np

from .model import SKModel

E2_H_SIEMENS = 3.874045865e-5       # e^2 / h
G0_SIEMENS = 2 * E2_H_SIEMENS       # 2 e^2 / h
KB_EV = 8.617333262e-5              # Boltzmann constant, eV / K
SHIFT_EV = 1e-7                     # energy shift used where the lead modes are singular (flat bands, band edges)


class Cancelled(RuntimeError):
    """Raised when the caller's cancelled() returns True."""


def solver_params(model: SKModel, energy: float, params: dict | None = None) -> dict:
    """Kwant parameters at ``energy``: the user's params plus E_S for non-orthogonal models."""
    p = dict(params or {})
    if model.non_orthogonal:
        p["E_S"] = float(energy)
    return p


def _retry(fn, E):
    """fn(E); at an energy where the lead mode problem is singular (a flat band such as the zigzag edge state,
    or exactly a band edge; in a magnetic field a flat Landau level, where Kwant finds a mode of zero velocity or
    unequal numbers of left and right movers) it is retried slightly above: SHIFT_EV, then 100 and 1000 SHIFT_EV."""
    shifts = (0.0, SHIFT_EV, 100 * SHIFT_EV, 1000 * SHIFT_EV)
    for n, shift in enumerate(shifts):
        try:
            return fn(E + shift)
        except np.linalg.LinAlgError:
            if n == len(shifts) - 1:
                raise
        except RuntimeError as exc:
            if isinstance(exc, Cancelled) or not any(w in str(exc) for w in ("velocity", "propagating")) \
                    or n == len(shifts) - 1:
                raise


def spin_degeneracy(model: SKModel) -> int:
    return 1 if model.spinful else 2


def spin_resolved(fsyst) -> bool:
    """True if the device was built with a spin conservation law (collinear magnetic model)."""
    if not fsyst.leads:
        return False
    lead = fsyst.leads[0]
    # Kwant keeps the law of a finalised system in the private _cons_law (no public accessor in 1.5)
    return getattr(lead, "conservation_law", getattr(lead, "_cons_law", None)) is not None


def transmission(fsyst, model: SKModel, energies, lead_in: int = 0, lead_out: int = 1, params=None,
                 spin: bool = False, progress=None, cancelled=None):
    """T(E) from lead ``lead_in`` to ``lead_out`` and the open channels of ``lead_in``.

    Returns (T, channels) as arrays over ``energies``; with ``spin=True`` (needs a device built with a spin
    conservation law) returns a dict {"T", "channels", "T_up", "T_down", "channels_up", "channels_down"}."""
    import kwant
    from .system import SPIN_BLOCK
    if spin and not spin_resolved(fsyst):
        raise ValueError("Spin-resolved transmission needs a collinear magnetic model (spin conserved): "
                         "this device has no spin conservation law.")
    energies = np.atleast_1d(np.asarray(energies, dtype=float))
    out = {k: [] for k in ("T", "channels", "T_up", "T_down", "channels_up", "channels_down")}
    for n, E in enumerate(energies):
        if cancelled is not None and cancelled():
            raise Cancelled("Stopped by the user")
        sm = _retry(lambda e: kwant.smatrix(fsyst, e, params=solver_params(model, e, params)), float(E))
        out["T"].append(sm.transmission(lead_out, lead_in))
        out["channels"].append(sm.num_propagating(lead_in))
        if spin:
            for name, b in SPIN_BLOCK.items():
                out[f"T_{name}"].append(sm.transmission((lead_out, b), (lead_in, b)))
                out[f"channels_{name}"].append(int(sm.lead_info[lead_in].block_nmodes[b]))
        if progress is not None:
            progress(n + 1, len(energies))
    if not spin:
        return np.array(out["T"], dtype=float), np.array(out["channels"], dtype=int)
    return {k: np.array(v, dtype=float if k.startswith("T") else int) for k, v in out.items()}


def transmission_cached(lead_cache, energies, lead_in: int = 0, lead_out: int = 1, params=None, shifts=None):
    """T(E) through the Green's function with cached lead self-energies (``leads.LeadCache``).
    Returns (T, channels of lead_in)."""
    import kwant
    model = lead_cache.model
    syst = lead_cache.system(shifts)
    energies = np.atleast_1d(np.asarray(energies, dtype=float))
    T, ch = [], []
    for E in energies:
        def solve(e):
            g = kwant.greens_function(syst, e, params=solver_params(model, e, params), check_hermiticity=False)
            return g.transmission(lead_out, lead_in), syst.leads[lead_in].channels(e)
        t, c = _retry(solve, float(E))
        T.append(t)
        ch.append(c)
    return np.array(T, dtype=float), np.array(ch, dtype=int)


def ldos(fsyst, model: SKModel, energy: float, params=None, transport_axis=None):
    """Local density of states per site at ``energy`` (states / eV / site, summed over the site's orbitals and
    spins). Returns (positions (n, 3) in Å, ldos (n,)).

    Orthogonal fits: kwant.ldos. Non-orthogonal fits: Mulliken LDOS from the recursive Green's function with the
    overlap (rgf.BlockDevice.ldos; the same scattering states as kwant.ldos), along ``transport_axis``."""
    import kwant
    if model.non_orthogonal:
        from .rgf import BlockDevice
        t = transport_axis if transport_axis is not None else lead_axis(fsyst, model)
        dev = BlockDevice(fsyst, t, params=params, non_orthogonal=True)
        per_orb = _retry(lambda e: dev.ldos(e), float(energy))
        return np.array([s.pos for s in fsyst.sites], dtype=float), dev.orb_to_site(per_orb)
    per_orb = _retry(lambda e: kwant.ldos(fsyst, e, params=solver_params(model, e, params)), float(energy))
    norbs = [s.family.norbs for s in fsyst.sites]
    offs = np.concatenate([[0], np.cumsum(norbs)]).astype(int)
    per_site = np.array([per_orb[offs[i]:offs[i + 1]].sum() for i in range(len(norbs))])
    pos = np.array([s.pos for s in fsyst.sites], dtype=float)
    return pos, per_site


def lead_axis(fsyst, model: SKModel) -> int:
    """The lattice axis of the leads' translation (for devices made by system.device)."""
    v = np.asarray(fsyst.leads[0].symmetry.periods, dtype=float)[0]
    cos = [abs(v @ a) / (np.linalg.norm(v) * np.linalg.norm(a)) for a in model.lattice]
    return int(np.argmax(cos))


def fermi(E, mu, kT):
    """Fermi-Dirac occupation; kT = 0 gives the step (1/2 exactly at mu)."""
    E = np.asarray(E, dtype=float)
    if kT <= 0:
        return np.where(E < mu, 1.0, np.where(E > mu, 0.0, 0.5))
    x = np.clip((E - mu) / kT, -700, 700)
    return 1.0 / (np.exp(x) + 1.0)


def landauer_current(energies, T, mu_left, mu_right, kT, model: SKModel):
    """I = g (e^2/h) * integral T(E) [f_L(E) - f_R(E)] dE (E in eV), in amperes, by the trapezoid rule on the
    given energy grid (it must cover the bias window plus ~10 kT)."""
    trapz = getattr(np, "trapezoid", None) or np.trapz          # NumPy 2 renamed trapz
    energies, T = np.asarray(energies, dtype=float), np.asarray(T, dtype=float)
    if kT <= 0:
        # zero temperature: integrate T exactly over [mu_R, mu_L] (the window edges need not be grid points)
        lo, hi = sorted((mu_right, mu_left))
        if hi == lo:
            return 0.0
        inner = energies[(energies > lo) & (energies < hi)]
        x = np.concatenate([[lo], inner, [hi]])
        sign = 1.0 if mu_left >= mu_right else -1.0
        return sign * spin_degeneracy(model) * E2_H_SIEMENS * trapz(np.interp(x, energies, T), x)
    window = fermi(energies, mu_left, kT) - fermi(energies, mu_right, kT)
    return spin_degeneracy(model) * E2_H_SIEMENS * trapz(T * window, energies)


def bias_grid(mu, V, kT, dE):
    """Energy grid for the bias window [mu - |V|/2, mu + |V|/2] plus 10 kT on each side, spacing <= dE."""
    half = abs(V) / 2 + 10 * max(kT, 0.0) + 2 * dE
    n = max(3, int(np.ceil(2 * half / dE)) + 1)
    return np.linspace(mu - half, mu + half, n)


def iv_curve(fsyst, model: SKModel, biases, mu: float = 0.0, kT: float = 0.0, dE: float = 0.002,
             mode: str = "rigid", lead_cache=None, transport_coordinate=None, params=None, progress=None,
             cancelled=None):
    """Landauer I(V) for a two-terminal device, symmetric bias mu_L = mu + V/2, mu_R = mu - V/2.

    mode="rigid": T(E) computed once at zero bias on a grid covering all biases (fast; flat-band picture).
    mode="linear": the left lead is held at +V/2, the right at -V/2, and the scattering region gets a linear
    potential from +V/2 to -V/2 along the transport direction; T(E; V) is recomputed for every bias with cached
    lead self-energies. Needs the device built with potential=True, a LeadCache, and transport_coordinate(site)
    in [0, 1] (0 = left end). Non-orthogonal fits: through the recursive Green's function, the potential entering
    as (u S + S u) / 2.

    Returns a dict {"V": volts, "I": amperes, "G": dI/dV in siemens, "mode", "mu", "kT"}."""
    biases = np.asarray(biases, dtype=float)
    vmax = float(np.max(np.abs(biases))) if biases.size else 0.0
    currents = []
    if mode == "rigid":
        grid = bias_grid(mu, vmax, kT, dE)
        T, _ = transmission(fsyst, model, grid, params=params, cancelled=cancelled)
        for n, V in enumerate(biases):
            currents.append(landauer_current(grid, T, mu + V / 2, mu - V / 2, kT, model))
            if progress is not None:
                progress(n + 1, len(biases))
    elif mode == "linear":
        if transport_coordinate is None or (lead_cache is None and not model.non_orthogonal):
            raise ValueError("mode='linear' needs lead_cache (leads.LeadCache) and transport_coordinate(site).")
        dev = None
        if model.non_orthogonal:                        # the potential also enters the hoppings through S: RGF
            from .rgf import BlockDevice
            dev = BlockDevice(fsyst, lead_axis(fsyst, model), params=params, non_orthogonal=True)
            coord = np.array([transport_coordinate(site) for site in fsyst.sites])
        for n, V in enumerate(biases):
            if cancelled is not None and cancelled():
                raise Cancelled("Stopped by the user")
            grid = bias_grid(mu, V, kT, dE)
            if dev is not None:
                U_orb = dev.site_to_orb(V / 2 - V * coord)
                T = np.array([dev.transmission(e, U_orb, [V / 2, -V / 2]) for e in grid])
            else:
                p = dict(params or {})
                p["V"] = (lambda site, V=V: V / 2 - V * transport_coordinate(site))
                T, _ = transmission_cached(lead_cache, grid, params=p, shifts=[V / 2, -V / 2])
            currents.append(landauer_current(grid, T, mu + V / 2, mu - V / 2, kT, model))
            if progress is not None:
                progress(n + 1, len(biases))
    else:
        raise ValueError(f"Unknown mode {mode!r} (rigid or linear)")
    currents = np.array(currents)
    G = np.gradient(currents, biases) if biases.size > 1 else np.full_like(currents, np.nan)
    return {"V": biases, "I": currents, "G": G, "mode": mode, "mu": mu, "kT": kT}


def conductance(T, model: SKModel):
    """Linear-response conductance in units of e^2/h (zero temperature): g * T with g the spin degeneracy."""
    return spin_degeneracy(model) * np.asarray(T, dtype=float)


def lead_bands(fsyst, model: SKModel, nk: int = 201, lead: int = 0):
    """Band structure of a lead (the ribbon or wire the device is cut from, with any field the device was built
    with): (k in 1/Å along the lead, energies (nk, n_bands) in eV). k runs over the lead's Brillouin zone
    [-π/L, π/L] with L the lead period. Non-orthogonal models solve H(k) c = E S(k) c."""
    import scipy.linalg as sla
    L = fsyst.leads[lead]
    if model.non_orthogonal:
        h0, h1 = L.cell_hamiltonian(params={"E_S": 0.0}), L.inter_cell_hopping(params={"E_S": 0.0})
        s0 = np.eye(h0.shape[0]) + (h0 - L.cell_hamiltonian(params={"E_S": 1.0}))
        s1 = h1 - L.inter_cell_hopping(params={"E_S": 1.0})
    else:
        h0, h1 = L.cell_hamiltonian(), L.inter_cell_hopping()
        s0 = s1 = None
    n = h0.shape[0]
    h1 = h1[:, :n] if h1.shape[1] >= n else np.pad(h1, ((0, 0), (0, n - h1.shape[1])))
    if s1 is not None:
        s1 = s1[:, :n] if s1.shape[1] >= n else np.pad(s1, ((0, 0), (0, n - s1.shape[1])))
    period = float(np.linalg.norm(np.asarray(L.symmetry.periods, dtype=float)[0]))
    ks = np.linspace(-np.pi, np.pi, int(nk))
    out = []
    for k in ks:
        H = h0 + h1 * np.exp(-1j * k) + h1.conj().T * np.exp(1j * k)
        if s0 is None:
            out.append(np.linalg.eigvalsh(H))
        else:
            S = s0 + s1 * np.exp(-1j * k) + s1.conj().T * np.exp(1j * k)
            out.append(sla.eigh(H, S, eigvals_only=True))
    return ks / period, np.array(out)
