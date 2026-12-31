## What this project shows

Ferromagnetic iron is a metal with a spin-split d band. With **collinear spin** the two spin channels do not mix, so
Wannier90 runs twice from the same nscf - once on the spin-up states, once on the spin-down states - and PRAYOGA
joins them into one **spin-doubled model** (18 functions) that NEGF Transport and Properties use as they use any
model. This is the collinear test case for NEGF Transport: a ferromagnetic electrode with a real band structure.

| Choice | Value | Why |
| --- | --- | --- |
| DFT run | the recipe of the DFT illustrative project *Fe (bcc, ferromagnetic)* | its charge density is kept; its spin (collinear) gives the two channels |
| Mesh | 10 × 10 × 10 | 1000 k-points (Advanced plan): a metal's d bands need a dense mesh between the mesh points |
| Projections | Fe: s, p, d | nine functions per spin |
| Bands | exclude 1-4, num_bands 16 | the 3s, 3p semicore bands out |
| Windows | outer −10 … 32 eV, frozen up to E_F + 6 eV | every d state of both spins kept exactly, and the s-p bands up to 6 eV |

## What to look at

* **Spreads:** Ω = 9.69 Å² (up) and 8.33 Å² (down). The d functions are compact (about 0.4 Å² on the atom); the s
  and p functions are wider (about 1.4 Å²) and sit 0.6–1.5 Å from the atom - the s-p band of iron is free-electron
  like. In the spin-up channel two d functions mix with them (the report flags the centres).
* **Results → Bands, per spin:** the d bands follow DFT, the exchange splitting of about 2 eV between the channels
  included. Along the path 10.7 meV RMS (up) and 4.8 meV RMS (down); the largest errors (about 115 meV) are in two
  places only - near Γ at −1.2 eV in the spin-up channel, and one state at the top of the frozen window.
* **The warnings:** the disentanglement does not converge in 10 000 iterations, and H(R) has an imaginary part up to
  5 % - signs that the s-p subspace is not pinned down well. The d bands, which carry the magnetism, are not affected.
* **How it was found:** a first run on 8³ with the frozen window to E_F + 4 eV was off by 27 / 12 meV RMS (265 meV at
  most); the finer mesh and the higher frozen window more than halved that. Freezing up to E_F + 8 eV did not help.

## Try this

* **A coarser mesh (8 × 8 × 8) and a lower frozen window:** the first attempt, to compare.
* **Frozen window up to E_F + 8 eV:** more s-p states frozen - and no better (11.6 / 11.5 meV RMS): the errors move.

Each run takes about 35 minutes on 12 processes, most of it wannier90.x (one process per spin channel). This project
does not include the .chk (16 MB per spin): "more iterations" needs a run of your own; the model file keeps its
position matrices, and "the model again" keeps them.
