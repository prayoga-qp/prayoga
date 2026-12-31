# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""WannierBerri 26.x's einsum, back on numpy's path (the speed of WannierBerri 1.8).

WannierBerri routes every basis rotation (``data_K._rotate``, the spin-current rotations of SHC) through
``wannierberri.utility.cached_einsum``. In 1.8 that was numpy's optimal contraction path, cached, then
``np.einsum(..., optimize=path)``: numpy runs these k-batched contractions as batched matrix products (BLAS). 26.x uses
opt_einsum's ``contract_expression`` above a cost threshold; its pairwise steps keep the k index on both operands,
cannot use BLAS and fall back to numpy's single-core C einsum. At 128 Wannier functions one rotation is ~17x slower
(one thread), and an O2 V4 SHC took 7332 s instead of 1591 s (measured 26 Nov 2026), with identical results.

``apply()`` puts our own ``cached_einsum`` in ``wannierberri.utility`` and in every wannierberri module that imported
the original by name. It keeps 26.x's rule for small contractions (below its cost threshold: the same plain np.einsum,
bit-identical) and replaces only opt_einsum for the large ones by numpy's cached contraction path. Each contraction
equals WannierBerri's own to rounding (tests: ~1e-14 relative). A refined run picks the batches with the largest values;
where two are equal up to rounding (symmetry-equivalent batches at the cut), the pick - and so a refined total - can
differ slightly from unpatched 26.x's (as between any two numerically equivalent orderings, e.g. 1.8 and 26.x). ``PRAYOGA_WB_EINSUM=wannierberri`` keeps WannierBerri's own.
If 26.x's internals change (no ``utility.cached_einsum``, or nothing bound to it), nothing is replaced and the state
says why - the run goes on, unpatched. ``state()`` is reported in the driver's status and, through it, in every result.
"""
from __future__ import annotations

import os
import sys

import numpy as np

MODES = ("numpy", "wannierberri")
ENV = "PRAYOGA_WB_EINSUM"

_PATHS: dict = {}
_STATE: dict = {"mode": "not applied", "patched_modules": 0, "reason": "WannierBerri not imported yet"}
_ORIGINAL = None


def cached_einsum(subscripts, *operands, optimize="greedy", **kwargs):
    """WannierBerri 26.x's rule with numpy's path for the large contractions: below WannierBerri's cost threshold
    exactly its own call (np.einsum, no path: bit-identical to unpatched 26.x); above it np.einsum on numpy's
    contraction path (computed once per subscripts / shapes, cached) instead of opt_einsum."""
    shapes = tuple(np.shape(op) for op in operands)
    key = (subscripts, shapes, optimize if isinstance(optimize, (str, bool)) else repr(optimize))
    path = _PATHS.get(key)
    if path is None:
        path = _PATHS[key] = _path(subscripts, operands, shapes, optimize)
    if path is _SMALL:
        return np.einsum(subscripts, *operands, **kwargs)
    return np.einsum(subscripts, *operands, optimize=path, **kwargs)


_SMALL = object()


def _path(subscripts, operands, shapes, optimize):
    """_SMALL when WannierBerri's own rule runs plain np.einsum (naive cost below utility.NAIVE_COST_THRESHOLD, as
    opt_einsum counts it); else numpy's contraction path."""
    try:
        import opt_einsum as oe
        import wannierberri.utility as U
        threshold = float(getattr(U, "NAIVE_COST_THRESHOLD", 1e5))
        _, info = oe.contract_path(subscripts, *shapes, shapes=True, optimize=optimize)
        if info.naive_cost < threshold:
            return _SMALL
    except Exception:  # noqa: BLE001  (no opt_einsum: numpy's path for all)
        pass
    return np.einsum_path(subscripts, *operands, optimize=optimize)[0]


def wanted() -> str:
    m = (os.environ.get(ENV) or "numpy").strip().lower()
    return m if m in MODES else "numpy"


def apply() -> dict:
    """Replace WannierBerri's cached_einsum (WannierBerri imported; 26.x only). Returns state()."""
    global _ORIGINAL
    try:
        import wannierberri
        import wannierberri.utility as U
    except Exception as exc:  # noqa: BLE001
        return _set("WannierBerri default", 0, f"WannierBerri not importable ({exc})")
    version = str(getattr(wannierberri, "__version__", "") or "")
    if wanted() == "wannierberri":
        return _set("WannierBerri default", 0, f"{ENV}=wannierberri")
    if not version.startswith("26."):
        return _set("WannierBerri default", 0, f"WannierBerri {version or '?'}: only 26.x is patched")
    orig = getattr(U, "cached_einsum", None)
    if orig is cached_einsum:
        return state()
    if not callable(orig):
        return _set("WannierBerri default", 0, "WannierBerri's internals changed (no utility.cached_einsum): "
                                               "running unpatched")
    _import_users()
    users = [mod for name, mod in list(sys.modules.items())
             if name.startswith("wannierberri") and getattr(mod, "cached_einsum", None) is orig]
    if not users:
        return _set("WannierBerri default", 0, "WannierBerri's internals changed (nothing uses "
                                               "utility.cached_einsum by name): running unpatched")
    _ORIGINAL = orig
    for mod in users:
        mod.cached_einsum = cached_einsum
    return _set("numpy path", len(users), "")


def restore() -> dict:
    """Put WannierBerri's own cached_einsum back (tests)."""
    global _ORIGINAL
    if _ORIGINAL is not None:
        for name, mod in list(sys.modules.items()):
            if name.startswith("wannierberri") and getattr(mod, "cached_einsum", None) is cached_einsum:
                mod.cached_einsum = _ORIGINAL
        _ORIGINAL = None
    return _set("WannierBerri default", 0, "restored")


def original():
    """WannierBerri's own cached_einsum (while patched), else what utility has."""
    if _ORIGINAL is not None:
        return _ORIGINAL
    import wannierberri.utility as U
    return U.cached_einsum


def state() -> dict:
    """{mode: "numpy path" | "WannierBerri default", patched_modules, reason}."""
    return dict(_STATE)


def _set(mode, n, reason) -> dict:
    _STATE.update(mode=mode, patched_modules=int(n), reason=reason)
    return state()


def _import_users():
    """The modules that bind cached_einsum at import, imported now, so that later calls find ours in them."""
    import importlib
    for name in ("wannierberri.data_K", "wannierberri.data_K.data_K", "wannierberri.formula",
                 "wannierberri.formula.covariant", "wannierberri.calculators", "wannierberri.system"):
        try:
            importlib.import_module(name)
        except Exception:  # noqa: BLE001  (a module this release does not have)
            pass
