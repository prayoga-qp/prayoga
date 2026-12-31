# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The one switch for WannierBerri's symmetrisation (decided 24 Nov 2026, outcome b of
wannierberri-separate-process-plan.md).

WannierBerri's real-space symmetrisation (System_R.symmetrize) uses irrep, which is GPL-3.0; WannierBerri and fortio
are GPL-2.0-only. The two cannot be combined in one program - not in PRAYOGA's worker, nor in the separate prayoga-wb
driver - so PRAYOGA v1.0 runs WannierBerri unsymmetrised:

* ``wb_symmetrize: auto`` (the default, and what old recipes and saved projects hold) runs unsymmetrised; the result
  says so, with REASON, in its notes and in engine_info (symmetrised false, symmetry_note);
* ``wb_symmetrize: on`` is refused with REASON (recipes, forms, the API);
* ``wb_compare: symmetry`` runs the plain calculation and warns that the comparison is not available, with REASON.

Should WannierBerri and fortio become GPL-2.0-or-later (with irrep then combinable), set AVAILABLE = True here and
SYMMETRISATION in prayoga_wb (the driver's own switch): the symmetrisation code is kept and tested with the switch on
(tests/test_properties_wannierberri.py, fixture ``symmetrisation_on``). No other change is needed.
"""
from __future__ import annotations

AVAILABLE = False

REASON = ("WannierBerri's symmetrisation needs irrep (GPL-3.0), which cannot be combined with WannierBerri "
          "(GPL-2.0-only) in one program; PRAYOGA v1.0 runs WannierBerri unsymmetrised (docs/LICENSES.md, "
          "\"WannierBerri boundary\")")


def available() -> bool:
    """Read at call time (tests switch it with monkeypatch)."""
    return bool(AVAILABLE)


def not_applied(how: str) -> str:
    """The note a result carries when symmetrisation was asked for (``how`` auto or on) but not applied."""
    return f"not symmetrised ({how} asked): {REASON}"
