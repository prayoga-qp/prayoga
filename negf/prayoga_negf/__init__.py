# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""prayoga_negf: NEGF quantum transport on PRAYOGA's tight-binding models (PRAYOGA NEGF Transport).

    from prayoga_tb import load_model
    model = load_model("graphene_model.json")            # an SKFitter fit (SKModel) or a Wannier90 model (TBModel)

The models are the common model type of ``prayoga_tb``; ``SKModel`` and ``TBModel`` are re-exported here.
Kwant (https://kwant-project.org) is the NEGF solver; see docs/NEGF_TRANSPORT.md for the design.
"""

try:                                                   # COMPAT(prayog): old PRAYOG_* variables, one release
    import prayoga_legacy as _prayoga_legacy
    _prayoga_legacy.promote_env()
except ImportError:
    pass
from prayoga_tb import load_model

from .model import SKModel, MODEL_SUFFIX, model_path
from .wannier import TBModel, from_wannier

__all__ = ["SKModel", "TBModel", "from_wannier", "load_model", "MODEL_SUFFIX", "model_path"]
__version__ = "1.0.1.dev0"
