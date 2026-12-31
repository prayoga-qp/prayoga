# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Read-only audit: Properties AHC / SHC jobs on the WannierBerri engine that ran at kT = 0 on an uneven Fermi-energy
grid, and so carry values on the wrong energies.

Why: WannierBerri's Fermi-sea calculators without tetrahedra bin each state at ceil((E - E0) / dE) with
dE = Efermi[1] - Efermi[0], i.e. they take the Fermi energies as evenly spaced. Releases up to 26.10 do not check
(26.11 refuses). Properties build the energies as union1d(linspace(min, max, n), [0]) - uneven whenever 0 is not a
point of the linspace (the default -2 ... 2 eV, n = 200, is). Every value from the first irregular point on then
belongs to another energy (on the default grid: one step, 0.02 eV, above E_F). Exposed: every WannierBerri AHC / SHC
run of the old engine (7 Oct - 8 Nov 2026, commit 44a93fc6: it ignored kT and ran T = 0 on the list), and later runs
with kT (smearing) = 0. Runs with kT > 0 sum on an even fine grid and are not affected; the native engine and postw90
never were. PRAYOGA after step 4 of the WannierBerri separate program runs such lists on an even grid holding every
point (engines' uniform_energies).

The verdict comes from what each job ran, not from its date (a server may have run old code after 8 Nov): the
Fermi energies recorded in the result (data.efermi), else the inputs' grid; the kT the engine used (engine_info.kT,
recorded since 44a93fc6; a result without it is the old engine: kT = 0 whatever the input said). Verdicts:
  affected      kT = 0 and the grid is uneven: values from first_wrong_eV on are wrong - rerun
  not affected  kT > 0, or the grid is even
  check         not enough recorded (no result: queued / failed; or kT unknown) - look at the job

It only reads: one transaction, set read-only (PostgreSQL) / query_only (SQLite), rolled back at the end. Users are
named by id only (no e-mail: the output may be copied into reports). It needs no server code of a particular version:
it reads the `jobs` table with plain SQL (the same table and columns since Properties reached the server, 7 Oct 2026;
WannierBerri engine per calculation since 8 Oct) and takes the database from the server's own settings -
prayoga_server.db, else (a server from before the rename, 18-19 Nov 2026) prayog_server.db, else the URL in
PRAYOGA_DATABASE_URL (or, on a server from before the rename, PRAYOG_DATABASE_URL). Run it inside the API container -
the image does not contain tools/, so copy the script in first (tools/wb_audit/README.md; not piped into `python -`,
which hung from Windows PowerShell):

    # a server, from its repository folder (a server from before the rename: the same commands, compose project of
    # the old name, service "api"); copy the script there first (scp) when its checkout predates tools/wb_audit
    docker compose -f deploy/docker-compose.yml --env-file deploy/.env cp tools/wb_audit/kt0_uneven_grids.py api:/tmp/kt0_uneven_grids.py
    docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec -T api python -u /tmp/kt0_uneven_grids.py > kt0_audit.csv
    # local stack (Windows PowerShell; in 5.1 set the console to UTF-8 first, or non-ASCII text is mis-decoded)
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    docker compose -f deploy/docker-compose.local.yml cp tools/wb_audit/kt0_uneven_grids.py api:/tmp/kt0_uneven_grids.py
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/kt0_uneven_grids.py | Out-File -Encoding utf8 kt0_audit.csv

Options: --all (every WannierBerri AHC / SHC job, not only the selection below), --affected (only
the affected ones), --format md (a Markdown table instead of CSV), --from / --old-until (dates of the selection,
default 2026-10-07 / 2026-11-08). Selection: jobs created from --from to --old-until (inclusive), and later jobs that
asked for kT = 0 or that the old engine ran. A summary goes to standard error.
"""
from __future__ import annotations

import argparse
import csv
import datetime
import importlib
import io
import json
import os
import sys
import types

# Run as documented (docker compose cp into /tmp, then exec): the API image keeps the server package in its working
# directory (/app), which is not on the path of a script started from /tmp.
for _d in (os.getcwd(), "/app"):
    if os.path.isdir(os.path.join(_d, "prayoga_server")) and _d not in sys.path:
        sys.path.insert(0, _d)

CALCULATORS = ("geometric.ahc", "geometric.shc")
DEFAULT_ENERGIES = {"min": -2.0, "max": 2.0, "n": 200}        # hall.py's EnergyGrid default
COLUMNS = ["job_id", "created_utc", "status", "kind", "owner_id", "project_id", "calc", "calculator", "recipe",
           "wb_version", "kT_input", "kT_used", "kT_source", "grid", "n_points", "grid_from", "uneven",
           "first_wrong_eV", "verdict"]


def union_grid(e: dict) -> list:
    """Properties' Fermi energies: linspace(min, max, n) with E_F = 0 added (hall._grid), sorted, no duplicates."""
    lo, hi, n = float(e["min"]), float(e["max"]), int(e["n"])
    pts = [lo] if n == 1 else [lo + (hi - lo) * i / (n - 1) for i in range(n)]
    out = []
    for x in sorted(pts + [0.0]):
        if not out or abs(x - out[-1]) > 1e-12:
            out.append(x)
    return out


def first_irregular(E) -> int | None:
    """Index of the first energy that is not E0 + i * (E1 - E0) (the grid WannierBerri assumes), or None if the list
    is even. A list of one or two points is always even."""
    E = [float(x) for x in E]
    if len(E) <= 2:
        return None
    d = E[1] - E[0]
    tol = max(1e-9, 1e-6 * abs(d))
    for i, x in enumerate(E):
        if abs(x - (E[0] + i * d)) > tol:
            return i
    return None


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def rows_of_job(job) -> list:
    """One row per WannierBerri AHC / SHC calculation of a job (columns COLUMNS)."""
    params = job.params if isinstance(job.params, dict) else {}
    calcs = params.get("calculations")
    if not isinstance(calcs, list):
        return []
    results = (job.result or {}).get("results") if isinstance(job.result, dict) else None
    results = results if isinstance(results, list) else []
    out = []
    for i, c in enumerate(calcs):
        if not isinstance(c, dict) or c.get("calculator") not in CALCULATORS or c.get("engine") != "wannierberri":
            continue
        inputs = c.get("inputs") if isinstance(c.get("inputs"), dict) else {}
        if inputs.get("mode", "efermi") != "efermi":      # SHC against temperature: not a WannierBerri run
            continue
        r = results[i] if i < len(results) and isinstance(results[i], dict) else None
        if r is not None and (r.get("calculator") or {}).get("id", c["calculator"]) != c["calculator"]:
            r = None
        info = (r or {}).get("engine_info") or {}
        kT_input = _num(inputs.get("smearing"))
        if r is None:
            kT_used, src = None, "no result"
        elif "kT" in info:
            kT_used, src = _num(info["kT"]), "engine_info.kT"
        else:
            kT_used, src = 0.0, "old engine (kT ignored)"
        data = (r or {}).get("data") or {}
        E, grid_from = data.get("efermi"), "result"
        if not isinstance(E, list) or not E:
            e = inputs.get("energies")
            if isinstance(e, dict) and {"min", "max", "n"} <= set(e):
                E, grid_from = union_grid(e), "inputs"
            else:
                E, grid_from = union_grid(DEFAULT_ENERGIES), "default (inputs carry no grid)"
        E = [float(x) for x in E]
        k = first_irregular(E)
        if kT_used is None:
            verdict = "check" if k is not None else "not affected"
        elif kT_used == 0 and k is not None:
            verdict = "affected"
        else:
            verdict = "not affected"
        recipe = (r or {}).get("recipe") or params.get("recipe") or {}
        out.append({
            "job_id": job.id, "created_utc": job.created_at.strftime("%Y-%m-%d %H:%M") if job.created_at else "",
            "status": job.status, "kind": job.kind, "owner_id": job.owner_id, "project_id": job.project_id or "",
            "calc": i + 1, "calculator": c["calculator"],
            "recipe": (recipe.get("name") or recipe.get("id") or "") if isinstance(recipe, dict) else "",
            "wb_version": info.get("version") or "", "kT_input": "" if kT_input is None else kT_input,
            "kT_used": "" if kT_used is None else kT_used, "kT_source": src,
            "grid": f"{E[0]:g} .. {E[-1]:g}", "n_points": len(E), "grid_from": grid_from,
            "uneven": "yes" if k is not None else "no",
            "first_wrong_eV": "" if k is None else f"{E[k]:+.4f}", "verdict": verdict,
        })
    return out


def selected(row: dict, created: datetime.datetime | None, start: datetime.date, old_until: datetime.date) -> bool:
    """The jobs Sundeep asked for: created in the old engine's window, or later ones at kT = 0 (asked or run)."""
    day = created.date() if created else None
    if day is not None and start <= day <= old_until:
        return True
    return row["kT_input"] == 0.0 or row["kT_used"] == 0.0


QUERY = ("SELECT id, owner_id, project_id, product, kind, status, created_at, params, result FROM jobs "
         "WHERE product = 'properties' OR kind LIKE 'properties.%' ORDER BY created_at")


def _json(v):
    """A JSON column as read by plain SQL: a dict from PostgreSQL's drivers, a string from SQLite."""
    if isinstance(v, (bytes, bytearray)):
        v = v.decode("utf-8")
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return None
    return v


def _when(v):
    if isinstance(v, str):
        try:
            return datetime.datetime.fromisoformat(v.replace("Z", "").split("+")[0])
        except ValueError:
            return None
    return v


def jobs(conn):
    """The Properties jobs, oldest first, as objects with the Job model's attribute names (no ORM: any server version)."""
    from sqlalchemy import text
    for r in conn.execute(text(QUERY)).mappings():
        yield types.SimpleNamespace(id=r["id"], owner_id=r["owner_id"], project_id=r["project_id"], kind=r["kind"],
                                    status=r["status"], created_at=_when(r["created_at"]),
                                    params=_json(r["params"]), result=_json(r["result"]))


def audit(conn, everything=False, only_affected=False, start=datetime.date(2026, 10, 7),
          old_until=datetime.date(2026, 11, 8)) -> list:
    """``conn``: a SQLAlchemy Connection or Session on the server's database."""
    rows = []
    for job in jobs(conn):
        for row in rows_of_job(job):
            if not everything and not selected(row, job.created_at, start, old_until):
                continue
            if only_affected and row["verdict"] != "affected":
                continue
            rows.append(row)
    return rows


def dialect(conn) -> str:
    d = getattr(conn, "dialect", None)                   # a Connection
    return (d or conn.get_bind().dialect).name           # or a Session


def read_only(session) -> None:
    """Make the transaction read-only before the first query."""
    from sqlalchemy import text
    name = dialect(session)
    if name == "postgresql":
        session.execute(text("SET TRANSACTION READ ONLY"))
    elif name == "sqlite":
        session.execute(text("PRAGMA query_only = ON"))


def render(rows: list, fmt: str = "csv") -> str:
    if fmt == "md":
        lines = ["| " + " | ".join(COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
        lines += ["| " + " | ".join(str(r[c]).replace("|", "/") for c in COLUMNS) + " |" for r in rows]
        return "\n".join(lines) + "\n"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def summary(rows: list) -> str:
    n = {v: sum(r["verdict"] == v for r in rows) for v in ("affected", "check", "not affected")}
    jobs = sorted({r["job_id"] for r in rows if r["verdict"] == "affected"})
    return (f"{len(rows)} WannierBerri AHC / SHC calculations listed: {n['affected']} affected (in {len(jobs)} jobs), "
            f"{n['check']} to check, {n['not affected']} not affected.")


def server_engine():
    """The server's database engine: its own settings (renamed package first, then the pre-rename one), else the
    environment's URL. Returns (engine, where it came from)."""
    for mod in ("prayoga_server.db", "prayog_server.db"):          # COMPAT(prayog): servers from before the rename
        try:
            m = importlib.import_module(mod)
        except ImportError:
            continue
        return m.engine(), mod
    url = os.environ.get("PRAYOGA_DATABASE_URL") or os.environ.get("PRAYOG_DATABASE_URL")  # COMPAT(prayog)
    if not url:
        raise SystemExit("No server package (prayoga_server / prayog_server) and no PRAYOGA_DATABASE_URL / "  # COMPAT(prayog)
                         "PRAYOG_DATABASE_URL: run this inside the server's API container.")  # COMPAT(prayog)
    from sqlalchemy import create_engine
    return create_engine(url), ("PRAYOGA_DATABASE_URL" if os.environ.get("PRAYOGA_DATABASE_URL")
                                else "PRAYOG_DATABASE_URL")                  # COMPAT(prayog)


def main(argv=None, engine=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--all", action="store_true", help="every WannierBerri AHC / SHC job")
    ap.add_argument("--affected", action="store_true", help="only the affected calculations")
    ap.add_argument("--format", choices=("csv", "md"), default="csv")
    ap.add_argument("--from", dest="start", default="2026-10-07")
    ap.add_argument("--old-until", default="2026-11-08")
    a = ap.parse_args(argv)
    where = "given"
    if engine is None:
        engine, where = server_engine()
    with engine.connect() as conn:
        try:
            read_only(conn)
            rows = audit(conn, a.all, a.affected, datetime.date.fromisoformat(a.start),
                         datetime.date.fromisoformat(a.old_until))
        finally:
            conn.rollback()
            if dialect(conn) == "sqlite":                  # the pragma stays on the pooled connection otherwise
                from sqlalchemy import text
                conn.execute(text("PRAGMA query_only = OFF"))
                conn.rollback()
    sys.stdout.write(render(rows, a.format))
    sys.stderr.write(f"database: {engine.dialect.name} via {where}\n" + summary(rows) + "\n")
    return 0


if __name__ == "__main__":          # also when read from standard input: python - < this file
    sys.exit(main())
