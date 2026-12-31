# Pt - strong spin-orbit coupling in a metal

Fully relativistic platinum: spin-orbit splittings of several tenths of an eV at E_F, the source of its large spin Hall conductivity.

**Result:** OK: a metal; the bands match VASP to 16 meV after the E_F shift. **Reference:** Agrees with the VASP data of the Platinum-SOC project to 0.09 eV RMS, 0.02 eV after a 0.09 eV shift of E_F.

**What it shows.** The 5d bands of platinum are split by spin-orbit coupling by up to about 1 eV; several
of these split bands cross E_F, which gives platinum its large intrinsic spin Hall conductivity (Tight Binding:
*Platinum-SOC-QE*, then Properties).

**Choices.** Fully relativistic PseudoDojo file (Pt.dojo04-pbe-fr.upf, 5s 5p semicore, 18 electrons), 90 / 360 Ry,
the lattice constant of the VASP data of *Platinum-SOC* (a = 3.943 Å) and its k-path W-L-Γ-X-W-Γ (40 points per line).

**Against VASP.** The bands lie on the VASP (PAW) bands of *Platinum-SOC*: 0.09 eV RMS, 0.016 eV after a rigid shift of
-0.09 eV (the Fermi levels of the two codes differ slightly).

## The run

| | |
| --- | --- |
| Pseudopotentials | Pt: Pt.dojo04-pbe-fr.upf |
| Cutoffs | 90 / 360 Ry |
| SCF k-mesh | 16 × 16 × 16 |
| Spin | soc (non-collinear, spin-orbit coupling) |
| Bands (path) | 30 on 201 k-points |
| Quantum ESPRESSO | 7.5 on 4 processes |
| Time | 148.8 s (scf 75.1 s, bands 70.1 s, projwfc 3.5 s) |

The run's inputs and outputs are in *Download the run*; *Provenance* lists the files (with md5) and what to cite. *Use in SKFitter* continues with a fit of these bands.
