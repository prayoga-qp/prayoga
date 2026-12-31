# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Lead self-energies computed once and reused (Phase 1 of NEGF Transport).

The leads of a device never change while the scattering region does (gates, bias, the self-consistent
potential): their self-energy Sigma(E) depends only on the energy and, for a lead held at a bias potential U,
on E - U. ``with_cached_leads`` returns a copy of a finalised device whose leads are self-energy leads that
look Sigma up in a cache, computing it from the real lead (Kwant's mode solver) the first time an energy is
asked for. Kwant's ``greens_function`` then works on the copy as usual; ``smatrix`` and ``wave_function``
need the real leads (they use the lead modes), so keep the original system for those.

A lead at potential U: its Hamiltonian is H + U (orthogonal models) or H + U S (non-orthogonal: the
potential multiplies the overlap), so Sigma_U(E) = Sigma_0(E - U), with E_S = E - U for non-orthogonal fits.
"""
from __future__ import annotations

import copy

import numpy as np

from .model import SKModel

ENERGY_DECIMALS = 12           # energies equal to 1e-12 eV share a cache entry


class CachedLead:
    """A self-energy lead: Sigma(E) of ``lead`` at E - shift, cached by energy."""

    def __init__(self, lead, model: SKModel, shift: float = 0.0, cache: dict | None = None):
        self.lead = lead
        self.model = model
        self.shift = float(shift)
        self.cache = {} if cache is None else cache          # shared by copies with other shifts
        self.computed = 0                                      # how many Sigma(E) this lead really computed

    def _entry(self, energy: float):
        key = round(float(energy), ENERGY_DECIMALS)
        hit = self.cache.get(key)
        if hit is None:
            params = {"E_S": key} if self.model.non_orthogonal else {}
            prop, stab = self.lead.modes(key, params=params)
            hit = (np.asarray(stab.selfenergy()), int(prop.velocities.size // 2))
            self.cache[key] = hit
            self.computed += 1
        return hit

    def selfenergy(self, energy, args=(), *, params=None):
        return self._entry(float(energy) - self.shift)[0]

    def channels(self, energy) -> int:
        """Open channels of the lead at ``energy`` (taking its shift into account)."""
        return self._entry(float(energy) - self.shift)[1]


class LeadCache:
    """The cached leads of one finalised device; ``system(shifts)`` gives a solver-ready copy."""

    def __init__(self, fsyst, model: SKModel):
        self.fsyst = fsyst
        self.model = model
        self.caches = [dict() for _ in fsyst.leads]

    def system(self, shifts=None):
        """A copy of the device whose lead i is held at potential shifts[i] (eV; default all 0)."""
        shifts = list(shifts) if shifts is not None else [0.0] * len(self.fsyst.leads)
        if len(shifts) != len(self.fsyst.leads):
            raise ValueError(f"{len(shifts)} lead shifts for {len(self.fsyst.leads)} leads")
        out = copy.copy(self.fsyst)
        out.leads = [CachedLead(lead, self.model, u, cache)
                     for lead, u, cache in zip(self.fsyst.leads, shifts, self.caches)]
        return out

    @property
    def entries(self) -> int:
        return sum(len(c) for c in self.caches)


def with_cached_leads(fsyst, model: SKModel, shifts=None):
    """Shortcut: LeadCache(fsyst, model).system(shifts)."""
    return LeadCache(fsyst, model).system(shifts)
