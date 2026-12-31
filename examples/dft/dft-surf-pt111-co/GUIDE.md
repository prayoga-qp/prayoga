# CO on Pt(111): the CO/Pt(111) puzzle

Carbon monoxide on platinum: experiment finds it on top of a Pt atom, while PBE puts it in the hollow - the famous "CO/Pt(111) puzzle" of semi-local functionals.

## What was run

- **CO on top** (18 atoms): Pt (Fm-3m) (111) 2x2: CO@ontop (18 atoms)
- **CO in the fcc hollow** (18 atoms): Pt (Fm-3m) (111) 2x2: CO@fcc (18 atoms)
- **Clean slab (reference)** (16 atoms): Pt (Fm-3m) (111) 2x2: clean slab (16 atoms, the adsorbate run's settings)
- **CO molecule** (2 atoms): CO molecule (gas-phase reference)

## Against experiment

Experiment: CO on top at low coverage (IR, LEED), about -1.4 to -1.5 eV (thermal desorption); PBE prefers the fcc hollow by 0.1 - 0.2 eV (Feibelman et al. 2001).

This project: PBE error reproduced: CO in the fcc hollow lowest (-1.74 eV), by 0.14 eV; CO on top -1.60 eV.

    co_top: E_ads -1.604 eV, work function change -0.245 eV
    co_fcc: E_ads -1.743 eV, work function change +0.879 eV
    lowest: co_fcc by 0.139 eV

Semi-local functionals put CO's empty 2pi* level too low, which favours the hollow; a hybrid functional or DFT+U on C and O restores the top site.

## Where to look

- **Work function**: the planar-averaged potential along the normal, the Fermi level and the vacuum levels (with the dipole correction, one per face).
- **Adsorption energy** (a slab with an adsorbate): against the clean slab and the gas reference, held as runs of this project; open the other site's run to compare.
- **Relaxation**: how far each atom moved.

The slabs were made with the Surfaces tab's builder from the bulk crystal (balanced protocol, the experimental lattice constant), as a user would make them.
