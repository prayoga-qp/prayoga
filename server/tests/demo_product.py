# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""A small product for the platform tests (jobs, queues, limits, files, clean-up, admin): ``demo.compute`` fills a grid
of ``nx`` x ``ny`` numbers, refused above the plan's ``demo.max_points``, and saves the grid (.npz) and an export zip.

The platform tests used Quantum Transport's job for this until Quantum Transport left PRAYOGA (23 Nov 2026). Installed
by conftest.py for the tests only; the server itself never registers it."""
from __future__ import annotations

import io
import zipfile

import numpy as np

PRODUCT = "demo"


def check(params: dict, limits: dict) -> dict:
    from prayoga_server.entitlements import at_most, require
    require(limits, "demo.enabled", "Demo calculations")
    mode = params.get("mode", "grid")
    if mode not in ("grid", "sum"):
        raise ValueError(f"unknown mode '{mode}'")
    try:
        nx, ny = int(params.get("nx", 10)), int(params.get("ny", 10))
    except (TypeError, ValueError):
        raise ValueError("nx and ny must be whole numbers") from None
    if nx < 1 or ny < 1:
        raise ValueError("nx and ny must be at least 1")
    at_most(limits, "demo.max_points", nx * ny, "Grid size")
    return {"mode": mode, "nx": nx, "ny": ny}


def grid(nx: int, ny: int) -> np.ndarray:
    y, x = np.mgrid[0:ny, 0:nx]
    return np.sin(0.3 * x) * np.cos(0.2 * y)


def run(ctx, params: dict, limits: dict) -> dict:
    ctx.check()
    g = grid(params["nx"], params["ny"])
    ctx.progress(0.5, "computing", force=True)
    buf = io.BytesIO()
    np.savez(buf, grid=g)
    out = {"mode": params["mode"], "arrays": {"grid": g.tolist()} if params["mode"] == "grid" else {"sum": float(g.sum())}}
    out["arrays_file"] = ctx.save_file("demo_grid.npz", buf.getvalue(), "application/octet-stream")
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("grid.csv", "\n".join(",".join(f"{v:.6g}" for v in row) for row in g))
    out["export_file"] = ctx.save_file("demo_export.zip", z.getvalue(), "application/zip")
    return out


def install() -> None:
    """Register the product, its limits and its job kind (once)."""
    from prayoga_server.entitlements import REGISTRY, LimitSpec, register
    from prayoga_server.products import JOB_KINDS, PRODUCTS, JobKind, register_job
    if "demo.compute" in JOB_KINDS:
        return
    PRODUCTS[PRODUCT] = "Demo (tests)"
    if "demo.enabled" not in REGISTRY:
        register(LimitSpec("demo.enabled", "Demo calculations (tests)", "bool", False, {"base": True, "advanced": True}),
                 LimitSpec("demo.max_points", "Demo grid points (tests)", "int", 100,
                           {"base": 10_000, "advanced": 1_000_000}, minimum=1))
    register_job(JobKind("demo.compute", PRODUCT, "Demo calculation", check, run))
