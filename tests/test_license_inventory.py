# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The licence inventory (tools/licensing/inventory.py, npm_inventory.mjs): its verdicts, and that no package of this
environment or of the web app is incompatible with AGPL-3.0. WannierBerri and fortio (GPL-2.0-only) run only in
prayoga-wb, a separate program (docs/LICENSES.md, "WannierBerri boundary"): the inventory marks them so when only
prayoga-wb needs them, and prayoga-core does not require them."""
import importlib.util
import json
import os
import shutil
import subprocess

import pytest

import _paths

ROOT = _paths.ROOT
spec = importlib.util.spec_from_file_location("inventory", os.path.join(ROOT, "tools", "licensing", "inventory.py"))
I = importlib.util.module_from_spec(spec)
spec.loader.exec_module(I)
GPL2_ONLY = {"wannierberri", "fortio"}                  # docs/LICENSES.md "WannierBerri boundary"


@pytest.mark.parametrize("lic, want", [
    ("MIT", "ok"), ("BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0", "ok"), ("Apache-2.0", "ok"),
    ("LGPL-3.0-only", "ok"), ("LGPL-2.1-or-later", "ok"), ("GNU General Public License v3 (GPLv3)", "ok"),
    ("AGPL-3.0-only", "ok"), ("GPL-2.0-or-later", "ok"), ("Python Software Foundation License", "ok"),
    ("GNU General Public License v2 (GPLv2)", "gpl2-only"), ("GPL-2.0-only", "gpl2-only"), ("GPL-2.0", "gpl2-only"),
    ("GNU Lesser General Public License v2 (LGPLv2)", "ok"), ("Proprietary", "check"), ("not declared", "check"),
])
def test_verdicts(lic, want):
    assert I.verdict(lic) == want


def test_python_packages_here():
    rows = I.rows()
    assert any(r[0].lower() == "numpy" for r in rows)
    assert not {r[0].lower() for r in rows} & (I.OWN | set(I.STALE)), "PRAYOGA's own distributions are not listed"
    bad = {r[0].lower(): r[2] for r in rows if r[3] not in I.FINE}
    assert not bad, ("not plainly combinable with AGPL-3.0 (see docs/LICENSES.md):\n"
                     + "\n".join(I.hint(n) if v and I.verdict(v) == "gpl2-only" else f"{n}: {v}" for n, v in bad.items()))
    assert "| Package | Version | Licence |" in I.table(rows)
    for r in rows:
        if r[0].lower() in GPL2_ONLY:
            assert r[3] == I.SEPARATED, r


def _deps(pyproject):
    import re
    try:
        import tomllib
    except ImportError:                                  # Python 3.10
        pytest.skip("needs tomllib (Python 3.11)")
    with open(pyproject, "rb") as fh:
        p = tomllib.load(fh)["project"]
    name = lambda r: I._norm(re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", r).group(1))  # noqa: E731
    return {name(r) for r in p["dependencies"]}, {k: {name(r) for r in v} for k, v in p.get("optional-dependencies", {}).items()}


def test_prayoga_core_does_not_require_wannierberri():
    """prayoga-core (AGPL-3.0) needs nothing GPL-2.0-only, nor irrep or ray (WannierBerri 1.x's): its pyproject, and the
    metadata of an installed prayoga-core - which is stale after an upgrade from before step 4 until reinstalled. Only
    the test extra has irrep, for the test of the magnetic-group description (engines/wannierberri.describe_group;
    symmetrisation is off in v1.0). prayoga-wb has WannierBerri 26.x without irrep or ray."""
    from importlib import metadata
    core, extras = _deps(os.path.join(ROOT, "pyproject.toml"))
    assert not core & (GPL2_ONLY | {"irrep", "ray"}), core
    assert not set().union(*extras.values()) & GPL2_ONLY, extras
    assert "irrep" in extras["test"] and not {"irrep", "ray"} & set().union(*(v for k, v in extras.items() if k != "test"))
    wb, wb_extras = _deps(os.path.join(ROOT, "wbdriver", "pyproject.toml"))
    assert {"wannierberri", "fortio", "numba"} <= wb and not wb & {"irrep", "ray"} and not wb_extras, wb
    try:
        d = metadata.distribution("prayoga-core")
    except metadata.PackageNotFoundError:
        return
    stale = set(I.requires(d)) & (GPL2_ONLY | {"irrep", "ray"})
    assert not stale, (f"the installed prayoga-core {d.version} still requires {sorted(stale)} (installed before "
                       "WannierBerri moved to prayoga-wb): reinstall it, pip install \".[test]\" ./wbdriver")


class _Dist:
    def __init__(self, name, *requires):
        import email.message
        self.metadata = email.message.Message()
        self.metadata["Name"] = name
        for r in requires:
            self.metadata["Requires-Dist"] = r


def test_separated_packages():
    """Only what prayoga-wb needs, and prayoga-core does not, is inside the separate program; extras do not count; a
    package prayoga-core needs (numpy) is not, nor is a WannierBerri that nothing of PRAYOGA's needs."""
    dists = [_Dist("prayoga-core", "numpy>=1.21", "skfitter @ git+https://x", "pytest; extra == 'test'"),
             _Dist("prayoga-wb", "numpy>=2.0", "wannierberri==26.11", "fortio>=0.4"),
             _Dist("WannierBerri", "numpy>=2.0", "irrep>=2.5.0; extra == \"symmetry\"", "fortio>=0.4; extra == \"default\""),
             _Dist("fortio", "numpy"), _Dist("numpy"), _Dist("irrep", "fortio"), _Dist("skfitter")]
    assert I.separated(dists) == {"wannierberri", "fortio"}
    assert I.separated(dists[2:]) == set()                       # no prayoga-wb: nothing is separate
    core_too = [_Dist("prayoga-core", "wannierberri")] + dists[1:]
    assert I.separated(core_too) == {"fortio"}                   # the stale metadata of an old prayoga-core
    assert "pip install ./wbdriver" in I.hint("wannierberri") and "reinstall prayoga-core" in I.hint("fortio")
    assert I.requires(dists[2]) == ["numpy"] and I._norm("opt_einsum") == I._norm("Opt.Einsum") == "opt-einsum"


class FakeDist:
    """A distribution with the given metadata fields and files in its .dist-info folder (email.message like
    importlib.metadata's: get / get_all)."""
    def __init__(self, fields, files=None):
        import email.message
        self.metadata = email.message.Message()
        for k, v in fields:
            self.metadata[k] = v
        self._files = files or {}

    def read_text(self, name):
        return self._files.get(name)


BSD2 = ("Copyright (c) 2014, Anaconda Inc.\nAll rights reserved.\n\nRedistribution and use in source and binary forms, "
        "with or without\nmodification, are permitted provided that the following conditions are\nmet: ...")


def test_licence_from_license_expression_only():
    """PEP 639: a package whose metadata has only License-Expression (no License line, no classifier)."""
    d = FakeDist([("Name", "llvmlite"), ("Version", "0.50.0"),
                  ("License-Expression", "BSD-2-Clause AND Apache-2.0 WITH LLVM-exception")])
    assert I.licence(d) == "BSD-2-Clause AND Apache-2.0 WITH LLVM-exception"
    assert I.verdict(I.licence(d)) == "ok"


def test_licence_from_the_licence_files():
    """Metadata 2.1 with only License-File (llvmlite 0.50.0's cp311 wheels, GitHub Actions on Windows, Python 3.11):
    the licence is read from the listed files - in the .dist-info folder or its licenses/ subfolder (Metadata 2.4)."""
    apache = "                                 Apache License\n                           Version 2.0, January 2004\n"
    d = FakeDist([("Name", "llvmlite"), ("Version", "0.50.0"), ("License-File", "LICENSE"),
                  ("License-File", "LICENSE.thirdparty")], {"LICENSE": BSD2, "licenses/LICENSE.thirdparty": apache})
    assert I.licence(d) == "BSD-2-Clause AND Apache-2.0 (its licence files; no licence in its metadata)"
    assert I.verdict(I.licence(d)) == "ok"
    assert I.licence(FakeDist([("Name", "x"), ("License-File", "LICENSE")], {"LICENSE": "all rights reserved"})) \
        == "not declared"


@pytest.mark.parametrize("text, spdx", [
    ("GNU AFFERO GENERAL PUBLIC LICENSE\n Version 3, 19 November 2007", "AGPL-3.0"),
    ("GNU GENERAL PUBLIC LICENSE\n Version 3 ... 13. Use with the GNU Affero General Public License.", "GPL-3.0"),
    ("GNU GENERAL PUBLIC LICENSE\n Version 2, June 1991", "GPL-2.0"),
    ("GNU LESSER GENERAL PUBLIC LICENSE\n Version 2.1, February 1999", "LGPL-2.1"),
    ("Permission is hereby granted, free of charge, to any person", "MIT"),
    (BSD2 + " Neither the name of the copyright holder nor the names of its contributors", "BSD-3-Clause"),
    (BSD2, "BSD-2-Clause"), ("Mozilla Public License Version 2.0", "MPL-2.0"), ("Proprietary.", None),
])
def test_licence_texts(text, spdx):
    assert I.text_licence(text) == spdx


def test_no_stale_pre_rename_install():
    """An environment with PRAYOGA installed under its old name (prayog-core) next to the new one: reported as such,
    with what to uninstall - not as a licence problem."""
    assert not I.stale(), "\n".join(I.stale())


def test_stale_installs_are_named(monkeypatch, tmp_path):
    """An installed old package: pip uninstall. Old metadata inside the source tree (skfitter/prayog_core.egg-info, a
    leftover of an old editable install, which pip calls "not installed"): delete that folder."""
    class Dist:
        def __init__(self, name, version, path=None):
            self.metadata, self.version, self._path = {"Name": name}, version, path
    site = tmp_path / "site-packages" / "prayog_core-0.1.0.dist-info"
    in_tree = os.path.join(ROOT, "skfitter", "prayog_core.egg-info")
    old = "prayog-core 0.1.0 is an old install of PRAYOGA from before the rename (now prayoga-core)"
    monkeypatch.setattr(I.metadata, "distributions",
                        lambda: [Dist("prayog-core", "0.1.0", site), Dist("prayoga-core", "0.1.0"), Dist("numpy", "2.0")])
    assert I.stale() == [f"{old}: pip uninstall -y prayog-core"]
    monkeypatch.setattr(I.metadata, "distributions", lambda: [Dist("prayog_core", "0.1.0", in_tree)])
    want = os.path.join("skfitter", "prayog_core.egg-info")
    assert I.stale() == [f"prayog_core 0.1.0 is an old install of PRAYOGA from before the rename (now prayoga-core): "
                         f"delete the folder {want} (a leftover in the source tree, not an installed package)"]


def test_inside_on_the_same_and_another_drive(monkeypatch, tmp_path):
    """_inside: a path in the root, the root itself, a sibling; a path on another drive is not inside (GitHub's
    Windows runner: repository on D:, site-packages on C:, where os.path.commonpath raises ValueError)."""
    root = tmp_path / "repo"
    assert I._inside(root / "skfitter" / "x.egg-info", root) and I._inside(root, root)
    assert not I._inside(tmp_path / "repo2" / "x", root) and not I._inside(tmp_path, root)
    if os.name == "nt":
        assert not I._inside(r"C:\hostedtoolcache\Python\site-packages\prayog_core-0.1.0.dist-info",
                             r"D:\a\repo\repo")
        assert I._inside(r"d:\A\Repo\x", r"D:\a\repo")          # case-insensitive on Windows

    def raises(paths):
        raise ValueError("Paths don't have the same drive")
    monkeypatch.setattr(os.path, "commonpath", raises)
    assert not I._inside(root / "x", root)


def test_stale_install_on_another_drive(monkeypatch, tmp_path):
    """The old package installed in site-packages on another drive than the repository: pip uninstall, no error."""
    class Dist:
        def __init__(self, name, version, path=None):
            self.metadata, self.version, self._path = {"Name": name}, version, path

    def raises(paths):
        raise ValueError("Paths don't have the same drive")
    monkeypatch.setattr(os.path, "commonpath", raises)
    monkeypatch.setattr(I.metadata, "distributions",
                        lambda: [Dist("prayog-core", "0.1.0", tmp_path / "site-packages" / "prayog_core-0.1.0.dist-info")])
    assert I.stale() == ["prayog-core 0.1.0 is an old install of PRAYOGA from before the rename (now prayoga-core): "
                         "pip uninstall -y prayog-core"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_npm_packages_of_the_web_app():
    script = os.path.join(ROOT, "tools", "licensing", "npm_inventory.mjs")
    lock = os.path.join(ROOT, "web", "package-lock.json")
    r = subprocess.run(["node", script, lock, "--problems"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    full = subprocess.run(["node", script, lock], capture_output=True, text=True, check=True).stdout
    with open(lock, encoding="utf-8") as fh:
        prod = [k for k, v in json.load(fh)["packages"].items() if k and not v.get("dev") and not v.get("devOptional")]
    assert full.count("| ok |") == len(prod)


def test_conda_packages(tmp_path):
    meta = tmp_path / "conda-meta"
    meta.mkdir()
    (meta / "fftw-3.3.10-mpi.json").write_text(json.dumps({"name": "fftw", "version": "3.3.10", "license": "GPL-2.0-or-later"}))
    (meta / "openmpi-5.0.json").write_text(json.dumps({"name": "openmpi", "version": "5.0.8", "license": "BSD-3-Clause"}))
    rows = I.conda_rows(str(tmp_path))
    assert [r[0] for r in rows] == ["fftw", "openmpi"] and rows[0][3] == "ok"
    assert rows[0][4] == "https://github.com/conda-forge/fftw-feedstock"


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_npm_licence_texts(tmp_path):
    """--texts: each bundled package's licence file from node_modules next to the lock."""
    pkg = tmp_path / "node_modules" / "left-pad"
    pkg.mkdir(parents=True)
    (pkg / "LICENSE").write_text("MIT License\nCopyright (c) left-pad authors\n")
    lock = tmp_path / "package-lock.json"
    lock.write_text(json.dumps({"lockfileVersion": 3, "packages": {
        "": {"name": "x"}, "node_modules/left-pad": {"version": "1.3.0", "license": "WTFPL"},
        "node_modules/vitest": {"version": "5.1.1", "license": "MIT", "dev": True}}}))
    script = os.path.join(ROOT, "tools", "licensing", "npm_inventory.mjs")
    out = subprocess.run(["node", script, str(lock), "--texts"], capture_output=True, text=True, check=True).stdout
    assert "## left-pad 1.3.0 (WTFPL)" in out and "Copyright (c) left-pad authors" in out and "vitest" not in out
    p = subprocess.run(["node", script, str(lock), "--problems"], capture_output=True, text=True)
    assert p.returncode == 1 and "left-pad" in p.stdout                   # WTFPL is not in the known list
