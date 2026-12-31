# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Where NEGF Transport gets its model: a saved SKFitter project, or a model file.

``model_from_project(project_dir, seed)`` returns the SKModel of the fit saved in an SKFitter project folder
(``<seed>_fit.json`` + ``<seed>_settings.json`` + the DFT files the fit was made from). The model is written next to
the fit as ``<seed>_model.json`` the first time, so later runs, other projects and the server need only that file.
"""
from __future__ import annotations

import os

from .model import SKModel, model_path


def model_from_project(project_dir: str, seed: str, refresh: bool = False, log=print) -> SKModel:
    path = model_path(project_dir, seed)
    fit = os.path.join(project_dir, f"{seed}_fit.json")
    if (not refresh and os.path.isfile(path)
            and (not os.path.isfile(fit) or os.path.getmtime(path) >= os.path.getmtime(fit))):
        return SKModel.load(path)
    import skfitter.workflow as J
    cfg = J.read_sidecar(project_dir, seed).get("config")
    if not cfg:
        cfg = J.config_from_settings(project_dir, seed, None)
    if not cfg:
        raise FileNotFoundError(f"No saved SKFitter fit '{seed}' (with its set-up) in {project_dir}.")
    # the full-precision <seed>_fit.json; SKFitter's own lookup takes the newest file, which can be the
    # 6-decimal _fit.txt written just after it
    param_file = fit if os.path.isfile(fit) else None
    with J.captured(log):
        fitter = J.build_fitter(cfg, project_dir)
        ok = fitter.load_optimised_params(seed, project_dir, param_file=param_file, strict=True)
    if not ok:
        raise RuntimeError(f"The saved fit '{seed}' in {project_dir} does not match its set-up; refit in SKFitter.")
    model = SKModel.from_fitter(fitter, source={"project": os.path.abspath(project_dir), "seed": seed,
                                                "fit_file": os.path.basename(param_file or fitter.loaded_param_file),
                                                "rmse_meV": float(J.fit_rmse(fitter)) * 1000})
    model.save(path)
    log(f"[NEGF] Wrote {os.path.basename(path)}")
    return model
