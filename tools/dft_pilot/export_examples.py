# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Export the G-6 pilot runs as the data of the "DFT - Illustrative Projects" (examples/dft/<id>/).

Runs inside the API container, like run_pilot.py, for the user who ran the pilot; takes the newest finished run of each
material (seed g6_<id>) in that user's project "G-6 pilot" and writes, per material, the run's files (SKFitter's QE
files, the density of states, the provenance record, the run zip), its recipe and its summary into
/tmp/dft-examples.zip:

    docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/export_examples.py api:/tmp/export_examples.py
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/export_examples.py --user you@example.org
    docker compose -f deploy/docker-compose.local.yml cp api:/tmp/dft-examples.zip build/dft-examples.zip
"""
import argparse
import json
import os
import sys
import zipfile

# Run as documented (docker compose cp into /tmp, then exec): the API image keeps the server package in its working
# directory (/app), which is not on the path of a script started from /tmp.
for _d in (os.getcwd(), "/app"):
    if os.path.isdir(os.path.join(_d, "prayoga_server")) and _d not in sys.path:
        sys.path.insert(0, _d)

NAMES = ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_projwfc_down", "qe_dos.json",
         "provenance.json", "qe_run.zip")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--project", default="G-6 pilot")
    ap.add_argument("--out", default="/tmp/dft-examples.zip")
    args = ap.parse_args(argv)
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job, Project, StoredFile, User
    from prayoga_server.storage import get_storage
    st = get_storage()
    with session_factory()() as s:
        u = s.query(User).filter(User.email == args.user).first()
        if u is None:
            raise SystemExit(f"no user {args.user}")
        p = s.query(Project).filter(Project.owner_id == u.id, Project.product == "dft", Project.name == args.project) \
            .first()
        if p is None:
            raise SystemExit(f"no DFT project {args.project!r} of {args.user}")
        jobs = s.query(Job).filter(Job.project_id == p.id, Job.status == "succeeded").order_by(Job.created_at).all()
        newest = {}
        for j in jobs:
            seed = (j.result or {}).get("seed") or (j.params or {}).get("seed") or ""
            if seed.startswith("g6_"):
                newest[seed[3:]] = j                      # the last one wins
        with zipfile.ZipFile(args.out, "w", zipfile.ZIP_DEFLATED) as z:
            for mid, j in sorted(newest.items()):
                files = (j.result or {}).get("qe_files") or {}
                for name in NAMES:
                    f = s.get(StoredFile, files.get(name) or "")
                    if f is None or f.status != "ready":
                        continue
                    z.writestr(f"{mid}/{name}", st.get_bytes(f.key))
                z.writestr(f"{mid}/recipe.json", json.dumps((j.params or {}).get("recipe"), indent=1))
                z.writestr(f"{mid}/summary.json", json.dumps({"job_id": j.id, "seed": (j.result or {}).get("seed"),
                                                              "qe": (j.result or {}).get("qe"),
                                                              "meta": (j.result or {}).get("meta"),
                                                              "warnings": (j.result or {}).get("warnings")}, indent=1))
                print(f"{mid}: {j.id} ({len(files)} files)", file=sys.stderr)
    print(f"written {args.out} ({os.path.getsize(args.out) / 1e6:.1f} MB)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
