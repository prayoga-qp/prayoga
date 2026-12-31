# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Kwant systems from an SKModel: the periodic bulk, finite devices and their leads.

Every site of the model's cell is one Kwant sublattice (``norbs`` = its orbitals with spin), and every bond
template of the model (``SKModel.bonds``) becomes a hopping between lattice translates. So any piece of the
crystal cut out of the model's lattice carries exactly the fitted Hamiltonian.

Value functions
---------------
* No options: on-site and hopping values are constant matrices (fastest).
* ``potential=True``: the on-site value is ``H_ii + V(site) * 1``, with ``V`` passed as a Kwant parameter,
  ``params={"V": f}`` where ``f(site) -> float`` (eV). The self-consistent loop changes only ``V``.
* Non-orthogonal models (``model.non_orthogonal``): the solver needs E S - H. Every hopping is H_ij - E S_ij
  with the energy passed as the parameter ``E_S``: ``params={"E_S": energy}`` at every energy (on-site overlaps
  are 1, so on-site values are unchanged). That is all Kwant's scattering matrix needs; the density, LDOS and
  self-consistent potential read H and S back from the system (rgf.py) - Kwant itself is not patched.

Fields (phase M2b; ``device(..., field=Field(...))``)
------------------------------------------------------
* A magnetic field B (tesla) enters the hoppings - in the scattering region and in the leads - as the Peierls
  phase of an electron (charge -e): t_ab -> t_ab exp(-i (e/ħ) ∫ A·dl) along the straight line from the centre of
  orbital b to the centre of orbital a (orbital centres: Wannier functions keep theirs). The gauge depends only on
  the coordinates across the transport direction u, so the leads stay periodic:
      A(r) = (B·u)/2 u × r⊥ + ((u × B⊥)·r⊥) u,   r⊥ = (r - origin) without its component along u,
  whose curl is B. Overlaps of non-orthogonal models take the same phases. The spin and orbital Zeeman terms
  are model-level (prayoga_tb.apply, ``zeeman``); jobs.py adds them when a field asks for them.
* A uniform electric field E (V/Å) across the transport direction adds e E·(r - origin) (eV) to the on-site
  energy of every orbital (at its centre), in the device and in the leads. A component along u is refused: the
  leads would not be periodic (a voltage along the device is the bias of an I-V calculation).
The field is fixed when the system is built (a field sweep builds one system per field value).
"""
from __future__ import annotations

import numpy as np

from .model import SKModel


E_OVER_HBAR = 1.519267447e-5      # e/ħ in 1/(T Å²): the flux quantum h/e is 2π / (e/ħ) = 4.135667e5 T Å²


class Field:
    """A uniform magnetic field ``B`` (tesla) and electric field ``E`` (V/Å) on a device whose leads run along
    the unit vector ``u``, with the gauge and potential measured from ``origin`` (Å). See the module docstring."""

    def __init__(self, B=(0, 0, 0), E=(0, 0, 0), u=(1, 0, 0), origin=(0, 0, 0), peierls: bool = True):
        self.B = np.asarray(B, dtype=float).reshape(3)
        self.E = np.asarray(E, dtype=float).reshape(3)
        self.u = np.asarray(u, dtype=float).reshape(3)
        self.u = self.u / np.linalg.norm(self.u)
        self.origin = np.asarray(origin, dtype=float).reshape(3)
        self.peierls = bool(peierls)
        if abs(self.E @ self.u) > 1e-12 * max(1.0, np.linalg.norm(self.E)):
            raise ValueError("The electric field must be across the transport direction (a component along the "
                             "device is a bias: use an I-V calculation).")
        b_par = self.B @ self.u
        self._c1 = 0.5 * b_par                                   # A = c1 u x r_perp + ((u x B_perp) . r_perp) u
        self._w = np.cross(self.u, self.B - b_par * self.u)

    @property
    def magnetic(self) -> bool:
        return self.peierls and bool(np.any(self.B))

    @property
    def electric(self) -> bool:
        return bool(np.any(self.E))

    def _perp(self, r):
        d = np.asarray(r, float) - self.origin
        return d - np.multiply.outer(d @ self.u, self.u)

    def vector_potential(self, r) -> np.ndarray:
        """A(r) in T·Å (rows for several points)."""
        rp = self._perp(r)
        return self._c1 * np.cross(self.u, rp) + np.multiply.outer(rp @ self._w, self.u)

    def phases(self, ra, rb) -> np.ndarray:
        """exp(-i e/ħ ∫_b^a A·dl) for every pair of points ra (n, 3) and rb (m, 3): an (n, m) matrix. A is linear,
        so the straight-line integral is A(midpoint)·(ra - rb)."""
        ra, rb = np.atleast_2d(ra), np.atleast_2d(rb)
        mid = 0.5 * (ra[:, None, :] + rb[None, :, :])
        d = ra[:, None, :] - rb[None, :, :]
        return np.exp(-1j * E_OVER_HBAR * np.einsum("nmk,nmk->nm", self.vector_potential(mid), d))

    def potential(self, r) -> np.ndarray:
        """The electron's potential energy e E·(r - origin) in eV at the points r."""
        return (np.asarray(r, float) - self.origin) @ self.E


def _kwant():
    try:
        import kwant
    except ImportError as exc:                                  # pragma: no cover - depends on the install
        raise ImportError("NEGF Transport needs Kwant: pip install \"prayoga-core[negf]\"") from exc
    return kwant


def make_lattice(model: SKModel):
    """A Kwant polyatomic lattice with one sublattice per site of the model's cell."""
    kwant = _kwant()
    names = [f"{sp}{i}" for i, sp in enumerate(model.species)]
    return kwant.lattice.general(model.lattice, model.cart_coords, name=names,
                                 norbs=[model.norbs(i) for i in range(model.n_sites)])


class _Values:
    """On-site / hopping values of a model, constant or as Kwant value functions (see module docstring)."""

    def __init__(self, model: SKModel, potential: bool, field: Field | None = None):
        self.model = model
        self.potential = potential
        self.energy_param = model.non_orthogonal
        self.field = field if field is not None and (field.magnetic or field.electric) else None
        self._hop_cache = {}
        self._offsets = {}

    def offsets(self, i: int) -> np.ndarray:
        """Orbital centres of site i relative to the site (zero for SK models)."""
        if i not in self._offsets:
            c = getattr(self.model, "orbital_centres", None)
            self._offsets[i] = (np.asarray(c(i), float) - self.model.cart_coords[i]) if c is not None else \
                np.zeros((self.model.norbs(i), 3))
        return self._offsets[i]

    def onsite(self, i: int):
        H = self.model.onsite(i)
        f = self.field if self.field is not None and self.field.electric else None
        if not self.potential and f is None:
            return H
        eye = np.eye(H.shape[0])
        if f is None:
            def value(site, V):
                return H + V(site) * eye
            return value
        off = self.offsets(i)

        def field_onsite(site):
            return H + np.diag(f.potential(np.asarray(site.pos) + off))
        if not self.potential:
            return field_onsite

        def value_v(site, V):
            return field_onsite(site) + V(site) * eye
        return value_v

    def hopping(self, i: int, j: int, d_vec):
        key = (i, j, tuple(np.round(d_vec, 8)))
        if key not in self._hop_cache:
            H = self.model.hopping(i, j, d_vec)
            S = self.model.hopping(i, j, d_vec, overlap=True) if self.energy_param else None
            if self.field is not None and self.field.magnetic:
                self._hop_cache[key] = _peierls_hopping(H, S, self.field, self.offsets(i), self.offsets(j))
            elif self.energy_param:
                self._hop_cache[key] = _energy_hopping(H, S)
            else:
                self._hop_cache[key] = H
        return self._hop_cache[key]


def _peierls_hopping(H, S, field: Field, off_i, off_j):
    """Hopping value with the Peierls phases of ``field`` between the orbital centres (and - E_S S with the same
    phases for non-orthogonal models)."""
    if S is None:
        def value(site1, site2):
            return H * field.phases(np.asarray(site1.pos) + off_i, np.asarray(site2.pos) + off_j)
        return value

    def value_s(site1, site2, E_S):
        P = field.phases(np.asarray(site1.pos) + off_i, np.asarray(site2.pos) + off_j)
        return (H - E_S * S) * P
    return value_s


def _energy_hopping(H, S):
    """Hopping value H - E_S * S (Kwant value functions may not take default arguments, so a closure)."""
    def value(site1, site2, E_S):
        return H - E_S * S
    return value


def _fill(builder, lat, model: SKModel, values: _Values, sites):
    """Add ``sites`` (Kwant sites of ``lat``) with their on-site values, then every bond between present sites."""
    subs = lat.sublattices
    index = {sub: n for n, sub in enumerate(subs)}
    sites = list(sites)
    for s in sites:
        builder[s] = values.onsite(index[s.family])
    by_site = {}
    for b in model.bonds:
        by_site.setdefault(b["i"], []).append(b)
    for s in sites:
        i = index[s.family]
        for b in by_site.get(i, ()):
            target = subs[b["j"]](*(np.array(s.tag) + np.array(b["R"])))
            if target not in builder:
                continue
            if (s, target) in builder or (target, s) in builder:
                continue
            # Kwant: builder[a, b] = <a|H|b>; our hopping block is <i|H|j at r_i + d>
            builder[s, target] = values.hopping(i, b["j"], b["d_vec"])
    return builder


def bulk_builder(model: SKModel, periodic=(0, 1, 2), potential=False):
    """The infinite crystal: a Builder with the translational symmetry of the given lattice vectors."""
    kwant = _kwant()
    lat = make_lattice(model)
    sym = kwant.TranslationalSymmetry(*[model.lattice[a] for a in periodic])
    syst = kwant.Builder(sym)
    values = _Values(model, potential)
    sites = [sub(0, 0, 0) for sub in lat.sublattices]
    for s, sub in zip(sites, lat.sublattices):
        syst[s] = values.onsite(lat.sublattices.index(sub))
    index = {sub: n for n, sub in enumerate(lat.sublattices)}
    for b in model.bonds:
        a = lat.sublattices[b["i"]](0, 0, 0)
        t = lat.sublattices[b["j"]](*b["R"])
        if (a, t) in syst or (t, a) in syst:
            continue
        syst[a, t] = values.hopping(b["i"], b["j"], b["d_vec"])
    return syst, lat


def bulk_bands(model: SKModel, k_cart, periodic=(0, 1, 2)):
    """Eigenvalues of the bulk Kwant system (through kwant.wraparound) at Cartesian k-points (1/Å).
    For non-orthogonal models the generalised problem H c = E S c is solved with S from a second system."""
    kwant = _kwant()
    import scipy.linalg as sla
    k_cart = np.atleast_2d(np.asarray(k_cart, dtype=float))
    syst, _ = bulk_builder(model, periodic)
    names = ["k_x", "k_y", "k_z"][:len(periodic)]
    if model.non_orthogonal:
        fh = kwant.wraparound.wraparound(syst).finalized()
        out = []
        for k in k_cart:
            ph = {n: float(k @ model.lattice[a]) for n, a in zip(names, periodic)}
            H = fh.hamiltonian_submatrix(params={**ph, "E_S": 0.0})
            Hp = fh.hamiltonian_submatrix(params={**ph, "E_S": 1.0})
            S = np.eye(H.shape[0]) + (H - Hp)          # H(E_S=0) - H(E_S=1) = S_hop
            out.append(sla.eigh(H, S, eigvals_only=True))
        return np.array(out)
    fsyst = kwant.wraparound.wraparound(syst).finalized()
    out = []
    for k in k_cart:
        ph = {n: float(k @ model.lattice[a]) for n, a in zip(names, periodic)}
        out.append(np.linalg.eigvalsh(fsyst.hamiltonian_submatrix(params=ph)))
    return np.array(out)


def frac_of(model: SKModel, pos) -> np.ndarray:
    return np.asarray(pos, float) @ np.linalg.inv(model.lattice)


def collinear_spin(model) -> bool:
    """True when spin along z is conserved: a spinful model without spin-orbit coupling, and without a field
    (prayoga_tb modifiers) that turns spins away from z (the model's ``conserves_sz``)."""
    return bool(model.spinful and getattr(model, "conserves_sz", not model.soc))


def spin_conservation_law(model: SKModel):
    """Kwant conservation law for the spin of a collinear model (magnetism without spin-orbit coupling), or None.

    With spin doubling every site has its spin-up orbitals first, then its spin-down ones; the law is +1 on
    up and -1 on down. Kwant orders the blocks by eigenvalue, so block 0 is spin down and block 1 spin up
    (SPIN_BLOCK). With spin-orbit coupling (or a field not along z) spin is not conserved and there is no law."""
    if not collinear_spin(model):
        return None
    laws = {}

    def law(site):
        n = site.family.norbs // 2
        if n not in laws:
            laws[n] = np.diag([1.0] * n + [-1.0] * n)
        return laws[n]
    return law


SPIN_BLOCK = {"down": 0, "up": 1}


def device(model: SKModel, transport_axis: int, length: int, cells: dict, lead_cells: int = 1,
           potential: bool = False, leads=("left", "right"), conserve_spin=None, field=None):
    """A two-terminal device cut from the crystal: ``length`` cells along ``transport_axis`` for the scattering
    region, ``cells = {axis: n}`` cells along each other axis (1 for a vacuum direction), and semi-infinite
    leads of the same cross-section on both ends. Returns (builder, lattice); finalize it to compute.

    ``field``: a Field, or a dict {"B": [Bx, By, Bz] (T), "E": [Ex, Ey, Ez] (V/Å), "peierls": True} whose
    transport direction and origin (the centre of the scattering region) are filled in here; module docstring.

    Edges follow the model's cell: choose the cell with ``model.supercell(...)`` (zigzag or armchair ribbons,
    slabs) before cutting.

    ``potential=True`` adds V(site) (a Kwant parameter) in the scattering region; the leads never take V, so
    their self-energies do not change when the potential does (a lead's own bias is an energy shift, see
    leads.py). ``conserve_spin``: None = spin-resolved blocks whenever the model is collinear-magnetic
    (spin_conservation_law); False = never."""
    kwant = _kwant()
    reach = int(model.reach[int(transport_axis)]) if hasattr(model, "reach") else 1
    if reach > max(1, int(lead_cells)):
        raise ValueError(f"The model's hoppings reach {reach} cells along the transport direction: the lead unit "
                         f"must be at least {reach} cells (lead_cells).")
    lat = make_lattice(model)
    law = spin_conservation_law(model) if conserve_spin is not False else None
    t = int(transport_axis)
    ranges = {a: range(int(cells.get(a, 1))) for a in range(3) if a != t}
    ranges[t] = range(int(length))
    tags = [(n0, n1, n2) for n0 in ranges[0] for n1 in ranges[1] for n2 in ranges[2]]
    sites = [sub(*tag) for tag in tags for sub in lat.sublattices]
    if field is not None and not isinstance(field, Field):
        f = dict(field)
        origin = np.mean([s.pos for s in sites], axis=0)
        field = Field(B=f.get("B", (0, 0, 0)), E=f.get("E", (0, 0, 0)), u=model.lattice[t], origin=origin,
                      peierls=f.get("peierls", True))
    values = _Values(model, potential, field)
    lead_values = _Values(model, False, field)
    syst = kwant.Builder(conservation_law=law)
    _fill(syst, lat, model, values, sites)

    span = max(1, int(lead_cells))
    for side in leads:
        sign = -1 if side == "left" else 1
        vec = sign * span * model.lattice[t]
        lead = kwant.Builder(kwant.TranslationalSymmetry(vec), conservation_law=law)
        lranges = dict(ranges)
        lranges[t] = range(span)
        ltags = [(n0, n1, n2) for n0 in lranges[0] for n1 in lranges[1] for n2 in lranges[2]]
        _fill_lead(lead, lat, model, lead_values, [sub(*tag) for tag in ltags for sub in lat.sublattices])
        syst.attach_lead(lead)
    if potential:
        # attach_lead adds lead cells to the scattering region when the lead period is longer than one cell:
        # they are part of the device, so they take V(site) too
        own = set(sites)
        subs = lat.sublattices
        for s in list(syst.sites()):
            if s not in own:
                syst[s] = values.onsite(subs.index(s.family))
    return syst, lat


def _fill_lead(lead, lat, model, values, sites):
    """Like _fill, for a Builder with translational symmetry: hoppings to translated cells are kept because
    ``target in lead`` is evaluated modulo the symmetry."""
    return _fill(lead, lat, model, values, sites)
