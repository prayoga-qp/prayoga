# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Electron density of a device from its Green's function (rgf.BlockDevice), in or out of equilibrium.

    n = n_eq(mu_ref)  +  sum_k  int dE/2pi  diag(G Gamma_k G^+) [f_k(E) - f_ref(E)]

* n_eq: -1/pi Im int G(E) f(E - mu_ref) dE, taken on a complex contour: an arc from below the spectrum to
  mu_ref + i delta, a line to the right at that height (where f has decayed), and the Fermi poles below it,
  delta = 2 Np pi kT. Bound states (below the leads' bands, or in gaps) are included exactly, as poles of G.
* the bias window: on the real axis between the leads' electrochemical potentials (plus 12 kT), trapezoid rule.
  States bound inside the window are not seen there (they carry no current; their charge is then that of the
  reference lead).

All densities are electrons per orbital (spin orbitals of spinful models); for spin-degenerate models the
callers multiply by 2. Temperatures must be > 0 (use a few kelvin for "zero").
"""
from __future__ import annotations

import numpy as np

KB_EV = 8.617333262e-5


def fermi(E, mu, kT):
    x = np.clip((np.asarray(E, dtype=complex if np.iscomplexobj(E) else float) - mu) / kT, -700, 700)
    return 1.0 / (np.exp(x) + 1.0)


def _gauss(a: float, b: float, n: int):
    x, w = np.polynomial.legendre.leggauss(n)
    return (b - a) / 2 * x + (a + b) / 2, w * (b - a) / 2


def contour(mu: float, kT: float, emin: float, n_arc: int = 40, n_line: int = 40, delta: float = 0.5,
            max_poles: int = 400):
    """Points z and weights w with  int G(E) f(E-mu) dE = sum w G(z)  for retarded G analytic in the upper
    half plane (spectrum above ``emin``).

    Path: an arc from emin to mu - 20 kT + i delta (where f = 1 to 1e-9), a line at height delta from there to
    mu + 40 kT (delta = 2 Np pi kT lies midway between two Fermi poles, so f is real and smooth on it), and the
    Np Fermi poles below the line, each with weight -2 pi i kT."""
    if kT <= 0:
        raise ValueError("the contour needs a temperature above 0 K")
    n_poles = int(min(max_poles, max(1, np.ceil(delta / (2 * np.pi * kT)))))
    d = 2 * n_poles * np.pi * kT
    g = 20 * kT
    ea = mu - g
    if emin >= ea - 0.1:
        emin = ea - 1.0
    c = (ea ** 2 + d ** 2 - emin ** 2) / (2 * (ea - emin))        # centre on the real axis: through emin, ea + i d
    r = c - emin
    th_end = np.arctan2(d, ea - c)
    th, wth = _gauss(th_end, np.pi, n_arc)
    z_arc = c + r * np.exp(1j * th)
    dz_arc = -1j * r * np.exp(1j * th) * wth                        # the path runs from theta = pi down to th_end
    s1, w1 = _gauss(-g, 0.0, n_line // 2)
    s2, w2 = _gauss(0.0, 40 * kT, n_line - n_line // 2)
    s_, w_ = np.concatenate([s1, s2]), np.concatenate([w1, w2])
    z_line = mu + s_ + 1j * d
    z_pol = mu + 1j * (2 * np.arange(1, n_poles + 1) - 1) * np.pi * kT
    w_pol = np.full(n_poles, -2j * np.pi * kT)
    z = np.concatenate([z_arc, z_line, z_pol])
    wts = np.concatenate([dz_arc * fermi(z_arc, mu, kT), w_ * fermi(z_line, mu, kT), w_pol])
    return z, wts


def equilibrium_density(dev, mu: float, kT: float, U_orb=None, shifts=None, emin=None, lead_onsite=None, tag=None,
                        **contour_kw):
    """Electrons per orbital in equilibrium at mu (all leads at mu), by the contour."""
    if emin is None:
        emin = dev.spectrum_bounds(U_orb)[0] - 1.0
        if lead_onsite is not None:
            emin += min([0.0] + [float(np.min(o)) for o in lead_onsite if o is not None and len(o)])
        if shifts is not None and len(shifts):
            emin += min(0.0, min(shifts))
    z, w = contour(mu, kT, emin, **contour_kw)
    if getattr(dev, "non_orthogonal", False):                   # Mulliken populations need G's blocks
        Xd = Xu = Xl = Xlead = None
        for zi, wi in zip(z, w):
            _, _, _, (Gd, Gu, Gl, GL) = dev.green(zi, U_orb, shifts, lead_onsite=lead_onsite, tag=tag, blocks=True)
            if Xd is None:
                Xd, Xu, Xl = [wi * g for g in Gd], [wi * g for g in Gu], [wi * g for g in Gl]
                Xlead = [[wi * a, wi * b] for a, b in GL]
            else:
                for X, Gs in ((Xd, Gd), (Xu, Gu), (Xl, Gl)):
                    for i, g in enumerate(Gs):
                        X[i] += wi * g
                for X, (a, b) in zip(Xlead, GL):
                    X[0] += wi * a
                    X[1] += wi * b
        return dev.mulliken_from_blocks(Xd, Xu, Xl, Xlead)
    acc = np.zeros(dev.n_orbs, dtype=complex)
    for zi, wi in zip(z, w):
        diag, _, _ = dev.green(zi, U_orb, shifts, lead_onsite=lead_onsite, tag=tag)
        acc += wi * diag
    return -acc.imag / np.pi


def window_density(dev, mus, kT: float, mu_ref: float, U_orb=None, shifts=None, dE: float = 0.002,
                   cancelled=None, lead_onsite=None, tag=None):
    """sum_k int dE/2pi diag(G Gamma_k G^+) (f_k - f_ref): the change of density from the leads' different
    electrochemical potentials, on the real axis."""
    mus = list(mus)
    if max(abs(m - mu_ref) for m in mus) < 1e-12:
        return np.zeros(dev.n_orbs)
    lo, hi = min(mus + [mu_ref]) - 12 * kT, max(mus + [mu_ref]) + 12 * kT
    step = min(dE, kT / 2) if kT > 0 else dE
    n = max(3, int(np.ceil((hi - lo) / step)) + 1)
    E = np.linspace(lo, hi, n)
    acc = np.zeros((n, dev.n_orbs))
    for i, e in enumerate(E):
        if cancelled is not None and cancelled():
            from .observables import Cancelled
            raise Cancelled("Stopped by the user")
        dfs = [float(fermi(e, mus[k], kT) - fermi(e, mu_ref, kT)) for k in range(len(mus))]
        if not any(dfs):
            continue
        _, cols, sig = dev.green(complex(e), U_orb, shifts, columns=True, lead_onsite=lead_onsite, tag=tag)
        for df, wgt in zip(dfs, dev.window_weights(cols, sig, complex(e), shifts, lead_onsite, tag)):
            if df:
                acc[i] += df * wgt
    trapz = getattr(np, "trapezoid", None) or np.trapz
    return trapz(acc, E, axis=0)


def density(dev, mus, kT: float, U_orb=None, shifts=None, dE: float = 0.002, cancelled=None, lead_onsite=None,
            tag=None, **contour_kw):
    """Electrons per orbital with the leads at electrochemical potentials ``mus`` (eV) and potentials ``shifts``.
    The reference for the contour is the lowest mu (so the window term only adds electrons)."""
    mus = list(mus)
    mu_ref = min(mus)
    n = equilibrium_density(dev, mu_ref, kT, U_orb, shifts, lead_onsite=lead_onsite, tag=tag, **contour_kw)
    return n + window_density(dev, mus, kT, mu_ref, U_orb, shifts, dE=dE, cancelled=cancelled,
                              lead_onsite=lead_onsite, tag=tag)
