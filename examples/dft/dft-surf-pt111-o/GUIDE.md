# O on Pt(111): the adsorption site

Atomic oxygen on platinum, the start of every oxidation reaction there: the fcc and hcp hollows against the clean slab and 1/2 O2, and the change of the work function.

## What was run

- **O in the fcc hollow** (17 atoms): Pt (Fm-3m) (111) 2x2: O@fcc (17 atoms)
- **O in the hcp hollow** (17 atoms): Pt (Fm-3m) (111) 2x2: O@hcp (17 atoms)
- **Clean slab (reference)** (16 atoms): Pt (Fm-3m) (111) 2x2: clean slab (16 atoms, the adsorbate run's settings)
- **O reference (O2)** (2 atoms): O reference (O2 molecule)

## Against experiment

Experiment: O in the fcc hollow at 0.25 ML (LEED, STM); PBE: the fcc hollow below the hcp one by about 0.4 - 0.5 eV.

This project: OK: O in the fcc hollow lowest (-1.11 eV), by 0.42 eV; O in the hcp hollow -0.69 eV.

    o_fcc: E_ads -1.108 eV, work function change +0.048 eV
    o_hcp: E_ads -0.687 eV, work function change +0.036 eV
    lowest: o_fcc by 0.421 eV

The site is right, as in the published PBE work; the adsorption energy against 1/2 O2 carries PBE's overbinding of O2, so compare sites with each other rather than with desorption energies.

## Where to look

- **Work function**: the planar-averaged potential along the normal, the Fermi level and the vacuum levels (with the dipole correction, one per face).
- **Adsorption energy** (a slab with an adsorbate): against the clean slab and the gas reference, held as runs of this project; open the other site's run to compare.
- **Relaxation**: how far each atom moved.

The slabs were made with the Surfaces tab's builder from the bulk crystal (balanced protocol, the experimental lattice constant), as a user would make them.
