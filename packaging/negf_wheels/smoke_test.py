#!/usr/bin/env python
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Check an installed Kwant wheel: it imports, solves a scattering problem correctly, and (with --require-mumps)
uses MUMPS. Run by cibuildwheel after each Kwant wheel is built; also handy after ``pip install``.

    python packaging/negf_wheels/smoke_test.py [--require-mumps]
"""
import argparse
import glob
import os
import sys
import traceback
import warnings


def diagnose_mumps(kwant):
    """Why Kwant fell back to SciPy: is the MUMPS extension in the wheel, and why does it not import?"""
    pkg = os.path.dirname(kwant.__file__)
    ext = glob.glob(os.path.join(pkg, "linalg", "_mumps*"))
    print(f"MUMPS extension files: {[os.path.basename(e) for e in ext] or 'none - built without MUMPS'}")
    libs = sorted(glob.glob(os.path.join(os.path.dirname(pkg), "kwant.libs", "*"))
                  + glob.glob(os.path.join(os.path.dirname(pkg), "kwant", ".dylibs", "*")))
    print(f"bundled libraries: {[os.path.basename(l) for l in libs] or 'none'}")
    if ext:
        try:
            import kwant.linalg._mumps  # noqa: F401
            print("kwant.linalg._mumps imports fine (then kwant.solvers.mumps failed for another reason):")
            import kwant.solvers.mumps  # noqa: F401
        except Exception:                                   # noqa: BLE001 - this is the diagnosis
            traceback.print_exc(file=sys.stdout)
            if sys.platform == "win32":
                windows_dll_report(ext[0], libs)


def windows_dll_report(pyd, libs):
    """Load every DLL the MUMPS extension needs, one by one, and say which one (or which of its own
    dependencies) is missing: Windows only reports 'The specified module could not be found'."""
    import ctypes

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from pe_tools import forwarded_dlls, imports

    libdir = os.path.dirname(libs[0]) if libs else None
    if libdir:
        os.add_dll_directory(libdir)
    print("Windows DLL check (each import of the MUMPS extension and of the bundled DLLs):")
    for f in [pyd] + list(libs):
        try:
            names = imports(f)
        except Exception as exc:                            # noqa: BLE001
            print(f"  {os.path.basename(f)}: cannot read imports ({exc})")
            continue
        for n in names:
            local = os.path.join(libdir, n) if libdir else None
            try:
                ctypes.WinDLL(local if local and os.path.isfile(local) else n)
                state = "ok"
            except OSError as exc:
                state = f"MISSING ({exc})"
            if state != "ok" or not n.lower().startswith(("api-ms-", "kernel32", "python")):
                print(f"  {os.path.basename(f)} -> {n}: {state}")
        for n in sorted(forwarded_dlls(f)):
            if not n.lower().startswith("api-ms-"):
                print(f"  {os.path.basename(f)} forwards to {n}: "
                      f"{'bundled' if libdir and os.path.isfile(os.path.join(libdir, n)) else 'NOT bundled'}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--require-mumps", action="store_true")
    a = ap.parse_args()
    # printed first, so a crash while Kwant loads its libraries (a signal, no traceback) is visible as such
    print("importing kwant (and its MUMPS libraries) ...", flush=True)
    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")
        import kwant
        from kwant.solvers import default
    solver = default.smodule.__name__.rsplit(".", 1)[-1]
    print(f"kwant {kwant.__version__}, solver: {solver}, python {sys.version.split()[0]}")
    print(f"kwant installed in {os.path.dirname(kwant.__file__)}")
    if solver != "mumps":
        diagnose_mumps(kwant)

    # a clean wire 3 sites wide: T(E) = number of open channels
    lat = kwant.lattice.square(norbs=1)
    syst = kwant.Builder()
    syst[(lat(x, y) for x in range(5) for y in range(3))] = 4.0
    syst[lat.neighbors()] = -1.0
    lead = kwant.Builder(kwant.TranslationalSymmetry((-1, 0)))
    lead[(lat(0, y) for y in range(3))] = 4.0
    lead[lat.neighbors()] = -1.0
    syst.attach_lead(lead)
    syst.attach_lead(lead.reversed())
    sm = kwant.smatrix(syst.finalized(), 1.0)
    T, n = sm.transmission(1, 0), sm.num_propagating(0)
    print(f"T = {T:.12f}, open channels = {n}")
    if n < 1 or abs(T - n) > 1e-9:
        print("FAIL: transmission of a clean wire must equal its channel count")
        return 1
    if a.require_mumps and solver != "mumps":
        print("FAIL: this wheel was built without MUMPS")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
