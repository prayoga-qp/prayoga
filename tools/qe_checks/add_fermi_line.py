# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Rescue for a QE job running from an SCF that stopped unconverged (from_run): pw.x then printed no "the Fermi energy
is" line in qe_scf.out, and the runner of PRAYOGA before 2026-11-03 fails at the very end ("no Fermi energy in
qe_scf.out") although the bands are done. This adds that line to the job's own copy of qe_scf.out, with the Fermi
energy pw.x wrote into the SCF's XML (data-file-schema.xml, kept with the density). The running job is not touched
otherwise and need not be restarted.

Runs inside the QE worker (it reads the work folder there):

    docker compose -f deploy/docker-compose.local.yml cp tools/qe_checks/add_fermi_line.py worker-qe:/tmp/add_fermi_line.py
    docker compose -f deploy/docker-compose.local.yml exec -T worker-qe python -u /tmp/add_fermi_line.py <job id>

Add --dry-run to only show what it would do.
"""
import glob
import os
import re
import sys
import xml.etree.ElementTree as ET

HARTREE_EV = 27.211386245988


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    dry = "--dry-run" in argv
    if len(args) != 1:
        raise SystemExit("usage: add_fermi_line.py <job id> [--dry-run]")
    job = args[0]
    root = os.environ.get("PRAYOGA_WORK_DIR", "/data/work")
    dirs = [d for d in glob.glob(os.path.join(root, f"job_{job}_*", "qe")) if os.path.isdir(d)]
    if not dirs:
        raise SystemExit(f"no work folder for job {job} under {root} (is it running on this worker?)")
    for work in dirs:
        scf = os.path.join(work, "qe_scf.out")
        if not os.path.isfile(scf):
            print(f"{work}: no qe_scf.out")
            continue
        text = open(scf, encoding="utf-8", errors="replace").read()
        if re.search(r"the Fermi energy is\s+[-\d.]+\s*ev", text):
            print(f"{work}: qe_scf.out already has a Fermi energy - nothing to do")
            continue
        xmls = sorted(glob.glob(os.path.join(work, "qe_scratch", "*.save", "data-file-schema.xml")))
        ef = None
        for x in xmls:
            try:
                v = ET.parse(x).getroot().findtext("output/band_structure/fermi_energy")
            except ET.ParseError:
                continue
            if v:
                ef = float(v) * HARTREE_EV
                print(f"{work}: Fermi energy {ef:.4f} eV from {os.path.relpath(x, work)}")
                break
        if ef is None:
            raise SystemExit(f"{work}: no fermi_energy in {xmls or 'any data-file-schema.xml'}")
        line = (f"\n     the Fermi energy is {ef:14.4f} ev\n"
                "     (added by tools/qe_checks/add_fermi_line.py: from the XML of the unconverged SCF)\n")
        if dry:
            print(f"{work}: would add to qe_scf.out:{line}")
        else:
            with open(scf, "a", encoding="utf-8") as fh:
                fh.write(line)
            print(f"{work}: added to qe_scf.out:{line}")


if __name__ == "__main__":
    main(sys.argv[1:])
