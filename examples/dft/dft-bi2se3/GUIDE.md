# Bi2Se3 - spin-orbit and a topological insulator

Spin-orbit coupling inverts the bands at Γ; a large, slow calculation and what it taught.

**Result:** OK: 0.316 eV against 0.3 ± 0.15. **Reference:** PBE + spin-orbit about 0.3 eV at the experimental structure (experiment about 0.3 eV).

**What it shows.** With spin-orbit coupling the Bi p and Se p bands at Γ swap order (band inversion) - Bi2Se3 is a
topological insulator. The gap is small (0.3 eV) and lies at Γ.

**Choices.** Spin-orbit coupling needs fully relativistic files (PseudoDojo FR). To keep the run near 2 hours on 2-4
processes: the *fast* protocol and a short path Z-Γ-L through the gap instead of the full path.

**Lessons from the pilot.**
- The first estimate was 12.7 h and the run ran out of memory. Two causes: fully relativistic files list each orbital
  twice (j = l ± 1/2), which doubled the number of bands (174 instead of 94); and pw.x kept the wavefunctions of all
  k-points in memory. Both are fixed, and the checks now warn when a run looks too long or too large.
- The long, thin rhombohedral cell needs a large FFT grid (120³ at these cutoffs): cost is not only about the number of
  atoms.

## The run

| | |
| --- | --- |
| Protocol | fast (SSSP 1.3.0 PBE efficiency) |
| Pseudopotentials | Bi: Bi.dojo04-pbe-fr.upf, Se: Se.dojo04-pbe-fr.upf |
| Cutoffs | 78 / 312 Ry |
| SCF k-mesh | 6 × 6 × 6 |
| Spin | soc |
| Bands (path) | 174 |
| Quantum ESPRESSO | 7.5 on 4 processes |
| Time | 8023.0 s (scf 3330.9 s, bands 4674.9 s, projwfc 17.1 s) |

Warnings of the run: bands: pw.x reported 1 eigenvalues not fully converged (usually among the highest empty bands; harmless unless they lie in the fitted window - then raise bands.nbnd)

The run's inputs and outputs are in *Download the run*; *Provenance* lists the files (with md5) and what to cite.
