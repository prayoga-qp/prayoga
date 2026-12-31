## What this project shows

Wannier functions are not unique: any unitary mixing U(k) of the Bloch states at each k gives the same bands but
different functions in real space (the **gauge freedom**). Wannier90 chooses the mixing that makes the functions as
compact as possible - **maximally localised** - by minimising their total spread Ω. For silicon's valence and lowest
conduction bands the result is the textbook picture: eight **sp³ hybrids** pointing along the bonds.

| Choice | Value | Why |
| --- | --- | --- |
| DFT run | the recipe of the DFT illustrative project *Si (diamond)* | its charge density is kept: a new run starts at the nscf |
| Mesh | 6 × 6 × 6 | 216 k-points |
| Projections | Si: sp³ | four hybrids per atom, eight in all |
| Bands | 12 | the four valence bands, four conduction bands and four more to choose from |
| Windows | outer −15 … 12 eV, frozen up to E_F + 1 eV | valence bands and the conduction-band bottom kept exactly |

## What to look at

* **Spreads and centres:** eight functions of about 2 Å², their centres off the atoms along the bonds (0.37 and
  0.79 Å) - not on the atoms, as s and p orbitals would be.
* **Results → Bands:** the valence bands are reproduced closely everywhere; the conduction bands well inside the
  frozen window. The quality report warns about the coarse mesh: 75 meV largest error between mesh points and 1.7 meV
  hoppings at the edge of the Wigner-Seitz supercell.
* **Decay:** hoppings above 1 meV reach 16 Å: a 6³ mesh is just enough for that range.

## Try this

* **A finer mesh (8 × 8 × 8)**: the errors between mesh points shrink (Advanced plan: 512 k-points).
* **No frozen window**: the spread drops to about 14.9 Å² and the eight functions become equal - but nothing keeps the
  bands any more, and the model misses them by electronvolts. The frozen window is what ties the functions to the DFT
  bands; a smaller spread alone does not make a better model.

Each "try this" project starts from this project's DFT run (its charge density included), so only the nscf,
pw2wannier90.x and wannier90.x run: about a minute.
