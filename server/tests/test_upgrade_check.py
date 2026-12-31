# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Collaboration C7: the v1.1 upgrade check (prayoga_server.upgrade_check) on a database made by migrations 0001-0006
with data as before the upgrade: snapshot at 0006, upgrade to head, compare - nobody reaches more or less; a member row
given by hand afterwards (someone who should not see a project) is reported; storage over the plan under the new rule
is a warning; a snapshot at 0009 of a site with shares, compared after the upgrade to 0010+, is clean (the snapshot
counts membership reach from 0007 on). SQLite always; PostgreSQL too when PRAYOGA_TEST_MIGRATION_URL names an empty
scratch database (it is emptied: never a real one)."""
import json
import os
import subprocess
import sys

import pytest
import sqlalchemy as sa

SERVER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PG_URL = os.environ.get("PRAYOGA_TEST_MIGRATION_URL", "")
# PostgreSQL is always collected and skipped, with the reason, when no scratch database is named
URLS = ["sqlite", pytest.param(PG_URL or "postgresql", id="postgresql", marks=pytest.mark.skipif(
    not PG_URL, reason="PostgreSQL: set PRAYOGA_TEST_MIGRATION_URL to an empty scratch database to run it"))]


def _run(url, *args, work=None):
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("PRAYOGA_")}, "PRAYOGA_DATABASE_URL": url,
           **({"PRAYOGA_WORK_DIR": work} if work else {})}
    return subprocess.run([sys.executable, *args], cwd=SERVER, env=env, capture_output=True, text=True)


@pytest.mark.parametrize("which", URLS)
def test_snapshot_upgrade_compare(tmp_path, which):
    url = f"sqlite:///{tmp_path / 'u.db'}" if which == "sqlite" else which
    eng = sa.create_engine(url)
    if which != "sqlite":                                  # a scratch PostgreSQL database: start empty
        with eng.begin() as c:
            c.execute(sa.text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    r = _run(url, "-m", "alembic", "upgrade", "0006")
    assert r.returncode == 0, r.stderr[-3000:]
    with eng.begin() as c:
        x = c.execute
        x(sa.text("INSERT INTO plans (id, key, name, description, limits, created_at, updated_at) "
                  "VALUES (1, 'base', 'Base', '', :l, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"),
          {"l": json.dumps({"storage.max_total_mb": 1})})
        for uid in (1, 2, 3):
            x(sa.text("INSERT INTO users (id, sub, email, name, role, status, plan_id, overrides, \"group\", organization, "
                      "country, created_at) VALUES (:i, :s, :e, :n, 'user', 'active', 1, '{}', '', '', '', "
                      "CURRENT_TIMESTAMP)"), {"i": uid, "s": f"s{uid}", "e": f"u{uid}@example.org", "n": f"U{uid}"})
        for pid, uid in (("p1", 1), ("p2", 1), ("p3", 2)):
            x(sa.text("INSERT INTO projects (id, owner_id, product, name, settings, created_at, updated_at) VALUES "
                      "(:p, :u, 'dft', :p, '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"), {"p": pid, "u": uid})
        for fid, uid, pid, size in (("f1", 1, "p1", 2_000_000), ("f2", 2, "p3", 10), ("f3", 3, None, 10)):
            x(sa.text("INSERT INTO files (id, owner_id, project_id, kind, name, key, size, content_type, status, "
                      "created_at) VALUES (:f, :u, :p, 'input', :f, :f, :s, 'x', 'ready', CURRENT_TIMESTAMP)"),
              {"f": fid, "u": uid, "p": pid, "s": size})
        for jid, uid, pid in (("j1", 1, "p1"), ("j2", 2, None)):
            x(sa.text("INSERT INTO jobs (id, owner_id, project_id, product, kind, params, status, progress, message, "
                      "queue, time_limit_s, cpu_seconds, cancel_requested, created_at, worker, error, log) VALUES (:j, :u, :p, "
                      "'dft', 'dft.qe', '{}', 'succeeded', 1, '', 'normal', 60, 0, false, CURRENT_TIMESTAMP, '', '', '')"),
              {"j": jid, "u": uid, "p": pid})
    snap = str(tmp_path / "before.json")
    r = _run(url, "-m", "prayoga_server.upgrade_check", "snapshot", "--file", snap)
    assert r.returncode == 0, r.stderr[-3000:]
    assert "snapshot at alembic 0006: 3 users, 3 projects, 3 files, 2 jobs" in r.stdout and "jobs without project: 1" in r.stdout
    before = json.load(open(snap))["reach"]
    assert before["1"] == {"projects": ["p1", "p2"], "files": ["f1"], "jobs": ["j1"]}
    assert before["2"] == {"projects": ["p3"], "files": ["f2"], "jobs": ["j2"]} and before["3"]["files"] == ["f3"]
    assert _run(url, "-m", "alembic", "upgrade", "head").returncode == 0
    r = _run(url, "-m", "prayoga_server.upgrade_check", "compare", "--file", snap)
    assert r.returncode == 0, r.stdout + r.stderr[-3000:]
    versions = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "alembic", "versions")
    head = max(f[:4] for f in os.listdir(versions) if f[:4].isdigit())       # the newest migration
    assert f"alembic 0006 -> {head}" in r.stdout and "OK: everyone reaches what they reached before." in r.stdout
    assert "user 1: storage 1.9 MB under the new rule, the plan allows 1 MB" in r.stdout
    # someone given a project by hand (as a broken migration might): reported, exit status 1
    with eng.begin() as c:
        c.execute(sa.text("INSERT INTO project_members (project_id, user_id, role, status, created_at) "
                          "VALUES ('p1', 3, 'viewer', 'active', CURRENT_TIMESTAMP)"))
        c.execute(sa.text("DELETE FROM project_members WHERE project_id = 'p3'"))
    r = _run(url, "-m", "prayoga_server.upgrade_check", "compare", "--file", snap)
    assert r.returncode == 1
    assert "user 3 now reaches 1 projects they did not before" in r.stdout and "user 3 now reaches 1 files" in r.stdout
    assert "1 project(s) without an owner row" in r.stdout and "PROBLEM" in r.stdout
    # going back: alembic downgrade 0006 keeps the projects, files and jobs
    r = _run(url, "-m", "alembic", "downgrade", "0006")
    assert r.returncode == 0, r.stderr[-3000:]
    with eng.connect() as c:
        assert [c.execute(sa.text(f"SELECT count(*) FROM {t}")).scalar() for t in ("projects", "files", "jobs")] == [3, 3, 2]
        assert "project_members" not in sa.inspect(c).get_table_names()
    eng.dispose()


@pytest.mark.parametrize("which", URLS)
def test_a_share_made_before_the_snapshot_is_not_a_problem(tmp_path, which):
    """The stack test of A5: a snapshot at 0009 then compare straight after the upgrade to 0010+ reported that Bob "now
    reaches" a project shared with him in the C4 test - the snapshot counted ownership only."""
    url = f"sqlite:///{tmp_path / 'u.db'}" if which == "sqlite" else which
    eng = sa.create_engine(url)
    if which != "sqlite":
        with eng.begin() as c:
            c.execute(sa.text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    assert _run(url, "-m", "alembic", "upgrade", "0009").returncode == 0
    with eng.begin() as c:
        x = c.execute
        x(sa.text("INSERT INTO plans (id, key, name, description, limits, created_at, updated_at) "
                  "VALUES (1, 'base', 'Base', '', '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
        for uid in (1, 2):
            x(sa.text("INSERT INTO users (id, sub, email, name, role, status, plan_id, overrides, \"group\", organization, "
                      "country, created_at) VALUES (:i, :s, :e, :n, 'user', 'active', 1, '{}', '', '', '', "
                      "CURRENT_TIMESTAMP)"), {"i": uid, "s": f"s{uid}", "e": f"u{uid}@example.org", "n": f"U{uid}"})
        x(sa.text("INSERT INTO projects (id, owner_id, product, name, settings, created_at, updated_at) VALUES "
                  "('p1', 1, 'dft', 'p1', '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
        x(sa.text("INSERT INTO files (id, owner_id, project_id, kind, name, key, size, content_type, status, "
                  "created_at) VALUES ('f1', 1, 'p1', 'input', 'f1', 'f1', 10, 'x', 'ready', CURRENT_TIMESTAMP)"))
        for uid, role in ((1, "owner"), (2, "viewer")):                    # Alice's project, shared with Bob
            x(sa.text("INSERT INTO project_members (project_id, user_id, role, status, created_at) "
                      "VALUES ('p1', :u, :r, 'active', CURRENT_TIMESTAMP)"), {"u": uid, "r": role})
    snap = str(tmp_path / "before.json")
    r = _run(url, "-m", "prayoga_server.upgrade_check", "snapshot", "--file", snap)
    assert r.returncode == 0, r.stderr[-3000:]
    assert json.load(open(snap))["reach"]["2"] == {"projects": ["p1"], "files": ["f1"], "jobs": []}
    assert _run(url, "-m", "alembic", "upgrade", "head").returncode == 0
    r = _run(url, "-m", "prayoga_server.upgrade_check", "compare", "--file", snap)
    assert r.returncode == 0, r.stdout + r.stderr[-3000:]
    assert "OK: everyone reaches what they reached before." in r.stdout and "member row(s)" not in r.stdout
    eng.dispose()


@pytest.mark.parametrize("which", URLS)
def test_the_way_back_with_classes_and_a_study(tmp_path, which):
    """The rehearsal's way back after a class has run (live plan, 14 Dec 2026): at head with a class, its TA, a
    student's copy and submission snapshot, a question with a frozen answer, and a study switched on with its
    documents and a consent - alembic downgrade 0006 keeps every project (template, copy, snapshot), file and job
    and drops the classes, the study and their columns; upgrading again gives an empty class list and the projects."""
    import datetime
    from sqlalchemy.orm import Session
    from prayoga_server import models as M
    url = f"sqlite:///{tmp_path / 'u.db'}" if which == "sqlite" else which
    eng = sa.create_engine(url)
    if which != "sqlite":
        with eng.begin() as c:
            c.execute(sa.text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    r = _run(url, "-m", "alembic", "upgrade", "head")
    assert r.returncode == 0, r.stderr[-3000:]
    now = datetime.datetime(2026, 12, 14, 10, 0)
    with Session(eng) as s:
        s.add(M.Plan(id=1, key="base", name="Base", limits={}))
        for uid, name in ((1, "Tina"), (2, "Tom"), (3, "Sam"), (4, "Cora")):
            s.add(M.User(id=uid, sub=f"s{uid}", email=f"{name.lower()}@example.org", name=name, plan_id=1,
                         legacy_teacher=uid == 1, legacy_study_coordinator=uid == 4))
        s.flush()
        s.add_all([M.Project(id="tpl", owner_id=1, product="properties", name="template"),
                   M.Project(id="copy", owner_id=3, product="properties", name="copy", assignment_id="a1"),
                   M.Project(id="snap", owner_id=3, product="properties", name="snapshot", assignment_id="a1",
                             frozen_at=now)])
        s.add(M.SchoolClass(id="k1", owner_id=1, title="Nano", status="open", join_code="ABCDEFGH", study_id="st1",
                            study_arm="PRAYOGA", study_on=True))
        s.flush()
        s.add_all([M.ClassMember(class_id="k1", user_id=1, role="teacher", status="active"),
                   M.ClassMember(class_id="k1", user_id=2, role="ta", status="active"),
                   M.ClassMember(class_id="k1", user_id=3, role="student", status="active"),
                   M.Assignment(id="a1", class_id="k1", title="Bands", template_project_id="tpl", status="open")])
        s.flush()
        s.add_all([M.AssignmentCopy(assignment_id="a1", student_id=3, project_id="copy"),
                   M.Submission(assignment_id="a1", student_id=3, project_id="snap", from_project_id="copy"),
                   M.ClassCoordinator(class_id="k1", user_id=4),
                   M.Study(id="st1", title="Learning with PRAYOGA", consent_text="Approved."),
                   M.StudyConsent(class_id="k1", student_id=3, consented=True, pseudonym="S-ABC234", updated_at=now)])
        s.flush()
        s.add(M.StudyDocument(study_id="st1", kind="approval", name="a.pdf", key="studies/st1/a.pdf", sha256="0" * 64,
                              size=10, committee="IEC", approval_number="1", valid_from=now.date(),
                              valid_until=now.date(), pi="PI", institution="IITB"))
        s.add(M.StoredFile(id="f1", owner_id=3, project_id="copy", kind="input", name="model.json", key="f1", size=10,
                           content_type="x", status="ready"))
        s.add(M.Job(id="j1", owner_id=3, project_id="copy", product="properties", kind="properties.electronic",
                    params={}, status="succeeded"))
        s.commit()
    r = _run(url, "-m", "alembic", "downgrade", "0006")
    assert r.returncode == 0, r.stderr[-3000:]
    with eng.connect() as c:
        tables = set(sa.inspect(c).get_table_names())
        assert not tables & {"classes", "class_members", "assignments", "assignment_copies", "submissions", "studies",
                             "study_documents", "study_consents", "class_coordinators", "project_members"}
        assert c.execute(sa.text("SELECT id FROM projects ORDER BY id")).scalars().all() == ["copy", "snap", "tpl"]
        assert [c.execute(sa.text(f"SELECT count(*) FROM {t}")).scalar() for t in ("files", "jobs", "users")] == [1, 1, 4]
        columns = {col["name"] for col in sa.inspect(c).get_columns("projects")}
        assert not columns & {"assignment_id", "frozen_at", "example_id"}
    r = _run(url, "-m", "alembic", "upgrade", "head")                     # and forward again
    assert r.returncode == 0, r.stderr[-3000:]
    with eng.connect() as c:
        assert c.execute(sa.text("SELECT count(*) FROM classes")).scalar() == 0
        assert c.execute(sa.text("SELECT count(*) FROM projects")).scalar() == 3
    eng.dispose()


@pytest.mark.parametrize("which", URLS)
def test_consents_from_before_studies_get_a_named_study(tmp_path, which):
    """0020: a class whose students chose under the per-class consent of 0016-0018 gets its own study, "<class> study
    (from before 0019)", with the class's wording, off; a class without consents gets none. Downgrading to 0019
    removes those studies again."""
    url = f"sqlite:///{tmp_path / 'u.db'}" if which == "sqlite" else which
    eng = sa.create_engine(url)
    if which != "sqlite":
        with eng.begin() as c:
            c.execute(sa.text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    assert _run(url, "-m", "alembic", "upgrade", "0018").returncode == 0
    with eng.begin() as c:
        x = c.execute
        x(sa.text("INSERT INTO plans (id, key, name, description, limits, created_at, updated_at) "
                  "VALUES (1, 'base', 'Base', '', '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
        for uid in (1, 2):
            x(sa.text("INSERT INTO users (id, sub, email, name, role, status, plan_id, overrides, \"group\", organization, "
                      "country, created_at) VALUES (:i, :s, :e, :n, 'user', 'active', 1, '{}', '', '', '', "
                      "CURRENT_TIMESTAMP)"), {"i": uid, "s": f"s{uid}", "e": f"u{uid}@example.org", "n": f"U{uid}"})
        for kid, title in (("k1", "Test Class"), ("k2", "Quiet class")):
            x(sa.text("INSERT INTO classes (id, owner_id, title, created_at, updated_at, consent_text) VALUES "
                      "(:k, 1, :t, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, :w)"), {"k": kid, "t": title, "w": "Old wording."})
        x(sa.text("INSERT INTO study_consents (class_id, student_id, consented, pseudonym, updated_at) VALUES "
                  "('k1', 2, :y, 'S-ABC234', CURRENT_TIMESTAMP)"), {"y": True})
    r = _run(url, "-m", "alembic", "upgrade", "head")
    assert r.returncode == 0, r.stderr[-3000:]
    with eng.connect() as c:
        rows = c.execute(sa.text("SELECT c.id, c.study_on, s.title, s.consent_text, s.created_by FROM classes c "
                                 "LEFT JOIN studies s ON s.id = c.study_id ORDER BY c.id")).fetchall()
    assert [(r[0], bool(r[1]), r[2], r[3], r[4]) for r in rows] == [
        ("k1", False, "Test Class study (from before 0019)", "Old wording.", None), ("k2", False, None, None, None)]
    assert _run(url, "-m", "alembic", "downgrade", "0019").returncode == 0
    with eng.connect() as c:
        assert c.execute(sa.text("SELECT count(*) FROM studies")).scalar() == 0
        assert c.execute(sa.text("SELECT study_id FROM classes WHERE id = 'k1'")).scalar() is None
        assert c.execute(sa.text("SELECT count(*) FROM study_consents")).scalar() == 1
    eng.dispose()


@pytest.mark.parametrize("which", URLS)
def test_groups_upgrade(tmp_path, which):
    """0022 (groups G2): everyone into "IIT Bombay" as active members, the site admins as its group admins, the
    Teacher and Study coordinator flags as per-group roles; every class, study, access request and old audit entry
    in it; users.group dropped, its values listed by upgrade_check (snapshot and compare) and kept in the audit log;
    compare is clean, and reports a group admin, a lost role or a user outside every group made by hand; the
    downgrade puts users.group back. A database without users gets no group."""
    url = f"sqlite:///{tmp_path / 'u.db'}" if which == "sqlite" else which
    eng = sa.create_engine(url)
    if which != "sqlite":
        with eng.begin() as c:
            c.execute(sa.text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    assert _run(url, "-m", "alembic", "upgrade", "0021").returncode == 0
    with eng.begin() as c:
        x = c.execute
        x(sa.text("INSERT INTO plans (id, key, name, description, limits, created_at, updated_at) "
                  "VALUES (1, 'base', 'Base', '', '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
        for uid, role, teacher, coord, grp in ((1, "admin", False, False, ""), (2, "user", True, False, ""),
                                               (3, "user", False, True, ""), (4, "user", False, False, "Kapila lab")):
            x(sa.text("INSERT INTO users (id, sub, email, name, role, status, plan_id, overrides, \"group\", organization, "
                      "country, created_at, is_teacher, is_study_coordinator) VALUES (:i, :s, :e, :n, :r, 'active', 1, "
                      "'{}', :g, '', '', CURRENT_TIMESTAMP, :t, :c)"),
              {"i": uid, "s": f"s{uid}", "e": f"u{uid}@example.org", "n": f"U{uid}", "r": role, "g": grp, "t": teacher,
               "c": coord})
        # 0023's student-only members: 5 signed up as a student; 6 a student in a class with no project of their
        # own outside it; not 7 (a project of their own), not 8 (signed up as a student, but a TA)
        for uid, signup in ((5, True), (6, False), (7, False), (8, True)):
            x(sa.text("INSERT INTO users (id, sub, email, name, role, status, plan_id, overrides, \"group\", "
                      "organization, country, created_at, student_signup) VALUES (:i, :s, :e, :n, 'user', 'active', 1, "
                      "'{}', '', '', '', CURRENT_TIMESTAMP, :g)"),
              {"i": uid, "s": f"s{uid}", "e": f"u{uid}@example.org", "n": f"U{uid}", "g": signup})
        x(sa.text("INSERT INTO classes (id, owner_id, title, created_at, updated_at) VALUES "
                  "('k1', 2, 'Nano', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
        for uid, role in ((6, "student"), (7, "student"), (8, "ta")):
            x(sa.text("INSERT INTO class_members (class_id, user_id, role, status, requested_at) VALUES "
                      "('k1', :u, :r, 'active', CURRENT_TIMESTAMP)"), {"u": uid, "r": role})
        for pid, uid, asg in (("p6", 6, "a1"), ("p7", 7, None)):
            x(sa.text("INSERT INTO projects (id, owner_id, product, name, settings, created_at, updated_at, "
                      "assignment_id) VALUES (:p, :u, 'dft', :p, '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, :a)"),
              {"p": pid, "u": uid, "a": asg})
            x(sa.text("INSERT INTO project_members (project_id, user_id, role, status, created_at) "
                      "VALUES (:p, :u, 'owner', 'active', CURRENT_TIMESTAMP)"), {"p": pid, "u": uid})
        x(sa.text("INSERT INTO studies (id, title, consent_text, created_at, updated_at) VALUES "
                  "('st1', 'Learning', '', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
        x(sa.text("INSERT INTO access_requests (user_id, limit_key, message, status, created_at, decision_note) VALUES "
                  "(4, 'role.teacher', 'x', 'open', CURRENT_TIMESTAMP, '')"))
        x(sa.text("INSERT INTO audit_log (at, actor_id, action, target, detail) VALUES "
                  "(CURRENT_TIMESTAMP, 1, 'user.created', '4', '{}')"))
    snap = str(tmp_path / "before.json")
    r = _run(url, "-m", "prayoga_server.upgrade_check", "snapshot", "--file", snap)
    assert r.returncode == 0, r.stderr[-3000:]
    assert "users.group (0022 drops it; kept in the audit log): 1 value(s)" in r.stdout and "user 4: 'Kapila lab'" in r.stdout
    assert {k: v for k, v in json.load(open(snap))["roles"].items() if int(k) <= 4} == {
        "1": ["admin", False, False], "2": ["user", True, False], "3": ["user", False, True], "4": ["user", False, False]}
    assert _run(url, "-m", "alembic", "upgrade", "head").returncode == 0
    r = _run(url, "-m", "prayoga_server.upgrade_check", "compare", "--file", snap)
    assert r.returncode == 0, r.stdout + r.stderr[-3000:]
    assert "OK: everyone reaches what they reached before." in r.stdout
    assert "users.group, dropped by 0022 (from the audit log): 1 value(s)" in r.stdout and "user 4: 'Kapila lab'" in r.stdout
    assert "student-only members set by 0023: 2" in r.stdout and "user 5: signed up as a student" in r.stdout
    assert "user 6: a student in a class, with no projects outside classes" in r.stdout
    assert "user 7:" not in r.stdout.split("set by 0023")[1] and "user 8:" not in r.stdout.split("set by 0023")[1]
    with eng.connect() as c:
        q = lambda sql: c.execute(sa.text(sql)).fetchall()                   # noqa: E731
        assert [g[0] for g in q("SELECT name FROM groups")] == ["IIT Bombay"]
        rows = {u: (s_, bool(a), bool(t), bool(co), bool(so)) for u, s_, a, t, co, so in q(
            "SELECT user_id, status, is_group_admin, is_teacher, is_study_coordinator, student_only FROM group_members")}
        assert rows == {1: ("active", True, False, False, False), 2: ("active", False, True, False, False),
                        3: ("active", False, False, True, False), 4: ("active", False, False, False, False),
                        5: ("active", False, False, False, True), 6: ("active", False, False, False, True),
                        7: ("active", False, False, False, False), 8: ("active", False, False, False, False)}
        gid = q("SELECT id FROM groups")[0][0]
        for t in ("classes", "studies", "access_requests", "audit_log"):
            assert {g for (g,) in q(f"SELECT group_id FROM {t}")} == {gid}, t
        assert "group" not in {col["name"] for col in sa.inspect(c).get_columns("users")}
        assert len(q("SELECT id FROM audit_log WHERE action = 'upgrade.users_group_dropped'")) == 1
    # what a broken upgrade would do: reported
    with eng.begin() as c:
        c.execute(sa.text("UPDATE group_members SET is_group_admin = :y WHERE user_id = 4"), {"y": True})
        c.execute(sa.text("UPDATE group_members SET is_teacher = :n WHERE user_id = 2"), {"n": False})
        c.execute(sa.text("DELETE FROM group_members WHERE user_id = 3"))
        c.execute(sa.text("UPDATE classes SET group_id = NULL"))
        c.execute(sa.text("UPDATE group_members SET is_study_coordinator = :y WHERE user_id = 5"), {"y": True})
    r = _run(url, "-m", "prayoga_server.upgrade_check", "compare", "--file", snap)
    assert r.returncode == 1
    for text in ("1 user(s) in no group after the upgrade", "group admin(s) made by the upgrade who are not site "
                 "admins: ['4']", "user 2: Teacher True before, False now", "user 3: Study coordinator True before, "
                 "False now", "1 row(s) of classes in no group", "student-only member(s) holding a group role: ['5']"):
        assert text in r.stdout, text
    # the way back: 0023 makes them full members again; users.group returns with its value
    assert _run(url, "-m", "alembic", "downgrade", "0022").returncode == 0
    with eng.connect() as c:
        assert c.execute(sa.text("SELECT count(*) FROM group_members WHERE student_only = :y"), {"y": True}).scalar() == 0
    assert _run(url, "-m", "alembic", "downgrade", "0021").returncode == 0
    with eng.connect() as c:
        assert c.execute(sa.text('SELECT "group" FROM users WHERE id = 4')).scalar() == "Kapila lab"
        assert not {"groups", "group_members"} & set(sa.inspect(c).get_table_names())
        assert c.execute(sa.text("SELECT is_teacher FROM users WHERE id = 2")).scalar()
    eng.dispose()


def test_no_group_without_users(tmp_path):
    url = f"sqlite:///{tmp_path / 'u.db'}"
    assert _run(url, "-m", "alembic", "upgrade", "head").returncode == 0
    eng = sa.create_engine(url)
    with eng.connect() as c:
        assert c.execute(sa.text("SELECT count(*) FROM groups")).scalar() == 0
    eng.dispose()


@pytest.mark.parametrize("which", URLS)
def test_group_lead_retired(tmp_path, which):
    """0024: the site role group_lead goes. Lena (in one group, as a student-only member) becomes its group admin (a full
    member); Gopal (in two groups) and Nina (in none, after being removed) become plain users. upgrade_check lists
    them and compare stays clean; the downgrade puts the role back and takes the group admin away."""
    url = f"sqlite:///{tmp_path / 'u.db'}" if which == "sqlite" else which
    eng = sa.create_engine(url)
    if which != "sqlite":
        with eng.begin() as c:
            c.execute(sa.text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    assert _run(url, "-m", "alembic", "upgrade", "0021").returncode == 0
    with eng.begin() as c:
        x = c.execute
        x(sa.text("INSERT INTO plans (id, key, name, description, limits, created_at, updated_at) "
                  "VALUES (1, 'base', 'Base', '', '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
        for uid, name, role, signup in ((1, "Admin", "admin", False), (2, "Lena", "group_lead", True),
                                        (3, "Gopal", "group_lead", False), (4, "Nina", "group_lead", False)):
            x(sa.text("INSERT INTO users (id, sub, email, name, role, status, plan_id, overrides, \"group\", organization, "
                      "country, created_at, student_signup) VALUES (:i, :s, :e, :n, :r, 'active', 1, '{}', '', '', '', "
                      "CURRENT_TIMESTAMP, :g)"),
              {"i": uid, "s": f"s{uid}", "e": f"u{uid}@example.org", "n": name, "r": role, "g": signup})
    assert _run(url, "-m", "alembic", "upgrade", "0023").returncode == 0
    with eng.begin() as c:
        gid = c.execute(sa.text("SELECT id FROM groups")).scalar()
        c.execute(sa.text("INSERT INTO groups (id, name, kind, email_domains, approval_required, allowed_examples, "
                          "created_at, updated_at) VALUES ('g2', 'CNQT Lab', 'lab', '[]', :y, '[]', CURRENT_TIMESTAMP, "
                          "CURRENT_TIMESTAMP)"), {"y": True})
        c.execute(sa.text("INSERT INTO group_members (group_id, user_id, status, student_only, is_group_admin, is_teacher, "
                          "is_study_coordinator, joined_by, created_at) VALUES ('g2', 3, 'active', :n, :n, :n, :n, "
                          "'admin', CURRENT_TIMESTAMP)"), {"n": False})
        c.execute(sa.text("DELETE FROM group_members WHERE user_id = 4"))
        assert c.execute(sa.text("SELECT student_only FROM group_members WHERE user_id = 2")).scalar()
    snap = str(tmp_path / "before.json")
    assert _run(url, "-m", "prayoga_server.upgrade_check", "snapshot", "--file", snap).returncode == 0
    assert _run(url, "-m", "alembic", "upgrade", "head").returncode == 0
    r = _run(url, "-m", "prayoga_server.upgrade_check", "compare", "--file", snap)
    assert r.returncode == 0, r.stdout + r.stderr[-3000:]
    assert "site role group_lead retired by 0024: 3" in r.stdout and "user 2: now group admin of IIT Bombay" in r.stdout
    assert "user 3: now a user only (in 2 groups, not exactly one)" in r.stdout
    assert "user 4: now a user only (in 0 groups, not exactly one)" in r.stdout
    with eng.connect() as c:
        assert c.execute(sa.text("SELECT count(*) FROM users WHERE role = 'group_lead'")).scalar() == 0
        row = c.execute(sa.text("SELECT is_group_admin, student_only FROM group_members WHERE user_id = 2")).one()
        assert (bool(row[0]), bool(row[1])) == (True, False)
        assert not c.execute(sa.text("SELECT count(*) FROM group_members WHERE user_id = 3 AND is_group_admin = :y"),
                             {"y": True}).scalar()
        tagged = {g for (g,) in c.execute(sa.text("SELECT group_id FROM audit_log WHERE action = 'upgrade.group_lead_retired'"))}
        assert tagged == {gid, None}
    assert _run(url, "-m", "alembic", "downgrade", "0023").returncode == 0
    with eng.connect() as c:
        assert [r_[0] for r_ in c.execute(sa.text("SELECT id FROM users WHERE role = 'group_lead' ORDER BY id"))] == [2, 3, 4]
        row = c.execute(sa.text("SELECT is_group_admin, student_only FROM group_members WHERE user_id = 2")).one()
        assert (bool(row[0]), bool(row[1])) == (False, True)
    eng.dispose()
