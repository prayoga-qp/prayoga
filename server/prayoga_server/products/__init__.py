# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Scientific products plugged into the platform.

Each product module registers
  * its limits and on/off features (entitlements.register), and
  * its job kinds: ``JobKind(key, product, check, run)``.

``check(params, limits) -> params`` validates a job request against the user's limits before it is queued
(raise ``ValueError`` for bad input, ``entitlements.LimitError`` for a limit). Optional: ``admit(db, user, limits)``
looks at the database before the job is queued (e.g. one job of this kind at a time per user), and ``queue`` sends
the kind's jobs to a queue of their own (e.g. "qe": a worker that runs one Quantum ESPRESSO job at a time)
instead of the plan's normal / high queue. ``run(ctx, params, limits) -> dict``
does the work in a worker; it must call ``ctx.check()`` regularly (that is how cancel and the time limit work),
may report ``ctx.progress(fraction, message)``, and stores output files with ``ctx.save_file(...)``.

A new product = a new module here, imported in ``load_products()``.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, Optional

PRODUCTS = {
    "skfitter": "Tight Binding",
    "negf": "NEGF Transport",
    "dft": "DFT (Quantum ESPRESSO)",
    "properties": "Properties",
    "wannier": "Wannier functions",          # the Wannier sub-module of Tight Binding (web: under Tight Binding)
}

# products that left PRAYOGA (own repositories since 23 Nov 2026): their projects and jobs stay in the database and are
# listed (named, no workspace, no new jobs); their limits are dropped from plans by entitlements.seed_plans
RETIRED_PRODUCTS = {
    "transport": "Spin-Valley Qubits (Quantum Transport)",
    "tetris": "QTetris",
}


@dataclass(frozen=True)
class JobKind:
    key: str                                    # "<product>.<name>"
    product: str
    label: str
    check: Callable[[dict, dict], dict]
    run: Callable[..., dict]
    needs_project: bool = False
    queue: Optional[str] = None                 # a queue of its own (default: the plan's platform.queue)
    admit: Optional[Callable] = None            # admit(db, user, limits): raise to refuse before queueing
    # prepare(db, user, project, params) -> params: what only the server knows, added before check (e.g. the
    # project's own pseudopotential files a recipe names); runs before check on every submission
    prepare: Optional[Callable] = None
    # route(params) -> queue name or None: a queue chosen per job after check (e.g. small QE runs to a small worker)
    route: Optional[Callable] = None
    # after(factory, job_id, status): called by the worker once the job's final status is saved (e.g. queue the next
    # part of a Properties recipe); its errors are logged, never raised
    after: Optional[Callable] = None


JOB_KINDS: Dict[str, JobKind] = {}


def register_job(kind: JobKind) -> None:
    if kind.product not in PRODUCTS:
        raise ValueError(f"unknown product {kind.product}")
    JOB_KINDS[kind.key] = kind


_loaded = False


def load_products() -> None:
    """Import every product module (registers their limits and job kinds). Safe to call more than once."""
    global _loaded
    if _loaded:
        return
    from . import dft, negf, properties, skfitter, wannier  # noqa: F401
    _loaded = True
