#!/usr/bin/env python
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Get MUMPS for a Kwant wheel build and write Kwant's build.conf for it.

    python packaging/negf_wheels/mumps_env.py --prefix /opt/mumps --kwant-src build/negf-src/kwant-1.5.0

MUMPS (sequential, with METIS ordering, BLAS/LAPACK from OpenBLAS) comes from conda-forge's ``mumps-seq`` package, installed
with a stand-alone micromamba into ``--prefix``; the same binaries on Linux, macOS and Windows. The wheel repair
step (auditwheel / delocate / delvewheel) then copies the shared libraries into the Kwant wheel, so users need
neither conda nor a compiler.

``--libdir`` / ``--incdir`` use a MUMPS that is already installed instead (e.g. Debian/Ubuntu's
libmumps-seq-dev: ``--libdir /usr/lib/x86_64-linux-gnu --incdir /usr/include``); nothing is downloaded then.

``--optional``: if MUMPS cannot be installed, write no build.conf and exit 0, so Kwant builds with SciPy's solver
(the fallback of the packaging plan's risk table). Without it, a failure stops the build.

On GitHub Actions the paths are also written to $GITHUB_ENV as MUMPS_LIBDIR, MUMPS_BINDIR, MUMPS_INCDIR.
"""
from __future__ import annotations

import argparse
import os
import platform
import re
import stat
import subprocess
import sys
import urllib.request
from pathlib import Path

MAMBA_URL = "https://github.com/mamba-org/micromamba-releases/releases/latest/download/{asset}"
# OpenBLAS, not MKL: conda-forge's Windows default is MKL (about 115 MB), whose mkl_rt loads its compute DLLs at
# run time by name, so a wheel repair tool cannot see them to bundle them. OpenBLAS is one ordinary DLL.
# Threads, not OpenMP, where conda-forge has that build: an OpenMP OpenBLAS brings libomp, which aborts the program
# ("OMP: Error #15 ... libiomp5md.dll already initialized") when the user's NumPy/SciPy/PyTorch already loaded
# Intel's OpenMP runtime (Anaconda's MKL builds do). The first set that installs is used.
# Not on macOS: there conda-forge's MUMPS links libomp itself, so a pthreads OpenBLAS removes nothing, and asking
# for it made the solver fall back to older MUMPS/SCOTCH builds whose libraries abort at load (arm64, Oct 2026).
PACKAGE_SETS = [
    ["mumps-seq", "libblas=*=*openblas", "liblapack=*=*openblas", "libopenblas=*=*pthreads*"],
    ["mumps-seq", "libblas=*=*openblas", "liblapack=*=*openblas"],
]
if sys.platform == "darwin":
    PACKAGE_SETS = PACKAGE_SETS[1:]


def conda_platform() -> str:
    m = platform.machine().lower()
    if sys.platform.startswith("linux"):
        return "linux-aarch64" if m in ("aarch64", "arm64") else "linux-64"
    if sys.platform == "darwin":
        return "osx-arm64" if m == "arm64" else "osx-64"
    if sys.platform == "win32":
        return "win-64"
    raise SystemExit(f"Unsupported platform {sys.platform} {m}")


def get_micromamba(dest: Path) -> Path:
    plat = conda_platform()
    exe = dest / ("micromamba.exe" if plat.startswith("win") else "micromamba")
    if exe.is_file():
        return exe
    dest.mkdir(parents=True, exist_ok=True)
    last = None
    for asset in ([f"micromamba-{plat}.exe", f"micromamba-{plat}"] if plat.startswith("win") else [f"micromamba-{plat}"]):
        try:
            print(f"[mumps] downloading {asset}")
            urllib.request.urlretrieve(MAMBA_URL.format(asset=asset), exe)
            exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
            return exe
        except OSError as exc:            # urllib errors are OSErrors
            last = exc
    raise RuntimeError(f"Could not download micromamba: {last}")


def install(prefix: Path) -> None:
    mm = get_micromamba(prefix.parent / "micromamba-bin")
    env = dict(os.environ, MAMBA_ROOT_PREFIX=str(prefix.parent / "micromamba-root"))
    for n, packages in enumerate(PACKAGE_SETS):
        cmd = [str(mm), "create", "-y", "-p", str(prefix), "-c", "conda-forge", "--override-channels", *packages]
        print("[mumps] " + " ".join(cmd))
        if subprocess.run(cmd, env=env).returncode == 0:
            if n:
                print(f"[mumps] NOTE: used the fallback package set {packages} (the preferred one did not solve)")
            return
    raise RuntimeError("micromamba could not install MUMPS with any of the package sets")


def dirs_of(prefix: Path):
    if sys.platform == "win32":
        return prefix / "Library" / "lib", prefix / "Library" / "include", prefix / "Library" / "bin"
    return prefix / "lib", prefix / "include", prefix / "lib"


def find_lib(libdir: Path, stem: str) -> str:
    """The linker name of MUMPS library ``stem`` (zmumps / mumps_common) in libdir, preferring the _seq build."""
    names = [p.name for p in libdir.iterdir() if p.is_file() or p.is_symlink()]
    for want in (f"{stem}_seq", stem):
        pat = re.compile(rf"^(lib)?{re.escape(want)}\.(so|dylib|lib|a)$")
        hits = [n for n in names if pat.match(n)]
        if hits:
            n = sorted(hits, key=lambda x: (x.endswith(".a"), x))[0]      # shared before static
            base = n.rsplit(".", 1)[0]
            return base[3:] if (base.startswith("lib") and sys.platform != "win32") else base
    raise FileNotFoundError(f"No {stem} library in {libdir}")


def unalias_macos_blas(libdir: Path) -> list:
    """macOS: point every library at the real BLAS/LAPACK file instead of its alias names.

    conda-forge's libblas.3.dylib and liblapack.3.dylib are symlinks to libopenblas.0.dylib, and libzmumps_seq
    refers to both alias names. delocate copies the real file once and rewrites only one of the names, so the
    wheel's libzmumps_seq still asks for @rpath/liblapack.3.dylib and cannot load. Rewriting the references in the
    conda libraries to the real file name (install_name_tool, then an ad-hoc signature, needed on Apple Silicon)
    leaves delocate one name per file."""
    if sys.platform != "darwin":
        return []
    alias_re = re.compile(r"^lib(c?blas|lapacke?)\.\d+\.dylib$")
    aliases = {p.name: Path(os.path.realpath(p)).name for p in libdir.iterdir()
               if p.is_symlink() and alias_re.match(p.name) and Path(os.path.realpath(p)).name != p.name}
    changed = []
    for lib in sorted(libdir.glob("*.dylib")):
        if lib.is_symlink():
            continue
        deps = subprocess.run(["otool", "-L", str(lib)], capture_output=True, text=True).stdout
        args = []
        for alias, real in aliases.items():
            if f"@rpath/{alias} " in deps:
                args += ["-change", f"@rpath/{alias}", f"@rpath/{real}"]
        if args:
            subprocess.run(["install_name_tool", *args, str(lib)], check=True, capture_output=True)
            subprocess.run(["codesign", "--force", "--sign", "-", str(lib)], check=True, capture_output=True)
            changed.append(lib.name)
    if changed:
        print(f"[mumps] macOS: {', '.join(f'{a} -> {r}' for a, r in aliases.items())} rewritten in {changed}")
    return changed


def write_build_conf(kwant_src: Path, libdir: Path, incdir: Path) -> Path:
    if not (incdir / "zmumps_c.h").is_file():
        hits = list(incdir.rglob("zmumps_c.h"))
        if not hits:
            raise FileNotFoundError(f"zmumps_c.h not found under {incdir}")
        incdir = hits[0].parent
    libs = [find_lib(libdir, "zmumps"), find_lib(libdir, "mumps_common")]
    lines = ["# Written by packaging/negf_wheels/mumps_env.py: link Kwant against MUMPS.", "[mumps]",
             f"libraries = {' '.join(libs)}", f"library_dirs = {libdir.as_posix()}",
             f"include_dirs = {incdir.as_posix()}"]
    if sys.platform != "win32":
        lines.append(f"extra_link_args = -Wl,-rpath,{libdir.as_posix()}")
    conf = kwant_src / "build.conf"
    conf.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[mumps] wrote {conf}:\n" + "\n".join("    " + l for l in lines))
    return conf


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prefix", help="where to install conda-forge's mumps-seq")
    ap.add_argument("--kwant-src", required=True, help="Kwant source folder (gets build.conf)")
    ap.add_argument("--libdir", help="use an installed MUMPS: its library folder")
    ap.add_argument("--incdir", help="use an installed MUMPS: its include folder")
    ap.add_argument("--optional", action="store_true", help="build without MUMPS if it cannot be installed")
    a = ap.parse_args()
    src = Path(a.kwant_src).resolve()
    try:
        if a.libdir:
            libdir, incdir = Path(a.libdir), Path(a.incdir or "/usr/include")
            bindir = libdir
        else:
            if not a.prefix:
                raise SystemExit("--prefix or --libdir is required")
            prefix = Path(a.prefix).resolve()
            if not dirs_of(prefix)[0].is_dir():
                install(prefix)
            libdir, incdir, bindir = dirs_of(prefix)
        unalias_macos_blas(libdir)
        write_build_conf(src, libdir, incdir)
    except Exception as exc:                  # noqa: BLE001 - reported, then optional or fatal
        print(f"[mumps] MUMPS is not available: {exc}", file=sys.stderr)
        if a.optional:
            (src / "build.conf").unlink(missing_ok=True)
            print("[mumps] --optional: Kwant will be built without MUMPS (SciPy solver).")
            return 0
        return 1
    if os.environ.get("GITHUB_ENV"):
        with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as fh:
            fh.write(f"MUMPS_LIBDIR={libdir}\nMUMPS_INCDIR={incdir}\nMUMPS_BINDIR={bindir}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
