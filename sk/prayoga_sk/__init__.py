# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""PRAYOGA's side of Slater-Koster fits with SKFitter (a dependency, ``skfitter``): the fit set-up as PRAYOGA checks
it (``prayoga_sk.setup``) and the SKFitter recipe (``prayoga_sk.recipe``: the format ``prayoga-skfitter-recipe``,
check / run / export / from a skfitter.toml; ``prayoga_sk.run``: a recipe run from the DFT files to the fitted model
and its checks).

    python -m prayoga_sk.recipe run skfitter_recipe.yaml --out out/
"""
