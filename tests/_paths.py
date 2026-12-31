# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Make the source folders importable without installing, and keep matplotlib off screen.

Every test module does ``import _paths`` first.  With ``pip install .`` the same modules come from
site-packages instead; the tests do not care which.
"""
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKFITTER_DIR = os.path.join(ROOT, "skfitter")
CORE_DIR = os.path.join(ROOT, "core")            # prayoga_core (the bibtex reader)
NEGF_DIR = os.path.join(ROOT, "negf")
TB_DIR = os.path.join(ROOT, "tb")
PROPERTIES_DIR = os.path.join(ROOT, "properties")
WANNIER_DIR = os.path.join(ROOT, "wannier")
COMPAT_DIR = os.path.join(ROOT, "compat")        # COMPAT(prayog): the old names, one release
BRANDING_DIR = os.path.join(ROOT, "branding")      # prayoga_branding (the expansion)
SK_DIR = os.path.join(ROOT, "sk")                # prayoga_sk (the SKFitter set-up and recipe)
DFT_DIR = os.path.join(ROOT, "dft")              # prayoga_dft (Quantum ESPRESSO; was skfitter/skfitter_qe*.py)
BASELINES = os.path.join(ROOT, "tests", "baselines")

for folder in (SK_DIR, BRANDING_DIR, COMPAT_DIR, WANNIER_DIR, PROPERTIES_DIR, TB_DIR, NEGF_DIR, CORE_DIR, SKFITTER_DIR, DFT_DIR):
    if folder not in sys.path:
        sys.path.insert(0, folder)

import prayoga_legacy  # noqa: E402  COMPAT(prayog): old PRAYOG_* variables (PRAYOG_SLOW_EXAMPLES, ...) still work
prayoga_legacy.promote_env()

os.environ.setdefault("MPLBACKEND", "Agg")


def has(*modules) -> bool:
    """True if every module can be imported (used to skip tests that need the full science stack or Qt)."""
    return all(importlib.util.find_spec(m) is not None for m in modules)


HAS_SCIENCE = has("scipy", "pymatgen", "skfitter")   # SKFitter (the package) and its stack (WannierBerri: prayoga-wb)
EXAMPLES = os.path.join(ROOT, "examples", "skfitter")


def example_file(example_id: str, name: str) -> str:
    """Path of a file of an illustrative project (examples/skfitter/<id>/), unpacking <name>.gz once into a temporary
    folder when the file is kept gzipped; '' if the example does not have it."""
    import gzip
    import shutil
    import tempfile
    path = os.path.join(EXAMPLES, example_id, name)
    if os.path.isfile(path):
        return path
    if not os.path.isfile(path + ".gz"):
        return ""
    out_dir = os.path.join(tempfile.gettempdir(), "prayoga_examples", example_id)
    out = os.path.join(out_dir, name)
    if not os.path.isfile(out) or os.path.getmtime(out) < os.path.getmtime(path + ".gz"):
        os.makedirs(out_dir, exist_ok=True)
        with gzip.open(path + ".gz", "rb") as src, open(out + ".part", "wb") as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        os.replace(out + ".part", out)
    for other in os.listdir(os.path.join(EXAMPLES, example_id)):   # the example's other files beside it
        if not other.endswith(".gz") and not os.path.exists(os.path.join(out_dir, other)):
            shutil.copy(os.path.join(EXAMPLES, example_id, other), out_dir)
    return out
