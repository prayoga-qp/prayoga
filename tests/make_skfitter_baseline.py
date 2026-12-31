# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Write the SKFitter regression baseline (tests/baselines/skfitter/graphene_pz.json).

Needs the science stack (scipy, pymatgen, wannierberri) and examples/skfitter/graphene-basic (vasprun.xml + KPOINTS).

    python tests/make_skfitter_baseline.py

Run it only when a change to the fitting is intended, and say so in the commit message. The baseline stores
the fitted parameters, the RMSE and the tight-binding bands at those parameters, so the tests can check
both the Hamiltonian (same parameters -> same bands) and the fit quality (a new fit is not worse).
"""
import json
import os
import platform
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import skfitter_case as case  # noqa: E402


def main():
    if not case.HAS_DATA:
        sys.exit(f"Missing {case.VASPRUN} or {case.KPOINTS}")
    import scipy
    project_dir, dft = case.new_project()
    try:
        res = case.run_fit(project_dir, dft)
        fitter = res["fitter"]
        keys = list(res["keys"])
        params = {k: float(v) for k, v in fitter.opt_params.items()}      # incl. derived keys (e_site..., eta)
        bands = np.asarray(fitter.tb_bands)[:, fitter.target_tb_band_indices]
        out = {
            "about": "SKFitter regression baseline: graphene p_z fit, see tests/skfitter_case.py",
            "made_with": {"python": platform.python_version(), "numpy": np.__version__, "scipy": scipy.__version__,
                          "platform": platform.platform()},
            "cfg": case.CFG, "opts": case.OPTS,
            "nk": int(len(fitter.kpoints)), "target_tb_band_indices": list(map(int, fitter.target_tb_band_indices)),
            "target_dft_shape": list(np.shape(fitter.target_dft_bands)),
            "param_keys": keys, "params": params,
            "rmse_eV": float(res["rmse"]),
            "tb_target_bands_eV": np.round(bands, 10).tolist(),
        }
    finally:
        case.remove_project(project_dir)
    os.makedirs(os.path.dirname(case.BASELINE), exist_ok=True)
    with open(case.BASELINE, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    print(f"wrote {os.path.relpath(case.BASELINE)}: {len(keys)} parameters, RMSE {out['rmse_eV'] * 1000:.2f} meV")


if __name__ == "__main__":
    main()
