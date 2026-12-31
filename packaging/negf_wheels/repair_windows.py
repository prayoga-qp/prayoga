#!/usr/bin/env python
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Repair a Kwant wheel on Windows: delvewheel, plus the DLLs that conda-forge's BLAS/LAPACK DLLs forward to.

    python packaging/negf_wheels/repair_windows.py <wheel> <dest_dir>        (cibuildwheel's repair command)

MUMPS_BINDIR (written to $GITHUB_ENV by mumps_env.py) is the folder with conda-forge's DLLs. delvewheel follows
import tables only; libblas.dll / liblapack.dll forward their functions to the real BLAS DLL, which delvewheel
would leave out (see pe_tools.py). This script finds those targets and their own dependencies (recursively) and passes them as --include,
unmangled (the forwarder strings and the targets' import tables name them literally).
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pe_tools import forwarded_dlls, imports  # noqa: E402

FORWARDERS = ("libblas.dll", "liblapack.dll", "libcblas.dll", "liblapacke.dll")


SYSTEM = ("api-ms-", "ext-ms-", "kernel32", "ntdll", "ucrtbase", "vcruntime", "msvcp", "concrt", "user32",
          "advapi32", "ws2_32", "shell32", "ole32", "oleaut32", "bcrypt", "python")


def forward_targets(bindir):
    """The DLLs libblas/liblapack forward to, plus everything those load from bindir (imports, delay-loads and
    forwards, recursively): delvewheel copies --include'd DLLs but does not analyse their own dependencies."""
    files = {f.lower(): f for f in os.listdir(bindir)}
    todo, seen = [], set()
    for n in FORWARDERS:
        if n in files:
            todo += sorted(forwarded_dlls(os.path.join(bindir, files[n])))
    found, missing = [], []
    while todo:
        name = todo.pop()
        t = name.lower()
        if t in seen or t.startswith(SYSTEM):
            continue
        seen.add(t)
        if t not in files:
            sysdir = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
            if not os.path.isfile(os.path.join(sysdir, name)):       # part of Windows itself: not bundled
                missing.append(name)
            continue
        found.append(files[t])
        path = os.path.join(bindir, files[t])
        todo += imports(path) + sorted(forwarded_dlls(path))
    return sorted(set(found), key=str.lower), sorted(set(missing))


def main():
    wheel, dest = sys.argv[1], sys.argv[2]
    bindir = os.environ.get("MUMPS_BINDIR")
    if not bindir or not os.path.isdir(bindir):
        raise SystemExit("MUMPS_BINDIR is not set: run mumps_env.py first (it writes it to $GITHUB_ENV).")
    include, missing = forward_targets(bindir)
    print(f"[repair] forwarded-to DLLs and their dependencies to include: {include or 'none'}")
    if missing:
        raise SystemExit(f"[repair] DLLs needed through libblas/liblapack are neither in {bindir} nor in Windows: {missing}; "
                         f"the wheel would not load MUMPS. Files there: {sorted(os.listdir(bindir))}")
    base = ["delvewheel"]
    opts = ["--add-path", bindir] + (["--include", os.pathsep.join(include)] if include else [])
    # repair only (show has no such option): the forwarder strings inside libblas.dll name the target DLL literally,
    # and delvewheel does not rewrite them, so the target must keep its own file name in kwant.libs
    keep = ["--no-mangle", os.pathsep.join(include)] if include else []
    subprocess.run(base + ["show"] + opts + [wheel], check=True)
    subprocess.run(base + ["repair", "-v"] + opts + keep + ["-w", dest, wheel], check=True)


if __name__ == "__main__":
    main()
