# ZnO - the d-band problem

A wide-gap oxide where PBE places the Zn 3d band too high and the gap far too low.

**Result:** OK: 0.803 eV against 0.75 ± 0.3. **Reference:** PBE about 0.7-0.8 eV, direct at Γ; Materials Project mp-2133. Experiment 3.4 eV.

**What it shows.** A direct gap at Γ in a hexagonal cell (the path Γ-M-K-Γ-A-L-H-A).

**Choices.** Balanced protocol, the experimental lattice and internal parameter u = 0.382.

**Lessons from the pilot.** PBE gives 0.8 eV against 3.4 eV measured, the largest relative error of the set: the Zn 3d
states come out too high, push up the O 2p valence band and close the gap. DFT+U on Zn 3d (or a hybrid functional) is
the usual remedy - see *Try this*.

## The run

| | |
| --- | --- |
| Protocol | balanced (SSSP 1.3.0 PBE efficiency) |
| Pseudopotentials | Zn: Zn_pbe_v1.uspp.F.UPF, O: O.pbe-n-kjpaw_psl.0.1.UPF |
| Cutoffs | 50 / 400 Ry |
| SCF k-mesh | 12 × 12 × 7 |
| Spin | none |
| Bands (path) | 38 |
| Quantum ESPRESSO | 7.5 on 4 processes |
| Time | 68.4 s (scf 29.2 s, bands 35.6 s, projwfc 3.5 s) |

The run's inputs and outputs are in *Download the run*; *Provenance* lists the files (with md5) and what to cite.
