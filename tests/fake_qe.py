# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""A stand-in for pw.x and projwfc.x in the tests (no Quantum ESPRESSO needed):

    python fake_qe.py pw|projwfc|pp -in <input>

It reads the input (prayoga_dft.qe.parse_pw_input), prints what the real program prints for progress, and copies
result files from FAKE_QE_DATA (a folder with qe_bands.xml, qe_scf.out, qe_projwfc_up [, qe_projwfc_down]).
FAKE_QE (comma separated) chooses misbehaviour: noconv, crash, davidson (the bands run fails unless the input says
diagonalization = 'cg'), hang (the same, but like one MPI process failing: writes CRASH and keeps running), stall
(the bands run stops writing, unless 'cg'), scfstall (the SCF converges, then stops writing - even with 'cg'), notconv (the bands run stops with "too many bands are not converged"
and NUL characters in its output, unless 'cg'), oom, slow (stops on <prefix>.EXIT), noxml, noproj,
ignore_exit (slow and never stops by itself), abort (the bands run stops at its first k-point as when one MPI process
calls MPI_Abort - Open MPI's report, no error box - unless 'cg'), abortcg (the same, even with 'cg'), abortcrash (abortcg with
the error box in CRASH), noncolin (the bands run's XML says non-collinear), bandsxfail (bands.x fails), bigmem (the SCF prints
pw.x's memory report of a 44.6 GB run on 24 processes and waits), bigmemkill (the same, then one process is killed), smallmem (the SCF prints a tiny run's report with 0.4 GB
available and goes on); bands.x
(prog bandsx) writes qe_spin and qe_spin.1-3 in its format, nodos (projwfc.x writes no density of states), dosfail (projwfc.x on the DOS k-mesh stops with d_matrix's "D_S not orthogonal"), momfail (projwfc.x on
the SCF - the moments step - fails), momstall (it stops writing), nodensread (an SCF with startingpot 'file' does not
print that it read the density), relaxmax (a relaxation
stops at its maximum number of steps, not converged), ladder_converge / ladder_stall / ladder_maxsteps / ladder_fail
(the convergence ladder's SCF traces: ladder_scf; ladder_exitfull: a soft exit leaves a complete save). A 'relax' run moves every atom not held fixed (0 0 0 after its
coordinates) by 0.001 per BFGS step along x of the positions' units, over three steps, as pw.x prints it. FAKE_QE_DELAY: seconds
per printed step (default 0.01). With filpdos (the DOS step) projwfc writes made-up DOS files in projwfc.x's format,
for the atoms of FAKE_QE_DATA's qe_bands.xml (s and p of each atom; spin up / down if that run is spin-polarised).
Phonons (P3): ph (ph.x: FAKE_QE_NQ q-points after symmetry, default 2, of which it does start_q..last_q; prefix.dyn0 and one
prefix.dynN per q-point in ph.x's format, with the dielectric tensor and Born charges at Gamma when epsil), q2r (q2r.x:
refuses when a q-point's file is missing; writes the force constants) and matdyn (matdyn.x: the path's frequencies
<flfrq>.gp, or with dos the phonon DOS). FAKE_QE: phnoconv (ph.x prints "No convergence has been achieved"), phfail
(ph.x stops with an error box), imag (matdyn.x gives a branch at -50 cm-1 half-way along the path).
Forces (P4): an SCF with tprnfor prints pw.x's force block for a made-up spring model (forces(); FAKE_QE_SPRING,
eV/Angstrom^2, default 10); noforces leaves it out.
"""
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dft"))
import prayoga_dft.qe as Q  # noqa: E402

MODE = set(filter(None, os.environ.get("FAKE_QE", "").split(",")))
DATA = os.environ.get("FAKE_QE_DATA", "")
DELAY = float(os.environ.get("FAKE_QE_DELAY", "0.01"))
BOX = " " + "%" * 78


def say(*lines):
    for ln in lines:
        print(ln, flush=True)


def wait(prefix, outdir):
    time.sleep(DELAY)
    if "ignore_exit" in MODE:
        return False
    return any(os.path.exists(os.path.join(d, prefix + ".EXIT")) for d in (".", outdir))


def bandsx(inp):
    """bands.x with lsigma: qe_spin and qe_spin.1-3 in bands.x's format (the k-points and energies of the bands run's
    XML; <sigma_z> +-0.5 in neighbouring pairs, <sigma_x> 0.1 on the odd bands, <sigma_y> 0)."""
    import xml.etree.ElementTree as ET
    text = open(inp).read()
    get = lambda key: re.search(rf"{key}\s*=\s*'([^']+)'", text).group(1)  # noqa: E731
    prefix, outdir, filband = get("prefix"), get("outdir"), get("filband")
    say("     Program BANDS v.7.5 starts on  1Oct2026 at 12:00:02")
    if "bandsxfail" in MODE:
        say(BOX, "     Error in routine punch_band (1):", "     fake failure", BOX)
        sys.exit(1)
    root = ET.parse(os.path.join(outdir, prefix + ".save", "data-file-schema.xml")).getroot()
    ks = root.find("output/band_structure").findall("ks_energies")
    kpts = [[float(x) for x in k.find("k_point").text.split()] for k in ks]
    eig = [[float(x) * 27.211386245988 for x in k.find("eigenvalues").text.split()] for k in ks]
    nb = len(eig[0])

    def write(name, rows):
        with open(name, "w") as fh:
            fh.write(f" &plot nbnd={nb:4d}, nks={len(kpts):6d} /\n")
            for k, row in zip(kpts, rows):
                fh.write("           " + "".join(f"{x:10.6f}" for x in k) + "\n")
                for j in range(0, nb, 10):
                    fh.write("".join(f"{v:9.3f}" for v in row[j:j + 10]) + "\n")
    write(filband, eig)
    write(filband + ".1", [[0.1 if b % 2 else 0.0 for b in range(nb)] for _ in kpts])
    write(filband + ".2", [[0.0] * nb for _ in kpts])
    write(filband + ".3", [[0.5 if b % 2 == 0 else -0.5 for b in range(nb)] for _ in kpts])
    say("     Bands written to file " + filband, "     JOB DONE.")


def _nl(text, key, default=None):
    m = re.search(rf"\b{re.escape(key)}\s*=\s*('([^']*)'|[^,\n/]+)", text)
    if not m:
        return default
    return m.group(2) if m.group(2) is not None else m.group(1).strip()


def _fq(text, key, default=None):
    v = _nl(text, key)
    return default if v is None else float(v.lower().replace("d", "e"))


def phx(inp):
    """ph.x: the q-points start_q..last_q of FAKE_QE_NQ, 2 atoms' worth of perturbations each."""
    text = open(inp).read()
    fildyn = _nl(text, "fildyn")
    nq = int(os.environ.get("FAKE_QE_NQ", "2"))
    a, b = int(_fq(text, "start_q", 1)), int(_fq(text, "last_q", nq))
    epsil = (_nl(text, "epsil") or "").lower().startswith(".t")
    grid = [int(_fq(text, k, 1)) for k in ("nq1", "nq2", "nq3")]
    say("     Program PHONON v.7.5 starts on  1Oct2026 at 12:00:00",
        f"     Dynamical matrices for ({grid[0]:2d},{grid[1]:2d},{grid[2]:2d})  uniform grid of q-points",
        f"     ({nq:4d} q-points):")
    if "phfail" in MODE:
        say(BOX, "     Error in routine phq_readin (1):", "     fake failure", BOX)
        sys.exit(1)
    qs = [[0.0, 0.0, 0.0]] + [[0.5 * i / nq, 0.0, 0.0] for i in range(1, nq)]
    with open(fildyn + "0", "w") as fh:
        fh.write(f"{grid[0]:4d}{grid[1]:4d}{grid[2]:4d}\n{nq:4d}\n" + "".join(f"{q[0]:14.9f}{q[1]:14.9f}{q[2]:14.9f}\n"
                                                                            for q in qs))
    for iq in range(a, min(b, nq) + 1):
        say("", f"     Calculation of q = {qs[iq - 1][0]:12.7f}{qs[iq - 1][1]:12.7f}{qs[iq - 1][2]:12.7f}")
        for irr in range(6):
            time.sleep(DELAY)
            if "phnoconv" in MODE:
                say("     No convergence has been achieved ")
                break
            say(f"     Representation #{irr + 1:3d} mode #{irr + 1:3d}", "     Convergence has been achieved ")
        g = iq == 1
        f = [-14.37, -14.37, -14.37, 400.0, 400.0, 1300.0] if g else [100.0 * iq, 110.0 * iq, 200.0 * iq, 500.0, 520.0, 1250.0]
        body = ["Dynamical matrix file", "", "     Dynamical  Matrix in cartesian axes", "",
                f"     q = ( {qs[iq - 1][0]:14.9f}{qs[iq - 1][1]:14.9f}{qs[iq - 1][2]:14.9f} ) ", ""]
        if g and epsil:
            body += ["     Dielectric Tensor:", "", "          4.500000000000          0.000000000000          0.000000000000",
                     "          0.000000000000          4.500000000000          0.000000000000",
                     "          0.000000000000          0.000000000000          1.200000000000", "",
                     "     Effective Charges E-U: Z_{alpha}{s,beta}", ""]
            for at, z in ((1, 2.7), (2, -2.7)):
                body += [f"     atom # {at:4d}", f"      {z:14.9f}      0.000000000      0.000000000",
                         f"      0.000000000      {z:14.9f}      0.000000000",
                         f"      0.000000000      0.000000000      {z / 10:14.9f}"]
            body.append("")
        body += ["     Diagonalizing the dynamical matrix", "", " " + "*" * 74]
        body += [f"     freq ({i + 1:5d}) = {x / 33.35641:15.6f} [THz] = {x:15.6f} [cm-1]" for i, x in enumerate(f)]
        body.append(" " + "*" * 74)
        with open(f"{fildyn}{iq}", "w") as fh:
            fh.write("\n".join(body) + "\n")
    say("", "     JOB DONE.")


def q2rx(inp):
    text = open(inp).read()
    fildyn, flfrc = _nl(text, "fildyn"), _nl(text, "flfrc")
    say("     Program Q2R v.7.5 starts on  1Oct2026 at 12:00:00")
    lines = open(fildyn + "0").read().split("\n")
    nq = int(lines[1])
    for i in range(1, nq + 1):
        if not os.path.isfile(f"{fildyn}{i}"):
            say(BOX, "     Error in routine read_dyn_from_file (1):", f"     file {fildyn}{i} not found", BOX)
            sys.exit(1)
    with open(flfrc, "w") as fh:
        fh.write(f"fake force constants from {nq} q-points\nnat 2\n")
    say("     fft-check success (sum of imaginary terms < 10^-12)", "     JOB DONE.")


def matdynx(inp):
    text = open(inp).read()
    say("     Program MATDYN v.7.5 starts on  1Oct2026 at 12:00:00")
    if not os.path.isfile(_nl(text, "flfrc")):
        say(BOX, "     Error in routine readfc (1):", "     file not found", BOX)
        sys.exit(1)
    if (_nl(text, "dos") or "").lower().startswith(".t"):
        de = _fq(text, "deltaE", 1.0)
        with open(_nl(text, "fldos"), "w") as fh:
            fh.write("# Frequency[cm^-1] DOS PDOS\n")
            w = 0.0
            while w <= 1400.0:
                fh.write(f"  {w:12.4e}  {w / 1400:12.4e}  {w / 2800:12.4e}  {w / 2800:12.4e}\n")
                w += de
        say("     JOB DONE.")
        return
    tail = text.split("/", 1)[1].split()
    n = int(tail[0])
    pts = [tail[1 + 4 * i:5 + 4 * i] for i in range(n)]
    nk = sum(int(p[3]) for p in pts[:-1]) + 1
    flfrq = _nl(text, "flfrq")
    with open(flfrq, "w") as fh:                       # matdyn.x's &plot file (as bands.x writes one)
        fh.write(f" &plot nbnd=   6, nks= {nk:4d} /\n")
    with open(flfrq + ".gp", "w") as fh:
        for i in range(nk):
            t = i / max(1, nk - 1)
            f = [300 * t, 320 * t, 500 * t, 400 + 100 * t, 420 + 100 * t, 1300 - 50 * t]
            if "imag" in MODE and abs(t - 0.5) < 0.1:
                f[0] = -50.0
            fh.write(f"  {t:10.6f}" + "".join(f"  {x:10.4f}" for x in f) + "\n")
    say("     JOB DONE.")


def forces(p):
    """pw.x's force block (tprnfor) for a made-up crystal of springs: each atom's displacement u from the nearest point
    of a 1/48 grid of its fractional coordinates, F = -K u + K <u> (the mean taken away: the forces add up to 0), in
    Ry/bohr - an Einstein solid with the acoustic sum rule, which is what the finite-displacement tests need."""
    import numpy as np
    cards = p["cards"]
    pos_card = cards["ATOMIC_POSITIONS"]
    rows = [ln.split() for ln in pos_card["lines"] if ln.strip() and not ln.strip().startswith("!")]
    pos = np.array([[float(x) for x in r[1:4]] for r in rows])
    cell_card = cards.get("CELL_PARAMETERS")
    if cell_card is None:                                       # an ibrav cell (not a displaced supercell): no forces
        u = np.zeros_like(pos)
    else:
        scale = 1.0 if "angstrom" in cell_card["option"].lower() else 0.529177210903
        cell = np.array([[float(x) for x in ln.split()[:3]] for ln in cell_card["lines"] if ln.strip()][:3]) * scale
        opt = pos_card["option"].lower()
        frac = pos if "crystal" in opt else (pos * (0.529177210903 if "bohr" in opt else 1.0)) @ np.linalg.inv(cell)
        u = (frac - np.round(frac * 48) / 48) @ cell            # Angstrom
    k = float(os.environ.get("FAKE_QE_SPRING", "10.0"))          # eV / Angstrom^2
    f = -k * (u - u.mean(axis=0))                               # eV / Angstrom
    f_ry = f / 25.71104309541616                                # Ry / bohr
    say("", "     Forces acting on atoms (cartesian axes, Ry/au):", "")
    for i, v in enumerate(f_ry, 1):
        say(f"     atom {i:4d} type  1   force = {v[0]:14.8f}{v[1]:14.8f}{v[2]:14.8f}")
    say("     The non-local contrib.  to forces")
    for i, v in enumerate(f_ry, 1):
        say(f"     atom {i:4d} type  1   force = {0.5 * v[0]:14.8f}{0.5 * v[1]:14.8f}{0.5 * v[2]:14.8f}")
    say("", f"     Total force = {float(np.linalg.norm(f_ry)):12.6f}     Total SCF correction =     0.000001")


LADDER_MODES = {"ladder_converge", "ladder_stall", "ladder_maxsteps", "ladder_fail"}
LADDER_FLOOR = {"ladder_stall": (1e-8, 1e-6), "ladder_maxsteps": (2e-8, 8e-8), "ladder_fail": (5e-5, 2e-4)}


def _save(outdir, prefix, complete):
    """pw.x's save folder: the charge density, and the data file - with the band structure when ``complete`` (a
    finished SCF), without it as a soft exit may leave it."""
    save = os.path.join(outdir, prefix + ".save")
    os.makedirs(save, exist_ok=True)
    with open(os.path.join(save, "charge-density.dat"), "wb") as fh:
        fh.write(b"fake charge density\n")
    xml = os.path.join(save, "data-file-schema.xml")
    if complete:
        shutil.copyfile(os.path.join(DATA, "qe_bands.xml"), xml)
    else:
        with open(xml, "w") as fh:
            fh.write("<qes:espresso><output></output></qes:espresso>\n")


def ladder_scf(p, prefix, outdir, el):
    """The convergence ladder's SCF traces (FAKE_QE ladder_*): the accuracy falls by ~10 x every 2.5 iterations;
    ladder_converge goes on below conv_thr (converged), ladder_stall reaches a floor of 1e-8..1e-6 Ry by ~iteration 17
    and stays there (seeded noise, the energy jittering by ~50 ueV) until electron_maxstep or <prefix>.EXIT,
    ladder_maxsteps a floor of 2e-8..8e-8 Ry until electron_maxstep, ladder_fail a floor of 5e-5..2e-4 Ry. A soft exit
    writes the density and a data file without the band structure (as a stopped pw.x may); electron_maxstep reached
    or converged writes a complete save. An SCF from a saved density with electron_maxstep = 1 is the runner's
    finishing pass: one iteration, a complete save (refused when there is no density)."""
    import math
    import random
    conv = float(str(el.get("conv_thr", "1e-9")).replace("d", "e").replace("D", "e"))
    maxstep = int(el.get("electron_maxstep", 100))
    finishing = str(el.get("startingpot", "")).strip("'\"").lower() == "file" and maxstep == 1
    say("     number of k points=    29  Gaussian smearing", "     Self-consistent Calculation")
    e0 = -719.6715
    if finishing:
        if not os.path.isfile(os.path.join(outdir, prefix + ".save", "charge-density.dat")):
            say(BOX, "     Error in routine read_rhog (1):", "     error opening file charge-density", BOX)
            sys.exit(1)
        say("     iteration #  1     ecut=    50.00 Ry     beta= 0.30", f"     total energy              =  {e0:.8f} Ry",
            "     estimated scf accuracy    <       5.0E-07 Ry",
            "     convergence NOT achieved after   1 iterations: stopping")
        _save(outdir, prefix, True)
        say("     the Fermi energy is    -1.0000 ev", "     JOB DONE.")
        return
    mode = next(iter(MODE & LADDER_MODES))
    rnd = random.Random(7)
    lo, hi = LADDER_FLOOR.get(mode, (0.0, 0.0))
    for it in range(1, maxstep + 1):
        acc = 10.0 ** (-it / 2.5) * 2.0
        if mode != "ladder_converge":
            floor = 10 ** rnd.uniform(math.log10(lo), math.log10(hi))
            acc = max(acc, floor)
        energy = e0 + 1e-3 * 10.0 ** (-it / 3.0) + rnd.uniform(-3.7e-6, 3.7e-6)
        say(f"     iteration #{it:3d}     ecut=    50.00 Ry     beta= 0.30",
            f"     total energy              =  {energy:.8f} Ry",
            f"     Harris-Foulkes estimate   =  {energy - 1e-6:.8f} Ry",
            f"     estimated scf accuracy    <       {acc:.8E} Ry")
        if acc < conv:
            say(f"     convergence has been achieved in {it:3d} iterations", "",
                f"!    total energy              =  {energy:.8f} Ry")
            _save(outdir, prefix, True)
            say("     the Fermi energy is    -1.0000 ev", "     JOB DONE.")
            return
        if wait(prefix, outdir):
            _save(outdir, prefix, "ladder_exitfull" in MODE)
            say("     Program stopped by user request")
            sys.exit(0)
    say(f"     convergence NOT achieved after {maxstep:3d} iterations: stopping")
    _save(outdir, prefix, True)
    say("     JOB DONE.")


def main():
    prog, inp = sys.argv[1], sys.argv[sys.argv.index("-in") + 1]
    if prog == "bandsx":
        return bandsx(inp)
    if prog in ("ph", "q2r", "matdyn"):
        return {"ph": phx, "q2r": q2rx, "matdyn": matdynx}[prog](inp)
    p = Q.parse_pw_input(open(inp).read())
    if prog == "pw":
        ctl = p["namelists"]["CONTROL"]
        calc, prefix, outdir = ctl["calculation"], ctl["prefix"], ctl["outdir"]
        os.makedirs(outdir, exist_ok=True)
        say("     Program PWSCF v.7.5 starts on  1Oct2026 at 12:00:00")
        if "smallmem" in MODE and calc in ("scf", "relax"):
            # graphene_quick's start-up report in the QE worker image on a CI runner (ci-speed, 21 Dec): a tiny run,
            # and pw.x's "available" figure low (0.4 GB on a 16 GB runner after an image build); the run goes on
            say("     Parallel version (MPI), running on     2 processors", "",
                "       410 MiB available memory on the printing compute node when the environment starts",
                "     Pseudo is Projector augmented-wave + core cor, Zval =  4.0",
                "     Dynamical RAM for           addusdens:      21.00 MB",
                "     Estimated static dynamical RAM per process >      12.50 MB",
                "     Estimated max dynamical RAM per process >      43.41 MB",
                "     Estimated total dynamical RAM >      86.82 MB", "")
        el = p["namelists"].get("ELECTRONS", {})
        if calc == "scf" and str(el.get("startingpot", "")).strip("'\"").lower() == "file" and "nodensread" not in MODE:
            # an SCF continued from a kept density (P2): pw.x says so (nodensread: it does not)
            say(f"     The initial density is read from file :", f"     {outdir}/{prefix}.save/charge-density")
        if MODE & {"bigmem", "bigmemkill"} and calc in ("scf", "relax"):
            # pw.x's start-up memory report (the 292-atom twisted bilayer's numbers), then the run goes on until
            # stopped - or, with bigmemkill, one process is killed at the first SCF iteration (as the kernel does)
            say("     Parallel version (MPI), running on    24 processors", "",
                "     48441 MiB available memory on the printing compute node when the environment starts",
                "     Pseudo is Projector augmented-wave + core cor, Zval =  4.0",
                "     Dynamical RAM for           addusdens:    1268.50 MB",
                "     Estimated static dynamical RAM per process >     576.03 MB",
                "     Estimated max dynamical RAM per process >       1.86 GB",
                "     Estimated total dynamical RAM >      44.65 GB", "",
                "     Self-consistent Calculation", "", "     iteration #  1     ecut=    45.00 Ry     beta= 0.30",
                "     Davidson diagonalization with overlap")
            if "bigmemkill" in MODE:
                sys.stderr.write("-" * 74 + "\nprterun noticed that process rank 7 with PID 20 on node x exited on\n"
                                 "signal 9 (Killed).\n" + "-" * 74 + "\n")
                sys.exit(137)
            time.sleep(3600)
        if "notconv" in MODE and calc == "bands" and "diagonalization" not in p["namelists"].get("ELECTRONS", {}):
            say("     Computing kpt #:     23  total cpu time spent up to now is        1.1 secs\x00\x00", BOX,
                "     Error in routine c_bands (1):", "     too many bands are not converged", BOX)
            sys.exit(1)
        if "davidson" in MODE and calc == "bands" and "diagonalization" not in p["namelists"].get("ELECTRONS", {}):
            say(BOX, "     Error in routine cdiaghg (191):", "     S matrix not positive definite", BOX)
            sys.exit(1)
        no_cg = calc == "bands" and "diagonalization" not in p["namelists"].get("ELECTRONS", {})
        if "hang" in MODE and no_cg:
            say("     Computing kpt #:      1  total cpu time spent up to now is        0.1 secs")
            with open("CRASH", "w") as fh:
                fh.write(BOX + "\n     task #         2\n     from cdiaghg : error #       191\n"
                         "     S matrix not positive definite\n" + BOX + "\n")
            time.sleep(3600)
        if ("abort" in MODE and no_cg) or (MODE & {"abortcg", "abortcrash"} and calc == "bands"):
            if "abortcrash" in MODE:                      # the failing process's message, in its CRASH file only
                with open("CRASH", "w") as fh:
                    fh.write(BOX + "\n     task #         6\n     from cdiaghg : error #       191\n"
                             "     S matrix not positive definite\n" + BOX + "\n")
            # one MPI process hit an error (its box went to its CRASH file, here none) and Open MPI stopped the rest
            say("     Band Structure Calculation", "     Davidson diagonalization with overlap",
                "     Computing kpt #:     1  of   109")
            sys.stderr.write("NOTE: invoking MPI_ABORT causes Open MPI to kill all MPI processes.\n"
                             "prterun has exited due to process rank 6 with PID 0 on node x calling\n\"abort\". "
                             "This may have caused other processes in the application to be\nterminated.\n")
            sys.exit(198)
        if "stall" in MODE and no_cg:
            say("     Computing kpt #:      1  total cpu time spent up to now is        0.1 secs")
            time.sleep(3600)
        if "scfstall" in MODE and calc == "scf":          # the SCF converges, then pw.x stops writing (forces)
            say("     Self-consistent Calculation", "     convergence has been achieved in  27 iterations")
            time.sleep(3600)
        if "crash" in MODE:
            say(BOX, "     Error in routine cdiaghg (12):", "     problems computing cholesky", BOX)
            sys.exit(1)
        if "oom" in MODE:
            sys.exit(137)
        if calc in ("relax", "vc-relax"):
            relax(p, prefix, outdir, cell=calc == "vc-relax")
            say("     JOB DONE.")
            return
        if calc == "scf" and MODE & LADDER_MODES:
            return ladder_scf(p, prefix, outdir, el)
        if calc == "scf":
            say("     number of k points=    29  Gaussian smearing")
            n = 400 if ("slow" in MODE or "ignore_exit" in MODE) else 8
            for it in range(1, n + 1):
                say(f"     iteration #{it:3d}     ecut=    50.00 Ry     beta= 0.30",
                    f"     estimated scf accuracy    <       {10.0 ** (-it):.8E} Ry")
                if wait(prefix, outdir):
                    say("     Program stopped by user request")
                    sys.exit(0)
            if "noconv" in MODE:
                say("     convergence NOT achieved after 100 iterations: stopping")
                sys.exit(0)
            if "noconvdone" in MODE:                   # pw.x 7.5: it stops, writes its files and says JOB DONE
                say(f"     convergence NOT achieved after {n:3d} iterations: stopping")
            else:
                say(f"     convergence has been achieved in {n:3d} iterations")
            etot = re.findall(r"^!\s+total energy.*$", open(os.path.join(DATA, "qe_scf.out")).read(), re.M)
            if etot:
                say(etot[-1])
            save = os.path.join(outdir, prefix + ".save")      # what a real SCF leaves: the charge density
            os.makedirs(save, exist_ok=True)
            with open(os.path.join(save, "charge-density.dat"), "wb") as fh:
                fh.write(b"fake charge density\n")
            with open(os.path.join(save, "wfc1.dat"), "wb") as fh:
                fh.write(b"fake wavefunctions\n")
            m = re.findall(r"the Fermi energy is.*|highest occupied.*", open(os.path.join(DATA, "qe_scf.out")).read())
            if "noconvdone" not in MODE:               # pw.x prints no Fermi energy for an unconverged SCF
                say("     " + m[-1] if m else "     the Fermi energy is    -1.0000 ev")
            if str(ctl.get("tprnfor", "")).strip(".").lower() in ("true", "t") and "noforces" not in MODE:
                forces(p)
        else:
            nks = len(re.findall(r"<ks_energies>", open(os.path.join(DATA, "qe_bands.xml")).read()))
            say(f"     number of k points=   {nks}")
            for k in range(1, nks + 1):
                say(f"     Computing kpt #:   {k:4d}  total cpu time spent up to now is        0.1 secs")
                if wait(prefix, outdir) and "slow" in MODE:
                    say("     Program stopped by user request")
                    sys.exit(0)
            if "noxml" not in MODE:
                os.makedirs(os.path.join(outdir, prefix + ".save"), exist_ok=True)
                shutil.copyfile(os.path.join(DATA, "qe_bands.xml"),
                                os.path.join(outdir, prefix + ".save", "data-file-schema.xml"))
                if "noncolin" in MODE:                       # spinor bands (the stand-in data are not)
                    xp = os.path.join(outdir, prefix + ".save", "data-file-schema.xml")
                    t = open(xp).read().replace("<noncolin>false</noncolin>", "<noncolin>true</noncolin>")
                    open(xp, "w").write(t)
        say("     JOB DONE.")
    elif prog == "pp":
        pp(p)
    else:
        nl = p["namelists"]["PROJWFC"]
        say("     Program PROJWFC v.7.5 starts on  1Oct2026 at 12:00:01")
        if nl.get("filproj") == "qe_momproj":             # the moments step: Lowdin charges of a spin-polarised run
            if "momfail" in MODE:
                say("     Error in routine projwave (1):", "     fake failure")
                sys.exit(1)
            if "momstall" in MODE:                       # like one MPI process stuck: no output, never ends
                time.sleep(3600)
            import xml.etree.ElementTree as ET
            root = ET.parse(os.path.join(DATA, "qe_bands.xml")).getroot()
            atoms = [a.get("name") for a in root.find("output/atomic_structure/atomic_positions")]
            say("", "     Lowdin Charges: ", "")
            for n, name in enumerate(atoms, 1):
                pol = 0.6 if n == 1 else 0.2
                say(f"     Atom # {n:3d}: total charge =   3.0000, s =  1.0000, p =  2.0000, ",
                    f"               spin up      =   {1.5 + pol / 2:.4f}, s =  0.5000, ",
                    f"               spin down    =   {1.5 - pol / 2:.4f}, s =  0.5000, ",
                    f"               polarization =   {pol:.4f}, s =  0.0000, ")
            say("     Spilling Parameter:   0.0050", "     JOB DONE.")
            return
        if "noproj" not in MODE:
            shutil.copyfile(os.path.join(DATA, "qe_projwfc_up"), nl["filproj"] + ".projwfc_up")
            if os.path.exists(os.path.join(DATA, "qe_projwfc_down")):
                shutil.copyfile(os.path.join(DATA, "qe_projwfc_down"), nl["filproj"] + ".projwfc_down")
            if "filpdos" in nl:
                if "dosfail" in MODE:                     # projwfc.x on the DOS k-mesh (hexagonal runs, Dec 2026)
                    box = " " + "%" * 78
                    say("", box, "     Error in routine d_matrix (2):",
                        "     D_S (l=3) for this symmetry operation is not orthogonal", box, "")
                    sys.exit(1)
                if "nodos" not in MODE:
                    write_dos(nl["filpdos"])
            else:
                open(nl["filproj"] + ".pdos_tot", "w").write("# fake\n")
        say("     JOB DONE.")


def pp(p):
    """pp.x plot_num 11 as a cube file: a made-up potential on the cell of scf.in - deep inside the atoms' layer,
    flat in the vacuum at E_F + 4.5 eV above the slab and E_F + 4.2 eV below it with a dipole correction (tefield),
    E_F + 4.5 eV on both sides without (the Fermi energy of FAKE_QE_DATA's qe_scf.out); in Ry, as pp.x writes it.
    FAKE_QE=ppfail: pp.x fails."""
    import numpy as np
    say("     Program POST-PROC v.7.5 starts on  1Oct2026 at 12:00:02")
    if "ppfail" in MODE:
        say(BOX, "     Error in routine punch_plot (1):", "     fake failure", BOX)
        sys.exit(1)
    scf = Q.parse_pw_input(open("scf.in").read())
    cell = np.array([[float(x) for x in ln.split()[:3]] for ln in scf["cards"]["CELL_PARAMETERS"]["lines"]
                     if ln.strip()][:3])
    atoms = [ln.split() for ln in scf["cards"]["ATOMIC_POSITIONS"]["lines"] if ln.strip()]
    zf = np.array([float(a[3]) for a in atoms]) % 1.0
    tef = bool(scf["namelists"]["CONTROL"].get("tefield"))
    import prayoga_dft.qe_run as R
    ef = R._fermi(open(os.path.join(DATA, "qe_scf.out")).read())[0]
    ef = -1.0 if ef is None else ef
    ry = 13.605693122994
    c = float(np.linalg.norm(cell[2]))
    n1, n2, n3 = 4, 4, 240
    z = np.arange(n3) / n3
    v = np.empty(n3)
    zb, zt = zf.min(), zf.max()
    for i, x in enumerate(z):
        if zb - 1.0 / c <= x <= zt + 1.0 / c:
            v[i] = ef - 10.0
        elif x > zt:
            v[i] = ef + 4.5
        else:
            v[i] = ef + (4.2 if tef else 4.5)
    if tef:                                     # the sawtooth: from the top level down to the bottom one
        e0 = float(scf["namelists"]["SYSTEM"]["emaxpos"])
        w = float(scf["namelists"]["SYSTEM"]["eopreg"])
        for i, x in enumerate(z):
            if e0 <= x <= e0 + w:
                v[i] = ef + 4.5 - 0.3 * (x - e0) / w
    b = 0.529177210903
    with open(p["namelists"]["PLOT"]["fileout"], "w") as fh:
        fh.write("fake cube\nplot_num 11\n")
        fh.write(f"{len(atoms):5d} 0.0 0.0 0.0\n")
        for k, n in enumerate((n1, n2, n3)):
            vec = cell[k] / n / b
            fh.write(f"{n:5d} {vec[0]:12.6f} {vec[1]:12.6f} {vec[2]:12.6f}\n")
        for a in atoms:
            fh.write(f"    1 0.0 0.0 0.0 0.0\n")
        for i in range(n1):
            for j in range(n2):
                for k in range(0, n3, 6):
                    fh.write(" ".join(f"{x / ry:13.5E}" for x in v[k:k + 6]) + "\n")
    open(p["namelists"]["INPUTPP"]["filplot"], "w").write("fake filplot\n")
    say("     JOB DONE.")


def relax(p, prefix, outdir, cell=False):
    """pw.x 'relax' as it prints: SCF energies, forces, BFGS steps and the positions after each step; 'vc-relax'
    (cell) also the cell after each step - the input's CELL_PARAMETERS (angstrom) growing to FAKE_VC_SCALE (1.03)
    times itself at the end - and the pressure."""
    card = p["cards"]["ATOMIC_POSITIONS"]
    cell0 = [[float(x) for x in ln.split()[:3]] for ln in p["cards"]["CELL_PARAMETERS"]["lines"] if ln.strip()] \
        if cell else None
    final_scale = float(os.environ.get("FAKE_VC_SCALE", "1.03"))

    def say_cell(f):
        say("", "CELL_PARAMETERS (angstrom)")
        for v in cell0:
            say("   " + "   ".join(f"{x * f:.9f}" for x in v))
        say("")
    atoms = []
    for line in card["lines"]:
        w = line.split()
        atoms.append([w[0], [float(x) for x in w[1:4]], len(w) > 4 and w[4:7] == ["0", "0", "0"]])
    nstep = int(p["namelists"]["CONTROL"].get("nstep", 50))
    steps = min(3, nstep) if "relaxmax" not in MODE else nstep
    say("     number of k points=    29  Gaussian smearing")
    energy = -100.0
    for step in range(steps + 1):
        for it in range(1, 4):
            say(f"     iteration #{it:3d}     ecut=    50.00 Ry     beta= 0.30",
                f"     estimated scf accuracy    <       {10.0 ** (-it - 3):.8E} Ry")
        say("     convergence has been achieved in   3 iterations",
            f"!    total energy              =    {energy - 0.01 * step:.8f} Ry",
            f"     Total force =     {0.05 / (step + 1):.6f}     Total SCF correction =     0.000001")
        if step == steps:
            break
        for a in atoms:
            if not a[2]:
                a[1][0] += 0.001
        if cell:
            say(f"          total   stress  (Ry/bohr**3)                   (kbar)     P=       {-5.0 / (step + 1):.2f}")
        say(f"     number of scf cycles    = {step + 1:3d}", f"     number of bfgs steps    = {step + 1:3d}", "")
        if cell:
            say_cell(1 + (final_scale - 1) * (step + 1) / (steps + 1))
        say(f"ATOMIC_POSITIONS ({card['option'] or 'crystal'})")
        for a in atoms:
            say(f"{a[0]}  {a[1][0]:.10f}  {a[1][1]:.10f}  {a[1][2]:.10f}" + ("  0  0  0" if a[2] else ""))
        say("")
        if wait(prefix, outdir):
            say("     Program stopped by user request")
            sys.exit(0)
    if "relaxmax" in MODE:
        say("     The maximum number of steps has been reached.", "", "     End of BFGS Geometry Optimization")
    else:
        say(f"     bfgs converged in {steps + 1:3d} scf cycles and {steps:3d} bfgs steps",
            "     (criteria: energy <  1.0E-04 Ry, force <  1.0E-03Ry/Bohr)", "", "     End of BFGS Geometry Optimization",
            "", f"     Final energy   =    {energy - 0.01 * steps:.10f} Ry", "Begin final coordinates")
        if cell:
            say("     new unit-cell volume =    100.00000 a.u.^3 (    14.81852 Ang^3 )")
            say_cell(final_scale)
            say("          total   stress  (Ry/bohr**3)                   (kbar)     P=        0.12")
        say(f"ATOMIC_POSITIONS ({card['option'] or 'crystal'})")
        for a in atoms:
            say(f"{a[0]}  {a[1][0]:.10f}  {a[1][1]:.10f}  {a[1][2]:.10f}" + ("  0  0  0" if a[2] else ""))
        say("End final coordinates")


def write_dos(filpdos):
    """Made-up DOS files in projwfc.x's format: Gaussians (s low, p around the gap) per atom of the data's XML."""
    import math
    import xml.etree.ElementTree as ET
    root = ET.parse(os.path.join(DATA, "qe_bands.xml")).getroot()
    atoms = [a.get("name") for a in root.find("output/atomic_structure/atomic_positions")]
    lsda = (root.findtext("output/band_structure/lsda") or "false").strip().lower() == "true"
    es = [-20.0 + 0.05 * i for i in range(601)]

    def g(e, c, w=0.6):
        return math.exp(-((e - c) / w) ** 2) / (w * math.sqrt(math.pi))
    tot = [[0.0, 0.0] for _ in es]
    for n, name in enumerate(atoms, 1):
        for m, (lq, centre) in enumerate((("s", -12.0 - n), ("p", -3.0 + 0.5 * n)), 1):
            nm = 1 if lq == "s" else 3
            with open(f"{filpdos}.pdos_atm#{n}({name})_wfc#{m}({lq})", "w") as fh:
                if lsda:
                    fh.write("# E (eV)  ldosup(E)  ldosdw(E)" + "  pdosup(E)  pdosdw(E)" * nm + "\n")
                else:
                    fh.write("# E (eV)  ldos(E)  " + "  pdos(E)" * nm + "\n")
                for i, e in enumerate(es):
                    up, dn = g(e, centre) * nm, g(e, centre + (0.4 if lsda else 0.0)) * nm
                    tot[i][0] += up
                    tot[i][1] += dn
                    if lsda:
                        fh.write(f"{e:8.3f} {up:.3E} {dn:.3E}" + f" {up / nm:.3E} {dn / nm:.3E}" * nm + "\n")
                    else:
                        fh.write(f"{e:8.3f} {up + dn:.3E}" + f" {(up + dn) / nm:.3E}" * nm + "\n")
    with open(f"{filpdos}.pdos_tot", "w") as fh:
        fh.write("# E (eV)  dosup(E)   dosdw(E)  pdosup(E)  pdosdw(E)\n" if lsda else "# E (eV)  dos(E)    pdos(E)\n")
        for e, (up, dn) in zip(es, tot):
            fh.write(f"{e:8.3f} {up:.3E} {dn:.3E} {up:.3E} {dn:.3E}\n" if lsda else f"{e:8.3f} {up + dn:.3E} {up + dn:.3E}\n")


if __name__ == "__main__":
    main()
