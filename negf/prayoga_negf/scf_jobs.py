# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The self-consistent calculations of the jobs layer (jobs.run_job dispatches here).

* ``scf``     the self-consistent potential and charge at zero bias (gates at their voltages), and T(E) on that
              potential next to the flat-band T(E).
* ``scf_iv``  a bias sweep: the self-consistent potential at every bias (each started from the nearest bias
              already solved, from 0 outwards), the Landauer current through it, and the potential profiles.

Files: sites.csv (x, y, z in the device frame, U, extra electrons per site), convergence.csv, transmission.csv /
iv.csv, profile(s).csv and PNGs of the maps, the profile, T(E) or I-V, and the convergence.
"""
from __future__ import annotations

import os

import numpy as np

from .figures_ctx import save_fig
from .density import fermi
from .observables import Cancelled, E2_H_SIEMENS, bias_grid, landauer_current, transmission, transmission_cached
from .leads import LeadCache
from .scf import Cancelled as ScfCancelled, SelfConsistent


def _figure():
    from .jobs import _figure as f
    return f()


def _write_csv(path, header, cols):
    np.savetxt(path, np.column_stack(cols), delimiter=",", header=",".join(header), comments="")


def profile(x, values, nbins):
    """Average of ``values`` over the cross-section, in nbins slices along x."""
    edges = np.linspace(x.min() - 1e-9, x.max() + 1e-9, nbins + 1)
    idx = np.clip(np.digitize(x, edges) - 1, 0, nbins - 1)
    centres = (edges[:-1] + edges[1:]) / 2
    avg = np.array([values[idx == b].mean() if np.any(idx == b) else np.nan for b in range(nbins)])
    return centres, avg


def _map_png(path, P, values, label, title, cmap):
    spread = np.ptp(P, axis=0)
    ax2 = 1 if spread[1] >= spread[2] else 2
    fig = _figure()
    ax = fig.add_subplot(111)
    vmax = float(np.abs(values).max()) or 1.0
    sc = ax.scatter(P[:, 0], P[:, ax2], c=values, s=22, cmap=cmap, vmin=-vmax, vmax=vmax)
    fig.colorbar(sc, ax=ax, label=label)
    ax.set_xlabel("x along transport (Å)")
    ax.set_ylabel(f"{'xyz'[ax2]} (Å)")
    ax.set_aspect("equal")
    ax.set_title(title)
    fig.tight_layout()
    save_fig(fig, path)


def _convergence_png(path, runs, title):
    fig = _figure()
    ax = fig.add_subplot(111)
    for label, hist in runs:
        ax.semilogy([h["iteration"] for h in hist], [max(h["max_dU_meV"], 1e-6) for h in hist], marker="o", ms=3,
                    label=label)
    ax.set_xlabel("iteration")
    ax.set_ylabel("max |ΔU| (meV)")
    ax.set_title(title)
    ax.grid(True, ls=":", alpha=0.6)
    if len(runs) > 1:
        ax.legend(frameon=False, fontsize=7, ncol=2)
    fig.tight_layout()
    save_fig(fig, path)


def _summary(sc, r):
    extra = {"max_moment": round(float(np.abs(r["moments"]).max()), 6)} if "moments" in r else {}
    return {**extra, "bias": r["bias"], "converged": r["converged"], "iterations": r["iterations"], "seconds": r["seconds"],
            "max_dU_meV": r["history"][-1]["max_dU_meV"] if r["history"] else None,
            "induced_electrons": round(float(r["dn"].sum()), 6),
            "U_min": round(float(r["U"].min()), 6), "U_max": round(float(r["U"].max()), 6)}


def run_scf(s: dict, dm, out: str, result: dict, progress=None, cancelled=None, log=print):
    es = s["electrostatics"]
    from .jobs import device_field
    dev = {"transport_axis": s["transport_axis"], "length": s["length"], "cells": s["cells"],
           "lead_cells": s["lead_cells"], "field": device_field(s.get("field"))}
    sc = SelfConsistent(dm, dev, es, log=log)
    result["device"].update({"sites": sc.n_sites, "blocks": len(sc.dev.blocks), "poisson_grid": list(sc.grid.shape)})
    result["electrostatics"] = {"gates": sc.gates, "dielectrics": sc.dielectrics, "x_ends": list(sc.x_ends),
                                "extent": [list(map(float, sc.extent[0])), list(map(float, sc.extent[1]))]}
    P = sc.frame_positions
    x = P[:, 0]
    nbins = max(4, int(s["length"]) * 2)
    max_it = int(es["max_iter"])

    def stopped():
        return cancelled is not None and cancelled()

    try:
        if s["calculation"] == "scf":
            e = s["energies"]
            E = np.linspace(e["min"], e["max"], int(e["n"]))
            total = max_it + len(E)

            def it_progress(it, err):
                if progress is not None:
                    progress(it, total)
            r = sc.solve(0.0, progress=it_progress, cancelled=cancelled)
            if not r["converged"]:
                log(f"[SCF] NOT converged in {r['iterations']} iterations (last max|dU| "
                    f"{r['history'][-1]['max_dU_meV']} meV): results are those of the last iteration")
            T_0, ch = transmission(sc.fsyst, dm, E, params={"V": lambda site: 0.0}, cancelled=cancelled)
            spinT = None
            if sc.magnetic or sc.non_orthogonal:            # spin channels / overlap in the potential: RGF (Caroli)
                Tc = sc.channel_transmission(r, E)
                if len(Tc) == 2:
                    spinT = Tc
                    T_sc = (Tc[0] + Tc[1]) / 2               # per spin, like the flat-band T of a degenerate model
                else:
                    T_sc = Tc[0]
                if progress is not None:
                    progress(total, total)
            else:
                T_sc, _ = transmission(sc.fsyst, dm, E, params={"V": sc.potential_function(r["U"])}, cancelled=cancelled,
                                       progress=(lambda d, n: progress(max_it + d, total)) if progress else None)
            result.update({"scf": _summary(sc, r), "history": r["history"], "E": E.tolist(), "T": T_sc.tolist(),
                           "T_flat": T_0.tolist(), "channels": ch.tolist(),
                           "positions": P.round(4).tolist(), "U": r["U"].round(6).tolist(),
                           "dn": r["dn"].round(8).tolist()})
            cols, head = [P[:, 0], P[:, 1], P[:, 2], r["U"], r["dn"]], ["x_A", "y_A", "z_A", "U_eV", "extra_electrons"]
            if sc.magnetic:
                m = r["moments"]
                cols.append(m)
                head.append("moment_muB")
                result["moments"] = m.round(6).tolist()
                result["hubbard"] = {"U": sc.hub["U"], "seed": sc.hub["seed"], "lead_magnetism": sc.hub["lead_magnetism"],
                                     "max_moment": round(float(np.abs(m).max()), 6),
                                     "total_moment": round(float(m.sum()), 6),
                                     "leads": [{"converged": st["converged"], "iterations": st["iterations"],
                                                "max_moment": round(float(np.abs(st["moments"]).max()), 6)}
                                               for st in sc.lead_states]}
                if spinT is not None:
                    result["T_up"], result["T_down"] = spinT[0].tolist(), spinT[1].tolist()
            _write_csv(os.path.join(out, "sites.csv"), head, cols)
            tcols, thead = [E, T_sc, T_0, ch], ["E_minus_EF_eV", "T_selfconsistent", "T_flat_band", "channels"]
            if spinT is not None:
                tcols += [spinT[0], spinT[1]]
                thead += ["T_up", "T_down"]
            _write_csv(os.path.join(out, "transmission.csv"), thead, tcols)
            xc, Up = profile(x, r["U"], nbins)
            _, dnp = profile(x, r["dn"], nbins)
            result.update({"profile_x": xc.tolist(), "profile_U": Up.tolist(), "profile_dn": dnp.tolist()})
            _write_csv(os.path.join(out, "profile.csv"), ["x_A", "U_eV", "extra_electrons_per_site"], [xc, Up, dnp])
            _write_csv(os.path.join(out, "convergence.csv"), ["iteration", "max_dU_meV", "charge_e"],
                       [[h["iteration"] for h in r["history"]], [h["max_dU_meV"] for h in r["history"]],
                        [h["charge_e"] for h in r["history"]]])
            name = s["name"] or "Self-consistent"
            _map_png(os.path.join(out, "potential.png"), P, r["U"], "U (eV)", f"{name}: potential energy U", "RdBu_r")
            _map_png(os.path.join(out, "charge.png"), P, r["dn"], "extra electrons per site",
                     f"{name}: induced charge", "PuOr")
            fig = _figure()
            ax = fig.add_subplot(111)
            ax.plot(E, T_0, color="#9a9aa0", lw=1.0, label="flat band")
            ax.plot(E, T_sc, color="#2e213e", lw=1.4, label="self-consistent" + (" (spin average)" if spinT else ""))
            if spinT is not None:
                ax.plot(E, spinT[0], color="#c0392b", lw=1.0, ls="--", label="spin up")
                ax.plot(E, spinT[1], color="#2471a3", lw=1.0, ls=":", label="spin down")
            ax.set_xlabel("E − E$_F$ (eV)")
            ax.set_ylabel("Transmission T(E)")
            ax.set_title(name)
            ax.legend(frameon=False)
            ax.grid(True, ls=":", alpha=0.6)
            fig.tight_layout()
            save_fig(fig, os.path.join(out, "transmission.png"))
            _convergence_png(os.path.join(out, "convergence.png"), [("V = 0", r["history"])], f"{name}: convergence")
            if sc.magnetic:
                _map_png(os.path.join(out, "moments.png"), P, r["moments"], "moment (μB)",
                         f"{name}: magnetic moments (Hubbard U)", "coolwarm")
                result["files"]["moments_png"] = "moments.png"
            result["files"].update({"sites": "sites.csv", "csv": "transmission.csv", "profile": "profile.csv",
                                    "convergence": "convergence.csv", "png": "transmission.png",
                                    "potential_png": "potential.png", "charge_png": "charge.png",
                                    "convergence_png": "convergence.png"})
            return result

        # scf_iv: the bias sweep, from 0 outwards
        iv = s["iv"]
        biases = np.linspace(iv["bias_min"], iv["bias_max"], int(iv["n"]))
        order = np.argsort(np.abs(biases), kind="stable")
        solved = {}
        lc = LeadCache(sc.fsyst, dm)
        I = np.zeros(len(biases))
        runs = []
        for done, k in enumerate(order, start=1):
            V = float(biases[k])
            near = min(solved, key=lambda b: abs(b - V), default=None)
            U0 = solved[near]["U"] if near is not None else None
            W0 = solved[near]["W"] if near is not None else None
            r = sc.solve(V, U0=U0, W0=W0, cancelled=cancelled)
            solved[V] = r
            if not r["converged"]:
                log(f"[SCF] bias {V:+.3f} V NOT converged in {r['iterations']} iterations")
            grid = bias_grid(sc.mu, V, sc.kT, float(iv["dE"]))
            if sc.magnetic or sc.non_orthogonal:            # RGF: sum over spin channels with their weights
                Tc = sc.channel_transmission(r, grid, V)
                window = fermi(grid, sc.mu + V / 2, sc.kT) - fermi(grid, sc.mu - V / 2, sc.kT)
                trapz = getattr(np, "trapezoid", None) or np.trapz
                Tw = sum(w * T for (_, w), T in zip(sc.channels, Tc))
                I[k] = E2_H_SIEMENS * trapz(Tw * window, grid) if V != 0 else 0.0
            else:
                T, _ = transmission_cached(lc, grid, params={"V": sc.potential_function(r["U"])}, shifts=[V / 2, -V / 2])
                I[k] = landauer_current(grid, T, sc.mu + V / 2, sc.mu - V / 2, sc.kT, dm)
            runs.append((f"V = {V:+.2f}", r["history"]))
            if progress is not None:
                progress(done, len(biases))
            if stopped():
                raise Cancelled("Stopped by the user")
        G = np.gradient(I, biases) if len(biases) > 1 else np.full_like(I, np.nan)
        rs = [solved[float(b)] for b in biases]
        xc = profile(x, rs[0]["U"], nbins)[0]
        profiles = np.array([profile(x, r["U"], nbins)[1] for r in rs])
        if sc.magnetic:
            result["moments_by_bias"] = [r["moments"].round(6).tolist() for r in rs]
            result["positions"] = P.round(4).tolist()
        result.update({"V": biases.tolist(), "I": I.tolist(), "G": G.tolist(), "mode": "self-consistent",
                       "mu": sc.mu, "temperature_K": float(es["temperature_K"]),
                       "scf": [_summary(sc, r) for r in rs], "profile_x": xc.tolist(),
                       "profiles_U": profiles.round(6).tolist()})
        _write_csv(os.path.join(out, "iv.csv"), ["V_volt", "I_ampere", "dIdV_siemens", "converged", "iterations"],
                   [biases, I, G, [int(r["converged"]) for r in rs], [r["iterations"] for r in rs]])
        _write_csv(os.path.join(out, "profiles.csv"), ["x_A"] + [f"U_eV_at_{b:+.4f}V" for b in biases],
                   [xc] + list(profiles))
        name = s["name"] or "I–V"
        fig = _figure()
        ax = fig.add_subplot(111)
        ax.plot(biases, I * 1e6, color="#2e213e", lw=1.4, marker="o", ms=3)
        ax.set_xlabel("Bias V (V)")
        ax.set_ylabel("Current I (µA)")
        ax.set_title(f"{name} (self-consistent)")
        ax.grid(True, ls=":", alpha=0.6)
        fig.tight_layout()
        save_fig(fig, os.path.join(out, "iv.png"))
        fig = _figure()
        ax = fig.add_subplot(111)
        import matplotlib.cm as cm
        for i, (b, pr) in enumerate(zip(biases, profiles)):
            ax.plot(xc, pr, color=cm.coolwarm(i / max(1, len(biases) - 1)), lw=1.2, label=f"{b:+.2f} V")
        ax.set_xlabel("x along transport (Å)")
        ax.set_ylabel("U averaged over the cross-section (eV)")
        ax.set_title(f"{name}: potential profiles")
        ax.legend(frameon=False, fontsize=7, ncol=2)
        ax.grid(True, ls=":", alpha=0.6)
        fig.tight_layout()
        save_fig(fig, os.path.join(out, "profiles.png"))
        _convergence_png(os.path.join(out, "convergence.png"), runs, f"{name}: convergence")
        result["files"].update({"csv": "iv.csv", "profiles": "profiles.csv", "png": "iv.png",
                                "profiles_png": "profiles.png", "convergence_png": "convergence.png"})
        return result
    except ScfCancelled as exc:
        raise Cancelled(str(exc)) from None
