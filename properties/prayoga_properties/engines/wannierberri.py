# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""PRAYOGA's side of the WannierBerri engine: what reads PRAYOGA's own formats and never imports WannierBerri.

WannierBerri itself runs in the separate program prayoga-wb (wbdriver/, GPL-2.0-or-later; PRAYOGA starts it and talks
to it through engines/wbclient.py and engines/wbremote.py). Since step 6 of wannierberri-separate-process-plan.md
(28 Nov 2026) the in-process engine that used to live here is gone: prayoga-core never imports WannierBerri, fortio or
irrep at run time. What stays:

* the model as WannierBerri's input - ``write_tb`` (an orthogonal model's H(R) blocks exactly; a non-orthogonal
  model's Löwdin H sampled on a k-mesh and Fourier transformed, ``sampled_note``), written by PRAYOGA and read by the
  driver (route ``tb``);
* the rules - ``choose_route`` (tb, or w90 from a Wannier run's postw90 files), ``spin_current_type`` (simple, Qiao,
  Ryoo), ``r_matrices`` (the R matrices each calculation reads from a w90 system cache), ``cache_ready``;
* the symmetrisation input from the QE / Wannier recipes (``symmetry_from_recipes``, ``projection_layout``), the
  converged moments (``final_moments``, ``moment_check``) and, for the tests only, ``describe_group`` (irrep: not
  installed in a release; symmetrisation is off in v1.0, engines/wb_symmetry.py);
* ``fermi_smooth`` / ``fine_grid`` (the -df/dE convolution, also used by the postw90 engine) and ``NotEnoughMemory``
  (the driver's memory refusal, raised again here with its text).
"""
from __future__ import annotations

import os

import numpy as np

NAME = "wannierberri"
ROUTES = ("auto", "tb", "w90")
SPIN_CURRENTS = ("auto", "qiao", "ryoo")
SHC_SIGN = 1.0                  # WannierBerri SHC vs native sigma^s_ab (toy model with off-site sigma(R), kT = 0)
SPIN_BERRY_SCALE = 1.0          # WannierBerri SpinBerry (simple) vs native spin_curvature (A^2, Pauli)


def _hr_blocks(kernel, mesh=None):
    """{R: H(R)} of the model in the Wannier90 convention."""
    if not kernel.non_orthogonal:
        return {tuple(int(x) for x in r): h for r, h in zip(kernel.R, kernel.HR)}, None
    from ..services import kspace
    model = kernel.model
    per = kspace.periodic_axes(model)
    if mesh is None:
        mesh = [max(12, 6 * int(kernel.reach[a]) + 6) if a in per else 1 for a in range(3)]
    mesh = [int(m) if a in per else 1 for a, m in enumerate(mesh)]
    frac = kspace.mesh(model, mesh)
    k = frac @ kspace.reciprocal(model)
    Hk = kernel.H(k)                                           # orbital-centre gauge
    u = np.exp(1j * (k @ kernel.centres.T))                    # back to the periodic (R) gauge
    Hk = u[:, :, None] * Hk * u.conj()[:, None, :]
    D = kernel.D
    HR = np.fft.fftn(Hk.reshape(*mesh, D, D), axes=(0, 1, 2)) / len(k)

    def r_range(n):
        return [0] if n == 1 else list(range(-(n // 2), n - n // 2))
    out = {}
    for R in np.array(np.meshgrid(*[r_range(n) for n in mesh], indexing="ij")).reshape(3, -1).T:
        h = HR[R[0] % mesh[0], R[1] % mesh[1], R[2] % mesh[2]]
        if np.max(np.abs(h)) > 1e-9:
            out[tuple(int(x) for x in R)] = h
    return out, mesh


def band_error(kernel, blocks, n: int = 16, seed: int = 0) -> float:
    """Largest |E| difference (eV) between the written H(R) and the kernel at n random k-points."""
    from ..services import kspace
    model = kernel.model
    per = kspace.periodic_axes(model)
    kf = np.random.default_rng(seed).uniform(size=(n, 3)) * np.array([1.0 if a in per else 0.0 for a in range(3)])
    Hk = sum(np.exp(2j * np.pi * (kf @ np.array(R, float)))[:, None, None] * h for R, h in blocks.items())
    return float(np.abs(np.linalg.eigvalsh(Hk) - kernel.energies(kf @ kspace.reciprocal(model))).max())


def write_tb(kernel, directory: str, seed: str = "model", mesh=None) -> dict:
    """Write ``<seed>_tb.dat`` and ``<seed>_centres.xyz``; returns {tb, centres (array), mesh (None if exact),
    error (eV, the bands of the written model against the kernel's, for a sampled non-orthogonal model)}."""
    blocks, used = _hr_blocks(kernel, mesh)
    error = band_error(kernel, blocks) if used is not None else 0.0
    D = kernel.D
    lat = np.asarray(kernel.lattice, float)
    mm, nn = np.meshgrid(np.arange(1, D + 1), np.arange(1, D + 1), indexing="ij")
    m_f, n_f = mm.ravel(order="F"), nn.ravel(order="F")
    centres = kernel.centres
    tb = os.path.join(directory, f"{seed}_tb.dat")
    with open(tb, "w") as f:
        f.write("Written by PRAYOGA Properties\n")
        for v in lat:
            f.write(f"  {v[0]:16.10f} {v[1]:16.10f} {v[2]:16.10f}\n")
        f.write(f"  {D}\n  {len(blocks)}\n")
        for i in range(len(blocks)):
            f.write(f"{1:5d}")
            if (i + 1) % 15 == 0 or i == len(blocks) - 1:
                f.write("\n")
        for R, h in blocks.items():
            f.write(f"\n{R[0]:5d} {R[1]:5d} {R[2]:5d}\n")
            hr, hi = h.real.ravel(order="F"), h.imag.ravel(order="F")
            f.write("".join(f"{m:5d} {n:5d} {a:18.10e} {b:18.10e}\n" for m, n, a, b in zip(m_f, n_f, hr, hi)))
        for R in blocks:
            f.write(f"\n{R[0]:5d} {R[1]:5d} {R[2]:5d}\n")
            lines = []
            for m, n in zip(m_f, n_f):
                if R == (0, 0, 0) and m == n:
                    c = centres[m - 1]
                    lines.append(f"{m:5d} {n:5d} {c[0]:16.10f} 0.0 {c[1]:16.10f} 0.0 {c[2]:16.10f} 0.0\n")
                else:
                    lines.append(f"{m:5d} {n:5d} 0.0 0.0 0.0 0.0 0.0 0.0\n")
            f.write("".join(lines))
    with open(os.path.join(directory, f"{seed}_centres.xyz"), "w") as f:
        f.write(f"{D}\nWannier centres written by PRAYOGA Properties\n")
        for c in centres:
            f.write(f"X  {c[0]:16.10f} {c[1]:16.10f} {c[2]:16.10f}\n")
    return {"tb": tb, "centres": centres, "mesh": used, "error": error}


def sampled_note(files) -> str | None:
    m = files.get("mesh")
    if m is None:
        return None
    return (f"Non-orthogonal model: H(R) for WannierBerri from the Löwdin H(k) on a {m[0]}×{m[1]}×{m[2]} mesh "
            f"(Fourier transform; bands within {files['error']:.1e} eV of the model's).")


COLLINEAR_WHY = ("a collinear run (one set of files per spin channel): this calculation takes spinor runs (postw90's "
                 "DOS and Boltzmann transport take collinear ones too)")


def choose_route(asked: str, w90, *, spin: bool = False, model=None, collinear_ok: bool = False) -> tuple:
    """(route, note): "w90" when asked or (asked "auto") when the model's Wannier run kept its postw90 files and the
    model is the run's own; else "tb" with the reason (None when tb was asked, or for a model not from a Wannier run -
    a Slater-Koster or textbook model, whose exact form tb is)."""
    if asked not in ROUTES:
        raise ValueError(f"route: one of {', '.join(ROUTES)}")
    why = None
    if not w90 and model is not None and getattr(model, "kind", None) != "wannier":
        if asked == "w90":
            raise ValueError("The run's own files (route w90) are needed: the model does not come from a Wannier run.")
        return "tb", None                          # a Slater-Koster or textbook model: tb is its exact form
    if not w90:
        why = "the model's Wannier run did not keep its postw90 files (recipe postw90: keep_files)"
    elif w90.get("unusable"):
        why = w90["unusable"]
    elif w90.get("collinear") and not collinear_ok:
        why = COLLINEAR_WHY
    elif spin and not w90.get("spin"):
        why = "the postw90 files have no .spn (recipe postw90: spin)"
    if asked == "w90" and why:
        raise ValueError(f"The run's own files (route w90) are needed: {why}.")
    if asked == "tb":
        return "tb", None
    if why:
        return "tb", (f"WannierBerri route tb (tight-binding approximation: diagonal position operator"
                      f"{', spin current 1/2{σ, v}' if spin else ''}) because {why}.")
    return "w90", None


def spin_current_type(asked: str, route: str, w90) -> str:
    """auto: Ryoo when the run kept the .sHu / .sIu, else Qiao; "ryoo" without them is refused. The tb route has only
    the simple spin current 1/2{σ, v}."""
    if asked not in SPIN_CURRENTS:
        raise ValueError(f"spin_current: one of {', '.join(SPIN_CURRENTS)}")
    if route == "tb":
        if asked in ("qiao", "ryoo"):
            raise ValueError(f"spin_current {asked}: needs the w90 route (the run's postw90 files); the tb route has "
                             "only the simple spin current 1/2{σ, v}")
        return "simple"
    ryoo = bool((w90 or {}).get("ryoo"))
    if asked == "ryoo" and not ryoo:
        raise ValueError("spin_current ryoo: the run kept no .sHu / .sIu (recipe postw90: shc_ryoo; pw2wannier90 "
                         "writes them only with norm-conserving pseudopotentials) - use qiao")
    return "ryoo" if asked == "ryoo" or (asked == "auto" and ryoo) else "qiao"


# Wannier90's projections: the size and the l of each orbital name (hybrids have negative l). Within one projection
# line Wannier90 orders the orbitals by l (hybrids first), and the lines' functions are site-major: for each line,
# each atom of that label in the order of the atoms, all its orbitals (each spinor one: up, down - interlaced).
ORBITALS = {"s": (0, 1), "p": (1, 3), "d": (2, 5), "f": (3, 7), "sp": (-1, 2), "sp2": (-2, 3), "sp3": (-3, 4),
            "sp3d": (-4, 5), "sp3d2": (-5, 6),
            **{o: (1, 1) for o in ("pz", "px", "py")},
            **{o: (2, 1) for o in ("dz2", "dxz", "dyz", "dx2-y2", "dxy")},
            **{o: (3, 1) for o in ("fz3", "fxz2", "fyz2", "fz(x2-y2)", "fxyz", "fx(x2-3y2)", "fy(3x2-y2)")}}
SPINOR_ORDER = "interlaced (Wannier90 spinor projections: up, down per orbital)"


def _projection_line(line: str) -> tuple:
    """(site, orbitals sorted as Wannier90 orders them) of one projection line; ValueError for what the
    symmetrisation cannot take (sites by position, rotated local axes, l= / mr= syntax)."""
    parts = [x.strip() for x in str(line).split(":")]
    if len(parts) < 2 or not parts[0] or not parts[1]:
        raise ValueError(f"projection {line!r}: not 'site:orbitals'")
    site, orbs, extra = parts[0], parts[1], parts[2:]
    if site.lower().startswith(("f=", "c=")):
        raise ValueError(f"projection {line!r}: a site given by its position")
    for e in extra:
        key = e.split("=")[0].strip().lower()
        if key in ("z", "x"):
            raise ValueError(f"projection {line!r}: rotated local axes ({key}=)")
        if key not in ("r", "zona"):
            raise ValueError(f"projection {line!r}: {e!r} is not understood here")
    names = [o.strip().lower() for o in orbs.split(";") if o.strip()]
    bad = [o for o in names if o not in ORBITALS]
    if bad:
        raise ValueError(f"projection {line!r}: {', '.join(bad)} (l= / mr= syntax) is not understood here")
    return site, sorted(dict.fromkeys(names), key=lambda o: ORBITALS[o][0])


def projection_layout(lines, labels, elements, spinor: bool) -> dict:
    """The Wannier90 order of the functions and what WannierBerri's symmetrisation needs instead.

    WannierBerri maps an atom only onto atoms of the same name, so the atoms go to it by element (Eu, Mn), the
    magnetic moments telling the sublattices apart (labels Eu1 / Eu2 would forbid every operation exchanging them -
    inversion among them, so P·T would never be imposed). One line per element: its atoms in file order. Returns
    {proj, atom_name, order, num_wann}: ``order`` the permutation that puts the Wannier90 functions into that order
    (None when they are in it already). ValueError when it cannot be done (an element whose atoms carry different
    orbitals, or not all of them projected)."""
    blocks = []                                            # (atom, orbitals) in Wannier90's order
    for line in lines:
        site, orbs = _projection_line(line)
        atoms = [i for i, lab in enumerate(labels) if lab.lower() == site.lower()]
        if not atoms:                                      # an element name for labelled atoms
            atoms = [i for i, el in enumerate(elements) if el.lower() == site.lower()]
        if not atoms:
            raise ValueError(f"projection {line!r}: no atom {site}")
        blocks += [(i, tuple(orbs)) for i in atoms]
    if len({b[0] for b in blocks}) != len(blocks):
        raise ValueError("an atom appears on more than one projection line")
    per = 2 if spinor else 1
    size = {b: per * sum(ORBITALS[o][1] for o in b[1]) for b in blocks}
    start, pos = {}, 0
    for b in blocks:
        start[b], pos = pos, pos + size[b]
    by_el: dict = {}
    for b in blocks:
        by_el.setdefault(elements[b[0]], []).append(b)
    proj, wb_blocks = [], []
    for el, bs in by_el.items():
        if len({b[1] for b in bs}) > 1:
            raise ValueError(f"the {el} atoms carry different orbitals ({'; '.join(sorted({';'.join(b[1]) for b in bs}))})")
        mine = sorted(b[0] for b in bs)
        if mine != [i for i, e in enumerate(elements) if e == el]:
            raise ValueError(f"not every {el} atom is projected")
        proj.append(f"{el}:{';'.join(bs[0][1])}")
        wb_blocks += sorted(bs)
    order = [j for b in wb_blocks for j in range(start[b], start[b] + size[b])]
    return {"proj": proj, "atom_name": list(elements), "num_wann": pos,
            "order": None if order == list(range(pos)) else order}


def symmetry_from_recipes(wannier_recipe, qe_recipe) -> dict | None:
    """What System_R.symmetrize needs, from a Wannier recipe (its projections, by element or expert lines) and the
    Quantum ESPRESSO recipe of its DFT run: the atoms (reduced coordinates) by element, the starting magnetic moments
    (QE's starting_magnetization with angle1 / angle2: their directions set the magnetic group), the SOC, and the
    projections in WannierBerri's form with the reordering of the functions it needs (``projection_layout``); the cell
    (``lattice``, rows in Å) and the element of each atom (``elements``) for the symmetry check of unsymmetrised
    results (engines/wb_diagnostics.py). None when either recipe is missing; {"unusable": why} when the projections cannot be taken."""
    try:
        import prayoga_dft.qe as Q
        proj = (wannier_recipe or {}).get("projections")
        if not isinstance(qe_recipe, dict) or not isinstance(proj, dict) or not proj:
            return None
        norm, _ = Q.normalize(qe_recipe)
        cell = Q.cell_vectors(norm["structure"]["lattice"])
        cart = Q.cartesian_positions(norm)
        if cell is None or cart is None:
            return None
        frac = np.asarray(cart, float) @ np.linalg.inv(np.asarray(cell, float))
        species = {s["label"]: s for s in norm["species"]}
        labels = [a["species"] for a in norm["structure"]["atoms"]]
        elements = [(species.get(n) or {}).get("element") or n for n in labels]
        mag = []
        for n in labels:
            s_ = species.get(n) or {}
            m = float(s_.get("starting_magnetization") or 0.0)
            t, f = np.radians(float(s_.get("angle1") or 0.0)), np.radians(float(s_.get("angle2") or 0.0))
            v = (m * np.sin(t) * np.cos(f), m * np.sin(t) * np.sin(f), m * np.cos(t))
            mag.append([float(round(x, 10)) for x in v])
    except Exception:  # noqa: BLE001  (no symmetrisation then; the result says so)
        return None
    spinor = norm["spin"] in ("soc", "noncollinear")
    lines = []
    for k, v in proj.items():
        v = v if isinstance(v, list) else [v]
        lines += [str(x) for x in v] if k == "expert" else [f"{k}:{';'.join(str(o) for o in v)}"]
    out = {"positions": frac.round(10).tolist(), "labels": labels, "elements": elements, "magmom": mag,
           "lattice": np.asarray(cell, float).round(10).tolist(), "soc": norm["spin"] == "soc",
           "spinor": spinor, "magmom_from": "starting_magnetization", "projection_lines": lines}
    try:
        out.update(projection_layout(lines, labels, elements, spinor))
    except ValueError as exc:
        out["unusable"] = f"the projections cannot be symmetrised: {exc}"
    return out


_NUM = r"[-+]?\d+\.?\d*(?:[eEdD][-+]?\d+)?"
MOMENT_TOL_DEG = 5.0                    # a converged moment further than this from its starting direction: a warning
MOMENT_MIN = 0.1                        # μB: smaller moments (induced, or none) have no direction to check


def final_moments(text: str, n_atoms: int):
    """The converged moment of each atom (μB, Cartesian) from pw.x's output: the last "atom number N ...
    magnetization : mx my mz" blocks (non-collinear) or the last "Magnetic moment per site" block (collinear: along
    z). None when the output has neither (no spin)."""
    import re
    out = {}
    for m in re.finditer(rf"atom number\s+(\d+)[^\n]*\n(?:[^\n]*\n){{0,3}}?\s*magnetization\s*:\s*({_NUM})\s+({_NUM})"
                         rf"\s+({_NUM})", text):
        out[int(m.group(1)) - 1] = [float(m.group(k).replace("d", "e").replace("D", "e")) for k in (2, 3, 4)]
    if not out:
        blocks = [m.end() for m in re.finditer(r"Magnetic moment per site", text)]
        if blocks:
            for line in text[blocks[-1]:].splitlines()[1:]:
                m = re.search(rf"atom\s*:?\s*(\d+).*?magn\s*[=:]\s*((?:{_NUM}\s*){{1,3}})", line)
                if not m:
                    if out:
                        break
                    continue
                v = [float(x) for x in m.group(2).split()]
                out[int(m.group(1)) - 1] = [0.0, 0.0, v[0]] if len(v) == 1 else v[:3]
    if not out:
        return None
    return [[round(x, 4) for x in out.get(i, [0.0, 0.0, 0.0])] for i in range(n_atoms)]


def moment_check(start, final, tol_deg: float = MOMENT_TOL_DEG) -> dict:
    """How far each converged moment turned from its starting direction (the one the symmetrisation imposes):
    {final, angles_deg (None where either moment is below MOMENT_MIN), max_angle_deg, moved: [atoms], appeared:
    [atoms with a moment but none at the start], warning}."""
    angles, moved, appeared = [], [], []
    for i, (a, b) in enumerate(zip(start, final)):
        a, b = np.asarray(a, float), np.asarray(b, float)
        na, nb = np.linalg.norm(a), np.linalg.norm(b)
        if nb < MOMENT_MIN or na < 1e-9:
            angles.append(None)
            if nb >= 0.5 and na < 1e-9:
                appeared.append(i)
            continue
        ang = float(np.degrees(np.arccos(np.clip(a @ b / (na * nb), -1.0, 1.0))))
        angles.append(round(ang, 2))
        if ang > tol_deg:
            moved.append(i)
    got = [x for x in angles if x is not None]
    out = {"final": [list(map(float, b)) for b in final], "angles_deg": angles,
           "max_angle_deg": max(got) if got else None, "moved": moved, "appeared": appeared, "warning": None}
    parts = []
    if moved:
        parts.append("the converged moments of atom(s) " + ", ".join(f"{i + 1} ({angles[i]:.0f}°)" for i in moved)
                     + f" turned more than {tol_deg:g}° from their starting directions")
    if appeared:
        parts.append("atom(s) " + ", ".join(str(i + 1) for i in appeared) + " carry a moment that was not set at the start")
    if parts:
        out["warning"] = ("The symmetrisation uses the starting moments, but " + "; ".join(parts)
                          + ": the imposed magnetic group may not be the converged one.")
    return out


def describe_group(sym: dict, lattice) -> dict:
    """The magnetic group the symmetrisation imposes (irrep's SpaceGroup with the same atoms, moments and spinors):
    {operations, antiunitary, P, PT, text}."""
    from irrep.spacegroup import SpaceGroup
    names = list(sym["atom_name"])
    typ = {k: i for i, k in enumerate(dict.fromkeys(names))}
    g = SpaceGroup.from_cell(real_lattice=np.asarray(lattice, float), positions=np.asarray(sym["positions"], float),
                             typat=[typ[n] for n in names], magmom=np.asarray(sym["magmom"], float),
                             include_TR=True, spinor=bool(sym.get("soc") or sym.get("spinor")))
    ops = list(g.symmetries)
    inv = [o for o in ops if np.allclose(o.rotation, -np.eye(3))]
    out = {"operations": len(ops), "antiunitary": sum(bool(o.time_reversal) for o in ops),
           "P": any(not o.time_reversal for o in inv), "PT": any(bool(o.time_reversal) for o in inv)}
    out["text"] = (f"{out['operations']} operations ({out['antiunitary']} with time reversal)"
                   + (", with P" if out["P"] else "") + (", with P·T" if out["PT"] else ""))
    return out


NKFFT_FILE = "prayoga_nkfft_recommended.json"


# The R matrices each WannierBerri calculation reads (data_K: Ham and the Berry connection AA, OO derived from AA;
# the spin SS; Qiao's spin current SR, SH, SHR from the .mmn / .spn; Ryoo's SA, SHA from the .sHu / .sIu). A system
# from the cache is read with these only: an AHC run of a run with a .spn does not hold the spin matrices.
R_MATRICES = {None: ("Ham", "AA"), "simple": ("Ham", "AA", "SS"), "qiao": ("Ham", "AA", "SS", "SR", "SH", "SHR"),
              "ryoo": ("Ham", "AA", "SS", "SA", "SHA")}


def r_matrices(spin_current=None):
    """The R matrices a calculation needs: spin_current None (AHC, Berry curvature), "simple", "qiao" or "ryoo"; None
    (all) for anything else."""
    return R_MATRICES.get(spin_current)


def cache_ready(cache) -> bool:
    """A complete cache of this version: built to the end ("done") and with the run's FFT grid kept."""
    return bool(cache) and os.path.exists(os.path.join(cache, "done")) and os.path.exists(os.path.join(cache, NKFFT_FILE))


def fermi_smooth(E_fine: np.ndarray, values: np.ndarray, kT: float, E_out: np.ndarray) -> np.ndarray:
    """The T = 0 Fermi-sea curve on a fine grid -> the curve at temperature kT at E_out: the convolution with
    -df/dE (exact for a Fermi-sea sum: sum_n f(E_n - E_F) X_n = integral X_0(E) (-f')(E - E_F) dE), then linear
    interpolation. kT = 0: interpolation only."""
    v = values.reshape(len(E_fine), -1)
    if kT <= 0:
        return np.stack([np.interp(E_out, E_fine, v[:, j]) for j in range(v.shape[1])], 1).reshape(
            (len(E_out),) + values.shape[1:])
    dE = E_fine[1] - E_fine[0]
    out = np.empty((len(E_out), v.shape[1]))

    def fermi(x):
        return 0.5 * (1.0 - np.tanh(np.clip(0.5 * x, -350, 350)))
    for i, e in enumerate(E_out):
        # each grid value held over its cell [E - dE/2, E + dE/2]: the weight is -df/dE integrated over the cell
        w = fermi((E_fine - 0.5 * dE - e) / kT) - fermi((E_fine + 0.5 * dE - e) / kT)
        out[i] = (w[:, None] * v).sum(0) / max(w.sum(), 1e-300)
    return out.reshape((len(E_out),) + values.shape[1:])


def fine_grid(E: np.ndarray, kT: float, max_points: int = 20001) -> np.ndarray:
    """The grid WannierBerri sums on: 10 kT beyond both ends, spacing kT / 100 (the asked spacing if finer) when
    that fits in ``max_points``, otherwise as fine as fits, but never coarser than kT / 20. The convolution error
    shrinks with the spacing: about 1e-4 of the value at kT / 100 (toy model, 24x24 mesh)."""
    E = np.asarray(E, float)
    asked = np.min(np.diff(E)) if len(E) > 1 else 0.01
    lo, hi = E.min() - 10 * kT, E.max() + 10 * kT
    if kT <= 0:
        return E.copy()
    step = min(asked, kT / 100)
    if (hi - lo) / step + 1 > max_points:
        step = (hi - lo) / (max_points - 1)
        if step > min(asked, kT / 20):
            raise ValueError(f"WannierBerri: the energy grid would need more than {max_points} points (kT = {kT:g} eV "
                             f"over {E.max() - E.min():g} eV); use a narrower range or a larger kT")
    n = int(np.ceil((hi - lo) / step)) + 1
    return np.linspace(lo, hi, max(n, 2))


class NotEnoughMemory(ValueError):
    """A WannierBerri run that cannot fit the worker's memory, said before it starts (a ValueError: the job's own
    message, not an internal error)."""


