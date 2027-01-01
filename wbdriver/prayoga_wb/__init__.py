# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""prayoga-wb: WannierBerri for PRAYOGA, as a separate program.

WannierBerri and fortio are GPL-2.0-only and cannot be combined with PRAYOGA (AGPL-3.0-or-later) in one program. This
package is a program of its own (GPL-2.0-or-later): PRAYOGA starts it (``python -m prayoga_wb serve``) and the two
exchange only JSON messages over the program's standard input / output and files in a work folder - no Python
objects, no imports either way. The protocol: prayoga_wb.protocol. The service loop: prayoga_wb.server.

This package imports no PRAYOGA module and no SKFitter module (tests/test_wb_boundary.py checks it).

SYMMETRISATION is this program's switch for WannierBerri's symmetrisation, which imports irrep (GPL-3.0): GPL-3.0
and GPL-2.0-only cannot be combined here either, so it is off (decided 24 Nov 2026). PRAYOGA has its own switch
(prayoga_properties/engines/wb_symmetry.py); both come back on together if WannierBerri and fortio become
GPL-2.0-or-later.
"""
__version__ = "1.0.1.dev0"          # released together with prayoga-core (same version)
PROTOCOL = 1                   # PRAYOGA refuses a driver that speaks another protocol version

SYMMETRISATION = False
SYMMETRISATION_REASON = ("WannierBerri's symmetrisation needs irrep (GPL-3.0), which cannot be combined with "
                         "WannierBerri (GPL-2.0-only) in one program")
