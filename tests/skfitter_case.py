# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The SKFitter test case: graphene (VASP, examples/skfitter/graphene-basic: vasprun.xml + KPOINTS), p_z orbitals only.

Shared by tests/test_skfitter_fit.py and tests/make_skfitter_baseline.py, so both use the same set-up.
"""
import json
import os
import shutil
import tempfile

import _paths

DATA = os.path.join(_paths.ROOT, "examples", "skfitter", "graphene-basic")
VASPRUN = os.path.join(DATA, "vasprun.xml")
KPOINTS = os.path.join(DATA, "KPOINTS")
HAS_DATA = os.path.isfile(VASPRUN) and os.path.isfile(KPOINTS)
BASELINE = os.path.join(_paths.BASELINES, "skfitter", "graphene_pz.json")
SEED = "graphene"

# the fit set-up, in the form the web app stores it (cfg / opts of the skfitter.fit job)
CFG = {
    "orbital_config": {"C": ["pz"]}, "magnetic_orbitals": {},
    "n_bands_below": 1, "n_bands_above": 1, "n_neighbors": 2, "symprec": 1e-3,
    "fit_eta": False, "fixed_eta": 2.5, "include_soc": False, "non_orthogonal": False, "tb_nelect": None,
}
OPTS = {"method": "ls", "n_starts": 2, "refine_max_nfev": 100, "seed": 0, "k_stride": 1}


def quiet(*_args, **_kwargs):
    pass


def new_project():
    """A fresh project folder with the DFT files copied in and read; returns (project_dir, dft)."""
    import skfitter.workflow as J
    project_dir = tempfile.mkdtemp(prefix="prayoga_skfit_")
    dft = J.prepare_project(project_dir, "vasp", {"vasprun": VASPRUN, "kpoints": KPOINTS}, quiet, quiet)
    return project_dir, dft


def remove_project(project_dir):
    shutil.rmtree(project_dir, ignore_errors=True)


def run_fit(project_dir, dft, cancelled=lambda: False, progress=quiet, metric=quiet):
    import skfitter.workflow as J
    return J.run_fit_job(dict(CFG), dict(OPTS), {}, {}, project_dir, SEED, progress, metric, cancelled,
                         log=quiet, dft=dft)


def load_baseline():
    with open(BASELINE, encoding="utf-8") as fh:
        return json.load(fh)
