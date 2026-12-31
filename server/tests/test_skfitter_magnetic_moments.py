# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Magnetic runs by their site moments (testing-log issue 24) and SKFitter's Stoner exchange in the web set-up
(SKFitter 1.1.3: its magnetic_from_moments / magnetic_possible / dft_window(cfg); PRAYOGA's S4 workaround is gone).

A compensated antiferromagnet (identical up and down bands, net moment 0, but a large |m| on every magnetic site) was
read as spin-degenerate, so the web offered no magnetic options. It is magnetic by its SCF site moments (any
|m| >= 0.5 μB), as SKFitter's CLI treats it: with magnetic orbitals and site classes from the moments the model is
spin-doubled, the band window counts both spins, and exchange = "stoner" ties each class's Δ to I × |m|."""
import pytest

from prayoga_server.products import skfitter as K

SITES = [{"symbol": s} for s in ("Ni", "Ni", "O", "O")]


def meta(moments, magnetic=False, soc=False):
    return {"moments": moments, "magnetic": magnetic, "soc": soc, "sites": SITES, "elements": ["Ni", "O"]}


def test_magnetic_from_moments():
    afm = meta([1.68, -1.68, 0.0, 0.0])
    assert K.magnetic_from_moments(afm) and K.compensated(afm) and K.magnetic_possible(afm)
    assert not K.magnetic_from_moments(meta([0.3, -0.3, 0.0, 0.0]))            # below 0.5 μB: not magnetic
    assert not K.compensated(meta([2.2, 2.2, 0, 0], magnetic=True))            # spin-split bands: an ordinary magnet
    assert not K.compensated(meta([2.2, -2.2, 0, 0], soc=True))                # noncollinear: one spinor channel
    assert not K.magnetic_possible(meta(None))
    s = K.moment_summary(afm)
    assert s == {"net": 0.0, "elements": {"Ni": {"min": 1.68, "max": 1.68, "up": 1, "down": 1}}, "compensated": True}
    # model size: magnetic orbitals with site classes from the moments make the compensated model spin-doubled
    # (SKFitter 1.1.3's model_magnetic; without the classes the set-up is refused, magnetic_error below)
    cfg = {"orbital_config": {"Ni": ["s", "d"], "O": ["p"]}, "magnetic_orbitals": {"Ni": ["d"]}}
    assert K.model_dim({**afm, "sites": SITES}, dict(cfg, site_classes="magnetic")) == 2 * (2 * 6 + 2 * 3)
    assert K.model_dim({**afm, "sites": SITES}, cfg) == 2 * 6 + 2 * 3


def test_compensated_needs_magnetic_site_classes():
    afm = meta([1.68, -1.68, 0.0, 0.0])
    cfg = {"magnetic_orbitals": {"Ni": ["d"]}}
    assert "compensated magnet" in K.magnetic_error(afm, cfg)
    with pytest.raises(ValueError, match="need site classes from the magnetic order"):
        K.check_magnetic(afm, cfg)
    assert K.magnetic_error(afm, dict(cfg, site_classes="magnetic")) == ""
    assert K.magnetic_error(afm, {"magnetic_orbitals": {}}) == ""              # not a magnetic model: nothing to say
    assert K.magnetic_error(meta([2.2, 2.2, 0, 0], magnetic=True), cfg) == ""  # spin-split: classes optional


def test_stoner_options():
    base = {"orbital_config": {"Ni": ["s", "d_t2g", "d_eg"], "O": ["p"]},
            "magnetic_orbitals": {"Ni": ["s", "d_t2g", "d_eg"]}, "site_classes": "magnetic"}
    cfg = K.normalize_cfg(dict(base, exchange="stoner", stoner_orbitals={"Ni": ["d_t2g", "d_eg"]}), ["Ni", "O"])
    assert cfg["exchange"] == "stoner" and cfg["stoner_orbitals"] == {"Ni": ["d_t2g", "d_eg"]}
    assert "stoner_orbitals" not in K.normalize_cfg(dict(base, exchange="stoner"), ["Ni", "O"])   # all families
    with pytest.raises(ValueError, match="exchange is not 'stoner'"):
        K.normalize_cfg(dict(base, exchange="class", stoner_orbitals={"Ni": ["d_eg"]}), ["Ni", "O"])
    with pytest.raises(ValueError, match="must be magnetic orbitals: Ni p"):
        K.normalize_cfg(dict(base, exchange="stoner", stoner_orbitals={"Ni": ["p"]}), ["Ni", "O"])
    # a defect supercell's band window (hundreds of bands below and above E_F) is no longer capped at 60
    assert K.normalize_cfg(dict(base, n_bands_below=400, n_bands_above=250), ["Ni", "O"])["n_bands_below"] == 400
    with pytest.raises(ValueError, match="0 to 2000"):
        K.normalize_cfg(dict(base, n_bands_below=2001), ["Ni", "O"])
