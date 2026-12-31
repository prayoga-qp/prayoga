# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""WannierBerri at kT = 0 on uneven Fermi-energy grids, against native, for AHC and SHC, through prayoga-wb.

Properties add E_F = 0 to the energy grid (linspace(min, max, n) and 0), so the list is uneven whenever 0 is not a
linspace point. WannierBerri bins at ceil((E - E0) / dE) on a grid it takes as even (1.x and 26.3-26.10 put values on
the wrong energies, 26.11 refuses); the engines run such a list on the coarsest even grid holding every point and read
the asked points back (uniform_energies). Native sums each energy on its own, so it is the reference at every point.

The models are 3 x 3 supercells (18 / 36 bands on an 8 x 8 mesh), so sigma(E) changes between the grid points: each
case first asserts that the native values vary, so a read-back that maps to the wrong points cannot pass on a flat
curve. Grids: E_F inside the range, E_F below it, E_F above it, and the default-like 200-point grid (399 even points).
"""
import numpy as np
import pytest

import _paths  # noqa: F401

HAS_WB = _paths.has("wannierberri")
pytestmark = pytest.mark.skipif(not HAS_WB, reason="needs WannierBerri (pip install ./wbdriver)")

SUPER = [[3, 0, 0], [0, 3, 0], [0, 0, 1]]
AHC_GRIDS = [(-5, 4, 4), (0.5, 5.5, 5), (-5.5, -0.5, 5), (-6, 5, 200)]     # E_F inside / below / above / dense
SHC_GRIDS = [(-2.5, 2, 4), (0.3, 2.7, 5), (-2.7, -0.3, 5), (-3, 2.5, 200)]


@pytest.fixture(scope="module")
def models():
    from prayoga_tb import textbook as T
    import test_properties_wannierberri as W
    return {"geometric.ahc": T.haldane(t2=0.3, M=0.2).supercell(SUPER),
            "geometric.shc": W._spinor_model_with_offsite_spin().supercell(SUPER)}


@pytest.fixture
def backend():
    """The driver: the only backend since step 6 of wannierberri-separate-process-plan.md."""
    yield "driver"


@pytest.mark.parametrize("calc, grid", [("geometric.ahc", g) for g in AHC_GRIDS] + [("geometric.shc", g) for g in SHC_GRIDS])
def test_kT_zero_uneven_grid_equals_native(models, backend, calc, grid):
    import prayoga_properties as P
    lo, hi, n = grid
    inp = {"mesh": [8, 8, 1], "energies": {"min": lo, "max": hi, "n": n}, "smearing": 0, "refine": False}
    nat = P.run(models[calc], calc, inp, engine="native")
    wb = P.run(models[calc], calc, inp, engine="wannierberri")
    E = np.asarray(nat["data"]["efermi"])
    assert np.allclose(E, wb["data"]["efermi"]) and 0.0 in E
    gaps = np.diff(E)
    assert not np.allclose(gaps, gaps[0]), "the grid must be uneven (E_F added off the linspace)"
    a, b = np.asarray(nat["data"]["sigma"], float), np.asarray(wb["data"]["sigma"], float)
    scale = np.abs(a).max()
    distinct = len(np.unique(np.round(a / scale, 6)))
    assert scale > 10 and distinct >= min(len(a) - 1, 20), (distinct, a)        # sigma varies across the points
    assert np.allclose(b, a, rtol=0, atol=1e-6 * scale), (E[np.abs(b - a) > 1e-6 * scale], a, b)
    assert wb["engine_info"]["kT"] == 0.0
