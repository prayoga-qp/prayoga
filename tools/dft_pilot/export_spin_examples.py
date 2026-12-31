# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Export the runs of the spin-texture illustrative projects (tools/dft_pilot/run_spin_examples.py) for examples/dft/
(tools/dft_pilot/make_spin_examples.py builds the folders from the zip).

Runs inside the API container for the user who made the runs; writes /tmp/spin-examples.zip with a folder per run (its
files, recipe and summary) and the results of the run script (spin_examples.json):

    docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/export_spin_examples.py api:/tmp/export_spin_examples.py
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/export_spin_examples.py --user you@example.org
    docker compose -f deploy/docker-compose.local.yml cp api:/tmp/spin-examples.zip build/spin-examples.zip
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

NAMES = ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_projwfc_down", "provenance.json",
         "qe_spin_texture.json", "qe_spin.1", "qe_spin.2", "qe_spin.3")
PROJECT = "Spin texture examples"
SEEDS = ["wse2_mono", "mosse_janus", "mos2_bi3r", "mos2_bi2h", "wse2_bi2h", "bitei", "bitei_map"]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--project", default=PROJECT)
    ap.add_argument("--out", default="/tmp/spin-examples.zip")
    args = ap.parse_args(argv)
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job, Project, StoredFile, User
    from prayoga_server.storage import get_storage
    st = get_storage()
    sizes = {}
    with session_factory()() as s, zipfile.ZipFile(args.out, "w", zipfile.ZIP_DEFLATED) as z:
        u = s.query(User).filter(User.email == args.user).first()
        if u is None:
            raise SystemExit(f"no user {args.user}")
        p = s.query(Project).filter(Project.owner_id == u.id, Project.product == "dft",
                                    Project.name == args.project).first()
        if p is None:
            raise SystemExit(f"no DFT project {args.project!r}")
        newest = {}
        for j in s.query(Job).filter(Job.project_id == p.id, Job.status == "succeeded").order_by(Job.created_at).all():
            newest[(j.result or {}).get("seed") or (j.params or {}).get("seed") or ""] = j
        missing = [x for x in SEEDS if x not in newest]
        if missing:
            raise SystemExit(f"no finished run {', '.join(missing)}: run tools/dft_pilot/run_spin_examples.py first")
        for seed in SEEDS:
            j = newest[seed]
            files = (j.result or {}).get("qe_files") or {}
            for name in NAMES:
                f = s.get(StoredFile, files.get(name) or "")
                if f is None or f.status != "ready":
                    continue
                data = st.get_bytes(f.key)
                z.writestr(f"{seed}/{name}", data)
                sizes[f"{seed}/{name}"] = len(data)
            recipe = (j.result or {}).get("relaxed_recipe") or (j.params or {}).get("recipe")
            z.writestr(f"{seed}/recipe.json", json.dumps(recipe, indent=1))
            z.writestr(f"{seed}/summary.json", json.dumps({"job_id": j.id, "seed": seed, "qe": (j.result or {}).get("qe"),
                                                           "meta": (j.result or {}).get("meta"),
                                                           "warnings": (j.result or {}).get("warnings")}, indent=1))
            print(f"{seed}: {j.id} ({len(files)} files)", file=sys.stderr)
        res = s.query(StoredFile).filter(StoredFile.project_id == p.id, StoredFile.name == "spin_examples.json") \
            .order_by(StoredFile.created_at.desc()).first()
        if res is None:
            raise SystemExit("no spin_examples.json in the project: run tools/dft_pilot/run_spin_examples.py first")
        z.writestr("results.json", st.get_bytes(res.key))
    big = sorted(sizes.items(), key=lambda kv: -kv[1])[:8]
    print("largest: " + ", ".join(f"{k} {v / 1e6:.1f} MB" for k, v in big), file=sys.stderr)
    print(f"written {args.out} ({os.path.getsize(args.out) / 1e6:.1f} MB)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
