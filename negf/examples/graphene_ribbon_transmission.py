# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""T(E) of a graphene ribbon from an SKFitter model (NEGF Transport, Phase 0 demo).

    python negf/examples/graphene_ribbon_transmission.py                      # the bundled graphene p_z model
    python negf/examples/graphene_ribbon_transmission.py --project DIR --seed graphene   # your own saved fit

Writes ribbon_transmission.png and ribbon_transmission.csv next to this script (or into --out).
"""
import argparse
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for d in (os.path.join(ROOT, "negf"), os.path.join(ROOT, "skfitter")):
    if d not in sys.path:
        sys.path.insert(0, d)

from prayoga_negf import SKModel                       # noqa: E402
from prayoga_negf.observables import conductance, transmission  # noqa: E402
from prayoga_negf.system import device                 # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default=os.path.join(HERE, "models", "graphene_pz_model.json"))
    ap.add_argument("--project", help="SKFitter project folder with a saved fit (instead of --model)")
    ap.add_argument("--seed", default="graphene")
    ap.add_argument("--width", type=int, default=8, help="cells across the ribbon")
    ap.add_argument("--length", type=int, default=6, help="cells in the scattering region")
    ap.add_argument("--emin", type=float, default=-3.0)
    ap.add_argument("--emax", type=float, default=3.0)
    ap.add_argument("--n", type=int, default=301)
    ap.add_argument("--out", default=HERE)
    a = ap.parse_args()

    if a.project:
        from prayoga_negf.sources import model_from_project
        model = model_from_project(a.project, a.seed)
    else:
        model = SKModel.load(a.model)
    fsyst = device(model, transport_axis=0, length=a.length, cells={1: a.width, 2: 1})[0].finalized()
    energies = np.linspace(a.emin, a.emax, a.n)
    T, modes = transmission(fsyst, model, energies)
    G = conductance(T, model)

    os.makedirs(a.out, exist_ok=True)
    np.savetxt(os.path.join(a.out, "ribbon_transmission.csv"), np.column_stack([energies, T, modes, G]),
               delimiter=",", header="E_minus_EF_eV,T,open_channels,G_e2_per_h", comments="")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.plot(energies, T, color="#2e213e", lw=1.5)
    ax.set_xlabel("E − E$_F$ (eV)")
    ax.set_ylabel("Transmission T(E)")
    ax.set_title(f"Graphene ribbon, {a.width} cells wide ({len(fsyst.sites)} sites in the device)")
    ax.grid(True, ls=":", alpha=0.6)
    fig.tight_layout()
    fig.savefig(os.path.join(a.out, "ribbon_transmission.png"), dpi=200)
    print(f"Wrote ribbon_transmission.png/.csv to {a.out}")


if __name__ == "__main__":
    main()
