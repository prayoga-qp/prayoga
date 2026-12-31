# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The upgrade check (sharing: migrations 0007-0009; classes and assignments: 0010-0021; groups: 0022 on): nobody
reaches more or less.

Run it on a rehearsal (a restored backup) and on the live upgrade, with the NEW image, in two steps:

    # 1. before the upgrade - the database is still at 0006; "run" does not start the api (no migration yet)
    docker compose -f deploy/docker-compose.yml run --rm --no-deps api python -m prayoga_server.upgrade_check snapshot
    # 2. upgrade (the api applies the new migrations when it starts), then
    docker compose -f deploy/docker-compose.yml exec api python -m prayoga_server.upgrade_check compare

``snapshot`` reads, with plain SQL (it works on any schema version from 0006 on), what every user can reach - their
projects, and from 0007 on the projects they are an active member of (shares; a class's teacher and TAs are viewer
members of its copies and snapshots), the files and jobs in them, their own files and jobs outside a project - and the
data that only a real database shows: files or jobs of a project that is gone, jobs without a project, files in a
project owned by someone else. It writes ``<work dir>/upgrade_check/before.json`` (ids and counts only, no names or
addresses).

``compare`` reads the same after the upgrade under the new rule (the owner, or an active member - access.py) and says
what differs: a user who sees a project, file or job they did not see before, or no longer sees one; a project
without its owner row, or with an owner row for someone else; members other than owners right after the upgrade;
and the users whose storage under the new rule (files in the projects they own) is over their plan. Exit status 0
when nothing differs (storage notes are warnings), 1 otherwise.

Groups (0022): the snapshot also keeps each user's site role and Teacher / Study coordinator flags, and lists the
values of ``users.group`` (a free-text field 0022 drops; the migration keeps them in the audit log too). ``compare``
then checks that every user is an active member of a group (the upgrade puts everyone in "IIT Bombay"), that the
group admins are exactly the site admins, that nobody's Teacher or Study coordinator role was gained or lost (a role
in any group counts), and that every class and study belongs to a group; it lists the dropped ``users.group``
values from the audit log. 0023 then makes some of those members student-only (they signed up as students, or are
students in a class with no projects of their own outside classes, and hold no role): ``compare`` lists them with the
reason, from the audit log, and reports a student-only member who holds a role. 0024 retires the site role
"group_lead" (a label without rights): those accounts become users, and the admins of their group when they are in
exactly one; ``compare`` lists them (from the audit log) and does not count these changes as problems.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict

from sqlalchemy import inspect, text


def _engine():
    from .config import get_settings
    from .db import make_engine
    return make_engine(get_settings().database_url)


def _default_path() -> str:
    from .config import get_settings
    return os.path.join(get_settings().work_dir, "upgrade_check", "before.json")


def _rows(conn, sql: str, **params) -> list:
    return [tuple(r) for r in conn.execute(text(sql), params)]


def reach(conn, members: bool) -> dict:
    """{user id: {"projects": [...], "files": [...], "jobs": [...]}} - what each user can reach: the projects they own
    (``members``: or are an active member of), every file and job in them, and their own outside any project."""
    users = [u for (u,) in _rows(conn, "SELECT id FROM users")]
    projects = _rows(conn, "SELECT id, owner_id FROM projects")
    owner = dict(projects)
    can = defaultdict(set)
    for pid, uid in projects:
        can[uid].add(pid)
    if members and "project_members" in inspect(conn).get_table_names():
        cols = {c["name"] for c in inspect(conn).get_columns("project_members")}
        active = " AND status = 'active'" if "status" in cols else ""
        for pid, uid in _rows(conn, f"SELECT project_id, user_id FROM project_members WHERE 1 = 1{active}"):
            can[uid].add(pid)
    by_project = {"files": defaultdict(set), "jobs": defaultdict(set)}
    own_loose = {"files": defaultdict(set), "jobs": defaultdict(set)}
    for kind, table in (("files", "files"), ("jobs", "jobs")):
        for oid, uid, pid in _rows(conn, f"SELECT id, owner_id, project_id FROM {table}"):
            if pid is not None and pid in owner:
                by_project[kind][pid].add(oid)
            else:
                own_loose[kind][uid].add(oid)
    out = {}
    for uid in users:
        ps = sorted(can.get(uid, ()))
        out[str(uid)] = {"projects": ps,
                         **{k: sorted(set().union(*(by_project[k][p] for p in ps), own_loose[k].get(uid, set())))
                            for k in ("files", "jobs")}}
    return out


def data_checks(conn) -> dict:
    """What only a real database shows (counts and a few ids)."""
    def one(sql):
        return _rows(conn, sql)
    gone_f = one("SELECT f.id FROM files f LEFT JOIN projects p ON p.id = f.project_id "
                 "WHERE f.project_id IS NOT NULL AND p.id IS NULL")
    gone_j = one("SELECT j.id FROM jobs j LEFT JOIN projects p ON p.id = j.project_id "
                 "WHERE j.project_id IS NOT NULL AND p.id IS NULL")
    other = one("SELECT f.id FROM files f JOIN projects p ON p.id = f.project_id WHERE f.owner_id <> p.owner_id")
    return {"projects": one("SELECT count(*) FROM projects")[0][0], "users": one("SELECT count(*) FROM users")[0][0],
            "files": one("SELECT count(*) FROM files")[0][0], "jobs": one("SELECT count(*) FROM jobs")[0][0],
            "files_of_a_missing_project": [r[0] for r in gone_f][:20], "n_files_of_a_missing_project": len(gone_f),
            "jobs_of_a_missing_project": [r[0] for r in gone_j][:20], "n_jobs_of_a_missing_project": len(gone_j),
            "jobs_without_project": one("SELECT count(*) FROM jobs WHERE project_id IS NULL")[0][0],
            "files_without_project": one("SELECT count(*) FROM files WHERE project_id IS NULL")[0][0],
            "files_uploaded_by_another_than_the_owner": len(other)}


def version(conn) -> str | None:
    try:
        return _rows(conn, "SELECT version_num FROM alembic_version")[0][0]
    except Exception:  # noqa: BLE001 - a database made without alembic (development)
        return None


def roles(conn) -> dict:
    """{user id: [site role, Teacher, Study coordinator]} - from the users' flags before groups, from the group
    memberships after (a role in any active membership)."""
    cols = {c["name"] for c in inspect(conn).get_columns("users")}
    out = {}
    for uid, role, *flags in _rows(conn, "SELECT id, role" + "".join(
            f", {c}" if c in cols else ", NULL" for c in ("is_teacher", "is_study_coordinator")) + " FROM users"):
        out[str(uid)] = [role, bool(flags[0]), bool(flags[1])]
    if "group_members" in inspect(conn).get_table_names():
        for r in out.values():
            r[1] = r[2] = False
        for uid, t, c in _rows(conn, "SELECT user_id, is_teacher, is_study_coordinator FROM group_members "
                                     "WHERE status = 'active'"):
            if str(uid) in out:
                out[str(uid)][1] |= bool(t)
                out[str(uid)][2] |= bool(c)
    return out


def users_group(conn) -> dict:
    """The non-empty values of users.group (dropped by 0022): {user id: value}; after 0022 from its audit entry."""
    if "group" in {c["name"] for c in inspect(conn).get_columns("users")}:
        return {str(u): g for u, g in _rows(conn, 'SELECT id, "group" FROM users') if (g or "").strip()}
    for (detail,) in _rows(conn, "SELECT detail FROM audit_log WHERE action = 'upgrade.users_group_dropped' "
                                 "ORDER BY id DESC"):
        d = detail if isinstance(detail, dict) else json.loads(detail)
        return dict(d.get("values") or {})
    return {}


def student_only_set(conn) -> dict:
    """The members 0023 made student-only: {user id: why} (from its audit entry)."""
    if "group_members" not in inspect(conn).get_table_names():
        return {}
    out = {}
    for (detail,) in _rows(conn, "SELECT detail FROM audit_log WHERE action = 'upgrade.student_only' ORDER BY id"):
        d = detail if isinstance(detail, dict) else json.loads(detail)
        out.update({u: v.get("why", "") for u, v in (d.get("users") or {}).items()})
    return out


def group_leads_retired(conn) -> dict:
    """The accounts 0024 moved from the site role group_lead: {user id: "made group admin of <group>" / why not}."""
    if "group_members" not in inspect(conn).get_table_names():
        return {}
    names = dict(_rows(conn, "SELECT id, name FROM groups"))
    out = {}
    for detail, gid in _rows(conn, "SELECT detail, group_id FROM audit_log WHERE action = 'upgrade.group_lead_retired' "
                                   "ORDER BY id"):
        d = detail if isinstance(detail, dict) else json.loads(detail)
        for uid, v in (d.get("users") or {}).items():
            out[uid] = (f"group admin of {names.get(gid, gid)}" + ("" if v.get("made_group_admin") else " (already)")
                        if gid else f"a user only (in {v.get('groups', 0)} groups, not exactly one)")
    return out


def group_checks(conn, before: dict) -> list:
    """The problems of the groups upgrade (0022 on): [] before it."""
    tables = inspect(conn).get_table_names()
    if "group_members" not in tables:
        return []
    problems = []
    users = [str(u) for (u,) in _rows(conn, "SELECT id FROM users")]
    active = {str(u) for (u,) in _rows(conn, "SELECT DISTINCT user_id FROM group_members WHERE status = 'active'")}
    outside = [u for u in users if u in before.get("reach", {}) and u not in active]
    if outside and not before.get("had_groups"):           # the groups upgrade (0022) puts everyone in a group
        problems.append(f"{len(outside)} user(s) in no group after the upgrade, e.g. {outside[:5]}")
    admins = {str(u) for (u,) in _rows(conn, "SELECT id FROM users WHERE role = 'admin'")}
    leads = group_leads_retired(conn)
    gadmins = {str(u) for (u,) in _rows(conn, "SELECT DISTINCT user_id FROM group_members WHERE is_group_admin = :y "
                                              "AND joined_by = 'upgrade'", y=True)} - set(leads)
    if gadmins - admins:
        problems.append(f"group admin(s) made by the upgrade who are not site admins: {sorted(gadmins - admins)[:5]}")
    if admins - gadmins and "roles" in before:
        missing = sorted(u for u in admins - gadmins if u in before["roles"])
        if missing:
            problems.append(f"site admin(s) the upgrade did not make group admins: {missing[:5]}")
    now = roles(conn)
    for uid, (role, teacher, coord) in before.get("roles", {}).items():
        if uid not in now:
            continue
        r2, t2, c2 = now[uid]
        for what, a, b in (("site role", role, r2), ("Teacher", teacher, t2), ("Study coordinator", coord, c2)):
            if what == "site role" and a == "group_lead" and b == "user" and uid in leads:
                continue                                               # retired by 0024
            if a != b:
                problems.append(f"user {uid}: {what} {a} before, {b} now")
    bad = [str(u) for (u,) in _rows(conn, "SELECT user_id FROM group_members WHERE student_only = :y AND "
                                         "(is_group_admin = :y OR is_teacher = :y OR is_study_coordinator = :y)", y=True)]
    if bad:
        problems.append(f"student-only member(s) holding a group role: {bad[:5]}")
    for table in ("classes", "studies"):
        n = _rows(conn, f"SELECT count(*) FROM {table} WHERE group_id IS NULL")[0][0]
        if n:
            problems.append(f"{n} row(s) of {table} in no group")
    return problems


def snapshot(path: str) -> dict:
    with _engine().connect() as conn:
        snap = {"alembic": version(conn), "reach": reach(conn, members=True), "data": data_checks(conn),
                "members": _member_rows(conn), "roles": roles(conn), "users_group": users_group(conn),
                "had_groups": "group_members" in inspect(conn).get_table_names()}
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(snap, fh)
    return snap


def compare(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        before = json.load(fh)
    problems, warnings = [], []
    with _engine().connect() as conn:
        after = reach(conn, members=True)
        ver = version(conn)
        tables = inspect(conn).get_table_names()
        if "project_members" not in tables:
            problems.append("project_members is missing: the upgrade has not run (alembic upgrade head)")
        else:
            owners = dict(_rows(conn, "SELECT id, owner_id FROM projects"))
            rows = _rows(conn, "SELECT project_id, user_id, role FROM project_members")
            owner_rows = {p: u for p, u, r in rows if r == "owner"}
            missing = [p for p in owners if p not in owner_rows]
            wrong = [p for p, u in owner_rows.items() if owners.get(p) != u]
            if missing:
                problems.append(f"{len(missing)} project(s) without an owner row, e.g. {missing[:5]}")
            if wrong:
                problems.append(f"{len(wrong)} owner row(s) for someone other than the project's owner, e.g. {wrong[:5]}")
            had = {(p, u) for p, u, _ in before.get("members", [])}
            others = [(p, u, r) for p, u, r in rows if r != "owner" and (p, u) not in had]
            if others:
                warnings.append(f"{len(others)} member row(s) besides the owners that the snapshot did not have "
                                "(expected none right after the upgrade, unless people have shared projects since)")
        data = data_checks(conn)
        over = _over_storage(conn)
        problems += group_checks(conn, before)
        dropped = users_group(conn) if "group" not in {c["name"] for c in inspect(conn).get_columns("users")} else {}
        students = student_only_set(conn)
        leads = group_leads_retired(conn)
    for uid in sorted(set(before["reach"]) | set(after), key=int):
        b, a = before["reach"].get(uid, {}), after.get(uid, {})
        for kind in ("projects", "files", "jobs"):
            more = sorted(set(a.get(kind, [])) - set(b.get(kind, [])))
            less = sorted(set(b.get(kind, [])) - set(a.get(kind, [])))
            if more:
                problems.append(f"user {uid} now reaches {len(more)} {kind} they did not before, e.g. {more[:3]}")
            if less:
                problems.append(f"user {uid} no longer reaches {len(less)} {kind}, e.g. {less[:3]}")
    for k in ("projects", "users", "files", "jobs"):
        if data[k] != before["data"][k]:
            warnings.append(f"{k}: {before['data'][k]} before, {data[k]} now (activity between the two runs?)")
    warnings += [f"user {uid}: storage {mb:.1f} MB under the new rule, the plan allows {cap} MB" for uid, mb, cap in over]
    return {"before": before.get("alembic"), "after": ver, "users": len(after), "problems": problems,
            "warnings": warnings, "data_before": before["data"], "data_after": data, "users_group": dropped,
            "student_only": students, "group_leads": leads}


def _member_rows(conn) -> list:
    """The project members (0007 on): [project id, user id, role] - so that compare knows which were there before."""
    if "project_members" not in inspect(conn).get_table_names():
        return []
    return [list(r) for r in _rows(conn, "SELECT project_id, user_id, role FROM project_members")]


def _over_storage(conn) -> list:
    """Users whose storage under the new rule (files in the projects they own, and their own outside a project) is
    over their plan's total: (user id, MB, cap)."""
    try:
        from .db import session_factory
        from .entitlements import user_limits
        from .models import User
        from .quotas import usage
        out = []
        with session_factory()() as s:
            for u in s.query(User).all():
                use, cap = usage(s, u), user_limits(u).get("storage.max_total_mb")
                if cap is not None and use["storage_mb"] > float(cap):
                    out.append((u.id, use["storage_mb"], cap))
        return out
    except Exception as exc:  # noqa: BLE001 - the storage note is extra
        return [("?", 0.0, f"not checked: {exc}")]


def _print_users_group(values: dict, title: str) -> None:
    if values:
        print(f"  {title}: {len(values)} value(s)")
        for uid, v in sorted(values.items(), key=lambda x: int(x[0])):
            print(f"    user {uid}: {v!r}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m prayoga_server.upgrade_check", description=__doc__.split("\n\n")[0])
    p.add_argument("step", choices=("snapshot", "compare"))
    p.add_argument("--file", default=None, help="the snapshot (default: <work dir>/upgrade_check/before.json)")
    a = p.parse_args(argv)
    path = a.file or _default_path()
    if a.step == "snapshot":
        s = snapshot(path)
        d = s["data"]
        print(f"snapshot at alembic {s['alembic']}: {d['users']} users, {d['projects']} projects, {d['files']} files, "
              f"{d['jobs']} jobs -> {path}")
        for k in ("n_files_of_a_missing_project", "n_jobs_of_a_missing_project", "jobs_without_project",
                  "files_uploaded_by_another_than_the_owner"):
            if d[k]:
                print(f"  note: {k.replace('_', ' ')}: {d[k]}")
        _print_users_group(s["users_group"], "users.group (0022 drops it; kept in the audit log)")
        return 0
    r = compare(path)
    print(f"compare: alembic {r['before']} -> {r['after']}, {r['users']} users")
    _print_users_group(r["users_group"], "users.group, dropped by 0022 (from the audit log)")
    if r["student_only"]:
        print(f"  student-only members set by 0023: {len(r['student_only'])}")
        for uid, why in sorted(r["student_only"].items(), key=lambda x: int(x[0])):
            print(f"    user {uid}: {why}")
    if r["group_leads"]:
        print(f"  site role group_lead retired by 0024: {len(r['group_leads'])}")
        for uid, what in sorted(r["group_leads"].items(), key=lambda x: int(x[0])):
            print(f"    user {uid}: now {what}")
    for w in r["warnings"]:
        print(f"  warning: {w}")
    for x in r["problems"]:
        print(f"  PROBLEM: {x}")
    print("OK: everyone reaches what they reached before." if not r["problems"] else
          f"{len(r['problems'])} problem(s): do not open the site; see docs/RELEASING.md, upgrade rehearsal.")
    return 0 if not r["problems"] else 1


if __name__ == "__main__":
    sys.exit(main())
