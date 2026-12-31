# NiO - antiferromagnet with DFT+U

A Mott-type insulator that PBE gets nearly metallic: the AFM order and U open the gap.

**Result:** OK: 3.124 eV against 3.0 ± 0.8; 1.68 μB against 1.7 ± 0.25. **Reference:** PBE+U (U about 6 eV on Ni 3d): gap about 2.5-3.5 eV, about 1.7 μB per Ni, net zero. Experiment 4.3 eV, 1.9 μB.

**What it shows.** Antiferromagnetic order of the second kind (AFM-II): ferromagnetic (111) planes of Ni, alternating
in sign. The cell is doubled along [111] (4 atoms), Ni splits into two species Ni1 (+) and Ni2 (−), and the run summary
shows ±1.68 μB on them and zero in total.

**Choices.** DFT+U with U = 6.2 eV on Ni 3d (the Materials Project's value for oxides, ortho-atomic projectors; DFT+U
tab). The pilot gave the 4-atom magnetic cell directly as a structure file ("as given"); in your own runs the
Magnetism tab makes such cells (a supercell, then the antiferromagnetic orders it allows).

**Lessons from the pilot.** A different U projector than the Materials Project's (VASP) gives a somewhat different gap
for the same U - hence the wide tolerance. The estimate (407 s) was close to the real time (472 s) even for this
magnetic DFT+U run.

## The run

| | |
| --- | --- |
| Protocol | balanced (SSSP 1.3.0 PBE efficiency) |
| Pseudopotentials | Ni1: ni_pbe_v1.4.uspp.F.UPF, Ni2: ni_pbe_v1.4.uspp.F.UPF, O: O.pbe-n-kjpaw_psl.0.1.UPF |
| Cutoffs | 50 / 400 Ry |
| SCF k-mesh | 13 × 14 × 7 |
| Spin | collinear |
| Bands (path) | 38 |
| Quantum ESPRESSO | 7.5 on 4 processes |
| Time | 471.9 s (scf 416.2 s, bands 51.1 s, projwfc 4.5 s) |

The run's inputs and outputs are in *Download the run*; *Provenance* lists the files (with md5) and what to cite.
