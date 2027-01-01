# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""PRAYOGA web platform: API server, job workers, plans and limits, storage and auto-clean.

Layout
    config.py         settings from environment variables (PRAYOGA_*)
    db.py, models.py  database (SQLAlchemy): users, plans, projects, files, jobs, access requests, audit log
    entitlements.py   the registry of limits and on/off features, plan defaults, effective limits per user
    products/         one module per scientific product: its limits and its job kinds (runners)
    quotas.py         checks of the limits against current usage
    auth.py           login: OpenID Connect tokens (Keycloak) or, for local development, dev tokens
    storage.py        file storage: local folder or S3-compatible object storage (AWS S3)
    jobs.py           running a job (used by the Celery worker, and inline in tests)
    worker.py         the Celery application, job task and nightly clean-up schedule
    cleanup.py        retention: deletes expired files, warns users before deletion
    api/              the HTTP API (FastAPI routers)
    main.py           create_app()
    threads.py        maths-library threads per job when the API runs the jobs itself (eager mode)
"""

from . import threads as _threads                     # first: before anything loads numpy

_threads.limit_for_eager()

try:                                                   # COMPAT(prayog): old PRAYOG_* variables, one release
    import prayoga_legacy as _prayoga_legacy
    _prayoga_legacy.promote_env()
except ImportError:
    pass

__version__ = "1.0.1.dev0"
