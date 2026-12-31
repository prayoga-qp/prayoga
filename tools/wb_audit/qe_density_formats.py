# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Read-only audit: the format of every stored QE charge density (`*qe_density.zip`) on a server, .dat or .hdf5.

Why: Quantum ESPRESSO built without HDF5 (the QE worker image since QE was compiled from its source, QE_LIBXC=1)
reads only charge-density.dat; conda-forge's QE (built with HDF5: the images before that, and QE_LIBXC=0) reads
only charge-density.hdf5. A DFT run's density is reused by bands / DOS runs from it and by Wannier runs, so after a
server upgrade that changes the QE build, the old densities are in the other format. PRAYOGA from 29 Nov 2026
converts them when they are restored (prayoga_dft.qe_density); this audit says how many there are, and so whether a
one-off conversion pass at the migration is worth it (`python -m prayoga_dft.qe_density --to dat` on copies).

It only reads: the `files` table (plain SQL, one read-only transaction, rolled back) and each zip's list of names
from the server's storage (local folder or S3). Users are named by id only. It needs no server code of a particular
version: the database and the storage come from prayoga_server (else from the package of a server from before the
rename). Run it inside the API container - the image does not contain tools/, so copy the script in first
(tools/wb_audit/README.md):

    docker compose -f deploy/docker-compose.yml --env-file deploy/.env cp tools/wb_audit/qe_density_formats.py api:/tmp/qe_density_formats.py
    docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec -T api python -u /tmp/qe_density_formats.py > densities.csv
    # local stack (Windows PowerShell)
    docker compose -f deploy/docker-compose.local.yml cp tools/wb_audit/qe_density_formats.py api:/tmp/qe_density_formats.py
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/qe_density_formats.py | Out-File -Encoding utf8 densities.csv

Options: --format md. A summary goes to standard error. The QE worker's own format:

    docker compose -f deploy/docker-compose.yml --env-file deploy/.env --profile qe exec -T worker-qe sh -c 'ldd "$(command -v pw.x)" | grep -c libhdf5'

(0: reads .dat; 1 or more: reads .hdf5.)
"""
from __future__ import annotations

import argparse
import csv
import importlib
import io
import sys
import zipfile
import os

# Run as documented (docker compose cp into /tmp, then exec): the API image keeps the server package in its working
# directory (/app), which is not on the path of a script started from /tmp.
for _d in (os.getcwd(), "/app"):
    if os.path.isdir(os.path.join(_d, "prayoga_server")) and _d not in sys.path:
        sys.path.insert(0, _d)

COLUMNS = ["file_id", "created_utc", "owner_id", "project_id", "job_id", "kind", "size", "prefix", "format"]


def _server(part: str):
    for pkg in ("prayoga_server", "prayog_server"):              # COMPAT(prayog): servers from before the rename
        try:
            return importlib.import_module(f"{pkg}.{part}"), pkg
        except ImportError:
            continue
    raise SystemExit("No server package (prayoga_server / prayog_server): run this inside the server's API container.")  # COMPAT(prayog)


def zip_format(data: bytes):
    """(prefix, 'dat' / 'hdf5' / 'none' / 'both' / 'unreadable: ...') of a qe_density.zip's bytes."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = z.namelist()
    except (zipfile.BadZipFile, OSError) as exc:
        return "", f"unreadable: {exc}"
    tops = {n.split("/", 1)[0] for n in names}
    prefix = next(iter(tops))[:-len(".save")] if len(tops) == 1 and next(iter(tops)).endswith(".save") else ""
    base = {n.rsplit("/", 1)[-1] for n in names}
    have = [f for f, name in (("dat", "charge-density.dat"), ("hdf5", "charge-density.hdf5")) if name in base]
    return prefix, (have[0] if len(have) == 1 else ("both" if have else "none"))


def audit(conn, storage) -> list:
    from sqlalchemy import text
    rows = []
    q = text("SELECT id, created_at, owner_id, project_id, job_id, kind, size, key FROM files "
             "WHERE name LIKE '%qe_density.zip' AND status = 'ready' ORDER BY created_at")
    for fid, created, owner, project, job, kind, size, key in conn.execute(q):
        try:
            prefix, fmt = zip_format(storage.get_bytes(key))
        except Exception as exc:  # noqa: BLE001  (a missing object is a finding, not a stop)
            prefix, fmt = "", f"unreadable: {type(exc).__name__}"
        rows.append({"file_id": fid, "created_utc": str(created)[:19], "owner_id": owner, "project_id": project or "",
                     "job_id": job or "", "kind": kind, "size": size, "prefix": prefix, "format": fmt})
    return rows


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


def summary(rows: list) -> str:
    n: dict = {}
    for r in rows:
        k = r["format"] if not r["format"].startswith("unreadable") else "unreadable"
        n[k] = n.get(k, 0) + 1
    span = f", {rows[0]['created_utc'][:10]} .. {rows[-1]['created_utc'][:10]}" if rows else ""
    by = {}
    for r in rows:
        by.setdefault(r["format"], []).append(r["created_utc"][:10])
    dates = "; ".join(f"{k}: {min(v)} .. {max(v)}" for k, v in sorted(by.items()))
    return (f"{len(rows)} stored charge densities{span}: " + ", ".join(f"{v} {k}" for k, v in sorted(n.items()))
            + (f" ({dates})" if dates else ""))


def main(argv=None, conn=None, storage=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--format", choices=("csv", "md"), default="csv")
    a = ap.parse_args(argv)
    if conn is None:
        db, pkg = _server("db")
        st, _ = _server("storage")
        storage = st.get_storage()
        with db.engine().connect() as c:
            try:
                from sqlalchemy import text
                if c.dialect.name == "postgresql":
                    c.execute(text("SET TRANSACTION READ ONLY"))
                rows = audit(c, storage)
            finally:
                c.rollback()
        sys.stderr.write(f"server package: {pkg}\n")
    else:
        rows = audit(conn, storage)
    sys.stdout.write(render(rows, a.format))
    sys.stderr.write(summary(rows) + "\n")
    return 0


if __name__ == "__main__":          # also when read from standard input: python - < this file
    sys.exit(main())
