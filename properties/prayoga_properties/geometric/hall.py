# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Anomalous and spin Hall conductivity: Fermi-sea Kubo formula on a uniform mesh with adaptive refinement (the
conventions of SKFitter's step 4 and WannierBerri's static calculators)."""
from __future__ import annotations

import numpy as np

from .. import register
from ..core.calculator import Calculator, Cost, Requires, Result, seconds_per_k
from ..core.inputs import Axis, Bool, Choice, EnergyGrid, Mesh, Number, NumberList
from ..core.select import BANDS, SPIN, SPIN_N, SPIN_SOURCE_NOTE, band_list, occupied, spin_axis
from ..services import kspace
from ..services.units import E2_OVER_H, E2_OVER_HBAR, KB_EV, sheet_factor
from . import kubo
from .wb_inputs import SPIN_CURRENT, WB_INPUTS, WB_KEYS, WB_STATIC_INPUTS, WB_STATIC_KEYS

REFINE = {
    "refine": Bool("Adaptive refinement of hot spots", True, advanced=True),
    "refine_threshold": Number("Refine where max|Ω| h² exceeds", 1.0, min=0, advanced=True),
    "refine_levels": Number("Refinement levels", 3, integer=True, min=0, max=6, advanced=True),
    "degen_thresh": Number("Degeneracy threshold", 1e-4, unit="eV", min=0, advanced=True),
}


def _grid(p):
    e = p["energies"]
    return np.union1d(np.linspace(e["min"], e["max"], e["n"]), [0.0])


def _summary(E, sigma, units, name):
    i0 = int(np.argmin(np.abs(E)))
    imax = int(np.argmax(np.abs(sigma)))
    return [(f"{name}(E_F = 0)", f"{sigma[i0]:.4g} {units}"),
            (f"largest |{name}|", f"{sigma[imax]:.4g} {units} at E − E_F = {E[imax]:+.3f} eV")]


def _hall_cost(model, p, per_k):
    D = sum(model.norbs(i) for i in range(model.n_sites))
    nk = kspace.effective_mesh(model, p["mesh"])
    n = int(np.prod(nk))
    return Cost(n, D, 1.15 * n * seconds_per_k(D, per_k))


# postw90.x's own adaptive refinement of the AHC (Wannier90's berry_curv_adpt_kmesh / _thresh; tutorial 18 uses 5 and
# 100 Å² for its 757 S/cm): around every k-point where |Ω| exceeds the threshold, a finer n×n×n mesh. 1: off (Wannier90's
# default). The postw90 engine's AHC only (its SHC has no such option); the other engines refine their own way.
P90_ADPT = {
    "p90_adpt_kmesh": Number("Adaptive refinement (postw90: berry_curv_adpt_kmesh)", 1, min=1, max=20, integer=True,
                             advanced=True, help="postw90 engine only: a finer n×n×n mesh around every k-point whose "
                                                 "Berry curvature exceeds the threshold; 1 = off (Wannier90's default; "
                                                 "Wannier90 tutorial 18: 5)."),
    "p90_adpt_thresh": Number("Refinement threshold (postw90: berry_curv_adpt_kmesh_thresh)", 100.0, unit="Å²", min=0,
                              advanced=True, help="postw90 engine only: |Ω| above which a k-point is refined "
                                                  "(Wannier90's default 100 Å²)."),
}
P90_ADPT_KEYS = tuple(P90_ADPT)


@register
class AnomalousHall(Calculator):
    id = "geometric.ahc"
    title = "Anomalous Hall conductivity"
    help = ("Intrinsic anomalous Hall conductivity against the Fermi energy: the Fermi-sea sum of the Berry curvature "
            "(needs broken time reversal: a magnetic model with spin-orbit coupling, or a Zeeman field). S/cm with the "
            "cell volume; for a 2D material also the sheet value in e²/h.")
    formula = r"\sigma_{\alpha\beta} = -\frac{e^2}{\hbar}\frac{1}{V N_k}\sum_{\mathbf k}\sum_n f_n\,\Omega_{n,\alpha\beta}"
    requires = Requires(dims=(2, 3), broken_trs=True)
    engines = ("native", "wannierberri", "postw90")
    engine_skips = {"native": (*WB_KEYS, *WB_STATIC_KEYS, *P90_ADPT_KEYS),
                    "wannierberri": P90_ADPT_KEYS,
                    "postw90": ("bands", "refine", "refine_threshold", "refine_levels", "degen_thresh", *WB_KEYS,
                                *WB_STATIC_KEYS)}
    inputs = {
        "mesh": Mesh("k-mesh", (40, 40, 40)), "component": Axis("Component (z: σ_xy)", "z"),
        "energies": EnergyGrid("Fermi energies", (-2.0, 2.0, 200)),
        "smearing": Number("kT", 0.02, unit="eV", min=0), "bands": BANDS, **REFINE, **WB_INPUTS,
        **WB_STATIC_INPUTS, **P90_ADPT,
    }

    def cost(self, model, p):
        return _hall_cost(model, p, 5)

    def run(self, ctx, model, p):
        K = ctx.kernel
        a, b = kubo.PLANE[p["component"]]
        nk = kspace.effective_mesh(model, p["mesh"])
        E = _grid(p)
        sel = None if p["bands"] == "all" else band_list(p["bands"], K.D, lambda: occupied(model, 0, ctx.kernel))
        res = Result()
        def native():
            rec = kspace.reciprocal(model)
            acc, n_k, info = kubo.fermi_sea_sum(K, rec, nk, a, b, E, p["smearing"], None, 256, p["degen_thresh"],
                                                p["refine"], p["refine_threshold"], p["refine_levels"], bands=sel,
                                                progress=lambda f: ctx.progress(0.95 * f), check=ctx.check)
            volume = abs(np.linalg.det(np.asarray(model.lattice, float)))
            return -E2_OVER_HBAR * 1e8 / volume * acc / n_k, info
        name = {"x": "σ_yz", "y": "σ_zx", "z": "σ_xy"}[p["component"]]
        if ctx.engine == "wannierberri":
            if p["bands"] != "all":
                res.warnings.append("WannierBerri engine: the band selection is not applied (all bands).")
            col = kubo.AXIS[p["component"]]
            sigma, nk, info, extra = _wb_static(ctx, model, p, nk, E, res, "ahc", lambda t: t[:, col], native, name,
                                                "S/cm")
        elif ctx.engine == "postw90":
            if p["bands"] != "all":
                res.warnings.append("postw90 engine: the band selection is not applied (all bands).")
            col = kubo.AXIS[p["component"]]
            sigma, nk, info, extra = _p90_static(ctx, model, p, nk, E, res, "ahc", None, lambda t: t[:, col])
        else:
            sigma, info = native()
            extra = []
        series = [(f"{name} (S/cm)", sigma)] + extra
        h = sheet_factor(model)
        if np.isfinite(h):
            sheet = sigma * h * 1e-8 / E2_OVER_H
            series.append({"name": f"{name} sheet (e²/h)", "values": sheet, "axis": 2})
        res.curve(f"Anomalous Hall conductivity {name}", E, "E_F (eV)", series, f"{name} (S/cm)", marker_x=0.0,
                  **({"y2_label": f"{name} sheet (e²/h)"} if np.isfinite(h) else {}))
        res.summary = _summary(E, sigma, "S/cm", name) + list(ctx.engine_info.pop("summary_rows", []))
        if np.isfinite(h):
            res.summary.append((f"{name} sheet (E_F = 0)", f"{sheet[int(np.argmin(np.abs(E)))]:.4g} e²/h "
                                                           f"(cell height {h:.3f} Å)"))
        kT = p["smearing"]
        res.summary.append(("k-mesh / smearing", f"{nk[0]}×{nk[1]}×{nk[2]}, kT = {kT} eV"
                            + (f"; refined {sum(info)} points" if info else "")))
        res.data = {**res.data, "efermi": E, "sigma": sigma, "nk": nk, "refined": info}
        return res


def wb_setup(ctx, model, p, res, spin):
    """The WannierBerri route (tb / w90: asked, or forced by the compare mode), the run's files with E_F set to the
    model's, and the spin-current type (None without spin); warnings for a fallback and for mismatches."""
    from ..engines import wannierberri as wbe
    compare = p.get("wb_compare", "off")
    asked = p.get("wb_route", "auto")
    if compare == "native":
        asked = "tb"                                       # the code check is native vs WannierBerri on the same model
    route, why = wbe.choose_route("w90" if compare in ("terms", "symmetry") else asked, ctx.w90, spin=spin, model=model)
    if why:
        res.warnings.append(why)
    w90 = dict(ctx.w90 or {})
    if route == "w90":
        ef_model = float(getattr(model, "efermi", 0.0) or 0.0)
        if w90.get("efermi") is not None and abs(float(w90["efermi"]) - ef_model) > 1e-6:
            res.warnings.append(f"The run's E_F ({w90['efermi']} eV) and the model's ({ef_model} eV) differ: the "
                                "model's is used.")
        w90["efermi"] = ef_model
        if w90.get("use_ws_distance") is False:
            res.warnings.append("The Wannier run had use_ws_distance = false; WannierBerri's System_w90 always applies "
                                "the Wigner-Seitz distances: its model differs slightly from the run's.")
    sct = wbe.spin_current_type(p.get("spin_current", "auto"), route, w90) if spin else None
    return route, w90, sct


def wb_symmetry_info(sym: dict) -> dict:
    """What engine_info records of a symmetrisation (besides symmetrised / group / note)."""
    return {k: sym[k] for k in ("spinor_order", "atom_names", "group_info", "reordered", "proj", "moments") if k in sym}


def _wb_static(ctx, model, p, nk, E, res, kind, pick, native, name, unit):
    """A Fermi-sea sum (kind "ahc" or "shc") by WannierBerri: the route (tb / w90, chosen and recorded), the native
    inputs (energies, kT, degeneracy threshold, refinement), the symmetrisation, the compare modes. pick(values) ->
    the asked component (n_E,); native() -> (sigma, refined) for the "native" comparison. Returns (sigma, the mesh
    used, refined points, extra series)."""
    from ..engines import wannierberri as wbe
    from ..engines import wbremote as WR
    spin = kind == "shc"
    compare = p.get("wb_compare", "off")
    route, w90, sct = wb_setup(ctx, model, p, res, spin)
    refine = int(p["refine_levels"]) if p["refine"] else 0
    kw = dict(kT=float(p["smearing"]), degen=float(p["degen_thresh"]), refine=refine)
    pinned = p.get("wb_fft_batch")

    how = "auto" if compare == "symmetry" else p.get("wb_symmetrize", "auto")

    memory = {}

    caches = {}

    refined = {}

    lattices = {}

    def one(rt, how=how, batch=None):
        """One WannierBerri run on route ``rt``; ``batch``: the FFT batch (wb_fft_batch, or the main run's for a
        refined comparison - refined results depend on it)."""
        b = pinned if batch is None else batch
        ctx.check()
        ctx.progress(0.1, f"WannierBerri ({rt}): {kind.upper()} on a {nk[0]}×{nk[1]}×{nk[2]} mesh")
        with WR.session(ctx.kernel, check=ctx.check, route=rt, w90=w90 if rt == "w90" else None, spin=spin,
                        matrices=wbe.r_matrices(sct if spin else None)) as s_:
            sym = s_.symmetrise(how)
            if spin:
                t, mesh, note = s_.shc(nk, E, spin_current=sct if rt == "w90" else "simple",
                                       symmetrize=sym["symmetrised"], batch=b, **kw)
            else:
                t, mesh, note = s_.ahc(nk, E, symmetrize=sym["symmetrised"], batch=b, **kw)
            sampled = wbe.sampled_note(s_.files)
            memory[rt] = s_.memory
            caches[rt] = getattr(s_, "cache_info", None)
            refined[rt] = getattr(s_, "refined", None)       # the driver's record of the refined batches
            lattices[rt] = getattr(s_, "real_lattice", None)
        if note:
            res.warnings.append(note)
        if (memory.get(rt) or {}).get("note"):
            res.notes.append(memory[rt]["note"])
        if sampled:
            res.notes.append(sampled)
        return t, mesh, sym
    x = lambda v: "×".join(str(int(a)) for a in v)  # noqa: E731

    def same_mesh(got, what):
        """The engines and compared runs on the asked mesh, or refused (never a result on another mesh)."""
        if tuple(int(a) for a in got) != tuple(int(a) for a in nk):
            raise RuntimeError(f"{what} ran on a {x(got)} mesh, not the {x(nk)} asked: refused.")
        return [int(a) for a in got]
    t, mesh, sym = one(route)
    same_mesh(mesh, f"WannierBerri ({route})")
    sigma = pick(t)
    st = WR.status()
    info = {"engine": "wannierberri", "version": st.get("version"), "driver": st.get("driver"),
            "einsum": (st.get("einsum") or {}).get("mode"), "threads": st.get("threads"), "route": route,
            "spin_current": sct if route == "w90" else ("simple" if spin else None),
            "symmetrised": sym["symmetrised"], "group": sym["group"], "symmetry_note": sym["note"],
            **({"symmetry": wb_symmetry_info(sym)} if route == "w90" else {}),
            "refinement": refine, "degen_thresh": kw["degen"], "kT": kw["kT"],
            "kT_method": "T = 0 on a grid of spacing kT/100 (at least kT/20), convolved with -df/dE" if kw["kT"] > 0 else None,
            "efermi_shift": w90.get("efermi") if route == "w90" else 0.0}
    if route == "w90":
        info["files"] = {k: w90.get(k) for k in ("job", "seed", "file") if w90.get(k)}
    m = memory.get(route)
    if m:
        info["memory"] = {"batch": m["nkfft"], "batches": m["nkdiv"], "mesh": m["mesh"],
                          "estimate_GB": round(m["bytes"] / 1e9, 1), "system_GB": round(m["system_bytes"] / 1e9, 2),
                          "arrays_per_k": m["arrays"], "budget_GB": round(min(m["budget"], 1e15) / 1e9, 1),
                          "budget_from": m["budget_source"], "adjusted_for_memory": bool(m.get("note")),
                          "batch_rule": m.get("rule"), "recommended_grid": m.get("recommended"),
                          "recommended_from": m.get("recommended_from")}
    rf = refined.get(route)
    if refine and rf is not None:
        info["refined_batches"] = rf["batches"]              # which K-points (batches) the refinement divided
        info["refined_record"] = rf["record"]
    ci = caches.get(route)
    if route == "w90" and ci:
        info["cache"] = ci
        rb = ci.get("rebuilt")
        if rb and not ci.get("cached"):
            res.notes.append(f"WannierBerri cache rebuilt: {rb.get('reason')}; old copy kept as "
                             f"{rb.get('old_copy') or '(could not be kept)'}.")
    if spin:
        res.data["tensor"] = t                             # sigma[E, alpha (current), beta (field), spin]
        res.data["tensor_index"] = "sigma[E, current alpha, field beta, spin s] in (ħ/e) S/cm"
    extra, rows = [], [("engine", f"WannierBerri, route {route}" + (f", spin current {info['spin_current']}" if spin
                                                                     else ""))]
    def batch_of(rt):
        return list((memory.get(rt) or {}).get("nkfft") or []) or None
    main_batch = batch_of(route)
    same_b = main_batch if refine else None                 # a refined comparison runs on the main run's batch
    if compare == "native":
        nat, _ = native()
        d = float(np.max(np.abs(sigma - nat)))
        extra.append((f"{name} native ({unit})", nat))
        rows.append(("native vs WannierBerri tb", f"max |difference| {d:.3g} {unit} on the same {x(nk)} mesh "
                                                  "(a code check: equal to numerical accuracy)"))
        info["compare"] = {"with": "native", "max_abs_diff": d, "mesh": same_mesh(mesh, "WannierBerri"),
                           "mesh_other": same_mesh(nk, "native"), "same_mesh": True, "batch": main_batch}
    elif compare == "terms":
        t_tb, mesh_tb, _ = one("tb", batch=same_b)
        tb = pick(t_tb)
        d = float(np.max(np.abs(sigma - tb)))
        extra.append((f"{name} WannierBerri tb ({unit})", tb))
        rows.append(("WannierBerri w90 vs tb", f"max |difference| {d:.3g} {unit} on the same {x(nk)} mesh "
                                               f"(position-matrix{' and spin-current' if spin else ''} terms)"))
        info["compare"] = {"with": "tb", "max_abs_diff": d, "mesh": same_mesh(mesh, "WannierBerri (w90)"),
                           "mesh_other": same_mesh(mesh_tb, "WannierBerri (tb)"), "same_mesh": True,
                           "batch": main_batch, "batch_other": batch_of("tb"),
                           "same_batch": main_batch == batch_of("tb")}
    elif compare == "symmetry":
        if not sym["symmetrised"]:
            res.warnings.append(f"Compare symmetrised vs not: the run could not be symmetrised ({sym['note']}).")
        else:
            t_raw, mesh_raw, _ = one("w90", "off", batch=same_b)
            raw = pick(t_raw)
            d = float(np.max(np.abs(sigma - raw)))
            extra.append((f"{name} not symmetrised ({unit})", raw))
            rows.append(("WannierBerri symmetrised vs not", f"max |difference| {d:.3g} {unit} (the part of the model "
                                                          f"that breaks its magnetic group, {sym['group']})"))
            info["compare"] = {"with": "not symmetrised", "max_abs_diff": d,
                               "mesh": same_mesh(mesh, "WannierBerri (symmetrised)"),
                               "mesh_other": same_mesh(mesh_raw, "WannierBerri (not symmetrised)"), "same_mesh": True,
                               "batch": main_batch, "batch_other": batch_of("w90"),
                               "same_batch": main_batch == batch_of("w90")}
    if sym.get("moments", {}).get("warning"):
        res.warnings.append(sym["moments"]["warning"])
    if not sym["symmetrised"]:
        rows += symmetry_check(info, res, kind, t, E, route, w90, lattices.get(route), unit,
                               window=p.get("wb_symmetry_window"), energies=p.get("wb_symmetry_energies"))
    ctx.engine_info.update(info)
    what = (f"WannierBerri {info['version'] or ''}, route {route}"
            + (f", spin current {info['spin_current']}" if spin else "")
            + f", {'symmetrised (' + str(sym['group']) + ')' if sym['symmetrised'] else 'not symmetrised'}"
            + f", refinement {refine}, degeneracy threshold {kw['degen']:g} eV, kT {kw['kT']:g} eV")
    res.notes.append(what + ("" if sym["note"] is None else f" - {sym['note']}") + ".")
    if route == "tb" and spin:
        res.notes.append("WannierBerri route tb: the model's own σ(R) at all R as SS_R with the simple spin current "
                         "1/2{σ, v} - the same as the native engine (wb_compare native checks it).")
    ctx.check()
    ctx.engine_info["summary_rows"] = rows
    return sigma, tuple(mesh), [], extra


def symmetry_check(info, res, kind, values, E, route, w90, lattice, unit, window=None, energies=None) -> list:
    """Result diagnostic (a): the components the run's magnetic group forbids, and how large they came out
    (engines/wb_diagnostics.py). Unsymmetrised w90-route results; the tb route says why not. Records
    engine_info.symmetry_check and data.symmetry_check (per energy: the largest forbidden component, the residual
    |σ − Pσ|, the allowed scale; recipe checks of kind "symmetry" read these); a warning when flagged inside the
    window (wb_symmetry_window around E_F and the wb_symmetry_energies), a note when only outside it."""
    from ..engines import wb_diagnostics as WD
    if route != "w90":
        c = {"checked": False, "why_not": "the tb route: the magnetic group is taken from a Wannier run's structure "
                                          "and moments (route w90)"}
    else:
        try:
            c = WD.check(kind, values, E, w90.get("symmetry"), lattice,
                         window=WD.FLAG_WINDOW_EV if window is None else float(window), energies=energies or [])
        except Exception as exc:  # noqa: BLE001  (the result stands; the check says why it is missing)
            c = {"checked": False, "why_not": f"the check failed: {exc}"}
    per = c.pop("per_energy", None)
    info["symmetry_check"] = c
    if per is not None:
        mask, _, _ = WD.flag_window(E, c["window"]["half_width_eV"], c["window"]["energies_eV"])
        fw = [x for x, m in zip(per["forbidden_max"], mask) if m]
        rw = [x for x, m in zip(per["residual"], mask) if m]
        res.data["symmetry_check"] = {**per, "forbidden_max_all": float(max(per["forbidden_max"] or [0.0])),
                                      "residual_all": float(max(per["residual"] or [0.0])),
                                      "forbidden_max_window": float(max(fw or [0.0])),
                                      "residual_window": float(max(rw or [0.0]))}
    w = WD.warning(c, unit)
    if w:
        res.warnings.append(w)
    n = WD.note(c, unit)
    if n:
        res.notes.append(n)
    return WD.summary_rows(c, unit)


def _p90_static(ctx, model, p, nk, E, res, kind, comps, pick):
    """A Fermi-sea sum by postw90.x on the Wannier run's own files (the w90 route only): AHC (all three components in
    one run) or the SHC components ``comps`` [(α, β, s)] with Qiao's spin current; pick(result) -> the asked curve.
    Returns (sigma, mesh, refined points, extra series)."""
    from ..engines import postw90 as P9
    from ..engines import wannierberri as wbe
    spin = kind == "shc"
    route, _ = wbe.choose_route("w90", ctx.w90, spin=spin, model=model)         # refused with the reason if no files
    w90 = dict(ctx.w90)
    ef_model = float(getattr(model, "efermi", 0.0) or 0.0)
    if w90.get("efermi") is not None and abs(float(w90["efermi"]) - ef_model) > 1e-6:
        res.warnings.append(f"The run's E_F ({w90['efermi']} eV) and the model's ({ef_model} eV) differ: the "
                            "model's is used.")
    w90["efermi"] = ef_model
    if p.get("spin_current", "auto") == "ryoo":
        raise ValueError("spin_current ryoo: postw90.x (Wannier90 3.1) has only Qiao's spin current - use the "
                         "WannierBerri engine")
    adpt = None if spin else (int(p.get("p90_adpt_kmesh") or 1), float(p.get("p90_adpt_thresh") or 100.0))
    if adpt and adpt[0] > 1:
        res.notes.append(f"postw90 engine: postw90.x's own adaptive refinement (berry_curv_adpt_kmesh = {adpt[0]}, "
                         f"berry_curv_adpt_kmesh_thresh = {adpt[1]:g} Å²); the refine inputs of the other engines do "
                         "not apply.")
    elif p.get("refine"):
        res.notes.append("postw90 engine: no adaptive refinement (the plain mesh)"
                         + ("; its own is p90_adpt_kmesh (AHC)." if not spin else "."))
    if p.get("wb_compare", "off") != "off":
        res.notes.append("postw90 engine: the comparison modes belong to the WannierBerri engine (not applied).")
    kT = float(p["smearing"])
    ctx.check()
    ctx.progress(0.05, f"postw90.x: {kind.upper()} on a {nk[0]}×{nk[1]}×{nk[2]} mesh")
    with P9.Postw90Session(w90, check=ctx.check, log=ctx.log) as s_:
        t = s_.shc(nk, E, comps, kT=kT) if spin else s_.ahc(nk, E, kT=kT, adpt=adpt)
        runs = s_.runs
        overflow = list(getattr(s_, "overflow", []) or [])
    sigma = np.asarray(pick(t), float)
    if overflow:                         # postw90.x printed asterisks: the value did not fit its output field
        shown = ", ".join(f"{e:+.3f}" for e in overflow[:12]) + (" ..." if len(overflow) > 12 else "")
        res.warnings.append(f"postw90.x could not print its result at {len(overflow)} energ"
                            f"{'y' if len(overflow) == 1 else 'ies'} (E − E_F = {shown} eV): a value too large for its "
                            "output field (a spike, e.g. at a band crossing on this mesh); left out (missing) there"
                            + (", and the kT smoothing spreads that to neighbouring energies" if kT > 0 else "")
                            + ". The other energies stand.")
        ctx.engine_info["postw90_overflow_eV"] = overflow
    if spin:
        res.data["components"] = {f"{'xyz'[a]}{'xyz'[b]}^{'xyz'[c]}": v for (a, b, c), v in t.items()}
    info = {"engine": "postw90", "version": P9.status().get("version"), "route": route,
            "spin_current": "qiao" if spin else None, "kT": kT,
            "kT_method": "T = 0 on a grid of spacing kT/100 (at least kT/20), convolved with -df/dE" if kT > 0 else None,
            "kubo_smearing_eV": P9.ETA if spin else None, "degen_thresh": None,
            "refinement": 0 if not adpt or adpt[0] <= 1 else {"berry_curv_adpt_kmesh": adpt[0],
                                                               "berry_curv_adpt_kmesh_thresh_A2": adpt[1]},
            "efermi_shift": ef_model, "runs": runs, "symmetrised": False,
            "files": {k: w90.get(k) for k in ("job", "seed", "file") if w90.get(k)}}
    ctx.engine_info.update(info)
    res.notes.append(f"postw90.x on the Wannier run's own files (the same Wannier90 build as the run), {runs} run(s)"
                     + (f"; Qiao's spin current, fixed Kubo smearing {P9.ETA:g} eV" if spin else "")
                     + "; not symmetrised; no degeneracy threshold (postw90 has none).")
    return sigma, tuple(nk), [], []


@register
class SpinHall(Calculator):
    id = "geometric.shc"
    title = "Spin Hall conductivity"
    help = ("Intrinsic spin Hall conductivity σ^s_αβ (spin s, current α, field β) against the Fermi energy, or at one "
            "Fermi energy against temperature (several shifted meshes give error bars). (ħ/e) S/cm, as WannierBerri.")
    formula = r"\sigma^{s}_{\alpha\beta} = \frac{e^2}{\hbar}\frac{1}{2}\frac{1}{V N_k}\sum_{\mathbf k}\sum_n f_n\,\Omega^{s}_{n,\alpha\beta}"
    requires = Requires(dims=(2, 3), spinful=True)
    engines = ("native", "wannierberri", "postw90")
    # wannierberri / postw90: the Fermi-energy scan only (mode efermi), so the temperature-scan inputs do not apply;
    # wannierberri keeps the native ones (its "native" comparison runs the native sum with them)
    engine_skips = {"native": ("spin_current", *WB_KEYS, *WB_STATIC_KEYS),
                    "wannierberri": ("temperatures", "efermi", "n_shifts", "seed"),
                    "postw90": ("temperatures", "efermi", "n_shifts", "seed", "refine", "refine_threshold",
                                "refine_levels", "degen_thresh", "spin_current", *WB_KEYS, *WB_STATIC_KEYS)}
    inputs = {
        "spin": SPIN, "spin_n": SPIN_N, "alpha": Axis("Current α", "x"), "beta": Axis("Field β", "y"),
        "mesh": Mesh("k-mesh", (40, 40, 40)),
        "mode": Choice("Against", "efermi", [("efermi", "Fermi energy"), ("temperature", "temperature")]),
        "energies": EnergyGrid("Fermi energies", (-2.0, 2.0, 200)),
        "smearing": Number("kT", 0.02, unit="eV", min=0),
        "temperatures": NumberList("Temperatures", (5, 10, 20, 40, 60, 80, 100, 150, 200, 250, 300), unit="K", min=0),
        "efermi": Number("E_F (temperature scan)", 0.0, unit="eV"),
        "n_shifts": Number("Meshes (temperature scan)", 4, integer=True, min=1, max=32),
        "seed": Number("Random seed of the shifts", 0, integer=True, min=0, advanced=True),
        **REFINE,
        **SPIN_CURRENT,
        **WB_INPUTS,
        **WB_STATIC_INPUTS,
    }

    def cost(self, model, p):
        c = _hall_cost(model, p, 5)
        if p["mode"] == "temperature":
            c.seconds *= p["n_shifts"]
        return c

    def run(self, ctx, model, p):
        K = ctx.kernel
        a, b = p["alpha"], p["beta"]
        sop, s = spin_axis(p)
        nk = kspace.effective_mesh(model, p["mesh"])
        rec = kspace.reciprocal(model)
        volume = abs(np.linalg.det(np.asarray(model.lattice, float)))
        pref = 0.5 * E2_OVER_HBAR * 1e8 / volume
        name = f"σ^{s}_{a}{b}"
        res = Result()
        (res.warnings if K.spin_source == "basis-approximate" else res.notes).append(SPIN_SOURCE_NOTE[K.spin_source])
        if ctx.engine in ("wannierberri", "postw90") and p["mode"] != "efermi":
            raise ValueError(f"Spin Hall conductivity: the {ctx.engine} engine computes the Fermi-energy scan only "
                             "(use the native engine against temperature)")
        if p["mode"] == "efermi":
            E = _grid(p)

            def native():
                acc, n_k, info = kubo.fermi_sea_sum(K, rec, nk, a, b, E, p["smearing"], sop, 256, p["degen_thresh"],
                                                    p["refine"], p["refine_threshold"], p["refine_levels"],
                                                    progress=lambda f: ctx.progress(0.95 * f), check=ctx.check)
                return pref * acc / n_k, info
            extra = []
            if ctx.engine == "wannierberri":
                from ..services.bloch import spin_vector
                n = spin_vector(sop)
                ia, ib = kubo.AXIS[a], kubo.AXIS[b]
                sigma, nk, info, extra = _wb_static(ctx, model, p, nk, E, res, "shc",
                                                    lambda t: t[:, ia, ib, :] @ n, native, name, "(ħ/e) S/cm")
            elif ctx.engine == "postw90":
                from ..services.bloch import spin_vector
                n = spin_vector(sop)
                ia, ib = kubo.AXIS[a], kubo.AXIS[b]
                comps = [(ia, ib, c) for c in range(3) if abs(n[c]) > 1e-12]
                sigma, nk, info, extra = _p90_static(ctx, model, p, nk, E, res, "shc", comps,
                                                     lambda t: sum(n[c[2]] * t[c] for c in comps))
            else:
                sigma, info = native()
            res.curve(f"Spin Hall conductivity {name}", E, "E_F (eV)", [(f"{name} ((ħ/e) S/cm)", sigma)] + extra,
                      f"{name} ((ħ/e) S/cm)", marker_x=0.0)
            res.summary = _summary(E, sigma, "(ħ/e) S/cm", name) + list(ctx.engine_info.pop("summary_rows", []))
            res.summary.append(("k-mesh / smearing", f"{nk[0]}×{nk[1]}×{nk[2]}, kT = {p['smearing']} eV"))
            res.data = {**res.data, "efermi": E, "sigma": sigma, "nk": nk, "refined": info}
            return res
        T = np.unique(np.asarray(p["temperatures"], float))
        kT = KB_EV * T
        rng = np.random.RandomState(int(p["seed"]))
        active = np.array([n > 1 for n in nk], float)
        n_sh = int(p["n_shifts"])
        per_mesh = np.empty((n_sh, T.size))
        for i in range(n_sh):
            shift = np.zeros(3) if i == 0 else rng.uniform(0.0, 1.0, 3) * active
            acc, n_k, _ = kubo.fermi_sea_sum(K, rec, nk, a, b, np.full(T.size, p["efermi"]), kT, sop, 256,
                                             p["degen_thresh"], p["refine"], p["refine_threshold"], p["refine_levels"],
                                             shift=shift, progress=lambda f, i=i: ctx.progress((i + f) / n_sh),
                                             check=ctx.check)
            per_mesh[i] = pref * acc / n_k
        sigma = per_mesh.mean(axis=0)
        err = per_mesh.std(axis=0, ddof=1) / np.sqrt(n_sh) if n_sh > 1 else np.full(T.size, np.nan)
        res.curve(f"Spin Hall conductivity {name} against temperature at E_F = {p['efermi']:g} eV", T, "T (K)",
                  [{"name": f"{name} ((ħ/e) S/cm)", "values": sigma, "error": err}]
                  + [(f"mesh {i + 1}", per_mesh[i]) for i in range(n_sh)], f"{name} ((ħ/e) S/cm)", bands_from=1)
        fmt = lambda j: f"{sigma[j]:.4g} ± {err[j]:.2g} (ħ/e) S/cm" if np.isfinite(err[j]) else f"{sigma[j]:.4g}"  # noqa: E731
        res.summary = [(f"{name}(T = {T[0]:g} K)", fmt(0)), (f"{name}(T = {T[-1]:g} K)", fmt(-1)),
                       ("k-meshes", f"{n_sh} of {nk[0]}×{nk[1]}×{nk[2]}")]
        res.notes.append("A temperature dependence smaller than the error bars is not resolved at this k-mesh.")
        res.data = {"temperatures": T, "sigma": sigma, "sigma_err": err, "sigma_meshes": per_mesh}
        return res
