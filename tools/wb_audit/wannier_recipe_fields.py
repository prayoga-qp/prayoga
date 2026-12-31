# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Read-only check: which Wannier recipes the strict reader (from wannier-strict, 1 Dec 2026) would refuse for an
unknown top-level field, and which field.

Why: until then the Wannier reader ignored a field it did not know (a misspelt `windos:` was dropped without a word);
now normalize() refuses it ("unknown field 'windos' (fields: format, version, ...)"). A server keeps the recipe of
every Wannier job (jobs.params.recipe) and uses it again for "more iterations", "Files for postw90 / WannierBerri" and
"the model again"; recipe files kept elsewhere are read again when opened. This lists the ones that will be refused,
before the upgrade, so they can be fixed (or the field dropped) first.

It only reads. It needs no PRAYOGA code: the list of fields is its own copy of prayoga_wannier.recipe.FIELDS
(server/tests checks they agree). A recipe is any JSON / YAML object whose `format` ends in `wannier-recipe`, at any
depth (a job's params, a project export, a run's recipe.json); `.zip` files are opened and their JSON / YAML members
read. Two ways to run it:

    # a folder (recursively): recipe files, exports, run zips
    python tools/wb_audit/wannier_recipe_fields.py --folder "H:/Shared drives/Research Data/EuMn2Bi2"
    # a server's stored Wannier jobs (jobs table, product 'wannier'), in the API container: copy the script in, then
    # run it (tools/wb_audit/README.md; a server from before the rename: the same commands, its compose project)
    docker compose -f deploy/docker-compose.yml --env-file deploy/.env cp tools/wb_audit/wannier_recipe_fields.py api:/tmp/wannier_recipe_fields.py
    docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec -T api python -u /tmp/wannier_recipe_fields.py --server > wannier_recipes.csv
    # Windows PowerShell (5.1: set the console to UTF-8 first)
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    docker compose -f deploy/docker-compose.local.yml cp tools/wb_audit/wannier_recipe_fields.py api:/tmp/wannier_recipe_fields.py
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/wannier_recipe_fields.py --server --all | Out-File -Encoding utf8 wannier_recipes.csv

Output: CSV (or --format md) of the recipes that would be refused - where (file, zip member or job id), the path of the
recipe inside it, its seed, the unknown fields; --all lists the accepted ones too. A summary (how many read, accepted,
refused; the allowed fields) goes to standard error. The exit status is 0 either way (a report, not a test).
"""
from __future__ import annotations

import argparse
import csv
import importlib
import io
import json
import os
import sys
import zipfile

# Run as documented (docker compose cp into /tmp, then exec): the API image keeps the server package in its working
# directory (/app), which is not on the path of a script started from /tmp.
for _d in (os.getcwd(), "/app"):
    if os.path.isdir(os.path.join(_d, "prayoga_server")) and _d not in sys.path:
        sys.path.insert(0, _d)

# prayoga_wannier.recipe.FIELDS (wannier-strict): the top-level fields a Wannier recipe may have
FIELDS = ("format", "version", "seed", "source", "mesh", "spin", "scdm", "projections", "num_wann", "num_bands",
          "exclude_bands", "windows", "iterations", "options", "extra", "postw90")
COLUMNS = ["where", "member", "path", "seed", "verdict", "unknown_fields"]
TEXT_EXT = (".json", ".yaml", ".yml")
MAX_BYTES = 50_000_000                     # larger text files are not recipes (models, band files): skipped


def is_recipe(obj) -> bool:
    return isinstance(obj, dict) and str(obj.get("format", "")).endswith("wannier-recipe")


def recipes_in(obj, path="$"):
    """(path, recipe) for every Wannier recipe in a parsed JSON / YAML value, at any depth."""
    if is_recipe(obj):
        yield path, obj
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from recipes_in(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from recipes_in(v, f"{path}[{i}]")


def unknown(recipe: dict) -> list:
    return sorted(str(k) for k in recipe if k not in FIELDS)


def row(where, member, path, recipe) -> dict:
    bad = unknown(recipe)
    return {"where": where, "member": member, "path": path, "seed": str(recipe.get("seed", "")),
            "verdict": "refused" if bad else "accepted", "unknown_fields": " ".join(bad)}


def parse(name: str, data: bytes):
    """A JSON or YAML text, or None (not text, or not parseable)."""
    if b"wannier-recipe" not in data:
        return None
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    try:
        if name.lower().endswith(".json"):
            return json.loads(text)
        import yaml
        return yaml.safe_load(text)
    except Exception:  # noqa: BLE001  (a broken file is not a recipe this check can judge)
        return None


MAX_ZIP = 1_000_000_000                    # a zip inside a zip is read into memory up to this size


def scan_zip(where, member, z, rows, depth=0):
    """The JSON / YAML members of an open zip (and of the zips inside it, two levels deep)."""
    for info in z.infolist():
        name = info.filename
        if info.is_dir():
            continue
        inner = f"{member}!{name}" if member else name
        low = name.lower()
        if low.endswith(".zip") and depth < 2 and info.file_size <= MAX_ZIP:
            try:
                with zipfile.ZipFile(io.BytesIO(z.read(info))) as nested:
                    scan_zip(where, inner, nested, rows, depth + 1)
            except zipfile.BadZipFile:
                pass
        elif low.endswith(TEXT_EXT) and info.file_size <= MAX_BYTES:
            scan_bytes(where, inner, name, z.read(info), rows)


def scan_bytes(where, member, name, data, rows):
    obj = parse(name, data)
    for path, rec in recipes_in(obj) if obj is not None else ():
        rows.append(row(where, member, path, rec))


def scan_folder(folder: str) -> list:
    rows: list = []
    for root, _, files in os.walk(folder):
        for fn in sorted(files):
            p = os.path.join(root, fn)
            where = os.path.relpath(p, folder)
            low = fn.lower()
            try:
                if low.endswith(".zip"):
                    with zipfile.ZipFile(p) as z:          # read member by member: project exports run to GBs
                        scan_zip(where, "", z, rows)
                elif low.endswith(TEXT_EXT) and os.path.getsize(p) <= MAX_BYTES:
                    with open(p, "rb") as fh:
                        scan_bytes(where, "", fn, fh.read(), rows)
            except (OSError, zipfile.BadZipFile):
                continue
    return rows


# -- a server's jobs ---------------------------------------------------------------------------------------------
QUERY = "SELECT id, owner_id, project_id, kind, status, created_at, params FROM jobs WHERE product = 'wannier' " \
        "ORDER BY created_at"


def _json(v):
    if isinstance(v, (bytes, bytearray)):
        v = v.decode("utf-8")
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return None
    return v


def scan_server(conn) -> list:
    from sqlalchemy import text
    rows = []
    for r in conn.execute(text(QUERY)).mappings():
        where = f"job {r['id']} ({r['kind']}, {r['status']}, owner {r['owner_id']}, {str(r['created_at'])[:10]})"
        for path, rec in recipes_in(_json(r["params"]) or {}, "params"):
            rows.append(row(where, "", path, rec))
    return rows


def server_connection():
    for mod in ("prayoga_server.db", "prayog_server.db"):        # COMPAT(prayog): servers from before the rename
        try:
            return importlib.import_module(mod).engine().connect(), mod
        except ImportError:
            continue
    url = os.environ.get("PRAYOGA_DATABASE_URL") or os.environ.get("PRAYOG_DATABASE_URL")  # COMPAT(prayog)
    if not url:
        raise SystemExit("--server: run this inside the server's API container (no server package or database URL)")
    from sqlalchemy import create_engine
    return create_engine(url).connect(), "database URL"


def read_only(conn) -> None:
    from sqlalchemy import text
    name = conn.dialect.name
    if name == "postgresql":
        conn.execute(text("SET TRANSACTION READ ONLY"))
    elif name == "sqlite":
        conn.execute(text("PRAGMA query_only = ON"))


def render(rows: list, fmt: str) -> str:
    if fmt == "md":
        out = ["| " + " | ".join(COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
        out += ["| " + " | ".join(str(r[c]) for c in COLUMNS) + " |" for r in rows]
        return "\n".join(out) + "\n"
    buf = io.StringIO()
    w = csv.DictWriter(buf, COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def summary(rows: list, source: str) -> str:
    bad = [r for r in rows if r["verdict"] == "refused"]
    fields = sorted({f for r in bad for f in r["unknown_fields"].split()})
    return (f"{source}: {len(rows)} Wannier recipes read, {len(rows) - len(bad)} accepted, {len(bad)} would be "
            f"refused" + (f" (unknown fields: {', '.join(fields)})" if fields else "") +
            f".\nAllowed top-level fields: {', '.join(FIELDS)}")


def main(argv=None, conn=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    where = ap.add_mutually_exclusive_group(required=conn is None)
    where.add_argument("--folder", help="a folder to read recursively (recipe files, exports, zips)")
    where.add_argument("--server", action="store_true", help="the server's stored Wannier jobs (in the API container)")
    ap.add_argument("--all", action="store_true", help="list the accepted recipes too")
    ap.add_argument("--format", choices=("csv", "md"), default="csv")
    a = ap.parse_args(argv)
    if a.folder:
        rows, source = scan_folder(a.folder), a.folder
    else:
        own = conn is None
        if own:
            conn, source = server_connection()
        else:
            source = "the given database"
        try:
            read_only(conn)
            rows = scan_server(conn)
        finally:
            conn.rollback()
            if conn.dialect.name == "sqlite":
                from sqlalchemy import text
                conn.execute(text("PRAGMA query_only = OFF"))
                conn.rollback()
            if own:
                conn.close()
    shown = rows if a.all else [r for r in rows if r["verdict"] == "refused"]
    sys.stdout.write(render(shown, a.format))
    sys.stderr.write(summary(rows, source) + "\n")
    return 0


if __name__ == "__main__":          # also when read from standard input: python - --server < this file
    sys.exit(main())
