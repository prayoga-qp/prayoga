# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Pin the format of bands.x's spin expectation files (lsigma) for the spin-texture feature (ST-1).

A WSe2 monolayer with spin-orbit coupling (PseudoDojo FR files from the server's library): pw.x SCF, pw.x bands
on a short path G-M-K-G-K', then bands.x with lsigma(1:3) = .true. It lists every file bands.x wrote with its size and
prints the first lines of each, the end of bands.x's output and the k-points of the bands run, and leaves everything in
/tmp/bandsx_check (copy it out for the reader's tests). Low cutoffs: this checks file formats, not physics.
Runs inside the QE worker container, in a few minutes:

    docker compose -f deploy/docker-compose.local.yml --profile qe cp tools/qe_checks/bands_x_format.py worker-qe:/tmp/bands_x_format.py
    docker compose -f deploy/docker-compose.local.yml --profile qe exec -T worker-qe python -u /tmp/bands_x_format.py
    docker compose -f deploy/docker-compose.local.yml --profile qe cp worker-qe:/tmp/bandsx_check build/bandsx_check
"""
import glob
import os
import shutil
import subprocess
import sys

WORK = "/tmp/bandsx_check"
PSEUDO_DIRS = ["/srv/pseudo"]
FILES = {"W": "W.dojo04-pbe-fr.upf", "Se": "Se.dojo04-pbe-fr.upf"}


def find_pseudo(name):
    for d in PSEUDO_DIRS:
        hits = glob.glob(os.path.join(d, "**", name), recursive=True)
        if hits:
            return hits[0]
    sys.exit(f"{name} not found under {PSEUDO_DIRS}: install the PseudoDojo FR library (tools/qe_pseudo)")


def program(name):
    for d in (os.environ.get("PRAYOGA_QE_BIN_DIR", ""), "/opt/qe/bin"):
        p = os.path.join(d, name) if d else ""
        if p and os.path.isfile(p):
            return p
    p = shutil.which(name)
    if not p:
        sys.exit(f"{name} not found (PATH, /opt/qe/bin)")
    return p


CELL = """CELL_PARAMETERS angstrom
  3.282 0.0 0.0
  -1.641 2.842295 0.0
  0.0 0.0 20.0
ATOMIC_SPECIES
  W 183.84 {W}
  Se 78.971 {Se}
ATOMIC_POSITIONS crystal
  W 0.6666666667 0.3333333333 0.5
  Se 0.3333333333 0.6666666667 0.5836
  Se 0.3333333333 0.6666666667 0.4164
"""


def pw_input(calc, nbnd=None):
    sys_extra = f"  nbnd = {nbnd}\n" if nbnd else ""
    k = ("K_POINTS automatic\n  9 9 1 0 0 0\n" if calc == "scf" else
         "K_POINTS crystal_b\n  5\n  0.0 0.0 0.0 6 ! G\n  0.5 0.0 0.0 4 ! M\n  0.3333333333 0.3333333333 0.0 6 ! K\n"
         "  0.0 0.0 0.0 6 ! G\n  -0.3333333333 -0.3333333333 0.0 1 ! K'\n")
    return (f"&CONTROL\n  calculation = '{calc}'\n  prefix = 'wse2'\n  outdir = './tmp'\n  pseudo_dir = './pseudo'\n/\n"
            f"&SYSTEM\n  ibrav = 0\n  nat = 3\n  ntyp = 2\n  ecutwfc = 40\n  ecutrho = 160\n  noncolin = .true.\n"
            f"  lspinorb = .true.\n  occupations = 'smearing'\n  smearing = 'mv'\n  degauss = 0.01\n{sys_extra}/\n"
            f"&ELECTRONS\n  conv_thr = 1.0d-8\n/\n" + CELL + k)


def run(cmd, out, env):
    print("$", " ".join(cmd), ">", out, flush=True)
    with open(os.path.join(WORK, out), "w") as fh:
        rc = subprocess.call(cmd, stdout=fh, stderr=subprocess.STDOUT, cwd=WORK, env=env)
    if rc != 0:
        print(open(os.path.join(WORK, out)).read()[-3000:])
        sys.exit(f"{cmd[-1]} failed (exit code {rc})")


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(os.path.join(WORK, "pseudo"))
    names = {el: os.path.basename(find_pseudo(f)) for el, f in FILES.items()}
    for el, f in FILES.items():
        shutil.copy(find_pseudo(f), os.path.join(WORK, "pseudo", names[el]))
    cell = {"W": names["W"], "Se": names["Se"]}
    with open(os.path.join(WORK, "scf.in"), "w") as fh:
        fh.write(pw_input("scf").format(**cell))
    with open(os.path.join(WORK, "bands.in"), "w") as fh:
        fh.write(pw_input("bands", nbnd=40).format(**cell))
    with open(os.path.join(WORK, "spin_bands.in"), "w") as fh:
        fh.write("&BANDS\n  prefix = 'wse2'\n  outdir = './tmp'\n  filband = 'qe_spin'\n  lsigma(1) = .true.\n"
                 "  lsigma(2) = .true.\n  lsigma(3) = .true.\n  lsym = .false.\n  no_overlap = .true.\n/\n")
    env = dict(os.environ, OMP_NUM_THREADS="1", OMPI_MCA_rmaps_base_oversubscribe="true",
               PRTE_MCA_rmaps_default_mapping_policy=":oversubscribe")
    # few processes by default: a check that must not compete with a real run in the same worker (all its cores)
    n = max(1, int(os.environ.get("BANDSX_NPROCS") or 2))
    mpi = ["mpirun", "-np", str(n)] if n > 1 and shutil.which("mpirun") else []
    pw, bx = program("pw.x"), program("bands.x")
    print(f"pw.x {pw}, bands.x {bx}, {n} MPI processes; files {names}")
    run(mpi + [pw, "-in", "scf.in"], "scf.out", env)
    run(mpi + [pw, "-in", "bands.in"], "bands.out", env)
    run([bx, "-in", "spin_bands.in"], "spin_bands.out", env)            # serial, as the runner will run it
    print("\n== files in the work folder")
    for f in sorted(os.listdir(WORK)):
        p = os.path.join(WORK, f)
        if os.path.isfile(p):
            print(f"  {f:28s} {os.path.getsize(p):10d} bytes")
    for f in sorted(glob.glob(os.path.join(WORK, "qe_spin*"))):
        print(f"\n== {os.path.basename(f)}: first 14 lines (repr shows the exact spacing)")
        with open(f) as fh:
            for i, line in enumerate(fh):
                if i >= 14:
                    break
                print("  " + repr(line.rstrip("\n")))
    print("\n== spin_bands.out (last 30 lines)")
    print("\n".join(open(os.path.join(WORK, "spin_bands.out")).read().splitlines()[-30:]))
    print("\n== bands.out: the k-points pw.x used")
    text = open(os.path.join(WORK, "bands.out")).read()
    i = text.find("number of k points=")
    print(text[i:i + 2500] if i >= 0 else "(not found)")
    print(f"\nEverything is in {WORK}; copy it out with docker compose cp (see the top of this script).")


if __name__ == "__main__":
    main()
