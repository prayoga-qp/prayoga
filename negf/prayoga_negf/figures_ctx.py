# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""How NEGF Transport saves its plots: through prayoga_core.figures.save_figure (PNG at 300 dpi and SVG, with the
footer line that names the calculation, the model, the project and the run). The server sets the footer for a job
(``FOOTER.set(...)`` around run_job); on the command line it is empty unless set."""
from __future__ import annotations

import contextvars

FOOTER: contextvars.ContextVar = contextvars.ContextVar("prayoga_negf_figure_footer", default="")


def save_fig(fig, path: str) -> list:
    """Save ``fig`` as <path without .png>.png and .svg (prayoga_core.figures.save_figure) with the current footer."""
    from prayoga_core.figures import save_figure
    return save_figure(fig, path, footer=FOOTER.get())
