# Kwant patch set (NEGF Transport)

Patches to Kwant 1.5.0 that NEGF Transport needs and cannot get by wrapping Kwant. `packaging/negf_wheels/
prepare_sources.py` applies every `*.patch` here, in name order, with `git apply -p1` inside the unpacked Kwant
source, before the wheels are built. Name them `NNNN-short-name.patch` (`git diff` / `git format-patch` output,
paths relative to the Kwant source root), each with a test in `tests/` and a line in the table below.

Besides these files, prepare_sources.py always makes two build changes (no behaviour change in Kwant): setup.py
always runs Cython (`cythonize = True`; the shipped C files do not compile against NumPy 2), and a
`pyproject.toml` declares the build requirements (setuptools, NumPy 2, SciPy, Cython 3).

| Patch | What | Status |
| --- | --- | --- |
| P1 overlap matrix S | not needed as a Kwant patch: the transmission uses H − E·S through the parameter `E_S` (`prayoga_negf/system.py`), and densities, LDOS, the self-consistent loop and Hubbard U take S in the wrapper (`prayoga_negf/rgf.py`: H and S read back from Kwant, z S − H, Mulliken populations incl. the overlap with the leads). `kwant.operator.Density` / `Current` are not used. | done in the wrapper (Oct 2026) |
| P2 factorisation reuse | keep the symbolic factorisation across self-consistent iterations | only if profiling shows the need |
| P3 complex-energy hooks | `greens_function` at complex z when every lead is a self-energy lead | if the self-energy-lead route is awkward |

Kwant is BSD-2-Clause (Copyright 2011-2015 C. W. Groth (CEA), M. Wimmer, A. R. Akhmerov, X. Waintal (CEA), and
others): its LICENSE travels with every wheel. Offer each patch upstream (https://gitlab.kwant-project.org).
