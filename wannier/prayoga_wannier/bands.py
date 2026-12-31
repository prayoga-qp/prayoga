# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The band plot of a run: the Wannier model's bands along the DFT run's path next to the DFT bands
(``wannier_bands.json``, format ``prayoga-wannier-bands``). Route A writes it from the DFT run's XML; a restart
recomputes the model's part on the k-points of the previous file. Energies relative to E_F (eV).

Route B (W4c) has no DFT bands along a path: the path is the .win's kpoint_path block or, without one, a standard
path of the structure (prayoga_tb.bands.default_path), and the DFT states shown are those of the .eig at the mesh
k-points that lie on the path (``dft.points``: per seed, x and energies) - exact there inside the frozen window."""
from __future__ import annotations

import json
import os
from typing import Mapping, Optional

import numpy as np

from prayoga_tb.wannier90 import from_wannier

from .quality import model_bands
from prayoga_branding.formats import same_format

BANDS_FILE = "wannier_bands.json"
FORMAT = "prayoga-wannier-bands"
MARGIN_EV = 2.0                     # DFT bands kept: those within this of the model's energy range


def dft_path_bands(xml_path: str, qe_recipe: Optional[Mapping], lattice) -> dict:
    """The DFT bands along the recipe's path: {"k_frac", "x", "ticks", "lsda", "energies" | "up" / "down"} (eV, absolute)."""
    import prayoga_dft.qe_results as QR
    from .runner import read_path_bands
    b = read_path_bands(xml_path, lattice)
    try:
        q = QR.read_bands_xml(xml_path, qe_recipe)
        x, ticks = list(map(float, q["x"])), [[float(t[0]), str(t[1])] for t in q["ticks"]]
    except Exception:  # noqa: BLE001  (no axis from the recipe: plain distance in fractional units)
        kf = np.asarray(b["k_frac"], float)
        x = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(kf, axis=0), axis=1))]).tolist() if len(kf) else []
        ticks = []
    out = {"k_frac": np.asarray(b["k_frac"], float).tolist(), "x": x, "ticks": ticks, "lsda": bool(b["lsda"])}
    for key in ("energies", "up", "down"):
        if key in b:
            out[key] = np.asarray(b[key], float).tolist()
    return out


def _read(path: str) -> Optional[str]:
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _channel_of(seed: str, spin: str) -> Optional[str]:
    if spin != "collinear":
        return None
    return "up" if seed.endswith("_up") else "down"


def band_plot(workdir: str, seeds: list, spin: str, efermi: float, dft: Mapping, *,
              windows: Optional[Mapping] = None, hop_cutoff: float = 0.0, max_range: Optional[float] = None) -> dict:
    """The plot data: the model of each seed (its _hr.dat, .wout, _wsvec.dat in workdir) on the DFT path's k-points.
    dft: as dft_path_bands gives it (absolute energies), or the "dft" part of an earlier plot (relative, with
    "relative": True). Returns the json-ready plot; write_band_plot saves it."""
    kf = np.asarray(dft["k_frac"], float)
    rel = bool(dft.get("relative"))
    shift = 0.0 if rel else float(efermi)
    model, lo, hi = {}, np.inf, -np.inf
    for s in seeds:
        hr = _read(os.path.join(workdir, s + "_hr.dat"))
        if hr is None:
            continue
        m = from_wannier(hr, wout=_read(os.path.join(workdir, s + ".wout")),
                         wsvec=_read(os.path.join(workdir, s + "_wsvec.dat")),
                         spin="spinor" if spin == "spinor" else "none", efermi=efermi, hop_cutoff=hop_cutoff,
                         max_range=max_range)
        E = model_bands(m, kf) if len(kf) else np.zeros((0, 0))
        if E.size:
            lo, hi = min(lo, float(E.min())), max(hi, float(E.max()))
        model[s] = np.round(E, 4).T.tolist()                 # per band: its energies along the path

    def crop(E):
        E = np.asarray(E, float) - shift
        if not E.size:
            return []
        keep = [b for b in range(E.shape[1]) if E[:, b].min() <= hi + MARGIN_EV and E[:, b].max() >= lo - MARGIN_EV]
        return np.round(E[:, keep], 4).T.tolist()
    keys = ("up", "down") if dft.get("lsda") else ("energies",)
    d = {"k_frac": kf.tolist(), "x": list(dft.get("x") or []), "ticks": list(dft.get("ticks") or []),
         "lsda": bool(dft.get("lsda")), "relative": True}
    for k in keys:
        if k in dft:                                         # an earlier plot's DFT bands are kept as they were
            d[k] = list(dft[k]) if rel else crop(dft[k])
    for k in ("points", "source"):                         # route B: the mesh states on the path, kept as they were
        if k in dft:
            d[k] = dft[k]
    return {"format": FORMAT, "version": 1, "efermi_eV": efermi, "spin": spin, "seeds": list(model),
            "channels": {s: _channel_of(s, spin) for s in model}, "windows": dict(windows) if windows else None,
            "dft": d, "model": model}


def win_path(win_text: str) -> Optional[list]:
    """The .win's kpoint_path block as labelled points ([(label, k_frac)], None between segments that do not join),
    or None."""
    from .win import parse_win_block
    block = parse_win_block(win_text or "", "kpoint_path")
    if not block:
        return None
    out, last = [], None
    for ln in block:
        t = ln.split()
        if len(t) < 8:
            continue
        a, ka, b, kb = t[0], np.array(t[1:4], float), t[4], np.array(t[5:8], float)
        if last is None or last[0] != a or not np.allclose(last[1], ka):
            if out:
                out.append(None)
            out.append((_label(a), ka))
        out.append((_label(b), kb))
        last = (b, kb)
    return out or None


def _label(s: str) -> str:
    return "Γ" if s.upper() in ("G", "GAMMA", "\\GAMMA") else s


def mesh_on_path(k_mesh: np.ndarray, energies: np.ndarray, points: list, lattice, tol: float = 1e-6) -> dict:
    """The mesh k-points that lie on the path through ``points`` (as prayoga_tb.bands.kpath takes them; up to a
    reciprocal lattice vector): {"x": [...], "energies": [[bands at that x], ...]} - x as kpath measures it."""
    rec = 2 * np.pi * np.linalg.inv(np.asarray(lattice, float)).T
    segs, cur = [], []
    for item in points:
        if item is None:
            if cur:
                segs.append(cur)
            cur = []
        else:
            cur.append(np.asarray(item[1], float))
    if cur:
        segs.append(cur)
    shifts = np.array([[i, j, k] for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)], float)
    xs, es, x0 = [], [], 0.0
    seen = set()
    for seg in segs:
        for f, g in zip(seg[:-1], seg[1:]):
            d = g - f
            L = float(np.linalg.norm(d @ rec))
            dd = float(d @ d)
            for n, k in enumerate(np.asarray(k_mesh, float)):
                for G in shifts:
                    r = k + G - f
                    t = float(r @ d) / dd if dd > 0 else 0.0
                    if -tol <= t <= 1 + tol and np.linalg.norm(r - t * d) < 1e-5:
                        x = round(x0 + t * L, 8)
                        if (x, n) not in seen:
                            seen.add((x, n))
                            xs.append(x)
                            es.append(np.asarray(energies[n], float))
                        break
            x0 += L
    order = np.argsort(xs, kind="stable")
    return {"x": [float(xs[i]) for i in order], "energies": [np.round(es[i], 4).tolist() for i in order]}


def structure_path(model) -> Optional[list]:
    """The standard path of the model's structure (Setyawan and Curtarolo, as the DFT module chooses it: on the
    standard primitive cell, carried over to the model's cell); for a 2D material only its in-plane part. None when
    it cannot be made (then prayoga_tb.bands.default_path)."""
    try:
        import warnings
        import prayoga_dft.qe_structure as QS
        from pymatgen.core import Lattice, Structure
        from pymatgen.symmetry.analyzer import SpacegroupAnalyzer
        used = Structure(Lattice(np.asarray(model.lattice, float)), list(model.species), np.asarray(model.frac_coords))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            prim = SpacegroupAnalyzer(used, symprec=QS.SYMPREC).get_primitive_standard_structure()
            pts, path = QS.special_kpoints(used, prim)
        reach = getattr(model, "reach", None)               # a 2D material: no hoppings along its vacuum
        vac = [a for a in range(3) if reach is not None and reach[a] <= 0]
        out = []
        for branch in path:
            cur = []
            for lab in branch:
                f = np.asarray(pts[lab], float)
                if vac and any(abs(f[a]) > 1e-6 for a in vac):
                    if len(cur) > 1:
                        out += ([None] if out else []) + cur
                    cur = []
                    continue
                cur.append((_label(lab.replace("\\Gamma", "Γ")), f))
            if len(cur) > 1:
                out += ([None] if out else []) + cur
        return out or None
    except Exception:  # noqa: BLE001
        return None


def files_band_plot(workdir: str, seeds: list, spin: str, efermi: float, *, win_text: str, mesh_bands: Mapping,
                    model, windows: Optional[Mapping] = None, hop_cutoff: float = 0.0,
                    max_range: Optional[float] = None) -> dict:
    """Route B's plot: the model along the .win's kpoint_path (or a standard path of the model's structure), with
    the .eig's states at the mesh k-points on the path (relative to E_F)."""
    from prayoga_tb.bands import default_path, kpath
    own = win_path(win_text)
    pts = own or structure_path(model) or default_path(model)
    path = kpath(model, pts)
    dft = {"k_frac": np.asarray(path["k_frac"]).tolist(), "x": np.asarray(path["x"]).tolist(),
           "ticks": [[float(x), str(lab)] for x, lab in path["ticks"]], "lsda": False, "relative": True,
           "source": "win" if own else "structure"}
    plot = band_plot(workdir, seeds, spin, efermi, dft, windows=windows, hop_cutoff=hop_cutoff, max_range=max_range)
    plot["dft"]["points"] = {s: mesh_on_path(mb["k_frac"], np.asarray(mb["energies"], float) - efermi, pts,
                                             model.lattice)
                             for s, mb in (mesh_bands or {}).items()}
    return plot


def write_band_plot(workdir: str, plot: Mapping) -> str:
    path = os.path.join(workdir, BANDS_FILE)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plot, fh)
    return path


def load_band_plot(path: str) -> Optional[dict]:
    try:
        with open(path, encoding="utf-8") as fh:
            p = json.load(fh)
    except (OSError, ValueError):
        return None
    return p if isinstance(p, dict) and same_format(p.get("format"), FORMAT) else None
