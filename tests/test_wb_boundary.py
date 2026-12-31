# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The WannierBerri boundary (docs/LICENSES.md): prayoga-wb (wbdriver/, GPL-2.0-or-later) and PRAYOGA
(AGPL-3.0-or-later) are two programs that exchange only JSON messages and files.

* nothing in wbdriver/ imports a PRAYOGA module, SKFitter, irrep (GPL-3.0: symmetrisation is off) or any other module
  of this repository;
* nothing outside wbdriver/ imports prayoga_wb (PRAYOGA starts it as a program), nor SKFitter's WannierBerri bridge
  (skfitter.external.wb_bridge, which imports WannierBerri into the process that imports it);
* the two symmetrisation switches agree (both off in v1.0);
* wbdriver/ carries the GPL-2.0 text and GPL-2.0-or-later headers (tests/test_spdx_headers.py checks every file); it
  needs WannierBerri 26.x, numba and fortio, and neither irrep nor ray; the server image refuses to build with them;
* after real calculations the driver's process has loaded neither irrep nor ray (WannierBerri 1.x imported irrep
  whenever it was imported: step 4 moved prayoga-wb to 26.x). prayoga-core's dependencies: test_license_inventory.py.

Since step 6 of wannierberri-separate-process-plan.md (28 Nov 2026) PRAYOGA's in-process engine is gone: no file
outside wbdriver/ imports WannierBerri or fortio - PRAYOGA's code, its tools and its tests alike (the driver's own
tests are in wbdriver/tests)."""
import ast
import os
import sys

import pytest

import _paths

ROOT = _paths.ROOT
WBDRIVER = os.path.join(ROOT, "wbdriver")
REPO_TOP = {"prayoga_core", "prayoga_tb", "prayoga_negf", "prayoga_wannier", "prayoga_properties", "prayoga_dft",
            "prayoga_server", "prayoga_branding", "prayoga_sk", "prayoga_legacy", "skfitter", "skfitter_references", "qdtransport"}
GPL2_ONLY = {"wannierberri", "fortio"}


def _imports(path):
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module.split(".")[0]


def _python_files(top):
    for d, dirs, files in os.walk(top):
        dirs[:] = [x for x in dirs if x not in ("node_modules", ".git", "__pycache__", "dist", "build", ".venv")]
        for f in files:
            if f.endswith(".py"):
                yield os.path.join(d, f)


def test_the_driver_imports_nothing_of_prayoga():
    bad = []
    for p in _python_files(WBDRIVER):
        for mod in _imports(p):
            ours = mod in REPO_TOP or (mod.startswith("pray" + "og") and mod != "prayoga_wb")   # COMPAT(prayog) too
            if ours or mod == "irrep":
                bad.append(f"{os.path.relpath(p, ROOT)}: {mod}")
    assert not bad, bad


def test_prayoga_never_imports_the_driver_nor_wannierberri():
    bad = []
    for p in _python_files(ROOT):
        rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
        if rel.startswith(("wbdriver/", "web/")):
            continue
        for mod in _imports(p):
            if mod == "prayoga_wb":
                bad.append(f"{rel}: imports prayoga_wb (start it as a program: engines/wbclient.py)")
            if mod in GPL2_ONLY:
                bad.append(f"{rel}: imports {mod} (GPL-2.0-only: only prayoga-wb may)")
    assert not bad, bad


def _full_imports(path):
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module
            yield from (f"{node.module}.{a.name}" for a in node.names)


def test_nothing_uses_skfitters_wannierberri_bridge():
    """skfitter.external.wb_bridge imports WannierBerri into its caller's process: PRAYOGA must not use it (not even by
    name through importlib)."""
    bad = []
    for p in _python_files(ROOT):
        rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
        if rel.startswith(("web/", "tests/test_wb_boundary.py")):
            continue
        if any(m == "skfitter.external.wb_bridge" or m.startswith("skfitter.external.wb_bridge.") for m in _full_imports(p)):
            bad.append(f"{rel}: imports skfitter.external.wb_bridge")
        else:
            with open(p, encoding="utf-8") as fh:
                if "wb_bridge" in fh.read():
                    bad.append(f"{rel}: names wb_bridge")
    assert not bad, bad


def test_the_switches_agree_and_are_off():
    from prayoga_properties.engines import wb_symmetry
    with open(os.path.join(WBDRIVER, "prayoga_wb", "__init__.py"), encoding="utf-8") as fh:
        text = fh.read()
    assert "SYMMETRISATION = False" in text and wb_symmetry.AVAILABLE is False


def test_the_driver_is_gpl():
    with open(os.path.join(WBDRIVER, "LICENSE"), encoding="utf-8") as fh:
        assert "GNU GENERAL PUBLIC LICENSE" in fh.read(1000)
    with open(os.path.join(WBDRIVER, "pyproject.toml"), encoding="utf-8") as fh:
        py = fh.read()
    assert 'license = "GPL-2.0-or-later"' in py and 'name = "prayoga-wb"' in py


def test_the_drivers_dependencies():
    """WannierBerri pinned to 26.11, the version the image installs (server/constraints.txt; 1.x imports irrep whenever
    it is imported), with numba and fortio; no irrep, ray, extras of WannierBerri ("default" pulls "symmetry" and ray)
    or anything of PRAYOGA's."""
    import re
    tomllib = pytest.importorskip("tomllib")
    with open(os.path.join(WBDRIVER, "pyproject.toml"), "rb") as fh:
        p = tomllib.load(fh)["project"]
    deps = {re.match(r"[A-Za-z0-9._-]+", d).group(0).lower(): d for d in p["dependencies"]}
    assert set(deps) == {"numpy", "wannierberri", "numba", "fortio"}, deps
    assert deps["wannierberri"].replace(" ", "") == "wannierberri==26.11" and "[" not in deps["wannierberri"]
    assert not p.get("optional-dependencies")


def test_the_server_image_installs_the_driver_without_irrep_or_ray():
    with open(os.path.join(ROOT, "server", "Dockerfile"), encoding="utf-8") as fh:
        docker = fh.read()
    assert "COPY wbdriver wbdriver" in docker and "./wbdriver" in docker
    assert "for m in ('irrep', 'ray') if u.find_spec(m)" in docker and "s['engine']['ok']" in docker
    with open(os.path.join(ROOT, "server", "constraints.txt"), encoding="utf-8") as fh:
        pins = dict(l.split("==") for l in fh.read().split("\n") if "==" in l and not l.startswith("#"))
    assert pins["wannierberri"] == "26.11" and "irrep" not in pins


HAS_WB = _paths.has("wannierberri")


@pytest.mark.skipif(not HAS_WB, reason="needs WannierBerri (pip install ./wbdriver)")
def test_no_irrep_or_ray_in_the_drivers_process_after_real_runs(monkeypatch, tmp_path):
    """AHC, Berry curvature, SHC and spin Berry curvature through Properties with the driver, then its status: neither
    irrep nor ray loaded (even where irrep is installed: the test extra). A WannierBerri 1.x in the driver's environment
    fails here (it imports irrep). WannierBerri 26.x's log files land neither in the caller's folder nor in the
    driver's private one, which goes when the driver stops."""
    import prayoga_properties as P
    from prayoga_properties import engines
    from prayoga_properties.engines import wbclient
    sys.path.insert(0, os.path.join(ROOT, "tests", "fixtures", "wb_regression"))
    import make_wb_regression as M
    monkeypatch.chdir(tmp_path)
    wbclient.shutdown()                                   # a fresh driver: nothing loaded by another test
    engines.status(refresh=True)
    try:
        P.run(M.model("haldane"), "geometric.ahc", {"mesh": [12, 12, 1], "energies": {"min": -1, "max": 0.5, "n": 3},
                                              "smearing": 0.05, "refine": True}, engine="wannierberri")
        P.run(M.model("haldane"), "geometric.berry_curvature", {"mode": "map", "nk": 8, "dk": 0.02}, engine="wannierberri")
        P.run(M.model("spinor"), "geometric.shc", {"mesh": [8, 8, 1], "energies": {"min": -0.3, "max": 0.3, "n": 3},
                                             "refine": False, "spin": "z", "smearing": 0.02}, engine="wannierberri")
        P.run(M.model("spinor"), "geometric.spin_berry", {"spin": "z", "dk": 0.05}, engine="wannierberri")
        st = wbclient.driver().request("status")
        assert st["forbidden_loaded"] == [], (
            f"the driver (WannierBerri {st['engine']['version']}) loaded {st['forbidden_loaded']}: prayoga-wb needs "
            "WannierBerri 26.x, which imports irrep only for symmetrisation - pip install ./wbdriver")
        cwd = wbclient.driver().cwd
        assert os.path.isdir(cwd) and not [f for f in os.listdir(cwd) if f.startswith("wannierberri")], os.listdir(cwd)
        wbclient.shutdown()
        assert not os.path.exists(cwd)
        assert not [f for f in os.listdir(tmp_path) if f.startswith("wannierberri")], os.listdir(tmp_path)
    finally:
        wbclient.shutdown()
        engines._STATUS.clear()
