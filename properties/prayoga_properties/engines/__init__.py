# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Engines besides the native (numpy) one: optional external codes, checked against native.

A calculator lists the engines it can use in ``engines``; ``P.run(..., engine=...)`` picks one (the calculator reads
``ctx.engine``). ``status()`` says which engines can be used here.
"""
from __future__ import annotations

TITLES = {"native": "Native (numpy)", "wannierberri": "WannierBerri", "postw90": "postw90.x (Wannier90)"}
_STATUS: dict = {}


def status(refresh=False) -> dict:
    """{engine: {ok, title, version, message}}; the external ones are looked up once (cached) unless ``refresh``
    (True: all; an engine's name: that one only). WannierBerri's status comes from engines.wbremote: the separate
    program prayoga-wb, the only way PRAYOGA runs WannierBerri."""
    if refresh is True or not _STATUS:
        _STATUS.clear()
        refresh = True
    if refresh in (True, "native"):
        _STATUS["native"] = {"ok": True, "title": TITLES["native"], "version": None, "message": ""}
    if refresh in (True, "wannierberri"):
        from . import wbremote
        try:
            st = wbremote.status(refresh=True)
        except Exception as exc:  # noqa: BLE001
            st = {"ok": False, "version": None, "flavour": None, "message": f"WannierBerri support failed ({exc})."}
        _STATUS["wannierberri"] = {"title": TITLES["wannierberri"], **st}
    if refresh in (True, "postw90"):
        from . import postw90
        try:
            st = postw90.status()
        except Exception as exc:  # noqa: BLE001
            st = {"ok": False, "version": None, "message": f"postw90.x support failed ({exc})."}
        _STATUS["postw90"] = {"title": TITLES["postw90"], **st}
    return {k: dict(v) for k, v in _STATUS.items()}


def check(engine: str) -> None:
    """Raise ValueError if ``engine`` is unknown or cannot be used here."""
    st = status().get(engine)
    if st is None:
        raise ValueError(f"Unknown engine {engine!r} (engines: {', '.join(TITLES)}).")
    if not st["ok"]:
        raise ValueError(st.get("message") or f"The {TITLES[engine]} engine is not available here.")


# Measured with WannierBerri 1.7 (one process): starting it (import, the system) and the per-point time of its path
# tabulation (in chunks) or its AHC grid, relative to native.
START_SECONDS = 2.5
PER_K_SECONDS = {"geometric.berry_curvature": 1.2e-3}
AHC_FACTOR = 3.0


# postw90.x (one process, Wannier90 3.1): seconds per k-point for 18 functions on a 10^3 Wannierisation (Pt), roughly
# ∝ D² (the R list too); its SHC is one run per component
POSTW90_PER_K = {"geometric.ahc": 0.03, "geometric.shc": 0.17, "geometric.berry_curvature": 0.15,
                 "geometric.spin_berry": 0.4, "electronic.bands": 0.02, "electronic.fermi_lines": 0.02,
                 "electronic.dos": 0.003, "optical.kubo": 0.05, "boltzmann.transport": 0.005}
POSTW90_START = 30.0


def adjust_cost(engine: str, calc_id: str, cost):
    """The cost estimate of ``calc_id`` run by ``engine`` (k-points and matrix size unchanged, the time adjusted)."""
    if engine == "native":
        return cost
    if engine == "postw90":
        cost.seconds = POSTW90_START + cost.kpoints * POSTW90_PER_K.get(calc_id, 0.1) * max(1.0, (cost.matrix / 18) ** 2)
        return cost
    if calc_id in PER_K_SECONDS:
        cost.seconds = START_SECONDS + cost.kpoints * PER_K_SECONDS[calc_id] * max(1.0, (cost.matrix / 8) ** 2)
    else:
        cost.seconds = START_SECONDS + AHC_FACTOR * cost.seconds
    return cost
