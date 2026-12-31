# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""COMPAT(prayog): the server's names from before the PRAYOG -> PRAYOGA rename (docs/RENAME_PRAYOGA.md).
Delete this file with the compatibility layer."""
import warnings

import prayoga_legacy


def test_old_variables_reach_the_settings(env, monkeypatch):
    env()
    monkeypatch.setenv("PRAYOG_SUPPORT_EMAIL", "help@example.org")
    monkeypatch.setenv("PRAYOG_QE_MAX_QUEUE", "7")
    import os
    copy = dict(os.environ)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        moved = prayoga_legacy.promote_env(copy)
    assert {"PRAYOG_SUPPORT_EMAIL", "PRAYOG_QE_MAX_QUEUE"} <= set(moved)
    for k in moved:                                      # through monkeypatch, so nothing leaks into other tests
        monkeypatch.setenv("PRAYOGA_" + k[len("PRAYOG_"):], copy["PRAYOGA_" + k[len("PRAYOG_"):]])
    from prayoga_server.config import get_settings
    get_settings.cache_clear()
    s = get_settings()
    assert s.support_email == "help@example.org" and s.qe_max_queue == 7


def test_old_task_names_are_registered():
    from prayoga_server.worker import app
    for name in ("run_job", "cleanup", "reap_stale_jobs"):
        assert f"prayog.{name}" in app.tasks and f"prayoga.{name}" in app.tasks
        assert app.tasks[f"prayog.{name}"].run is app.tasks[f"prayoga.{name}"].run


def test_old_server_package_name():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        import prayog_server.config as old
    import prayoga_server.config as new
    assert old is new
