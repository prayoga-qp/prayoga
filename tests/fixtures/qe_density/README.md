# QE charge density fixture

`fe_nspin2_gamma.hdf5`: the charge density pw.x (QE 7.6, conda-forge, built with HDF5) wrote for
`fe_nspin2_gamma.in` (bcc Fe, nspin 2, Gamma only, ecutrho 200 Ry; total energy -45.69713383 Ry; 29 Nov 2026).
It is the real layout for the two cases the examples do not cover: a collinear density (rhotot_g + rhodiff_g) and
gamma_only = '.TRUE.' (a 6-character Fortran string). Used by tests/test_qe_density.py.
