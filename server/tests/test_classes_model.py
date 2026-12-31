# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Classes A1: the rules (prayoga_server.classes), the Teacher permission, the projects' rules for snapshots and
assignment copies (access.project_rule), projects.example_id, join codes, and migration 0010 up and down.

Members are written straight into the database (the API comes in A3): teacher / TA / active student / student whose
request waits / removed student / a student of another class / nobody / admin (PRAYOGA_ADMIN_CAN_VIEW_PROJECTS on
and off) x every class action, and the same for an open and a draft assignment."""
import datetime
import json
import os
import subprocess
import sys

import pytest

SERVER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PEOPLE = ("tina", "tom", "sam", "rita", "rob", "olga", "dave")
# teacher, TA, student, request waiting, removed student, a student of another class, nobody


@pytest.fixture
def course(client, login):
    from prayoga_server import access as P
    from prayoga_server import classes as C
    from prayoga_server.db import session_factory
    from prayoga_server.models import Assignment, ClassMember, User
    hs = {n: login(f"{n}@example.org", n.title()) for n in PEOPLE}
    hs["admin"] = login("admin@example.org", "Admin")
    for h in hs.values():
        assert client.get("/api/me", headers=h).status_code == 200
    with session_factory()() as s:
        u = {n: s.query(User).filter_by(email=f"{n}@example.org").one() for n in hs}
        from prayoga_server.models import Group, GroupMember
        g = Group(name="IIT Bombay", email_domains=[], allowed_examples=[])
        s.add(g)
        s.flush()
        s.add_all([GroupMember(group_id=g.id, user_id=u[n].id, is_teacher=True) for n in ("tina", "dave")])
        k = C.new_class(s, u["tina"], title="Nanoelectronics", term="Spring 2027", status="open")
        other = C.new_class(s, u["dave"], title="Another course", status="open")
        tpl = P.new_project(s, u["tina"], product="skfitter", name="Graphene template")
        s.add_all([
            ClassMember(class_id=k.id, user_id=u["tom"].id, role="ta", status="active", decided_by=u["tina"].id),
            ClassMember(class_id=k.id, user_id=u["sam"].id, role="student", status="active", decided_by=u["tom"].id),
            ClassMember(class_id=k.id, user_id=u["rita"].id, role="student", status="requested", message="hi"),
            ClassMember(class_id=k.id, user_id=u["rob"].id, role="student", status="removed",
                        removed_by=u["tina"].id, removed_at=datetime.datetime(2026, 12, 12)),
            ClassMember(class_id=other.id, user_id=u["olga"].id, role="student", status="active")])
        a_open = Assignment(class_id=k.id, title="Bands of graphene", template_project_id=tpl.id, status="open")
        a_draft = Assignment(class_id=k.id, title="Next week", template_project_id=tpl.id, status="draft")
        s.add_all([a_open, a_draft])
        s.commit()
        return {"k": k.id, "other": other.id, "code": k.join_code, "open": a_open.id, "draft": a_draft.id}


def _who(s, who):
    from prayoga_server.models import User
    return s.query(User).filter_by(email=f"{who}@example.org").one()


def _may(who, fn, obj_id, action):
    from fastapi import HTTPException
    from prayoga_server.db import session_factory
    with session_factory()() as s:
        try:
            fn(s, _who(s, who), obj_id, action)
            return 200
        except HTTPException as exc:
            return exc.status_code


EXPECTED = {
    "view": {"tina", "tom", "sam"}, "view_roster": {"tina", "tom"}, "export": {"tina", "tom"},
    "approve_joins": {"tina", "tom"}, "edit": {"tina"}, "manage_tas": {"tina"}, "remove_student": {"tina"},
    "delete_submissions": {"tina"}, "grant": {"tina"}, "manage_assignments": {"tina"}, "delete": {"tina"},
    "start": {"sam"}, "submit": {"sam"},
}


def test_every_action_is_in_the_matrix():
    from prayoga_server import classes as C
    assert set(EXPECTED) == set(C.ACTIONS)
    assert C.ADMIN_VIEW_ACTIONS <= set(C.ACTIONS) and C.ADMIN_POWERS <= set(C.ACTIONS)


@pytest.mark.parametrize("admin_view", [True, False])
def test_roles_times_actions(course, env, admin_view):
    from prayoga_server import classes as C
    env(PRAYOGA_ADMIN_CAN_VIEW_PROJECTS=str(admin_view).lower())
    admin_may = C.ADMIN_POWERS | (C.ADMIN_VIEW_ACTIONS if admin_view else set())
    for action, may in EXPECTED.items():
        for who in (*PEOPLE, "admin"):
            ok = who in may or (who == "admin" and action in admin_may)
            want = 200 if ok else (403 if who in ("tina", "tom", "sam") else 404)
            assert _may(who, C.class_for, course["k"], action) == want, ("class", action, who)
            assert _may(who, C.assignment_for, course["open"], action) == want, ("open assignment", action, who)
            draft = 404 if who == "sam" else want                   # a draft assignment: hidden from students
            assert _may(who, C.assignment_for, course["draft"], action) == draft, ("draft", action, who)
    assert _may("sam", C.class_for, "no-such-id", "view") == 404
    assert _may("sam", C.assignment_for, "no-such-id", "view") == 404


def test_a_draft_class_is_hidden_from_its_students_and_lists(course):
    from prayoga_server import classes as C
    from prayoga_server.db import session_factory
    from prayoga_server.models import SchoolClass
    with session_factory()() as s:
        lists = {w: sorted(k.title for k in C.visible_classes(s, _who(s, w)).all()) for w in PEOPLE}
    assert lists == {"tina": ["Nanoelectronics"], "tom": ["Nanoelectronics"], "sam": ["Nanoelectronics"],
                     "rita": [], "rob": [], "olga": ["Another course"], "dave": ["Another course"]}
    with session_factory()() as s:
        s.get(SchoolClass, course["k"]).status = "draft"
        s.commit()
    assert _may("sam", C.class_for, course["k"], "view") == 404
    assert _may("tom", C.class_for, course["k"], "view_roster") == 200
    with session_factory()() as s:
        assert C.visible_classes(s, _who(s, "sam")).count() == 0
        acc = C.my_access(s, _who(s, "rita"), s.get(SchoolClass, course["k"]))
        assert acc["my_role"] is None and acc["my_status"] == "requested" and not any(acc["can"].values())


def test_admin_views_are_logged_and_powers_need_no_setting(course, env):
    from prayoga_server import classes as C
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog
    env(PRAYOGA_ADMIN_CAN_VIEW_PROJECTS="false")
    assert _may("admin", C.class_for, course["k"], "view_roster") == 404
    assert _may("admin", C.class_for, course["k"], "grant") == 200 and _may("admin", C.class_for, course["k"], "delete") == 200
    env(PRAYOGA_ADMIN_CAN_VIEW_PROJECTS="true")
    assert _may("admin", C.class_for, course["k"], "view_roster") == 200
    with session_factory()() as s:
        assert s.query(AuditLog).filter_by(action="admin.view", target=f"class:{course['k']}").count() == 1


def test_join_codes(course):
    from prayoga_server import classes as C
    from prayoga_server.db import session_factory
    code = course["code"]
    assert len(code) == C.CODE_LENGTH and set(code) <= set(C.CODE_ALPHABET) and not set("01OIL") & set(C.CODE_ALPHABET)
    assert C.normal_code(f" {code[:4].lower()}-{code[4:]} ") == code
    with session_factory()() as s:
        assert len({C.new_join_code(s) for _ in range(200)}) == 200


def test_the_teacher_permission(client, login, admin):
    """Only an admin turns it on or off; the user is told; the audit log has it; /me shows it; only teachers make
    classes (classes.require_teacher)."""
    from fastapi import HTTPException
    from prayoga_server import classes as C
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog, Notification
    from conftest import one_group
    h = login("tina@example.org", "Tina")
    me = client.get("/api/me", headers=h).json()
    assert me["is_teacher"] is False
    assert client.patch(f"/api/admin/users/{me['id']}", headers=admin, json={"teacher": True}).status_code == 422
    gid = one_group(client, admin)                     # G3: the role lives in a group (the site's only one here)
    with session_factory()() as s:
        with pytest.raises(HTTPException) as exc:
            C.require_teacher(s, _who(s, "tina"))
        assert exc.value.status_code == 403
    assert client.patch(f"/api/admin/users/{me['id']}", headers=h, json={"teacher": True}).status_code == 403
    r = client.patch(f"/api/admin/users/{me['id']}", headers=admin, json={"teacher": True})
    assert r.status_code == 200 and r.json()["is_teacher"] is True
    assert client.get("/api/me", headers=h).json()["is_teacher"] is True
    client.patch(f"/api/admin/users/{me['id']}", headers=admin, json={"teacher": False})
    with session_factory()() as s:
        rows = [a.detail for a in s.query(AuditLog).filter_by(action="admin.user_updated", target=str(me["id"]))]
        assert rows == [{"teacher": True, "group": gid}, {"teacher": False}]
        titles = [n.title for n in s.query(Notification).filter_by(user_id=me["id"]).order_by(Notification.id)]
        assert titles[-2:] == ["You can now make classes", "Your Teacher permission was removed"]
        assert _who(s, "admin").is_teacher is False


def test_example_id_is_recorded_once_from_the_settings(client, login):
    """Open, Try and Continue write their record into the settings; the project's example_id follows it, and is
    never cleared (a later save without the key keeps it)."""
    from prayoga_server import access as P
    from prayoga_server.db import session_factory
    from prayoga_server.models import Project, example_of
    assert example_of({"example": "dft-si"}) == "dft-si"
    assert example_of({"continued_from": "materials-mos2"}) == "materials-mos2"
    assert example_of({"negf": {"from_example": {"id": "negf-armchair-ribbon", "try": "w6"}}}) == "negf-armchair-ribbon"
    assert example_of({"skfitter": {"files": {}}}) is None and example_of(None) is None
    client.get("/api/me", headers=login("tina@example.org", "Tina"))
    with session_factory()() as s:
        tina = _who(s, "tina")
        a = P.new_project(s, tina, product="dft", name="opened", settings={"example": "dft-si"})
        b = P.new_project(s, tina, product="negf", name="tried")
        c = P.new_project(s, tina, product="skfitter", name="own")
        s.flush()
        b.settings = {"negf": {"from_example": {"id": "negf-armchair-ribbon"}}}
        s.commit()
        ids = (a.id, b.id, c.id)
    with session_factory()() as s:
        a, b, c = (s.get(Project, i) for i in ids)
        assert (a.example_id, b.example_id, c.example_id) == ("dft-si", "negf-armchair-ribbon", None)
        a.settings = {"dft": {"seed": "si"}}                 # a save without the key
        s.commit()
        assert s.get(Project, ids[0]).example_id == "dft-si"


def test_snapshots_are_read_only_and_assignment_projects_are_not_shared(course):
    from prayoga_server import access as P
    from prayoga_server.db import session_factory
    from prayoga_server.models import Project
    with session_factory()() as s:
        sam = _who(s, "sam")
        copy = P.new_project(s, sam, product="skfitter", name="my copy", assignment_id=course["open"])
        snap = P.new_project(s, sam, product="skfitter", name="snapshot", assignment_id=course["open"],
                             frozen_at=datetime.datetime(2026, 12, 12, 10, 0))
        s.commit()
        ids = copy.id, snap.id
    with session_factory()() as s:
        sam = _who(s, "sam")
        copy, snap = (s.get(Project, i) for i in ids)
        for action in P.ACTIONS:
            for p, want in ((snap, action in P.FROZEN_ACTIONS), (copy, action != "manage_members")):
                try:
                    P.check_project(s, sam, p, action)
                    got = True
                except P.Denied as exc:
                    assert exc.status == 403
                    got = False
                assert got == want and P.my_access(s, sam, p)["can"][action] == want, (p.name, action)


def test_migration_0010_up_and_down(tmp_path):
    """0009 with a user, projects (an Open copy, a Try copy, a Continue copy, a copy known only from the audit log,
    an own project) and a file; 0010: the tables and columns, example_id filled, the new rows can be written; back to
    0009: they go, the projects, members and files stay."""
    import sqlalchemy as sa
    url = f"sqlite:///{tmp_path / 'm.db'}"
    envs = {**{k: v for k, v in os.environ.items() if not k.startswith("PRAYOGA_")}, "PRAYOGA_DATABASE_URL": url}

    def alembic(*args):
        r = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=SERVER, env=envs, capture_output=True,
                           text=True)
        assert r.returncode == 0, r.stderr[-3000:]
    alembic("upgrade", "0009")
    eng = sa.create_engine(url)
    projects = {"p_open": {"example": "dft-si"}, "p_try": {"wannier": {"from_example": {"id": "wannier-fe"}}},
                "p_cont": {"continued_from": "materials-mos2", "properties": {}}, "p_audit": {"skfitter": {}},
                "p_own": {"skfitter": {"files": {}}}}
    with eng.begin() as c:
        plan = c.execute(sa.text("SELECT id FROM plans ORDER BY id")).scalar()
        if plan is None:
            c.execute(sa.text("INSERT INTO plans (id, key, name, description, limits, created_at, updated_at) "
                              "VALUES (1, 'base', 'Base', '', '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
            plan = 1
        c.execute(sa.text("INSERT INTO users (id, sub, email, name, role, status, plan_id, overrides, \"group\", "
                          "organization, country, created_at) VALUES (1, 's1', 'a@example.org', 'A', 'user', 'active', "
                          f"{plan}, '{{}}', '', '', '', CURRENT_TIMESTAMP)"))
        for pid, st in projects.items():
            c.execute(sa.text("INSERT INTO projects (id, owner_id, product, name, settings, settings_version, "
                              "created_at, updated_at) VALUES (:id, 1, 'dft', :id, :st, 1, CURRENT_TIMESTAMP, "
                              "CURRENT_TIMESTAMP)"), {"id": pid, "st": json.dumps(st)})
            c.execute(sa.text("INSERT INTO project_members (project_id, user_id, role, added_by, created_at, status) "
                              "VALUES (:id, 1, 'owner', 1, CURRENT_TIMESTAMP, 'active')"), {"id": pid})
        c.execute(sa.text("INSERT INTO audit_log (at, actor_id, action, target, detail) VALUES (CURRENT_TIMESTAMP, 1, "
                          "'example.opened', 'p_audit', :d)"), {"d": json.dumps({"example": "skfitter-graphene"})})
        c.execute(sa.text("INSERT INTO audit_log (at, actor_id, action, target, detail) VALUES (CURRENT_TIMESTAMP, 1, "
                          "'example.opened', 'gone', :d)"), {"d": json.dumps({"example": "x"})})
        c.execute(sa.text("INSERT INTO files (id, owner_id, project_id, kind, name, key, size, content_type, status, "
                          "created_at) VALUES ('f1', 1, 'p_open', 'input', 'x', 'k/x', 1, 'text/plain', 'ready', "
                          "CURRENT_TIMESTAMP)"))
    alembic("upgrade", "0010")
    insp = sa.inspect(sa.create_engine(url))
    tables = {"classes", "class_members", "assignments", "assignment_copies", "submissions", "example_grants"}
    assert tables <= set(insp.get_table_names())
    assert {"assignment_id", "frozen_at", "example_id"} <= {c["name"] for c in insp.get_columns("projects")}
    assert "is_teacher" in {c["name"] for c in insp.get_columns("users")}
    with eng.begin() as c:
        got = dict(c.execute(sa.text("SELECT id, example_id FROM projects")).all())
        assert got == {"p_open": "dft-si", "p_try": "wannier-fe", "p_cont": "materials-mos2",
                       "p_audit": "skfitter-graphene", "p_own": None}
        assert c.execute(sa.text("SELECT is_teacher FROM users")).scalar() == 0
        c.execute(sa.text("INSERT INTO classes (id, owner_id, title, join_code, created_at, updated_at) "
                          "VALUES ('k1', 1, 'T', 'ABCDEFGH', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
        assert c.execute(sa.text("SELECT status, term, advanced FROM classes")).one() == ("draft", "", 0)
        c.execute(sa.text("INSERT INTO class_members (class_id, user_id, role, requested_at) "
                          "VALUES ('k1', 1, 'teacher', CURRENT_TIMESTAMP)"))
        c.execute(sa.text("INSERT INTO assignments (id, class_id, template_project_id, title, created_at, updated_at) "
                          "VALUES ('a1', 'k1', 'p_own', 'A', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
        c.execute(sa.text("INSERT INTO assignment_copies (assignment_id, student_id, project_id, started_at) "
                          "VALUES ('a1', 1, 'p_own', CURRENT_TIMESTAMP)"))
        c.execute(sa.text("INSERT INTO submissions (assignment_id, student_id, project_id, submitted_at) "
                          "VALUES ('a1', 1, 'p_own', CURRENT_TIMESTAMP)"))
        c.execute(sa.text("INSERT INTO example_grants (user_id, example_id, reason, class_id, granted_at) "
                          "VALUES (1, 'dft-si', 'research', 'k1', CURRENT_TIMESTAMP)"))
        with pytest.raises(sa.exc.IntegrityError):
            with c.begin_nested():
                c.execute(sa.text("INSERT INTO classes (id, owner_id, title, join_code, created_at, updated_at) "
                                  "VALUES ('k2', 1, 'U', 'ABCDEFGH', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
    alembic("downgrade", "0009")
    insp = sa.inspect(sa.create_engine(url))
    assert not tables & set(insp.get_table_names())
    assert not {"assignment_id", "frozen_at", "example_id"} & {c["name"] for c in insp.get_columns("projects")}
    assert "is_teacher" not in {c["name"] for c in insp.get_columns("users")}
    with sa.create_engine(url).begin() as c:
        assert c.execute(sa.text("SELECT count(*) FROM projects")).scalar() == 5
        assert c.execute(sa.text("SELECT count(*) FROM project_members")).scalar() == 5
        assert c.execute(sa.text("SELECT count(*) FROM files")).scalar() == 1
