# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""prayoga-wb's own tests: the driver's package from this folder (no install needed), nothing of PRAYOGA."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
os.environ.setdefault("MPLBACKEND", "Agg")

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _no_einsum_shim_left_behind():
    """WannierBerri imported through prayoga_wb.compat gets the einsum shim (as in the driver). These tests share the
    pytest process - and its wannierberri - with PRAYOGA's tests, some of which import wannierberri themselves and
    expect it unpatched; so no test here leaves the shim applied (test_einsum.py applies it per test)."""
    yield
    try:
        from prayoga_wb import einsum
        if einsum.state().get("mode") == "numpy path":
            einsum.restore()
    except Exception:  # noqa: BLE001
        pass
