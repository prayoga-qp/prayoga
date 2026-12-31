# GaAs - semicore d and a failing diagonalisation

A direct-gap semiconductor whose bands run needed the slower, robust diagonalisation.

**Result:** OK: 0.537 eV against 0.5 ± 0.3. **Reference:** PBE (no spin-orbit) 0.4-0.6 eV at the experimental lattice, direct at Γ. Experiment 1.52 eV.

**What it shows.** A direct gap at Γ. The Ga 3d states (about 15 eV below the valence top) are in the valence of the Ga
file; they hybridise with As p and are part of why PBE puts the conduction band too low.

**Choices.** Balanced protocol, no spin-orbit coupling (see *Try this*).

**Lessons from the pilot.**
- The bands run stopped at k-point 23 with pw.x's error *"too many bands are not converged"*: the default Davidson
  diagonalisation did not converge for the empty bands. The runner now runs such a step again with
  `diagonalization = 'cg'` (slower, more robust) and says so in the run's warnings - this run did, which is why it
  took 202 s instead of about 60.
- Before that fix the job stayed "running" for hours: pw.x's output held NUL characters, which the database refused, so
  the failure could not be saved. Program output is now cleaned before it is stored.

## The run

| | |
| --- | --- |
| Protocol | balanced (SSSP 1.3.0 PBE efficiency) |
| Pseudopotentials | Ga: Ga.pbe-dn-kjpaw_psl.1.0.0.UPF, As: As.pbe-n-rrkjus_psl.0.2.UPF |
| Cutoffs | 70 / 560 Ry |
| SCF k-mesh | 10 × 10 × 10 |
| Spin | none |
| Bands (path) | 17 |
| Quantum ESPRESSO | 7.5 on 4 processes |
| Time | 201.8 s (scf 34.8 s, bands 163.4 s, projwfc 3.5 s) |

Warnings of the run: bands along the k-path (pw.x): the Davidson diagonalisation failed: Error in routine c_bands (1): too many bands are not converged; ran it again with diagonalization = 'cg' (slower, more robust); bands: pw.x reported 40 eigenvalues not fully converged (usually among the highest empty bands; harmless unless they lie in the fitted window - then raise bands.nbnd)

The run's inputs and outputs are in *Download the run*; *Provenance* lists the files (with md5) and what to cite.
