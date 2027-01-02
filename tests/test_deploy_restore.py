# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""deploy/restore.sh restores onto empty targets (rehearsal of the live upgrade, 20 Dec 2026: "pg_restore --clean"
into a database at 0027 could not drop users / projects, which newer tables reference, left a mixed schema, and the
script stopped before Keycloak's database and the files were restored).

restore.sh runs here with a stand-in for `docker compose` (PRAYOGA_DC): it records each call; `exec -T postgres
<command>` runs the command on this machine (a scratch PostgreSQL when PRAYOGA_TEST_PG names one, else a pretend one)
and `run ... api sh -c <script>` runs the script with /data in a temporary folder. Checked: every service stopped
before anything is restored; Keycloak's database, then PRAYOGA's, each dropped, created and restored with
--exit-on-error (no --clean); the files volume emptied, then unpacked; the site started last; the first error stops
everything (no `up -d`). With PRAYOGA_TEST_PG (e.g. "host=/tmp/pg port=5433", a superuser that may create
roles and databases): a 0006-like dump restored onto a database whose newer table references users - the old schema
comes back whole."""
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile

import pytest

import _paths

R = _paths.ROOT
SCRIPT = os.path.join(R, "deploy", "restore.sh")

pytestmark = pytest.mark.skipif(os.name == "nt" or not shutil.which("bash") or not shutil.which("sha256sum"),
                                reason="restore.sh runs on the Linux server (bash, sha256sum)")

FAKE_DC = r'''
import os, re, subprocess, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as fh:
    fh.write(" ".join(args) + "\n")
if "run" in args or "exec" in args:   # what docker compose writes around a command's own output (both streams)
    for stream in (sys.stdout, sys.stderr):
        stream.write("Container prayoga-api-run-0a1b2c3d Creating\r\nContainer prayoga-api-run-0a1b2c3d Created\n7\n")
        stream.flush()
fail = os.environ.get("FAKE_FAIL", "")
if "exec" in args and "postgres" in args:
    cmd = args[args.index("postgres") + 1:]
    if fail and fail in " ".join(cmd):
        sys.exit(1)
    if os.environ.get("FAKE_PG"):
        env = dict(os.environ)
        for part in os.environ["FAKE_PG"].split():
            k, v = part.split("=", 1)
            env["PG" + k.upper()] = v
        sys.exit(subprocess.call(cmd, env=env))
    if cmd[0] == "pg_restore":
        sys.stdin.buffer.read()
    if cmd[0] == "psql" and "-c" in cmd and "RESULT:" in cmd[cmd.index("-c") + 1]:
        q = cmd[cmd.index("-c") + 1]
        if "alembic_version" in q:
            v = os.environ.get("FAKE_ALEMBIC", "0006")
        elif "user_entity" in q:
            v = os.environ.get("FAKE_ACCOUNTS", "1")
        else:
            v = os.environ.get("FAKE_COUNTS", "2/1/2/0")
        if v:
            print("RESULT:" + v)
    sys.exit(0)
if "run" in args and "api" in args:
    script = args[-1]
    if os.environ.get("FAKE_OLD_UNPACK"):          # the rehearsal's mistake: unpacked into /data whatever the layout
        script = script.replace("tar -C /data/files ", "tar -C /data ")
    script = script.replace("/data", os.environ["FAKE_DATA"])
    sys.exit(subprocess.call(["sh", "-c", script]))
sys.exit(0)
'''


BACKUP_SH = ("files/u1/a.json", "files/u1/b.dat")          # deploy/backup.sh: tar -C /data -czf - files
FROM_VOLUME = ("./", "./u1/", "./u1/a.json", "./u1/b.dat")  # a copy of the volume: tar -C <volume> -czf - .


def _backup(folder, dump=b"P", kc=b"K", names=BACKUP_SH):
    os.makedirs(folder)
    with open(os.path.join(folder, "prayoga.dump"), "wb") as fh:
        fh.write(dump)
    with open(os.path.join(folder, "keycloak.dump"), "wb") as fh:
        fh.write(kc)
    with tarfile.open(os.path.join(folder, "files.tar.gz"), "w:gz") as t:
        for name in names:
            info = tarfile.TarInfo(name.rstrip("/") or ".")
            if name.endswith("/"):
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                t.addfile(info)
            else:
                data = name.encode()
                info.size = len(data)
                t.addfile(info, io.BytesIO(data))
    sums = []
    for f in ("prayoga.dump", "keycloak.dump", "files.tar.gz"):
        with open(os.path.join(folder, f), "rb") as fh:
            sums.append(f"{hashlib.sha256(fh.read()).hexdigest()}  {f}")
    with open(os.path.join(folder, "SHA256SUMS"), "w") as fh:
        fh.write("\n".join(sums) + "\n")


def _run(tmp_path, backup, **env):
    fake = tmp_path / "fake_dc.py"
    fake.write_text(FAKE_DC)
    data = tmp_path / "data"
    (data / "files" / "old").mkdir(parents=True, exist_ok=True)
    (data / "files" / "old" / "made-after-the-backup.txt").write_text("x")
    log = tmp_path / "dc.log"
    full = {**os.environ, "PRAYOGA_DC": f"{sys.executable} {fake}", "FAKE_LOG": str(log), "FAKE_DATA": str(data),
            "ENV_FILE": str(tmp_path / "no.env"), "PRAYOGA_DB_NAME": env.pop("db", "prayoga"), **env}
    r = subprocess.run(["bash", SCRIPT, str(backup), "--yes"], cwd=R, env=full, capture_output=True, text=True,
                       timeout=120)
    calls = log.read_text().splitlines() if log.exists() else []
    return r, calls, data


def _index(calls, needle):
    return next(i for i, c in enumerate(calls) if needle in c)


def _volume(data):
    return sorted(os.path.relpath(os.path.join(d, f), data / "files") for d, _, fs in os.walk(data / "files") for f in fs)


def test_empty_targets_in_order_and_the_site_last(tmp_path):
    backup = tmp_path / "b"
    _backup(str(backup))
    r, calls, data = _run(tmp_path, backup)
    assert r.returncode == 0, r.stdout + r.stderr
    stop = _index(calls, "--profile qe stop")
    kc_drop = _index(calls, 'DROP DATABASE IF EXISTS "keycloak" WITH (FORCE)')
    kc_create = _index(calls, 'CREATE DATABASE "keycloak" OWNER "keycloak"')
    kc_restore = _index(calls, "pg_restore -U prayoga -d keycloak --no-owner --role=keycloak --exit-on-error")
    db_drop = _index(calls, 'DROP DATABASE IF EXISTS "prayoga" WITH (FORCE)')
    db_create = _index(calls, 'CREATE DATABASE "prayoga" OWNER "prayoga"')
    db_restore = _index(calls, "pg_restore -U prayoga -d prayoga --no-owner --role=prayoga --exit-on-error")
    files = _index(calls, "find /data/files -mindepth 1 -delete")
    up = max(i for i, c in enumerate(calls) if c.endswith("up -d"))
    assert stop < kc_drop < kc_create < kc_restore < db_drop < db_create < db_restore < files < up
    assert not any("--clean" in c for c in calls)
    assert not any(c.endswith("up -d") for c in calls[:files])          # nothing starts before the end
    assert _volume(data) == ["u1/a.json", "u1/b.dat"]                     # the volume emptied, then unpacked
    assert "files on the volume: 2 (in the backup: 2)" in r.stdout
    assert "archive layout: files, into /data)" in r.stdout
    assert calls[up] == "up -d"                                            # QE_AVAILABLE not set: no profile


@pytest.mark.parametrize("names,layout,into", [(BACKUP_SH, "files", "/data"), (FROM_VOLUME, "flat", "/data/files"),
                                               (("u1/a.json", "u1/b.dat"), "flat", "/data/files")])
def test_both_archive_layouts_land_on_the_volume(tmp_path, names, layout, into):
    """backup.sh's archive ("files/...") and a copy of the volume ("./..."; rehearsal of 20 Dec 2026: unpacked into
    /data it left 0 files on the volume) both end up in /data/files."""
    backup = tmp_path / "b"
    _backup(str(backup), names=names)
    r, calls, data = _run(tmp_path, backup)
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"archive layout: {layout}, into {into})" in r.stdout
    assert _volume(data) == ["u1/a.json", "u1/b.dat"]
    assert "files on the volume: 2 (in the backup: 2)" in r.stdout
    assert any(c.endswith("up -d") for c in calls)


def _not_started(r, calls):
    assert r.returncode != 0, r.stdout + r.stderr
    assert "NOT started" in r.stderr
    assert not any(c.endswith("up -d") and "postgres redis" not in c for c in calls)


def test_a_file_count_mismatch_stops_before_the_site_starts(tmp_path):
    """The rehearsal's failure: the files went outside the volume - "files on the volume: 0 (in the backup: 2)" -
    and the site was started anyway. Now: a failed check, exit 1, nothing started."""
    backup = tmp_path / "b"
    _backup(str(backup), names=FROM_VOLUME)
    r, calls, data = _run(tmp_path, backup, FAKE_OLD_UNPACK="1")
    assert "files on the volume: 0 (in the backup: 2)" in r.stdout
    assert "CHECK FAILED: files on the volume (0) differ from the backup (2)" in r.stderr
    _not_started(r, calls)


@pytest.mark.parametrize("env,message", [({"FAKE_ALEMBIC": ""}, "no alembic version"),
                                         ({"FAKE_COUNTS": ""}, "the row counts could not be read"),
                                         ({"FAKE_ACCOUNTS": "0"}, "no accounts in Keycloak")])
def test_a_failed_database_check_stops_before_the_site_starts(tmp_path, env, message):
    backup = tmp_path / "b"
    _backup(str(backup))
    r, calls, _ = _run(tmp_path, backup, **env)
    assert "CHECK FAILED: " + message in r.stderr
    _not_started(r, calls)


def test_the_qe_worker_starts_again_when_available(tmp_path):
    backup = tmp_path / "b"
    _backup(str(backup))
    r, calls, _ = _run(tmp_path, backup, QE_AVAILABLE="true")
    assert r.returncode == 0, r.stdout + r.stderr
    assert calls[-1].endswith("--profile qe up -d")


@pytest.mark.parametrize("fail", ["pg_restore -U prayoga -d keycloak", 'CREATE DATABASE "prayoga"'])
def test_the_first_error_stops_it(tmp_path, fail):
    backup = tmp_path / "b"
    _backup(str(backup))
    r, calls, data = _run(tmp_path, backup, FAKE_FAIL=fail)
    assert r.returncode != 0
    assert not any(c.endswith("up -d") for c in calls)                    # the site is not started
    assert not any("find /data/files" in c for c in calls)                # the files are not touched
    assert (data / "files" / "old" / "made-after-the-backup.txt").exists()


def test_a_bad_backup_changes_nothing(tmp_path):
    backup = tmp_path / "b"
    _backup(str(backup))
    (backup / "keycloak.dump").write_bytes(b"changed")
    r, calls, _ = _run(tmp_path, backup)
    assert r.returncode != 0 and "checksums do not match" in r.stderr and calls == []


@pytest.mark.skipif(not os.environ.get("PRAYOGA_TEST_PG") or not shutil.which("pg_restore"),
                    reason="needs PRAYOGA_TEST_PG (a scratch PostgreSQL) and the PostgreSQL client tools")
def test_an_old_schema_onto_a_newer_database(tmp_path):
    """The rehearsal's case: the backup (0006-like: users with "group", no class tables) restored onto the database
    after the upgrade (a newer table references users and projects; no "group")."""
    pg = os.environ["PRAYOGA_TEST_PG"]
    env = dict(os.environ)
    for part in pg.split():
        k, v = part.split("=", 1)
        env["PG" + k.upper()] = v

    def sql(db, text):
        subprocess.run(["psql", "-v", "ON_ERROR_STOP=1", "-qtA", "-d", db, "-c", text], env=env, check=True,
                       capture_output=True)

    def out(db, text):
        return subprocess.run(["psql", "-qtA", "-d", db, "-c", text], env=env, check=True, capture_output=True,
                              text=True).stdout.strip()
    owner, old_p, old_k = "rt_owner", "rt_old", "rt_kc_old"
    for db in (owner, "keycloak", old_p, old_k):
        sql("postgres", f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)')
    for role, sup in ((owner, "SUPERUSER"), ("keycloak", "")):
        sql("postgres", f"DO $$BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{role}') THEN "
                        f"CREATE ROLE {role} LOGIN {sup}; END IF; END$$")
    # the backup: the old schema
    sql("postgres", f'CREATE DATABASE "{old_p}" OWNER {owner}')
    sql(old_p, 'CREATE TABLE alembic_version (version_num varchar(32)); INSERT INTO alembic_version VALUES (\'0006\');'
               'CREATE TABLE users (id int PRIMARY KEY, "group" text); INSERT INTO users VALUES (1, \'a\'), (2, \'b\');'
               'CREATE TABLE projects (id text PRIMARY KEY, owner_id int REFERENCES users(id));'
               "INSERT INTO projects VALUES ('p1', 1); CREATE TABLE files (id int); CREATE TABLE jobs (id int)")
    sql("postgres", f'CREATE DATABASE "{old_k}" OWNER keycloak')
    sql(old_k, "CREATE TABLE user_entity (id text PRIMARY KEY); INSERT INTO user_entity VALUES ('kc1')")
    backup = tmp_path / "b"
    dumps = {n: (tmp_path / n) for n in ("prayoga.dump", "keycloak.dump")}
    for db, name in ((old_p, "prayoga.dump"), (old_k, "keycloak.dump")):
        with open(dumps[name], "wb") as fh:
            subprocess.run(["pg_dump", "-Fc", "-d", db], env=env, check=True, stdout=fh)
    _backup(str(backup), dump=dumps["prayoga.dump"].read_bytes(), kc=dumps["keycloak.dump"].read_bytes())
    # the live database after the upgrade: a newer schema whose tables reference users and projects
    sql("postgres", f'CREATE DATABASE "{owner}" OWNER {owner}')
    sql(owner, "CREATE TABLE alembic_version (version_num varchar(32)); INSERT INTO alembic_version VALUES ('0027');"
               "CREATE TABLE users (id int PRIMARY KEY); INSERT INTO users VALUES (1), (2), (3);"
               "CREATE TABLE projects (id text PRIMARY KEY, owner_id int REFERENCES users(id));"
               "CREATE TABLE class_members (user_id int REFERENCES users(id), project_id text REFERENCES projects(id));"
               "INSERT INTO projects VALUES ('p1', 1); INSERT INTO class_members VALUES (3, 'p1')")
    sql("postgres", "CREATE DATABASE keycloak OWNER keycloak")
    sql("keycloak", "CREATE TABLE user_entity (id text PRIMARY KEY); INSERT INTO user_entity VALUES ('kc1'), ('kc-new')")
    r, calls, data = _run(tmp_path, backup, db=owner, FAKE_PG=pg)
    assert r.returncode == 0, r.stdout + r.stderr
    assert out(owner, "select version_num from alembic_version") == "0006"
    assert out(owner, "select count(*) from users") == "2"
    assert out(owner, "select count(*) from information_schema.columns where table_name='users' and column_name='group'") == "1"
    assert out(owner, "select to_regclass('class_members') is null") == "t"      # the newer table is gone
    assert out("keycloak", "select string_agg(id, ',') from user_entity") == "kc1"  # an account made later: gone
    assert "PRAYOGA's database at: 0006" in r.stdout
    for db in (owner, "keycloak", old_p, old_k):
        sql("postgres", f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)')


def test_compose_progress_lines_do_not_spoil_the_checks(tmp_path):
    """Rehearsal of 20 Dec 2026 (11:05): `docker compose run` wrote "Container ...-api-run-... Creating / Created"
    into the captured file count, which then differed from the archive's (2816 = 2816) - a false CHECK FAILED. The
    stand-in writes such lines (and a stray number) on both streams of every run / exec."""
    backup = tmp_path / "b"
    _backup(str(backup))
    r, calls, _ = _run(tmp_path, backup)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "CHECK FAILED" not in r.stderr
    assert "PRAYOGA's database at: 0006\n" in r.stdout
    assert "users / projects / files / jobs: 2 / 1 / 2 / 0\n" in r.stdout
    assert "Keycloak accounts: 1\n" in r.stdout
    assert "files on the volume: 2 (in the backup: 2)\n" in r.stdout
    assert calls[-1] == "up -d"


def test_the_backup_cron_logs_where_its_user_can_write():
    """The cron line shown for backup.sh logs into the backup folder, not /var/log (a normal user cannot create a file
    there: the redirection fails, backup.sh never runs, and cron says nothing - an edu install, Dec 2026)."""
    for rel in ("deploy/backup.sh", "docs/WEB_PLATFORM.md", "docs/PILOT_GUIDE.md", "docs/PILOT_GUIDE_AZURE.md"):
        with open(os.path.join(R, rel), encoding="utf-8") as fh:
            text = fh.read()
        lines = [ln for ln in text.splitlines() if "backup.sh >>" in ln]
        assert lines, rel
        for ln in lines:
            assert "/var/log" not in ln and "/var/backups/prayoga/backup.log 2>&1" in ln, (rel, ln)
