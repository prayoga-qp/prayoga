# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The SK model of NEGF Transport: since October 2026 it lives in the common model package ``prayoga_tb``.

``SKModel`` (an SKFitter fit as real-space blocks), ``MODEL_SUFFIX`` and ``model_path`` are re-exported here so
existing code and scripts keep working; new code imports them from ``prayoga_tb`` (and reads any model file with
``prayoga_tb.load_model``).
"""
from prayoga_tb.sk import FORMAT, FORMAT_VERSION, MODEL_SUFFIX, SKModel, model_path

__all__ = ["SKModel", "FORMAT", "FORMAT_VERSION", "MODEL_SUFFIX", "model_path"]
