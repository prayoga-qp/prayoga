# Graphene-Basic: the whole workflow on the simplest case

**Shows:** reading VASP files, a one-orbital (pz) model, starting values from a published parameter set, overlap
integrals (non-orthogonal model), fitting only the states of the model's orbitals, and the Wannier export.

## The material and the DFT data

Graphene: two carbon atoms per cell on a honeycomb lattice. VASP band structure (PBE, 500 eV) along the path in
`KPOINTS`, 8 bands; `vasprun.xml` also holds the orbital projections. Near the Fermi level everything is made of the
carbon pz orbitals: the π and π\* bands that touch at K (the Dirac cone).

## Step by step

| Step | What is set for you | Why |
| --- | --- | --- |
| 1 DFT data | VASP: `vasprun.xml`, `KPOINTS` | Press *Read the DFT data*; colour the bands by orbital to see the pz bands |
| 2 Set-up | C: **pz** only; bands **1 below / 1 above** E_F | the π and π\* bands |
| | **Fit only DFT states of the model's orbitals: on** | near Γ the band numbers change: the σ bands lie above π and vacuum states below π\*. Without this the pz model is forced onto those bands (RMSE about 700 meV instead of 47) |
| | **3 neighbour shells**, **fit η** | graphene's π bands need 2nd and 3rd neighbours; η lets the hoppings fall off with distance |
| | **Non-orthogonal: on** | the overlap s_pzpz makes π and π\* asymmetric, as in DFT |
| | Starting values: **Harrison** | a published set; its energies are shifted to the DFT band centres |
| | Least squares, 8 starts | |
| 3 Result | - | about **47 meV** over both bands, **5 meV** within 0.5 eV of E_F |
| 4 Export & properties | Wannier export 12 × 12 × 1, band check; **Continue in Properties**: bands with orbital weights, DOS (60 × 60 × 1), effective masses | press *Export and check*, then *Continue in Properties* |

## What makes the fit work

* The **model-state filter**: at every k-point only DFT states with at least half of their weight on pz are fitted,
  so the fitted "π" band follows π and not the σ band that lies above it near Γ.
* **More shells + η + overlaps**: a nearest-neighbour orthogonal pz model gives a symmetric cone and misses the
  band widths; each of the three adds one physical ingredient.

## What makes the calculation work

The Wannier export turns the fitted Hamiltonian into H(R) (exact for this orthogonal model) and checks the written model
at once: its bands against the fit's own on the path and at random k-points, and both against DFT - they must lie
exactly on the tight-binding ones. Graphene's ordinary Berry curvature is zero (inversion and time reversal), so it is not ticked.

## Try next

* Switch the filter off and fit again: the RMSE jumps, and the fit plot shows why.
* Use 1 shell, orthogonal: the textbook model with one hopping t ≈ -2.7 eV.

## References

* J. C. Slater and G. F. Koster, Phys. Rev. 94, 1498 (1954).
* W. A. Harrison, *Electronic Structure and the Properties of Solids* (Freeman, 1980).
