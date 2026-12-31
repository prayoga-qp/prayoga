# Fe - a ferromagnet with spin-orbit coupling

Fully relativistic bcc iron with its moment along z: the spinor bands a Slater-Koster model of the anomalous Hall conductivity is fitted to.

**Result:** OK: 2.26 μB against 2.2 ± 0.15. **Reference:** PBE about 2.2-2.3 μB per atom (experiment 2.22 μB); the bands agree with the VASP data of the Iron-Magnetic project to 0.11 eV RMS after a 0.13 eV shift of E_F.

**What it shows.** With spin-orbit coupling and the moment along z the up and down bands are no longer
separate: pw.x gives one list of spinor bands. Spin-orbit coupling lifts some degeneracies by 50-70 meV, e.g. the
d levels at Γ. These splittings are what fixes the spin-orbit constant λ(Fe, d) of the tight-binding model
(Tight Binding: *Iron-SOC-QE*).

**Choices.** Fully relativistic PseudoDojo file (Fe.dojo04-pbe-fr.upf, 3s 3p semicore, 16 electrons), 100 / 400 Ry, the
lattice constant of the VASP data of *Iron-Magnetic* (a = 2.840 Å), so the two can be compared; a starting moment of
0.5 along z (Magnetism tab: angles 0, 0). The k-path is the one of the VASP data, 20 points per line.

**Against VASP.** The bands follow the VASP (PAW, collinear) bands of *Iron-Magnetic* to 0.17 eV RMS, 0.11 eV after a
0.13 eV shift of the Fermi level; the minority d bands near E_F lie 0.1-0.3 eV higher. A collinear run with the
PAW file of the *Fe - a ferromagnet* project at the same lattice constant differs from VASP by as much, so the
difference comes from the codes and their files, not from spin-orbit coupling.

## The run

| | |
| --- | --- |
| Pseudopotentials | Fe: Fe.dojo04-pbe-fr.upf |
| Cutoffs | 100 / 400 Ry |
| SCF k-mesh | 16 × 16 × 16 |
| Spin | soc (non-collinear, spin-orbit coupling) |
| Bands (path) | 32 on 122 k-points |
| Quantum ESPRESSO | 7.5 on 4 processes |
| Time | 299.2 s (scf 254.2 s, bands 42.2 s, projwfc 2.5 s) |

The run's inputs and outputs are in *Download the run*; *Provenance* lists the files (with md5) and what to cite. *Use in SKFitter* continues with a fit of these bands.
