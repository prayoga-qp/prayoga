# prayoga-wb

WannierBerri for PRAYOGA (Platform for Research and Academia: Yoga of Gyana and Application), as a separate program.

WannierBerri and its dependency fortio are distributed under GPL-2.0 only, which cannot be combined with PRAYOGA's
AGPL-3.0-or-later in one program. So PRAYOGA does not import WannierBerri: it starts this program
(`python -m prayoga_wb serve`) and the two exchange only JSON messages over the program's standard input and output,
and arrays as files in the job's work folder. They are two programs shipped side by side, as PRAYOGA and Quantum
ESPRESSO are.

- Licence: GPL-2.0-or-later (LICENSE). Copyright (C) 2026 Indian Institute of Technology Bombay.
- Protocol: `prayoga_wb/protocol.py` (version `prayoga_wb.PROTOCOL`; PRAYOGA refuses a driver that speaks another).
- Engine: `prayoga_wb/engine.py` - load a system (route tb: PRAYOGA's `_tb.dat`, centres and sigma(R); route w90: a
  Wannier run's postw90 files, cached), AHC / SHC on a grid with the FFT batch fitted to the memory, tabulated Berry
  and spin Berry curvature; loaded systems kept for the next request (`PRAYOGA_WB_KEEP`, default 1).
- WannierBerri 26.x's basis rotations back on numpy's einsum path (`prayoga_wb.einsum`: 1.8's speed, the same results
  to rounding; `PRAYOGA_WB_EINSUM=wannierberri` keeps 26.x's own); the state is in `status` and in every result.
- The K-points (FFT batches) a refined run divided, returned by `static` as `refined_batches` (`prayoga_wb.refinement`).
- Tests: `wbdriver/tests` (this package alone); PRAYOGA's `tests/test_wb_driver.py` and `tests/test_wb_regression.py`
  start it as a program.
- PRAYOGA's side: `properties/prayoga_properties/engines/wbclient.py` (starts, reuses, cancels and stops the driver;
  Windows included).
- Symmetrisation: off (`prayoga_wb.SYMMETRISATION`). WannierBerri's symmetrisation imports irrep, which is GPL-3.0;
  GPL-3.0 and GPL-2.0-only cannot be combined here either. It comes back on, with PRAYOGA's own switch
  (`prayoga_properties/engines/wb_symmetry.py`), if WannierBerri and fortio become GPL-2.0-or-later.
- WannierBerri 26.11 (pinned, as in the server image) with numba and fortio, and neither irrep nor ray:
  WannierBerri 1.x imported irrep whenever it was imported, 26.x only for symmetrisation. The program also refuses
  to import irrep and ray (`prayoga_wb.server.refuse_forbidden`; 26.x would load irrep's logging where irrep is
  installed), and its status lists any loaded (`forbidden_loaded`).
- WannierBerri 26.x's log files (wannierberri.log, .out) are not written: its logging goes to standard error (the
  driver's log), warnings and errors only; PRAYOGA starts the program in a private working folder.
- This package imports nothing from PRAYOGA or SKFitter (PRAYOGA's `tests/test_wb_boundary.py`).

Install next to prayoga-core: `pip install ./wbdriver` (from a PRAYOGA checkout; Python 3.11 or newer). Check:
`python -m prayoga_wb status`.

Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India.
