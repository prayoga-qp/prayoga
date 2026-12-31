# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Figures of results for downloads and papers: one image per plotted view, drawn on the server (or the command line)
with matplotlib from the same views the web page plots - not a screenshot of the page.

    from prayoga_core import figures as FG
    paths = FG.render_view(view, "out/1_electronic_dos_1_density_of_states",
                           footer=FG.footer(calculation="Density of states", recipe="NiO", model="0fe3fd2c5ac2bf56"))
    # -> [".../1_electronic_dos_1_density_of_states.png", "....svg"]

Views (the Properties result schema, which every product's adapter produces): ``curve`` (x and named series; extras
``ticks``, ``marker_x``, ``bands_from``, per-series ``error`` and ``axis`` 2 with ``y2_label``), ``bands`` (``x``,
``energies`` (nk, nb), ``ticks``, ``window``, ``y_label``), ``map`` (``kx``, ``ky``, ``values``, ``label``,
``symmetric``, ``outline``), ``lines`` (``lines`` [{name, x, y}], ``x_label``, ``y_label``, ``outline``, ``cell``,
``equal_aspect``), ``heatmap`` (``x`` / ``y`` axes {label, values}, ``z`` rows over y, ``label``, ``symmetric``). Bands may carry
``sets`` (several band sets on one path - DFT and a model - each {name, energies, color?, linestyle?}), ``colors``
({energies, values, label, vmin, vmax}: states coloured by a value, grey where it is undefined) and ``note`` (a box in
the corner, e.g. the RMSE), ``points`` ({name, x, y}: single states as open circles) and ``shade`` ([lo, hi]: an energy
window); curves ``y_log`` / ``x_log``, ``hlines`` ([{y, label}]) and series with ``markers`` (points only). Any
plotted view may carry ``x_range`` / ``y_range`` ([lo, hi]): the axes as the reader zoomed them.
``table`` views are not drawn (their CSV is the result). ``render_view`` returns [] for them.

Style: light theme; every series has its own line style (and markers on short curves) as well as its colour, so a
figure stays readable printed in grey; PNG at 300 dpi for sharing and SVG (text kept as text) for papers; a small
footer line under the plot (calculation, recipe, model hash, project, run) keeps a shared figure traceable.
"""
from __future__ import annotations

import math
import os
from typing import Iterable, Optional, Sequence

import numpy as np

PLOT_TYPES = ("curve", "bands", "map", "lines", "heatmap")
FORMATS = ("png", "svg")
DPI = 300
COLORS = ["#2e213e", "#eb6834", "#2a78d6", "#1baf7a", "#e87ba4", "#eda100", "#4a3aa7", "#e34948", "#008300", "#7d7d85"]
DASHES = ["-", "--", "-.", ":", (0, (5, 1.5, 1, 1.5, 1, 1.5)), (0, (8, 2)), (0, (1, 1)), (0, (3, 1, 1, 1)),
          (0, (6, 2, 2, 2)), (0, (2, 2))]
MARKERS = ["o", "s", "^", "D", "v", "x", "+", "P", "*", "<"]
# glyphs the default font may lack, written so that every figure renders without a missing-glyph box
_REPLACE = {"⟨": "<", "⟩": ">", "′": "'", "↑": "up", "↓": "down"}


def plotted(view: dict) -> bool:
    """Whether a view becomes a figure (every type but tables)."""
    return view.get("type") in PLOT_TYPES


def footer(*, calculation: str = "", recipe: Optional[str] = None, model: Optional[str] = None,
           project: Optional[str] = None, run: Optional[str] = None, extra: Sequence[str] = ()) -> str:
    """The footer line: 'PRAYOGA · <calculation> · recipe <name> · model <hash> · project <name> · run <id>'."""
    parts = ["PRAYOGA"] + ([calculation] if calculation else [])
    if recipe:
        parts.append(f"recipe {recipe}")
    if model:
        parts.append(f"model {str(model)[:16]}")
    if project:
        parts.append(f"project {project}")
    if run:
        parts.append(f"run {str(run)[:12]}")
    parts += [x for x in extra if x]
    return " · ".join(parts)


def _text(s) -> str:
    s = "" if s is None else str(s)
    for a, b in _REPLACE.items():
        s = s.replace(a, b)
    return s.replace("$", r"\$")


def _style(i: int, n_points: int) -> dict:
    return {"color": COLORS[i % len(COLORS)], "linestyle": DASHES[i % len(DASHES)],
            "marker": MARKERS[i % len(MARKERS)] if n_points < 40 else None, "markersize": 3.5}


def _arr(values) -> np.ndarray:
    return np.array([np.nan if v is None else v for v in values], dtype=float)


def _breaks(x, *ys):
    """x and ys with a NaN between two points at the same x (a jump in a k-path, "X|M"), so no line crosses it."""
    x = np.asarray(x, float)
    cut = np.nonzero(np.diff(x) == 0)[0] + 1
    if not cut.size:
        return (x,) + tuple(np.asarray(y, float) for y in ys)
    out = [np.insert(x, cut, np.nan)]
    for y in ys:
        y = np.asarray(y, float)
        out.append(np.insert(y, cut, np.nan, axis=0))
    return tuple(out)


def _ticks(ax, ticks):
    if not ticks:
        return
    xs = [float(t[0]) for t in ticks]
    for x in xs:
        ax.axvline(x, color="#cccccc", lw=0.8, zorder=0)
    ax.set_xticks(xs)
    ax.set_xticklabels([_text(t[1]) for t in ticks])
    ax.set_xlim(xs[0], xs[-1])


def _curve(fig, ax, v):
    x = _arr(v["x"]["values"])
    series = v.get("series") or []
    first_band = v.get("bands_from", len(series))
    many = len(series) - first_band > 8
    ax2 = None
    handles = []
    for i, s in enumerate(series):
        y = _arr(s["values"])
        if s.get("error") is None:
            xs, y = _breaks(x, y)
        else:
            xs = x
        per_band = i >= first_band
        st = _style(i, len(x))
        kw = dict(color=st["color"], linestyle=":" if per_band else st["linestyle"], lw=0.8 if per_band else 1.4,
                  marker=None if per_band else st["marker"], markersize=st["markersize"],
                  label=None if per_band and many else _text(s.get("name")))
        if s.get("markers"):                             # points only (e.g. the decay of the hoppings)
            kw.update(linestyle="none", marker=st["marker"] or "o", markersize=3)
        target = ax
        if s.get("axis") == 2:
            ax2 = ax2 or ax.twinx()
            target = ax2
        if s.get("error") is not None:
            h = target.errorbar(xs, y, yerr=_arr(s["error"]), capsize=2, elinewidth=0.7, **kw)
        else:
            (h,) = target.plot(xs, y, **kw)
        if kw["label"]:
            handles.append(h)
    if v.get("marker_x") is not None:
        ax.axvline(float(v["marker_x"]), color="#999999", ls="--", lw=0.8)
    for hl in v.get("hlines") or []:
        h = ax.axhline(float(hl["y"]), color="#eb6834", ls="--", lw=0.8, label=_text(hl.get("label")) or None)
        if hl.get("label"):
            handles.append(h)
    _ticks(ax, v.get("ticks"))
    if not v.get("ticks"):
        ax.set_xlabel(_text(v["x"].get("label")))
    ax.set_ylabel(_text(v.get("y_label")))
    if v.get("y_log"):
        ax.set_yscale("log")
    if v.get("x_log"):
        ax.set_xscale("log")
    if ax2 is not None:
        ax2.set_ylabel(_text(v.get("y2_label")))
    if len(handles) > 1 or (handles and v.get("hlines")):
        ax.legend(handles=handles, fontsize=7, frameon=False, ncol=min(4, len(handles)),
                  loc="upper center", bbox_to_anchor=(0.5, -0.16 if not v.get("ticks") else -0.08))
    if many:
        ax.text(0.99, 0.01, f"{len(series) - first_band} per-band series dotted, unlabelled (names in the CSV)",
                transform=ax.transAxes, ha="right", va="bottom", fontsize=6, color="#777777")


def _grid(rows) -> np.ndarray:
    return np.array([[np.nan if e is None else e for e in row] for row in rows], dtype=float)


def _bands(fig, ax, v):
    x = _arr(v["x"])
    sets = v["sets"] if "sets" in v else [{"name": None, "energies": v["energies"]}]
    handles = []
    for i, st in enumerate(sets):
        E = _grid(st["energies"])
        if E.ndim != 2 or not E.size:
            continue
        xs, E = _breaks(x, E)
        one = len(sets) == 1 and not v.get("colors")
        color = st.get("color") or ("#2e213e" if one else COLORS[i % len(COLORS)])
        lines = ax.plot(xs, E, color="#bbbbbb" if v.get("colors") else color, lw=1.0 if one else 1.3,
                        linestyle=st.get("linestyle") or ("-" if one else DASHES[i % len(DASHES)]))
        if st.get("name") and lines:
            lines[0].set_label(_text(st["name"]))
            handles.append(lines[0])
    pts = v.get("points")
    if pts and pts.get("x"):                             # DFT states at k-points on the path (open circles)
        h = ax.scatter(_arr(pts["x"]), _arr(pts["y"]), s=14, facecolors="none", edgecolors="#2e213e", linewidths=0.7,
                       label=_text(pts.get("name")))
        handles.append(h)
    if v.get("shade"):                                   # an energy window (Wannier90's frozen window)
        lo, hi = (float(e) for e in v["shade"])
        ax.axhspan(lo, hi, color="#2a78d6", alpha=0.08, lw=0, label=_text(v.get("shade_label")) or None)
    c = v.get("colors")
    if c:                                                # states coloured by a value (<sigma>): grey where undefined
        E, C = _grid(c["energies"]), _grid(c["values"])
        X = np.broadcast_to(x[:, None], E.shape)
        ok = np.isfinite(E) & np.isfinite(C)
        grey = np.isfinite(E) & ~np.isfinite(C)
        if grey.any():
            ax.scatter(X[grey], E[grey], s=4, color="#9a9a9a", linewidths=0, label="spin not defined")
        sc = ax.scatter(X[ok], E[ok], c=C[ok], s=6, cmap="RdBu", vmin=c.get("vmin", -1), vmax=c.get("vmax", 1),
                        linewidths=0)
        cb = fig.colorbar(sc, ax=ax, shrink=0.85)
        cb.set_label(_text(c.get("label")))
    if handles:
        ax.legend(handles=handles, fontsize=7, frameon=False, ncol=min(4, len(handles)), loc="upper center",
                  bbox_to_anchor=(0.5, -0.08))
    if v.get("note"):
        ax.text(0.01, 0.99, _text(v["note"]), transform=ax.transAxes, ha="left", va="top", fontsize=7,
                bbox={"boxstyle": "round,pad=0.3", "facecolor": "#fcfcfb", "edgecolor": "#dddddd"})
    ax.axhline(0.0, color="#999999", ls="--", lw=0.6)
    _ticks(ax, v.get("ticks"))
    if v.get("window"):
        ax.set_ylim(*[float(w) for w in v["window"]])
    ax.set_ylabel(_text(v.get("y_label") or "E − E_F (eV)"))


def _vrange(values, symmetric):
    finite = np.abs(values[np.isfinite(values)])
    vmax = float(np.quantile(finite, 0.99)) if finite.size else 1.0     # robust against spikes, as the web plot
    vmax = max(vmax, 1e-12)
    return (-vmax, vmax) if symmetric else (None, None)


def _outline(ax, pts, **kw):
    if pts:
        p = np.asarray(pts, float)
        ax.plot(p[:, 0], p[:, 1], **kw)


def _map(fig, ax, v):
    kx, ky, val = _arr(v["kx"]), _arr(v["ky"]), _arr(v["values"])
    sym = bool(v.get("symmetric"))
    lo, hi = _vrange(val, sym)
    n = max(1, int(math.sqrt(len(val))))
    sc = ax.scatter(kx, ky, c=val, cmap="RdBu_r" if sym else "viridis", vmin=lo, vmax=hi, marker="s",
                    s=max(2.0, min(40.0, (320.0 / n) ** 2 / 4)), linewidths=0)
    _outline(ax, v.get("outline"), color="#555555", lw=0.8)
    ax.set_aspect("equal", adjustable="datalim")
    ax.set_xlabel("kx (1/Å)")
    ax.set_ylabel("ky (1/Å)")
    cb = fig.colorbar(sc, ax=ax, shrink=0.85)
    cb.set_label(_text(v.get("label")))


def _heatmap(fig, ax, v):
    x, y = _arr(v["x"]["values"]), _arr(v["y"]["values"])
    z = np.array([[np.nan if e is None else e for e in row] for row in v["z"]], dtype=float)
    sym = bool(v.get("symmetric"))
    lo, hi = _vrange(z.ravel(), sym)
    im = ax.pcolormesh(x, y, z, cmap="RdBu_r" if sym else "viridis", vmin=lo, vmax=hi, shading="auto")
    ax.set_xlabel(_text(v["x"].get("label")))
    ax.set_ylabel(_text(v["y"].get("label")))
    cb = fig.colorbar(im, ax=ax, shrink=0.85)
    cb.set_label(_text(v.get("label")))


def _lines(fig, ax, v):
    names = []
    for ln in v.get("lines") or []:
        b = str(ln["name"]).split(" (")[0]
        if b not in names:
            names.append(b)
    shown = set()
    for ln in v.get("lines") or []:
        b = str(ln["name"]).split(" (")[0]
        i = names.index(b)
        ax.plot(_arr(ln["x"]), _arr(ln["y"]), color=COLORS[i % len(COLORS)], linestyle=DASHES[i % len(DASHES)],
                lw=1.2, label=None if b in shown else _text(b))
        shown.add(b)
    _outline(ax, v.get("outline"), color="#555555", lw=0.8)
    _outline(ax, v.get("cell"), color="#999999", lw=0.8, ls=":")
    if v.get("equal_aspect"):
        ax.set_aspect("equal", adjustable="datalim")
    ax.set_xlabel(_text(v.get("x_label")))
    ax.set_ylabel(_text(v.get("y_label")))
    if 1 < len(names) <= 20:
        ax.legend(fontsize=7, frameon=False, ncol=min(5, len(names)), loc="upper center", bbox_to_anchor=(0.5, -0.14))


DRAW = {"curve": _curve, "bands": _bands, "map": _map, "lines": _lines, "heatmap": _heatmap}


def render_view(view: dict, stem: str, *, footer: str = "", formats: Iterable[str] = FORMATS,
                dpi: int = DPI) -> list:
    """Draw one view and write <stem>.png / <stem>.svg; returns the paths written ([] for a table)."""
    if not plotted(view):
        return []
    import matplotlib
    matplotlib.use("Agg", force=False)
    import matplotlib.pyplot as plt
    rc = {"font.size": 9, "axes.titlesize": 10, "axes.labelsize": 9, "axes.linewidth": 0.8, "svg.fonttype": "none",
          "svg.hashsalt": "prayoga", "figure.facecolor": "white", "axes.facecolor": "white",
          "axes.edgecolor": "#333333", "axes.grid": False, "legend.handlelength": 3.0}
    square = view["type"] in ("map", "lines") and (view["type"] == "map" or view.get("equal_aspect"))
    with plt.rc_context(rc):
        fig, ax = plt.subplots(figsize=(5.6, 5.0) if square else (6.4, 4.2))
        try:
            DRAW[view["type"]](fig, ax, view)
            for rng, setter in (("x_range", ax.set_xlim), ("y_range", ax.set_ylim)):   # a zoomed view (Freeze & Attach)
                if view.get(rng):
                    setter(*[float(r) for r in view[rng]])
            ax.set_title(_text(view.get("title")))
            fig.tight_layout(rect=(0, 0.035 if footer else 0, 1, 1))
            if footer:
                fig.text(0.01, 0.008, _text(footer), fontsize=5.5, color="#666666", ha="left", va="bottom")
            os.makedirs(os.path.dirname(os.path.abspath(stem)), exist_ok=True)
            out = []
            for fmt in formats:
                path = f"{stem}.{fmt}"
                meta = {"Software": "PRAYOGA (matplotlib)"} if fmt == "png" else {"Date": None, "Creator": "PRAYOGA"}
                fig.savefig(path, format=fmt, dpi=dpi, metadata=meta)
                out.append(path)
            return out
        finally:
            plt.close(fig)


def save_figure(fig, stem: str, *, footer: str = "", formats: Iterable[str] = FORMATS, dpi: int = DPI) -> list:
    """Save a matplotlib figure drawn elsewhere (NEGF Transport's own plots) the way render_view saves its figures:
    <stem>.png at 300 dpi and <stem>.svg (text as text), with the footer line under the plot. ``stem`` may end in
    .png (the old file name): the extension is dropped. Returns the paths."""
    import matplotlib.pyplot as plt
    if stem.lower().endswith((".png", ".svg")):
        stem = stem[:-4]
    if footer:
        fig.subplots_adjust(bottom=max(fig.subplotpars.bottom, 0.12))
        fig.text(0.01, 0.006, _text(footer), fontsize=5.5, color="#666666", ha="left", va="bottom")
    out = []
    with plt.rc_context({"svg.fonttype": "none", "svg.hashsalt": "prayoga"}):
        for fmt in formats:
            path = f"{stem}.{fmt}"
            fig.savefig(path, format=fmt, dpi=dpi,
                        metadata={"Software": "PRAYOGA (matplotlib)"} if fmt == "png" else {"Date": None})
            out.append(path)
    return out

