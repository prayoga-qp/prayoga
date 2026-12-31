# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""How many MPI processes a QE job gets: QE_NPROCS, capped by the worker's CPU quota and the CPUs kept free."""
from types import SimpleNamespace

from prayoga_server.config import container_cpus, qe_processes


def S(nprocs, spare=2):
    return SimpleNamespace(qe_nprocs=nprocs, qe_spare_cpus=spare)


def test_as_asked_when_it_fits():
    assert qe_processes(S(24), cpus=(32, 24.0)) == (24, "")        # 24 of 32 CPUs: 8 free already
    assert qe_processes(S(4), cpus=(8, None)) == (4, "")


def test_the_last_cpus_are_kept_free():
    n, why = qe_processes(S(32), cpus=(32, None))
    assert n == 30 and "32 CPUs less 2 kept free" in why and "QE_NPROCS=32" in why
    assert qe_processes(S(32, spare=1), cpus=(32, None))[0] == 31
    assert qe_processes(S(4, spare=0), cpus=(4, None)) == (4, "")


def test_the_worker_quota():
    n, why = qe_processes(S(24), cpus=(32, 16.0))
    assert n == 16 and "QE_CPUS" in why
    assert qe_processes(S(32), cpus=(32, 31.0))[0] == 30            # the smaller cap wins


def test_never_below_one():
    assert qe_processes(S(4), cpus=(1, 0.5))[0] == 1
    assert qe_processes(S(0), cpus=(8, None))[0] == 1


def test_container_cpus_reads_something():
    total, quota = container_cpus()
    assert total >= 1 and (quota is None or quota > 0)
