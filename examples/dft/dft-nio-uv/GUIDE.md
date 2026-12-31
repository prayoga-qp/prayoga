# NiO with DFT+U+V: three Hubbard recipes against experiment

The same NiO cell three ways: U on Ni 3d alone, U on Ni 3d and O 2p, and U+V with an inter-site V between each Ni 3d and its six O 2p neighbours (published values). How the gap, the Ni moment and the character of the band edges move, against experiment.

## What was run

One cell for all three: NiO's rock salt at the experimental lattice constant (4.177 Å), in the 4-atom rhombohedral cell of the AFM-II order (ferromagnetic (111) planes, alternating), Ni1 spin up and Ni2 spin down. dft-nio's settings throughout: SSSP efficiency files - GBRV ultrasoft Ni (ni_pbe_v1.4.uspp.F.UPF) and pslibrary PAW O (O.pbe-n-kjpaw_psl.0.1.UPF) - 50 / 400 Ry, SCF k-mesh 13 × 14 × 7, ortho-atomic Hubbard projectors; Quantum ESPRESSO 7.5. Only the Hubbard section differs:

- **DFT+U+V (arXiv 2205.02972)**: U Ni 3d 7.65, U O 2p 2.52, V Ni 3d - O 2p 3.15 eV (the 6 O around each Ni).
- **DFT+U on Ni 3d and O 2p**: U Ni 3d 7.6, U O 2p 3.0 eV.
- **DFT+U on Ni 3d (dft-nio)**: U Ni 3d 6.2 eV.

The U+V values are the PBE+U+V set of arXiv 2205.02972 (Table 1), computed there self-consistently with the extended ACBN0 method for PseudoDojo norm-conserving files, Löwdin-orthogonalised atomic projectors and a = 4.1704 Å; they report 3.79 eV and 1.77 μB. Linear-response or ACBN0 U and V belong to the pseudopotentials and projectors they were computed with, so here, with other files, they are an approximation: the gap is checked against the paper's (within 0.5 eV), the moments only against this project's own runs, and the paper's 1.77 μB is quoted as a reference.

The recipe holds the V term as a rule - the manifold pair Ni-3d / O-2p and the first neighbour shell - not as atom numbers: PRAYOGA writes pw.x's V lines from the structure (both directions, 24 pairs in this cell: 6 O around each of the 2 Ni, and back), and after the SCF compares them with the neighbour table pw.x prints. The lines are in scf.in in the run zip of the U+V run.

**Two Ni moments.** *Sphere*: pw.x's moment integrated in a sphere around the atom (radius 0.292 alat; the run summary's per-site moments). *Hubbard projectors*: Tr[n↑] − Tr[n↓] of the atom's Hubbard occupation matrix on the ortho-atomic (Löwdin) projectors, which pw.x prints as "Atomic magnetic moment for atom" and the run summary shows as the moments on the Hubbard projectors. DFT+U(+V) papers usually quote the second; neither is exactly what neutron diffraction measures.

## The comparison

| Recipe | Gap (eV) | Smallest direct gap (eV) | Ni moment, sphere (μB) | Ni moment, Hubbard projectors (μB) | Valence band top | Conduction band bottom | Empty Ni 3d starts above it (eV) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| DFT+U+V (arXiv 2205.02972) | 3.71 | 4.68 | 1.62 | 1.65 | O p 81 %, Ni d 17 % | Ni s 68 %, O s 32 % | 0.711 |
| DFT+U on Ni 3d and O 2p | 3.79 | 4.45 | 1.74 | 1.78 | O p 85 %, Ni d 13 % | Ni s 67 %, O s 33 % | 0.657 |
| DFT+U on Ni 3d (dft-nio) | 3.12 | 3.90 | 1.68 | 1.71 | O p 83 %, Ni d 15 % | Ni s 68 %, O s 32 % | 0.33 |
| arXiv 2205.02972, PBE+U+V (other files) | 3.79 | | | 1.77 | | | |
| Experiment | 3.7-4.3 | | | 1.77-1.9 (neutrons) | O 2p (charge transfer) | | |

The gap and the edges are read along the band path (dft-nio's path through Γ, X, W, K, L, U); the character of a state is its projections summed by element and orbital (Ni s is Ni 4s). "Empty Ni 3d" is the lowest empty state that is at least half Ni 3d - the bottom of the upper Hubbard band.

This project: OK: U+V gap 3.71 eV (validation: the paper's 3.79 ± 0.5 eV), Ni 1.62 / 1.65 μB (sphere / Hubbard projectors; regression ± 0.02), the 24 V pairs the same as pw.x's table; U on Ni and O 3.79 eV, 1.74 / 1.78 μB; U on Ni 3.12 eV, 1.68 / 1.71 μB (regression). The paper's 1.77 μB is a reference, not a check (PseudoDojo norm-conserving files, its own projectors).

## What it shows

- **U on Ni 3d alone** (dft-nio) gives 3.12 eV and 1.71 μB (Hubbard projectors): the gap below the experimental range, the moment below it. U pushes the occupied Ni 3d down and the empty Ni 3d up, but the O 2p states at the top of the valence band feel nothing.
- **U on O 2p as well** moves the O 2p states down too: 3.79 eV and 1.78 μB, the gap inside the experimental range and the moment inside it. The valence band top stays O p 85 %: NiO remains a charge-transfer insulator, as photoemission says.
- **U+V** (the paper's set) against U on Ni and O: V lowers the Ni moment (1.78 → 1.65 μB on the Hubbard projectors, 1.74 → 1.62 μB in the spheres) and raises the smallest direct gap (4.45 → 4.68 eV) at about the same indirect gap (3.79 → 3.71 eV). V acts on the Ni-O pairs rather than on one atom: it favours the hybridised Ni 3d - O 2p states, so it works against the on-site U, which localises - less localised Ni 3d, a smaller moment. (The two recipes also differ in U on O, 2.52 against 3.0 eV; the "Without V" try isolates V.)
- **Against the paper**: the gap (3.71 eV) is 0.08 eV from its 3.79 eV, the moment (1.65 μB) below its 1.77 μB. Reproducing its numbers needs its pseudopotentials (PseudoDojo norm-conserving), or U and V recomputed for these files with hp.x (linear response, part of Quantum ESPRESSO).
- **The conduction band bottom**: DFT+U+V (arXiv 2205.02972): Ni s 68 %, the empty Ni 3d 0.71 eV higher; DFT+U on Ni 3d and O 2p: Ni s 67 %, the empty Ni 3d 0.66 eV higher; DFT+U on Ni 3d (dft-nio): Ni s 68 %, the empty Ni 3d 0.33 eV higher. A dispersive s-like band at Γ lies below the bottom of the empty Ni 3d band: the smallest gap is to that band, which absorbs light only weakly. Optical gaps are usually read from the onset of strong absorption, into the Ni 3d states, so compare the experimental range with some care - the last column says how far the Ni 3d band starts above the band edge.

## Lessons

- Hubbard values are not universal: they belong to the pseudopotentials and projectors they were computed with. Write where they come from in the recipe (hubbard.source - the DFT+U tab shows it); for numbers of your own, compute U and V for your files with hp.x.
- Say which moment you compare: here the sphere moment is 0.03 μB below the one on the Hubbard projectors (the same in all three runs), so compare like with like - a paper's projected moment with the projected column.
- V between Ni 3d and O 2p needs no U on O 2p in Quantum ESPRESSO: the pair makes O 2p Hubbard-active (the "No U on O 2p" try).
- A magnetic cell splits Ni into Ni1 and Ni2: the V rule is written for both (the DFT+U tab and the Magnetism tab's split do this).

## Where to look

- **DFT+U** tab (Physics tools): the U values and the inter-site V table - the manifold pair, the shell, the value and the atom pairs it gives in this cell.
- The run summary: the gap, both kinds of moment and the V check.
- **Bands** and **Projections**: the O 2p valence band top and the conduction band bottom at Γ, run by run.
- **Compare**: tick the three runs in the run history to overlay their bands.
