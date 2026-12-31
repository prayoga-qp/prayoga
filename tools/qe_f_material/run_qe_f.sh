#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
# Quantum ESPRESSO band structure + orbital projections of a small f-electron material, in the files SKFitter reads
# (web: "Quantum ESPRESSO" on the DFT data step; desktop: the same four files):
#
#   qe_bands.xml      pw.x XML of the bands run (k-path, eigenvalues)          - required
#   qe_bands.in       the bands input (its K_POINTS card gives the path labels)
#   qe_scf.out        the SCF output (Fermi energy)
#   qe_projwfc_up     projwfc.x projections (s, p, d, f per atom and m)         - needed for f-orbital colours and
#                                                                                 the on-site starting values
# Usage (in WSL / Linux, from this folder):
#   bash run_qe_f.sh ce            # fcc (gamma) Ce: 1 atom, metal, 4f at the Fermi level          (~5-15 min)
#   bash run_qe_f.sh ceo2          # CeO2 fluorite: 3 atoms, insulator, empty 4f band in the gap   (~10-30 min)
#   NP=8 bash run_qe_f.sh ce       # number of MPI processes (default: all cores, at most 8)
#   PSEUDO_DIR=~/pseudo bash run_qe_f.sh ce     # where the .UPF files are (default: ./pseudo)
#   SOC=1 bash run_qe_f.sh ce      # spin-orbit (needs fully relativistic pseudopotentials, "rel" in the file name);
#                                  # projections then come per j, mj - SKFitter uses them per l (s, p, d, f)
#
# Output: <material>[_soc]/ with the four files, and <material>[_soc]_skfitter.zip of them. See README.md.
set -euo pipefail
cd "$(dirname "$0")"

MAT=${1:-}
case "$MAT" in
  ce|ceo2) ;;
  *) echo "usage: bash run_qe_f.sh ce|ceo2   (see the header of this file)"; exit 2 ;;
esac
SOC=${SOC:-0}
PSEUDO_DIR=$(realpath "${PSEUDO_DIR:-./pseudo}")
NCORES=$(nproc 2>/dev/null || echo 2)
NP=${NP:-$(( NCORES < 8 ? NCORES : 8 ))}
export OMP_NUM_THREADS=1
TAG=$MAT$([ "$SOC" = 1 ] && echo _soc || true)
WORK=$(pwd)/$TAG
PREFIX=$TAG

# ---------------------------------------------------------------------------------------------- checks
for exe in pw.x projwfc.x; do
  command -v "$exe" >/dev/null || { echo "$exe not found: install Quantum ESPRESSO (README.md, step 1)"; exit 1; }
done
if [ "$NP" -gt 1 ] && command -v mpirun >/dev/null; then RUN="mpirun -np $NP"; else RUN=""; NP=1; fi

pick() {   # pick ELEMENT: the one .UPF file for the element in PSEUDO_DIR (with "rel" in the name for SOC)
  local el=$1 files
  mapfile -t files < <(find "$PSEUDO_DIR" -maxdepth 1 -type f \( -iname "${el}.*upf" -o -iname "${el}_*upf" -o -iname "${el}-*upf" \) | sort)
  if [ "$SOC" = 1 ]; then mapfile -t files < <(printf '%s\n' "${files[@]}" | grep -i 'rel' || true)
  else mapfile -t files < <(printf '%s\n' "${files[@]}" | grep -vi 'rel' || true); fi
  if [ "${#files[@]}" -eq 0 ] || [ -z "${files[0]}" ]; then
    echo "no $el pseudopotential in $PSEUDO_DIR$([ "$SOC" = 1 ] && echo ' (fully relativistic: \"rel\" in the name)')" >&2
    echo "see README.md, step 2" >&2
    exit 1
  fi
  [ "${#files[@]}" -gt 1 ] && echo "note: several $el files, using $(basename "${files[0]}")" >&2
  basename "${files[0]}"
}
PP_CE=$(pick Ce)
grep -qiE 'number_of_wfc|PP_CHI' "$PSEUDO_DIR/$PP_CE" || echo "warning: $PP_CE has no atomic wavefunctions - projwfc.x cannot project"
if [ "$MAT" = ceo2 ]; then PP_O=$(pick O); fi

# ---------------------------------------------------------------------------------------------- inputs
mkdir -p "$WORK"
cd "$WORK"
SPIN=""
if [ "$SOC" = 1 ]; then SPIN="  noncolin = .true.
  lspinorb = .true."; fi

if [ "$MAT" = ce ]; then
  # gamma-Ce, fcc, a = 5.161 A (9.753 bohr); valence 5s2 5p6 4f1 5d1 6s2 = 12 electrons with the usual PPs
  CELL="  ibrav = 2
  celldm(1) = 9.753
  nat = 1
  ntyp = 1"
  SPECIES="ATOMIC_SPECIES
  Ce 140.116 $PP_CE"
  POS="ATOMIC_POSITIONS alat
  Ce 0.00 0.00 0.00"
  KSCF="K_POINTS automatic
  16 16 16 0 0 0"
  SMEAR="  occupations = 'smearing'
  smearing = 'mv'
  degauss = 0.02"
  NB_SCF=20; NB_BANDS=24
else
  # CeO2 fluorite, a = 5.411 A (10.225 bohr); Ce 4f empty (a narrow band in the O 2p - Ce 5d gap)
  CELL="  ibrav = 2
  celldm(1) = 10.225
  nat = 3
  ntyp = 2"
  SPECIES="ATOMIC_SPECIES
  Ce 140.116 $PP_CE
  O   15.999 $PP_O"
  POS="ATOMIC_POSITIONS alat
  Ce  0.00  0.00  0.00
  O   0.25  0.25  0.25
  O  -0.25 -0.25 -0.25"
  KSCF="K_POINTS automatic
  8 8 8 0 0 0"
  SMEAR="  occupations = 'smearing'
  smearing = 'gaussian'
  degauss = 0.005"
  NB_SCF=30; NB_BANDS=34
fi
if [ "$SOC" = 1 ]; then NB_SCF=$((2 * NB_SCF)); NB_BANDS=$((2 * NB_BANDS)); fi

# fcc path (Cartesian, units 2 pi / a - independent of the lattice-vector convention): G X W K G L U W L K
KPATH="K_POINTS tpiba_b
10
  0.000 0.000 0.000 30 ! G
  1.000 0.000 0.000 15 ! X
  1.000 0.500 0.000 10 ! W
  0.750 0.750 0.000 30 ! K
  0.000 0.000 0.000 25 ! G
  0.500 0.500 0.500 20 ! L
  1.000 0.250 0.250 10 ! U
  1.000 0.500 0.000 20 ! W
  0.500 0.500 0.500 20 ! L
  0.750 0.750 0.000  1 ! K"

pw_input() {   # pw_input CALCULATION NBND KPOINTS
  cat <<EOF
&CONTROL
  calculation = '$1'
  prefix = '$PREFIX'
  outdir = './tmp'
  pseudo_dir = '$PSEUDO_DIR'
  verbosity = 'high'
/
&SYSTEM
$CELL
  ecutwfc = 50
  ecutrho = 400
  nbnd = $2
$SMEAR
$SPIN
/
&ELECTRONS
  conv_thr = 1.0d-9
  mixing_beta = 0.3
/
$SPECIES
$POS
$3
EOF
}
pw_input scf "$NB_SCF" "$KSCF" > scf.in
pw_input bands "$NB_BANDS" "$KPATH" > qe_bands.in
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
      echo "the calculation. Install Quantum ESPRESSO from conda-forge instead - README.md, step 1 (option A)."
    fi
    exit 1
  fi
}
step "SCF ($NP processes) ..."
qe pw.x scf.in qe_scf.out
grep -q "convergence has been achieved" qe_scf.out || { echo "SCF did not converge - see $WORK/qe_scf.out"; exit 1; }
grep -E "the Fermi energy is|highest occupied" qe_scf.out | tail -n 1
step "bands along G-X-W-K-G-L-U-W-L-K ..."
qe pw.x qe_bands.in bands.out
cp "tmp/$PREFIX.save/data-file-schema.xml" qe_bands.xml
step "projections (projwfc.x) ..."
qe projwfc.x projwfc.in projwfc.out
[ -f qe_proj.projwfc_up ] || { echo "projwfc.x wrote no qe_proj.projwfc_up - see $WORK/projwfc.out"; exit 1; }
cp qe_proj.projwfc_up qe_projwfc_up
if grep -qE "\(l=3" projwfc.out; then
  echo "f states found in the projections:"; grep -E "state #.*\(l=3" projwfc.out | head -n 3
else
  echo "WARNING: no f (l=3) states in the projections - the pseudopotential lacks a 4f wavefunction;"
  echo "         the bands are fine, but SKFitter cannot show the f weight (README.md, step 2)."
fi

# ---------------------------------------------------------------------------------------------- package
cd ..
ZIP=${TAG}_skfitter.zip
rm -f "$ZIP"
if command -v zip >/dev/null; then
  (cd "$WORK" && zip -q "../$ZIP" qe_bands.xml qe_bands.in qe_scf.out qe_projwfc_up)
else
  python3 - "$WORK" "$ZIP" <<'PY'
import sys, zipfile, os
work, out = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up"):
        z.write(os.path.join(work, f), f)
PY
fi
step "done: $(pwd)/$ZIP  (qe_bands.xml, qe_bands.in, qe_scf.out, qe_projwfc_up)"
