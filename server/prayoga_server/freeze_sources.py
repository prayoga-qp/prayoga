# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""What a run offers to Freeze & Attach (classes, the A7 stack-test findings of 13 Dec):

- **figures**: the run's drawn figures (the "Download figures" zip: PNG + SVG per plotted view, the same renderer and
  look); a run without them gets them drawn on the server first (figures.make_for_job), as "Make figures" does;
- **quantities**: the result's named values with units first - the calculators' summaries ("Band gap", "1.83 eV") and
  the scalar numbers of the result that are results - and, apart, the bookkeeping (versions, inputs, timings, costs)
  as "parameters (advanced)";
- **tables**: the run's views as tables (curves: x and the series; bands: k and one column per band, with the k-point
  labels; tables as they are; heat maps), so a value without its own scalar - a band energy at a k-point - can be
  frozen with its place (table, row, column).
"""
from __future__ import annotations

import io
import math
import re
import zipfile
from typing import Optional

ADVANCED_KEYS = {"version", "versions", "inputs", "input", "params", "parameters", "seconds", "elapsed", "elapsed_s",
                 "timing", "timings", "cost_estimate", "cost", "conventions", "engine_info", "model", "meta", "settings",
                 "options", "config", "progress", "threads", "cpu_seconds", "wall_s", "format", "n_jobs", "workers"}
UNIT_SUFFIX = [("_meV", "meV"), ("_eV", "eV"), ("_mev", "meV"), ("_ev", "eV"), ("_K", "K"), ("_nm", "nm"),
               ("_A", "Å"), ("_ang", "Å"), ("_Ang", "Å"), ("_S_cm", "S/cm"), ("_Scm", "S/cm"), ("_s", "s"),
               ("_T", "T"), ("_GPa", "GPa"), ("_V", "V"), ("_uA", "µA"), ("_A_m", "A/m"), ("_me", "mₑ"),
               ("_m0", "m₀"), ("_percent", "%")]
NUMBER = re.compile(r"^\s*([-+−]?\d+(?:[.,]\d+)?(?:[eE][-+−]?\d+)?)\s*(.*?)\s*$")
MAX_QUANTITIES = 200
MAX_ROWS = 5000


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _unit_of(name: str) -> str:
    for suffix, unit in UNIT_SUFFIX:
        if name.endswith(suffix):
            return unit
    return ""


def _label(path: str) -> str:
    last = re.split(r"[.\[]", path)
    words = [w.rstrip("]") for w in last if w and not w.rstrip("]").isdigit()]
    name = words[-1] if words else path
    for suffix, _ in UNIT_SUFFIX:
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    return name.replace("_", " ").strip().capitalize() or path


def parse_value(text: str) -> Optional[tuple]:
    """"1.83 eV" -> (1.83, "eV"); None for text without a leading number."""
    m = NUMBER.match(str(text))
    if not m:
        return None
    try:
        v = float(m.group(1).replace("−", "-").replace(",", "."))
    except ValueError:
        return None
    return v, m.group(2)


def runs_of_result(result) -> list:
    """(calculation title, result part) pairs: Properties-style {"results": [...]} or the result itself."""
    if isinstance(result, dict) and isinstance(result.get("results"), list):
        return [((r.get("calculator") or {}).get("title") or f"Calculation {i + 1}", r, f"results[{i}]")
                for i, r in enumerate(result["results"]) if isinstance(r, dict)]
    return [("", result if isinstance(result, dict) else {}, "")]


def quantities(result) -> tuple:
    """(quantities, advanced): [{path, label, value, unit, calculation}] - the named results first (summaries, then
    scalar numbers that are not bookkeeping) - and [{path, value}] for versions, inputs, timings and the like."""
    named, advanced, seen = [], [], set()
    for title, part, prefix in runs_of_result(result):
        for i, row in enumerate(part.get("summary") or []):
            if isinstance(row, (list, tuple)) and len(row) == 2:
                pv = parse_value(row[1])
                if pv is not None:
                    path = f"{prefix}.summary[{i}]" if prefix else f"summary[{i}]"
                    named.append({"path": path, "label": str(row[0]), "value": pv[0], "unit": pv[1],
                                  "calculation": title})
                    seen.add(path)

        def walk(v, path, adv):
            if len(named) + len(advanced) > MAX_QUANTITIES * 2:
                return
            key = re.split(r"[.\[]", path)[-1].rstrip("]") if path else ""
            adv = adv or key in ADVANCED_KEYS or key.endswith(("_version", "_seconds", "_s_wall"))
            if _num(v):
                if adv:
                    advanced.append({"path": path, "value": v})
                else:
                    named.append({"path": path, "label": _label(path), "value": v, "unit": _unit_of(key),
                                  "calculation": title})
            elif isinstance(v, dict):
                for k, x in v.items():
                    if k in ("views", "summary", "files", "figures_file", "notes", "warnings"):
                        continue
                    walk(x, f"{path}.{k}" if path else str(k), adv)
            elif isinstance(v, list) and len(v) <= 10:
                for j, x in enumerate(v):
                    walk(x, f"{path}[{j}]", adv)
        walk(part, prefix, False)
    return named[:MAX_QUANTITIES], advanced[:MAX_QUANTITIES]


def value_at(result, path: str):
    """The value at ``path`` (a number, or a summary entry's number); KeyError when there is none."""
    for q in quantities(result)[0] + quantities(result)[1]:
        if q["path"] == path:
            return q["value"], q.get("unit", ""), q.get("label", path)
    raise KeyError(path)


# == tables ===========================================================================================================
def views_of(result) -> list:
    """[(table id, calculation title, view)] for every view of the result."""
    out = []
    for title, part, prefix in runs_of_result(result):
        for n, v in enumerate(part.get("views") or []):
            if isinstance(v, dict) and v.get("type"):
                out.append((f"view:{prefix}:{n}", title, v))
    return out


def view_table(v: dict) -> Optional[tuple]:
    """(headers, rows, row labels) of a view, as its CSV has them (prayoga_properties save_result); None for views
    without a table (lines, maps)."""
    t = v.get("type")
    if t == "curve":
        head = [v["x"].get("label") or "x"] + [s.get("name") or f"series {i + 1}" for i, s in enumerate(v["series"])]
        rows = [list(r) for r in zip(v["x"]["values"], *[s["values"] for s in v["series"]])]
        return head, rows, [None] * len(rows)
    if t == "bands":
        blocks = _band_blocks(v)
        head = ["k (1/Å)"] + [f"{name + ' ' if name else ''}band {b}" for name, E in blocks for b in range(len(E[0]) if E else 0)]
        ticks = {}
        for tk in v.get("ticks") or []:
            if isinstance(tk, (list, tuple)) and len(tk) == 2:
                ticks[float(tk[0])] = str(tk[1])
            elif isinstance(tk, dict) and "x" in tk:
                ticks[float(tk["x"])] = str(tk.get("label", ""))
        rows = [[x] + [e for _, E in blocks for e in E[i]] for i, x in enumerate(v["x"])]
        labels = [ticks.get(float(x)) for x in v["x"]]
        return head, rows, labels
    if t == "table":
        return list(v.get("headers") or []), [list(r) for r in v.get("rows") or []], [None] * len(v.get("rows") or [])
    if t == "heatmap":
        head = [f"{v['y'].get('label', 'y')} \\ {v['x'].get('label', 'x')}"] + list(v["x"]["values"])
        rows = [[y] + list(z) for y, z in zip(v["y"]["values"], v["z"])]
        return head, rows, [None] * len(rows)
    return None


def _band_blocks(v: dict) -> list:
    """The energies of a bands view as [(set name, (nk, nb))]: the view's own, its sets (DFT and a model; spin up and
    down), or its colours' states."""
    if v.get("energies"):
        return [("", v["energies"])]
    if v.get("sets"):
        return [(str(st.get("name") or ""), st["energies"]) for st in v["sets"] if st.get("energies")]
    if (v.get("colors") or {}).get("energies"):
        return [("", v["colors"]["energies"])]
    return []


def csv_table(data: bytes) -> tuple:
    import csv
    text = data.decode("utf-8", errors="replace")
    first = text.splitlines()[0] if text else ""
    dialect = "excel-tab" if "\t" in first else "excel"
    rows = list(csv.reader(io.StringIO(text), dialect=dialect))
    if not rows:
        return [], [], []
    body = [[_cell(c) for c in r] for r in rows[1:MAX_ROWS + 1]]
    return rows[0], body, [None] * len(body)


def _cell(c: str):
    pv = parse_value(c)
    return pv[0] if pv is not None and not pv[1] else c


# == figures ==========================================================================================================
def zip_figures(data: bytes) -> list:
    """[(png member, svg member or None)] in a figures zip."""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = set(zf.namelist())
        return [(n, n[:-4] + ".svg" if n[:-4] + ".svg" in names else None) for n in sorted(names)
                if n.lower().endswith(".png")]


def zip_member(data: bytes, name: str) -> bytes:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return zf.read(name)


# == a view as the reader sees it (Freeze & Attach from the plot's toolbar) ============================================
def apply_view_state(v: dict, state: dict) -> tuple:
    """The stored view with the reader's state applied - axis ranges, the series (curves) or bands shown - and that
    state as kept in the provenance. Only those keys are taken; the data always come from the stored result.
    ValueError for a state that does not fit the view."""
    import copy
    out = copy.deepcopy(v)
    kept: dict = {}
    for rng in ("x_range", "y_range"):
        r = state.get(rng)
        if r is None:
            continue
        if not (isinstance(r, (list, tuple)) and len(r) == 2 and all(_num(x) for x in r) and float(r[0]) < float(r[1])):
            raise ValueError(f"{rng}: two numbers, the first smaller")
        out[rng] = kept[rng] = [float(r[0]), float(r[1])]
    names = state.get("series")
    if names is not None:
        if v.get("type") != "curve":
            raise ValueError("series: only for curves")
        have = [x.get("name") for x in v.get("series") or []]
        bad = [n for n in names if n not in have]
        if bad or not names:
            raise ValueError(f"series: not in this plot: {bad}")
        out["series"] = [x for x in v["series"] if x.get("name") in names]
        kept["series"] = list(names)
    sets = state.get("sets")
    if sets is not None:
        have = [str(st.get("name")) for st in v.get("sets") or []]
        if v.get("type") != "bands" or not sets or any(n not in have for n in sets):
            raise ValueError(f"sets: some of {have}")
        out["sets"] = [st for st in out["sets"] if str(st.get("name")) in sets]
        kept["sets"] = list(sets)
    bands = state.get("bands")
    if bands is not None:
        if v.get("type") != "bands":
            raise ValueError("bands: only for band structures")
        blocks = _band_blocks(v)
        nb = len(blocks[0][1][0]) if blocks and blocks[0][1] else 0
        if not bands or any(not isinstance(b, int) or not 0 <= b < nb for b in bands):
            raise ValueError(f"bands: indices 0..{nb - 1}")
        pick = lambda E: [[row[b] for b in bands] for row in E] if E else E          # noqa: E731
        if out.get("energies"):
            out["energies"] = pick(out["energies"])
        for st in out.get("sets") or []:
            if st.get("energies") and len(st["energies"][0]) == nb:
                st["energies"] = pick(st["energies"])
        if out.get("colors"):
            out["colors"] = {**out["colors"], "energies": pick(out["colors"]["energies"]),
                             "values": pick(out["colors"]["values"])}
        if out.get("weights"):
            out["weights"] = {g: pick(w) for g, w in out["weights"].items()}
        if out.get("spin_z"):
            out["spin_z"] = pick(out["spin_z"])
        kept["bands"] = list(bands)
    mode = state.get("mode")
    if mode is not None:
        if v.get("type") != "bands" or mode not in ("plain", "weights", "spin"):
            raise ValueError("mode: plain, weights or spin, for band structures")
        energies = out.get("energies") or (out.get("colors") or {}).get("energies")
        if mode == "spin":
            if not out.get("spin_z"):
                raise ValueError("mode spin: this band structure has no <σz>")
            out["colors"] = {"energies": energies, "values": out["spin_z"], "label": "<σz>", "vmin": -1, "vmax": 1}
        elif mode == "weights":
            group = state.get("group")
            if not group or group not in (out.get("weights") or {}):
                raise ValueError(f"group: one of {sorted(out.get('weights') or {})}")
            out["colors"] = {"energies": energies, "values": out["weights"][group], "label": f"weight: {group}",
                             "vmin": 0, "vmax": 1}
            kept["group"] = group
        kept["mode"] = mode
    return out, kept


# == the views of a run, by product ===================================================================================
def negf_views(result: dict) -> list:
    """NEGF Transport results as figure views [(stem, view)]: what its result page plots (transmission, lead bands,
    I-V, transfer curves, field sweeps)."""
    r = result or {}
    name = r.get("name") or ""
    calc = r.get("calculation") or ""
    out = []
    if r.get("E") is not None and r.get("T") is not None and calc != "field_sweep":
        series = [{"name": "total", "values": r["T"]}]
        if r.get("T_up") is not None:
            series += [{"name": "spin up", "values": r["T_up"]}, {"name": "spin down", "values": r["T_down"]}]
        out.append(("transmission", {"type": "curve", "title": name or "Transmission",
                                     "x": {"label": "E − E_F (eV)", "values": r["E"]}, "series": series,
                                     "y_label": "Transmission T(E)"}))
    if r.get("k") is not None and r.get("bands") is not None:
        e = ((r.get("spec") or {}).get("energies") or {})
        out.append(("lead_bands", {"type": "bands", "title": name or "Lead bands", "x": r["k"], "energies": r["bands"],
                                   "ticks": [], "y_label": "E − E_F (eV)",
                                   **({"window": [e["min"], e["max"]]} if "min" in e and "max" in e else {})}))
    if r.get("V") is not None and r.get("I") is not None:
        out.append(("iv", {"type": "curve", "title": name or "I–V", "x": {"label": "Bias V (V)", "values": r["V"]},
                           "series": [{"name": "I (µA)", "values": [i * 1e6 for i in r["I"]]}],
                           "y_label": "Current I (µA)"}))
        if r.get("G") is not None:
            out.append(("conductance", {"type": "curve", "title": "Differential conductance",
                                        "x": {"label": "Bias V (V)", "values": r["V"]},
                                        "series": [{"name": "dI/dV (S)", "values": r["G"]}], "y_label": "dI/dV (S)"}))
    if r.get("Vg_V") is not None and r.get("log10_I") is not None:
        keep = [(x, y) for x, y in zip(r["Vg_V"], r["log10_I"]) if y is not None]
        out.append(("transfer_curve", {"type": "curve", "title": name or "Transfer curve",
                                       "x": {"label": "V_g (V)", "values": [x for x, _ in keep]},
                                       "series": [{"name": "log10(I_d)", "values": [y for _, y in keep]}],
                                       "y_label": "log10(I_d / A)"}))
    if calc == "field_sweep" and r.get("B") is not None:
        out.append(("field_sweep", {"type": "heatmap", "title": name or "Field sweep",
                                    "x": {"label": "E − E_F (eV)", "values": r["E"]},
                                    "y": {"label": "B (T)", "values": r["B"]}, "z": r["T"], "label": "T"}))
    return out


def views_for_job(job, storage=None, group=None) -> list:
    """[(table / view id, calculation title, view)] of a finished run: the views stored in its result (Properties),
    or the figure views its product draws from the stored result (SKFitter fits, DFT runs, NEGF Transport) - the same
    views as its figures and its result page."""
    out = views_of(job.result or {})
    kind = job.kind or ""
    try:
        if kind in ("skfitter.fit", "skfitter.load"):
            from .products.skfitter import figure_views
            out += [(f"fig:{stem}", "SKFitter fit", v) for stem, v in figure_views(dict(job.result or {}))]
        elif kind.startswith("negf."):
            out += [(f"fig:{stem}", f"NEGF Transport: {(job.result or {}).get('calculation', '')}", v)
                    for stem, v in negf_views(job.result or {})]
        if kind in ("dft.qe", "skfitter.qe", "dft.example"):
            out += _dft_views(job, storage)
        if kind in DFT_DATA_KINDS and ((job.result or {}).get("dft") or {}).get("cache_file"):
            out += dft_band_views(job, storage, group)
    except Exception:  # noqa: BLE001 - an old result of an unexpected shape: no views to freeze from
        pass
    return out


DFT_DATA_KINDS = ("skfitter.dft", "skfitter.qe", "dft.qe", "dft.example")   # results with DFT bands (api/skfitter)


def dft_band_views(job, storage=None, group=None) -> list:
    """The DFT band plot of the DFT screens (SKFitter's DFT step, a DFT run's bands tab) as figure views: fig:dft_bands
    (spin up and down as two sets for a magnet) and, for a magnet, fig:dft_bands_up / fig:dft_bands_down. Each
    spin's view carries the weight of one orbital on some atoms when ``group`` ("<atoms> <orbital>", e.g. "All pz" or
    "Mo d") names one - the "Single orbital" colouring, frozen with mode "weights". Energies from E_F, as the plot."""
    import os
    import tempfile
    import numpy as np
    from .db import session_factory
    from .models import StoredFile
    from .products import skfitter as K
    from .storage import get_storage
    storage = storage or get_storage()
    r = job.result or {}
    with session_factory()() as s:
        f = s.get(StoredFile, r["dft"]["cache_file"])
        if f is None or f.project_id != job.project_id or f.status != "ready":
            return []
        key, fid = f.key, f.id

    def load():
        with tempfile.TemporaryDirectory(prefix="prayoga-dft-") as tmp:
            path = os.path.join(tmp, "dft_cache.npz")
            storage.download_to(key, path)
            return K.dft_from_cache(path, r)
    dft = K.cached_dft(fid, load)
    meta = dft["meta"]
    x = [float(v) for v in dft["x"]]
    ticks = [[float(t), lab] for t, lab in zip(dft["ticks"], dft["tick_labels"])]
    rows = lambda E: np.round(np.asarray(E, float), 5).tolist()          # noqa: E731
    spins = ["up", "down"] if meta["magnetic"] and dft["E"].get("down") is not None else ["up"]
    weights = {}
    atoms, orbital = (str(group).split(" ", 1) + [""])[:2] if group else ("", "")
    names = list((meta.get("family_cols") or {}).keys()) + list(meta.get("orbital_names") or [])
    if group and dft.get("P") and atoms in ["All", *meta.get("elements", [])] and orbital in names:
        J = K._J()
        for sp in spins:
            if sp in dft["P"]:
                W, _ = J.projection_weights(dft, sp, atoms, "orbital", orbital)
                weights[sp] = {group: np.round(np.clip(np.asarray(W, float)[..., 0], 0, 1), 4).tolist()}
    base = {"type": "bands", "x": x, "ticks": ticks, "y_label": "E − E_F (eV)", "window": [-6.0, 6.0]}
    title = " · ".join(t for t in (meta.get("formula"), "DFT bands") if t)
    if len(spins) == 1:
        return [("fig:dft_bands", "DFT data", {**base, "title": title, "energies": rows(dft["E"]["up"]),
                                               **({"weights": weights["up"]} if "up" in weights else {})})]
    out = [("fig:dft_bands", "DFT data", {**base, "title": title, "sets": [
        {"name": "spin up", "energies": rows(dft["E"]["up"]), "color": "#2a78d6", "linestyle": "-"},
        {"name": "spin down", "energies": rows(dft["E"]["down"]), "color": "#d64545", "linestyle": "--"}]})]
    for sp in spins:
        out.append((f"fig:dft_bands_{sp}", "DFT data", {**base, "title": f"{title}, spin {sp}", "energies": rows(dft["E"][sp]),
                                                        **({"weights": weights[sp]} if sp in weights else {})}))
    return out


def _dft_views(job, storage=None) -> list:
    import os
    import tempfile
    from .db import session_factory
    from .models import StoredFile
    from .products.dft import FIGURE_FILES, figure_views
    from .storage import get_storage
    storage = storage or get_storage()
    r, params = job.result or {}, job.params or {}
    stored = r.get("qe_files") or {}
    with tempfile.TemporaryDirectory() as tmp, session_factory()() as s:
        files = {}
        for name in FIGURE_FILES:
            f = s.get(StoredFile, stored.get(name)) if stored.get(name) else None
            if f is not None and f.project_id == job.project_id and f.status == "ready":
                files[name] = os.path.join(tmp, name)
                storage.download_to(f.key, files[name])
        recipe = params.get("recipe") if isinstance(params.get("recipe"), dict) else {}
        seed = r.get("seed") or params.get("seed") or "dft"
        return [(f"fig:{stem}", "Quantum ESPRESSO run", v)
                for stem, v in figure_views(files, recipe, dict(r.get("qe") or {}), seed)]
