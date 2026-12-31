#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
# Build Kwant (with MUMPS) and tinyarray wheels on Debian/Ubuntu against the system's own MUMPS, install and check
# them. Used by the server image (server/Dockerfile, stage "kwant") and by the web platform tests on GitHub Actions.
#
#   apt-get install build-essential gfortran libmumps-seq-dev
#   sh packaging/negf_wheels/build_kwant_debian.sh /wheels
#
# Writes the wheels to the given folder (default: wheelhouse) and, next to them, runtime-packages.txt: the Debian
# packages whose shared libraries the Kwant extensions load, so an image stage without compilers can install
# exactly those (apt-get install $(cat runtime-packages.txt)).
set -eu
OUT=${1:-wheelhouse}
HERE=$(cd "$(dirname "$0")" && pwd)
SRC=${NEGF_SRC:-build/negf-src}
PY=${PYTHON:-python}
ARCH=$(gcc -print-multiarch)

$PY -m pip install "numpy>=2" scipy "cython>=3" setuptools wheel
$PY "$HERE/prepare_sources.py" --out "$SRC"
$PY "$HERE/mumps_env.py" --libdir "/usr/lib/$ARCH" --incdir /usr/include --kwant-src "$SRC/kwant-1.5.0"
mkdir -p "$OUT"
$PY -m pip wheel --no-build-isolation --no-deps -w "$OUT" "$SRC/tinyarray-1.2.5" "$SRC/kwant-1.5.0"
$PY -m pip install --find-links "$OUT" kwant
$PY "$HERE/smoke_test.py" --require-mumps

# the Debian packages that own the libraries the Kwant extensions link (paths with and without the /usr prefix,
# for systems where dpkg recorded /lib)
KWANT_DIR=$($PY -c "import kwant, os; print(os.path.dirname(kwant.__file__))")
find "$KWANT_DIR" -name '*.so' -exec ldd {} + | awk '/=> \//{print $3}' | sort -u | while read -r lib; do
    for p in "$lib" "$(readlink -f "$lib")" "${lib#/usr}" "$(readlink -f "$lib" | sed 's#^/usr##')"; do
        pkg=$(dpkg -S "$p" 2>/dev/null | head -1 | cut -d: -f1) && [ -n "$pkg" ] && { echo "$pkg"; break; }
    done
done | sort -u > "$OUT/runtime-packages.txt"
echo "Kwant runtime packages: $(tr '\n' ' ' < "$OUT/runtime-packages.txt")"
ls -l "$OUT"
