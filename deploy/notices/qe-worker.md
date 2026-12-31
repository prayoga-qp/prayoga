# Third-party notices: the PRAYOGA Quantum ESPRESSO worker image

PRAYOGA - Platform for Research and Academia: Yoga of Gyana and Application.
Copyright (C) 2026 Indian Institute of Technology Bombay. Free software under the GNU Affero General Public License,
version 3 or (at your option) any later version: /usr/share/doc/prayoga/LICENSE. Source code of PRAYOGA:
https://github.com/prayoga-qp/prayoga.

This image is the server image (its notices: THIRD_PARTY_NOTICES.md beside this file) plus Quantum ESPRESSO and
Wannier90 in /opt/qe. They are
separate programs that PRAYOGA starts as processes (pw.x, projwfc.x, pw2wannier90.x, wannier90.x, postw90.x, ...);
they are not combined with PRAYOGA's code.

| Component | Licence | Source |
|---|---|---|
| Quantum ESPRESSO 7.5 (the whole suite in /opt/qe/bin) | GPL-2.0 (licences/GPL-2.0.txt) | compiled in this image from its git tag qe-7.5 with its sub-modules: https://gitlab.com/QEF/q-e/-/tree/qe-7.5 (configuration: server/Dockerfile in PRAYOGA's source). With QE_LIBXC=0, conda-forge's build: https://github.com/conda-forge/qe-feedstock |
| Wannier90 3.1.0 (wannier90.x, postw90.x) | GPL-2.0 (licences/GPL-2.0.txt) | https://github.com/wannier-developers/wannier90/archive/refs/tags/v3.1.0.tar.gz with PRAYOGA's patch server/docker/wannier90-3.1.0-mpi.patch (in PRAYOGA's source), built as in server/Dockerfile |
| libxc 6.2.2 | MPL-2.0 (licences/MPL-2.0.txt) | https://gitlab.com/libxc/libxc/-/archive/6.2.2/libxc-6.2.2.tar.gz |
| conda-forge packages in /opt/qe (Open MPI, FFTW, OpenBLAS / LAPACK, the GCC runtime, ...) | each package's own: /opt/qe/share/doc/prayoga/conda-packages.md (generated at build time) | each package's conda-forge feedstock (https://github.com/conda-forge/<name>-feedstock) names its source archive and patches |

Licence texts: /usr/share/doc/prayoga/licenses/ (GPL-2.0, GPL-3.0, MPL-2.0). The GCC runtime libraries (libgfortran,
libgomp, ...) are GPL-3.0 with the GCC Runtime Library Exception 3.1 (https://www.gnu.org/licenses/gcc-exception-3.1.html).

## Written offer for the source code (GNU GPL version 2, section 3(b))

For at least three years from the date this image was published, Indian Institute of Technology Bombay (for the
PRAYOGA project, Quantum Materials and Devices Hub) will give any third party, on request and for a charge no more
than the cost of physically performing the source distribution, a complete machine-readable copy of the corresponding
source code of the GPL-licensed programs and libraries in this image (Quantum ESPRESSO, Wannier90 with PRAYOGA's
patch, and the GPL-licensed conda-forge packages in /opt/qe), on a medium customarily used for software interchange.
Write to support@prayoga-qp.in, naming the image and its tag. The same source is also available at the locations in
the table above.
