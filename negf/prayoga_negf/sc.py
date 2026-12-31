# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Superconductivity in NEGF Transport (phase SC0): Bogoliubov-de Gennes (BdG) devices from any model.

Every model that NEGF Transport reads (an SKFitter fit, a Wannier90 model, a modified or written-out model) is made
superconducting here, at the level of the Kwant builder - the model is not changed.

Nambu basis
-----------
Psi = (c, c^dagger) per site, electron orbitals first (the model's own order: spin-up orbitals of the site, then
spin-down ones - for spinor Wannier functions the Kramers partners in that order), then the same for holes. With the
electron block h (eV, relative to E_F of the model):

    H_BdG = [[ h - mu + V + Z,    D          ],
             [ D^dagger,         -(h - mu + V + Z)^* ]]

* Z = (mu_B / 2) sigma . (g B): a 3x3 g-tensor per element (``SC.g``), sigma the site's spin matrices
  (prayoga_tb: Pauli matrices for a spinful basis, the run's .spn matrices for spinor Wannier functions).
* Peierls phases for B (``SC.peierls``) on every hopping, electron phase in the electron block and the conjugate in
  the hole block (system.Field: a gauge that keeps the leads periodic).
* D = Delta e^{i phi} (i sigma_y (x) 1): s-wave singlet pairing of each state with its time-reversal partner, on the
  sites of a proximitized region or in a superconducting lead. Delta(B, T) = Delta_0 * BCS(T/T_c) * f(r),
  r = sum_a (B_a / B_c,a)^2 (``Contact``): an anisotropic critical field of the contact, with f = sqrt(1 - r) (the
  Ginzburg-Landau order parameter, ``law`` "gl") or f = 1 - r (``law`` "pair_breaking": the spectral gap of a thin
  film with orbital pair breaking, which closes gradually - phase SC4). In general r = B^T M B with a symmetric 3x3
  field-response matrix M (T^-2) of the contact (phase SC4): M = diag(1 / B_c^2) for critical fields along the
  wire's axes, M = R diag(1 / B_c^2) R^T for critical fields along rotated axes (``Contact.axes``: tilt, azimuth,
  roll, :func:`axes_rotation`), or M given directly (``Contact.response``); :func:`response_principal` turns an M
  back into principal critical fields and axes.
* The wire's orientation (phase SC4): fields are given in the magnet's frame (X, Y, Z); a wire whose axis (the
  model's z) points along (tilt from Z, azimuth from X) sees B' = R^T B (:func:`wire_rotation`), and the model's
  Zeeman and Peierls terms and the contacts' critical fields act on B'.
* Non-orthogonal models: Kwant solves (E - H); the electron hopping is H - E S (parameter E_S), the hole hopping
  -(H + E S)^*, i.e. -conj(h_e evaluated at -E_S). Every hole value is built that way from the electron value, so
  everything an electron value carries (gate potential, field, overlap) is carried by the holes too.

Leads
-----
A normal lead declares the conservation law tau_z (electrons block 0, holes block 1) and the particle-hole
symmetry P = tau_x K, so the scattering matrix splits into electron and hole parts and the Andreev conductance of
that lead is G = (e^2/h) (N_e - R_ee + R_he) (Blonder-Tinkham-Klapwijk). A superconducting lead has the pairing, the
particle-hole symmetry and no conservation law.

Parameters
----------
All field-, gate- and gap-dependent values are Kwant value functions of one parameter ``sc`` (an :class:`SC`), so a
sweep over B, angle, mu, Delta or the phase reuses one finalized system. Energies in eV, fields in tesla.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field as dc_field, replace as dc_replace
from typing import Callable, Dict, Optional, Sequence

import numpy as np

from .model import SKModel
from .system import Field, _kwant, _Values

MU_B = 5.7883818060e-5            # eV/T
K_B = 8.617333262e-5              # eV/K
G_ELECTRON = 2.0023193

TAU_LABELS = ("electron", "hole")
BLOCK = {"electron": 0, "hole": 1}


# == parameters ===================================================================================================
@dataclass
class Contact:
    """A superconductor: gap ``delta`` (eV) at T = 0 and B = 0, phase ``phase`` (rad), critical temperature ``Tc``
    (K, None = no temperature dependence), critical fields ``Bc`` = [Bc_x, Bc_y, Bc_z] (T, None = none; an
    anisotropic thin film has a large in-plane and a small out-of-plane value), a chemical-potential shift
    ``mu`` (eV) of the region or lead (a metallic superconductor: more channels), and the field ``law`` of the gap:
    "gl" sqrt(1 - r) or "pair_breaking" (1 - r), r = B^T M B (B in the wire's frame, T).

    The field-response matrix M (T^-2, :meth:`field_matrix`) is, in order of precedence:
    ``response`` a symmetric positive semi-definite 3x3 matrix given directly (``Bc`` and ``axes`` unused);
    ``Bc`` with ``axes`` = (tilt, azimuth, roll) in degrees: the critical fields act along the axes
    x'', y'', z'' = columns of :func:`axes_rotation`, M = R diag(1 / Bc^2) R^T;
    ``Bc`` alone: along the wire's x, y, z, M = diag(1 / Bc^2), r = sum_a (B_a / Bc_a)^2."""
    delta: float = 0.0
    phase: float = 0.0
    Tc: Optional[float] = None
    Bc: Optional[Sequence[float]] = None
    mu: float = 0.0
    law: str = "gl"
    axes: Optional[Sequence[float]] = None                # (tilt, azimuth, roll) deg of the critical-field axes
    response: Optional[Sequence[Sequence[float]]] = None  # M (T^-2), 3 x 3

    def field_matrix(self) -> Optional[np.ndarray]:
        """M (3 x 3, T^-2), or None for no field dependence."""
        if self.response is not None:
            M = np.asarray(self.response, float).reshape(3, 3)
            return 0.5 * (M + M.T)
        if self.Bc is None:
            return None
        D = np.diag(1.0 / np.asarray(self.Bc, float) ** 2)
        if self.axes is None:
            return D
        R = axes_rotation(*[float(a) for a in self.axes])
        return R @ D @ R.T

    def gap(self, B, T: float = 0.0) -> float:
        """Delta(B, T) in eV (real, >= 0)."""
        d = float(self.delta)
        if d == 0.0:
            return 0.0
        if self.Tc is not None and T > 0:
            if T >= self.Tc:
                return 0.0
            d *= np.tanh(1.74 * np.sqrt(self.Tc / T - 1.0))      # BCS interpolation, exact at both ends
        M = self.field_matrix()
        if M is not None:
            B = np.asarray(B, float)
            r = float(B @ M @ B)
            if r >= 1.0:
                return 0.0
            d *= (1.0 - r) if self.law == "pair_breaking" else np.sqrt(1.0 - r)
        return d

    def pairing(self, B, T: float = 0.0) -> complex:
        return self.gap(B, T) * np.exp(1j * self.phase)


@dataclass
class Region:
    """A proximitized region of the device: the cells ``cells`` = [first, last + 1) along the transport direction
    (all of the cross-section) carry the pairing of ``contact``."""
    cells: Sequence[int]
    contact: Contact


@dataclass
class SC:
    """The parameter ``sc`` of every value function (module docstring).

    mu       chemical potential (eV) relative to E_F of the model, everywhere (a region's or lead's contact adds its
             own ``mu``)
    B        magnetic field [Bx, By, Bz] in tesla, Cartesian (the model's frame)
    g        g-tensor: a number (isotropic), a 3x3 matrix, or {element: number | 3x3}; default 2.0023
    peierls  Peierls phases of B on the hoppings (the orbital effect); the Zeeman term is always applied
    T        temperature (K) for the gaps' temperature dependence
    V        gate potential: None or f(site) -> eV, added to every device orbital (not the leads)
    regions  proximitized regions of the device
    leads    {lead index: Contact} for superconducting leads (normal leads are not listed)
    """
    mu: float = 0.0
    B: Sequence[float] = (0.0, 0.0, 0.0)
    g: object = G_ELECTRON
    peierls: bool = True
    T: float = 0.0
    V: Optional[Callable] = None
    regions: list = dc_field(default_factory=list)
    leads: Dict[int, Contact] = dc_field(default_factory=dict)

    def replace(self, **kw) -> "SC":
        out = copy.copy(self)
        for k, v in kw.items():
            setattr(out, k, v)
        return out

    def g_tensor(self, element: str) -> np.ndarray:
        g = self.g
        if isinstance(g, dict):
            g = g.get(element, G_ELECTRON)
        g = np.asarray(g, dtype=float)
        return g * np.eye(3) if g.ndim == 0 else g.reshape(3, 3)


def b_spherical(magnitude: float, theta_deg: float, phi_deg: float) -> np.ndarray:
    """B from |B| and the angles of the measurements: phi the polar angle from Z (the wire), theta the azimuth from
    X towards Y - B = |B| (sin phi cos theta, sin phi sin theta, cos phi)."""
    th, ph = np.radians(theta_deg), np.radians(phi_deg)
    return magnitude * np.array([np.sin(ph) * np.cos(th), np.sin(ph) * np.sin(th), np.cos(ph)])


GAP_LAWS = ("gl", "pair_breaking")


def wire_rotation(tilt_deg: float = 0.0, azimuth_deg: float = 0.0) -> np.ndarray:
    """R (3 x 3): its columns are the wire's axes x', y', z' in the magnet's frame; z' (the model's z, the wire)
    points along b_spherical(1, azimuth, tilt) - tilt from Z, azimuth from X towards Y - reached from Z by the
    smallest rotation (about Z x z'). A field B of the magnet is B' = R^T B in the wire's frame."""
    n = b_spherical(1.0, azimuth_deg, tilt_deg)
    z = np.array([0.0, 0.0, 1.0])
    axis = np.cross(z, n)
    s, c = float(np.linalg.norm(axis)), float(n @ z)
    if s < 1e-12:
        return np.eye(3) if c > 0 else np.diag([1.0, -1.0, -1.0])
    k = axis / s
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + s * K + (1 - c) * (K @ K)                   # Rodrigues: R z = n


def axes_rotation(tilt_deg: float = 0.0, azimuth_deg: float = 0.0, roll_deg: float = 0.0) -> np.ndarray:
    """R (3 x 3) whose columns are a set of axes x'', y'', z'': z'' along (tilt from z, azimuth from x towards y), as
    :func:`wire_rotation`, then x'' and y'' turned by ``roll`` about z'' (from x'' towards y''). R = W(tilt, azimuth)
    Rz(roll); roll = 0 is the smallest rotation that takes z to z''."""
    c, s = np.cos(np.radians(roll_deg)), np.sin(np.radians(roll_deg))
    Rz = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
    return wire_rotation(tilt_deg, azimuth_deg) @ Rz


def response_principal(M) -> dict:
    """The principal form of a field-response matrix M (T^-2): critical fields Bc'' (T, inf where M has a zero
    eigenvalue) along axes x'', y'', z'' with M = R diag(1 / Bc''^2) R^T, R = axes_rotation(tilt, azimuth, roll).
    z'' is the most robust axis (the largest Bc, pointing to +z), x'' the remaining axis closer to the x column of
    W(tilt, azimuth). Returns {"Bc_T", "tilt_deg", "azimuth_deg", "roll_deg", "axes"} (axes: the columns of R)."""
    M = np.asarray(M, float).reshape(3, 3)
    w, V = np.linalg.eigh(0.5 * (M + M.T))                      # ascending: V[:, 0] the most robust axis
    z = V[:, 0] * (1.0 if V[2, 0] >= 0 else -1.0)
    tilt = float(np.degrees(np.arccos(np.clip(z[2], -1.0, 1.0))))
    az = float(np.degrees(np.arctan2(z[1], z[0]))) if np.hypot(z[0], z[1]) > 1e-12 else 0.0
    W = wire_rotation(tilt, az)
    rest = [1, 2] if abs(W[:, 0] @ V[:, 1]) >= abs(W[:, 0] @ V[:, 2]) else [2, 1]
    x = V[:, rest[0]] * (1.0 if W[:, 0] @ V[:, rest[0]] >= 0 else -1.0)
    y = np.cross(z, x)
    roll = float(np.degrees(np.arctan2(W[:, 1] @ x, W[:, 0] @ x)))
    lam = np.array([w[rest[0]], w[rest[1]], w[0]])
    Bc = [float(1.0 / np.sqrt(l)) if l > 1e-15 else float("inf") for l in lam]
    return {"Bc_T": Bc, "tilt_deg": tilt, "azimuth_deg": az, "roll_deg": roll,
            "axes": np.column_stack([x, y, z]).tolist()}


def to_wire(B, R: Optional[np.ndarray]) -> np.ndarray:
    """B (magnet's frame) in the wire's frame."""
    B = np.asarray(B, float)
    return B if R is None else R.T @ B


# Angle sweeps in a plane, as the measurements define them: (fixed angle, swept angle)
PLANES = {
    "XY": {"fixed": ("phi", 90.0), "swept": "theta"},       # X -> Y
    "XZ": {"fixed": ("theta", 0.0), "swept": "phi"},        # Z -> X
    "YZ": {"fixed": ("theta", 90.0), "swept": "phi"},       # Z -> Y
}


def b_in_plane(plane: str, magnitude: float, angle_deg: float) -> np.ndarray:
    p = PLANES[plane]
    ang = {"theta": 0.0, "phi": 0.0, p["fixed"][0]: p["fixed"][1], p["swept"]: angle_deg}
    return b_spherical(magnitude, ang["theta"], ang["phi"])


# == model and blocks =============================================================================================
def spinful_model(model):
    """The model with a spin-doubled basis (the BdG pairing and the Zeeman term need spin)."""
    if model.spinful:
        return model
    from prayoga_tb import apply
    return apply(model, [{"kind": "spinful"}])


def _site_sigma(model, i: int) -> np.ndarray:
    from prayoga_tb.modifiers import _site_sigma as sigma
    return sigma(model, i)


def pairing_block(n_spin_orbitals: int, pair: complex) -> np.ndarray:
    """D = pair * (i sigma_y (x) 1) for a site with n spin orbitals (spin-up half first)."""
    n = n_spin_orbitals // 2
    isy = np.array([[0, 1], [-1, 0]], dtype=complex)
    return pair * np.kron(isy, np.eye(n))


def _bdg(e: np.ndarray, h: np.ndarray, D: Optional[np.ndarray] = None) -> np.ndarray:
    n = e.shape[0]
    out = np.zeros((2 * n, 2 * n), dtype=complex)
    out[:n, :n] = e
    out[n:, n:] = h
    if D is not None:
        out[:n, n:] = D
        out[n:, :n] = D.conj().T
    return out


def _bdg_hop(e: np.ndarray, h: np.ndarray) -> np.ndarray:
    n, m = e.shape
    out = np.zeros((2 * n, 2 * m), dtype=complex)
    out[:n, :m] = e
    out[n:, m:] = h
    return out


class _Builder:
    """The electron values of a model and their BdG forms (value functions of ``sc`` and, for non-orthogonal
    models, ``E_S``)."""

    def __init__(self, model, u, origin, t_axis: int):
        self.model = model
        self.base = _Values(model, False, None)
        self.u = np.asarray(u, float)
        self.origin = np.asarray(origin, float)
        self.t = t_axis
        self.nonorth = bool(model.non_orthogonal)
        self._sigma = {}
        self._fields = {}

    def sigma(self, i):
        if i not in self._sigma:
            self._sigma[i] = _site_sigma(self.model, i)
        return self._sigma[i]

    def field(self, sc: SC) -> Optional[Field]:
        if not sc.peierls or not np.any(sc.B):
            return None
        key = tuple(np.round(np.asarray(sc.B, float), 12))
        f = self._fields.get(key)
        if f is None:
            if len(self._fields) > 64:
                self._fields.clear()
            f = self._fields[key] = Field(B=key, u=self.u, origin=self.origin)
        return f

    def zeeman(self, i, sc: SC) -> np.ndarray:
        gB = self.model_g(i, sc) @ np.asarray(sc.B, float)
        if not np.any(gB):
            return 0.0
        s = self.sigma(i)
        return 0.5 * MU_B * (gB[0] * s[0] + gB[1] * s[1] + gB[2] * s[2])

    def model_g(self, i, sc):
        return sc.g_tensor(self.model.species[i])

    # -- on-site ----------------------------------------------------------------------------------------------
    def onsite(self, i: int, where):
        """Value function of the BdG on-site block of site i. ``where`` = "device" or a lead index."""
        H0 = np.asarray(self.model.onsite(i), dtype=complex)
        eye = np.eye(H0.shape[0])
        builder = self

        def value(site, sc):
            if where == "device":
                mu = sc.mu
                pair = 0.0
                cell = site.tag[builder.t]
                for r in sc.regions:
                    if r.cells[0] <= cell < r.cells[1]:
                        pair = r.contact.pairing(sc.B, sc.T)
                        mu = sc.mu + r.contact.mu
                        break
                V = sc.V(site) if sc.V is not None else 0.0
            else:
                c = sc.leads.get(where)
                mu = sc.mu + (c.mu if c is not None else 0.0)
                pair = c.pairing(sc.B, sc.T) if c is not None else 0.0
                V = 0.0
            e = H0 + (V - mu) * eye + builder.zeeman(i, sc)
            D = pairing_block(H0.shape[0], pair) if pair != 0.0 else None
            return _bdg(e, -e.conj(), D)
        return value

    # -- hoppings ---------------------------------------------------------------------------------------------
    def hopping(self, i: int, j: int, d_vec):
        base = self.base.hopping(i, j, d_vec)          # a matrix, or f(site1, site2, E_S) = H - E_S S
        off_i, off_j = self.base.offsets(i), self.base.offsets(j)
        builder = self

        def phases(site1, site2, sc):
            f = builder.field(sc)
            if f is None:
                return None
            return f.phases(np.asarray(site1.pos) + off_i, np.asarray(site2.pos) + off_j)

        if not callable(base):
            def value(site1, site2, sc):
                P = phases(site1, site2, sc)
                e = base if P is None else base * P
                return _bdg_hop(e, -e.conj())
            return value

        def value_s(site1, site2, sc, E_S):
            P = phases(site1, site2, sc)
            e = base(site1, site2, E_S)
            h = base(site1, site2, -E_S)
            if P is not None:
                e, h = e * P, h * P
            return _bdg_hop(e, -h.conj())
        return value_s


def _law(site):
    n = site.family.norbs // 2
    return np.diag([-1.0] * n + [1.0] * n)            # electrons -1 (block 0), holes +1 (block 1)


def _ph(site):
    n = site.family.norbs // 2
    return np.kron(np.array([[0, 1], [1, 0]]), np.eye(n))     # P = tau_x K


def bdg_lattice(model):
    kwant = _kwant()
    names = [f"{sp}{i}~bdg" for i, sp in enumerate(model.species)]
    return kwant.lattice.general(model.lattice, model.cart_coords, name=names,
                                 norbs=[2 * model.norbs(i) for i in range(model.n_sites)])


def _fill(builder, lat, model, values: _Builder, sites, where):
    subs = lat.sublattices
    index = {sub: n for n, sub in enumerate(subs)}
    sites = list(sites)
    onsite = {}
    for s in sites:
        i = index[s.family]
        if i not in onsite:
            onsite[i] = values.onsite(i, where)
        builder[s] = onsite[i]
    by_site = {}
    for b in model.bonds:
        by_site.setdefault(b["i"], []).append(b)
    hop = {}
    for s in sites:
        i = index[s.family]
        for b in by_site.get(i, ()):
            target = subs[b["j"]](*(np.array(s.tag) + np.array(b["R"])))
            if target not in builder:
                continue
            if (s, target) in builder or (target, s) in builder:
                continue
            key = (i, b["j"], tuple(np.round(b["d_vec"], 8)))
            if key not in hop:
                hop[key] = values.hopping(i, b["j"], b["d_vec"])
            builder[s, target] = hop[key]


def device(model, transport_axis: int, length: int, cells: dict, lead_cells: int = 1,
           leads=("left", "right"), sc_leads: Sequence[int] = ()):
    """A two-terminal BdG device (module docstring): ``length`` cells along ``transport_axis``, ``cells = {axis: n}``
    across, semi-infinite leads (indices 0 = left, 1 = right as listed in ``leads``). Leads listed in ``sc_leads``
    are superconducting (their Contact comes from ``sc.leads``); the others are normal. Returns (builder, info);
    finalize the builder and pass ``params={"sc": SC(...)}`` (+ ``"E_S": energy`` for non-orthogonal models)."""
    kwant = _kwant()
    model = spinful_model(model)
    t = int(transport_axis)
    reach = int(model.reach[t]) if hasattr(model, "reach") else 1
    span = max(1, int(lead_cells))
    if reach > span:
        raise ValueError(f"The model's hoppings reach {reach} cells along the transport direction: the lead unit "
                         f"must be at least {reach} cells (lead_cells).")
    lat = bdg_lattice(model)
    ranges = {a: range(int(cells.get(a, cells.get(str(a), 1)))) for a in range(3) if a != t}
    ranges[t] = range(int(length))
    tags = [(n0, n1, n2) for n0 in ranges[0] for n1 in ranges[1] for n2 in ranges[2]]
    sites = [sub(*tag) for tag in tags for sub in lat.sublattices]
    origin = np.mean([s.pos for s in sites], axis=0)
    values = _Builder(model, model.lattice[t], origin, t)
    syst = kwant.Builder()
    _fill(syst, lat, model, values, sites, "device")
    for k, side in enumerate(leads):
        sign = -1 if side == "left" else 1
        sym = kwant.TranslationalSymmetry(sign * span * model.lattice[t])
        if k in sc_leads:
            lead = kwant.Builder(sym, particle_hole=_ph)
        else:
            lead = kwant.Builder(sym, conservation_law=_law, particle_hole=_ph)
        lranges = dict(ranges)
        lranges[t] = range(span)
        ltags = [(n0, n1, n2) for n0 in lranges[0] for n1 in lranges[1] for n2 in lranges[2]]
        _fill(lead, lat, model, values, [sub(*tag) for tag in ltags for sub in lat.sublattices], k)
        syst.attach_lead(lead)
    # cells that attach_lead adds to the scattering region (lead period > 1 cell) belong to the device
    own = set(sites)
    subs = lat.sublattices
    extra = [s for s in syst.sites() if s not in own]
    for s in extra:
        syst[s] = values.onsite(subs.index(s.family), "device")
    info = {"model": model, "lattice": lat, "transport_axis": t, "length": int(length), "origin": origin,
            "sc_leads": list(sc_leads), "leads": list(leads), "non_orthogonal": bool(model.non_orthogonal),
            "orbitals": 2 * sum(model.norbs(i) for i in range(model.n_sites)) * len(tags)}
    return syst, info


def params_for(sc: SC, energy: float, non_orthogonal: bool) -> dict:
    return {"sc": sc, "E_S": float(energy)} if non_orthogonal else {"sc": sc}


# == observables ==================================================================================================
def andreev_conductance(fsyst, energies, sc: SC, lead: int = 0, non_orthogonal: bool = False) -> dict:
    """G(E) of normal lead ``lead`` at T = 0: (e^2/h)(N_e - R_ee + R_he), returned in units of 2e^2/h (``G``), with
    N_e, R_ee, R_he (each in units of e^2/h: a spinful basis counts both spins) and, for a second normal lead, the
    electron and hole transmissions into it (T_ee, T_he)."""
    kwant = _kwant()
    E = np.atleast_1d(np.asarray(energies, dtype=float))
    out = {k: np.zeros(len(E)) for k in ("G", "N", "R_ee", "R_he", "T_ee", "T_he")}
    nleads = len(fsyst.leads)
    other = [k for k in range(nleads) if k != lead]
    for n, e in enumerate(E):
        S = _smatrix(kwant, fsyst, e, sc, non_orthogonal)
        Ne = S.submatrix((lead, 0), (lead, 0)).shape[0]
        Ree = S.transmission((lead, 0), (lead, 0))
        Rhe = S.transmission((lead, 1), (lead, 0))
        out["N"][n], out["R_ee"][n], out["R_he"][n] = Ne, Ree, Rhe
        out["G"][n] = 0.5 * (Ne - Ree + Rhe)
        for o in other:
            try:
                out["T_ee"][n] += S.transmission((o, 0), (lead, 0))
                out["T_he"][n] += S.transmission((o, 1), (lead, 0))
            except (ValueError, IndexError):             # a superconducting lead has no electron/hole blocks
                pass
    out["E"] = E
    return out


def _smatrix(kwant, fsyst, e, sc, non_orthogonal):
    try:
        return kwant.smatrix(fsyst, e, params=params_for(sc, e, non_orthogonal))
    except Exception:                                     # a band edge of a lead: move by 1e-9 eV
        return kwant.smatrix(fsyst, e + 1e-9, params=params_for(sc, e + 1e-9, non_orthogonal))


def thermal_smear(E, G, T: float):
    """G(V) at temperature T (K) from G(E) at T = 0: the convolution with -df/dE (E on a uniform grid)."""
    E, G = np.asarray(E, float), np.asarray(G, float)
    if T <= 0 or len(E) < 3:
        return G.copy()
    kT = K_B * T
    dE = E[1] - E[0]
    w = 1.0 / (4 * kT * np.cosh((E[:, None] - E[None, :]) / (2 * kT)) ** 2) * dE
    w /= w.sum(axis=1, keepdims=True)
    return w @ G


def spectrum(fsyst_closed, sc: SC, non_orthogonal: bool = False, k: int = None) -> np.ndarray:
    """Eigenvalues of a finalized system without leads (orthogonal models): the BdG spectrum, symmetric in E."""
    H = fsyst_closed.hamiltonian_submatrix(params=params_for(sc, 0.0, non_orthogonal))
    return np.linalg.eigvalsh(H)


def closed_wire(model, transport_axis: int, length: int, cells: dict, region_cells=None):
    """A finite BdG wire without leads (for spectra): returns (builder, info)."""
    kwant = _kwant()
    model = spinful_model(model)
    t = int(transport_axis)
    lat = bdg_lattice(model)
    ranges = {a: range(int(cells.get(a, cells.get(str(a), 1)))) for a in range(3) if a != t}
    ranges[t] = range(int(length))
    sites = [sub(n0, n1, n2) for n0 in ranges[0] for n1 in ranges[1] for n2 in ranges[2] for sub in lat.sublattices]
    origin = np.mean([s.pos for s in sites], axis=0)
    values = _Builder(model, model.lattice[t], origin, t)
    syst = kwant.Builder()
    _fill(syst, lat, model, values, sites, "device")
    return syst, {"model": model, "origin": origin}


def wire_bands(model, transport_axis: int, cells: dict, sc: SC, k, contact: Optional[Contact] = None):
    """BdG bands E(k) of the infinite wire (the cross-section ``cells``), k in units of 1/cell (radians per cell),
    with the pairing of ``contact`` everywhere (orthogonal models)."""
    kwant = _kwant()
    model = spinful_model(model)
    t = int(transport_axis)
    lat = bdg_lattice(model)
    ranges = {a: range(int(cells.get(a, cells.get(str(a), 1)))) for a in range(3) if a != t}
    ranges[t] = range(max(1, int(model.reach[t]) if hasattr(model, "reach") else 1))
    sites = [sub(n0, n1, n2) for n0 in ranges[0] for n1 in ranges[1] for n2 in ranges[2] for sub in lat.sublattices]
    origin = np.mean([s.pos for s in sites], axis=0)
    values = _Builder(model, model.lattice[t], origin, t)
    span = len(ranges[t])
    lead = kwant.Builder(kwant.TranslationalSymmetry(span * model.lattice[t]))
    _fill(lead, lat, model, values, sites, 0)
    p = sc.replace(leads={0: contact} if contact is not None else {})
    bands = kwant.physics.Bands(lead.finalized(), params={"sc": p})
    return np.array([bands(float(x)) for x in np.atleast_1d(k)])


def bdg_gap(model, transport_axis: int, cells: dict, sc: SC, contact: Contact, nk: int = 401) -> float:
    """The smallest |E| of the infinite wire's BdG bands over k (eV): the spectral gap. A grid of ``nk`` points finds
    the minima; each is then refined (bounded scalar minimisation), so the gap does not depend on the grid."""
    from scipy.optimize import minimize_scalar
    kwant = _kwant()
    model = spinful_model(model)
    t = int(transport_axis)
    lat = bdg_lattice(model)
    ranges = {a: range(int(cells.get(a, cells.get(str(a), 1)))) for a in range(3) if a != t}
    ranges[t] = range(max(1, int(model.reach[t]) if hasattr(model, "reach") else 1))
    sites = [sub(n0, n1, n2) for n0 in ranges[0] for n1 in ranges[1] for n2 in ranges[2] for sub in lat.sublattices]
    values = _Builder(model, model.lattice[t], np.mean([s.pos for s in sites], axis=0), t)
    lead = kwant.Builder(kwant.TranslationalSymmetry(len(ranges[t]) * model.lattice[t]))
    _fill(lead, lat, model, values, sites, 0)
    bands = kwant.physics.Bands(lead.finalized(), params={"sc": sc.replace(leads={0: contact})})
    k = np.linspace(-np.pi, np.pi, nk)
    low = np.array([np.abs(bands(float(x))).min() for x in k])
    best = float(low.min())
    dk = k[1] - k[0]
    for n in np.argsort(low)[:4]:
        r = minimize_scalar(lambda x: float(np.abs(bands(float(x))).min()), bounds=(k[n] - dk, k[n] + dk),
                            method="bounded", options={"xatol": 1e-10})
        best = min(best, float(r.fun))
    return best


# == tier 2: tunnel spectroscopy with BCS-Dynes contacts (phase SC2) ============================================
def bcs_dos(E, delta: float, gamma: float = 0.0) -> np.ndarray:
    """Normalized BCS-Dynes density of states |Re[(E + i gamma) / sqrt((E + i gamma)^2 - Delta^2)]| (any unit)."""
    z = np.asarray(E, dtype=float) + 1j * float(gamma)
    if delta == 0.0:
        return np.ones(z.shape)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.abs(np.real(z / np.sqrt(z * z - float(delta) ** 2)))
    return np.where(np.isfinite(r), r, 0.0)


def fermi(E, kT: float) -> np.ndarray:
    E = np.asarray(E, dtype=float)
    if kT <= 0:
        return np.where(E < 0, 1.0, np.where(E > 0, 0.0, 0.5))
    return 0.5 * (1.0 - np.tanh(E / (2.0 * kT)))


def tunnel_conductance(V, E, n_wire, delta_c: float, gamma_c: float, T: float = 0.0) -> dict:
    """dI/dV of a tunnel contact with a BCS-Dynes superconductor (gap ``delta_c``, Dynes ``gamma_c``) into a system
    whose normalized density of states is ``n_wire`` on the energy grid ``E`` (uniform; 1 far from any gap):

        I(V) = (G_N / e) Integral rho_c(E - eV) n(E) [f(E - eV) - f(E)] dE.

    V (mV) and E (meV) in the same unit as the gaps; returns {"I": I / G_N (mV), "G": dI/dV / G_N}.
    Two superconductors in the weak-coupling limit give the gap edge at Delta_1 + Delta_2."""
    V = np.asarray(V, dtype=float)
    E = np.asarray(E, dtype=float)
    n = np.asarray(n_wire, dtype=float)
    kT = K_B * 1e3 * float(T)                                   # meV
    dE = E[1] - E[0]
    fE = fermi(E, kT)
    I = np.empty(len(V))
    for k, v in enumerate(V):
        Es = E - v
        I[k] = np.sum(bcs_dos(Es, delta_c, gamma_c) * n * (fermi(Es, kT) - fE)) * dE
    G = np.gradient(I, V) if len(V) > 2 else np.full(len(V), np.nan)
    return {"I": I, "G": G}


def electron_ldos(fsyst, energy: float, sc: SC, non_orthogonal: bool = False, sites=None) -> np.ndarray:
    """Electron part of the BdG local density of states (states / eV) on each site of ``sites`` (all sites of the
    scattering region by default), at a real energy (eV); summed over the site's orbitals."""
    kwant = _kwant()
    try:
        rho = kwant.ldos(fsyst, energy, params=params_for(sc, energy, non_orthogonal))
    except Exception:                                     # a lead band edge (e.g. at +-Delta of a superconducting lead)
        e = energy + 1e-9
        rho = kwant.ldos(fsyst, e, params=params_for(sc, e, non_orthogonal))
    out = []
    want = None if sites is None else set(sites)
    off = 0
    for n, s in enumerate(fsyst.sites):
        no = s.family.norbs
        if want is None or n in want:
            out.append(float(np.sum(rho[off:off + no // 2])))
        off += no
    return np.array(out)


def site_indices(fsyst, t_axis: int, cells) -> list:
    """Indices (in fsyst.sites) of the scattering-region sites in transport cells [a, b)."""
    a, b = int(cells[0]), int(cells[1])
    return [n for n, s in enumerate(fsyst.sites) if a <= s.tag[t_axis] < b]


def normal_state(sc: SC) -> SC:
    """The same parameters with every gap set to zero (the normal state, for normalizing densities of states)."""
    zero = lambda c: dc_replace(c, delta=0.0)
    return sc.replace(regions=[Region(r.cells, zero(r.contact)) for r in sc.regions],
                      leads={k: zero(c) for k, c in sc.leads.items()})


def wire_dos(fsyst, E_meV, sc: SC, sites, non_orthogonal=False, check=None, n_normal: int = 5) -> np.ndarray:
    """The wire's normalized density of states n(E) on ``sites`` at energies E (meV): the electron BdG LDOS divided by
    the normal-state LDOS (all gaps zero, the same field), interpolated from ``n_normal`` energies."""
    E_meV = np.asarray(E_meV, float)
    A = np.empty(len(E_meV))
    for k, e in enumerate(E_meV):
        if check:
            check()
        A[k] = electron_ldos(fsyst, e * 1e-3, sc, non_orthogonal, sites).sum()
    nsc = normal_state(sc)
    Ek = np.linspace(E_meV[0], E_meV[-1], max(2, n_normal))
    AN = np.array([electron_ldos(fsyst, e * 1e-3, nsc, non_orthogonal, sites).sum() for e in Ek])
    AN = np.interp(E_meV, Ek, AN)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(AN > 0, A / AN, 0.0)


# == tier 1: Andreev bound states and supercurrent of a closed S-N-S wire ======================================
E_CHARGE = 1.602176634e-19
HBAR = 1.054571817e-34


def _with_phase(sc: SC, contact: Contact, phi: float) -> SC:
    """sc with the regions (and leads) of ``contact`` at phase ``contact.phase + phi``."""
    import dataclasses
    new = dataclasses.replace(contact, phase=contact.phase + phi)
    return sc.replace(regions=[Region(r.cells, new if r.contact is contact else r.contact) for r in sc.regions],
                      leads={k: (new if c is contact else c) for k, c in sc.leads.items()})


def josephson(fsyst_closed, sc: SC, contact: Contact, phases, T: float = 0.0, levels: int = 12, check=None) -> dict:
    """Andreev levels and supercurrent of a closed BdG wire (orthogonal models) as the phase of ``contact`` (its
    regions) is advanced by each value of ``phases`` (rad):

        I(phi) = (2e / hbar) dF / dphi,  F = -kT sum_{E_n > 0} ln(2 cosh(E_n / 2kT))

    with dE_n / dphi from the Hellmann-Feynman theorem (exact for degenerate levels in the sum). Returns
    E (eV, the ``levels`` smallest positive levels per phase), I (A) and the free energy F (eV)."""
    kT = K_B * float(T)
    dphi = 1e-4
    out_E, out_I, out_F = [], [], []
    for phi in np.atleast_1d(phases):
        if check:
            check()
        H = fsyst_closed.hamiltonian_submatrix(params={"sc": _with_phase(sc, contact, phi)})
        Hp = fsyst_closed.hamiltonian_submatrix(params={"sc": _with_phase(sc, contact, phi + dphi)})
        Hm = fsyst_closed.hamiltonian_submatrix(params={"sc": _with_phase(sc, contact, phi - dphi)})
        dH = (Hp - Hm) / (2 * dphi)
        w, v = np.linalg.eigh(H)
        dE = np.real(np.sum(v.conj() * (dH @ v), axis=0))
        pos = w > 0
        weight = np.ones(int(pos.sum())) if kT == 0 else np.tanh(w[pos] / (2 * kT))
        dF = -0.5 * np.sum(weight * dE[pos])
        out_I.append(2 * E_CHARGE / HBAR * dF * E_CHARGE)
        if kT == 0:
            out_F.append(-0.5 * np.sum(w[pos]))
        else:
            out_F.append(-kT * np.sum(np.log(2 * np.cosh(w[pos] / (2 * kT)))))
        out_E.append(np.sort(w[pos])[:levels])
    return {"E": np.array(out_E), "I": np.array(out_I), "F": np.array(out_F)}
