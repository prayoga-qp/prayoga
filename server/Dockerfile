# PRAYOGA API server and job workers (one image, three roles: api / worker / beat), and the Quantum ESPRESSO worker
# (the same image plus pw.x / projwfc.x; target qe-worker).
# Build from the repository root:   docker build -f server/Dockerfile -t prayoga-server .
#                                   docker build -f server/Dockerfile --target qe-worker -t prayoga-qe-worker .

# --- Kwant (NEGF Transport) with MUMPS: compiled here against Debian's MUMPS (packaging/negf_wheels/
# build_kwant_debian.sh), so the server image needs no compilers; it installs the wheels and the runtime libraries
# listed in runtime-packages.txt. The script checks that Kwant solves with MUMPS. If Kwant cannot be built, the image
# is still made without it: the site keeps running and NEGF Transport jobs say that Kwant is
# missing (GET /api/negf/status). CI checks the image has Kwant with MUMPS, so a release never ships without it.
FROM python:3.11-slim AS kwant
ENV PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends build-essential gfortran libmumps-seq-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY packaging/negf_wheels/build_kwant_debian.sh packaging/negf_wheels/prepare_sources.py \
     packaging/negf_wheels/mumps_env.py packaging/negf_wheels/smoke_test.py packaging/negf_wheels/
COPY third_party/kwant-patches third_party/kwant-patches
# deploy/wheels (README there): with ALL_WHEELS, numpy / scipy / Cython / setuptools come from those wheels only, and
# the Kwant and tinyarray source releases from its .tar.gz files (prepare_sources.py checks their SHA-256 sums)
COPY deploy/wheels/ /tmp/wheels/
RUN mkdir -p build/negf-src/sdists && (cp /tmp/wheels/kwant-1.5.0.tar.gz /tmp/wheels/tinyarray-1.2.5.tar.gz \
        build/negf-src/sdists/ 2>/dev/null || true) \
    && if [ -f /tmp/wheels/ALL_WHEELS ]; then export PIP_NO_INDEX=1 PIP_FIND_LINKS=/tmp/wheels; fi \
    && (sh packaging/negf_wheels/build_kwant_debian.sh /wheels \
    || (echo "Kwant was NOT built: the image is made without NEGF Transport's solver" \
        && rm -rf /wheels && mkdir -p /wheels && touch /wheels/runtime-packages.txt))

FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DEFAULT_TIMEOUT=100 PIP_RETRIES=10 MPLBACKEND=Agg \
    OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2

RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*

WORKDIR /src
# the science core (skfitter, prayoga_*) first: it changes less often than the server
COPY pyproject.toml ./
# the lock of the image's Python packages (every package pinned; tools/release/lock.py, checked in CI): every pip step
COPY server/constraints.txt /tmp/constraints.txt
# Its dependencies in a layer of their own, so that a code change does not download them all again. Wheels put in
# deploy/wheels/ are offered to pip next to PyPI: a package whose PyPI index a network cuts off (ray's is very
# large) is still found there (deploy/wheels/README.md). With deploy/wheels/ALL_WHEELS (the full set downloaded on
# the host, as the README says) pip uses only those wheels (PIP_NO_INDEX; offered beside PyPI, pip still took
# PyPI's copies of the same versions), SKFitter included.
COPY deploy/wheels/ /tmp/wheels/
RUN python -c "import tomllib; print('\\n'.join(tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']))" \
        > /tmp/core-requirements.txt \
    && if [ -f /tmp/wheels/ALL_WHEELS ]; then export PIP_NO_INDEX=1 PIP_FIND_LINKS=/tmp/wheels; fi \
    && pip install --find-links /tmp/wheels -c /tmp/constraints.txt -r /tmp/core-requirements.txt
COPY docs/CORE_PACKAGE.md docs/
# Slater-Koster fits: SKFitter 1.1.5 comes from PyPI as a dependency (pyproject.toml; its tag v1.1.5 = commit d30c57f);
# PRAYOGA keeps its references (read with prayoga_core.references)
COPY skfitter/skfitter_references skfitter/skfitter_references
# Quantum ESPRESSO recipes, pseudopotential library and runner (prayoga_dft.qe, prayoga_dft.qe_library, prayoga_dft.qe_run)
COPY dft/prayoga_dft dft/prayoga_dft
COPY core/prayoga_core core/prayoga_core
COPY tb/prayoga_tb tb/prayoga_tb
COPY properties/prayoga_properties properties/prayoga_properties
COPY wannier/prayoga_wannier wannier/prayoga_wannier
COPY negf/prayoga_negf negf/prayoga_negf
COPY sk/prayoga_sk sk/prayoga_sk
COPY compat compat
COPY branding branding
RUN if [ -f /tmp/wheels/ALL_WHEELS ]; then export PIP_NO_INDEX=1 PIP_FIND_LINKS=/tmp/wheels; fi \
    && pip install --find-links /tmp/wheels -c /tmp/constraints.txt .
# prayoga-wb (GPL-2.0-or-later): WannierBerri's separate program, which Properties start with `python -m prayoga_wb
# serve` and talk to with JSON messages and files only (docs/LICENSES.md, "WannierBerri boundary"). Its source stays
# in the image at /src/wbdriver. WannierBerri 26.11 with numba and fortio; irrep (GPL-3.0) and ray must not be in the
# image: the check fails the build if anything pulled them in.
COPY wbdriver wbdriver
RUN if [ -f /tmp/wheels/ALL_WHEELS ]; then export PIP_NO_INDEX=1 PIP_FIND_LINKS=/tmp/wheels; fi \
    && pip install --find-links /tmp/wheels -c /tmp/constraints.txt ./wbdriver \
    && python -c "import importlib.util as u; bad = [m for m in ('irrep', 'ray') if u.find_spec(m)]; assert not bad, bad" \
    && python -m prayoga_wb status | python -c "import json, sys; s = json.load(sys.stdin); print('prayoga-wb:', s); assert s['engine']['ok'], s"

COPY server/requirements.txt server/
RUN if [ -f /tmp/wheels/ALL_WHEELS ]; then export PIP_NO_INDEX=1 PIP_FIND_LINKS=/tmp/wheels; fi \
    && pip install --find-links /tmp/wheels -c /tmp/constraints.txt -r server/requirements.txt
# Kwant for NEGF Transport (stage "kwant"): its wheels and the Debian libraries they load (MUMPS, BLAS, ...)
# Only the libraries this image does not have yet are installed (nothing already here is upgraded).
COPY --from=kwant /wheels /tmp/kwant-wheels
RUN if ls /tmp/kwant-wheels/kwant-*.whl >/dev/null 2>&1; then ( set -e; \
        missing=$(for p in $(cat /tmp/kwant-wheels/runtime-packages.txt); do dpkg -s "$p" >/dev/null 2>&1 || echo "$p"; done); \
        if [ -n "$missing" ]; then apt-get update && apt-get install -y --no-install-recommends $missing \
            && rm -rf /var/lib/apt/lists/*; fi; \
        pip install --no-index --find-links /tmp/kwant-wheels kwant; \
        python -c "from kwant.solvers import default; print('Kwant solver:', default.smodule.__name__)" \
      ) || echo "Kwant could NOT be installed: the image is made without NEGF Transport's solver"; \
    else echo "no Kwant wheels: the image is made without NEGF Transport's solver"; fi; \
    rm -rf /tmp/kwant-wheels

COPY server /app
# the illustrative projects (DFT files, set-up and guide of each; "Materials - Illustrative Projects")
COPY examples /srv/examples
ENV PRAYOGA_EXAMPLES_DIR=/srv/examples
# licences (docs/LICENSES.md): PRAYOGA's, this image's third-party notices, and its Python packages' licences
COPY LICENSE /usr/share/doc/prayoga/LICENSE
COPY deploy/notices/server.md /usr/share/doc/prayoga/THIRD_PARTY_NOTICES.md
COPY deploy/notices/licenses/ /usr/share/doc/prayoga/licenses/
COPY tools/licensing/inventory.py /tmp/licence_inventory.py
RUN python /tmp/licence_inventory.py > /usr/share/doc/prayoga/python-packages.md && rm /tmp/licence_inventory.py
WORKDIR /app
# the mount points of the files and work volumes must exist and belong to the prayoga user (else Docker makes them root's)
RUN useradd --create-home --uid 1000 prayoga && mkdir -p /data/files /data/work && chown -R prayoga /data
USER prayoga

EXPOSE 8000
# api (default); the worker and beat services override the command in docker-compose.yml
CMD ["sh", "-c", "alembic upgrade head && uvicorn prayoga_server.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]

# --- Quantum ESPRESSO from conda-forge in its own prefix: pw.x, projwfc.x, Open MPI, and for the Wannier sub-module
# of Tight Binding pw2wannier90.x and wannier90.x (qe=7.5 ships Wannier90 3.1.0; W0, Oct 2026); built only for
# qe-worker. The build stops if one of them is missing.
FROM condaforge/miniforge3:latest AS qe
RUN conda create -y -q -p /opt/qe -c conda-forge --override-channels "qe=7.5" && conda clean -a -y \
    && /opt/qe/bin/pw.x -h >/dev/null 2>&1 </dev/null; test -x /opt/qe/bin/pw.x && test -x /opt/qe/bin/projwfc.x && test -x /opt/qe/bin/pp.x \
    && test -x /opt/qe/bin/bands.x && test -x /opt/qe/bin/pw2wannier90.x && test -x /opt/qe/bin/wannier90.x

# --- Quantum ESPRESSO with libxc (the libxc library of exchange-correlation functionals; Oct 2026). conda-forge's
# qe=7.5 is built without libxc, so QE 7.5 itself is compiled here from its source with libxc and installed over the
# conda programs in /opt/qe (pw.x, projwfc.x, pw2wannier90.x, ph.x, ...: the whole suite, the same version 7.5). It
# uses the libraries of /opt/qe at run time (Open MPI, FFTW, BLAS/LAPACK; rpath /opt/qe/lib) and is compiled in a
# throw-away environment with the same Open MPI version and the compilers, as wannier90.x below. libxc is compiled
# first into /opt/qe, with the Fortran 2003 interface QE needs, and with DISABLE_FHC (QE's user guide: libxc after
# 5.0.0 otherwise enforces the Fermi-hole curvature, which spoils the convergence of some meta-GGAs).
# A functional of libxc is chosen in a pw.x input with input_dft, e.g. input_dft='XC-000I-000I-101L-130L-000I-000I'
# (PBE from libxc) or by libxc's names, see QE's user guide ("libxc"). QE_LIBXC=0 keeps conda-forge's programs
# (no libxc, a quicker first build): docker compose build --build-arg QE_LIBXC=0 worker-qe.
# The step stops the build if pw.x does not link libxc, if a library is missing, or if pw.x does not start.
# The archiver, ranlib and nm are named explicitly: QE is configured with the MPI wrappers (mpicc / mpif90), whose
# names carry no toolchain prefix, so CMake looks for a plain 'ar', which neither the miniforge image nor conda's
# binutils (x86_64-conda-linux-gnu-ar, ...) provide, and linking the static libraries (libqe_wannier90.a) fails.
# CMake is kept below 4: CMake 4 dropped compatibility with cmake_minimum_required() < 3.5, which libxc 6.2.2
# (and some of QE's sub-modules) still declare (CMAKE_POLICY_VERSION_MINIMUM is set for libxc as well).
# QE_BUILD_JOBS: compile jobs at most (default 8; 0 = one per core). libxc's and QE's sources compile in parallel, and
# on a machine with many cores (-j 32 on a 32-core WSL VM next to a running stack) gcc crashed with an internal compiler
# error while parsing a libxc file (25 Nov): memory, not the code. QE_GCC_VERSION pins the conda-forge GCC / gfortran of
# the throw-away build environments (15.3.0: what c-compiler / fortran-compiler 2.0.0 gave since August 2026, the
# compilers of the working images); empty = whatever conda-forge's c-compiler / fortran-compiler pick now. The compilers
# used are written to /opt/qe/share/doc/prayoga/build-compilers.txt.
# QE_NATX: Modules/parameters.f90's natx, the most atoms a cell with a HUBBARD card (DFT+U, U+V) may have - QE's own
# 50 stops pw.x in card_hubbard ("Too many atoms. Increase the value of natx") on a 64-atom NiO U+V supercell for
# phonons (22 Dec). Raised to 256 here (the Advanced plan's phonon supercells: at most 128 atoms). Not higher by
# default: the input's Hubbard_V array is natx x 27 natx x 4 numbers, 57 MB per MPI process at 256 (864 MB at 1000).
# The other limits there (ntypx 10 species, npk 40000 k-points, lmaxx) do not grow with a supercell: its species and
# labels are the cell's, and its k-points fewer. The step stops if natx is not found or not changed, prints the file's
# parameters and where natx is used, and records them in /opt/qe/share/doc/prayoga/qe-limits.json, which the runner
# reads (prayoga_dft.qe_run.compiled_limits) and the API's Check assumes (prayoga_dft.qe.QE_NATX; PRAYOGA_QE_NATX).
# With QE_LIBXC=0 (conda-forge's QE) the file records QE's own 50: set PRAYOGA_QE_NATX=50 for that build.
ARG QE_LIBXC=1
ARG QE_VERSION=7.5
ARG LIBXC_VERSION=6.2.2
ARG QE_BUILD_JOBS=8
ARG QE_GCC_VERSION=15.3.0
ARG QE_NATX=256
RUN set -eux; \
    mkdir -p /opt/qe/share/doc/prayoga; \
    if [ "${QE_LIBXC}" != "1" ]; then echo "QE_LIBXC=${QE_LIBXC}: Quantum ESPRESSO from conda-forge, without libxc"; \
        echo '{"natx": 50, "source": "conda-forge qe (QE default natx)"}' > /opt/qe/share/doc/prayoga/qe-limits.json; \
        exit 0; fi; \
    OMPI="$(conda list -p /opt/qe --json '^openmpi$' | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["version"])')"; \
    GCC_PIN=""; if [ -n "${QE_GCC_VERSION}" ]; then GCC_PIN="gcc=${QE_GCC_VERSION} gfortran=${QE_GCC_VERSION}"; fi; \
    conda create -y -q -p /opt/qebuild -c conda-forge --override-channels "openmpi=${OMPI}" openmpi-mpicc \
        openmpi-mpifort c-compiler fortran-compiler ${GCC_PIN} "cmake>=3.20,<4" make git pkg-config; \
    B=/opt/qebuild/bin; CC="$(ls ${B}/*-linux-gnu-gcc | head -1)"; FC="$(ls ${B}/*-linux-gnu-gfortran | head -1)"; \
    AR="$(ls ${B}/*-linux-gnu-ar | head -1)"; RANLIB="$(ls ${B}/*-linux-gnu-ranlib | head -1)"; NM="$(ls ${B}/*-linux-gnu-nm | head -1)"; \
    test -x "${AR}" && test -x "${RANLIB}" && test -x "${NM}"; \
    export PATH="${B}:${PATH}" OPAL_PREFIX=/opt/qebuild OMPI_CC="${CC}" OMPI_FC="${FC}"; \
    N="$(nproc)"; if [ "${QE_BUILD_JOBS:-0}" -gt 0 ] && [ "${QE_BUILD_JOBS}" -lt "${N}" ]; then N="${QE_BUILD_JOBS}"; fi; \
    { echo "QE / libxc build (server/Dockerfile, stage qe): ${N} compile jobs"; "${CC}" --version | head -1; \
      "${FC}" --version | head -1; } > /opt/qe/share/doc/prayoga/build-compilers.txt; \
    cat /opt/qe/share/doc/prayoga/build-compilers.txt; \
    # libxc (serial C library with the Fortran interface) into /opt/qe
    python3 -c "import urllib.request as u; u.urlretrieve('https://gitlab.com/libxc/libxc/-/archive/${LIBXC_VERSION}/libxc-${LIBXC_VERSION}.tar.gz', '/tmp/libxc.tar.gz')"; \
    mkdir -p /tmp/libxc && tar -xzf /tmp/libxc.tar.gz -C /tmp/libxc --strip-components 1; \
    cmake -S /tmp/libxc -B /tmp/libxc/build -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/opt/qe \
        -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_C_COMPILER="${CC}" -DCMAKE_Fortran_COMPILER="${FC}" \
        -DBUILD_SHARED_LIBS=ON -DENABLE_FORTRAN=ON -DDISABLE_FHC=ON -DBUILD_TESTING=OFF -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
        -DCMAKE_AR="${AR}" -DCMAKE_RANLIB="${RANLIB}" -DCMAKE_NM="${NM}" \
        -DCMAKE_INSTALL_RPATH=/opt/qe/lib; \
    cmake --build /tmp/libxc/build -j "${N}"; cmake --install /tmp/libxc/build; \
    # Quantum ESPRESSO from its git tag, with its sub-modules (Wannier90 library, mbd, devxlib, ...)
    git clone -q --depth 1 --branch "qe-${QE_VERSION}" --recurse-submodules https://gitlab.com/QEF/q-e.git /tmp/q-e; \
    sed -i -E 's/find_package\(Libxc [0-9.]+ /find_package(Libxc /' /tmp/q-e/CMakeLists.txt; \
    # natx (QE_NATX, see above): changed before the build, checked, and recorded with the file's other parameters
    P=/tmp/q-e/Modules/parameters.f90; grep -Eiq '^[^!]*natx[[:space:]]*=[[:space:]]*[0-9]+' "${P}"; \
    sed -i -E "s/^([^!]*natx[[:space:]]*=[[:space:]]*)[0-9]+/\1${QE_NATX}/I" "${P}"; \
    grep -Eiq "^[^!]*natx[[:space:]]*=[[:space:]]*${QE_NATX}([^0-9]|$)" "${P}"; \
    grep -Ein '^[^!]*=[[:space:]]*[0-9]+' "${P}"; grep -rnIi --include=*.f90 '\bnatx\b' /tmp/q-e/Modules /tmp/q-e/PW/src | head -40; \
    python3 -c 'import json, re, sys; t = open(sys.argv[1]).read(); \
v = {k.lower(): int(n) for k, n in re.findall(r"^[^!\n]*?\b(natx|ntypx|npk|lmaxx|sc_size)\s*=\s*([0-9]+)", t, re.I | re.M)}; \
v["source"] = "QE " + sys.argv[2] + " from source, Modules/parameters.f90 (server/Dockerfile QE_NATX)"; \
json.dump(v, open("/opt/qe/share/doc/prayoga/qe-limits.json", "w"), indent=1)' "${P}" "${QE_VERSION}"; \
    cat /opt/qe/share/doc/prayoga/qe-limits.json; \
    python3 -c 'import json, sys; assert json.load(open("/opt/qe/share/doc/prayoga/qe-limits.json"))["natx"] == int(sys.argv[1])' "${QE_NATX}"; \
    cmake -S /tmp/q-e -B /tmp/q-e/build -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/opt/qe \
        -DCMAKE_C_COMPILER=mpicc -DCMAKE_Fortran_COMPILER=mpif90 -DCMAKE_PREFIX_PATH=/opt/qe \
        -DQE_ENABLE_MPI=ON -DQE_ENABLE_OPENMP=OFF -DQE_ENABLE_LIBXC=ON -DLIBXC_INCLUDE_DIR=/opt/qe/include \
        -DCMAKE_AR="${AR}" -DCMAKE_RANLIB="${RANLIB}" -DCMAKE_NM="${NM}" \
        -DBLA_VENDOR=Generic -DCMAKE_INSTALL_RPATH=/opt/qe/lib -DCMAKE_EXE_LINKER_FLAGS="-Wl,-rpath,/opt/qe/lib" \
        -DCMAKE_SHARED_LINKER_FLAGS="-Wl,-rpath,/opt/qe/lib"; \
    cmake --build /tmp/q-e/build -j "${N}"; cmake --install /tmp/q-e/build; \
    cd / && rm -rf /tmp/libxc /tmp/libxc.tar.gz /tmp/q-e /opt/qebuild && conda clean -a -y; \
    for x in pw.x projwfc.x pp.x bands.x pw2wannier90.x ph.x q2r.x matdyn.x; do \
        test -x "/opt/qe/bin/${x}"; \
        if ldd "/opt/qe/bin/${x}" | grep -q "not found"; then ldd "/opt/qe/bin/${x}"; exit 1; fi; \
    done; \
    ldd /opt/qe/bin/pw.x | grep -E "libxc|libmpi|fftw|blas|lapack"; \
    ldd /opt/qe/bin/pw.x | grep -q libxc; \
    unset OPAL_PREFIX OMPI_CC OMPI_FC; export PATH="/opt/qe/bin:${PATH#${B}:}"; \
    cd /tmp && OMPI_ALLOW_RUN_AS_ROOT=1 OMPI_ALLOW_RUN_AS_ROOT_CONFIRM=1 timeout 120 /opt/qe/bin/pw.x </dev/null \
        >/tmp/pw-start.out 2>&1 || true; \
    grep -q "PWSCF v\.${QE_VERSION}" /tmp/pw-start.out || { cat /tmp/pw-start.out; exit 1; }; rm -f /tmp/pw-start.out

# --- a parallel wannier90.x: the wannier90.x that comes with qe=7.5 is a serial build, and on a worker with many
# cores the serial disentanglement and localisation were most of a big route-A job (iron on 10^3: 13-17 min per spin
# channel, the nscf on 12 processes 4 min). Wannier90 3.1.0 - the version the engine reads (.chk, .wout) - is compiled
# here with MPI against the Open MPI of /opt/qe (a throw-away environment with the same Open MPI version and the
# Fortran compiler) and replaces it; it links /opt/qe/lib at run time (rpath). conda-forge's own wannier90 package is
# 4.x. prayoga_wannier starts it under mpirun when ldd shows libmpi (WANNIER90_MPI=1 / 0 forces it). postw90.x is
# built in the same make: it must be the build that wrote the .chk it reads (recipe postw90: keep_files).
# server/docker/wannier90-3.1.0-mpi.patch fixes 3.1.0's MPI build, which segfaults on 2+ processes when optimised.
ARG W90_VERSION=3.1.0
COPY server/docker/wannier90-3.1.0-mpi.patch /tmp/wannier90-mpi.patch
RUN set -eux; \
    OMPI="$(conda list -p /opt/qe --json '^openmpi$' | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["version"])')"; \
    GCC_PIN=""; if [ -n "${QE_GCC_VERSION}" ]; then GCC_PIN="gfortran=${QE_GCC_VERSION}"; fi; \
    conda create -y -q -p /opt/w90build -c conda-forge --override-channels "openmpi=${OMPI}" openmpi-mpifort \
        fortran-compiler ${GCC_PIN} make patch; \
    python3 -c "import urllib.request as u; u.urlretrieve('https://github.com/wannier-developers/wannier90/archive/refs/tags/v${W90_VERSION}.tar.gz', '/tmp/w90.tar.gz')"; \
    mkdir -p /tmp/w90 && tar -xzf /tmp/w90.tar.gz -C /tmp/w90 --strip-components 1; \
    /opt/w90build/bin/patch -d /tmp/w90 -p1 < /tmp/wannier90-mpi.patch; \
    printf '%s\n' 'F90 = mpif90' 'COMMS = mpi' 'MPIF90 = mpif90' 'FCOPTS = -O2 -fallow-argument-mismatch' \
        'LDOPTS = -O2 -Wl,-rpath,/opt/qe/lib' 'LIBS = -L/opt/qe/lib -llapack -lblas' > /tmp/w90/make.inc; \
    FC="$(ls /opt/w90build/bin/*-gfortran | head -1)"; \
    mkdir -p /opt/qe/share/doc/prayoga; \
    "${FC}" --version | head -1 | sed 's/^/Wannier90 build: /' >> /opt/qe/share/doc/prayoga/build-compilers.txt; \
    cd /tmp/w90 && PATH="/opt/w90build/bin:${PATH}" OPAL_PREFIX=/opt/w90build OMPI_FC="${FC}" make wannier post; \
    install -m 755 /tmp/w90/wannier90.x /opt/qe/bin/wannier90.x; \
    install -m 755 /tmp/w90/postw90.x /opt/qe/bin/postw90.x; \
    cd / && rm -rf /tmp/w90 /tmp/w90.tar.gz /tmp/wannier90-mpi.patch /opt/w90build && conda clean -a -y; \
    ldd /opt/qe/bin/wannier90.x | grep -q libmpi; ldd /opt/qe/bin/postw90.x | grep -q libmpi; \
    for x in wannier90.x postw90.x; do \
        if ldd /opt/qe/bin/$x | grep -q "not found"; then ldd /opt/qe/bin/$x; exit 1; fi; done

# the conda-forge packages in /opt/qe with their licences (the QE worker's notices point to this list)
COPY tools/licensing/inventory.py /tmp/licence_inventory.py
RUN mkdir -p /opt/qe/share/doc/prayoga \
    && python3 /tmp/licence_inventory.py --conda /opt/qe > /opt/qe/share/doc/prayoga/conda-packages.md \
    && rm /tmp/licence_inventory.py

# --- the Quantum ESPRESSO worker: the server image + QE; serves the "qe" queue, one job at a time
FROM base AS qe-worker
COPY --from=qe /opt/qe /opt/qe
# Quantum ESPRESSO's and Wannier90's licences and the written offer for their source (GPL-2.0)
COPY deploy/notices/qe-worker.md /usr/share/doc/prayoga/QE_NOTICES.md
COPY deploy/notices/licenses/ /usr/share/doc/prayoga/licenses/
# QE's programs after the image's own (its Python stays the server's); one thread per MPI process; Open MPI inside a
# container: allow more processes than detected slots (Open MPI 4: OMPI_MCA_rmaps_base_oversubscribe; Open MPI 5
# starts processes through PRRTE: PRTE_MCA_rmaps_default_mapping_policy), no cross-memory attach (blocked by Docker's
# seccomp). If MPI still cannot start, prayoga_dft.qe_run runs QE on one process and says so in the job's warnings.
ENV PATH="${PATH}:/opt/qe/bin" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
    OMPI_MCA_rmaps_base_oversubscribe=1 PRTE_MCA_rmaps_default_mapping_policy=:oversubscribe \
    OMPI_MCA_btl_vader_single_copy_mechanism=none \
    PRAYOGA_QE_PSEUDO_DIRS='["/srv/pseudo"]'
# the charge-density format this QE reads (.dat: compiled without HDF5; conda-forge's programs, QE_LIBXC=0: .hdf5),
# and h5py, which converts a stored density of the other format when a run starts from it (prayoga_dft.qe_density)
RUN python -c "import h5py, prayoga_dft.qe_density as D; f = D.local_format(); print('QE charge-density format:', f, '- h5py', h5py.__version__); assert f in D.FORMATS"
CMD ["celery", "-A", "prayoga_server.worker", "worker", "-Q", "qe", "--concurrency", "1", "--loglevel", "info"]
# image labels last, so the cached layers above stay valid
LABEL org.opencontainers.image.title="PRAYOGA Quantum ESPRESSO worker" \
      org.opencontainers.image.description="PRAYOGA (Platform for Research and Academia: Yoga of Gyana and Application)" \
      org.opencontainers.image.source="https://github.com/prayoga-qp/prayoga" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later" \
      org.opencontainers.image.url="https://prayoga-qp.in" \
      org.opencontainers.image.authors="PRAYOGA authors, IIT Bombay <support@prayoga-qp.in>" \
      org.opencontainers.image.vendor="Indian Institute of Technology Bombay"

# --- the default target: the server image (api / worker / beat)
FROM base AS server
# image labels last, so the cached layers above stay valid
LABEL org.opencontainers.image.title="PRAYOGA server" \
      org.opencontainers.image.description="PRAYOGA (Platform for Research and Academia: Yoga of Gyana and Application)" \
      org.opencontainers.image.source="https://github.com/prayoga-qp/prayoga" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later" \
      org.opencontainers.image.url="https://prayoga-qp.in" \
      org.opencontainers.image.authors="PRAYOGA authors, IIT Bombay <support@prayoga-qp.in>" \
      org.opencontainers.image.vendor="Indian Institute of Technology Bombay"
