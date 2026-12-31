# W0: the Wannier90 toolchain

Phase W0 of the Wannier sub-module of **Tight Binding** (design: `Claude outputs/wannier-design/wannier_module_design.tex`):
check that Quantum ESPRESSO's `pw2wannier90.x` and Wannier90's `wannier90.x` work together on the Wannier90 tutorial
examples, and time them for the plan limits. No PRAYOGA code is involved.

```bash
# an unpacked Wannier90 3.1.0 release (examples/, test-suite/, pseudo/)
curl -fsSL https://github.com/wannier-developers/wannier90/archive/refs/tags/v3.1.0.tar.gz | tar -xz
QE_BIN=/opt/qe/bin NP=2 bash tools/wannier_w0/run_w0.sh wannier90-3.1.0 ./w0     # SKIP_FE=1: without bcc Fe
cat w0/summary.txt
```

| Check | What | Pass |
| --- | --- | --- |
| Route B (interface files → `wannier90.x`) | test-suite cases 01 GaAs, 03 Si with disentanglement, 04 Cu, 11_1 / 11_2 Si | total spread equal to the benchmark within 1e-2 |
| Route A (DFT → nscf on the full mesh → `wannier90.x -pp` → `pw2wannier90.x` → `wannier90.x`) | example 11, Si sp³ valence | total spread within 5e-2 bohr² of benchmark 11_1 (other QE builds give a few 1e-2) |
| Route A, collinear spin | example 08, bcc Fe, `iron_up` and `iron_dn` from one nscf | files written, both channels converge |

The server's QE worker image (`server/Dockerfile`, target `qe-worker`) stops building if `pw2wannier90.x` or
`wannier90.x` is missing; conda-forge's `qe=7.5` ships both (Wannier90 3.1.0) - found by the first CI build of W0, so
the separate `/opt/w90` prefix W0 added was dropped in W1.
`.github/workflows/qe.yml` builds that image and runs this script inside it (without Fe).

## Results (9 Oct 2026, cloud workspace: QE 6.7 built from source, Wannier90 3.1.0 from Ubuntu, one core)

Route B: all five test-suite cases reproduce the benchmarks exactly (centres and spreads within 3e-6).

| Case | Benchmark Ω | Ours Ω | Time |
| --- | --- | --- | --- |
| 01 GaAs (4 WF, isolated) | 4.466881 Å² | 4.466881 Å² | 0.0 s |
| 03 Si (8 WF, disentanglement) | 14.499575 Å² | 14.499575 Å² | 0.4 s |
| 04 Cu (7 WF, d + s, disentanglement) | 4.028040 Å² | 4.028040 Å² | 0.8 s |
| 11_1 Si (4 WF) | 22.738497 bohr² | 22.738497 bohr² | 0.3 s |
| 11_2 Si (8 WF) | 62.666551 bohr² | 62.666551 bohr² | 0.7 s |

Route A:

| Example | scf | nscf (full mesh, no symmetry) | `pw2wannier90.x` | `wannier90.x` | Result |
| --- | --- | --- | --- | --- | --- |
| 11 Si sp³, 4×4×4, 25 Ry | 3 s | 7 s | 10 s | 0.3 s | Ω = 22.765 bohr² (benchmark 22.738; difference 0.026 bohr² = 0.007 Å²) |
| 08 bcc Fe, s p d, 8×8×8 (512 k), 120 Ry, collinear | 60 s | 200 s | 163 s per spin | 31 s per spin | Ω = 7.833 / 7.850 Å² (up / down); moment 2.22 μB; all centres on Fe; Γ levels spin-split by 2.0 eV (t₂g) and 2.9 eV (e_g) |

Bcc Fe takes about 11 minutes on one core; it is the size of a typical metal with d orbitals on a fine mesh.

## What W0 found

* **Wannier90 3.1.0 and QE work together** (QE 6.7 here; `pw2wannier90.x` is part of QE's PP programs). Whether the
  conda-forge `qe=7.5` build has `pw2wannier90.x` is answered by the first build of the worker image: the build now
  stops if it is missing.
* **The time goes into the DFT steps, not into Wannier90**: nscf on the full mesh and `pw2wannier90.x` (the overlaps
  `.mmn`) are about 90 % of route A. `wannier90.x` itself takes seconds, so route B (uploaded interface files) is cheap
  on the server, and a restart from `.chk` is nearly free.
* **File sizes** (Fe, 512 k, 14 bands, 9 WF, per spin channel): `.mmn` 44.7 MB, `.amn` 3.4 MB, `.eig` 0.2 MB (text);
  silicon (64 k, 12 bands): `.mmn` 2.7 MB, `.amn` 0.5 MB. The QE save folder of the Fe nscf is 413 MB, almost all
  wavefunctions; its charge density alone is 1.3 MB - so keeping each DFT run's charge density (design, route A) is
  cheap, keeping wavefunctions is not.
* **MPI**: with fewer cores than processes Open MPI refuses to start (`not enough slots`); the worker image already sets
  the oversubscribe variables, and this script runs serially by default (`NP=1`).
* The tutorial inputs keep the projections, windows and the explicit k list in the `.win`; our runner will generate the
  full-mesh list itself (the same list as Wannier90's `kmesh.pl`), as the design says.

## Consequences for the plan limits (proposals, design §10)

| Limit | Base | Advanced | Why |
| --- | --- | --- | --- |
| `wannier.max_kpoints` | 216 (6³) | 4096 (16³) | Si 64 k: 20 s; Fe 512 k: 11 min on one core |
| `wannier.max_wann` | 16 | 200 | Fe s p d = 9 per spin |
| route A on the server (`wannier.qe_run`) | No | Yes | the DFT steps dominate; counts against `dft.qe_hours_month` |
| route B / C | Yes | Yes | `wannier90.x` alone: seconds |
