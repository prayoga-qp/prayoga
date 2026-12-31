# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""tools/wb_audit/kt0_uneven_grids.py: the read-only audit of WannierBerri AHC / SHC jobs run at kT = 0 on an uneven
Fermi-energy grid. Jobs of every kind the server holds: the old engine (no engine_info.kT, kT ignored), the new
engine at kT 0 and > 0, even and uneven grids, a job without a result, native and postw90 calculations, another
product. The verdict follows what ran, not the date; the selection follows the dates and kT; nothing is written.
It also runs on a server from before the rename (prayog_server, PRAYOG_DATABASE_URL, the old jobs table), piped into
the API container's Python as the docstring shows."""
import datetime
import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "tools", "wb_audit", "kt0_uneven_grids.py")


def _tool():
    spec = importlib.util.spec_from_file_location("kt0_uneven_grids", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


UNEVEN = {"min": -2, "max": 2, "n": 200}          # the default: 0 is not a point -> uneven with E_F added
EVEN = {"min": -1.5, "max": 1.5, "n": 301}         # the EuMn2Bi2 recipes' grid: contains 0


def _calc(calc="geometric.ahc", engine="wannierberri", energies=UNEVEN, kT=0.02, **kw):
    return {"calculator": calc, **({"engine": engine} if engine else {}),
            "inputs": {"mesh": [8, 8, 1], "energies": energies, "smearing": kT, **kw}}


def _result(T, calc="geometric.ahc", energies=UNEVEN, kT=None, version="1.8.0"):
    info = {"engine": "wannierberri", "version": version, **({"kT": kT} if kT is not None else {})}
    return {"calculator": {"id": calc}, "engine": "wannierberri", "engine_info": info,
            "data": {"efermi": T.union_grid(energies), "sigma": [0.0] * len(T.union_grid(energies))}}


def _jobs(T, owner):
    from prayoga_server.models import Job
    d = lambda y, m, day: datetime.datetime(y, m, day, 12)          # noqa: E731
    mk = lambda jid, when, calcs, results=None, status="succeeded", product="properties", kind="properties.geometric": \
        Job(id=jid.ljust(32, "0"), owner_id=owner, product=product, kind=kind, status=status, created_at=when,
            params={"model_file": "f", "calculations": calcs},
            result={"results": results} if results is not None else None)  # noqa: E731
    return [
        # old engine (no engine_info.kT): ran at kT = 0 whatever the input -> affected on the default grid
        mk("old1", d(2026, 10, 20), [_calc(kT=0.02)], [_result(T)]),
        # old engine, even grid -> not affected
        mk("old2", d(2026, 10, 21), [_calc(energies=EVEN)], [_result(T, energies=EVEN)]),
        # new engine, kT 0.01 on the default grid -> not affected (even fine grid), but in the date window
        mk("new1", d(2026, 11, 5), [_calc(kT=0.01)], [_result(T, kT=0.01)]),
        # after the window: new engine at kT 0, uneven (an SHC) -> affected; its native AHC is not listed
        mk("late1", d(2026, 11, 20), [_calc("geometric.ahc", engine=None, kT=0),
                                      _calc("geometric.shc", kT=0, spin="z")],
           [{"calculator": {"id": "geometric.ahc"}, "data": {"efermi": [0.0]}},
            _result(T, "geometric.shc", kT=0.0, version="26.11")]),
        # after the window, kT > 0 -> not selected (unless --all)
        mk("late2", d(2026, 11, 21), [_calc(kT=0.02)], [_result(T, kT=0.02)]),
        # after the window, kT 0 asked but the job failed (no result) -> check
        mk("late3", d(2026, 11, 22), [_calc(kT=0)], None, status="failed"),
        # after the window, kT 0 on the even recipe grid -> not affected
        mk("late4", d(2026, 11, 23), [_calc(energies=EVEN, kT=0)], [_result(T, energies=EVEN, kT=0.0)]),
        # postw90 and another product: never listed
        mk("p90", d(2026, 10, 22), [_calc(engine="postw90", kT=0)], [{"calculator": {"id": "geometric.ahc"}}]),
        mk("negf", d(2026, 10, 23), [_calc(kT=0)], [], product="negf", kind="negf.transport"),
    ]


def test_grids():
    T = _tool()
    g = T.union_grid(UNEVEN)
    assert len(g) == 201 and 0.0 in g and T.first_irregular(g) == 100 and g[100] == 0.0
    assert T.first_irregular(T.union_grid(EVEN)) is None and len(T.union_grid(EVEN)) == 301
    assert T.first_irregular(T.union_grid({"min": -1, "max": 1, "n": 4})) == 2          # -1, -1/3, 0, ...
    assert T.first_irregular([0.0]) is None and T.first_irregular([0.0, 0.1]) is None


def test_audit_lists_what_ran(client, alice, env):
    from prayoga_server import db
    from prayoga_server.models import Job, User
    T = _tool()
    client.get("/api/me", headers=alice)
    with db.session_factory()() as s:
        u = s.query(User).filter_by(email="alice@example.org").one()
        s.add_all(_jobs(T, u.id))
        s.commit()
        before = {j.id: (j.status, dict(j.params)) for j in s.query(Job).all()}
    with db.session_factory()() as s:
        rows = T.audit(s)
        s.rollback()
    got = {(r["job_id"].rstrip("0"), r["calculator"]): r for r in rows}
    assert set(got) == {("old1", "geometric.ahc"), ("old2", "geometric.ahc"), ("new1", "geometric.ahc"),
                        ("late1", "geometric.shc"), ("late3", "geometric.ahc"), ("late4", "geometric.ahc")}
    v = {k[0]: r["verdict"] for k, r in got.items()}
    assert v == {"old1": "affected", "old2": "not affected", "new1": "not affected", "late1": "affected",
                 "late3": "check", "late4": "not affected"}
    old1 = got[("old1", "geometric.ahc")]
    assert old1["kT_source"] == "old engine (kT ignored)" and old1["kT_used"] == 0.0 and old1["kT_input"] == 0.02
    assert old1["first_wrong_eV"] == "+0.0000" and old1["n_points"] == 201 and old1["grid_from"] == "result"
    late1 = got[("late1", "geometric.shc")]
    assert late1["calc"] == 2 and late1["wb_version"] == "26.11" and late1["kT_source"] == "engine_info.kT"
    assert got[("late3", "geometric.ahc")]["grid_from"] == "inputs"
    with db.session_factory()() as s:
        everything = T.audit(s, everything=True)
        only = T.audit(s, only_affected=True)
        s.rollback()
    assert ("late2", "not affected") in {(r["job_id"].rstrip("0"), r["verdict"]) for r in everything}
    assert {r["job_id"].rstrip("0") for r in only} == {"old1", "late1"}
    out = T.render(rows)
    assert out.splitlines()[0] == ",".join(T.COLUMNS) and "@" not in out          # users by id only
    assert "| job_id |" in T.render(rows, "md")
    assert T.summary(rows).startswith("6 WannierBerri AHC / SHC calculations listed: 2 affected (in 2 jobs), 1 to check")
    with db.session_factory()() as s:                                           # nothing was written
        assert {j.id: (j.status, dict(j.params)) for j in s.query(Job).all()} == before


def test_main_is_read_only(client, alice, env, capsys):
    """main() sets the transaction read-only: a write in it fails; the database stays writable afterwards."""
    import pytest
    from sqlalchemy import text
    from prayoga_server import db
    T = _tool()
    client.get("/api/me", headers=alice)
    assert T.main(["--format", "md"]) == 0
    out = capsys.readouterr()
    assert out.out.startswith("| job_id |") and "0 WannierBerri AHC / SHC calculations listed" in out.err
    assert "via prayoga_server.db" in out.err
    with db.session_factory()() as s:
        T.read_only(s)
        with pytest.raises(Exception):
            s.execute(text("UPDATE users SET name = 'x'"))
        s.rollback()
        if s.get_bind().dialect.name == "sqlite":
            s.execute(text("PRAGMA query_only = OFF"))
            s.rollback()
    client.get("/api/me", headers=alice)                                       # still writable for the app
    with db.session_factory()() as s:
        s.execute(text("UPDATE users SET name = name"))
        s.commit()


OLD_JOBS = """CREATE TABLE jobs (id VARCHAR(32) PRIMARY KEY, owner_id INTEGER, project_id VARCHAR(32), product VARCHAR(40),
kind VARCHAR(80), params JSON, status VARCHAR(20), progress FLOAT, message TEXT, metric FLOAT, result JSON,
error TEXT, log TEXT, queue VARCHAR(20), time_limit_s INTEGER, cancel_requested BOOLEAN, cpu_seconds FLOAT,
created_at DATETIME, started_at DATETIME, finished_at DATETIME)"""        # the pre-rename table (45f63f3): no heartbeat


def _old_server_db(tmp_path):
    """A database as a server from before the rename (prayog_server, 8 Oct - 18 Nov) left it: an old-engine AHC (no engine_info,
    so kT ignored) on the default grid, and the same on the recipe's even grid."""
    import json
    import sqlite3
    T = _tool()
    db = tmp_path / "prayog.db"  # COMPAT(prayog)
    con = sqlite3.connect(db)
    con.execute(OLD_JOBS)
    for jid, energies, when in (("old1", UNEVEN, "2026-10-20 12:00:00"), ("old2", EVEN, "2026-10-21 12:00:00")):
        params = {"model_file": "f", "calculations": [_calc(energies=energies, kT=0.02)]}
        result = {"results": [{"calculator": {"id": "geometric.ahc"}, "engine": "wannierberri",
                               "data": {"efermi": T.union_grid(energies), "sigma": [0.0] * len(T.union_grid(energies))}}]}
        con.execute("INSERT INTO jobs (id, owner_id, product, kind, status, created_at, params, result) "
                    "VALUES (?, 1, 'properties', 'properties.geometric', 'succeeded', ?, ?, ?)",
                    (jid.ljust(32, "0"), when, json.dumps(params), json.dumps(result)))
    con.commit()
    con.close()
    return db


def _pipe(tmp_path, env_extra, pythonpath=None):
    """The script as on a server: `python - --all < kt0_uneven_grids.py`, in a fresh interpreter, outside the
    repository, with only the given environment (no PRAYOGA_* settings, prayoga_server not importable)."""
    import subprocess
    import sys
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PRAYOGA_", "PRAYOG_", "PYTHONPATH"))}  # COMPAT(prayog)
    env.update(env_extra)
    if pythonpath:
        env["PYTHONPATH"] = str(pythonpath)
    with open(SCRIPT, "rb") as fh:
        return subprocess.run([sys.executable, "-", "--all"], stdin=fh, capture_output=True, text=True, env=env,
                              cwd=tmp_path, timeout=120)


def test_on_a_server_from_before_the_rename(tmp_path):
    """A server from before the rename (prayog_server, PRAYOG_DATABASE_URL, the old jobs table): the old-engine AHC on the
    default grid is affected, the even grid not. Through the old package's db.engine() and, without it, the URL."""
    db = _old_server_db(tmp_path)
    old_pkg = tmp_path / "site" / "prayog_server"  # COMPAT(prayog)
    old_pkg.mkdir(parents=True)
    (old_pkg / "__init__.py").write_text("")
    (old_pkg / "db.py").write_text("import os\nfrom sqlalchemy import create_engine\n"
                                   "def engine():\n    return create_engine(os.environ['PRAYOG_DATABASE_URL'])\n")  # COMPAT(prayog)
    url = f"sqlite:///{db.as_posix()}"
    for how, kw in (("prayog_server.db", {"pythonpath": tmp_path / "site"}), ("PRAYOG_DATABASE_URL", {})):  # COMPAT(prayog)
        r = _pipe(tmp_path, {"PRAYOG_DATABASE_URL": url}, **kw)  # COMPAT(prayog)
        assert r.returncode == 0, r.stderr
        lines = r.stdout.splitlines()
        assert lines[0].startswith("job_id,") and len(lines) == 3, r.stdout
        verdicts = {l.split(",")[0].rstrip("0"): l.split(",")[-1] for l in lines[1:]}
        assert verdicts == {"old1": "affected", "old2": "not affected"}, r.stdout
        assert f"database: sqlite via {how}" in r.stderr and "1 affected (in 1 jobs)" in r.stderr, r.stderr
    import sqlite3                                                           # read only: nothing changed
    assert sqlite3.connect(db).execute("SELECT count(*) FROM jobs").fetchone()[0] == 2


def test_without_a_database_it_says_where_to_run(tmp_path):
    r = _pipe(tmp_path, {})
    assert r.returncode != 0 and "run this inside the server's API container" in r.stderr
