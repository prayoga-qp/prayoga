# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The spin-orbit constant λ(<element>, d) of a fit from the spin-orbit splittings of the DFT bands.

At the high-symmetry k-points of the fit, DFT levels closer than `--tol` (eV) form (near-)degenerate multiplets that
spin-orbit coupling splits; λ is scanned and the value whose model multiplet widths match the DFT widths best (least
squares) is printed. Meant for weak spin-orbit coupling (3d metals), where the splittings are smaller than the
remaining band errors and the fit itself cannot see λ; with strong coupling (Pt) the multiplets mix and the fitted λ
is the better one.

    python tools/qe_soc_metals/lambda_from_splittings.py <project folder> <seed> <element> [--max 0.12] [--tol 0.12]

<project folder> holds the DFT files and <seed>_fit.json / _gui.json of a saved fit (skfitter.workflow layout; _settings.json since SKFitter 1.1).
"""
import argparse, contextlib, io, json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in ("skfitter", "tb"):
    sys.path.insert(0, os.path.join(ROOT, p))
import numpy as np


def multiplets(E, tol):
    out, cur = [], [0]
    for i in range(1, len(E)):
        if E[i] - E[i - 1] < tol:
            cur.append(i)
        else:
            out.append(cur)
            cur = [i]
    out.append(cur)
    return [c for c in out if len(c) > 1]


def main(argv=None):
    import skfitter.workflow as J
    ap = argparse.ArgumentParser()
    ap.add_argument("project"); ap.add_argument("seed"); ap.add_argument("element")
    ap.add_argument("--max", type=float, default=0.12); ap.add_argument("--tol", type=float, default=0.12)
    a = ap.parse_args(argv)
    cfg = json.load(open(J.sidecar_path(a.project, a.seed)))["config"]
    with contextlib.redirect_stdout(io.StringIO()):
        f = J.build_fitter(cfg, a.project)
        if not f.load_optimised_params(a.seed, a.project):
            raise SystemExit("no saved fit")
    T = np.asarray(f.target_dft_bands)
    sym, _ = f._symmetry_k_indices()
    groups = [(k, c) for k in sym for c in multiplets(np.sort(T[k]), a.tol)]
    wd = np.array([np.sort(T[k])[c[-1]] - np.sort(T[k])[c[0]] for k, c in groups])
    P = dict(f.opt_params)
    key = f"lambda_{a.element}_d"

    def widths(lam):
        P[key] = lam
        w = []
        for k, c in groups:
            E = np.sort(np.linalg.eigvalsh(f.build_hamiltonian(f.kpoints[k], P)))[f.target_tb_band_indices]
            w.append(E[c[-1]] - E[c[0]])
        return np.array(w)
    lams = np.linspace(0.0, a.max, 121)
    best = float(lams[int(np.argmin([np.sum((widths(x) - wd) ** 2) for x in lams]))])
    print(json.dumps({"multiplets": len(groups), "lambda_fitted": round(float(f.opt_params[key]), 4),
                      "lambda_from_splittings": round(best, 4)}))


if __name__ == "__main__":
    main()
