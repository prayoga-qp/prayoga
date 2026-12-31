# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The optical conductivity σ_ab(ħω) (Kubo-Greenwood, interband) by postw90.x (berry_task = kubo) on a Wannier run's
own files: the symmetric (absorptive) part of the diagonal and off-diagonal components, the antisymmetric (Hall /
magneto-optical) part, and the joint density of states."""
from __future__ import annotations

import numpy as np

from .. import register
from ..core.calculator import Calculator, Cost, Requires, Result, seconds_per_k
from ..core.inputs import Choice, EnergyGrid, Mesh, Number
from ..services import kspace

SYM = ["xx", "yy", "zz", "xy", "xz", "yz"]
ANTI = ["yz", "zx", "xy"]


@register
class OpticalConductivity(Calculator):
    id = "optical.kubo"
    title = "Optical conductivity"
    help = ("Interband optical conductivity σ_ab(ħω) from the Kubo-Greenwood formula (postw90.x on the Wannier run's own "
            "files; needs a Wannier model whose run kept its postw90 files): the symmetric part (Re: absorption), the "
            "antisymmetric part (the optical Hall / magneto-optical response, non-zero with broken time reversal) and "
            "the joint density of states. The Drude (intraband) term is not included.")
    formula = (r"\sigma_{ab}(\hbar\omega) = \frac{i e^2\hbar}{N_k V}\sum_{\mathbf k}\sum_{n,m}"
               r"\frac{f_m - f_n}{\varepsilon_m - \varepsilon_n}\frac{\langle m|v_a|n\rangle\langle n|v_b|m\rangle}"
               r"{\varepsilon_m - \varepsilon_n - \hbar\omega - i\eta}")
    requires = Requires(dims=(1, 2, 3))
    engines = ("postw90",)
    inputs = {
        "mesh": Mesh("k-mesh", (30, 30, 30)),
        "freqs": EnergyGrid("Photon energies ħω", (0.0, 6.0, 301)),
        "efermi": Number("E_F", 0.0, unit="eV", help="relative to the model's E_F"),
        "smearing": Choice("Smearing η", "adaptive", [("adaptive", "adaptive (postw90)"), ("fixed", "fixed width")]),
        "width": Number("Fixed width", 0.05, unit="eV", min=1e-5, advanced=True),
    }

    def cost(self, model, p):
        D = sum(model.norbs(i) for i in range(model.n_sites))
        n = int(np.prod(kspace.effective_mesh(model, p["mesh"])))
        return Cost(n, D, n * seconds_per_k(D, 5))

    def check(self, model, params):
        p = super().check(model, params)
        if p["freqs"]["min"] < 0 or p["freqs"]["max"] <= p["freqs"]["min"]:
            raise ValueError("freqs: photon energies from 0 eV up, max > min")
        return p

    def run(self, ctx, model, p):
        from ..engines import postw90 as P9
        res = Result()
        nk = kspace.effective_mesh(model, p["mesh"])
        w = np.linspace(p["freqs"]["min"], p["freqs"]["max"], p["freqs"]["n"])
        width = float(p["width"]) if p["smearing"] == "fixed" else None
        ctx.progress(0.05, f"postw90.x: optical conductivity on a {nk[0]}×{nk[1]}×{nk[2]} mesh")
        with P9.session_for(ctx, model, res, collinear=True) as s:
            out = s.kubo(nk, w, efermi=p["efermi"], smearing=width)
            channels = dict(s.last) if isinstance(s, P9.CollinearSession) else None
            P9.record(ctx, s, smearing="fixed" if width else "adaptive (postw90)", smearing_eV=width,
                      **({"smearing_per_channel": "the same in both"} if channels else {}))
        S, A = out["S"], out["A"]
        res.curve("Re σ (absorptive), diagonal", w, "ħω (eV)", [(f"Re σ_{c}", S[c].real) for c in ("xx", "yy", "zz")],
                  "S/cm")
        res.curve("Im σ, diagonal", w, "ħω (eV)", [(f"Im σ_{c}", S[c].imag) for c in ("xx", "yy", "zz")], "S/cm")
        if max(np.abs(S[c]).max() for c in ("xy", "xz", "yz")) > 1e-6 * max(1.0, np.abs(S["xx"]).max()):
            res.curve("Re σ (absorptive), off-diagonal symmetric", w, "ħω (eV)",
                      [(f"Re σ_({c})", S[c].real) for c in ("xy", "xz", "yz")], "S/cm")
        res.curve("Optical Hall σ^A (antisymmetric part)", w, "ħω (eV)",
                  [(f"Re σ^A_{c}", A[c].real) for c in ANTI] + [(f"Im σ^A_{c}", A[c].imag) for c in ANTI], "S/cm")
        res.curve("Joint density of states", w, "ħω (eV)", [("JDOS", out["jdos"])], "1 / (eV Å³)")
        avg = (S["xx"].real + S["yy"].real + S["zz"].real) / 3
        imax = int(np.argmax(avg))
        res.summary = [("k-mesh", f"{nk[0]}×{nk[1]}×{nk[2]}, η " + (f"{width:g} eV" if width else "adaptive")),
                       ("E_F", f"{p['efermi']:g} eV (relative to the model's)"),
                       ("max Re σ_av", f"{avg[imax]:.4g} S/cm at ħω = {w[imax]:.3f} eV"),
                       ("max |σ^A_xy|", f"{np.abs(A['xy']).max():.4g} S/cm")]
        res.notes.append("postw90.x on the Wannier run's own files (berry_task = kubo): the interband term only; "
                         "σ^A vanishes with time-reversal symmetry.")
        res.data = {"freqs": w, "sigma_S": {c: [S[c].real, S[c].imag] for c in SYM},
                    "sigma_A": {c: [A[c].real, A[c].imag] for c in ANTI}, "jdos": out["jdos"]}
        if channels:
            self._channels(ctx, res, w, channels, avg)
        return res

    @staticmethod
    def _channels(ctx, res, w, channels, avg):
        """A collinear run: each spin channel's σ and JDOS (which transitions make an absorption edge), and σ^A per
        channel as a check - without spin-orbit coupling a spinless channel has time-reversal symmetry, so its σ^A
        is zero up to numerical noise; the size is reported, not used as a result."""
        names = {"up": "↑", "down": "↓"}
        res.data["channels"] = {c: {"sigma_S": {k: [v["S"][k].real, v["S"][k].imag] for k in SYM},
                                    "sigma_A": {k: [v["A"][k].real, v["A"][k].imag] for k in ANTI},
                                    "jdos": v["jdos"]} for c, v in channels.items()}
        res.curve("Re σ_av per spin channel", w, "ħω (eV)",
                  [(f"Re σ_av {names[c]}", (v["S"]["xx"].real + v["S"]["yy"].real + v["S"]["zz"].real) / 3)
                   for c, v in channels.items()] + [("Re σ_av (sum)", avg)], "S/cm")
        res.curve("Joint density of states per spin channel", w, "ħω (eV)",
                  [(f"JDOS {names[c]}", v["jdos"]) for c, v in channels.items()], "1 / (eV Å³)")
        scale = max(float(np.abs(v["S"][k]).max()) for v in channels.values() for k in SYM) or 1.0
        check = {c: float(max(np.abs(v["A"][k]).max() for k in ANTI)) for c, v in channels.items()}
        ctx.engine_info["sigma_A_check"] = {**{c: x for c, x in check.items()}, "scale_S": scale}
        res.summary.append(("σ^A per channel (check)", ", ".join(f"{names[c]} {x:.3g}" for c, x in check.items())
                            + f" S/cm (σ^S up to {scale:.3g})"))
        if max(check.values()) > 1e-3 * scale:
            res.warnings.append(f"σ^A of a spin channel is up to {max(check.values()):.3g} S/cm ({max(check.values()) / scale:.1e} "
                                "of σ^S): a spinless channel should have none - check the Wannier run (symmetry, "
                                "convergence).")
        res.notes.append("A collinear run: σ and the JDOS are the sums of the two spin channels (dipole transitions keep "
                         "the spin; each channel one electron per state); each channel's are in the data and views.")
