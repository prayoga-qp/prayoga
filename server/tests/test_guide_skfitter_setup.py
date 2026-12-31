# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""docs/guide/RECIPES.md, "Tight-binding fit set-up (SKFitter)": the set-up table lists exactly the keys the server
accepts in a fit set-up (products.skfitter.CFG_KEYS) and the options table exactly the fit options it accepts
(SKFitter's DEFAULT_FIT_OPTS plus PRAYOGA's EXTRA_FIT_OPTS). The recipe tables are checked in
tests/test_guide_recipes.py."""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEXT = open(os.path.join(ROOT, "docs", "guide", "RECIPES.md"), encoding="utf-8").read()


def first_column(marker: str) -> set:
    m = re.search(r"<!-- fields: " + re.escape(marker) + r" -->\n((?:\|.*\n)+)", TEXT)
    rows = m.group(1).strip().splitlines()[2:]
    return set().union(*(set(re.findall(r"`([^`]+)`", r.strip().strip("|").split("|")[0])) for r in rows))


def test_the_setup_table_is_the_servers():
    from prayoga_server.products import skfitter as S
    assert first_column("skfitter.setup") == set(S.CFG_KEYS)


def test_the_options_table_is_the_servers():
    from prayoga_server.products import skfitter as S
    assert first_column("skfitter.options") == set(S._J().DEFAULT_FIT_OPTS) | set(S.EXTRA_FIT_OPTS)
