# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Eager mode (the API runs the jobs itself): one maths-library thread per job by default, PRAYOGA_EAGER_JOB_THREADS to
change it, an explicit OMP_NUM_THREADS etc. wins, nothing changes with a worker (prayoga_server/threads.py)."""
import json
import os
import subprocess
import sys

import pytest

from prayoga_server import threads

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.dirname(HERE)
PROBE = ("import json, os, prayoga_server, numpy; "
         "print(json.dumps({v: os.environ.get(v) for v in prayoga_server.threads.THREAD_VARIABLES}))")


def _fresh(env_extra):
    """The thread variables a fresh `import prayoga_server` leaves, with ``env_extra`` and none of them set before."""
    old = "PRAYOG" + "_"                                                 # COMPAT(prayog): the old prefix too
    env = {k: v for k, v in os.environ.items()
           if k not in threads.THREAD_VARIABLES and not k.startswith(("PRAYOGA_", old))}
    env.update(env_extra)
    env["PYTHONPATH"] = os.pathsep.join([SERVER] + [p for p in sys.path if p])
    out = subprocess.run([sys.executable, "-c", PROBE], env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_eager_sets_one_thread_before_numpy_loads():
    got = _fresh({"PRAYOGA_CELERY_EAGER": "true"})
    assert set(got.values()) == {"1"}


def test_the_setting_changes_it_and_explicit_values_win():
    got = _fresh({"PRAYOGA_CELERY_EAGER": "true", "PRAYOGA_EAGER_JOB_THREADS": "3", "MKL_NUM_THREADS": "2"})
    assert got["OPENBLAS_NUM_THREADS"] == "3" and got["OMP_NUM_THREADS"] == "3" and got["MKL_NUM_THREADS"] == "2"


def test_no_change_with_a_worker():
    assert set(_fresh({}).values()) == {None}
    assert set(_fresh({"PRAYOGA_CELERY_EAGER": "false"}).values()) == {None}


@pytest.mark.parametrize("value", ["0", "-2", "two", ""])
def test_bad_values_give_the_default(value):
    env = {"PRAYOGA_CELERY_EAGER": "1", "PRAYOGA_EAGER_JOB_THREADS": value}
    assert threads.eager_job_threads(env) == 1
    assert threads.limit_for_eager(env)["OPENBLAS_NUM_THREADS"] == "1"


def test_job_threads_limits_blas_when_threadpoolctl_is_there(monkeypatch):
    tpc = pytest.importorskip("threadpoolctl")
    import numpy  # noqa: F401  (loads the BLAS)
    monkeypatch.setenv("PRAYOGA_CELERY_EAGER", "true")
    monkeypatch.setenv("PRAYOGA_EAGER_JOB_THREADS", "1")
    with threads.job_threads():
        assert all(i["num_threads"] == 1 for i in tpc.threadpool_info() if i["user_api"] == "blas")
    monkeypatch.setenv("PRAYOGA_CELERY_EAGER", "false")
    assert type(threads.job_threads()).__name__ == "nullcontext"
