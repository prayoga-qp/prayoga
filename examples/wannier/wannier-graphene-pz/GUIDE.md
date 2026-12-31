## What this project shows

Graphene's π bands come from the p_z orbitals of its two carbon atoms - but in a DFT run they cross the σ bands, so
there is no energy window that holds the π bands alone. **Disentanglement** solves this: Wannier90 picks, at every
k-point, the two-dimensional subspace of the bands in the *outer window* that is closest to p_z, while it keeps the
states in the *frozen window* exactly.

| Choice | Value | Why |
| --- | --- | --- |
| Mesh | 18 × 18 × 1 | one k-point across the vacuum; 12 × 12 lands in a poor minimum (try it) |
| Projections | C: p_z | two functions, one per atom |
| Bands | 12 | the outer window must hold at least two bands at every k |
| Outer window | −25 … 15 eV | every state that may carry p_z weight |
| Frozen window | E_F ± 2.5 eV | only the two π bands live here (σ below −3 eV, σ* from about +4 eV): the Dirac cone is kept exactly |

## What to look at

* **Windows step:** the DFT bands coloured by their p_z weight - the π bands are orange, the σ bands grey, and they
  cross. The suggestion from the projectability is only a start: the frozen window must hold at most two bands at
  every k.
* **Results → Bands:** the model on top of the DFT bands. Inside the frozen window the two agree to 24 meV along the
  path (exactly on the mesh); outside it the model follows the π bands only.
* **Spreads and centres:** two equal functions of 1.44 Å² on the atoms (the centres sit 0.15 Å off the plane: the
  position along z is not well defined with one k-point across the vacuum).
* **Decay:** hoppings fall from 2.8 eV (nearest neighbours) to below 1 meV at about 26 Å. NEGF Transport needs leads
  as long as the longest hopping kept; drop the small ones with "Make the model again" (a cut-off of 1-10 meV).

## Further

**Continue in Properties** gives the bands and the Berry curvature of this model; with a sublattice mass (Properties →
Modify model) the two valleys get opposite Berry curvature. **Use in NEGF Transport** builds ribbons from it.
