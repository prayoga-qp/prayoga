# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Smoke test of an installed PRAYOGA release (docs/RELEASING.md): run in a fresh virtual environment into which the
release's wheels were installed - never from a source checkout.

    python -I tools/release/smoke_test.py --version 1.0.0 --repo .        # the repository: only its examples are read

Checks that

* every PRAYOGA package is imported from the environment (site-packages), not from the checkout;
* prayoga-core, prayoga and prayoga-wb are installed at the release's version;
* SKFitter is installed from the package index, at the version prayoga-core pins: an installation from git or a URL
  (direct_url.json) fails the test - a release must install with pip alone, without git;
* the packages' data travelled (Quantum ESPRESSO recipes, the reference lists);
* prayoga-wb starts as its own program and WannierBerri loads in it;
* two recipes of the illustrative projects run from the installed packages and pass their checks: the MoS2 layer's
  spin Hall conductivity (native engine, about 15 s) and Fe + SOC's anomalous Hall conductivity with WannierBerri in
  prayoga-wb (about 45 s on two cores; the paper's Fig. 3 regression check).
Exits 1 at the first failure, with what was found."""
import argparse
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from importlib import metadata

PACKAGES = ("prayoga_core", "prayoga_tb", "prayoga_negf", "prayoga_wannier", "prayoga_properties", "prayoga_dft",
            "prayoga_branding", "skfitter_references", "prayoga_sk", "prayoga_wb")
SKFITTER = ("skfitter", "skfitter.workflow", "skfitter.structure", "skfitter.core", "skfitter.params")
RECIPES = (("properties/props-mos2-layer", "3"), ("wannier/wannier-iron-soc", "2"))


def fail(msg):
    print(f"FAIL: {msg}", file=sys.stderr)
    sys.exit(1)


def ok(msg):
    print(f"ok    {msg}", flush=True)


def under(path, root):
    path, root = os.path.normcase(os.path.realpath(path)), os.path.normcase(os.path.realpath(root))
    return path == root or path.startswith(root + os.sep)


def skfitter_pin():
    """The version prayoga-core pins SKFitter to ('==X'), from its installed metadata."""
    for r in metadata.requires("prayoga-core") or []:
        if re.match(r"^skfitter\b", r, re.IGNORECASE) and "extra ==" not in r:
            m = re.search(r"==\s*([^\s;,]+)", r)
            if "@" in r or not m:
                fail(f"prayoga-core requires {r!r}: a release pins SKFitter by version from the index (skfitter==X)")
            return m.group(1)
    fail("prayoga-core does not require skfitter")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Smoke test of an installed PRAYOGA release.")
    ap.add_argument("--version", required=True, help="the release's version (all three distributions)")
    ap.add_argument("--repo", required=True, help="the repository checkout: its examples/ are read, nothing imported")
    ap.add_argument("--no-meta", action="store_true", help="the meta package prayoga is not installed")
    a = ap.parse_args(argv)
    repo = os.path.abspath(a.repo)
    if any(under(p, repo) for p in sys.path if p):
        fail(f"the checkout {repo} is on sys.path: run with python -I from outside the checkout")

    for dist in ("prayoga-core", "prayoga-wb") + (() if a.no_meta else ("prayoga",)):
        try:
            v = metadata.version(dist)
        except metadata.PackageNotFoundError:
            fail(f"{dist} is not installed")
        if v != a.version:
            fail(f"{dist} is {v}, not {a.version}")
    import prayoga_core                  # prayoga_wb's __version__: its own "prayoga-wb version" below (PRAYOGA
    if prayoga_core.__version__ != a.version:      # never imports prayoga_wb: tests/test_wb_boundary.py)
        fail(f"prayoga_core.__version__ is {prayoga_core.__version__}, not {a.version}")
    ok(f"prayoga-core, prayoga-wb{'' if a.no_meta else ', prayoga'} {a.version} (metadata and __version__)")

    for name in PACKAGES + SKFITTER:
        mod = importlib.import_module(name)
        where = getattr(mod, "__file__", None) or list(getattr(mod, "__path__", []))[0]
        if under(where, repo):
            fail(f"{name} was imported from the checkout ({where}), not from the installed release")
    ok(f"{len(PACKAGES) + len(SKFITTER)} packages import from {os.path.dirname(os.path.dirname(where))}")

    pin, got = skfitter_pin(), metadata.version("skfitter")
    if got != pin:
        fail(f"SKFitter {got} is installed, prayoga-core pins {pin}")
    direct = metadata.distribution("skfitter").read_text("direct_url.json")
    if direct:
        fail(f"SKFitter was installed from git or a URL, not from the package index: {direct.strip()}")
    ok(f"SKFitter {got} from the package index (the version prayoga-core pins)")

    from prayoga_dft import qe
    from prayoga_core import references
    import skfitter_references
    import prayoga_wannier
    templates = qe.list_templates()
    qe.load_template("graphene_quick")
    bib = os.path.join(os.path.dirname(prayoga_wannier.__file__), "references")
    refs = references.load_references(skfitter_references.DIR) + references.load_references(bib)
    if len(templates) < 5 or not refs:
        fail(f"package data missing: {len(templates)} QE recipes, {len(refs)} references")
    ok(f"package data: {len(templates)} Quantum ESPRESSO recipes, {len(refs)} references")

    st = subprocess.run([sys.executable, "-m", "prayoga_wb", "status"], capture_output=True, text=True, timeout=300)
    try:
        status = json.loads(st.stdout)
    except ValueError:
        fail(f"prayoga-wb status did not answer JSON (exit {st.returncode}): {st.stdout[-500:]} {st.stderr[-1500:]}")
    if not status.get("engine", {}).get("ok"):
        fail(f"prayoga-wb cannot run WannierBerri: {status}")
    exe = shutil.which("prayoga-wb", path=os.path.dirname(sys.executable))
    if not exe:
        fail("the prayoga-wb command is not installed next to python")
    ver = subprocess.run([exe, "version"], capture_output=True, text=True, timeout=120).stdout.strip()
    if a.version not in ver:
        fail(f"prayoga-wb version says {ver!r}")
    ok(f"prayoga-wb: {ver}; WannierBerri {status['engine'].get('version')}")

    with tempfile.TemporaryDirectory(prefix="prayoga-smoke-") as tmp:
        for rel, only in RECIPES:
            src = os.path.join(repo, "examples", *rel.split("/"))
            dst = os.path.join(tmp, os.path.basename(rel))
            shutil.copytree(src, dst)
            run = subprocess.run([sys.executable, "-I", "-m", "prayoga_properties.recipe", "run",
                                  os.path.join(dst, "properties_recipe.yaml"), "--only", only], cwd=tmp,
                                 capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
            passed = [ln.strip() for ln in run.stdout.splitlines() if "check PASS" in ln]
            if run.returncode != 0 or not passed or "check FAIL" in run.stdout:
                fail(f"recipe {rel} (calculation {only}) exit {run.returncode}:\n{run.stdout[-2000:]}\n"
                     f"{run.stderr[-2000:]}")
            ok(f"recipe {rel}, calculation {only}: {passed[0][:110]}")
    print(f"\nsmoke test passed: PRAYOGA {a.version} on Python {sys.version.split()[0]} ({sys.platform})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
