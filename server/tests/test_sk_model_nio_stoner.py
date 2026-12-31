# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The SK model Properties and NEGF Transport use (prayoga_tb.sk.SKModel, built with SKModel.from_fitter as the model
step does) against SKFitter's own fast model, with Stoner exchange (SKFitter 1.1.2, exchange = "stoner": Δ of a class =
I × |m_class|), on the illustrative NiO example (examples/dft/dft-nio: AFM-II, DFT+U).

An older prayoga_tb (properties-transport, before the SKFitter 1.1 swap) imported skfitter.neighbour_pairs and its
lightweight fitter had no exchange mode, so the per-class / Stoner Δ were dropped: H(k) eigenvalues 1.5-2 eV off. Here
the class splittings reach the model as the delta_spin_orbit<class>_* keys SKFitter derives into the fitted parameters
(as a saved fit carries them); the eigenvalues must agree to 1e-5 eV at Γ and a general k, through SKModel.bloch, the
saved-and-read model file and the Properties kernel. The parameters are made-up values, not a fit."""
import gzip
import os
import shutil
import tempfile

import numpy as np
import pytest

from conftest import ROOT
from prayoga_server.products import skfitter as K

NIO = os.path.join(ROOT, "examples", "dft", "dft-nio")
CFG = {"orbital_config": {"Ni": ["s", "p", "d_t2g", "d_eg"], "O": ["p"]}, "magnetic_orbitals": {"Ni": ["s", "d_t2g", "d_eg"]},
       "n_bands_below": 8, "n_bands_above": 4, "n_neighbors": 3, "hopping_mode": "shell",
       "site_classes": "magnetic", "exchange": "stoner", "stoner_orbitals": {"Ni": ["d_t2g", "d_eg"]}}


@pytest.mark.skipif(not os.path.isfile(os.path.join(NIO, "qe_bands.xml.gz")), reason="needs examples/dft/dft-nio")
def test_sk_model_matches_skfitters_fast_model():
    from prayoga_properties.services.bloch import Kernel
    from prayoga_tb import load_model
    from prayoga_tb.sk import SKModel
    tmp = tempfile.mkdtemp(prefix="sk-stoner-")
    try:
        with gzip.open(os.path.join(NIO, "qe_bands.xml.gz"), "rb") as src, \
                open(os.path.join(tmp, "qe_bands.xml"), "wb") as dst:
            shutil.copyfileobj(src, dst)
        for name in ("qe_bands.in", "qe_scf.out"):
            shutil.copy(os.path.join(NIO, name), tmp)
        names = {"qe_xml": "qe_bands.xml", "qe_bands_in": "qe_bands.in", "qe_scf": "qe_scf.out"}
        J = K._J()
        dft = J.prepare_project(tmp, "espresso", {r: os.path.join(tmp, n) for r, n in names.items()},
                                lambda *_: None, lambda *_: None)
        m = dft["meta"]
        cfg = K.normalize_cfg(CFG, m["elements"], len(m["sites"]))
        with J.captured(lambda *_: None):
            f = J.build_fitter(cfg, tmp)
        assert f.exchange == "stoner" and f.is_magnetic
        rng = np.random.default_rng(1)                       # made-up parameters, I_* > 0
        f.opt_params = {k: float(rng.uniform(0.5, 2.0) if k.startswith("I_") else rng.uniform(-1.5, 1.5))
                        for k in f._get_param_keys()}
        f.opt_params.update(f.stoner_class_deltas(f.opt_params))      # as a saved fit carries them
        model = SKModel.from_fitter(f)
        assert any(k.startswith("delta_spin_orbit") for k in model.params)       # the class Δ = I × |m_class|
        back = load_model(model.save(os.path.join(tmp, "nio_model.json")))         # as Properties reads it
        kern = Kernel(back)
        fm = f._prepare_fast_model()
        d = np.asarray(fm["d_vec"], float)
        B = 2 * np.pi * np.linalg.inv(np.asarray(f.structure.lattice.matrix, float)).T
        for k in (np.zeros(3), np.array([0.13, 0.27, 0.41]) @ B):
            out = f._fast_H_S(f.opt_params, np.exp(1j * (k[None] @ d.T)))
            ref = np.linalg.eigvalsh((out[0] if isinstance(out, tuple) else out)[0])
            for H in (model.bloch(k), back.bloch(k), kern.H(k[None])[0]):
                assert np.abs(np.linalg.eigvalsh(H) - ref).max() < 1e-5
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_stoner_parameters_without_class_splittings_are_refused():
    """A model file with I_<El>_<x> but no delta_spin_orbit<class>_* keys would lose the exchange silently."""
    from prayoga_tb.sk import SKModel
    kw = dict(lattice=np.eye(3) * 4, species=["Ni"], frac_coords=[[0, 0, 0]], site_orbitals=[["d_eg"]],
              eq_site_map=[0], cutoff=3.0, d0=4.0, is_magnetic=True)
    with pytest.raises(ValueError, match="Stoner"):
        SKModel(params={"e_orbit0_Ni_d_eg": -2.0, "I_Ni_d_eg": 5.0}, **kw)
    m = SKModel(params={"e_orbit0_Ni_d_eg": -2.0, "I_Ni_d_eg": 5.0, "delta_spin_orbit0_Ni_d_eg": 8.4}, **kw)
    e = np.linalg.eigvalsh(m.bloch(np.zeros(3)))
    assert np.allclose(e, [-6.2, -6.2, 2.2, 2.2])                        # -2 ∓ Δ/2
