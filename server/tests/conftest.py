# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Test set-up: a fresh database and local storage folder per test, dev logins, jobs run inline.

The database is SQLite in a temporary folder, or - when PRAYOGA_TEST_DATABASE_URL is set (the CI does this) -
an empty PostgreSQL database: its tables are created once per test process and emptied (TRUNCATE ... RESTART
IDENTITY) before every test. Under pytest-xdist (-n) each worker has its own PostgreSQL databases: the URL's database
name + "_gw0", "_gw1" ... (created when missing), for PRAYOGA_TEST_DATABASE_URL and PRAYOGA_TEST_MIGRATION_URL."""
from __future__ import annotations

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (os.path.join(ROOT, "server"), os.path.join(ROOT, "core"), os.path.join(ROOT, "skfitter"),
          os.path.join(ROOT, "negf"), os.path.join(ROOT, "tb"), os.path.join(ROOT, "properties"),
          os.path.join(ROOT, "wannier"), os.path.join(ROOT, "dft"), os.path.join(ROOT, "compat"), os.path.join(ROOT, "sk")):
    if p not in sys.path:
        sys.path.insert(0, p)
os.environ.setdefault("MPLBACKEND", "Agg")

# Jobs run inline here through the test dispatcher, never in eager mode: a PRAYOGA_CELERY_EAGER left in the shell
# (docs/LOCAL_TESTING.md, B) would make prayoga_server pin the maths libraries to one thread for the whole test run
# (prayoga_server/threads.py) and slow every numerical test. Drop it before prayoga_server is imported.
for _k in ("PRAYOGA_CELERY_EAGER", "PRAYOG" + "_CELERY_EAGER", "PRAYOGA_EAGER_JOB_THREADS"):   # COMPAT(prayog)
    os.environ.pop(_k, None)
import prayoga_legacy  # noqa: E402  COMPAT(prayog): old PRAYOG_* variables (PRAYOG_SLOW_EXAMPLES, ...) still work
prayoga_legacy.promote_env()

import demo_product  # noqa: E402  a small job kind for the platform tests (was Quantum Transport's)
demo_product.install()


def _worker_database(url: str) -> str:
    """``url`` for this xdist worker: its own PostgreSQL database (name + _gwN), created when missing. Unchanged
    without xdist, for SQLite and when empty."""
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    if not url or not worker or not url.startswith("postgresql"):
        return url
    import sqlalchemy as sa
    u = sa.engine.make_url(url)
    name = f"{u.database}_{worker}"
    eng = sa.create_engine(u, isolation_level="AUTOCOMMIT")
    try:
        with eng.connect() as c:
            if not c.execute(sa.text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}).scalar():
                c.execute(sa.text(f'CREATE DATABASE "{name}"'))
    finally:
        eng.dispose()
    return u.set(database=name).render_as_string(hide_password=False)


for _k in ("PRAYOGA_TEST_DATABASE_URL", "PRAYOGA_TEST_MIGRATION_URL"):
    if os.environ.get(_k):
        os.environ[_k] = _worker_database(os.environ[_k])

_TABLES_MADE = set()        # the PostgreSQL URLs whose tables this process has created (then emptied per test)


def _empty_database(engine, url: str) -> None:
    """A shared test database (PostgreSQL) as a new one: the tables made once per process (dropped first, in case an
    earlier run left another schema), then emptied with their id sequences reset for every test."""
    from prayoga_server import db, models  # noqa: F401
    if url not in _TABLES_MADE:
        db.Base.metadata.drop_all(engine)
        db.Base.metadata.create_all(engine)
        _TABLES_MADE.add(url)
        return
    import sqlalchemy as sa
    names = ", ".join(f'"{t.name}"' for t in db.Base.metadata.sorted_tables)
    with engine.begin() as c:
        c.execute(sa.text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Settings for one test; returns a function to change settings (re-reads them)."""
    from prayoga_server import config, db, storage
    base = {
        "PRAYOGA_ENV": "dev", "PRAYOGA_AUTH_MODE": "dev", "PRAYOGA_SECRET_KEY": "test-secret-that-is-at-least-32-bytes-long",
        "PRAYOGA_DATABASE_URL": os.environ.get("PRAYOGA_TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'prayoga.db'}",
        "PRAYOGA_STORAGE_BACKEND": "local", "PRAYOGA_STORAGE_DIR": str(tmp_path / "storage"),
        "PRAYOGA_WORK_DIR": str(tmp_path / "work"), "PRAYOGA_PUBLIC_URL": "http://testserver",
        "PRAYOGA_BOOTSTRAP_ADMINS": '["admin@example.org"]', "PRAYOGA_REQUIRE_APPROVAL": "false",
        "PRAYOGA_PARAM_SETS_DIR": str(tmp_path / "param-sets"),
    }
    for k in list(os.environ):
        if k.startswith("PRAYOGA_") and k != "PRAYOGA_TEST_DATABASE_URL":
            monkeypatch.delenv(k, raising=False)

    first = [True]

    def apply(**overrides):
        """The settings with ``overrides``. Only the first call (the fixture's own) empties a shared test database:
        a test that changes a setting later (env(PRAYOGA_IMPORT_DIR=...)) keeps its users, plans and projects, as it
        does with SQLite (on PostgreSQL in CI a second drop_all made the users new Base-plan accounts mid-test)."""
        for k, v in {**base, **overrides}.items():
            monkeypatch.setenv(k, v)
        config.get_settings.cache_clear()
        storage.set_storage(None)
        from prayoga_server import paramsets
        paramsets.reset_cache()
        s = config.get_settings()
        db.configure(s.database_url)
        if first[0] and not s.database_url.startswith("sqlite"):   # a shared test database (PostgreSQL): empty
            _empty_database(db.engine(), s.database_url)
        first[0] = False
        return s

    apply()
    yield apply
    config.get_settings.cache_clear()
    storage.set_storage(None)


@pytest.fixture
def app(env):
    from prayoga_server.api import jobs as jobs_api
    from prayoga_server.jobs import execute_job
    from prayoga_server.main import create_app
    jobs_api.set_dispatcher(lambda job: execute_job(job.id))        # run jobs inline, in the request
    yield create_app()
    jobs_api.set_dispatcher(None)


@pytest.fixture
def client(app):
    from fastapi.testclient import TestClient
    with TestClient(app) as c:
        yield c


@pytest.fixture
def login(client):
    """login(email, admin=False) -> headers with a dev bearer token."""
    def _login(email="alice@example.org", name="", admin=False):
        r = client.post("/api/auth/dev-login", json={"email": email, "name": name, "admin": admin})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}
    return _login


@pytest.fixture
def alice(login):
    return login("alice@example.org", "Alice")


@pytest.fixture
def admin(login):
    return login("admin@example.org", "Admin")


def one_group(client, admin_headers, name="IIT Bombay") -> str:
    """Groups (G3): the site's group (roles - Teacher, Study coordinator - live in a group; with one group on the site
    an admin gives them there without naming it). Returns its id; made once."""
    for g in client.get("/api/admin/groups", headers=admin_headers).json():
        if g["name"] == name:
            return g["id"]
    r = client.post("/api/admin/groups", headers=admin_headers, json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def upload(client, headers, project_id, name="data.bin", data=b"x" * 1000, declared=None):
    """Full upload through the API (local storage); returns the completed file JSON (or the failing response)."""
    r = client.post(f"/api/projects/{project_id}/files", headers=headers,
                    json={"name": name, "size": declared or len(data)})
    if r.status_code != 201:
        return r
    link = r.json()["upload"]
    assert link["method"] == "PUT"
    url = link["url"].replace("http://testserver", "")
    put = client.put(url, content=data, headers=link["headers"])
    if put.status_code != 200:
        return put
    return client.post(f"/api/files/{r.json()['file']['id']}/complete", headers=headers)


def remade_figures(client, headers, job_id, login=None) -> list:
    """"Make figures" on a run from before the figures: the run's figures zip is taken off its result (as an old run
    has none), the button is offered (figures_possible), the figures are made again from the stored results and must
    have the same names, with the run in the footer; again: 422; another user: 404. Returns the names."""
    import io
    import zipfile
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job

    def names(fid):
        z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{fid}/download", headers=headers).content))
        return sorted(z.namelist()), z
    before = client.get(f"/api/jobs/{job_id}", headers=headers).json()
    assert before["result"]["figures_file"] and not before["figures_possible"]
    old, _ = names(before["result"]["figures_file"])
    with session_factory()() as s:
        j = s.get(Job, job_id)
        res = dict(j.result)
        res.pop("figures_file")
        if isinstance(res.get("files"), dict):
            res["files"] = {k: v for k, v in res["files"].items() if k != "figures_zip"}
        j.result = res
        s.commit()
    assert client.get(f"/api/jobs/{job_id}", headers=headers).json()["figures_possible"] is True
    if login is not None:
        assert client.post(f"/api/jobs/{job_id}/figures", headers=login("eve@example.org", "Eve")).status_code == 404
    r = client.post(f"/api/jobs/{job_id}/figures", headers=headers)
    assert r.status_code == 200, r.text
    after = r.json()
    assert after["result"]["figures_file"] and after["figures_possible"] is False
    new, z = names(after["result"]["figures_file"])
    assert new == old, (old, new)
    svg = z.read(next(n for n in new if n.endswith(".svg"))).decode()
    assert f"run {job_id[:12]}" in svg
    assert client.post(f"/api/jobs/{job_id}/figures", headers=headers).status_code == 422
    return new
