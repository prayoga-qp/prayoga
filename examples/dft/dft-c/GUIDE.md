# Diamond - a wide gap

A wide indirect gap, the quickest run of the set: a good first calculation.

**Result:** OK: 4.145 eV against 4.15 ± 0.2. **Reference:** PBE about 4.1-4.2 eV, indirect; Materials Project mp-66. Experiment 5.48 eV.

**What it shows.** Same structure as silicon, much stronger bonds: a gap of about 4.1 eV in PBE (5.5 eV measured),
indirect like Si's.

**Choices.** Balanced protocol; two atoms and a light element make it a run of seconds.

**Lessons from the pilot.** The estimate was right (12 s against 11 s). Compare it with Si (*Compare* in a project with
both runs): the same band shape, a different scale.

## The run

| | |
| --- | --- |
| Protocol | balanced (SSSP 1.3.0 PBE efficiency) |
| Pseudopotentials | C: C.pbe-n-kjpaw_psl.1.0.0.sssp.UPF |
| Cutoffs | 45 / 360 Ry |
| SCF k-mesh | 16 × 16 × 16 |
| Spin | none |
| Bands (path) | 12 |
| Quantum ESPRESSO | 7.5 on 4 processes |
| Time | 12.2 s (scf 5.1 s, bands 5.1 s, projwfc 2.0 s) |

The run's inputs and outputs are in *Download the run*; *Provenance* lists the files (with md5) and what to cite.
