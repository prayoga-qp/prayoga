# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Self-consistent NEGF-Poisson for a two-terminal device (Phase 2).

The loop looks for the electron potential energy U (eV, per site) at which the electrons' charge and the
electrostatics agree:

    n[U]   = density of the device with H + U, leads at mu_L = mu + V/2 and mu_R = mu - V/2      (density.py)
    q      = -(n[U] - n0) + doping            charge per site (e); n0 = the flat-band, zero-bias density
    phi    = Poisson(q; lead planes at -V/2 and +V/2 volts, gates at their voltages)              (poisson.py)
    U_out  = -phi at the sites

and mixes U_in with U_out (Anderson mixing) until max |U_out - U_in| < tol. The leads are metallic and neutral:
a lead at electrochemical potential mu + u has its bands shifted by u (Sigma_u(E) = Sigma_0(E - u)), and its
plane in the Poisson box is at electrostatic potential -u.

Electrostatics are described in the device frame (poisson.py): x along transport from the first atom, y across,
z normal; gates and dielectrics are boxes there, or planes given by ``side``/``distance`` (``gate_boxes``).
"""
from __future__ import annotations

import time

import numpy as np

from .density import KB_EV, density
from .model import SKModel
from .observables import Cancelled  # noqa: F401 - raised when cancelled() says so
from .poisson import PoissonGrid, device_frame
from .rgf import BlockDevice

ES_DEFAULTS = {
    "temperature_K": 300.0, "mu": 0.0, "grid": 1.0, "vacuum": 8.0, "eps_r": 1.0,
    "gates": [], "dielectrics": [], "doping": 0.0,
    "tol_meV": 1.0, "max_iter": 60, "mixing": 0.3, "history": 6, "max_step_eV": 0.5,
    "dE": 0.002, "contour": {"n_arc": 40, "n_line": 40},
    "max_grid_points": None,              # set by the server from the plan
    "poisson": True,                      # false: no electrostatics (e.g. Hubbard U alone)
    "hubbard": None,                      # mean-field Hubbard U (hubbard.py): {"U": eV or {element: eV}, ...}
}
SIDES = {"below": (2, -1), "above": (2, +1), "y-": (1, -1), "y+": (1, +1)}


def merged_es(es: dict | None) -> dict:
    out = {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v) for k, v in ES_DEFAULTS.items()}
    for k, v in (es or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


def validate_es(es: dict) -> list:
    errs = []
    if not float(es["temperature_K"]) >= 1.0:
        errs.append("electrostatics: temperature_K must be at least 1 K")
    if not 0.2 <= float(es["grid"]) <= 5.0:
        errs.append("electrostatics: grid spacing between 0.2 and 5 A")
    if not float(es["eps_r"]) >= 1.0:
        errs.append("electrostatics: eps_r >= 1")
    if not 0 < float(es["mixing"]) <= 1:
        errs.append("electrostatics: mixing in (0, 1]")
    if not 1 <= int(es["max_iter"]) <= 500:
        errs.append("electrostatics: max_iter between 1 and 500")
    if not float(es["tol_meV"]) > 0:
        errs.append("electrostatics: tol_meV > 0")
    for i, g in enumerate(es.get("gates") or []):
        if "box" not in g and g.get("side") not in SIDES:
            errs.append(f"gate {i + 1}: give a box or a side ({', '.join(SIDES)})")
        if not isinstance(g.get("voltage", 0.0), (int, float)):
            errs.append(f"gate {i + 1}: voltage must be a number")
        if "side" in g and not float(g.get("distance", 0)) > 0:
            errs.append(f"gate {i + 1}: distance from the device must be > 0 A")
    if es.get("hubbard"):
        from .hubbard import merged_hubbard, validate_hubbard
        errs += validate_hubbard(merged_hubbard(es["hubbard"]))
    for i, d in enumerate(es.get("dielectrics") or []):
        if "box" not in d or not float(d.get("eps_r", 0)) >= 1:
            errs.append(f"dielectric {i + 1}: needs a box and eps_r >= 1")
    return errs


def gate_boxes(es: dict, extent):
    """Gates and dielectrics as boxes in the device frame. ``extent`` = (min xyz, max xyz) of the atoms.
    A plane gate {"side": "below", "distance": d, "thickness": t, "x": [a, b], "y": [a, b], "eps_r": e} sits
    at distance d from the outermost atoms on that side (x, y: its extent; default the whole grid); with eps_r
    the layer between gate and device is that dielectric (across the whole grid, like a substrate oxide)."""
    lo, hi = np.asarray(extent[0], float), np.asarray(extent[1], float)
    h = float(es["grid"])
    gates, diel = [], [dict(d) for d in es.get("dielectrics") or []]
    for g in es.get("gates") or []:
        if "box" in g:
            gates.append({"name": g.get("name", ""), "voltage": float(g.get("voltage", 0.0)), "box": g["box"]})
            continue
        ax, sgn = SIDES[g["side"]]
        dist, thick = float(g["distance"]), max(float(g.get("thickness", h)), h)
        box = {}
        for k in ("x", "y"):
            if k in g and "xyz".index(k) != ax:
                box[k] = [float(g[k][0]), float(g[k][1])]
        name = "xyz"[ax]
        if sgn < 0:
            box[name] = [lo[ax] - dist - thick, lo[ax] - dist]
            fill = [lo[ax] - dist, lo[ax] - h / 2]
        else:
            box[name] = [hi[ax] + dist, hi[ax] + dist + thick]
            fill = [hi[ax] + h / 2, hi[ax] + dist]
        gates.append({"name": g.get("name", g["side"]), "voltage": float(g.get("voltage", 0.0)), "box": box})
        if g.get("eps_r"):                                 # the layer between gate and device, under the whole device
            dbox = {name: fill}
            diel.append({"box": dbox, "eps_r": float(g["eps_r"])})
    return gates, diel


class Anderson:
    """Anderson (Pulay) mixing of x with residual F(x) = g(x) - x."""

    def __init__(self, beta=0.3, history=6, max_step=0.5):
        self.beta, self.m, self.max_step = float(beta), int(history), float(max_step)
        self.x, self.f = [], []

    def step(self, x, f):
        self.x.append(x.copy())
        self.f.append(f.copy())
        self.x, self.f = self.x[-(self.m + 1):], self.f[-(self.m + 1):]
        new = x + self.beta * f
        if len(self.x) > 1:
            dX = np.array([self.x[i + 1] - self.x[i] for i in range(len(self.x) - 1)]).T
            dF = np.array([self.f[i + 1] - self.f[i] for i in range(len(self.f) - 1)]).T
            try:
                gamma, *_ = np.linalg.lstsq(dF, f, rcond=1e-10)
                new = x + self.beta * f - (dX + self.beta * dF) @ gamma
            except np.linalg.LinAlgError:
                pass
        step = new - x
        big = np.abs(step).max()
        if big > self.max_step:
            step *= self.max_step / big
        return x + step


class SelfConsistent:
    """One device with its electrostatics (and, optionally, mean-field Hubbard U); ``solve`` finds the
    self-consistent potential at a bias.

    model: the SK model already cut to the device cell (``jobs.device_model``); device: {"transport_axis",
    "length", "cells", "lead_cells"}; es: the electrostatics settings (ES_DEFAULTS), with "hubbard": {"U": eV or
    {element: eV}, "seed", "lead_magnetism", "k_points"} for magnetism (hubbard.py) and "poisson": false to switch
    the electrostatics off (Hubbard alone)."""

    def __init__(self, model: SKModel, device: dict, es: dict | None = None, log=None):
        from .hubbard import OrbitalSpins, hubbard_active, lead_mean_field, merged_hubbard
        from .system import device as make_device
        self.log = log or (lambda *a: None)
        self.model = model
        self.es = merged_es(es)
        errs = validate_es(self.es)
        if errs:
            raise ValueError("; ".join(errs))
        self.t = int(device.get("transport_axis", 0))
        self.lead_cells = max(1, int(device.get("lead_cells", 1)))
        builder, _ = make_device(model, self.t, int(device["length"]), {int(k): int(v) for k, v in
                                 (device.get("cells") or {}).items()}, self.lead_cells,
                                 potential=True, conserve_spin=False, field=device.get("field"))
        self.fsyst = builder.finalized()
        self.non_orthogonal = bool(model.non_orthogonal)
        self.dev = BlockDevice(self.fsyst, self.t, non_orthogonal=self.non_orthogonal)
        self.kT = KB_EV * float(self.es["temperature_K"])
        self.mu = float(self.es["mu"])
        self.deg = 1 if model.spinful else 2
        self.poisson = bool(self.es.get("poisson", True))
        R = device_frame(model.lattice, self.t)
        P = self.dev.positions @ R.T
        self.origin = P.min(axis=0)
        self.frame_positions = P - self.origin
        ext = (self.frame_positions.min(axis=0), self.frame_positions.max(axis=0))
        self.extent = ext
        period = float(np.linalg.norm(model.lattice[self.t])) * self.lead_cells
        self.x_ends = (-period / 2, ext[1][0] + period / 2)
        self.gates, self.dielectrics = gate_boxes(self.es, ext)
        self.grid = PoissonGrid(self.frame_positions, self.x_ends, spacing=float(self.es["grid"]),
                                vacuum=float(self.es["vacuum"]), eps_r=float(self.es["eps_r"]),
                                dielectrics=self.dielectrics, gates=self.gates,
                                max_points=self.es.get("max_grid_points"))
        self.n_sites = len(self.fsyst.sites)
        self.doping = np.full(self.n_sites, float(self.es["doping"]))
        t0 = time.time()
        # -- spin channels and the Hubbard term ----------------------------------------------------------------
        self.hub = merged_hubbard(self.es.get("hubbard"))
        self.magnetic = hubbard_active(self.es.get("hubbard"))
        if self.magnetic and (model.soc or (model.spinful and not getattr(model, "conserves_sz", True))):
            raise NotImplementedError("Mean-field Hubbard U needs a collinear model (no spin-orbit coupling, no "
                                      "field away from z).")
        if self.magnetic:
            self.spins = OrbitalSpins(model, list(self.fsyst.sites), self.hub["U"])
            self.channels = self.spins.channels
        else:
            self.spins = None
            self.channels = [("all", self.deg)]
        nch = len(self.channels)
        self.lead_W = [None] * len(self.dev.leads)
        self.lead_states = []
        zeroW = np.zeros((nch, self.dev.n_orbs))
        self.n0_orb = self.channel_density(np.zeros(self.n_sites), zeroW, 0.0, lead_W=[None] * len(self.dev.leads))
        self.n0 = self.sites_total(self.n0_orb)
        self.W0 = zeroW
        if self.magnetic:
            dkeys = self._keys(list(self.fsyst.sites))
            if self.hub["lead_magnetism"]:
                for L in self.dev.leads:
                    lsites = list(L.kwant_lead.sites)[:L.kwant_lead.cell_size]
                    lspins = OrbitalSpins(model, lsites, self.hub["U"])
                    st = lead_mean_field(L, lspins, self.mu, self.kT, int(self.hub["k_points"]), self.hub["seed"],
                                         float(self.hub["seed_moment"]), self._keys(lsites), log=self.log)
                    self.lead_states.append(st)
                    self.lead_W.append(None)
                self.lead_W = [st["W"] for st in self.lead_states]
                # the device starts from the leads' state, cell by cell
                lkeys = self._keys(list(self.dev.leads[0].kwant_lead.sites)[:self.dev.leads[0].kwant_lead.cell_size])
                where = {k: i for i, k in enumerate(lkeys)}
                W0 = self.lead_states[0]["W"]
                self.W0 = np.array([[W0[c][where[k]] if k in where else 0.0 for k in dkeys] for c in range(nch)])
            else:
                n_seed = self.spins.seed(self.n0_orb, self.hub["seed"], float(self.hub["seed_moment"]), dkeys)
                self.W0 = self.spins.potential(n_seed, self.n0_orb)
        self.log(f"[SCF] {self.n_sites} sites, {self.dev.n_orbs} orbitals in {len(self.dev.blocks)} blocks; "
                 f"Poisson grid {self.grid.shape}{' (off)' if not self.poisson else ''}; "
                 f"{'Hubbard U on, ' if self.magnetic else ''}reference in {time.time() - t0:.1f} s")

    # -- helpers ------------------------------------------------------------------------------------------------
    def _keys(self, sites):
        """Orbital keys that are the same for a device orbital and the lead-cell orbital it repeats."""
        t, p = self.t, self.lead_cells
        keys = []
        for s in sites:
            tag = tuple(int(x) for x in s.tag)
            base = (s.family.name,) + tuple(tag[a] for a in range(3) if a != t) + (tag[t] % p,)
            keys += [base + (o,) for o in range(s.family.norbs)]
        return keys

    def sites_total(self, n_ch):
        """Electrons per site from occupations per channel per orbital."""
        tot = sum(w * n for (_, w), n in zip(self.channels, n_ch))
        return self.dev.orb_to_site(tot)

    def channel_density(self, U_site, W, bias, cancelled=None, lead_W=None):
        """Occupation per orbital for every spin channel (array (channels, orbitals))."""
        mus = [self.mu + bias / 2, self.mu - bias / 2]
        shifts = [bias / 2, -bias / 2]
        lead_W = self.lead_W if lead_W is None else lead_W
        U_orb = self.dev.site_to_orb(U_site)
        out = []
        for c, (tag, _) in enumerate(self.channels):
            onsite = [None if lw is None else lw[c] for lw in lead_W]
            has = any(o is not None for o in onsite)
            out.append(density(self.dev, mus, self.kT, U_orb + W[c], shifts, dE=float(self.es["dE"]),
                               cancelled=cancelled, lead_onsite=onsite if has else None, tag=tag if has else None,
                               **self.es["contour"]))
        return np.array(out)

    def site_density(self, U_site, bias, cancelled=None):
        """Electrons per site (both spins) at potential U and bias, without Hubbard terms."""
        return self.sites_total(self.channel_density(U_site, np.zeros_like(self.W0), bias, cancelled))

    # -- the loop -----------------------------------------------------------------------------------------------
    def solve(self, bias: float = 0.0, gate_voltages=None, U0=None, W0=None, progress=None, cancelled=None):
        """The self-consistent state at ``bias`` (V; mu_L - mu_R = bias). Returns a dict with U (electrostatic
        potential energy per site, eV), dn (electrons per site relative to flat band), W (Hubbard potential per
        channel and orbital) and moments (muB per site) when magnetic, phi on the grid, history, converged."""
        es = self.es
        tol = float(es["tol_meV"]) * 1e-3
        ns, nch, no = self.n_sites, len(self.channels), self.dev.n_orbs
        U = np.zeros(ns) if U0 is None else np.array(U0, dtype=float)
        W = (np.array(self.W0) if W0 is None else np.array(W0, dtype=float)) if self.magnetic else np.zeros((nch, no))
        mixer = Anderson(es["mixing"], es["history"], es["max_step_eV"])
        hist = []
        t0 = time.time()
        converged = False
        phi = None
        dn = np.zeros(ns)
        n_ch = self.n0_orb
        for it in range(1, int(es["max_iter"]) + 1):
            if cancelled is not None and cancelled():
                raise Cancelled("Stopped by the user")
            n_ch = self.channel_density(U, W, bias, cancelled=cancelled)
            dn = self.sites_total(n_ch) - self.n0
            if self.poisson:
                phi = self.grid.solve(-dn + self.doping, -bias / 2, bias / 2, gate_voltages)
                U_out = -self.grid.at_sites(phi)
            else:
                U_out = np.zeros(ns)
            F_U = U_out - U
            F_W = (self.spins.potential(n_ch, self.n0_orb) - W) if self.magnetic else np.zeros((nch, no))
            err = float(max(np.abs(F_U).max(), np.abs(F_W).max()))
            row = {"iteration": it, "max_dU_meV": round(err * 1e3, 4), "charge_e": round(float(-dn.sum()), 6),
                   "seconds": round(time.time() - t0, 2)}
            if self.magnetic:
                row["max_moment"] = round(float(np.abs(self.spins.moments(n_ch)).max()), 6)
            hist.append(row)
            self.log(f"[SCF] bias {bias:+.3f} V  it {it:3d}  max|dU| = {err * 1e3:9.3f} meV  "
                     f"induced charge {-dn.sum():+.4f} e" + (f"  max|m| {row['max_moment']:.4f}" if self.magnetic else ""))
            if progress is not None:
                progress(it, err)
            if err < tol:
                U, W = U_out, W + F_W
                converged = True
                break
            x = mixer.step(np.concatenate([U, W.ravel()]), np.concatenate([F_U, F_W.ravel()]))
            U, W = x[:ns], x[ns:].reshape(nch, no)
        out = {"bias": float(bias), "U": U, "dn": dn, "phi": phi, "history": hist, "converged": converged,
               "iterations": len(hist), "seconds": round(time.time() - t0, 2), "W": W, "n_channels": n_ch}
        if self.magnetic:
            out["moments"] = self.dev.orb_to_site(self.spins.moments(n_ch))
        return out

    def channel_transmission(self, r, E, bias=0.0):
        """T(E) per spin channel through the self-consistent state ``r`` (Caroli on the RGF device; equals
        Kwant's T where Kwant applies)."""
        U_orb = self.dev.site_to_orb(r["U"])
        shifts = [bias / 2, -bias / 2]
        out = []
        for c, (tag, _) in enumerate(self.channels):
            onsite = [None if lw is None else lw[c] for lw in self.lead_W]
            has = any(o is not None for o in onsite)
            out.append(np.array([self.dev.transmission(e, U_orb + r["W"][c], shifts,
                                                       lead_onsite=onsite if has else None, tag=tag if has else None)
                                 for e in np.atleast_1d(E)]))
        return out

    def potential_function(self, U):
        """V(site) for Kwant (the device built with potential=True; orthogonal fits - for a non-orthogonal fit the
        potential also enters the hoppings, so use channel_transmission)."""
        ids = self.fsyst.id_by_site
        U = np.asarray(U, dtype=float)
        return lambda site: float(U[ids[site]])
