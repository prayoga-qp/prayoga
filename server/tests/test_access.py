# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Collaboration C1a: the access layer (prayoga_server.access) and migration 0007.

The rules on their own, with members written straight into the database (adding members through the API is C2):
owner / editor / viewer / not a member / admin (PRAYOGA_ADMIN_CAN_VIEW_PROJECTS on and off) x every action, for the
project, its files and its jobs; the editor's own jobs and files; files and jobs without a project; the list of
visible projects; the admin's views in the audit log; the worker rule. Then migration 0007 on a database made by
0001-0006: one owner row per project, settings_version 1, and back down to 0006 without losing anything."""
import os
import subprocess
import sys

import pytest
from fastapi import HTTPException

SERVER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def world(client, login):
    """Alice owns a project with an input, a result and a job; Bob is its editor, Carol its viewer, Dave a stranger,
    the admin no member. Bob has an input and a job of his own in it."""
    from prayoga_server import access as A
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job, ProjectMember, StoredFile, User
    hs = {n: login(f"{n}@example.org", n.title()) for n in ("alice", "bob", "carol", "dave")}
    hs["admin"] = login("admin@example.org", "Admin")
    for h in hs.values():                                 # the accounts exist from their first request
        assert client.get("/api/me", headers=h).status_code == 200
    with session_factory()() as s:
        u = {n: s.query(User).filter_by(email=f"{n}@example.org").one() for n in hs}
        p = A.new_project(s, u["alice"], product="properties", name="shared")
        s.add_all([ProjectMember(project_id=p.id, user_id=u["bob"].id, role="editor", added_by=u["alice"].id),
                   ProjectMember(project_id=p.id, user_id=u["carol"].id, role="viewer", added_by=u["alice"].id)])
        files = {}
        for name, owner, kind in (("a_in", "alice", "input"), ("a_res", "alice", "result"), ("b_in", "bob", "input")):
            f = StoredFile(owner_id=u[owner].id, project_id=p.id, kind=kind, name=name, key=f"k/{name}", size=1,
                           content_type="text/plain", status="ready")
            s.add(f)
            s.flush()
            files[name] = f.id
        jobs = {}
        for name, owner in (("a_job", "alice"), ("b_job", "bob")):
            j = Job(owner_id=u[owner].id, project_id=p.id, kind="demo.job", product="demo", params={},
                    status="succeeded")
            s.add(j)
            s.flush()
            jobs[name] = j.id
        lone = StoredFile(owner_id=u["dave"].id, project_id=None, kind="input", name="lone", key="k/lone", size=1,
                          content_type="text/plain", status="ready")
        s.add(lone)
        s.commit()
        return {"p": p.id, "files": files, "jobs": jobs, "lone": lone.id, "ids": {n: x.id for n, x in u.items()}}


def _may(fn, who, *args):
    from prayoga_server.db import session_factory
    from prayoga_server.models import User
    with session_factory()() as s:
        user = s.query(User).filter_by(email=f"{who}@example.org").one()
        try:
            fn(s, user, *args)
            return 200
        except HTTPException as exc:
            return exc.status_code


EXPECTED = {   # action -> who may (the project, an owner's file, an owner's job)
    "view": {"alice", "bob", "carol", "admin"}, "download": {"alice", "bob", "carol", "admin"},
    "export": {"alice", "bob", "carol", "admin"}, "upload": {"alice", "bob"}, "edit_settings": {"alice", "bob"},
    "run": {"alice", "bob"}, "cancel": {"alice"}, "delete_input": {"alice"}, "delete_result": {"alice"},
    "rename": {"alice"}, "delete_project": {"alice"}, "manage_members": {"alice"}, "read_secrets": {"alice"},
}


def test_every_action_is_in_the_matrix():
    from prayoga_server import access as A
    assert set(EXPECTED) == set(A.ACTIONS) and A.ADMIN_ACTIONS <= set(A.ACTIONS) and A.OWN_ACTIONS <= set(A.ACTIONS)


@pytest.mark.parametrize("admin_view", [True, False])
def test_roles_times_actions(world, env, admin_view):
    from prayoga_server import access as A
    env(PRAYOGA_ADMIN_CAN_VIEW_PROJECTS=str(admin_view).lower())
    for action, may in EXPECTED.items():
        may = may if admin_view else may - {"admin"}
        for who in ("alice", "bob", "carol", "dave", "admin"):
            want = 200 if who in may else (403 if who in ("bob", "carol") else 404)
            got = (_may(A.project_for, who, world["p"], action), _may(A.file_for, who, world["files"]["a_res"], action),
                   _may(A.job_for, who, world["jobs"]["a_job"], action))
            assert got == (want, want, want), (action, who, got)


def test_editor_own_actions(world):
    from prayoga_server import access as A
    for action in ("cancel", "delete_input", "delete_result"):
        assert _may(A.job_for, "bob", world["jobs"]["b_job"], action) == 200
        assert _may(A.file_for, "bob", world["files"]["b_in"], action) == 200
        assert _may(A.job_for, "bob", world["jobs"]["a_job"], action) == 403          # not his
        assert _may(A.file_for, "carol", world["files"]["b_in"], action) == 403        # a viewer: never
    assert _may(A.file_for, "bob", world["files"]["b_in"], "rename") == 403            # owner-only actions stay so


def test_files_and_jobs_without_a_project(world):
    from prayoga_server import access as A
    assert _may(A.file_for, "dave", world["lone"], "delete_input") == 200
    assert _may(A.file_for, "alice", world["lone"], "view") == 404
    assert _may(A.file_for, "admin", world["lone"], "view") == 200
    assert _may(A.file_for, "admin", world["lone"], "delete_input") == 404
    assert _may(A.file_for, "dave", "nope", "view") == 404 and _may(A.project_for, "alice", None, "view") == 404


def test_visible_projects_and_admin_views_are_logged(world, client):
    from prayoga_server import access as A
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog, User
    with session_factory()() as s:
        names = {}
        for who in ("alice", "bob", "carol", "dave", "admin"):
            u = s.query(User).filter_by(email=f"{who}@example.org").one()
            names[who] = [p.id for p in A.visible_projects(s, u).all()]
        assert names == {"alice": [world["p"]], "bob": [world["p"]], "carol": [world["p"]], "dave": [], "admin": []}
        before = s.query(AuditLog).filter_by(action="admin.view").count()
    assert _may(A.project_for, "admin", world["p"], "view") == 200
    assert _may(A.project_for, "alice", world["p"], "view") == 200                     # an owner's view: not logged
    with session_factory()() as s:
        rows = s.query(AuditLog).filter_by(action="admin.view").all()
        assert len(rows) == before + 1 and rows[-1].target == f"project:{world['p']}"
        assert rows[-1].detail == {"need": "view"} and rows[-1].actor_id == world["ids"]["admin"]


def test_new_project_has_its_owner_row(world):
    from prayoga_server.db import session_factory
    from prayoga_server.models import Project, ProjectMember
    with session_factory()() as s:
        rows = s.query(ProjectMember).filter_by(project_id=world["p"]).order_by(ProjectMember.id).all()
        assert [(r.user_id, r.role) for r in rows] == [(world["ids"]["alice"], "owner"), (world["ids"]["bob"], "editor"),
                                                       (world["ids"]["carol"], "viewer")]
        assert s.get(Project, world["p"]).settings_version == 1


def test_workers_read_what_the_starter_may_view(world):
    from prayoga_server import access as A
    from prayoga_server.db import session_factory
    from prayoga_server.models import StoredFile
    ids = world["ids"]
    with session_factory()() as s:
        f = s.get(StoredFile, world["files"]["a_in"])
        assert A.job_may_read(s, ids["alice"], f) and A.job_may_read(s, ids["bob"], f) and A.job_may_read(s, ids["carol"], f)
        assert not A.job_may_read(s, ids["dave"], f) and not A.job_may_read(s, ids["admin"], f)
        lone = s.get(StoredFile, world["lone"])
        assert A.job_may_read(s, ids["dave"], lone) and not A.job_may_read(s, ids["alice"], lone)
        f.status = "pending"
        assert not A.job_may_read(s, ids["alice"], f)


def test_migration_0007_up_and_down(tmp_path):
    """0001-0006, then a user and two projects as before 0007; upgrade: owner rows and settings_version; downgrade
    to 0006: the table and the column go, the projects stay."""
    import sqlalchemy as sa
    url = f"sqlite:///{tmp_path / 'm.db'}"
    envs = {**{k: v for k, v in os.environ.items() if not k.startswith("PRAYOGA_")}, "PRAYOGA_DATABASE_URL": url}

    def alembic(*args):
        r = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=SERVER, env=envs, capture_output=True,
                           text=True)
        assert r.returncode == 0, r.stderr[-3000:]
    alembic("upgrade", "0006")
    eng = sa.create_engine(url)
    with eng.begin() as c:
        plan = c.execute(sa.text("SELECT id FROM plans ORDER BY id")).scalar()
        if plan is None:
            c.execute(sa.text("INSERT INTO plans (id, key, name, description, limits, created_at, updated_at) "
                              "VALUES (1, 'base', 'Base', '', '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
            plan = 1
        c.execute(sa.text("INSERT INTO users (id, sub, email, name, role, status, plan_id, overrides, \"group\", "
                          "organization, country, created_at) VALUES (1, 's1', 'a@example.org', 'A', 'user', 'active', "
                          f"{plan}, '{{}}', '', '', '', CURRENT_TIMESTAMP)"))
        for pid in ("p1", "p2"):
            c.execute(sa.text("INSERT INTO projects (id, owner_id, product, name, settings, created_at, updated_at) "
                              f"VALUES ('{pid}', 1, 'dft', '{pid}', '{{}}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
    alembic("upgrade", "head")
    with eng.begin() as c:
        rows = c.execute(sa.text("SELECT project_id, user_id, role, added_by FROM project_members ORDER BY project_id"))
        assert [tuple(r) for r in rows] == [("p1", 1, "owner", 1), ("p2", 1, "owner", 1)]
        assert [r[0] for r in c.execute(sa.text("SELECT settings_version FROM projects"))] == [1, 1]
    alembic("downgrade", "0006")
    insp = sa.inspect(sa.create_engine(url))
    assert "project_members" not in insp.get_table_names()
    assert "settings_version" not in {c["name"] for c in insp.get_columns("projects")}
    with sa.create_engine(url).begin() as c:
        assert c.execute(sa.text("SELECT count(*) FROM projects")).scalar() == 2
