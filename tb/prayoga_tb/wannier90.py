# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Tight-binding models from Wannier90 files: the common model (``TBModel``, kind "wannier") of a Wannier90
Hamiltonian - read by NEGF Transport, Properties and the Wannier sub-module of Tight Binding (``prayoga_wannier``).

Input files (the texts, as uploaded):

* ``seedname_hr.dat``      H_mn(R) = <m, 0 | H | n, R> with the Wigner-Seitz degeneracies (required); for a
                           collinear spin-polarised run, one file per spin (up, down);
* ``seedname.wout``        lattice vectors, atoms and the final Wannier centres - or, instead,
  ``seedname.win`` + ``seedname_centres.xyz`` (lattice and atoms from .win, centres from the .xyz);
* ``seedname_wsvec.dat``   optional (use_ws_distance): each H_mn(R) is spread over the shortest images R + s.

Spin:

* ``none``       spin-degenerate Wannier functions (one hr.dat);
* ``collinear``  two spin channels from two runs (hr.dat up and down, same projections): a spin-doubled
                 collinear model, magnetic when the channels differ (spin-resolved transmission works);
* ``spinor``     spinor Wannier functions (spinors = .true., spin-orbit coupling): one hr.dat with both spins;
                 the order of up/down partners is "interleaved" (1up 1dn 2up ...) or "blocks" (all up, then all
                 down) - ``auto`` picks the order whose spin-flip couplings are smallest.

Sites: every Wannier function belongs to the nearest atom (an image of it); the atoms that carry Wannier
functions become the sites, and their Wannier functions the site's orbitals (spin-up first, then spin-down, as
in SKModel). Energies are shifted so that E_F = 0 (``efermi``: the Fermi energy of the DFT run, in eV).
Hoppings smaller than ``hop_cutoff`` (eV) or longer than ``max_range`` (Å) are dropped; H stays Hermitian.

Orbital centres: each orbital keeps its own Wannier centre (an offset from its site), so a function that sits
between atoms - silicon's sp3 functions near the bond centres - is not moved onto its atom.

The model is a ``prayoga_tb.TBModel`` (kind "wannier"), the common model type, which offers what the rest of
prayoga_negf uses of an SKModel (sites, orbitals, on-site and hopping blocks, bonds, Bloch Hamiltonian,
supercells, files), so devices, transport, self-consistency and Hubbard U work on it unchanged.

(Until October 2026 this module was ``prayoga_negf.wannier``; that name re-exports it.)
"""
from __future__ import annotations

import re

import numpy as np

from .model import TB_FORMAT, TB_VERSION, TBModel

__all__ = ["TBModel", "TB_FORMAT", "TB_VERSION", "from_wannier", "hr_bands", "parse_hr", "parse_wout", "parse_win",
           "parse_centres_xyz", "parse_wsvec", "spinor_partners", "SPIN_MODES", "SPINOR_ORDERS"]

BOHR = 0.529177210903
SPIN_MODES = ("none", "collinear", "spinor")
POS_CUTOFF = 1e-4                  # Å: smaller position elements are not kept (E.r below 0.1 meV at 1 V/Å)
SPINOR_ORDERS = ("auto", "interleaved", "blocks")


# == Wannier90 files =============================================================================================
_NUM = r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[EeDd][-+]?\d+)?"


def _f(x: str) -> float:
    return float(x.replace("D", "E").replace("d", "e"))


def parse_hr(text: str):
    """seedname_hr.dat -> (num_wann, R (nrpts, 3) int, ndegen (nrpts,), H (nrpts, num_wann, num_wann) complex)."""
    lines = text.splitlines()
    try:
        nw = int(lines[1].split()[0])
        nr = int(lines[2].split()[0])
    except (IndexError, ValueError):
        raise ValueError("Not a Wannier90 _hr.dat file (line 2 must be num_wann, line 3 nrpts).") from None
    pos = 3
    deg = []
    while len(deg) < nr:
        deg += [int(x) for x in lines[pos].split()]
        pos += 1
    data = np.array([row.split() for row in lines[pos:pos + nr * nw * nw] if row.strip()], dtype=float)
    if data.shape != (nr * nw * nw, 7):
        raise ValueError(f"_hr.dat: expected {nr * nw * nw} rows of 7 numbers, found {data.shape[0]}.")
    Rs = data[:, :3].astype(int)
    m, n = data[:, 3].astype(int) - 1, data[:, 4].astype(int) - 1
    order = {}
    R_list = []
    for R in map(tuple, Rs):
        if R not in order:
            order[R] = len(R_list)
            R_list.append(R)
    H = np.zeros((len(R_list), nw, nw), dtype=complex)
    idx = np.array([order[tuple(R)] for R in Rs])
    H[idx, m, n] = data[:, 5] + 1j * data[:, 6]
    return nw, np.array(R_list, dtype=int), np.array(deg[:nr], dtype=float), H


def parse_tb(text: str):
    """seedname_tb.dat -> (num_wann, R (nrpts, 3), ndegen (nrpts,), H (nrpts, nw, nw), r (3, nrpts, nw, nw) in Å):
    Wannier90's lattice, H(R) as in the _hr.dat, and the position matrices r_mn(R) = <m 0 | r | n R>."""
    lines = text.splitlines()
    try:
        nw = int(lines[4].split()[0])
        nr = int(lines[5].split()[0])
    except (IndexError, ValueError):
        raise ValueError("Not a Wannier90 _tb.dat file (line 5 must be num_wann, line 6 nrpts).") from None
    pos, deg = 6, []
    while len(deg) < nr:
        deg += [int(x) for x in lines[pos].split()]
        pos += 1
    body = [ln.split() for ln in lines[pos:] if ln.strip()]
    Rs, H, X = [], np.zeros((nr, nw, nw), complex), np.zeros((3, nr, nw, nw), complex)
    q = 0
    try:
        for r in range(nr):                                  # H(R): "R1 R2 R3", then nw² rows "m n Re Im"
            Rs.append([int(x) for x in body[q]])
            blk = np.array(body[q + 1:q + 1 + nw * nw], dtype=float)
            H[r, blk[:, 0].astype(int) - 1, blk[:, 1].astype(int) - 1] = blk[:, 2] + 1j * blk[:, 3]
            q += 1 + nw * nw
        for r in range(nr):                                  # r(R): rows "m n Re x Im x Re y Im y Re z Im z"
            if [int(x) for x in body[q]] != Rs[r]:
                raise ValueError("the position blocks are not in the order of the Hamiltonian's")
            blk = np.array(body[q + 1:q + 1 + nw * nw], dtype=float)
            m, n = blk[:, 0].astype(int) - 1, blk[:, 1].astype(int) - 1
            for a in range(3):
                X[a, r, m, n] = blk[:, 2 + 2 * a] + 1j * blk[:, 3 + 2 * a]
            q += 1 + nw * nw
    except (IndexError, ValueError) as exc:
        raise ValueError(f"_tb.dat: cannot read the blocks ({exc})") from None
    return nw, np.array(Rs, dtype=int), np.array(deg[:nr], dtype=float), H, X


def parse_wsvec(text: str):
    """seedname_wsvec.dat -> {(R, m, n): [shift vectors]} (m, n 0-based)."""
    lines = [l for l in text.splitlines()[1:] if l.strip()]
    out, pos = {}, 0
    while pos < len(lines):
        head = lines[pos].split()
        R, m, n = tuple(int(x) for x in head[:3]), int(head[3]) - 1, int(head[4]) - 1
        k = int(lines[pos + 1].split()[0])
        out[(R, m, n)] = [tuple(int(x) for x in lines[pos + 2 + i].split()[:3]) for i in range(k)]
        pos += 2 + k
    return out


# the start of a Wannier90 run's header: the banner's top line, an empty line, then "WANNIER90"
_WOUT_START = re.compile(r"^[^\n]*\+-{10,}\+[^\n]*\n[^\n]*\n[^\n]*\bWANNIER90\b", re.M)


def wout_runs(text: str) -> list:
    """The runs of a .wout, oldest first. A restart (restart = wannierise / plot / ...) appends to the .wout, so the
    file can hold several runs, each with its own header, lattice, atoms and final state."""
    starts = [m.start() for m in _WOUT_START.finditer(text)]
    if len(starts) < 2:
        return [text]
    starts[0] = 0
    return [text[a:b] for a, b in zip(starts, starts[1:] + [len(text)])]


def parse_wout(text: str):
    """seedname.wout -> dict(lattice (3,3) Å, species, cart (atoms, 3) Å, centres (num_wann, 3) Å), from the last run
    in the file (a restart appends a second header with the same atoms). A run with length_unit = bohr prints
    lengths in bohr; they are converted to Å."""
    text = wout_runs(text)[-1]
    lat = []
    m = re.search(r"Lattice Vectors \((Ang|Bohr)\)(.*?)\n\s*\n", text, re.S)
    scale = BOHR if m and m.group(1) == "Bohr" else 1.0
    if m:
        for l in m.group(2).splitlines():
            nums = re.findall(_NUM, l.split(":", 1)[-1] if ":" in l else l)
            if len(nums) >= 3 and re.match(r"\s*a_\d", l):
                lat.append([_f(x) for x in nums[-3:]])
    if len(lat) != 3:
        raise ValueError("No 'Lattice Vectors (Ang)' in the .wout file.")
    lat = [[x * scale for x in row] for row in lat]
    species, cart = [], []
    atom = re.compile(rf"\|\s*([A-Z][a-z]?)\S*\s+\d+\s+({_NUM})\s+({_NUM})\s+({_NUM})\s+\|\s+({_NUM})\s+({_NUM})\s+({_NUM})\s+\|")
    for mm in atom.finditer(text):
        species.append(mm.group(1))
        cart.append([_f(mm.group(i)) * scale for i in (5, 6, 7)])
    if not species:
        raise ValueError("No atoms (Site / Fractional / Cartesian table) in the .wout file.")
    final = text.rfind("Final State")
    if final < 0:
        raise ValueError("No 'Final State' Wannier centres in the .wout file (did wannierisation finish?).")
    cen = re.compile(rf"WF centre and spread\s+\d+\s+\(\s*({_NUM}),\s*({_NUM}),\s*({_NUM})\s*\)")
    centres = [[_f(c.group(i)) * scale for i in (1, 2, 3)]
               for c in cen.finditer(text[final:].split("Sum of centres")[0])]
    if not centres:
        raise ValueError("No 'WF centre and spread' lines after 'Final State' in the .wout file.")
    return {"lattice": np.array(lat), "species": species, "cart": np.array(cart), "centres": np.array(centres)}


def _block(text, name):
    m = re.search(rf"begin\s+{name}\s*\n(.*?)\n\s*end\s+{name}", text, re.I | re.S)
    return [l.split("!")[0].split("#")[0].strip() for l in m.group(1).splitlines()] if m else None


def parse_win(text: str):
    """seedname.win -> dict(lattice, species, cart) (the Wannier centres come from _centres.xyz)."""
    rows = _block(text, "unit_cell_cart")
    if rows is None:
        raise ValueError("No 'begin unit_cell_cart' block in the .win file.")
    rows = [r for r in rows if r]
    scale = 1.0
    if rows[0].lower().startswith(("bohr", "ang")):
        scale = BOHR if rows[0].lower().startswith("bohr") else 1.0
        rows = rows[1:]
    lat = np.array([[_f(x) for x in r.split()[:3]] for r in rows[:3]]) * scale
    species, cart = [], []
    frac_rows = _block(text, "atoms_frac")
    cart_rows = _block(text, "atoms_cart")
    if frac_rows is not None:
        for r in filter(None, frac_rows):
            p = r.split()
            species.append(re.match(r"[A-Z][a-z]?", p[0]).group(0))
            cart.append(np.array([_f(x) for x in p[1:4]]) @ lat)
    elif cart_rows is not None:
        rows = [r for r in cart_rows if r]
        s = 1.0
        if rows[0].lower().startswith(("bohr", "ang")):
            s = BOHR if rows[0].lower().startswith("bohr") else 1.0
            rows = rows[1:]
        for r in rows:
            p = r.split()
            species.append(re.match(r"[A-Z][a-z]?", p[0]).group(0))
            cart.append(np.array([_f(x) for x in p[1:4]]) * s)
    else:
        raise ValueError("No 'atoms_frac' or 'atoms_cart' block in the .win file.")
    return {"lattice": lat, "species": species, "cart": np.array(cart)}


def parse_centres_xyz(text: str):
    """seedname_centres.xyz -> the Wannier centres (Å; the 'X' rows)."""
    out = []
    for l in text.splitlines()[2:]:
        p = l.split()
        if len(p) >= 4 and p[0] == "X":
            out.append([_f(x) for x in p[1:4]])
    if not out:
        raise ValueError("No Wannier centres ('X' rows) in the _centres.xyz file.")
    return np.array(out)


# == building the model ==========================================================================================
def _shortest_distance(cart, lattice):
    """Shortest distance between two atoms, images included."""
    best = np.inf
    shifts = np.array(np.meshgrid([-1, 0, 1], [-1, 0, 1], [-1, 0, 1])).reshape(3, -1).T @ lattice
    for a, r in enumerate(cart):
        for b, q in enumerate(cart):
            d = np.linalg.norm(q + shifts - r, axis=1)
            d = d[d > 1e-6]
            if d.size:
                best = min(best, float(d.min()))
    return best


def _assign(centres, cart, lattice):
    """Nearest atom image of each centre: (atom index, cell L, distance)."""
    inv = np.linalg.inv(lattice)
    out = []
    for c in centres:
        best = None
        for a, r in enumerate(cart):
            f = (c - r) @ inv
            L = np.rint(f)
            for dL in np.array(np.meshgrid([-1, 0, 1], [-1, 0, 1], [-1, 0, 1])).reshape(3, -1).T:
                d = np.linalg.norm(c - r - (L + dL) @ lattice)
                if best is None or d < best[2] - 1e-9:
                    best = (a, tuple(int(x) for x in L + dL), d)
        out.append(best)
    return out


def _real_space(nw, Rs, deg, H, wsvec=None):
    """{R: H(R)} with the degeneracies divided out (and spread over the Wigner-Seitz images with wsvec)."""
    out = {}
    for r, R in enumerate(map(tuple, Rs)):
        if wsvec is None:
            out.setdefault(R, np.zeros((nw, nw), complex))
            out[R] += H[r] / deg[r]
            continue
        for m in range(nw):
            for n in range(nw):
                shifts = wsvec.get((R, m, n), [(0, 0, 0)])
                for s in shifts:
                    R2 = (R[0] + s[0], R[1] + s[1], R[2] + s[2])
                    out.setdefault(R2, np.zeros((nw, nw), complex))
                    out[R2][m, n] += H[r, m, n] / deg[r] / len(shifts)
    return out


def spinor_partners(HR: dict, nw: int, order: str = "auto"):
    """(up indices, down indices, the order used) of spinor Wannier functions."""
    if nw % 2:
        raise ValueError(f"Spinor Wannier functions come in pairs; this file has {nw}.")
    cand = {"interleaved": (np.arange(0, nw, 2), np.arange(1, nw, 2)),
            "blocks": (np.arange(nw // 2), np.arange(nw // 2, nw))}
    if order != "auto":
        return (*cand[order], order)
    flips = {k: sum(float(np.sum(np.abs(H[np.ix_(u, d)]) ** 2)) for H in HR.values()) for k, (u, d) in cand.items()}
    best = min(flips, key=flips.get)
    return (*cand[best], best)


def from_wannier(hr: str, *, wout: str | None = None, win: str | None = None, centres: str | None = None,
                 hr_dn: str | None = None, wsvec: str | None = None, wsvec_dn: str | None = None,
                 spin: str = "none", spinor_order: str = "auto", efermi: float = 0.0, hop_cutoff: float = 1e-3,
                 max_range: float | None = None, source: dict | None = None, log=None,
                 spin_hr=None, tb: str | None = None, tb_dn: str | None = None,
                 projections: list | None = None) -> TBModel:
    """A TBModel from Wannier90 output texts (module docstring). ``spin_hr`` (spinor runs): sigma(R) of the Wannier
    functions as (3, nrpts, num_wann, num_wann) on the _hr.dat's R vectors and degeneracies
    (prayoga_wannier.spin) - kept with the model as its spin matrices (Zeeman and exchange fields then use them).
    ``tb`` (and ``tb_dn`` for the spin-down channel): the _tb.dat, whose position matrices r(R) the model keeps
    (``position_matrices``; the efield modifier's interband terms, W4d). ``projections``: what each function was
    projected on (prayoga_tb.w90_projections: from the .nnkp, else the .win; by default from ``win`` when given) -
    the functions are then named after them ("w3:dz2") and carry their l, so projections on s / p / d work; a function
    whose centre went to another atom than its projection's keeps no l."""
    if spin not in SPIN_MODES:
        raise ValueError(f"spin must be one of {SPIN_MODES}")
    if spin == "collinear" and not hr_dn:
        raise ValueError("A collinear (spin-polarised) model needs the spin-down _hr.dat too.")
    if wout:
        geo = parse_wout(wout)
        lattice, species, cart, C = geo["lattice"], geo["species"], geo["cart"], geo["centres"]
    elif win and centres:
        geo = parse_win(win)
        lattice, species, cart, C = geo["lattice"], geo["species"], geo["cart"], parse_centres_xyz(centres)
    else:
        raise ValueError("Give the .wout file, or the .win file and the _centres.xyz file.")
    nw, Rs, deg, H = parse_hr(hr)
    HR = _real_space(nw, Rs, deg, H, parse_wsvec(wsvec) if wsvec else None)
    if spin == "collinear":
        nw2, Rs2, deg2, H2 = parse_hr(hr_dn)
        if nw2 != nw:
            raise ValueError(f"Spin up has {nw} Wannier functions, spin down {nw2}: they must match.")
        HR_dn = _real_space(nw2, Rs2, deg2, H2, parse_wsvec(wsvec_dn) if wsvec_dn else None)
    if len(C) != nw:
        raise ValueError(f"The centres list has {len(C)} Wannier functions, the _hr.dat {nw}.")
    note = {}
    if spin == "spinor":
        up, dn, used = spinor_partners(HR, nw, spinor_order)
        note["spinor_order"] = used
        spatial = list(up)                                   # spatial function k = (up[k], dn[k])
        centre_of = C[up]
    else:
        spatial = list(range(nw))
        centre_of = C
    where = _assign(centre_of, cart, lattice)
    atoms_used = sorted({a for a, _, _ in where})
    site_of_atom = {a: s for s, a in enumerate(atoms_used)}
    per_site = {s: [] for s in range(len(atoms_used))}
    for k, (a, L, d) in enumerate(where):
        per_site[site_of_atom[a]].append(k)
    far = max(d for _, _, d in where)
    note["max_centre_distance_A"] = round(float(far), 4)
    dmin = _shortest_distance(cart, lattice)
    if far > 0.5 * dmin:
        note["warnings"] = [
            f"Some Wannier centres are {far:.2f} Å from the nearest atom, more than half the shortest atom-atom "
            f"distance ({dmin:.2f} Å), so the function-to-atom assignment is ambiguous (random or bond projections). "
            "Bands and the transmission of a perfect device are exact, but where a device edge or a gate cuts, "
            "functions go with the atom they were assigned to."]
    cellL = {k: L for k, (_, L, _) in enumerate(where)}
    nsite = len(atoms_used)
    shift = efermi

    # The model basis, site by site (spin-up functions first, then spin-down): position -> (source, function,
    # image L of the function's atom). Functions of one site may sit in different images of its atom (centres
    # across the cell edge): the hopping between function k (image L_k) and function l (cell R, image L_l) is
    # between the sites' home cells at R' = R + L_l - L_k. Assembled with numpy, one block per distinct offset.
    norb, offs, basis = {}, {}, []
    for s in range(nsite):
        offs[s] = len(basis)
        ks = per_site[s]
        if spin == "none":
            basis += [(0, k, cellL[k]) for k in ks]
        elif spin == "collinear":
            basis += [(0, k, cellL[k]) for k in ks] + [(1, k, cellL[k]) for k in ks]
        else:
            basis += [(0, int(up[k]), cellL[k]) for k in ks] + [(0, int(dn[k]), cellL[k]) for k in ks]
        norb[s] = len(basis) - offs[s]
    nb = len(basis)
    # each orbital's own centre, as an offset from its site (the atom in the function's image L)
    offsets = {}                                        # basis entries index the Wannier functions (rows of C)
    for s in range(nsite):
        a = atoms_used[s]
        offsets[s] = np.array([C[basis[p][1]] - (cart[a] + np.array(basis[p][2]) @ lattice)
                               for p in range(offs[s], offs[s] + norb[s])])
    sources = [HR] if spin != "collinear" else [HR, HR_dn]

    def assemble(srcs) -> dict:
        """{(site s, site t, R'): block} of operators given per Wannier function ({R: matrix} per source)."""
        acc = {}
        for src_id, HRd in enumerate(srcs):
            pos = np.array([p for p, (sid, _, _) in enumerate(basis) if sid == src_id])
            fn = np.array([basis[p][1] for p in pos])
            Ls = np.array([basis[p][2] for p in pos])
            groups = {}
            for i, L in enumerate(map(tuple, Ls)):
                groups.setdefault(L, []).append(i)
            for R, M in HRd.items():
                sub = M[np.ix_(fn, fn)]
                for Lr, gr in groups.items():
                    for Lc, gc in groups.items():
                        Rp = (R[0] + Lc[0] - Lr[0], R[1] + Lc[1] - Lr[1], R[2] + Lc[2] - Lr[2])
                        if Rp not in acc:
                            acc[Rp] = np.zeros((nb, nb), complex)
                        acc[Rp][np.ix_(pos[gr], pos[gc])] += sub[np.ix_(gr, gc)]
        out = {}
        for Rp, A in acc.items():
            for s_ in range(nsite):
                for t_ in range(nsite):
                    blk = A[offs[s_]:offs[s_] + norb[s_], offs[t_]:offs[t_] + norb[t_]]
                    if np.any(blk):
                        out[(s_, t_, Rp)] = blk.copy()
        return out
    blocks = assemble(sources)
    spin_mats = None
    if spin_hr is not None:
        if spin != "spinor":
            raise ValueError("spin matrices (spin_hr) belong to spinor Wannier functions")
        sh = np.asarray(spin_hr)
        if sh.shape != (3,) + H.shape:
            raise ValueError(f"spin_hr has shape {sh.shape}, expected {(3,) + H.shape}")
        ws = parse_wsvec(wsvec) if wsvec else None
        per = [assemble([_real_space(nw, Rs, deg, sh[a], ws)]) for a in range(3)]
        keys = set(per[0]) | set(per[1]) | set(per[2])
        spin_mats = {}
        for key in keys:
            s_, t_, _ = key
            z = np.zeros((norb[s_], norb[t_]), complex)
            spin_mats[key] = np.array([per[a].get(key, z) for a in range(3)])
    pos_mats = None
    if tb:
        if spin == "collinear" and not tb_dn:
            raise ValueError("position matrices of a collinear model need the spin-down _tb.dat too")
        ws = parse_wsvec(wsvec) if wsvec else None
        ws_dn = parse_wsvec(wsvec_dn) if wsvec_dn else None
        srcs = []
        for text, w, (nh, Rh, dh) in ((tb, ws, (nw, Rs, deg)),) + (((tb_dn, ws_dn, (nw, Rs2, deg2)),)
                                                                    if spin == "collinear" else ()):
            nt, Rt, dt, _, X = parse_tb(text)
            if nt != nw or len(Rt) != len(Rh) or not (np.asarray(Rt) == np.asarray(Rh)).all():
                raise ValueError("the _tb.dat does not belong to this _hr.dat (other functions or R vectors)")
            srcs.append([_real_space(nw, Rt, dt, X[a], w) for a in range(3)])
        per = [assemble([src[a] for src in srcs]) for a in range(3)]
        pos_mats = {}
        for key in set(per[0]) | set(per[1]) | set(per[2]):
            s_, t_, Rp = key
            z = np.zeros((norb[s_], norb[t_]), complex)
            b = np.array([per[a].get(key, z) for a in range(3)])
            if s_ == t_ and not any(Rp) or np.abs(b).max() >= POS_CUTOFF:  # the on-site diagonal is redone as
                pos_mats[key] = b                                         # the orbital centres by the model
    onsite = [None] * nsite
    for s in range(nsite):
        b = blocks.pop((s, s, (0, 0, 0)), np.zeros((norb[s], norb[s]), complex))
        onsite[s] = b - shift * np.eye(norb[s])
    cart_sites = cart[atoms_used]
    hops = {}
    dropped = 0
    for (s, t, Rp), b in blocks.items():
        d = np.linalg.norm(cart_sites[t] + np.array(Rp) @ lattice - cart_sites[s])
        if np.abs(b).max() < hop_cutoff or (max_range and d > max_range):
            dropped += 1
            continue
        hops[(s, t, Rp)] = b
    # keep both directions of a pair when either survives
    for (s, t, Rp) in list(hops):
        back = (t, s, tuple(-x for x in Rp))
        if back not in hops and back in blocks:
            hops[back] = blocks[back]
    if projections is None and win:
        try:
            from .w90_projections import from_win
            projections = from_win(win)
        except Exception:  # noqa: BLE001 - names are extra: the model stands without them
            projections = None
    if projections is not None and len(projections) != nw:
        note.setdefault("warnings", []).append(
            f"{len(projections)} projections for {nw} Wannier functions: the functions are left unnamed")
        projections = None
    labels, ls, off_site = [], [], 0
    for s in range(nsite):
        names, lvals = [], []
        for k in per_site[s]:
            f = int(up[k]) if spin == "spinor" else k          # the function's index in Wannier90's list
            e = projections[f] if projections is not None else None
            if e is None:
                names.append(f"w{k + 1}")
                lvals.append(None)
                continue
            names.append(f"w{k + 1}:{e['name']}")
            d = np.asarray(e["frac"], float) @ lattice - cart[atoms_used[s]]
            d = d - np.rint(d @ np.linalg.inv(lattice)) @ lattice
            if np.linalg.norm(d) <= 0.1:
                from .w90_projections import orbital_l
                lvals.append(orbital_l(e))
            else:                                               # projected elsewhere (a bond centre, another atom)
                lvals.append(None)
                off_site += 1
        if spin == "none":
            labels.append(names)
            ls.append(lvals)
        else:
            labels.append([n + "↑" for n in names] + [n + "↓" for n in names])
            ls.append(lvals + lvals)
    if projections is not None:
        note["projections"] = {"named": True, "off_site": off_site}
    magnetic = spin == "collinear" and any(
        not np.allclose(HR.get(R, 0), HR_dn.get(R, 0), atol=1e-6) for R in set(HR) | set(HR_dn))
    frac = cart_sites @ np.linalg.inv(lattice)
    src = {**(source or {}), "wannier90": {"spin": spin, "num_wann": nw, "efermi": efermi, "hop_cutoff": hop_cutoff,
                                           "max_range": max_range, "dropped_blocks": dropped, **note}}
    if log:
        log(f"[Wannier90] {nw} functions on {nsite} sites, {len(hops) // 2} hopping blocks kept, {dropped} dropped; "
            f"centres up to {far:.2f} Å from their atom")
        for w in note.get("warnings", []):
            log(f"[Wannier90] warning: {w}")
    files = {"wout" if wout else "win + centres": True, "hr_dn": bool(hr_dn), "wsvec": bool(wsvec)}
    prov = [{"step": "wannier90", "spin": spin, "num_wann": nw, **{k: v for k, v in files.items() if v}},
            {"step": "model from Wannier90 files", "hop_cutoff": hop_cutoff, "max_range": max_range,
             "efermi": efermi}]
    return TBModel(lattice=lattice, species=[species[a] for a in atoms_used], frac_coords=frac, site_orbitals=labels,
                   onsite=onsite, hoppings=hops, spinful=spin != "none", soc=spin == "spinor",
                   is_magnetic=magnetic, efermi=efermi, source=src, kind="wannier",
                   orbital_offsets=[offsets[s] for s in range(nsite)], provenance=prov,
                   orbital_l=ls if projections is not None else None,
                   matrices={k: v for k, v in (("spin", spin_mats), ("position", pos_mats)) if v} or None)


def hr_bands(hr: str, k_frac, efermi: float = 0.0, wsvec: str | None = None):
    """Bands of a _hr.dat at fractional k-points, straight from the file (a reference for tests)."""
    nw, Rs, deg, H = parse_hr(hr)
    HR = _real_space(nw, Rs, deg, H, parse_wsvec(wsvec) if wsvec else None)
    out = []
    for k in np.atleast_2d(k_frac):
        Hk = sum(M * np.exp(2j * np.pi * np.dot(k, R)) for R, M in HR.items())
        out.append(np.linalg.eigvalsh(0.5 * (Hk + Hk.conj().T)) - efermi)
    return np.array(out)
