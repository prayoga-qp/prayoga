# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Classes A6: Admin -> Classes (every class with its counts, the storage its deletion frees, created / closed, last
activity; search; "closed more than N months ago"), closed_at kept on closing and reopening, and filled by migration
0013 from the audit log; Advanced resources per class (the students' copies get the Advanced plan's per-job resources,
snapshots do not)."""
import datetime

import sqlalchemy as sa

from conftest import upload
from test_classes_api import _course, school  # noqa: F401  (fixture)
from test_upgrade_check import _run


def test_admin_classes_tab(client, school):  # noqa: F811
    from prayoga_server.db import session_factory
    from prayoga_server.models import SchoolClass
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    copy = client.post(f"/api/assignments/{a['id']}/start", headers=hs["sam"]).json()["id"]
    upload(client, hs["sam"], copy, name="notes.txt", data=b"x" * 500)
    snap = client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={"note": ""}).json()
    assert client.get("/api/admin/classes", headers=hs["tina"]).status_code == 403
    rows = client.get("/api/admin/classes", headers=hs["admin"]).json()
    r = next(x for x in rows if x["id"] == k["id"])
    files = client.get(f"/api/projects/{snap['project_id']}", headers=hs["tina"]).json()["files"]
    assert (r["teacher"], r["students"], r["assignments"], r["submissions"]) == ("Tina", 2, 1, 1)
    assert r["storage_bytes"] == sum(f["size"] for f in files) > 500 and r["closed_at"] is None
    assert r["last_activity"] >= r["created_at"]
    assert client.get("/api/admin/classes?q=nanoELEC", headers=hs["admin"]).json()[0]["id"] == k["id"]
    assert client.get("/api/admin/classes?q=zzz", headers=hs["admin"]).json() == []
    # closing sets closed_at, reopening clears it; "closed more than N months ago"
    client.patch(f"/api/classes/{k['id']}", headers=hs["tina"], json={"status": "closed"})
    r = client.get("/api/admin/classes?status=closed", headers=hs["admin"]).json()[0]
    assert r["closed_at"] is not None
    assert client.get("/api/admin/classes?closed_months=6", headers=hs["admin"]).json() == []
    with session_factory()() as s:
        long_ago = datetime.datetime.now(datetime.UTC).replace(tzinfo=None) - datetime.timedelta(days=200)
        s.get(SchoolClass, k["id"]).closed_at = long_ago
        s.commit()
    assert [x["id"] for x in client.get("/api/admin/classes?closed_months=6", headers=hs["admin"]).json()] == [k["id"]]
    client.patch(f"/api/classes/{k['id']}", headers=hs["tina"], json={"status": "open"})
    assert client.get("/api/admin/classes", headers=hs["admin"]).json()[0]["closed_at"] is None


def test_advanced_resources_per_class(client, school):  # noqa: F811
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    copy = client.post(f"/api/assignments/{a['id']}/start", headers=hs["sam"]).json()["id"]
    assert not client.get(f"/api/projects/{copy}", headers=hs["sam"]).json().get("advanced_resources")
    assert client.patch(f"/api/admin/classes/{k['id']}", headers=hs["tina"], json={"advanced": True}).status_code == 403
    r = client.patch(f"/api/admin/classes/{k['id']}", headers=hs["admin"], json={"advanced": True})
    assert r.status_code == 200 and r.json()["advanced"] is True
    got = client.get(f"/api/projects/{copy}", headers=hs["sam"]).json()
    assert got["advanced_resources"] is True and "limits" in got
    assert client.get(f"/api/classes/{k['id']}", headers=hs["sam"]).json()["advanced"] is True
    snap = client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={"note": ""}).json()
    assert not client.get(f"/api/projects/{snap['project_id']}", headers=hs["tina"]).json().get("advanced_resources")
    assert client.get("/api/me/notifications", headers=hs["tina"]).json()[0]["link"] == f"/classes/{k['id']}"
    with session_factory()() as s:
        assert s.query(AuditLog).filter(AuditLog.action == "admin.class_updated").count() == 1


def test_migration_0013_fills_closed_at_from_the_audit_log(tmp_path):
    url = f"sqlite:///{tmp_path / 'c.db'}"
    assert _run(url, "-m", "alembic", "upgrade", "0012").returncode == 0
    eng = sa.create_engine(url)
    with eng.begin() as c:
        x = c.execute
        x(sa.text("INSERT INTO plans (id, key, name, description, limits, created_at, updated_at) "
                  "VALUES (1, 'base', 'Base', '', '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
        x(sa.text("INSERT INTO users (id, sub, email, name, role, status, plan_id, overrides, \"group\", organization, "
                  "country, created_at) VALUES (1, 's', 't@example.org', 'T', 'user', 'active', 1, '{}', '', '', '', "
                  "CURRENT_TIMESTAMP)"))
        for cid, status in (("k1", "closed"), ("k2", "closed"), ("k3", "open")):
            x(sa.text("INSERT INTO classes (id, owner_id, title, term, status, advanced, created_at, updated_at) "
                      "VALUES (:i, 1, :i, '', :s, false, '2026-01-01 00:00:00', '2026-06-01 00:00:00')"),
              {"i": cid, "s": status})
        for at, status in (("2026-03-01 10:00:00", "closed"), ("2026-03-05 10:00:00", "open"),
                           ("2026-04-01 10:00:00", "closed"), ("2026-04-02 10:00:00", "open")):
            x(sa.text("INSERT INTO audit_log (at, actor_id, action, target, detail) VALUES "
                      "(:a, 1, 'class.updated', 'k1', :d)"), {"a": at, "d": f'{{"status": "{status}"}}'})
        x(sa.text("INSERT INTO audit_log (at, actor_id, action, target, detail) VALUES "
                  "('2026-05-01 10:00:00', 1, 'class.updated', 'k1', '{\"status\": \"closed\"}')"))
    assert _run(url, "-m", "alembic", "upgrade", "0013").returncode == 0
    with eng.connect() as c:
        got = dict(c.execute(sa.text("SELECT id, closed_at FROM classes")).all())
    assert str(got["k1"]).startswith("2026-05-01 10:00") and str(got["k2"]).startswith("2026-06-01")
    assert got["k3"] is None
    assert _run(url, "-m", "alembic", "downgrade", "0012").returncode == 0
    eng.dispose()
