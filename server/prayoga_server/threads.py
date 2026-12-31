# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Maths-library threads when the API runs the jobs itself (PRAYOGA_CELERY_EAGER=true, docs/LOCAL_TESTING.md B).

A Celery worker runs one job per process, with the thread counts its image sets. In eager mode the jobs run in the API
process's own threads instead, and OpenBLAS / MKL / OpenMP left at their default (one thread per CPU, or the image's
2) slow a fit down by orders of magnitude: an hBN Slater-Koster fit took more than 30 minutes with
OMP_NUM_THREADS=2 and about 40 s with 1 (24 Nov 2026). So in eager mode each job gets PRAYOGA_EAGER_JOB_THREADS threads
(default 1):

* at import of prayoga_server, before numpy loads: OMP_NUM_THREADS, OPENBLAS_NUM_THREADS, MKL_NUM_THREADS,
  NUMEXPR_NUM_THREADS and VECLIB_MAXIMUM_THREADS are set to that number unless they are set already (an explicit
  value wins);
* around each job (worker.run_job), threadpoolctl's limit when threadpoolctl is installed - it also covers a numpy
  that was loaded before prayoga_server.

Standard library only: this module is imported first, from prayoga_server/__init__.py.
"""
from __future__ import annotations

import contextlib
import os

THREAD_VARIABLES = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS",
                    "VECLIB_MAXIMUM_THREADS")
DEFAULT_EAGER_THREADS = 1


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes", "on")


def eager(env=None) -> bool:
    """True when jobs run inside the API process (PRAYOGA_CELERY_EAGER)."""
    env = os.environ if env is None else env
    return _truthy(env.get("PRAYOGA_CELERY_EAGER", env.get("PRAYOG_CELERY_EAGER")))  # COMPAT(prayog): old name


def eager_job_threads(env=None) -> int:
    """PRAYOGA_EAGER_JOB_THREADS (default 1); a value that is not a positive whole number gives the default."""
    env = os.environ if env is None else env
    try:
        n = int(env.get("PRAYOGA_EAGER_JOB_THREADS", DEFAULT_EAGER_THREADS))
    except ValueError:
        return DEFAULT_EAGER_THREADS
    return n if n > 0 else DEFAULT_EAGER_THREADS


def limit_for_eager(env=None) -> dict:
    """In eager mode, set the thread variables that are not set yet; returns the ones it set ({} otherwise)."""
    env = os.environ if env is None else env
    if not eager(env):
        return {}
    n = str(eager_job_threads(env))
    done = {}
    for var in THREAD_VARIABLES:
        if not env.get(var):
            env[var] = done[var] = n
    return done


def job_threads():
    """A context manager for one job: in eager mode threadpoolctl's limit (if installed), else nothing."""
    if not eager():
        return contextlib.nullcontext()
    try:
        from threadpoolctl import threadpool_limits
    except ImportError:
        return contextlib.nullcontext()
    return threadpool_limits(limits=eager_job_threads())
