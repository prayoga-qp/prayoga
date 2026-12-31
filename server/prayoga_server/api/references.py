# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The References page: the papers behind the modules' methods, numbered per module.

SKFitter: skfitter/skfitter_references/*.bib; Wannier functions: wannier/prayoga_wannier/references/*.bib; DFT, Properties
and NEGF Transport: the references/ folder of prayoga_dft, prayoga_properties and prayoga_negf. All read with
prayoga_core.references.
"""
from __future__ import annotations

import dataclasses
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends

from ..auth import current_user
from ..models import User

router = APIRouter(tags=["references"])


def wannier_dir() -> Path:
    """prayoga_wannier's references (the package's references/ folder)."""
    import prayoga_wannier
    return Path(prayoga_wannier.__file__).resolve().parent / "references"


def package_dir(name: str) -> Path:
    """A package's references/ folder (prayoga_dft, prayoga_properties, prayoga_negf)."""
    import importlib
    return Path(importlib.import_module(name).__file__).resolve().parent / "references"


def entries(refs: list) -> list:
    """[{number, key, citation (APS, without the link), url, tags, used_for}] in list order, numbered from 1."""
    from prayoga_core import references as REFS
    return [{"number": i, "key": r.key, "citation": REFS.aps_citation(dataclasses.replace(r, doi="", url="")),
             "url": r.doi_url, "tags": sorted(r.tags), "used_for": REFS.used_for(r)}
            for i, r in enumerate(refs, start=1)]


@lru_cache(maxsize=1)
def _sections() -> list:
    import skfitter_references
    from prayoga_core import references as REFS
    return [
        {"key": "skfitter", "program": "Tight Binding (Slater-Koster)", "references": entries(skfitter_references.get_references())},
        {"key": "wannier", "program": "Tight Binding (Wannier functions)", "references": entries(REFS.load_references(wannier_dir()))},
        {"key": "dft", "program": "DFT (Quantum ESPRESSO)", "references": entries(REFS.load_references(package_dir("prayoga_dft")))},
        {"key": "properties", "program": "Properties", "references": entries(REFS.load_references(package_dir("prayoga_properties")))},
        {"key": "negf", "program": "NEGF Transport", "references": entries(REFS.load_references(package_dir("prayoga_negf")))},
    ]


@router.get("/references")
def references(user: User = Depends(current_user)):
    """[{key, program, references: [{number, key, citation, url, tags, used_for}]}] - the References of each module."""
    return _sections()


@router.get("/public/references")
def public_references():
    """The same sections without signing in: the public References page (linked from the about page as
    "Acknowledgements & references"). Only the papers' citations, which the source code carries anyway."""
    return _sections()
