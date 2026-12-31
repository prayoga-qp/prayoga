# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""PRAYOGA's DFT module: Quantum ESPRESSO recipes, the pseudopotential library and the runner.

    qe                 the recipe format and its checks (Qt-free core, shared with the command line)
    qe_library         pseudopotential library (UPF files, sources with recommended cutoffs, protocols)
    qe_run             runs a recipe: pw.x SCF -> pw.x bands -> projwfc.x (``python -m prayoga_dft.qe_run``)
    qe_structure       structure files -> recipes
    qe_edit            recipe edits (supercells, magnetic orders, ...)
    qe_results         reading the outputs (bands, DOS, spin texture)
    qe_defects, qe_defect_states, qe_formation, qe_surfaces   defect and surface builders and their analysis
    qe_recipes/        ready-made recipes (data)

These modules lived in PRAYOGA's skfitter/ folder as skfitter_qe*.py until the SKFitter engine moved out of PRAYOGA
(PRAYOGA now uses the released SKFitter package).
"""

try:                                                   # COMPAT(prayog): old PRAYOG_* variables, one release
    import prayoga_legacy as _prayoga_legacy
    _prayoga_legacy.promote_env()
except ImportError:
    pass
