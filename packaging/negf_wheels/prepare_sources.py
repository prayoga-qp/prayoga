#!/usr/bin/env python
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Fetch the Kwant and tinyarray sources for NEGF Transport's wheels and make Kwant buildable by any pip.

    python packaging/negf_wheels/prepare_sources.py            # -> build/negf-src/kwant-1.5.0, tinyarray-1.2.5

Why this exists (see negf/README.md): PyPI has only source releases of Kwant 1.5.0 and tinyarray 1.2.5, and
Kwant's pre-generated C files do not compile against NumPy 2. This script

1. downloads the two source releases and checks them against the SHA-256 sums below;
2. makes Kwant regenerate its C code with Cython 3 on every build (in setup.py: ``cythonize = True``) and gives it
   a ``pyproject.toml`` that declares what the build needs (setuptools, NumPy 2, SciPy, Cython 3), so cibuildwheel,
   ``pip wheel`` and ``python -m build`` all work with build isolation;
3. applies our Kwant patch set, ``third_party/kwant-patches/*.patch`` in name order (empty for now; patch P1 of
   the design, the overlap matrix S, will go there).

MUMPS is configured separately (mumps_env.py writes Kwant's build.conf).
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SOURCES = {
    # name: (version, sha256 of the PyPI sdist)
    "kwant": ("1.5.0", "9859451d0e20364ce30777a5dd7ecb7a06956822612935a408ed4d81e5c8321b"),
    "tinyarray": ("1.2.5", "5d47b3d475a30478ee72d6afe238c3d3683b3a3f9d425bb2f6384270b2c8799b"),
}

KWANT_PYPROJECT = """\
# Added by PRAYOGA (packaging/negf_wheels/prepare_sources.py): Kwant 1.5.0 ships no pyproject.toml, and its
# setup.py needs NumPy, SciPy (cython_lapack) and Cython 3 at build time (the shipped C files predate NumPy 2).
[build-system]
requires = ["setuptools>=64", "wheel", "numpy>=2.0", "scipy", "cython>=3.0"]
build-backend = "setuptools.build_meta:__legacy__"
"""


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


RETRIES = 5                  # a dropped connection (CI, Docker builds) is tried again after 5, 10, 20, 40 s


def with_retries(what: str, action, attempts: int = RETRIES, first_wait: float = 5.0, sleep=time.sleep):
    """action(), tried up to ``attempts`` times on network errors, waiting longer each time."""
    wait = first_wait
    for n in range(1, attempts + 1):
        try:
            return action()
        except (OSError, http.client.HTTPException) as exc:     # URLError, timeouts, broken pipes, resets ...
            if n == attempts:
                raise SystemExit(f"{what}: failed {attempts} times, last: {type(exc).__name__}: {exc}") from exc
            print(f"{what}: {type(exc).__name__}: {exc} - trying again in {wait:g} s ({n}/{attempts})", flush=True)
            sleep(wait)
            wait *= 2


def download(url: str, dest: Path) -> None:
    """``url`` to ``dest`` through a temporary file, so a broken download never leaves a partial file behind."""
    part = dest.with_name(dest.name + ".part")
    try:
        with urllib.request.urlopen(url, timeout=120) as r, open(part, "wb") as fh:
            shutil.copyfileobj(r, fh, 1 << 20)
        part.replace(dest)
    finally:
        part.unlink(missing_ok=True)


def fetch(name: str, version: str, digest: str, cache: Path) -> Path:
    cache.mkdir(parents=True, exist_ok=True)
    sdist = cache / f"{name}-{version}.tar.gz"
    if not sdist.is_file():
        # straight from PyPI's JSON API (pip download would run Kwant's setup.py just to read its metadata)
        def query():
            with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=60) as r:
                return json.load(r)
        info = with_retries(f"PyPI metadata of {name} {version}", query)
        url = next(u["url"] for u in info["urls"] if u["packagetype"] == "sdist")
        print(f"downloading {url}", flush=True)
        with_retries(f"downloading {sdist.name}", lambda: download(url, sdist))
    got = sha256(sdist)
    if got != digest:
        raise SystemExit(f"{sdist.name}: SHA-256 {got} does not match the pinned {digest}.")
    return sdist


def extract(sdist: Path, out: Path) -> Path:
    with tarfile.open(sdist) as tar:
        top = tar.getnames()[0].split("/")[0]
        dest = out / top
        if dest.exists():
            shutil.rmtree(dest)
        tar.extractall(out, filter="data") if sys.version_info >= (3, 12) else tar.extractall(out)
    return dest


def patch_kwant(src: Path, patches: Path) -> list:
    done = []
    setup = src / "setup.py"
    text = setup.read_text(encoding="utf-8")
    old = "cythonize = version_is_from_git"
    if old not in text:
        raise SystemExit("Kwant's setup.py has changed: cannot find 'cythonize = version_is_from_git'.")
    setup.write_text(text.replace(old, "cythonize = True  # PRAYOGA: always regenerate the C code", 1),
                     encoding="utf-8")
    done.append("setup.py: always run Cython")
    (src / "pyproject.toml").write_text(KWANT_PYPROJECT, encoding="utf-8")
    done.append("pyproject.toml: build requirements")
    for p in sorted(patches.glob("*.patch")) if patches.is_dir() else []:
        subprocess.run(["git", "apply", "--verbose", "-p1", str(p.resolve())], check=True, cwd=src)
        done.append(f"patch {p.name}")
    return done


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "build" / "negf-src"))
    ap.add_argument("--patches", default=str(ROOT / "third_party" / "kwant-patches"))
    a = ap.parse_args()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    for name, (version, digest) in SOURCES.items():
        src = extract(fetch(name, version, digest, out / "sdists"), out)
        print(f"{name} {version}: {src}")
        if name == "kwant":
            for line in patch_kwant(src, Path(a.patches)):
                print(f"  {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
