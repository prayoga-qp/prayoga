# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""prayoga_wannier: the Wannier sub-module of Tight Binding - Wannier-function tight-binding models from DFT with
Wannier90 (design: Claude outputs/wannier-design/wannier_module_design.tex; W0 checks: tools/wannier_w0).

    recipe   the Wannier recipe (prayoga-wannier-recipe): load, normalise, check (windows, projections, limits)
    win      the .win written from a recipe and the structure
    kmesh    the full uniform mesh (Wannier90's kmesh.pl list)
    qe       the nscf and pw2wannier90.x inputs of route A
    files    interface-file headers (route B checks), the .wout (progress, final state, convergence)
    quality  the quality report (band error, spreads, centres, locality, imaginary part)
    runner   run (route A), run_files (route B), restart (from the .chk)

The models are ``prayoga_tb.TBModel`` (kind "wannier"; reader: ``prayoga_tb.wannier90``), so NEGF Transport and
Properties use them as they use Slater-Koster fits.
"""

try:                                                   # COMPAT(prayog): old PRAYOG_* variables, one release
    import prayoga_legacy as _prayoga_legacy
    _prayoga_legacy.promote_env()
except ImportError:
    pass
from .recipe import FORMAT, VERSION, check_recipe, dump_recipe, load_recipe, normalize, suggest_windows
from .runner import Cancelled, WannierResult, WannierRunError, restart, run, run_files

__all__ = ["FORMAT", "VERSION", "check_recipe", "dump_recipe", "load_recipe", "normalize", "suggest_windows", "run", "run_files",
           "restart", "Cancelled", "WannierResult", "WannierRunError"]
