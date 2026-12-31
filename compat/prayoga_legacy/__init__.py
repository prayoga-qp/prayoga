# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""COMPAT(prayog): the names from before the PRAYOG -> PRAYOGA rename, for one release (docs/RENAME_PRAYOGA.md).

- ``alias_package("prayog_tb", "prayoga_tb")`` (called by the shim packages compat/prayog_*): ``import prayog_tb`` and
  ``import prayog_tb.model`` give the very same module objects as ``prayoga_tb`` / ``prayoga_tb.model`` (so classes,
  isinstance and module state are shared), with one DeprecationWarning per old package.
- ``promote_env()`` (called when a PRAYOGA package is imported, by the launcher, the PyInstaller spec and the test
  set-ups): each old ``PRAYOG_X`` variable that is set is copied to ``PRAYOGA_X`` when that is not set; if both are set
  and differ, the new one wins. One DeprecationWarning lists the old names. It runs once per process.
- ``promote_env_file(path)``: the same for the KEY=value lines of a .env file the server reads.

Remove in the release after the rename: delete compat/, the ``prayoga_legacy`` calls (grep COMPAT(prayog)) and the
compat entries of pyproject.toml, server/Dockerfile, tests/_paths.py, server/tests/conftest.py and the launcher.
"""
from __future__ import annotations

import importlib
import importlib.abc
import importlib.util
import os
import sys
import warnings
from typing import Dict, List, MutableMapping, Optional

OLD_PREFIX, NEW_PREFIX = "PRAYOG_", "PRAYOGA_"
PACKAGES = {"prayog_tb": "prayoga_tb", "prayog_dft": "prayoga_dft", "prayog_negf": "prayoga_negf",
            "prayog_wannier": "prayoga_wannier", "prayog_properties": "prayoga_properties",
            "prayog_server": "prayoga_server"}

_aliases: Dict[str, str] = {}
_env_done = False


class _AliasLoader(importlib.abc.Loader):
    """Loads ``old.sub`` as the already-importable ``new.sub``: the same module object under both names."""

    def __init__(self, real: str):
        self.real = real
        self.real_spec = None

    def create_module(self, spec):
        module = importlib.import_module(self.real)
        self.real_spec = getattr(module, "__spec__", None)
        return module

    def exec_module(self, module):
        if self.real_spec is not None:            # the import machinery set the alias spec: give the module its own back
            module.__spec__ = self.real_spec


class _AliasFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        for old, new in _aliases.items():
            if fullname.startswith(old + "."):
                real = new + fullname[len(old):]
                if importlib.util.find_spec(real) is None:
                    return None
                return importlib.util.spec_from_loader(fullname, _AliasLoader(real))
        return None


_finder = _AliasFinder()


def alias_package(old: str, new: str) -> None:
    """Make ``old`` (and ``old.<sub>``) another name of ``new``; called from the shim package ``old``."""
    warnings.warn(f"{old} is now {new}: change the import (the old name works for one release)",
                  DeprecationWarning, stacklevel=3)
    _aliases[old] = new
    if _finder not in sys.meta_path:
        sys.meta_path.insert(0, _finder)
    sys.modules[old] = importlib.import_module(new)


def promote_env(environ: Optional[MutableMapping[str, str]] = None, force: bool = False) -> List[str]:
    """Copy old PRAYOG_X variables to PRAYOGA_X; returns the old names that were copied."""
    global _env_done
    if environ is None:
        if _env_done and not force:
            return []
        _env_done = True
        environ = os.environ
    moved, conflicts = [], []
    for key in sorted(k for k in list(environ) if k.startswith(OLD_PREFIX)):
        new = NEW_PREFIX + key[len(OLD_PREFIX):]
        if new not in environ:
            environ[new] = environ[key]
            moved.append(key)
        elif environ[new] != environ[key]:
            conflicts.append(key)
    if moved:
        warnings.warn("old environment variable names read as PRAYOGA_*: " + ", ".join(moved)
                      + " (rename them; the old names work for one release)", DeprecationWarning, stacklevel=2)
    if conflicts:
        warnings.warn("both old and new names are set with different values, the PRAYOGA_* value is used: "
                      + ", ".join(conflicts), DeprecationWarning, stacklevel=2)
    return moved


def promote_env_file(path: str, environ: Optional[MutableMapping[str, str]] = None) -> List[str]:
    """The old PRAYOG_X=value lines of a .env file, as variables PRAYOGA_X (unless set already)."""
    environ = os.environ if environ is None else environ
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return []
    found = {}
    for line in lines:
        line = line.strip()
        if line.startswith(OLD_PREFIX) and "=" in line:
            k, v = line.split("=", 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            found[k.strip()] = v
    moved = []
    for k, v in found.items():
        new = NEW_PREFIX + k[len(OLD_PREFIX):]
        if new not in environ and k not in environ:
            environ[new] = v
            moved.append(k)
    if moved:
        warnings.warn(f"old names in {path} read as PRAYOGA_*: " + ", ".join(moved), DeprecationWarning, stacklevel=2)
    return moved
