# MgO - the lattice matters

An ionic insulator whose gap depends visibly on the lattice constant.

**Result:** OK: 4.723 eV against 4.6 ± 0.35. **Reference:** PBE about 4.5-4.8 eV at the experimental lattice (4.45 eV at the larger PBE lattice, mp-1265). Experiment 7.8 eV.

**What it shows.** A direct gap at Γ between O 2p and Mg 3s states.

**Choices.** The experimental lattice (a = 4.212 Å), not relaxed.

**Lessons from the pilot.**
- Our 4.72 eV first looked too high against the Materials Project's 4.45 eV - but that value is for the PBE lattice
  (4.25 Å, 1 % larger). A smaller lattice gives a larger gap: always compare at the same structure.
- The run was first reported as *indirect*: the band path passes Γ twice, and the check compared positions along the
  path instead of k-points. It now compares the valence top at the conduction minimum's k-point.

## The run

| | |
| --- | --- |
| Protocol | balanced (SSSP 1.3.0 PBE efficiency) |
| Pseudopotentials | Mg: Mg.pbe-n-kjpaw_psl.0.3.0.UPF, O: O.pbe-n-kjpaw_psl.0.1.UPF |
| Cutoffs | 50 / 400 Ry |
| SCF k-mesh | 13 × 13 × 13 |
| Spin | none |
| Bands (path) | 12 |
| Quantum ESPRESSO | 7.5 on 4 processes |
| Time | 21.4 s (scf 5.1 s, bands 13.7 s, projwfc 2.5 s) |

Warnings of the run: bands: pw.x reported 1 eigenvalues not fully converged (usually among the highest empty bands; harmless unless they lie in the fitted window - then raise bands.nbnd)

The run's inputs and outputs are in *Download the run*; *Provenance* lists the files (with md5) and what to cite.
