# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Export the runs of the phonon illustrative projects (tools/dft_pilot/run_phonon_examples.py) for examples/dft/
(the folders dft-ph-si, dft-ph-mgo, dft-ph-fe and, by finite displacements, dft-ph-si-fd and dft-ph-mgo-fd are built
from the zip with make_phonon_examples.py once the runs are checked).

Runs inside the API container for the user who made the runs; writes /tmp/phonon-examples.zip with a folder per run
(its files - the phonons, ph.x's matrices and force constants, matdyn.x's files, for finite displacements phonopy's
file and the supercells' forces, the bands and projections, the run zip - its recipe and summary; for a run in parts, its last part) and the results of the run script
(phonon_examples.json):

    docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/export_phonon_examples.py api:/tmp/export_phonon_examples.py
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/export_phonon_examples.py --user you@example.org
    docker compose -f deploy/docker-compose.local.yml cp api:/tmp/phonon-examples.zip build/phonon-examples.zip
"""
import argparse
import json
import os
import sys
import zipfile

for _d in (os.getcwd(), "/app"):
    if os.path.isdir(os.path.join(_d, "prayoga_server")) and _d not in sys.path:
        sys.path.insert(0, _d)

NAMES = ("qe_phonons.json", "qe_ph_dyn.zip", "matdyn.freq", "matdyn.freq.gp", "matdyn.phdos", "qe_bands.xml",
         "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_projwfc_down", "provenance.json", "qe_run.zip",
         "qe_phonopy.yaml", "qe_fd_forces.zip")      # the last two: finite displacements (P4)
PROJECT = "Phonon examples"
SEEDS = ["ph_si", "ph_mgo", "ph_fe", "fd_si", "fd_mgo"]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--project", default=PROJECT)
    ap.add_argument("--only", default="", help="seeds, comma separated (default: those of "
                    f"{', '.join(SEEDS)} with a finished run)")
    ap.add_argument("--out", default="/tmp/phonon-examples.zip")
    args = ap.parse_args(argv)
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job, Project, StoredFile, User
    from prayoga_server.storage import get_storage
    st = get_storage()
    seeds = [x for x in args.only.split(",") if x] or SEEDS
    sizes = {}
    with session_factory()() as s, zipfile.ZipFile(args.out, "w", zipfile.ZIP_DEFLATED) as z:
        u = s.query(User).filter(User.email == args.user).first()
        if u is None:
            raise SystemExit(f"no user {args.user}")
        p = s.query(Project).filter(Project.owner_id == u.id, Project.product == "dft",
                                    Project.name == args.project).first()
        if p is None:
            raise SystemExit(f"no DFT project {args.project!r}")
        newest = {}                                      # the newest run of each seed that has its phonons
        for j in s.query(Job).filter(Job.project_id == p.id, Job.status == "succeeded").order_by(Job.created_at).all():
            res = j.result or {}
            if (res.get("qe_files") or {}).get("qe_phonons.json"):
                newest[res.get("seed") or (j.params or {}).get("seed") or ""] = j
        if not args.only:
            seeds = [x for x in seeds if x in newest]
        missing = [x for x in seeds if x not in newest]
        if missing or not seeds:
            raise SystemExit(f"no finished run with phonons: {', '.join(missing or SEEDS)} - run "
                             "tools/dft_pilot/run_phonon_examples.py first")
        for seed in seeds:
            j = newest[seed]
            files = (j.result or {}).get("qe_files") or {}
            for name in NAMES:
                f = s.get(StoredFile, files.get(name) or "")
                if f is None or f.status != "ready":
                    continue
                data = st.get_bytes(f.key)
                z.writestr(f"{seed}/{name}", data)
                sizes[f"{seed}/{name}"] = len(data)
            res = j.result or {}
            recipe = res.get("relaxed_recipe") or (j.params or {}).get("recipe")
            z.writestr(f"{seed}/recipe.json", json.dumps(recipe, indent=1))
            z.writestr(f"{seed}/summary.json", json.dumps({"job_id": j.id, "seed": seed, "qe": res.get("qe"),
                                                           "meta": res.get("meta"), "warnings": res.get("warnings"),
                                                           "phonon_part": res.get("phonon_part")}, indent=1))
            print(f"{seed}: {j.id} ({len(files)} files)", file=sys.stderr)
        res = s.query(StoredFile).filter(StoredFile.project_id == p.id, StoredFile.name == "phonon_examples.json") \
            .order_by(StoredFile.created_at.desc()).first()
        if res is None:
            raise SystemExit("no phonon_examples.json in the project: run tools/dft_pilot/run_phonon_examples.py first")
        z.writestr("results.json", st.get_bytes(res.key))
    big = sorted(sizes.items(), key=lambda kv: -kv[1])[:8]
    print("largest: " + ", ".join(f"{k} {v / 1e6:.1f} MB" for k, v in big), file=sys.stderr)
    print(f"written {args.out} ({os.path.getsize(args.out) / 1e6:.1f} MB)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
