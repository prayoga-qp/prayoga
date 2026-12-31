# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Berry curvature (path and k-plane map) and spin Berry curvature (path)."""
from __future__ import annotations

import numpy as np

from .. import register
from ..core.calculator import Calculator, Cost, Requires, Result, seconds_per_k
from ..core.inputs import Axis, Bool, Choice, Number
from ..core.select import BANDS, DK, N_OCC, PATH, SPIN, SPIN_N, SPIN_SOURCE_NOTE, band_list, occupied, path_points, spin_axis
from ..services import kspace
from ..services.occupation import fermi
from ..services.units import BOHR_ANGSTROM
from . import kubo
from .wb_inputs import SPIN_CURRENT, WB_INPUTS, WB_KEYS


def _path_cost(model, p, per_k):
    D = sum(model.norbs(i) for i in range(model.n_sites))
    try:
        n = len(kspace.path(model, path_points(p["path"]), p["dk"])["x"])
    except Exception:  # noqa: BLE001
        n = 1000
    return Cost(n, D, n * seconds_per_k(D, per_k))


def _berry_postw90(self, ctx, model, p):
    """postw90.x's kpath / kslice (task curv) on the run's own files: the Berry curvature of the states below E_F (no
    per-band curvature)."""
    from ..engines import postw90 as P9
    res = Result()
    col = {"x": 0, "y": 1, "z": 2}[p["component"]]
    name = {"x": "Ω_x (Ω_yz)", "y": "Ω_y (Ω_zx)", "z": "Ω_z (Ω_xy)"}[p["component"]]
    with P9.session_for(ctx, model, res) as s:
        if p["mode"] == "path":
            wp = P9.w90_path(path_points(p["path"]) or kspace.model_path(model), p["dk"], kspace.reciprocal(model))
            ctx.progress(0.1, f"postw90.x: Berry curvature at {len(wp['frac'])} k-points")
            om = s.curv_path(wp["segments"], wp["n_first"])[:, col]
        else:
            kspace.check_xy_layer(model, "A Berry-curvature map")
            sp = P9.slice_points(p["nk"], p["k3"])
            ctx.progress(0.1, f"postw90.x: Berry curvature at {(p['nk'] + 1) ** 2} k-points")
            om = s.kslice_curv(sp["corner"], sp["b1"], sp["b2"], p["nk"], p["nk"])[sp["keep"], col]
        P9.record(ctx, s)
    if p["mode"] == "path":
        res.curve(f"Berry curvature {name} along the path (postw90.x)", wp["x"], "k (1/Å)",
                  [("occupied bands (E < E_F)", om)], f"{name} (Å²)", ticks=[[x, lab] for x, lab in wp["ticks"]],
                  pieces=wp["pieces"])
        res.data = {"total_occupied": om, "x": wp["x"]}
    else:
        k = kspace.fold_to_bz(model, sp["frac"] @ kspace.reciprocal(model))
        res.map(f"Berry curvature {name}, occupied bands (postw90.x)", k[:, 0], k[:, 1], om, f"{name} (Å²)",
                outline=kspace.bz_outline(model).tolist(), symmetric=True)
        res.data = {"total_occupied": om, "k_cart": k}
    res.summary = [("k-points", f"{len(om)}"), ("max |Ω| (occupied, summed)", f"{np.max(np.abs(om)):.4g} Å²")]
    res.notes.append("postw90.x on the Wannier run's own files: the curvature of the states below E_F summed (no "
                     "per-band curvature; the band selection and n_occupied are not applied).")
    return res


@register
class BerryCurvature(Calculator):
    id = "geometric.berry_curvature"
    title = "Berry curvature"
    help = ("Band-resolved Berry curvature Ω_n(k) along a k-path or as a map of the k-plane (2D-type cells), with the "
            "sums over the chosen bands and over the occupied ones. Degenerate groups share their mean (gauge "
            "invariant).")
    formula = r"\Omega^{\gamma}_n = -2\,\mathrm{Im}\sum_{m\neq n}\frac{\langle n|\partial_\alpha H|m\rangle\langle m|\partial_\beta H|n\rangle}{(E_n-E_m)^2}"
    requires = Requires(dims=(2, 3))
    engines = ("native", "wannierberri", "postw90")
    engine_skips = {"postw90": ("bands", "n_occupied", "average_degenerate", "degen_thresh")}
    inputs = {
        "mode": Choice("Where", "path", [("path", "along the k-path"), ("map", "map of the k-plane")]),
        "component": Axis("Component Ω_γ (γ = z: Ω_xy)", "z"),
        "bands": BANDS, "n_occupied": N_OCC, "path": PATH, "dk": DK,
        "nk": Number("Map points per direction", 40, integer=True, min=4, max=1000),
        "k3": Number("Map plane: reduced k3", 0.0),
        "average_degenerate": Bool("Average over degenerate bands", True, advanced=True),
        "degen_thresh": Number("Degeneracy threshold", 1e-4, unit="eV", min=0, advanced=True),
    }

    def cost(self, model, p):
        if p["mode"] == "map":
            D = sum(model.norbs(i) for i in range(model.n_sites))
            n = p["nk"] ** 2
            return Cost(n, D, n * seconds_per_k(D, 5))
        return _path_cost(model, p, 5)

    _postw90 = _berry_postw90

    def run(self, ctx, model, p):
        if ctx.engine == "postw90":
            return self._postw90(ctx, model, p)
        K = ctx.kernel
        n_occ = lambda: occupied(model, p["n_occupied"], ctx.kernel)  # noqa: E731
        idx = band_list(p["bands"], K.D, n_occ)
        try:
            nocc = n_occ()
        except ValueError:
            nocc = None
        occ_cols = [c for c, i in enumerate(idx) if nocc is not None and i < nocc]
        res = Result()
        comp = p["component"]
        if p["mode"] == "path":
            kp = kspace.path(model, path_points(p["path"]), p["dk"])
            k = kp["cart"]
        else:
            kspace.check_xy_layer(model, "A Berry-curvature map")
            frac = kspace.plane(model, p["nk"], p["k3"])
            k = kspace.fold_to_bz(model, frac @ kspace.reciprocal(model))
        ctx.progress(0.05, f"Berry curvature at {len(k)} k-points")
        if ctx.engine == "wannierberri":
            omega, E = _wannierberri_curvature(ctx, model, k, idx, comp, p, res)
        else:
            omega, E = kubo.band_curvature(K, k, idx, comp, p["degen_thresh"], p["average_degenerate"])
        total = omega.sum(axis=1)
        tocc = omega[:, occ_cols].sum(axis=1) if occ_cols else np.zeros(len(k))
        name = {"x": "Ω_x (Ω_yz)", "y": "Ω_y (Ω_zx)", "z": "Ω_z (Ω_xy)"}[comp]
        if p["mode"] == "path":
            res.curve(f"Berry curvature {name} along the path", kp["x"], "k (1/Å)",
                      [("selected bands", total), ("occupied bands", tocc)]
                      + [(f"band {i}", omega[:, c]) for c, i in enumerate(idx)], f"{name} (Å²)",
                      ticks=[[x, lab] for x, lab in kp["ticks"]], pieces=kp["pieces"], bands_from=2)
        else:
            outline = kspace.bz_outline(model)
            res.map(f"Berry curvature {name}, occupied bands", k[:, 0], k[:, 1], tocc, f"{name} (Å²)",
                    outline=outline.tolist(), symmetric=True)
            res.map(f"Berry curvature {name}, selected bands", k[:, 0], k[:, 1], total, f"{name} (Å²)",
                    outline=outline.tolist(), symmetric=True)
        res.summary = [("k-points", f"{len(k)}"), ("bands", _span(idx, K.D)),
                       ("occupied bands", ", ".join(str(idx[c]) for c in occ_cols) or "none"),
                       ("max |Ω| (selected, summed)", f"{np.max(np.abs(total)):.4g} Å²"),
                       ("max |Ω| (occupied, summed)", f"{np.max(np.abs(tocc)):.4g} Å²")]
        if nocc is None:
            res.warnings.append("A metal at E_F = 0: the 'occupied' sum needs n_occupied.")
        res.data = {"bands": idx, "occupied_bands": [idx[c] for c in occ_cols], "omega": omega, "total": total,
                    "total_occupied": tocc, "k_cart": k}
        return res


def _wannierberri_curvature(ctx, model, k, idx, comp, p, res):
    """Ω of the chosen bands from WannierBerri at the same k-points (its Berry curvature of each band; degenerate
    groups averaged here, as natively)."""
    from ..engines import wannierberri as wbe
    from ..engines import wbremote as WR
    K = ctx.kernel
    frac = np.asarray(k, float) @ np.linalg.inv(kspace.reciprocal(model))
    ctx.check()
    with WR.session(K, check=ctx.check) as s:
        ctx.progress(0.1, f"WannierBerri: Berry curvature at {len(k)} k-points")
        om = s.berry_curvature(frac, comp, progress=lambda f: ctx.progress(0.1 + 0.85 * f), check=ctx.check)
        if wbe.sampled_note(s.files):
            res.notes.append(wbe.sampled_note(s.files))
    ctx.check()
    E = K.energies(k)
    if p["average_degenerate"]:
        om = kubo.average_groups(om, E, p["degen_thresh"])
    st = WR.status()
    ctx.engine_info.update({"engine": "wannierberri", "version": st.get("version"), "driver": st.get("driver"),
                            "einsum": (st.get("einsum") or {}).get("mode"), "threads": st.get("threads"),
                            "route": "tb"})
    res.notes.append(f"Computed by WannierBerri {st.get('version') or ''} from the model written as "
                     "_tb.dat (position operator diagonal at the orbital centres: the native gauge).".replace("  ", " "))
    return om[:, idx], E


def _wannierberri_spin_berry(ctx, model, k, axis, p, res):
    """Ω^s of every band (n_k, D) along the path from WannierBerri (route tb: the model with its σ(R), simple spin
    current; route w90: the run's files, Qiao or Ryoo spin current, full position matrices), the model's energies, and
    the comparison curves asked by wb_compare ({label: Ω (n_k, D)})."""
    from ..engines import wannierberri as wbe
    from ..engines import wbremote as WR
    from ..services.bloch import spin_vector
    from .hall import wb_setup, wb_symmetry_info
    K = ctx.kernel
    route, w90, sct = wb_setup(ctx, model, p, res, True)
    frac = np.asarray(k, float) @ np.linalg.inv(kspace.reciprocal(model))
    n = spin_vector(axis)
    a, b = "xyz".index(p["alpha"]), "xyz".index(p["beta"])

    compare = p.get("wb_compare", "off")
    how = "auto" if compare == "symmetry" else p.get("wb_symmetrize", "auto")

    def one(rt, how=how):
        ctx.check()
        ctx.progress(0.1, f"WannierBerri ({rt}): spin Berry curvature at {len(k)} k-points")
        with WR.session(K, check=ctx.check, route=rt, w90=w90 if rt == "w90" else None, spin=True,
                        matrices=wbe.r_matrices(sct)) as s_:
            sym = s_.symmetrise(how)
            t = s_.spin_berry(frac, sct if rt == "w90" else "simple", degen=p["degen_thresh"],
                              progress=lambda f: ctx.progress(0.1 + 0.8 * f), check=ctx.check)
            if wbe.sampled_note(s_.files):
                res.notes.append(wbe.sampled_note(s_.files))
        return t[:, :, a, b, :] @ n, sym
    om, sym = one(route)
    E = K.energies(k)
    others = {}
    if compare == "native":
        others["native"] = kubo.spin_curvature(K, k, axis, p["alpha"], p["beta"], p["degen_thresh"])[0]
    elif compare == "terms":
        others["WannierBerri tb"] = one("tb")[0]
    elif compare == "symmetry":
        if sym["symmetrised"]:
            others["not symmetrised"] = one("w90", "off")[0]
        else:
            res.warnings.append(f"Compare symmetrised vs not: the run could not be symmetrised ({sym['note']}).")
    if sym.get("moments", {}).get("warning"):
        res.warnings.append(sym["moments"]["warning"])
    spin_current = sct if route == "w90" else "simple"
    ctx.engine_info.update({
        "engine": "wannierberri", "version": WR.status().get("version"), "driver": WR.status().get("driver"),
        "einsum": (WR.status().get("einsum") or {}).get("mode"), "threads": WR.status().get("threads"),
        "route": route, "spin_current": spin_current,
        "symmetrised": sym["symmetrised"], "group": sym["group"], "symmetry_note": sym["note"],
        **({"symmetry": wb_symmetry_info(sym)} if route == "w90" else {}),
        "degen_thresh": float(p["degen_thresh"]), "kT": float(p["smearing"]),
        **({"files": {k_: w90.get(k_) for k_ in ("job", "seed", "file") if w90.get(k_)}} if route == "w90" else {})})
    res.notes.append(f"WannierBerri {ctx.engine_info['version'] or ''}, route {route}, spin current {spin_current}, "
                     + (f"symmetrised ({sym['group']})" if sym["symmetrised"] else "not symmetrised")
                     + "; the occupations use the model's energies.")
    if route == "tb":
        res.notes.append("WannierBerri route tb: the model's own σ(R) at all R with the simple spin current "
                         "1/2{σ, v} - the same as the native engine (wb_compare native checks it).")
    return om, E, others


def _span(idx, D):
    if idx == list(range(idx[0], idx[-1] + 1)):
        return f"{idx[0]}-{idx[-1]} of {D}"
    return f"{idx} of {D}"


@register
class SpinBerryCurvature(Calculator):
    id = "geometric.spin_berry"
    engines = ("native", "wannierberri", "postw90")
    engine_skips = {"native": ("spin_current", *WB_KEYS),
                    "postw90": ("bands", "smearing", "pair_degenerate", "degen_thresh", "spin_current", *WB_KEYS)}
    title = "Spin Berry curvature"
    help = ("Spin Berry curvature Ω^s_αβ(k) with J_α = ½{σ_s, ∂_α H} along the k-path (per band and the Fermi-sea sum, "
            "the integrand of the spin Hall conductivity; Kramers-degenerate pairs summed when the bands come in "
            "complete pairs) or as a map of the k-plane (the Fermi-sea sum).")
    formula = r"\Omega^{s}_{n,\alpha\beta} = -2\,\mathrm{Im}\sum_{m\neq n}\frac{\langle n|J^s_\alpha|m\rangle\langle m|\partial_\beta H|n\rangle}{(E_n-E_m)^2}"
    requires = Requires(dims=(2, 3), spinful=True)
    inputs = {
        "spin": SPIN, "spin_n": SPIN_N, "alpha": Axis("Current α", "x"), "beta": Axis("Field β", "y"),
        "mode": Choice("Where", "path", [("path", "along the k-path"), ("map", "map of the k-plane")]),
        "bands": BANDS, "path": PATH, "dk": DK,
        "nk": Number("Map points per direction", 40, integer=True, min=4, max=1000),
        "k3": Number("Map plane: reduced k3", 0.0),
        "efermi": Number("E_F", 0.0, unit="eV"), "smearing": Number("kT", 0.0, unit="eV", min=0),
        "units": Choice("Units", "au", [("au", "atomic units (spin current ħ/2)"), ("A2", "Å² (Pauli)")]),
        "pair_degenerate": Choice("Kramers pairs", "auto", [("auto", "sum when degenerate"), ("yes", "sum"),
                                                            ("no", "single states")], advanced=True),
        "degen_thresh": Number("Degeneracy threshold", 1e-4, unit="eV", min=0, advanced=True),
        **SPIN_CURRENT, **WB_INPUTS,
    }

    def cost(self, model, p):
        if p["mode"] == "map":
            D = sum(model.norbs(i) for i in range(model.n_sites))
            return Cost(p["nk"] ** 2, D, p["nk"] ** 2 * seconds_per_k(D, 5))
        return _path_cost(model, p, 5)

    def run(self, ctx, model, p):
        if ctx.engine == "postw90":
            return self._postw90(ctx, model, p)
        if p["mode"] == "map":
            return self._map(ctx, model, p)
        K = ctx.kernel
        idx = band_list(p["bands"], K.D, lambda: occupied(model, 0, ctx.kernel))
        kp = kspace.path(model, path_points(p["path"]), p["dk"])
        ctx.progress(0.05, f"spin Berry curvature at {len(kp['x'])} k-points")
        axis, slab = spin_axis(p)
        res = Result()
        others = {}
        if ctx.engine == "wannierberri":
            om, E, others = _wannierberri_spin_berry(ctx, model, kp["cart"], axis, p, res)
        else:
            om, E = kubo.spin_curvature(K, kp["cart"], axis, p["alpha"], p["beta"], p["degen_thresh"])
        conv = 0.5 / BOHR_ANGSTROM ** 2 if p["units"] == "au" else 1.0
        f = fermi(E, p["efermi"], p["smearing"])
        total = conv * np.sum(f * om, axis=1)
        total_sel = conv * np.sum(f[:, idx] * om[:, idx], axis=1)
        om_sel, E_sel = conv * om[:, idx], E[:, idx]
        can_pair = len(idx) % 2 == 0 and idx[0] % 2 == 0 and idx == list(range(idx[0], idx[-1] + 1))
        gap = float(np.abs(E_sel[:, 0::2] - E_sel[:, 1::2]).max()) if can_pair else float("inf")
        mode = p["pair_degenerate"]
        if mode == "yes" and not can_pair:
            raise ValueError(f"Kramers pairs: the bands {idx} are not complete pairs (even count from an even index).")
        paired = (mode == "yes") or (mode == "auto" and can_pair and gap < p["degen_thresh"])
        if paired:
            cols = om_sel[:, 0::2] + om_sel[:, 1::2]
            labels = [f"bands {idx[2 * j]}-{idx[2 * j + 1]}" for j in range(len(idx) // 2)]
        else:
            cols, labels = om_sel, [f"band {i}" for i in idx]
        unit = "a.u." if p["units"] == "au" else "Å²"
        other = [(f"Σ f·Ω (all bands, {lab})", conv * np.sum(f * o, axis=1)) for lab, o in others.items()]
        res.curve(f"Spin Berry curvature Ω^{slab}_{p['alpha']}{p['beta']} along the path", kp["x"], "k (1/Å)",
                  [("Σ f·Ω (all bands)", total), ("Σ f·Ω (selected bands)", total_sel)] + other
                  + [(lab, cols[:, c]) for c, lab in enumerate(labels)], f"Ω^s ({unit})",
                  ticks=[[x, lab] for x, lab in kp["ticks"]], pieces=kp["pieces"], bands_from=2 + len(other))
        imax = int(np.argmax(np.abs(total)))
        res.summary = [("k-points", f"{len(total)}"), ("bands", _span(idx, K.D) + (" (Kramers pairs summed)" if paired else "")),
                       ("E_F / kT", f"{p['efermi']:g} eV / {p['smearing']:g} eV"),
                       ("max |Σ f·Ω| (all bands)", f"{total[imax]:.4g} {unit} at k = {kp['x'][imax]:.4f} 1/Å"),
                       ("max |Ω| of a selected band", f"{np.max(np.abs(om_sel)):.4g} {unit}")]
        for (lab, o), (_, tot_o) in zip(others.items(), other):
            d = float(np.max(np.abs(total - tot_o)))
            what = {"native": "a code check: equal to numerical accuracy",
                    "not symmetrised": "the part of the model that breaks its magnetic group"}.get(
                lab, "the position-matrix and spin-current terms")
            res.summary.append((f"WannierBerri vs {lab}", f"max |Σ f·Ω difference| {d:.3g} {unit} ({what})"))
            ctx.engine_info["compare"] = {"with": lab, "max_abs_diff": d, "unit": unit}
        if np.max(np.abs(om)) < 1e-8:
            res.notes.append("The spin Berry curvature vanishes within numerical noise (no spin-orbit coupling, or a "
                             "symmetry-forbidden component).")
        if ctx.engine_info.get("route") != "w90":
            (res.warnings if K.spin_source == "basis-approximate" else res.notes).append(SPIN_SOURCE_NOTE[K.spin_source])
        res.notes.append("Integrated over the zone, the Fermi-sea sum gives the spin Hall conductivity; peaks narrower "
                         "than the path spacing can be missed.")
        res.data = {"bands": idx, "omega": cols, "total": total, "total_selected": total_sel, "paired": paired,
                    "energies": E_sel}
        return res

    def _map(self, ctx, model, p):
        """The Fermi-sea sum on the k-plane (native or WannierBerri), and over the selected bands."""
        K = ctx.kernel
        kspace.check_xy_layer(model, "A spin-Berry-curvature map")
        idx = band_list(p["bands"], K.D, lambda: occupied(model, 0, ctx.kernel))
        frac = kspace.plane(model, p["nk"], p["k3"])
        k = kspace.fold_to_bz(model, frac @ kspace.reciprocal(model))
        ctx.progress(0.05, f"spin Berry curvature at {len(k)} k-points")
        axis, slab = spin_axis(p)
        res = Result()
        if ctx.engine == "wannierberri":
            if p.get("wb_compare", "off") != "off":
                res.notes.append("The comparison modes apply to the path (not applied to the map).")
            om, E, _ = _wannierberri_spin_berry(ctx, model, k, axis, {**p, "wb_compare": "off"}, res)
        else:
            om, E = kubo.spin_curvature(K, k, axis, p["alpha"], p["beta"], p["degen_thresh"])
        conv = 0.5 / BOHR_ANGSTROM ** 2 if p["units"] == "au" else 1.0
        unit = "a.u." if p["units"] == "au" else "Å²"
        f = fermi(E, p["efermi"], p["smearing"])
        total = conv * np.sum(f * om, axis=1)
        total_sel = conv * np.sum(f[:, idx] * om[:, idx], axis=1)
        name = f"Ω^{slab}_{p['alpha']}{p['beta']}"
        outline = kspace.bz_outline(model).tolist()
        res.map(f"Spin Berry curvature {name}, Fermi sea (all bands)", k[:, 0], k[:, 1], total, f"{name} ({unit})",
                outline=outline, symmetric=True)
        res.map(f"Spin Berry curvature {name}, Fermi sea (selected bands)", k[:, 0], k[:, 1], total_sel,
                f"{name} ({unit})", outline=outline, symmetric=True)
        res.summary = [("k-points", f"{len(k)} ({p['nk']}×{p['nk']}, k3 = {p['k3']:g})"),
                       ("E_F / kT", f"{p['efermi']:g} eV / {p['smearing']:g} eV"),
                       ("max |Σ f·Ω| (all bands)", f"{np.max(np.abs(total)):.4g} {unit}")]
        if ctx.engine_info.get("route") != "w90":
            (res.warnings if K.spin_source == "basis-approximate" else res.notes).append(SPIN_SOURCE_NOTE[K.spin_source])
        res.data = {"bands": idx, "total": total, "total_selected": total_sel, "k_cart": k}
        return res

    def _postw90(self, ctx, model, p):
        """postw90.x's kpath / kslice (task shc) on the run's own files: the Fermi-sea sum of all bands at E_F, T = 0,
        Qiao's spin current, fixed Kubo smearing; a spin axis n takes the components it needs."""
        from ..engines import postw90 as P9
        from ..services.bloch import spin_vector
        res = Result()
        axis, slab = spin_axis(p)
        n = spin_vector(axis)
        a, b = kubo.AXIS[p["alpha"]], kubo.AXIS[p["beta"]]
        comps = [(a, b, c) for c in range(3) if abs(n[c]) > 1e-12]
        conv = 0.5 / BOHR_ANGSTROM ** 2 if p["units"] == "au" else 1.0
        unit = "a.u." if p["units"] == "au" else "Å²"
        name = f"Ω^{slab}_{p['alpha']}{p['beta']}"
        with P9.session_for(ctx, model, res, spin=True) as s:
            if p["mode"] == "path":
                wp = P9.w90_path(path_points(p["path"]) or kspace.model_path(model), p["dk"], kspace.reciprocal(model))
                ctx.progress(0.1, f"postw90.x: spin Berry curvature at {len(wp['frac'])} k-points")
                t = s.shc_path(wp["segments"], wp["n_first"], comps, efermi=p["efermi"])
            else:
                kspace.check_xy_layer(model, "A spin-Berry-curvature map")
                sp = P9.slice_points(p["nk"], p["k3"])
                ctx.progress(0.1, f"postw90.x: spin Berry curvature at {(p['nk'] + 1) ** 2} k-points")
                t = s.kslice_shc(sp["corner"], sp["b1"], sp["b2"], p["nk"], p["nk"], comps, efermi=p["efermi"])
            P9.record(ctx, s, spin_current="qiao", kubo_smearing_eV=P9.ETA, kT=0.0)
        total = conv * sum(n[c[2]] * t[c] for c in comps)
        if p["mode"] == "path":
            res.curve(f"Spin Berry curvature {name} along the path (postw90.x)", wp["x"], "k (1/Å)",
                      [("Σ f·Ω (all bands)", total)], f"Ω^s ({unit})", ticks=[[x, lab] for x, lab in wp["ticks"]],
                      pieces=wp["pieces"])
            xs = wp["x"]
        else:
            total = total[sp["keep"]]
            k = kspace.fold_to_bz(model, sp["frac"] @ kspace.reciprocal(model))
            res.map(f"Spin Berry curvature {name}, Fermi sea (postw90.x)", k[:, 0], k[:, 1], total, f"{name} ({unit})",
                    outline=kspace.bz_outline(model).tolist(), symmetric=True)
            xs = None
        imax = int(np.argmax(np.abs(total)))
        res.summary = [("k-points", f"{len(total)}"), ("E_F", f"{p['efermi']:g} eV (T = 0)"),
                       ("max |Σ f·Ω| (all bands)", f"{total[imax]:.4g} {unit}"
                        + (f" at k = {xs[imax]:.4f} 1/Å" if xs is not None else ""))]
        notes = ["postw90.x on the Wannier run's own files: the Fermi-sea sum of all bands only (no per-band "
                 f"curvature), T = 0, Qiao's spin current, fixed Kubo smearing {P9.ETA:g} eV; {len(comps)} run(s)."]
        if p["smearing"] > 0:
            notes.append("postw90 engine: kT is not applied (T = 0).")
        if p["bands"] != "all":
            notes.append("postw90 engine: the band selection is not applied (all bands).")
        res.notes += notes
        res.data = {"total": total, **({"x": xs} if xs is not None else {})}
        return res
