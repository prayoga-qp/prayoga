# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Copy finished DFT and Wannier jobs out of a PRAYOGA server, for make_examples.py import.

Runs inside the server's API container (it reads the database and the file storage). From the repository root
(PowerShell or bash):

    docker compose -f deploy/docker-compose.local.yml cp tools/wannier_examples/export_server_runs.py api:/tmp/export_server_runs.py
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/export_server_runs.py /data/work/export gaas=<dft job>:<wannier job> fe=<dft>:<wannier>
    docker compose -f deploy/docker-compose.local.yml cp api:/data/work/export tools/wannier_examples/server_runs

Each NAME=DFT:WANNIER pair becomes <out>/<NAME>/ with dft/ and wannier/ (every file the job saved, under its stored
name), dft_job.json and wannier_job.json (kind, params, result, times). Nothing on the server is changed.
"""
import json
import os
import sys

# Run as documented (docker compose cp into /tmp, then exec): the API image keeps the server package in its working
# directory (/app), which is not on the path of a script started from /tmp.
for _d in (os.getcwd(), "/app"):
    if os.path.isdir(os.path.join(_d, "prayoga_server")) and _d not in sys.path:
        sys.path.insert(0, _d)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job, StoredFile
    from prayoga_server.storage import get_storage
    out, pairs = argv[0], argv[1:]
    storage = get_storage()
    with session_factory()() as db:
        for pair in pairs:
            name, ids = pair.split("=", 1)
            for part, job_id in zip(("dft", "wannier"), ids.split(":")):
                job = db.get(Job, job_id)
                if job is None or job.status != "succeeded":
                    raise SystemExit(f"{name}: job {job_id} not found or not succeeded")
                folder = os.path.join(out, name, part)
                os.makedirs(folder, exist_ok=True)
                files = db.query(StoredFile).filter(StoredFile.job_id == job_id, StoredFile.status == "ready").all()
                for f in files:
                    storage.download_to(f.key, os.path.join(folder, f.name))
                meta = {"id": job.id, "kind": job.kind, "params": job.params, "result": job.result,
                        "files": {f.id: f.name for f in files},
                        "started_at": job.started_at.isoformat() if job.started_at else None,
                        "finished_at": job.finished_at.isoformat() if job.finished_at else None}
                with open(os.path.join(out, name, f"{part}_job.json"), "w", encoding="utf-8") as fh:
                    json.dump(meta, fh, indent=1, default=str)
                size = sum(os.path.getsize(os.path.join(folder, f.name)) for f in files)
                print(f"{name}/{part}: {len(files)} files, {size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
