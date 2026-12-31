#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
# W0 of the Wannier sub-module: check the toolchain (Quantum ESPRESSO's pw.x and pw2wannier90.x, Wannier90's
# wannier90.x) on the Wannier90 tutorial examples, and time them for the plan limits. No PRAYOGA code is used.
#
#   bash run_w0.sh <wannier90 source tree> [work dir]
#
#   <wannier90 source tree>  an unpacked Wannier90 3.1.0 release (examples/, test-suite/, pseudo/), e.g. the
#                            source tarball (Ubuntu: wannier90_3.1.0+ds.orig.tar.xz)
#   QE_BIN   folder of pw.x and pw2wannier90.x (default: from PATH)
#   W90_BIN  folder of wannier90.x (default: from PATH)
#   NP       MPI processes for pw.x / pw2wannier90.x (default 1: run without mpirun)
#   SKIP_FE  set to 1 to leave out bcc Fe (about 10 minutes on one core)
#
# Route B (interface files in, wannier90.x only): the test-suite cases 01 GaAs, 03 Si (disentanglement), 04 Cu,
# 11_1 / 11_2 Si; each final state is compared with the test-suite benchmark.
# Route A (from DFT): example 11 Si (scf, nscf on the full 4x4x4 mesh, wannier90 -pp, pw2wannier90, wannier90),
# compared with benchmark 11_1 (other QE versions and pseudopotential builds give spreads a few 1e-2 apart);
# example 08 bcc Fe, collinear (spin up and down from one nscf; no benchmark: moment, spreads, convergence).
# Results: <work dir>/summary.txt
set -u
SRC=$(cd "${1:?usage: run_w0.sh <wannier90 source tree> [work dir]}" && pwd)
WORK=$(mkdir -p "${2:-./w0}" && cd "${2:-./w0}" && pwd)
HERE=$(cd "$(dirname "$0")" && pwd)
PW=${QE_BIN:+$QE_BIN/}pw.x; P2W=${QE_BIN:+$QE_BIN/}pw2wannier90.x; W90=${W90_BIN:+$W90_BIN/}wannier90.x
NP=${NP:-1}
export OMP_NUM_THREADS=1 OMPI_ALLOW_RUN_AS_ROOT=1 OMPI_ALLOW_RUN_AS_ROOT_CONFIRM=1
SUM=$WORK/summary.txt; : > "$SUM"
say() { echo "$*" | tee -a "$SUM"; }
mpi() { if [ "$NP" -gt 1 ]; then mpirun -np "$NP" "$@"; else "$@"; fi; }
# timed LOG CMD...: run CMD with its output in LOG, print the wall time in seconds
timed() { local log=$1 s=$EPOCHREALTIME; shift; "$@" > "$log" 2>&1; local r=$?
  awk -v a="$s" -v b="$EPOCHREALTIME" 'BEGIN { printf "%.1f", b - a }'; return $r; }
FAILED=0
check() { local out; out=$(python3 "$HERE/compare_wout.py" "$@" 2>&1) || FAILED=$((FAILED + 1)); echo "$out"; }
unbz() { python3 -c "import bz2,shutil,sys; shutil.copyfileobj(bz2.open(sys.argv[1]), open(sys.argv[2], 'wb'))" "$1" "$2"; }

say "W0 toolchain check  $(date -u +%FT%TZ)"
for p in "$PW" "$P2W" "$W90"; do
  if command -v "$p" >/dev/null 2>&1; then say "  found $(command -v "$p")"; else say "  MISSING $p"; exit 1; fi
done

say ""; say "Route B: interface files -> wannier90.x, against the test-suite benchmarks"
for t in testw90_example01 testw90_example03 testw90_example04 testw90_example11_1 testw90_example11_2; do
  d=$WORK/B_$t; rm -rf "$d"; mkdir -p "$d"
  for f in "$SRC/test-suite/tests/$t"/*; do               # links (the .bz2 checkpoints) resolved, then unpacked
    real=$(readlink -f "$f"); b=$(basename "$f")
    case "$b" in *.bz2) unbz "$real" "$d/${b%.bz2}" ;; *) cp "$real" "$d/$b" ;; esac
  done
  inp=$(cd "$d" && ls benchmark.out.default.inp=* | sed 's/.*inp=//'); seed=${inp%.win}
  sec=$(cd "$d" && timed run.log "$W90" "$seed")
  [ -n "${VERSION_SAID:-}" ] || { VERSION_SAID=1; say "  wannier90.x $(grep -m1 -o 'Release: [0-9.]*' "$d/$seed.wout")"; }
  say "  $t ($seed, ${sec} s): $(check "$d/$seed.wout" "$d/benchmark.out.default.inp=$inp")"
done

route_a() {   # $1 example dir name, $2 prefix of the scf/nscf inputs, $3... seednames
  local ex=$1 pre=$2; shift 2
  local d=$WORK/A_$ex; rm -rf "$d"; cp -r "$SRC/examples/$ex" "$d"; cd "$d" || return 1
  sed -i "s#'\.\./\.\./pseudo/'#'$SRC/pseudo/'#" "$pre.scf" "$pre.nscf"
  sed -i "s/write_unk *= *\.true\./write_unk = .false./" ./*.pw2wan
  local t1 t2; t1=$(timed scf.out mpi "$PW" -in "$pre.scf"); t2=$(timed nscf.out mpi "$PW" -in "$pre.nscf")
  say "  $ex: scf ${t1} s, nscf ${t2} s$(grep 'total magnetization' scf.out | tail -1 | tr -s ' ' | sed 's/^/,/')"
  for s in "$@"; do
    local tp tw tf
    tp=$(timed "pp_$s.log" "$W90" -pp "$s"); tw=$(timed "pw2wan_$s.out" mpi "$P2W" -in "$s.pw2wan"); tf=$(timed "w90_$s.log" "$W90" "$s")
    [ -s "$s.amn" ] && [ -s "$s.mmn" ] && [ -s "$s.eig" ] || { say "    $s: pw2wannier90 wrote no .amn/.mmn/.eig"; FAILED=$((FAILED + 1)); continue; }
    grep -q "Final State" "$s.wout" || { say "    $s: wannier90.x did not finish"; FAILED=$((FAILED + 1)); continue; }
    say "    $s: -pp ${tp} s, pw2wannier90 ${tw} s, wannier90 ${tf} s, $(grep -A12 'Final State' "$s.wout" | grep -m1 'Omega Total' | tr -s ' ')"
  done
  cd "$WORK" || return 1
}

say ""; say "Route A: DFT -> nscf -> pw2wannier90 -> wannier90"
route_a example11 silicon silicon
say "    against benchmark 11_1: $(check "$WORK/A_example11/silicon.wout" \
  "$SRC/test-suite/tests/testw90_example11_1/benchmark.out.default.inp=silicon.win" --tol 0.05)"
if [ "${SKIP_FE:-0}" != 1 ]; then route_a example08 iron iron_up iron_dn; fi
say ""; say "done ($FAILED failed); files in $WORK"
[ "$FAILED" -eq 0 ]
