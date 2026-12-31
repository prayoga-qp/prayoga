#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
# Quantum ESPRESSO band structure + orbital projections of 2D honeycomb materials, in the four files SKFitter reads
# (web: "Quantum ESPRESSO" on the DFT data step; desktop: the same four files):
#
#   qe_bands.xml      pw.x XML of the bands run (k-path, eigenvalues)          - required
#   qe_bands.in       the bands input (its K_POINTS card gives the path labels)
#   qe_scf.out        the SCF output (Fermi energy)
#   qe_projwfc_up     projwfc.x projections (s, p per atom)                      - orbital colours, on-site starts
#
# Usage (in WSL / Linux, from this folder):
#   bash run_qe_2d.sh graphene_soc   # graphene with spin-orbit coupling (fully relativistic)   (~10-30 min)
#   bash run_qe_2d.sh graphene_efield # graphene + spin-orbit coupling in a perpendicular field: Rashba (~10-60 min)
#   bash run_qe_2d.sh hbn            # monolayer hexagonal boron nitride (gap ~4.7 eV)          (~5-15 min)
#   bash run_qe_2d.sh graphene_hbn   # graphene on hBN, 1x1, C over B / hollow (gap ~50 meV)    (~15-40 min)
#   NP=4 bash run_qe_2d.sh ...       # number of MPI processes (default: all cores, at most 8)
#   PSEUDO_DIR=~/pseudo bash ...     # where the .UPF files are (default: ./pseudo; downloaded there if missing)
#
# Output: <case>/ with all files, and <case>_skfitter.zip with the four files and a summary. See README.md.
set -euo pipefail
cd "$(dirname "$0")"

CASE=${1:-}
case "$CASE" in
  graphene_soc|graphene_efield|hbn|graphene_hbn) ;;
  *) echo "usage: bash run_qe_2d.sh graphene_soc|graphene_efield|hbn|graphene_hbn   (see the header of this file)"; exit 2 ;;
esac
mkdir -p "${PSEUDO_DIR:-./pseudo}"
PSEUDO_DIR=$(realpath "${PSEUDO_DIR:-./pseudo}")
NCORES=$(nproc 2>/dev/null || echo 2)
NP=${NP:-$(( NCORES < 8 ? NCORES : 8 ))}
export OMP_NUM_THREADS=1
WORK=$(pwd)/$CASE
PREFIX=$CASE
PP_URL=https://pseudopotentials.quantum-espresso.org/upf_files

# ---------------------------------------------------------------------------------------------- checks
for exe in pw.x projwfc.x python3; do
  command -v "$exe" >/dev/null || { echo "$exe not found: see README.md, step 1 (conda activate qe ?)"; exit 1; }
done
if [ "$NP" -gt 1 ] && command -v mpirun >/dev/null; then RUN="mpirun -np $NP"; else RUN=""; NP=1; fi

need_pp() {   # need_pp FILE [FILE ...]: the first of these in PSEUDO_DIR, else the first one that downloads
  local f got=""
  for f in "$@"; do [ -s "$PSEUDO_DIR/$f" ] && { got=$f; break; }; done
  if [ -z "$got" ]; then
    for f in "$@"; do
      echo "downloading $f ..." >&2
      if curl -fsSL -o "$PSEUDO_DIR/$f" "$PP_URL/$f"; then got=$f; break; fi
      rm -f "$PSEUDO_DIR/$f"
      echo "  (not available: $PP_URL/$f)" >&2
    done
  fi
  if [ -z "$got" ]; then
    echo "could not get a pseudopotential ($*): download one in a browser and put it in $PSEUDO_DIR" >&2
    echo "(README.md, step 2)" >&2
    exit 1
  fi
  grep -q "PP_CHI" "$PSEUDO_DIR/$got" || echo "warning: $got has no atomic wavefunctions - projwfc.x cannot project" >&2
  echo "$got"
}

# ---------------------------------------------------------------------------------------------- the case
ECUTWFC=50; ECUTRHO=400; SUMMARY=summary.txt; CONTROL_EXTRA=""
# honeycomb path G-K-M-K'-G: both valleys (K and K' carry opposite Berry curvature when inversion is broken);
# M is the middle of the zone edge between K and K'
KPATH_KK="K_POINTS crystal_b
5
  0.000000000000  0.000000000000 0.0 40 ! G
  0.333333333333  0.333333333333 0.0 24 ! K
  0.500000000000  0.000000000000 0.0 24 ! M
  0.666666666667 -0.333333333333 0.0 40 ! K'
  0.000000000000  0.000000000000 0.0  1 ! G"
case "$CASE" in
  graphene_soc)
    SUMMARY=soc_summary.txt
    # graphene, a = 2.467 A (PBE), 20 A vacuum; C at (1/3, 2/3) and (2/3, 1/3). Fully relativistic PAW (pslibrary
    # 1.0.0), non-collinear spins with spin-orbit coupling. 8 valence electrons = 8 occupied spinor bands.
    PP_C=$(need_pp C.rel-pbe-n-kjpaw_psl.1.0.0.UPF)
    SYSTEM="  ibrav = 4
  a = 2.467
  c = 20.0
  nat = 2
  ntyp = 1
  noncolin = .true.
  lspinorb = .true."
    SPECIES="ATOMIC_SPECIES
  C 12.011 $PP_C"
    POS="ATOMIC_POSITIONS crystal
  C 0.333333333333 0.666666666667 0.000000000000
  C 0.666666666667 0.333333333333 0.000000000000"
    # 24 x 24 contains K exactly (a multiple of 3): the Dirac point is on the grid
    KSCF="K_POINTS automatic
  24 24 1 0 0 0"
    SMEAR="  occupations = 'smearing'
  smearing = 'mv'
  degauss = 0.005"
    NB_SCF=16; NB_BANDS=24
    # G-M-K-G; K is a node, so the spin-orbit gap at the Dirac point is on the path
    KPATH="K_POINTS crystal_b
4
  0.000000000000 0.000000000000 0.0 40 ! G
  0.500000000000 0.000000000000 0.0 24 ! M
  0.333333333333 0.333333333333 0.0 48 ! K
  0.000000000000 0.000000000000 0.0  1 ! G"
    ;;
  graphene_efield)
    SUMMARY=efield_summary.txt
    # graphene_soc in a perpendicular electric field of 0.3 V/A (QE's sawtooth, tefield): the field breaks the z -> -z
    # mirror and, with spin-orbit coupling, adds a Rashba term that splits the bands near K. Graphene sits in the
    # middle of the cell (z = c/2); the sawtooth turns over in the vacuum (0.95 c to c). 0.3 V/A keeps the drop across
    # the vacuum (~2.9 V) below graphene's work function, so no charge spills into the vacuum.
    # EFIELD_V_PER_A changes the field (eamp is in Hartree atomic units: 51.422 V/A).
    EFIELD_V_PER_A=${EFIELD_V_PER_A:-0.3}
    EAMP=$(python3 -c "print(f'{${EFIELD_V_PER_A} / 51.42206747:.8f}')")
    PP_C=$(need_pp C.rel-pbe-n-kjpaw_psl.1.0.0.UPF)
    CONTROL_EXTRA="  tefield = .true."
    SYSTEM="  ibrav = 4
  a = 2.467
  c = 20.0
  nat = 2
  ntyp = 1
  noncolin = .true.
  lspinorb = .true.
  edir = 3
  emaxpos = 0.95
  eopreg = 0.05
  eamp = $EAMP"
    SPECIES="ATOMIC_SPECIES
  C 12.011 $PP_C"
    POS="ATOMIC_POSITIONS crystal
  C 0.333333333333 0.666666666667 0.500000000000
  C 0.666666666667 0.333333333333 0.500000000000"
    KSCF="K_POINTS automatic
  24 24 1 0 0 0"
    SMEAR="  occupations = 'smearing'
  smearing = 'mv'
  degauss = 0.005"
    NB_SCF=16; NB_BANDS=24
    KPATH="K_POINTS crystal_b
4
  0.000000000000 0.000000000000 0.0 40 ! G
  0.500000000000 0.000000000000 0.0 24 ! M
  0.333333333333 0.333333333333 0.0 48 ! K
  0.000000000000 0.000000000000 0.0  1 ! G"
    ;;
  hbn)
    # monolayer hBN, a = 2.504 A (PBE), 20 A vacuum; B at (1/3, 2/3), N at (2/3, 1/3): graphene's lattice with two
    # different atoms, so inversion is broken - a gapped Dirac system with opposite Berry curvature at K and K'.
    # Scalar relativistic (spin-orbit coupling of B and N is negligible). 8 valence electrons = 4 occupied bands.
    PP_B=$(need_pp B.pbe-n-kjpaw_psl.1.0.0.UPF B.pbe-n-kjpaw_psl.0.1.UPF)
    PP_N=$(need_pp N.pbe-n-kjpaw_psl.1.0.0.UPF N.pbe-n-radius_5.UPF N.pbe-n-kjpaw_psl.0.1.UPF)
    ECUTWFC=60; ECUTRHO=480
    SYSTEM="  ibrav = 4
  a = 2.504
  c = 20.0
  nat = 2
  ntyp = 2"
    SPECIES="ATOMIC_SPECIES
  B 10.811 $PP_B
  N 14.007 $PP_N"
    POS="ATOMIC_POSITIONS crystal
  B 0.333333333333 0.666666666667 0.000000000000
  N 0.666666666667 0.333333333333 0.000000000000"
    KSCF="K_POINTS automatic
  24 24 1 0 0 0"
    SMEAR="  occupations = 'fixed'"
    NB_SCF=8; NB_BANDS=12
    KPATH=$KPATH_KK
    ;;
  graphene_hbn)
    # graphene on hBN, 1x1 (a = 2.48 A, between graphene's 2.467 and hBN's 2.504; the 1.8% mismatch is shared),
    # interlayer distance 3.35 A, vacuum ~20 A. Stacking of the lowest energy: one C above B, the other above the
    # centre of the hBN hexagon (Giovannetti et al., PRB 76, 073103, 2007). The two C are no longer equivalent, which
    # opens a gap of ~50 meV at K. 16 valence electrons = 8 occupied bands.
    PP_B=$(need_pp B.pbe-n-kjpaw_psl.1.0.0.UPF B.pbe-n-kjpaw_psl.0.1.UPF)
    PP_N=$(need_pp N.pbe-n-kjpaw_psl.1.0.0.UPF N.pbe-n-radius_5.UPF N.pbe-n-kjpaw_psl.0.1.UPF)
    PP_C=$(need_pp C.pbe-n-kjpaw_psl.1.0.0.UPF C.pbe-n-kjpaw_psl.0.1.UPF)
    ECUTWFC=60; ECUTRHO=480
    SYSTEM="  ibrav = 4
  a = 2.48
  c = 23.35
  nat = 4
  ntyp = 3"
    SPECIES="ATOMIC_SPECIES
  B 10.811 $PP_B
  N 14.007 $PP_N
  C 12.011 $PP_C"
    # z in units of c: hBN at z = 0, graphene 3.35 A above (3.35 / 23.35)
    POS="ATOMIC_POSITIONS crystal
  B 0.333333333333 0.666666666667 0.000000000000
  N 0.666666666667 0.333333333333 0.000000000000
  C 0.333333333333 0.666666666667 0.143468950749
  C 0.000000000000 0.000000000000 0.143468950749"
    KSCF="K_POINTS automatic
  24 24 1 0 0 0"
    SMEAR="  occupations = 'smearing'
  smearing = 'mv'
  degauss = 0.002"
    NB_SCF=12; NB_BANDS=16
    KPATH=$KPATH_KK
    ;;
esac

# ---------------------------------------------------------------------------------------------- inputs
mkdir -p "$WORK"
cd "$WORK"
pw_input() {   # pw_input CALCULATION NBND CONV_THR KPOINTS
  cat <<EOF
&CONTROL
  calculation = '$1'
  prefix = '$PREFIX'
  outdir = './tmp'
  pseudo_dir = '$PSEUDO_DIR'
  verbosity = 'high'
$CONTROL_EXTRA
/
&SYSTEM
$SYSTEM
  ecutwfc = $ECUTWFC
  ecutrho = $ECUTRHO
  nbnd = $2
$SMEAR
/
&ELECTRONS
  conv_thr = $3
  mixing_beta = 0.3
  diago_full_acc = .true.
/
$SPECIES
$POS
$4
EOF
}
pw_input scf "$NB_SCF" 1.0d-10 "$KSCF" > scf.in
# tight diagonalisation in the bands run: the spin-orbit gap of graphene is only micro-eV, graphene/hBN's ~50 meV
pw_input bands "$NB_BANDS" 1.0d-13 "$KPATH" > qe_bands.in
cat > projwfc.in <<EOF
&PROJWFC
  prefix = '$PREFIX'
  outdir = './tmp'
  filproj = 'qe_proj'
  lsym = .false.
  DeltaE = 0.05
/
EOF

# ---------------------------------------------------------------------------------------------- runs
step() { echo "[$(date +%H:%M:%S)] $*"; }
qe() {   # qe PROGRAM INPUT OUTPUT: run one Quantum ESPRESSO program, explain a crash
  if ! $RUN "$1" -in "$2" > "$3" 2> "$3.err"; then
    echo "$1 stopped with an error - last lines of $WORK/$3:"; tail -n 15 "$3" "$3.err" 2>/dev/null
    if grep -qi "buffer overflow" "$3.err" "$3" 2>/dev/null; then
      echo
      echo "\"buffer overflow detected\" is a known fault of Ubuntu's own quantum-espresso package (apt), not of"
      echo "the calculation. Install Quantum ESPRESSO from conda-forge instead - README.md, step 1."
    fi
    exit 1
  fi
}
step "SCF ($NP processes) ..."
qe pw.x scf.in qe_scf.out
grep -q "convergence has been achieved" qe_scf.out || { echo "SCF did not converge - see $WORK/qe_scf.out"; exit 1; }
grep -E "the Fermi energy is|highest occupied" qe_scf.out | tail -n 1
step "bands along the k-path ..."
qe pw.x qe_bands.in bands.out
cp "tmp/$PREFIX.save/data-file-schema.xml" qe_bands.xml
step "projections (projwfc.x) ..."
qe projwfc.x projwfc.in projwfc.out
[ -f qe_proj.projwfc_up ] || { echo "projwfc.x wrote no qe_proj.projwfc_up - see $WORK/projwfc.out"; exit 1; }
cp qe_proj.projwfc_up qe_projwfc_up

# ---------------------------------------------------------------------------------------------- check
# gaps along the path and at the valleys K / K'; with spin-orbit coupling also the sigma (px, py) splitting at Gamma
python3 - qe_bands.xml qe_scf.out <<'PY' | tee "$SUMMARY"
import re, sys, xml.etree.ElementTree as ET
HA = 27.211386245988
root = ET.parse(sys.argv[1]).getroot()
bs = root.find("output/band_structure")
ks = bs.findall("ks_energies")
k = [[float(x) for x in e.find("k_point").text.split()] for e in ks]
eig = [[float(x) * HA for x in e.find("eigenvalues").text.split()] for e in ks]
nel = int(round(float(bs.find("nelec").text)))
flag = lambda tag: (bs.findtext(tag) or "false").strip().lower() == "true"
noncolin = flag("noncolin")
nocc = nel if noncolin else nel // 2                  # occupied bands (spinor bands with spin-orbit coupling)
text = open(sys.argv[2]).read()
ef = [float(x) for x in re.findall(r"the Fermi energy is\s+([-\d.]+)", text)]
ho = [float(x) for x in re.findall(r"highest occupied(?:, lowest unoccupied)? level \(ev\):\s+([-\d.]+)", text)]
ef, what = (ef[-1], "Fermi energy") if ef else ((ho[-1], "highest occupied level") if ho else (None, ""))


def energy(x):
    ax = abs(x)
    return f"{1e6 * x:.1f} micro-eV" if ax < 1e-3 else (f"{1e3 * x:.2f} meV" if ax < 1.0 else f"{x:.4f} eV")


def near(kx, ky):                                     # index of the path point at (kx, ky) (units 2 pi / a), or None
    i = min(range(len(k)), key=lambda j: (k[j][0] - kx) ** 2 + (k[j][1] - ky) ** 2)
    return i if (k[i][0] - kx) ** 2 + (k[i][1] - ky) ** 2 < 1e-8 else None


print(f"{what or 'Fermi energy'} (SCF)".ljust(35) + ": " + (f"{ef:.4f} eV" if ef is not None else "not found"))
print(f"{'k-points on the path':35s}: {len(k)}   (occupied bands: {nocc}{', spinor' if noncolin else ''})")
v = [e[nocc - 1] for e in eig]
c = [e[nocc] for e in eig]
iv, ic = max(range(len(k)), key=lambda i: v[i]), min(range(len(k)), key=lambda i: c[i])
print(f"{'band gap along the path':35s}: {energy(c[ic] - v[iv])}   (VBM at point {iv + 1}, CBM at point {ic + 1})")
for name, (kx, ky) in (("K", (1 / 3, 3 ** -0.5)), ("K'", (2 / 3, 0.0))):
    i = near(kx, ky)
    if i is not None:
        print(f"{'gap at ' + name + ' (point ' + str(i + 1) + ')':35s}: {energy(c[i] - v[i])}   bands near E_F (eV): "
              + "  ".join(f"{x:.6f}" for x in eig[i][max(0, nocc - 2):nocc + 2]))
if noncolin:                                          # the px, py pair at Gamma, split by spin-orbit coupling
    g = eig[0][:nocc]
    top = g[-4:]
    print(f"{'sigma (px, py) splitting at Gamma':35s}: {1e3 * (max(top) - min(top)):.2f} meV   (the atomic spin-orbit "
          "coupling of carbon: about 9 meV)")
PY

# ---------------------------------------------------------------------------------------------- package
cd ..
ZIP=${CASE}_skfitter.zip
rm -f "$ZIP"
FILES="qe_bands.xml qe_bands.in qe_scf.out qe_projwfc_up $SUMMARY"
python3 - "$WORK" "$ZIP" $FILES <<'PY'
import sys, zipfile, os
work, out, files = sys.argv[1], sys.argv[2], sys.argv[3:]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in files:
        z.write(os.path.join(work, f), f)
PY
step "done: $(pwd)/$ZIP  ($FILES)"
